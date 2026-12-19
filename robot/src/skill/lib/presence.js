// Who is in front of Jibo, and what stirs around him: his own perception feed (LPS), read on the robot.
// v2 step 12 (2026-12-11): ported from v1 (follow/eye contact left out for now).
// ws://127.0.0.1:8484/lps/visual_awareness sends ~10 updates/s: entities[] with id_summary {name, confidence}
// (name = the household member id the face was enrolled under, or UNKNOWN). Same feed the PC's senses.py reads.
// Emits 'change' {faces, people:[ids]} when that changes, and again every HEARTBEAT_MS so the PC knows it's fresh.
'use strict';
var EventEmitter = require('events');
var WS;
try { WS = require('ws'); } catch (e) { WS = null; }

var URL = 'ws://127.0.0.1:8484/lps/visual_awareness';
var MIN_CONF = 0.6;
var HEARTBEAT_MS = 15000;
var SETTLE_MS = 1200;            // a face must stay (or stay gone) this long before it counts: no flicker
// Stirs: movement and sound around Jibo, from the same feed. 'awareness.sectors' = 8 slices of 45 deg around him,
// each with a fresh 'activity' (movement) and 'audioLevel' (sound) when something happens there; 'entities' with
// description 'motion' carry a position. Sent low-filtered; the PC decides what is worth a glance.
var STIR_MIN = { motion: 0.15, sound: 0.08, entity: 0.2 };
var STIR_GAP_MS = 1500;          // at most one stir of a kind this often
var STIR_DIST = 1.5;             // a sector has no distance: look this far out, at head height
var STIR_Z = 0.3;

class Presence extends EventEmitter {
    constructor() {
        super();
        this.ws = null; this.closed = false; this.retry = null;
        this.current = { faces: 0, people: [] }; this.candidate = null; this.candidateSince = 0;
        this.lastSent = 0; this.beat = null; this.target = null;
        this.sectorTs = {}; this.entityTs = {}; this.stirAt = {}; this.primed = false;
    }
    start() {
        if (!WS) { this.emit('log', 'presence: no ws module'); return; }
        var self = this;
        this.closed = false;
        var ws;
        try { ws = this.ws = new WS(URL); } catch (e) { this.later(); return; }
        ws.on('message', function (m) { self.onMessage(m); });
        ws.on('error', function () {});
        ws.on('close', function () { if (self.ws === ws) { self.ws = null; self.later(); } });
        clearInterval(this.beat);
        this.beat = setInterval(function () { if (Date.now() - self.lastSent > HEARTBEAT_MS) self.send(); }, 5000);
    }
    later() { var self = this; if (!this.closed) { clearTimeout(this.retry); this.retry = setTimeout(function () { self.start(); }, 5000); } }
    stop() { this.closed = true; clearTimeout(this.retry); clearInterval(this.beat); if (this.ws) { try { this.ws.close(); } catch (e) {} } }
    onMessage(raw) {
        var ents, doc;
        try { doc = JSON.parse(raw.toString()); ents = doc.entities || []; } catch (e) { return; }
        try { this.stirs(doc); } catch (e) {}
        try { this.emit('frame', doc); } catch (e) {}           // lib/follow.js
        this.latest = { ents: ents, at: Date.now() };
        var people = [], faces = [], now = Date.now();
        var self = this;
        ents.forEach(function (e) {
            var isFace = /face|person|head/i.test(String(e.description || '')) || (e.id_summary && e.id_summary.kind && e.id_summary.kind !== 'UNKNOWN');
            if (isFace) faces.push(e);
            if (e.position && (isFace || ((e.confidence || 0) >= 0.35 && !e.static))) {
                var score = (isFace ? 10 : 0) + (e.in_fov ? 2 : 0) + (e.confidence || 0);
                if (!self.target || now - self.target.at > 1500 || score >= self.target.score)
                    self.target = { position: e.position, kind: isFace ? 'face' : 'motion', score: score, at: now };
            }
            var s = e.id_summary || {};
            if (s.name && s.name !== 'UNKNOWN' && (s.confidence || 0) >= MIN_CONF && people.indexOf(s.name) < 0) people.push(s.name);
        });
        var seen = { faces: faces.length, people: people.sort() };
        var key = JSON.stringify(seen), now = Date.now();
        if (key === JSON.stringify(this.current)) { this.candidate = null; return; }
        if (!this.candidate || this.candidate.key !== key) { this.candidate = { key: key, seen: seen }; this.candidateSince = now; return; }
        if (now - this.candidateSince >= SETTLE_MS) { this.current = seen; this.candidate = null; this.send(); }
    }
    stirs(doc) {
        var self = this, now = Date.now(), fresh = [];
        var tsKey = function (ts) { return ts && ts.length ? ts[0] * 1e6 + ts[1] : 0; };
        ((doc.awareness && doc.awareness.sectors) || []).forEach(function (s) {
            [['activity', 'motion'], ['audioLevel', 'sound']].forEach(function (f) {
                var v = s[f[0]]; if (!v || !v.ts) return;
                var key = s.id + f[1], k = tsKey(v.ts);
                if (self.sectorTs[key] === k) return;              // nothing new in this slice
                self.sectorTs[key] = k;
                if (!self.primed || !(v.value >= STIR_MIN[f[1]])) return;
                var a = s.arc ? (s.arc.start + s.arc.end) / 2 : 0;
                fresh.push({ kind: f[1], value: +v.value.toFixed(3), sector: s.id, bearing: +a.toFixed(3),
                             position: { x: +(STIR_DIST * Math.cos(a)).toFixed(3), y: +(STIR_DIST * Math.sin(a)).toFixed(3), z: STIR_Z } });
            });
        });
        (doc.entities || []).forEach(function (e) {
            if (String(e.description) !== 'motion' || e.static || !e.position) return;
            var k = tsKey(e.last_measured);
            if (self.entityTs[e.id] === k) return;
            self.entityTs[e.id] = k;
            if (!self.primed || !((e.confidence || 0) >= STIR_MIN.entity)) return;
            var p = e.position;
            fresh.push({ kind: 'motion', value: +(+e.confidence).toFixed(3), in_fov: !!e.in_fov, entity: e.id,
                         bearing: +Math.atan2(p.y, p.x).toFixed(3), position: { x: +p.x.toFixed(3), y: +p.y.toFixed(3), z: +p.z.toFixed(3) } });
        });
        this.primed = true;
        ['motion', 'sound'].forEach(function (kind) {
            var best = null;
            fresh.forEach(function (f) { if (f.kind === kind && (!best || f.value > best.value || (f.entity && !best.entity))) best = f; });
            if (!best || now - (self.stirAt[kind] || 0) < STIR_GAP_MS) return;
            self.stirAt[kind] = now;
            self.emit('stir', best);
        });
    }
    send() {
        this.lastSent = Date.now();
        var t = this.best();
        this.emit('change', { faces: this.current.faces, people: this.current.people,
                              face: t && t.kind === 'face' ? t.position : null });
    }
    resend() { this.send(); }
    best() { return this.target && Date.now() - this.target.at < 4000 ? this.target : null; }   // where to turn
}

module.exports = Presence;

// Tracking (2026-12-15): while the plugin has it on, tells where the person (first) or the movement he sees is, as soon
// as it is off the middle of his view: {type: 'follow', kind: 'face'|'motion', value, rel (rad, left +), position}.
// From his own perception frames (lib/presence.js 'frame', about 10 a second). The plugin decides and turns him.
// Numbers measured on a Jibo for Jibo Services (its lib/subs.js, 2026-12-13): 'motion' entities rest at 0.01-0.04
// confidence and read 0.08-0.11 when something moves; a person who left stays listed with an old last_measured.
"use strict";
const DEG = Math.PI / 180;
const MOTION_MIN = 0.05, PERSON_MIN = 0.3, PERSON_FRESH_S = 1.0;
const OFF_YAW = 8 * DEG, OFF_PITCH = 10 * DEG;       // closer to the middle than this: he keeps still
const PITCH_LO = Math.atan(-0.2), PITCH_HI = Math.atan(1.4);      // how far his look-at goes (body.js)
// 2.15.0 (2026-12-16): a person up to 8 degrees beside the middle was left there ("a little off center talking to me").
// Now also from SQUARE_YAW on, but calmly: only when it stays so for a while, and not again at once.
const SQUARE_YAW = 3.5 * DEG, SQUARE_MS = 1200, SQUARE_GAP_MS = 4000;
const GAP_MS = 300;
const STILL_MS = { face: 300, motion: 800 };         // after his own move: everything seems to move while he turns
const AGAIN_MS = 600, AGAIN_RAD = 20 * DEG;          // movement counts when seen twice, about the same place

const secs = (t) => (t && t.length ? t[0] + t[1] / 1e6 : 0);
const wrap = (a) => { while (a > Math.PI) a -= 2 * Math.PI; while (a < -Math.PI) a += 2 * Math.PI; return a; };
const bearing = (e) => Math.atan2(e.position.y, e.position.x);

class Follow {
    constructor(body, send) { this.body = body; this.send = send; this.on = false; this.movedAt = 0; this.sentAt = 0; this.seen = null; this.beside = null; }
    set(on) { this.on = !!on; this.seen = null; this.beside = null; }
    frame(doc) {
        if (!this.on) return;
        const now = Date.now();
        if (this.body.current) { this.movedAt = now; this.seen = null; this.beside = null; return; }
        const still = now - this.movedAt, t = secs(doc.ts), gaze = this.body.gaze;
        const off = (e) => Math.abs(wrap(bearing(e) - gaze.yaw));
        const ents = (doc.entities || []).filter((e) => e.position && isFinite(e.position.x) && isFinite(e.position.y));
        let kind = "face", best = null;
        ents.forEach((e) => {                         // of several people: the one nearest the middle, so he stays with them
            if (!/face|person|head/i.test(String(e.description || "")) || !((e.confidence || 0) >= PERSON_MIN)) return;
            if (t && e.last_measured && t - secs(e.last_measured) >= PERSON_FRESH_S) return;
            if (!best || off(e) < off(best)) best = e;
        });
        if (!best) {
            this.beside = null;
            kind = "motion";
            ents.forEach((e) => {
                if (String(e.description) !== "motion" || e.static || !((e.confidence || 0) >= MOTION_MIN)) return;
                if (!best || e.confidence > best.confidence) best = e;
            });
            if (!best || still < STILL_MS.motion) return;
            const was = this.seen, b = bearing(best);
            this.seen = { b, at: now };
            if (!was || now - was.at > AGAIN_MS || Math.abs(wrap(b - was.b)) > AGAIN_RAD) return;
        }
        if (still < STILL_MS[kind] || now - this.sentAt < GAP_MS) return;
        const p = best.position, rel = wrap(bearing(best) - gaze.yaw);
        const pitch = Math.max(PITCH_LO, Math.min(PITCH_HI, Math.atan2(p.z || 0, Math.hypot(p.x, p.y))));
        if (Math.abs(rel) < OFF_YAW && Math.abs(pitch - gaze.pitch) < OFF_PITCH) {
            if (kind !== "face" || Math.abs(rel) < SQUARE_YAW) { this.beside = null; return; }
            const side = rel > 0 ? 1 : -1;
            if (!this.beside || this.beside.side !== side) { this.beside = { side, at: now }; return; }
            if (now - this.beside.at < SQUARE_MS || now - this.sentAt < SQUARE_GAP_MS) return;
        }
        this.beside = null;
        this.sentAt = now;
        this.send({ type: "follow", kind, value: +(+best.confidence).toFixed(2), rel: +rel.toFixed(3),
                    position: { x: +p.x.toFixed(3), y: +p.y.toFixed(3), z: +(+p.z || 0).toFixed(3) } });
    }
}
module.exports = Follow;

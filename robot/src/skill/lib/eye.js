// Jibo's eye (robot side): one animation from his own library at a time, on the SCREEN channels only (eye, overlay,
// background), so no motor can ever move. Node 6.9 (ES2015).
//   play(path, out)  plays it to the end; an expression that ends posed ("happy in") is brought back with its
//                    `out` after HOLD_MS; answers when the eye is back to normal
//   blink()          one blink
//   stop()           cuts what plays and, if the eye was left posed, plays the way back (its out)
// Jibo's attention steers the eye too (it looks at people), so attention is set aside (pushAttentionMode OFF)
// while an animation plays and given back after: v1 found ENGAGED attention blocks animations (2026-12-09).
// Reused from v1 (JiboWork/backups/sapphire-avatar-v1-20261211/skill-sapphire-avatar/index.js playAnim).
'use strict';

var ANIM_PACK = 'jibo-anim-db-animations://';
var HOLD_MS = 3500;
var MAX_MS = 20000;

class Eye {
    constructor(jibo, log) {
        this.jibo = jibo;
        this.log = log || function () {};
        this.current = null;              // the PlayAnimation behaviour playing
        this.posedOut = null;             // the out that brings the eye back, while it is posed
        this.gen = 0;
        this.outTimer = null;
        this.hold = null;                 // attention hold handle
        this.holds = 0;
    }

    screen() {
        var e = this.jibo.expression;
        var d = (e && e.dofs) || (this.jibo.animate && this.jibo.animate.dofs);
        return d && d.SCREEN;
    }

    holdAttention() {
        var self = this;
        this.holds++;
        if (this.holds === 1) {
            try {
                var E = this.jibo.expression;
                Promise.resolve(E.pushAttentionMode(E.AttentionMode.OFF)).then(function (h) {
                    if (self.holds > 0) self.hold = h; else self.letGo(h);
                }, function (e) { self.log('attention hold failed: ' + (e && e.message || e)); });
            } catch (e) { this.log('attention hold failed: ' + e.message); }
        }
        var done = false;
        return function () {
            if (done) return; done = true;
            self.holds = Math.max(0, self.holds - 1);
            if (self.holds === 0 && self.hold) { var h = self.hold; self.hold = null; self.letGo(h); }
        };
    }
    letGo(h) { if (h && h.release) { try { var p = h.release(); if (p && p.catch) p.catch(function () {}); } catch (e) {} } }

    // Plays it to the END, and when it leaves the eye posed, holds HOLD_MS and plays its way back (out) too: resolves
    // {ok, error?} only when the eye is back to normal, so one test press = one whole expression (2026-12-11: a press
    // during another one cut it before its way back and left the eye stuck). A pose left by an earlier expression is
    // undone first. A newer play or stop() ends the wait early.
    play(path, out, holdMs) {
        var hold = holdMs > 0 ? Math.min(10000, holdMs) : HOLD_MS;
        var self = this;
        var gen = ++this.gen;
        this.cut();
        var before = this.posedOut; this.posedOut = null;
        return (before ? this.run(before) : Promise.resolve({ ok: true })).then(function () {
            if (gen !== self.gen) return { ok: false, error: 'replaced by a newer expression' };
            return self.run(path);
        }).then(function (r) {
            if (!r.ok || !out || gen !== self.gen) return r;
            self.posedOut = out;
            return new Promise(function (res) { self.outTimer = setTimeout(res, hold); }).then(function () {
                if (gen !== self.gen || self.posedOut !== out) return r;     // stop() or a newer one took care of it
                self.posedOut = null;
                return self.run(out);
            });
        });
    }

    // resolves {ok, error?} when the animation has finished (or failed, or was cut)
    run(path) {
        var self = this;
        var rel = String(path || '').replace(/^animations\//, '');
        if (!rel) return Promise.resolve({ ok: false, error: 'no animation' });
        var screen = this.screen();
        if (!screen) return Promise.resolve({ ok: false, error: 'the SDK has no SCREEN channels' });
        var B = this.jibo.bt && this.jibo.bt.behaviors, S = this.jibo.bt && this.jibo.bt.Status;
        if (!B || !B.PlayAnimation) return Promise.resolve({ ok: false, error: 'the SDK has no PlayAnimation' });
        var b;
        try {
            b = new B.PlayAnimation({ animPath: ANIM_PACK + rel, config: function (builder) { builder.setDOFs(screen); } });
        } catch (e) { return Promise.resolve({ ok: false, error: 'animation: ' + e.message }); }
        var release = this.holdAttention();
        this.current = b;
        try { b.start(); } catch (e) { release(); this.current = null; return Promise.resolve({ ok: false, error: 'animation: ' + e.message }); }
        var t0 = Date.now();
        return new Promise(function (resolve) {
            var poll = setInterval(function () {
                if (b.status === S.IN_PROGRESS && Date.now() - t0 < MAX_MS) return;
                clearInterval(poll);
                if (b.status === S.IN_PROGRESS) { try { b.stop(); } catch (e) {} }
                release();
                if (self.current === b) self.current = null;
                if (b.status === S.SUCCEEDED) return resolve({ ok: true });
                if (b.cutByUs) return resolve({ ok: true, note: 'cut' });
                self.log('eye animation ' + rel + ' ended ' + b.status);
                resolve({ ok: false, error: 'the animation did not play (' + b.status + ')' });
            }, 50);
        });
    }

    cut() {
        var b = this.current; this.current = null;
        if (b) { b.cutByUs = true; try { b.stop(); } catch (e) {} }
    }

    // his eye back to its default shape and place (Jibo's own one-frame clear-02: eye, textures, overlay; no body,
    // no ring). User 2026-12-11: the eye was left stuck in a pose; nothing put it back.
    reset() {
        this.gen++;
        clearTimeout(this.outTimer);
        this.cut();
        this.posedOut = null;
        return this.run('animations/clear-02.keys').catch(function () { return { ok: false }; });
    }

    blink() {
        try { var p = this.jibo.expression.blink(); if (p && p.catch) p.catch(function () {}); return Promise.resolve({ ok: true }); }
        catch (e) { return Promise.resolve({ ok: false, error: e.message }); }
    }

    stop() {
        this.gen++;
        clearTimeout(this.outTimer);
        this.cut();
        var out = this.posedOut; this.posedOut = null;
        if (out) this.run(out);                                          // back to his own eye, not left posed
        return Promise.resolve({ ok: true });
    }
    busy() { return !!this.current || !!this.posedOut; }
}

module.exports = Eye;

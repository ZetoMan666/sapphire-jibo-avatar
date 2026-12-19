// Jibo's light ring effects (robot side). Node 6.9 (ES2015). The SDK sets the whole ring to ONE colour at a time
// (jibo.expression.setLEDColor([r, g, b]), each 0-1), so every effect is a colour changing over time, drawn here
// at 20 frames a second:
//   color    steady
//   glow     breathes in and out (`period` s a breath, default 2.4; never fully dark)
//   flicker  candle-like: brightness wanders at random, smoothed, with an occasional dip; a new brightness about
//            every `period` seconds (0.05 s and up; the page's Every box, 2026-12-13; older pages: 0.11 s)
//   rainbow  cycles through every hue, one full cycle every `period` seconds
//   off      dark
// An effect with `seconds` fades out over FADE_MS once its time is up; without it, it stays until the next one.
'use strict';

var FRAME_MS = 50;
var FADE_MS = 1500;
var BREATH_MS = 2400;

function clamp01(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
function hue(h) {                                  // 0..1 around the colour wheel -> [r, g, b]
    var f = function (n) { var k = (n + h * 6) % 6; return clamp01(Math.min(k, 4 - k)); };
    return [f(5), f(3), f(1)];
}

class Ring {
    constructor(write) {
        this.write = write;                        // fn([r, g, b])
        this.timer = null;
        this.effect = 'off';
        this.last = null;
    }

    play(m) {
        var effect = String(m.effect || 'off');
        if (['color', 'glow', 'flicker', 'rainbow', 'off'].indexOf(effect) < 0) throw new Error('no ring effect ' + effect);
        var rgb = (m.rgb || [1, 1, 1]).slice(0, 3).map(function (c) { return clamp01(Number(c) || 0); });
        // recolor (2026-12-13, the page's colour picker while dragging): same effect keeps running, only the colour
        // changes (a restart would jump Glow back to the start of its breath on every step)
        if (m.recolor && effect === this.effect && effect !== 'off') {
            this.rgb = rgb;
            if (!this.timer) this.set(rgb);       // Solid draws once; the others pick it up on their next frame
            return;
        }
        clearInterval(this.timer); this.timer = null;
        this.effect = effect;
        if (effect === 'off') { this.set([0, 0, 0]); return; }
        this.rgb = rgb;
        var period = Math.max(1000, (Number(m.period) || 6) * 1000);                       // rainbow: one cycle
        var flickMs = Math.max(50, (Number(m.period) || 0.11) * 1000);                      // flicker: one change
        var breathMs = Math.max(500, (Number(m.period) || BREATH_MS / 1000) * 1000);       // glow: one breath
        var follow = Math.min(0.6, Math.max(0.02, FRAME_MS / (flickMs * 0.25)));            // how fast it gets there
        var t0 = Date.now();
        var endAt = m.seconds ? t0 + Number(m.seconds) * 1000 : 0;
        var level = 1, target = 1, nextPick = 0;   // flicker state
        var self = this;
        var frame = function () {
            var now = Date.now(), k = 1, base = self.rgb;
            if (effect === 'glow') k = 0.15 + 0.85 * (0.5 - 0.5 * Math.cos((now - t0) / breathMs * 2 * Math.PI));
            else if (effect === 'flicker') {
                if (now >= nextPick) {             // a new brightness to drift toward about every flickMs
                    target = Math.random() < 0.08 ? 0.25 + Math.random() * 0.2 : 0.6 + Math.random() * 0.4;
                    nextPick = now + flickMs * (0.55 + Math.random() * 0.9);
                }
                level += (target - level) * follow;
                k = level;
            } else if (effect === 'rainbow') base = hue(((now - t0) % period) / period);
            if (endAt && now > endAt) {
                k *= clamp01(1 - (now - endAt) / FADE_MS);
                if (now > endAt + FADE_MS) { clearInterval(self.timer); self.timer = null; self.effect = 'off'; self.set([0, 0, 0]); return; }
            }
            self.set(base.map(function (c) { return c * k; }));
        };
        frame();
        if (effect !== 'color' || endAt) this.timer = setInterval(frame, FRAME_MS);
    }

    set(rgb) {
        var r = rgb.map(function (c) { return Math.round(c * 1000) / 1000; });
        if (this.last && r[0] === this.last[0] && r[1] === this.last[1] && r[2] === this.last[2]) return;
        this.last = r;
        this.write(r);
    }
}

module.exports = Ring;

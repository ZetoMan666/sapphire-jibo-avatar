// Jibo's motors (robot side), for the Jibo Avatar test page. Node 6.9 (ES2015). v2 step 7 (2026-12-11).
// Modelled on jibo-diagnostics' motor test (user's suggestion): its own keyframe files, copied into animations/:
//   spin_head / spin_torso / spin_pelvis  one motor: 720, 360, 180, 90 degrees out and back (240 deg/s at speed 1;
//                                         diagnostics plays them at 0.60-0.75, we cap the speed at MAX_SPEED)
//   spin_head_right / _torso_right / _pelvis_right  the same, mirrored: to the right of center (0.8.0, 2026-12-15)
//   twist                                 all three motors together, 180 degrees and back, then the other side (90 deg/s;
//                                         the torso goes opposite to the head and pelvis); starts to the right
//   twist_left                            the same, mirrored: starts to the left (0.8.1, 2026-12-15)
// and, like it: attention OFF + indexRobot() as soon as the skill launches (motors only answer after it, found in
// v1; user 2026-12-11: index at launch so the body is ready for whoever uses it; reindex() again on demand),
// centerRobot({centerGlobally: true}) to come home.
// Also Jibo's own library gestures (silent, his normal speed, body + eye) and look-at targets (his own planner).
// NEVER raw velocity / speed motor commands (v1 2026-12-09: they nearly tipped him over).
// One move at a time. He STAYS where the last command left him (user rule 2026-12-11): a look holds its pose and
// stop() only ends a move still running. home() brings him back to center: the Home button, and (for safety, user
// rule 2026-12-11) the PC asks for it whenever the test page is left, closed or hidden.
'use strict';

var MAX_SPEED = 0.75;
var ANIM_PACK = 'jibo-anim-db-animations://';
// Look in steps (user 2026-12-11): each press goes one step further from where he looks now, up to a limit; center
// LEVELS him (rest height) and keeps the way he faces (user 2026-12-11: left + down, then center = left and level;
// only Home faces him forward). Angles in radians, left and up positive. The pitch limits are the old fixed
// Up / Down targets (z 1.4 and -0.2 at distance 1).
// Left / Right: straight to 90 deg that side in one press (user 2026-12-11).
var YAW_SIDE = Math.PI / 2;
// Turn Left / Turn Right: the pelvis alone, 15 deg a press (15 deg/s), up to 720 deg each way (two full turns).
// Each turn is written on the spot FROM WHERE THE PELVIS REALLY IS: a look moves the pelvis too, and a turn from the
// old count snapped back first (user 2026-12-11: Turn Right x2, Right, Turn Right = big jump). The angle is the
// motor's MEASURED one (body service ws 127.0.0.1:8282/axis_state, read only; v1 teach.js: same numbers as the
// animations). The SDK's dof events were tried first (2.7.1) and are wrong after a look-at (they gave +48 deg for
// a look to the right: the look-at's own number), so they are only logged now.
// 2.7.4: the angles a turn starts from are the SDK's OWN dof values (jibo.expression.events.dofs: head topSection_r,
// torso middleSection_r, pelvis bottomSection_r, radians, NOT wrapped), the numbers its animations are played
// against. The body service's measured angles are wrapped to +-180 deg: a head the look-at left at +201 reads -159
// there, and a turn holding -159 swung it a full turn at once (user 2026-12-11: "right away"). The measured ones
// are only logged. (The 2.7.1 jump was the released head, not a wrong dof value: dof 48.3 vs measured 46.4.)
// A turn animates ALL THREE motors: the head and torso held at their measured angles, only the pelvis moving. With
// the pelvis alone (2.7.2) the head and torso were let go and swung back from a look-at (head -158 -> 0: the jump the
// user still saw; Look Right leaves pelvis +46, torso +19, head -158, measured 2026-12-11).
// Files go to animations/live/ (made writable for the skill user at install; the SDK loads only from animations/),
// a new name each time (the loader caches by name) and old ones removed.
var TURN_STEP = 15, TURN_MAX = 720, TURN_S = 1.0, UNWIND_DEG_S = 45;
var fs = require('fs'), path = require('path');
var LIVE_DIR = path.join(__dirname, '..', 'animations', 'live');
var KEEP_FILES = 4;
var AXIS_STATE = 'ws://127.0.0.1:8282/axis_state';
var heading = require('./heading');                    // the look-at base heading the pelvis channel counts from
var WS = null; try { WS = require('ws'); } catch (e) {}
var wrapDeg = function (d) { d = ((d + 180) % 360 + 360) % 360 - 180; return d; };
var PITCH_STEP = 0.26, PITCH_REST = Math.atan(0.35);    // ~15 deg a press; rest ~19 deg up
// 2.18.1 (user 2026-12-18: "there is more room"; the old limits were the old fixed Up/Down targets, ~35 up / ~30 down
// from rest): 55 deg up and 45 deg down from rest, still ~15 deg a press, so he creeps to the limit.
var PITCH_MIN = PITCH_REST - 45 * Math.PI / 180, PITCH_MAX = PITCH_REST + 55 * Math.PI / 180;
var OWN = { spin_head: 1, spin_torso: 1, spin_pelvis: 1, twist: 1,            // our copies of diagnostics' files
            spin_head_right: 1, spin_torso_right: 1, spin_pelvis_right: 1, twist_left: 1 };  // and them mirrored
// Gestures (2.8.0): the plugin picks one version of a named gesture from Jibo's library (plugin gestures.py) and
// sends its path; only a plain library .keys path is played, from his own animation pack.
var LIB_PATH = /^animations\/[a-z0-9_\-]+(\/[a-z0-9_\-]+)*\/[a-z0-9_\-]+\.keys$/i;
var MAX_MS = 100000;         // a spin at the slowest speed (0.2) takes about 79 s (was 60 s: cut short, 2026-12-15)

function settle(fn, ms) {
    return new Promise(function (res) {
        var to = setTimeout(function () { res('no answer after ' + ms + ' ms'); }, ms);
        Promise.resolve().then(fn).then(function () { clearTimeout(to); res('ok'); },
            function (e) { clearTimeout(to); res('failed: ' + (e && e.message || e)); });
    });
}

var DEG = 180 / Math.PI;

class Body {
    constructor(jibo, log) {
        this.jibo = jibo;
        this.log = log || function () {};
        this.ready = null;           // the wake-up promise (attention off + index), once
        this.current = null;         // {behavior, done, timer}
        this.gaze = { yaw: 0, pitch: PITCH_REST };     // where the look steps start from (center after home / a move)
        this.turnDeg = 0;                              // the pelvis, counted through turns (degrees, left +; may pass 360)
        this.pelvisRad = null;                         // the pelvis by the SDK's dof events (radians)
        this.dof = null; this.dofAt = 0;               // all three by the SDK's dof events {head, torso, pelvis} radians
        this.axis = null; this.axisAt = 0; this.axisSock = null;   // the motors' measured angles (radians)
        this.watching = false;
        this.fileNo = 0; this.files = [];
    }

    busy() { return !!this.current; }

    dofs(withEye) {
        var E = this.jibo.expression, d = E && E.dofs;
        if (!d) return null;
        if (!withEye) return d.BODY;
        try { return d.ALL.createFromDofs(d.BODY.getDOFs().concat(d.SCREEN.getDOFs())); } catch (e) { return d.BODY; }
    }

    watchJoints() {
        if (this.watching) return;
        var self = this;
        try {
            this.jibo.expression.events.dofs.on(function (e) {
                var v = e && e.dofValues;
                if (!v) return;
                var get = function (n) { return typeof v.get === 'function' ? v.get(n) : v[n]; };
                var h = get('topSection_r'), t = get('middleSection_r'), b = get('bottomSection_r');
                if (typeof b === 'number') self.pelvisRad = b;
                if (typeof h === 'number' && typeof t === 'number' && typeof b === 'number') {
                    self.dof = { head: h, torso: t, pelvis: b }; self.dofAt = Date.now();
                }
            });
            this.watching = true;
        } catch (e) { this.log('body: cannot read the joints: ' + e.message); }
    }

    watchAxes() {                                      // read only: never a command
        if (!WS || this.axisSock) return;
        var self = this;
        try {
            var s = this.axisSock = new WS(AXIS_STATE);
            s.on('message', function (m) { try { var st = JSON.parse(m); if (st && st.pelvis) { self.axis = st; self.axisAt = Date.now(); } } catch (e) {} });
            s.on('close', function () { self.axisSock = null; setTimeout(function () { self.watchAxes(); }, 2000); });
            s.on('error', function () {});
        } catch (e) { this.axisSock = null; this.log('body: cannot read the motors: ' + e.message); }
    }

    // the pelvis now, degrees, as the SDK counts it (not wrapped); null without a reading. The dof events come while
    // the expression system runs; a value stays good until the next move.
    pelvisNow() {
        if (!this.dof) return null;
        return this.dof.pelvis * 180 / Math.PI;
    }
    readings() {
        var deg = function (r) { return typeof r === 'number' ? (r * 180 / Math.PI).toFixed(1) : '?'; };
        var a = this.axis && Date.now() - this.axisAt < 1000 ? this.axis : null;
        return 'measured pelvis ' + (a ? deg(a.pelvis.pos) : '?') + ' torso ' + (a && a.torso ? deg(a.torso.pos) : '?') +
            ' head ' + (a && a.neck ? deg(a.neck.pos) : '?') + ' | sdk dof pelvis ' + deg(this.dof && this.dof.pelvis) +
            ' torso ' + deg(this.dof && this.dof.torso) + ' head ' + deg(this.dof && this.dof.head);
    }

    // head and torso now, degrees, as the SDK counts them, or null
    holdNow() {
        if (!this.dof) return null;
        return { head: this.dof.head * 180 / Math.PI, torso: this.dof.torso * 180 / Math.PI };
    }

    // a body animation: the pelvis from `from` to `to` degrees (where it really is), head and torso held at `hold`
    // (0 when not given); `base` = the look-at heading in degrees, which the pelvis channel is counted from (so the
    // file holds from - base .. to - base); written now; returns its path under animations/
    pelvisKeys(from, to, seconds, hold, base) {
        var h = hold ? hold.head : 0, t = hold ? hold.torso : 0;
        base = base || 0; from -= base; to -= base;
        var frames = Math.max(2, Math.round(seconds * 30));
        var tween = { display: 'sine in out', label: 'Sine Ease In Out', value: 'sineInOut' };
        var keys = { framerate: 30, duration: frames + 1, version: '0.5.0', scale: 1, layers: [{
            id: 'pelvis' + this.fileNo, name: 'pelvis', type: 'Body', visible: true, locked: false,
            keyframes: [{ value: { Head: h, Torso: t, Pelvis: from, Tween: tween }, time: 0 },
                        { value: { Head: h, Torso: t, Pelvis: to }, time: frames }] }] };
        var name = 'turn_' + Date.now() + '_' + (this.fileNo++) + '.keys';
        fs.writeFileSync(path.join(LIVE_DIR, name), JSON.stringify(keys));
        this.files.push(name);
        while (this.files.length > KEEP_FILES) { try { fs.unlinkSync(path.join(LIVE_DIR, this.files.shift())); } catch (e) {} }
        return 'live/' + name;
    }

    clearLive() {                                      // leftovers from an earlier run
        try { fs.readdirSync(LIVE_DIR).forEach(function (f) { if (/^turn_.*\.keys$/.test(f)) { try { fs.unlinkSync(path.join(LIVE_DIR, f)); } catch (e) {} } }); } catch (e) {}
    }

    wake() {
        if (this.ready) return this.ready;
        this.watchJoints();
        this.watchAxes();
        this.clearLive();
        var E = this.jibo.expression, self = this;
        this.log('body: waking the motors (attention off, index)');
        this.ready = settle(function () { return E.setAttentionMode(E.AttentionMode.OFF); }, 5000)
            .then(function (a) { self.log('body: attention off ' + a); return settle(function () { return E.indexRobot(); }, 60000); })
            .then(function (r) {
                self.log('body: index ' + r);
                heading.grab().then(function (ok) { self.log('body: heading reader ' + (ok ? 'ready' : 'NOT ready (turns after a look may jump)')); });
                return true;
            });
        return this.ready;
    }

    // index again (the Devices window's Re-Index: motors stuck or off-center), without restarting the skill
    reindex() {
        var self = this;
        this.cut();
        var was = this.ready;
        this.ready = null;
        this.gaze = { yaw: 0, pitch: PITCH_REST };
        this.turnDeg = 0;                              // indexing finds his center again
        return Promise.resolve(was).then(function () { return self.wake(); }).then(function () { return { ok: true, where: self.where() }; });
    }

    // one of Jibo's own library gestures: silent, his normal speed, body and eye; starts and ends at rest
    // lead (2.14.0, 2026-12-16): the eye starts this many ms before the body. Jibo's files start both at once, but the
    // eye needs 0.3-1 s to form its expression, so the body was seen first (user: "movement too early before the eye")
    gesture(libPath, lead) {
        var self = this;
        libPath = String(libPath || '');
        if (!LIB_PATH.test(libPath) || libPath.indexOf('..') >= 0) return Promise.reject(new Error('not a library gesture: ' + libPath));
        if (this.current) return Promise.reject(new Error('Jibo is still moving'));
        return this.wake().then(function () {
            lead = Math.max(0, Math.min(1000, Number(lead) || 0));
            self.log('body: gesture ' + libPath + (lead ? ' (eye ' + lead + ' ms first)' : ''));
            var anim = ANIM_PACK + libPath.replace(/^animations\//, '');
            return (lead ? self.eyeFirst(anim, lead) : self.run(anim, function (builder) {
                var d = self.dofs(true); if (d) builder.setDOFs(d);
            })).then(function (r) { return self.atRest(r); });
        });
    }

    // the same file twice: its eye now, its body `lead` ms later. Stop (cut) ends both, also in between.
    eyeFirst(anim, lead) {
        var self = this, E = this.jibo.expression, screen = E && E.dofs && E.dofs.SCREEN, eye = null;
        var body = function (builder) { var d = self.dofs(false); if (d) builder.setDOFs(d); };
        if (screen) {
            try {
                eye = new this.jibo.bt.behaviors.PlayAnimation({ animPath: anim, config: function (builder) { builder.setDOFs(screen); } });
                eye.start();
            } catch (e) { self.log('body: eye not first: ' + e.message); eye = null; }
        }
        if (!eye) return this.run(anim, function (builder) { var d = self.dofs(true); if (d) builder.setDOFs(d); });
        return new Promise(function (resolve) {
            var cur = self.current = { behavior: eye };
            cur.done = function (r) { clearTimeout(cur.timer); if (self.current === cur) self.current = null; resolve(r); };
            cur.timer = setTimeout(function () {
                if (self.current !== cur) return;
                self.run(anim, body, eye).then(resolve);              // takes over as the current move at once
            }, lead);
        });
    }

    // 2.11.0: a library move ends with head and torso straight and the pelvis on the look-at heading, which is NOT
    // always home: after Turn Left he ends facing left. The next step must count from there (it counted from 0).
    atRest(r) {
        var self = this;
        return heading.heading().then(function (h) {
            self.gaze = { yaw: h === null ? self.gaze.yaw : wrapDeg(h * DEG) / DEG, pitch: PITCH_REST };
            r.where = self.where();
            self.log('body: at rest, facing ' + r.where.yaw + ' | ' + self.readings());
            return r;
        });
    }

    // where he looks, degrees: left (+) of home and up (+) of his rest height
    where() { return { yaw: Math.round(this.gaze.yaw * DEG), pitch: Math.round((this.gaze.pitch - PITCH_REST) * DEG) }; }

    // name: spin_head | spin_torso | spin_pelvis (left), the same + _right, | twist (right first) | twist_left (jibo-diagnostics' motor test)
    play(name, speed) {
        var self = this;
        var own = !!OWN[name], lib = null;
        if (!own) return Promise.reject(new Error('no move ' + name));
        if (this.current) return Promise.reject(new Error('Jibo is still moving'));
        var sp = own ? Math.max(0.2, Math.min(MAX_SPEED, Number(speed) || 0.5)) : 1;
        return this.wake().then(function () {
            // the spins start from his center: unwind first (the gestures are his own, made to start anywhere)
            return own ? self.unwind() : null;
        }).then(function () {
            return self.run(own ? name + '.keys' : ANIM_PACK + lib.replace(/^animations\//, ''), function (builder) {
                if (own) builder.setSpeed(sp);
                else { var d = self.dofs(true); if (d) builder.setDOFs(d); }
            }).then(function (r) { r.speed = sp; return self.atRest(r); });
        });
    }

    // one keyframe animation to its end (or MAX_MS); {ok, seconds, stopped?}
    run(animPath, config, eye) {                                  // eye: its eye half, already playing (eyeFirst)
        var self = this;
        return new Promise(function (resolve) {
            var b;
            try {
                b = new self.jibo.bt.behaviors.PlayAnimation({ animPath: animPath, config: config });
                b.start();
            } catch (e) { return resolve({ ok: false, error: 'move: ' + e.message }); }
            var S = self.jibo.bt.Status, t0 = Date.now();
            var cur = self.current = { behavior: b, eye: eye };
            cur.done = function (r) { clearInterval(cur.timer); if (self.current === cur) self.current = null; resolve(r); };
            cur.timer = setInterval(function () {
                if (b.status === S.IN_PROGRESS && Date.now() - t0 < MAX_MS) return;
                if (b.status === S.IN_PROGRESS) {                  // cut short by the time limit: not a pass
                    try { b.stop(); } catch (e) {}
                    return cur.done({ ok: false, seconds: Math.round((Date.now() - t0) / 100) / 10, error: 'the move was stopped at the ' + MAX_MS / 1000 + ' s time limit' });
                }
                cur.done({ ok: b.status === S.SUCCEEDED, seconds: Math.round((Date.now() - t0) / 100) / 10,
                           error: b.status === S.FAILED ? 'the move failed' : undefined });
            }, 100);
        });
    }

    pelvisOnly() {
        var d = this.jibo.expression && this.jibo.expression.dofs;
        try { return d.ALL.createFromDofs(['bottomSection_r']); } catch (e) { return null; }
    }

    // Turn Left (+) / Right (-): the pelvis alone, one step from where it really is
    // Steps with Jibo's OWN look-at planner (0.6.0, user 2026-12-13, after Re-Commander's arrows: "so natural"):
    // each step looks `deg` degrees further from where he looks now (left/right: his whole body turns the planner's
    // way, the short way round, so he can keep going; up/down: stop at the head's limits and say limit). 1-180 deg;
    // left/right at most 179 (180 has no "short way"). Speed: his own look-at speed.
    step(direction, deg) {
        var d = Math.max(1, Math.min(180, Number(deg) || TURN_STEP)) * Math.PI / 180;
        var g = this.gaze, yaw = g.yaw, pitch = g.pitch;
        if (direction === 'left' || direction === 'right') {
            d = Math.min(d, 179 * Math.PI / 180);
            yaw += direction === 'left' ? d : -d;
            while (yaw > Math.PI) yaw -= 2 * Math.PI;
            while (yaw <= -Math.PI) yaw += 2 * Math.PI;
        } else if (direction === 'up') pitch += d;
        else if (direction === 'down') pitch -= d;
        else return Promise.reject(new Error('no step ' + direction));
        return this.aim(yaw, pitch, 'step ' + direction);
    }

    // Turn Left / Turn Right = a 15 deg planner step since 0.6.0 (the Test Plan uses it); the old pelvis-only
    // keyframe turn is kept below as turnKeys() but no longer used.
    turn(direction) { return this.step(direction, TURN_STEP); }

    turnKeys(direction) {
        var self = this;
        var step = direction === 'left' ? TURN_STEP : direction === 'right' ? -TURN_STEP : NaN;
        if (isNaN(step)) return Promise.reject(new Error('no turn ' + direction));
        if (this.current) return Promise.reject(new Error('Jibo is still moving'));
        var base = 0;
        return this.wake().then(function () { return self.baseNow(); }).then(function (b) {
            base = b;
            var now = self.pelvisNow(), hold = self.holdNow();
            if (now === null || !hold) return { ok: false, error: "Jibo's joint readings are not coming in; try Home or Re-Index" };
            var from = now === null ? self.turnDeg : now;
            var to = from + step;
            if (Math.abs(to) > TURN_MAX + 0.5) return { ok: true, limit: true, turned: Math.round(from) };
            self.log('body: turn ' + direction + ' from ' + from.toFixed(1) + ' to ' + to.toFixed(1) + ' (heading ' + base.toFixed(1) + ') | ' + self.readings());
            var body = self.dofs(false);
            return self.run(self.pelvisKeys(from, to, TURN_S, hold, base), function (b) { if (body) b.setDOFs(body); }).then(function (r) {
                if (r.ok && !r.stopped) self.turnDeg = to;
                else { var n = self.pelvisNow(); if (n !== null) self.turnDeg = n; }
                // 0.1.1 (user 2026-12-12): the look steps aim in the base's fixed frame, so the way he looks must turn
                // with him. Without this, Look Right, Turn Right, then Up / Down / Center aimed at the old 90 deg again
                // and he swung back, undoing the turns.
                var turnedBy = self.turnDeg - from;
                if (isFinite(turnedBy)) self.gaze = { yaw: self.gaze.yaw + turnedBy * Math.PI / 180, pitch: self.gaze.pitch };
                r.turned = Math.round(self.turnDeg);
                r.facing = Math.round(wrapDeg(hold.head + hold.torso + self.turnDeg));   // where he faces (all three add up)
                return r;
            });
        });
    }

    // back to 0 from wherever the pelvis really is, the way he went (the motor is not left wound up)
    unwind() {
        var self = this, body = this.dofs(false), hold = this.holdNow();
        var now = this.pelvisNow(), from = now === null ? this.turnDeg : now;
        if (Math.abs(from) < 0.5 || !hold) { this.turnDeg = 0; return Promise.resolve({ ok: true }); }
        return this.baseNow().then(function (base) {
            self.log('body: unwind from ' + from.toFixed(1) + ' (heading ' + base.toFixed(1) + ')');
            return self.run(self.pelvisKeys(from, 0, Math.max(0.5, Math.abs(from) / UNWIND_DEG_S), hold, base), function (b) { if (body) b.setDOFs(body); });
        }).then(function (r) { if (r.ok && !r.stopped) self.turnDeg = 0; return r; });
    }

    // the look-at heading now, degrees (0 when it cannot be read: logged)
    baseNow() {
        var self = this;
        return heading.heading().then(function (v) {
            if (v !== null) return v * 180 / Math.PI;
            return heading.grab().then(function () { return heading.heading(); }).then(function (w) {
                if (w === null) { self.log('body: heading unreadable: counting from 0'); return 0; }
                return w * 180 / Math.PI;
            });
        });
    }

    // turn his face toward a point around him (LPS position: x ahead, y left, z up, metres): Jibo's own look-at,
    // for a sound, a movement or a face (v2 step 12). Stays there, like look().
    lookAt(p) {
        p = p || {};
        var x = Number(p.x), y = Number(p.y), z = Number(p.z) || 0;
        if (!isFinite(x) || !isFinite(y) || (Math.abs(x) < 1e-3 && Math.abs(y) < 1e-3)) return Promise.reject(new Error('no position'));
        var yaw = Math.atan2(y, x), pitch = Math.atan2(z, Math.sqrt(x * x + y * y));   // same frame as aim(): the point itself
        return this.aim(yaw, pitch, 'at ' + Math.round(yaw * 180 / Math.PI) + ' deg');
    }

    look(direction) {
        var self = this, g = this.gaze;
        var yaw = g.yaw, pitch = g.pitch;
        if (direction === 'left') yaw = YAW_SIDE;
        else if (direction === 'right') yaw = -YAW_SIDE;
        else if (direction === 'up') pitch += PITCH_STEP;
        else if (direction === 'down') pitch -= PITCH_STEP;
        else if (direction === 'center') pitch = PITCH_REST;
        else return Promise.reject(new Error('no direction ' + direction));
        return this.aim(yaw, pitch, direction);
    }

    aim(yaw, pitch, direction) {
        var self = this, g = this.gaze;
        if (this.current) return Promise.reject(new Error('Jibo is still moving'));
        var lim = function (v, lo, hi) { return Math.max(lo, Math.min(hi, v)); };
        pitch = lim(pitch, PITCH_MIN, PITCH_MAX);
        var deg = function (r) { return Math.round(r * 180 / Math.PI); };
        var where = { yaw: deg(yaw), pitch: deg(pitch - PITCH_REST) };   // shown: degrees left (+) and up (+) of rest
        if (Math.abs(yaw - g.yaw) < 1e-3 && Math.abs(pitch - g.pitch) < 1e-3)
            return Promise.resolve({ ok: true, limit: true, where: where });
        var t = [Math.cos(yaw), Math.sin(yaw), Math.tan(pitch)];
        return this.wake().then(function () {
            return new Promise(function (resolve) {
                var cur = self.current = {};
                var over = false;
                cur.look = true;
                cur.done = function (r) {
                    if (over) return; over = true;
                    clearTimeout(cur.timer); if (self.current === cur) self.current = null; r.where = where; resolve(r);
                    setTimeout(function () { self.log('body: after look ' + direction + ': ' + self.readings()); }, 800);
                };
                cur.timer = setTimeout(function () { cur.done({ ok: true }); }, 4000);
                try {
                    self.gaze = { yaw: yaw, pitch: pitch };
                    self.jibo.expression.acquireTarget({ position: { x: t[0], y: t[1], z: t[2] } }).then(function (h) {
                        cur.handle = h;
                        if (cur.cancelled) return self.cancelLook(cur);      // stopped before his planner answered
                        if (h && h.promise) h.promise.then(function () { cur.done({ ok: true }); }, function (e) { cur.done({ ok: false, error: 'look: ' + (e && e.message || e) }); });
                    }, function (e) { cur.done({ ok: false, error: 'look: ' + (e && e.message || e) }); });
                } catch (e) { cur.done({ ok: false, error: 'look: ' + e.message }); }
            });
        });
    }

    home() {
        var self = this;
        if (this.current) this.cut();
        this.gaze = { yaw: 0, pitch: PITCH_REST };
        if (!this.ready) return Promise.resolve({ ok: true, note: 'never moved' });
        return this.ready.then(function () { return self.unwind(); }).then(function () {
            return settle(function () { return self.jibo.expression.centerRobot({ centerGlobally: true }); }, 20000);
        }).then(function (r) { return { ok: r === 'ok', error: r === 'ok' ? undefined : 'center: ' + r, where: self.where() }; });
    }

    cut() {
        var cur = this.current;
        if (!cur) return false;
        if (cur.behavior) { try { cur.behavior.stop(); } catch (e) {} }
        if (cur.eye) { try { cur.eye.stop(); } catch (e) {} }
        if (cur.look) { cur.cancelled = true; this.cancelLook(cur); }
        cur.done({ ok: true, stopped: true });
        return true;
    }

    // 2.11.0: a look or step is one planner move (up to 179 deg), so Stop must end it: his planner's own cancel
    cancelLook(cur) {
        var self = this, h = cur.handle;
        if (!h || !h.cancel) return;
        cur.handle = null;
        Promise.resolve().then(function () { return h.cancel(); }).catch(function (e) { self.log('body: look not cancelled: ' + (e && e.message || e)); });
    }

    // stays where he is; after a look that was cut short, he faces somewhere on the way: read it from his joints
    stop() {
        var self = this, look = !!(this.current && this.current.look), stopped = this.cut();
        if (!stopped || !look) return Promise.resolve({ ok: true, stopped: stopped, where: this.where() });
        return new Promise(function (res) { setTimeout(res, 500); }).then(function () {
            var d = self.dof;
            if (!self.current && d && Date.now() - self.dofAt < 1000)
                self.gaze = { yaw: wrapDeg((d.head + d.torso + d.pelvis) * DEG) / DEG, pitch: self.gaze.pitch };
            self.log('body: look stopped, facing ' + self.where().yaw + ' | ' + self.readings());
            return { ok: true, stopped: true, where: self.where() };
        });
    }
}


Body.MAX_SPEED = MAX_SPEED;
module.exports = Body;

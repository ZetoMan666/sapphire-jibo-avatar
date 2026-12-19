// Jibo's six head touch pads (2026-12-15, reader from Jibo Services lib/subs.js): while on, the plugin gets
// {type: 'touch', pads: [FL, ML, BL, FR, MR, BR]} (true = touched) once at the start and after every change.
"use strict";
const POLL_MS = 100;

class Touch {
    constructor(jibo, send) { this.jibo = jibo; this.send = send; this.timer = null; this.last = null; }
    // throws when the pads cannot be read, so the plugin hears why
    start() {
        this.stop();
        this.read();
        this.timer = setInterval(() => { try { this.read(); } catch (e) { /* the next one may work */ } }, POLL_MS);
    }
    stop() { clearInterval(this.timer); this.timer = null; this.last = null; }
    read() {
        const st = this.jibo.system.getTouchState();
        const pads = ((st && st.pad_state) || []).map(Boolean), key = pads.join(",");
        if (key === this.last) return;
        this.last = key;
        this.send({ type: "touch", pads });
    }
}
module.exports = Touch;

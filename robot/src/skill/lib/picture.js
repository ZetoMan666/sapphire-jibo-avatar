"use strict";
// Pictures on Jibo's screen (skill 2.17.0, user 2026-12-17: "when Sapphire shows me a picture, also show me that picture
// on the robot"). The plugin sends the pictures the AI shows in the chat; they cover the eye for a while, then the eye
// comes back by itself. Several pictures = shown one after the other. A tap on the screen puts the eye back at once.
// One layer, above the eye (#face) and below the small texts.
// 2.18.0 (user 2026-12-17: "show me again", "keep going back", "stop" keeps it up until a tap or "close it"):
// {images:[one], hold:true} = this picture stays until the next one, a hide or a tap, answered at once; the plugin
// times the pictures itself. A tap tells the plugin ({type:"picture", gone:"tapped"}) so it stops going back.
const FADE_MS = 350;
const MAX_S = 60;

class Picture {
    constructor(log, tell) {
        this.log = log || (() => {});
        this.tell = tell || (() => {});
        this.gen = 0;
        this.timer = null;
        this.layer = document.createElement("div");
        this.layer.id = "picture";
        this.img = document.createElement("img");
        this.layer.appendChild(this.img);
        document.body.appendChild(this.layer);
        // a finger on the screen: back to the eye
        ["click", "touchstart"].forEach((ev) => this.layer.addEventListener(ev, () => {
            if (this.hide("tapped")) this.tell({ type: "picture", gone: "tapped" });
        }, { passive: true }));
    }

    get showing() { return this.layer.classList.contains("on"); }

    // m: {images: [{data: base64, type: "image/jpeg"}], seconds: each one} answers when the last one has gone;
    // m.hold: the first picture stays (no timer), answered at once
    show(m) {
        const list = (m.images || []).filter((p) => p && p.data);
        if (!list.length) return Promise.resolve({ ok: false, error: "no picture" });
        const gen = ++this.gen;
        clearTimeout(this.timer);
        this.timer = null;
        if (this.done) { const d = this.done; this.done = null; d({ ok: true, cut: true }); }
        if (m.hold) {
            this._put(list[0]);
            return Promise.resolve({ ok: true, held: true });
        }
        const each = Math.max(2, Math.min(MAX_S, Number(m.seconds) || 10)) * 1000;
        return new Promise((done) => {
            let i = 0;
            const next = () => {
                if (gen !== this.gen) { done({ ok: true, cut: true, shown: i }); return; }
                if (i >= list.length) { this.done = null; this._off(); done({ ok: true, shown: i }); return; }
                this._put(list[i++]);
                this.timer = setTimeout(next, each);
            };
            this.done = done;
            next();
            this.log("picture: showing " + list.length + " picture(s), " + each / 1000 + " s each");
        });
    }

    _put(p) {
        this.img.src = "data:" + (p.type || "image/jpeg") + ";base64," + p.data;
        this.layer.classList.add("on");
    }

    hide(why) {
        if (!this.showing && !this.timer) return false;
        this.gen++;
        clearTimeout(this.timer);
        this.timer = null;
        this._off();
        if (this.done) { const d = this.done; this.done = null; d({ ok: true, cut: true, why: why || "hidden" }); }
        if (why) this.log("picture: hidden (" + why + ")");
        return true;
    }

    _off() {
        this.layer.classList.remove("on");
        this.timer = null;
        const g = this.gen;
        setTimeout(() => { if (g === this.gen && !this.showing) this.img.removeAttribute("src"); }, FADE_MS + 50);
    }
}

module.exports = Picture;

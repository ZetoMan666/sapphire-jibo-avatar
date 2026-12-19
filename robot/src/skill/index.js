"use strict";
// Sapphire Avatar v2 - JiboWork skill (jibo SDK 15). Jibo becomes the avatar of whoever you talk to in Sapphire.
// The robot JOINS the Jibo Avatar plugin on the PC (lib/body_client.js); the PC never connects to the robot.
// v2 step 1 (2026-12-11): Jibo's eye on screen, find the PC, join, stay joined.
// v2 step 2 (2026-12-11): the light ring: color, glow, flicker, rainbow, off (lib/ring.js).
// v2 step 3 (2026-12-11): the eye: feelings, emoji, blink, on the screen channels only (lib/eye.js).
// v2 step 4 (2026-12-11): the ears: the microphone streams to the PC while the device's Ears are on (lib/mic.js).
// v2 step 5 (2026-12-11): the cameras: left live video, or left / right photo loops, to the PC (lib/camera.js).
// v2 step 6 (2026-12-11): the voice: her voice from Jibo's speaker (lib/speaker.js).
// v2 step 7 (2026-12-11): the body: jibo-diagnostics' motor spins, library gestures, look-at, home (lib/body.js). (v1 0.17.0 in JiboWork/backups/sapphire-avatar-v1-20261211).
// 2.11.0 (2026-12-15): turns are steps of his own look-at planner, from Jibo Services 0.8.1 (body "step"; one smooth move);
// every body answer says where he faces; Stop ends a look too; "where" asks without moving.
// 2.11.1 (2026-12-15): the ring as in Jibo Services: glow and flicker speed (period), recolor without a restart.
// 2.17.0 (2026-12-17): pictures the AI shows in the chat also appear on his screen for a while (lib/picture.js).
// 2.18.0 (2026-12-17): a picture can stay (hold) until the next, a hide or a tap; a tap is told to the plugin.
// 2.19.0 (2026-12-19): installs on any Jibo with SDK 15: his own laughs are sent to the plugin (lib/sounds.js), and the PC's
// address can be given when its announcement does not reach him (lib/body_client.js).
const jibo = require("jibo");
const BodyClient = require("./lib/body_client");
const Ring = require("./lib/ring");
const Eye = require("./lib/eye");
const Mic = require("./lib/mic");
const Camera = require("./lib/camera");
const Speaker = require("./lib/speaker");
const Body = require("./lib/body");
const Presence = require("./lib/presence");
const Touch = require("./lib/touch");
const Follow = require("./lib/follow");
const Picture = require("./lib/picture");
const sound = require("./lib/sounds");
const speaker = new Speaker((t) => remote(t));
const body = new Body(jibo, (t) => remote(t));
const VERSION = require("./package.json").version;

// ---- live conversation cues (v2 2.9.1, as v1 did them; user 2026-12-11: 2.9.0's ring and thinking eye stayed on):
// the wake word gets a solid blue ring, a soft chime and a blink; after that the ring is off again and a small text in
// the lower left says what he is doing (every ring use here fades off by itself: user 2026-12-11) ("Listening…", "Thinking…", "Using a tool…"), cleared when he speaks or the
// conversation ends. Error: red ring 2 s. m.ring / m.eye: the device's Light Ring / Eye switches. The text goes away
// once feelings drive his actions (user's plan).
// the animation library this skill plays from (jibo-anim-db-animations://): {file, md5} or {} when not found
const ANIMDB = (function () {
    const fs = require("fs"), path = require("path"), crypto = require("crypto");
    const tries = [];
    try { tries.push(require.resolve("jibo-anim-db-animations/animdb.json")); } catch (e) {}
    try { tries.push(path.join(path.dirname(require.resolve("./package.json")), "node_modules", "jibo-anim-db-animations", "animdb.json")); } catch (e) {}
    for (const file of tries) {
        try { return { file: file, md5: crypto.createHash("md5").update(fs.readFileSync(file)).digest("hex") }; } catch (e) {}
    }
    return {};
})();
const CUE_RGB = { listening: [0, 0.35, 1], thinking: [0.45, 0, 1], tool: [1, 0, 0.8], error: [1, 0, 0] };
let audioCtx = null;
function chime() {                                   // two soft notes (WebAudio, no files), from v1
    try { audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { return; }
    const t = audioCtx.currentTime;
    [[880, 0], [1320, 0.11]].forEach((n) => {
        const o = audioCtx.createOscillator(), g = audioCtx.createGain();
        o.frequency.value = n[0];
        g.gain.setValueAtTime(0, t + n[1]); g.gain.linearRampToValueAtTime(0.12, t + n[1] + 0.02);
        g.gain.linearRampToValueAtTime(0, t + n[1] + 0.22);
        o.connect(g); g.connect(audioCtx.destination); o.start(t + n[1]); o.stop(t + n[1] + 0.25);
    });
}
// ---- ready: a quick green ring once he has joined Sapphire AND his motors are indexed (as v1 did; user 2026-12-11)
const ready = { joined: false, indexed: false, shown: false };
function readyFlash() {
    if (ready.shown || !ready.joined || !ready.indexed) return;
    ready.shown = true;
    ring.play({ effect: "color", rgb: [0, 1, 0], seconds: 1.2 });
    eye.reset();
    remote("ready: joined and indexed (green ring)");
}
function talkText(t) { const el = document.getElementById("talk"); if (el) el.textContent = t || ""; }
function showCue(m) {
    const s = String(m.state || ""), ringOn = m.ring !== false, eyeOn = m.eye !== false;
    if (s === "listening") {
        if (m.first) {                                // the wake word: blue ring, chime, his eye reset, a blink
            if (ringOn) ring.play({ effect: "color", rgb: CUE_RGB.listening, seconds: 4 });   // fades off by itself
            chime();
            if (eyeOn) eye.reset().then(() => eye.blink()).catch(() => {});
        }                                             // listening again: the ring is left to a feeling still showing
        talkText("Listening…");
    } else if (s === "thinking" || s === "tool") {
        if (ringOn) ring.play({ effect: "off" });
        talkText(s === "tool" ? "Using a tool…" : "Thinking…");
    } else if (s === "error") {
        if (ringOn) ring.play({ effect: "color", rgb: CUE_RGB.error, seconds: 2 });
        talkText("");
    } else if (s === "off") {
        if (ringOn) ring.play({ effect: "off" });
        if (eyeOn) eye.reset();
        talkText("");
    } else throw new Error("no cue " + s);
}

const $ = (id) => document.getElementById(id);
let client = null, mic = null, camera = null;
const follow = new Follow(body, (m) => { if (client && client.joined) client.send(m); });      // tracking (lib/follow.js)
let touch = null;                                    // the head pads (lib/touch.js)
let picture = null;                                  // pictures from the chat over the eye (lib/picture.js)
const ring = new Ring((rgb) => { try { const p = jibo.expression.setLEDColor(rgb); if (p && p.catch) p.catch(() => {}); } catch (e) {} });

const eye = new Eye(jibo, (t) => remote(t));

// ------------------------------------------------------------------ diagnostics -> Sapphire's log
// Warnings and errors also go to the PC ("[JIBO] Black says: ..." in Sapphire's log), so problems can be read there.
const pendingLogs = [];
function remote(t) {
    t = String(t).slice(0, 2000);
    if (client && client.joined) { try { client.send({ type: "log", text: t }); return; } catch (e) {} }
    pendingLogs.push(t); if (pendingLogs.length > 30) pendingLogs.shift();
}
function flushLogs() { while (pendingLogs.length && client && client.joined) client.send({ type: "log", text: pendingLogs.shift() }); }
["warn", "error"].forEach((k) => {
    const orig = console[k].bind(console);
    console[k] = function () {
        orig.apply(null, arguments);
        try { remote(k + ": " + Array.prototype.map.call(arguments, (a) => (a && a.stack) ? a.stack : (typeof a === "object" ? JSON.stringify(a) : String(a))).join(" ")); } catch (e) {}
    };
});
window.addEventListener("error", (e) => remote("page error: " + (e.error && e.error.stack || e.message)));
window.addEventListener("unhandledrejection", (e) => remote("unhandled: " + (e.reason && e.reason.stack || e.reason)));

function status(text) { $("status").textContent = text || ""; }

// ------------------------------------------------------------------ requests from the PC
// Every request carries an id and gets exactly one answer.
function onRequest(m) {
    if (m.type === "hello") { client.reply(m.id, { version: VERSION }); return; }
    if (m.type === "animdb") {                     // the hub has not seen this library yet: send it once
        try { client.reply(m.id, { md5: ANIMDB.md5, text: require("fs").readFileSync(ANIMDB.file, "utf8") }); }
        catch (e) { client.fail(m.id, "no animation library: " + e.message); }
        return;
    }
    if (m.type === "sound") {                      // one of his own recordings, for the plugin to keep
        sound(ANIMDB.file, String(m.name || "")).then((r) => client.reply(m.id, r), (e) => client.fail(m.id, e.message));
        return;
    }
    if (m.type === "light") {
        try { ring.play(m); client.reply(m.id); } catch (e) { client.fail(m.id, e.message); }
        return;
    }
    if (m.type === "body") {
        const done = (r) => (r && r.ok === false ? client.fail(m.id, r.error || "the move failed") : client.reply(m.id, r));
        const bad = (e) => client.fail(m.id, e && e.message || String(e));
        if (m.action === "play") body.play(String(m.name || ""), m.speed).then(done, bad);
        else if (m.action === "gesture") body.gesture(String(m.path || ""), m.lead).then(done, bad);
        else if (m.action === "look") body.look(String(m.direction || "")).then(done, bad);
        else if (m.action === "lookat") body.lookAt(m.position).then(done, bad);
        else if (m.action === "turn") body.turn(String(m.direction || "")).then(done, bad);
        else if (m.action === "step") body.step(String(m.direction || ""), m.deg).then(done, bad);
        else if (m.action === "where") client.reply(m.id, { ok: true, where: body.where() });
        else if (m.action === "home") body.home().then(done, bad);
        else if (m.action === "stop") body.stop().then(done, bad);
        else if (m.action === "index") body.reindex().then(done, bad);
        else client.fail(m.id, "no body action " + m.action);
        return;
    }
    if (m.type === "volume") {
        // Jibo's own volume, 1-10 (SDK VolumePlugin: "Hey Jibo, volume 5" sets the same one; saved in his settings,
        // and it sets his master volume, so it covers her voice too). {set: n} changes it, with his little beep.
        const v = jibo.volume;
        if (!v || typeof v.currentVolume !== "number") { client.fail(m.id, "Jibo's volume control is not available"); return; }
        if (m.set === undefined || m.set === null) { client.reply(m.id, { volume: v.currentVolume }); return; }
        const want = Math.max(v.MIN_VOLUME || 1, Math.min(v.MAX_VOLUME || 10, Math.round(Number(m.set))));
        if (!(want > 0)) { client.fail(m.id, "volume is 1 to 10"); return; }
        if (want === v.currentVolume) { client.reply(m.id, { volume: want }); return; }
        let done = false;
        const finish = () => { if (done) return; done = true; v.removeListener("change", finish); client.reply(m.id, { volume: v.currentVolume }); };
        v.on("change", finish);
        setTimeout(finish, 2000);
        try { v.changeVolume("volumeToValue", want); } catch (e) { done = true; v.removeListener("change", finish); client.fail(m.id, e.message); }
        return;
    }
    if (m.type === "speak") {
        if (m.action === "stop") { client.reply(m.id, { stopped: speaker.stop() }); return; }
        const pcm = Buffer.from(m.pcm || "", "base64");
        if (!pcm.length) { client.fail(m.id, "no sound"); return; }
        talkText("");                                    // he speaks: "Thinking…" is over
        speaker.say(pcm, Number(m.rate) || 24000, !!m.wait, (r) => (r.ok ? client.reply(m.id, r) : client.fail(m.id, r.error)));
        return;
    }
    if (m.type === "camera") {
        camera.set(String(m.mode || "off"), m.size).then((r) => client.reply(m.id, r), (e) => client.fail(m.id, e.message));
        return;
    }
    if (m.type === "ears") {
        if (m.on) mic.start(); else mic.stop();
        client.reply(m.id);
        return;
    }
    if (m.type === "follow") { follow.set(m.on); client.reply(m.id); return; }
    if (m.type === "touch") {                        // the head pads: told while the device's Touch switch is on
        try { if (m.on) touch.start(); else touch.stop(); client.reply(m.id); } catch (e) { client.fail(m.id, e.message); }
        return;
    }
    if (m.type === "cue") {                          // a stage of a live conversation (plugin talk.py), shown at once
        try { showCue(m); client.reply(m.id); } catch (e) { client.fail(m.id, e.message); }
        return;
    }
    if (m.type === "picture") {                      // {images:[{data,type}], seconds} or {action:"hide"}
        if (m.action === "hide") { client.reply(m.id, { hidden: picture.hide("the PC asked") }); return; }
        picture.show(m).then((r) => (r.ok ? client.reply(m.id, r) : client.fail(m.id, r.error)), (e) => client.fail(m.id, e.message));
        return;
    }
    if (m.type === "eye") {
        const act = m.action === "play" ? eye.play(m.path, m.out, Number(m.hold) || 0) : m.action === "blink" ? eye.blink()
            : m.action === "stop" ? eye.stop() : Promise.resolve({ ok: false, error: "no eye action " + m.action });
        act.then((r) => (r.ok ? client.reply(m.id) : client.fail(m.id, r.error)), (e) => client.fail(m.id, e.message));
        return;
    }
    client.fail(m.id, "Sapphire Avatar " + VERSION + " cannot do '" + m.type + "' yet.");
}

// ------------------------------------------------------------------ start
jibo.init({ display: "face" }, (err) => {
    if (err) console.error("jibo.init failed: " + (err.stack || err));
    client = new BodyClient({ version: VERSION, animdb: ANIMDB.md5, has: ["light", "face", "mic", "camera", "speaker", "ptz", "step", "touch", "follow", "lead", "photo_full", "picture", "picture_hold", "sounds"] });
    picture = new Picture((t) => remote(t), (m) => { if (client.joined) client.send(m); });
    touch = new Touch(jibo, (m) => { if (client.joined) client.send(m); });
    camera = new Camera(client, (t) => remote(t));
    // what stirs around him and who is in front of him (v2 step 12): to the plugin, which decides what he does
    const presence = new Presence();
    const rel = (a) => { const g = body && body.gaze ? body.gaze.yaw : 0; let d = a - g; while (d > Math.PI) d -= 2 * Math.PI; while (d < -Math.PI) d += 2 * Math.PI; return +d.toFixed(3); };
    presence.on("stir", (s) => { if (client.joined) client.send(Object.assign({ type: "stir", rel: rel(s.bearing) }, s)); });
    presence.on("change", (p) => { if (client.joined) client.send(Object.assign({ type: "presence" }, p)); });
    presence.on("frame", (doc) => follow.frame(doc));
    presence.on("log", (t) => remote(t));
    client.on("joined", () => presence.resend());
    presence.start();
    mic = new Mic(client, (t) => remote(t));
    client.on("log", (t) => console.log("[avatar] " + t));
    client.on("status", (s) => {
        // lower left, where the conversation's Listening…/Thinking… go (user 2026-12-11)
        talkText(s === "joined" ? "" : s === "connecting" ? "Joining Sapphire Plugin…" : "Looking for Sapphire Plugin…");
        $("hub").textContent = s === "joined" ? "Sapphire " + client.hub : "";
    });
    client.on("joined", () => { remote("Sapphire Avatar " + VERSION + " joined"); flushLogs(); ready.joined = true; readyFlash(); });
    client.on("left", () => { picture.hide(); ring.play({ effect: "off" }); eye.stop(); mic.stop(); touch.stop(); follow.set(false); camera.stopNow(); speaker.stop(); body.cut(); });   // the PC is gone: nothing left on
    client.on("request", onRequest);
    window.addEventListener("beforeunload", () => { ring.play({ effect: "off" }); eye.cut(); mic.stop(); touch.stop(); camera.stopNow(); speaker.stop(); body.cut(); client.stop(); });
    client.start();
    // like jibo-diagnostics: index the motors at launch, so the body is ready at once
    Promise.resolve(body.wake()).then(() => { ready.indexed = true; readyFlash(); }, () => {});
});

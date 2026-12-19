"use strict";
// Jibo's own laughs and sad sounds, for the plugin (2.19.0, 2026-12-19). They are in his animation library on every
// robot, as .m4a; the plugin asks for each one once and mixes them into what he says (plugin sounds.py). Decoded here
// with WebAudio, as his SDK does for every sound he plays, to S16LE mono 24 kHz. Nothing is played.
const fs = require("fs"), path = require("path");
const RATE = 24000;
const FILES = {
    laugh1: "audio/ssa/SSA_0044.m4a", laugh2: "audio/ssa/SSA_0126.m4a", giggle: "audio/emotional_intent/ei_giggle_01.m4a",
    sad1: "audio/ssa/SSA_0014.m4a", sad2: "audio/emotional_intent/ei_sad.m4a"
};

// animdbFile: his animation library's animdb.json; the sounds are beside it. Resolves {rate, pcm: base64}
module.exports = function sound(animdbFile, name) {
    if (!Object.prototype.hasOwnProperty.call(FILES, name)) return Promise.reject(new Error("no sound " + name));
    if (!animdbFile) return Promise.reject(new Error("no animation library"));
    return new Promise((resolve, reject) => {
        const data = fs.readFileSync(path.join(path.dirname(animdbFile), FILES[name]));
        const whole = new Uint8Array(data).buffer;           // a copy of its own: a small Buffer shares a larger one
        const Offline = window.OfflineAudioContext || window.webkitOfflineAudioContext;
        new Offline(1, 1, RATE).decodeAudioData(whole, (sound) => {
            const n = sound.length, chans = sound.numberOfChannels, out = Buffer.alloc(n * 2), all = [];
            for (let c = 0; c < chans; c++) all.push(sound.getChannelData(c));
            for (let i = 0; i < n; i++) {
                let v = 0;
                for (let c = 0; c < chans; c++) v += all[c][i];
                out.writeInt16LE(Math.max(-32768, Math.min(32767, Math.round(v / chans * 32767))), i * 2);
            }
            resolve({ rate: Math.round(sound.sampleRate), pcm: out.toString("base64") });
        }, () => reject(new Error("could not decode " + FILES[name])));
    });
};

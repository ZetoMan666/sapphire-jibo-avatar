// Her voice from Jibo's speaker (robot side). Node 6.9 (ES2015). v2 step 6 (2026-12-11).
// Sentences arrive as {type:'speak', rate, pcm (base64 S16LE mono), wait}; they are queued back to back into one
// aplay -D MediaOut, which closes IDLE_MS after the last sentence ends.
//   wait false: answered as soon as the sentence is queued, with {seconds}
//   wait true:  answered when the sentence is AHEAD_MS from its end, so Sapphire's next sentence is already there
//               when this one finishes (her replies, sentence by sentence)
// stop(): cuts at once; every sentence still waiting is answered {stopped: true}.
// Reused from v1 (JiboWork/backups/sapphire-avatar-v1-20261211/skill-sapphire-avatar/lib/body_client.js).
'use strict';
var childProcess = require('child_process');

var IDLE_MS = 2500;
var AHEAD_MS = 1000;
var START_MS = 120;          // aplay's own start-up

function killHard(child) {
    if (!child) return;
    try { child.kill('SIGTERM'); } catch (e) {}
    setTimeout(function () { try { child.kill('SIGKILL'); } catch (e) {} }, 500);
}

class Speaker {
    constructor(log) {
        this.log = log || function () {};
        this.player = null; this.rate = 0;
        this.queueEnd = 0;
        this.waiting = [];           // {timer, done}
        this.idle = null;
    }

    speaking() { return this.queueEnd > Date.now(); }

    ensure(rate) {
        if (this.player && this.rate === rate) return this.player;
        this.close(true);
        var self = this, said = '';
        var p = this.player = childProcess.spawn('aplay', ['-q', '-D', 'MediaOut', '-f', 'S16_LE', '-r', String(rate),
            '-c', '1', '-t', 'raw', '--buffer-time=200000', '--period-time=40000'], { stdio: ['pipe', 'ignore', 'pipe'] });
        this.rate = rate;
        p.on('error', function (e) { self.log('speaker failed to start: ' + e.message); });
        p.stdin.on('error', function () {});
        p.stderr.on('data', function (d) { said = (said + d).slice(-300); });
        p.on('exit', function (code, sig) {
            if (self.player === p) { self.player = null; self.rate = 0; }
            if (said.trim()) self.log('speaker said: ' + said.trim() + ' (' + (code === null ? sig : code) + ')');
        });
        return p;
    }

    close(hard) {
        var p = this.player;
        this.player = null; this.rate = 0;
        if (!p) return;
        if (hard) killHard(p); else { try { p.stdin.end(); } catch (e) {} }
    }

    // done(result) is called once: queued / nearly played / stopped
    say(pcm, rate, wait, done) {
        var self = this, now = Date.now();
        var ms = pcm.length / 2 / rate * 1000;
        if (this.player && this.rate !== rate && this.speaking()) {
            this.stop();                                       // another rate mid-reply: start clean
            now = Date.now();
        }
        var startAt = Math.max(now + START_MS, this.queueEnd);
        this.queueEnd = startAt + ms;
        clearTimeout(this.idle);
        try { this.ensure(rate).stdin.write(pcm); }
        catch (e) { this.queueEnd = 0; return done({ ok: false, error: 'speaker: ' + e.message }); }
        var seconds = Math.round(ms) / 1000;
        if (!wait) done({ ok: true, seconds: seconds });
        else {
            var entry = { done: done };
            entry.timer = setTimeout(function () {
                self.waiting = self.waiting.filter(function (e) { return e !== entry; });
                done({ ok: true, seconds: seconds });
            }, Math.max(0, this.queueEnd - now - AHEAD_MS));
            this.waiting.push(entry);
        }
        this.idle = setTimeout(function () { self.close(false); }, this.queueEnd - now + IDLE_MS);
    }

    stop() {
        var was = this.speaking() || this.waiting.length > 0;
        this.queueEnd = 0;
        clearTimeout(this.idle);
        var w = this.waiting; this.waiting = [];
        w.forEach(function (e) { clearTimeout(e.timer); e.done({ ok: true, stopped: true }); });
        this.close(true);
        return was;
    }
}

module.exports = Speaker;

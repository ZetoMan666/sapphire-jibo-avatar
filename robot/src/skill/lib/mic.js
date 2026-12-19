// Jibo's microphone to the PC (robot side), while the device's Ears are on. Node 6.9 (ES2015).
// Its own connection to the hub: "JIBOBODY 1 mic <key>\n", then raw S16LE mono 16 kHz without end. Recorded with
// arecord from ALSA's as_sink (2 channels; channel 0 is kept), as v1 did (the skill user needs as_sink access:
// /etc/asound.conf as_sink gets ipc_gid audio + ipc_perm 0660 from the installer; until then arecord says
// "unable to open slave" or "Permission denied" and nothing is heard).
// Reused from v1 (JiboWork/backups/sapphire-avatar-v1-20261211/skill-sapphire-avatar/lib/body_client.js).
'use strict';
var net = require('net');
var childProcess = require('child_process');

var RETRY_MS = 2000;
var MAX_QUEUED = 64000;          // bytes waiting to be sent: past this, sound is dropped (never a growing delay)

function killHard(child) {
    if (!child) return;
    try { child.kill('SIGTERM'); } catch (e) {}
    setTimeout(function () { try { child.kill('SIGKILL'); } catch (e) {} }, 500);
}

class Mic {
    constructor(client, log) {
        this.client = client;            // BodyClient: hub, port, key
        this.log = log || function () {};
        this.on = false;
        this.sock = null; this.rec = null; this.retry = null;
    }

    start() {
        this.on = true;
        if (this.sock) return;
        var self = this;
        var c = this.client;
        if (!c.hub) return;
        var sock = this.sock = net.connect(c.port, c.hub);
        sock.setNoDelay(true);
        sock.write('JIBOBODY 1 mic ' + c.key + '\n');
        sock.on('connect', function () { self.log('microphone stream open'); self.startRec(); });
        sock.on('error', function (e) { self.log('microphone socket: ' + e.message); });
        sock.on('close', function () {
            if (self.sock !== sock) return;
            self.sock = null; self.stopRec();
            if (self.on && c.joined) self.retry = setTimeout(function () { self.start(); }, RETRY_MS);
        });
    }

    stop() {
        this.on = false;
        clearTimeout(this.retry);
        this.stopRec();
        var s = this.sock; this.sock = null;
        if (s) { try { s.destroy(); } catch (e) {} }
    }

    startRec() {
        var self = this;
        if (this.rec) return;
        var rec = this.rec = childProcess.spawn('arecord', ['-q', '-D', 'as_sink', '-f', 'S16_LE', '-r', '16000', '-c', '2',
            '-t', 'raw', '--buffer-time=80000', '--period-time=20000'], { stdio: ['ignore', 'pipe', 'pipe'] });
        var odd = null, said = '';
        rec.stdout.on('data', function (d) {
            if (odd) { d = Buffer.concat([odd, d]); odd = null; }
            var whole = d.length - d.length % 4;
            if (whole < d.length) odd = d.slice(whole);
            var out = Buffer.alloc(whole / 2);
            for (var i = 0, o = 0; i < whole; i += 4, o += 2) { out[o] = d[i]; out[o + 1] = d[i + 1]; }   // channel 0
            var s = self.sock;
            if (s && !s.destroyed && s.bufferSize < MAX_QUEUED) s.write(out);
        });
        rec.stderr.on('data', function (d) { said = (said + d).slice(-300); });
        rec.on('error', function (e) { self.log('arecord failed to start: ' + e.message); });
        rec.on('exit', function (code, sig) {
            if (self.rec !== rec) return;
            self.rec = null;
            var closed = /IPC semaphore|Permission denied/.test(said);    // sound service still runs with the old permission
            if (closed && !self.told) self.log('microphone: not allowed yet. Restart Jibo once; if it stays, run the installer again');
            if (!closed) self.log('microphone stopped (' + (code === null ? sig : code) + ')' + (said.trim() ? ': ' + said.trim() : ''));
            self.told = closed;
            if (self.sock && self.on) setTimeout(function () { if (self.sock && !self.rec && self.on) self.startRec(); }, RETRY_MS);
        });
    }
    stopRec() { var r = this.rec; this.rec = null; killHard(r); }
}

module.exports = Mic;

// Jibo Avatar client (robot side), used by the Sapphire Avatar skill. Node 6.9 (ES2015, no async/await).
// The robot JOINS the Jibo Avatar plugin on the PC (sapphire/user/plugins/jibo/jibo_hub.py); the PC never connects
// to the robot. The plugin announces itself with a UDP beacon on 47474: {"sapphirebody": 1, "port": 8797}; the
// sender's address is the PC.
//   control  "JIBOBODY 1 control" then JSON lines both ways:
//            robot -> PC  join {key, name, has, version}, ping (every 10 s), log {text}, result {id, ok, ...}
//            PC -> robot  joined {hub, device}, pong, requests with an id (emitted as 'request')
// 2.19.0 (2026-12-19): some home networks do not pass the announcement on. Then the installer can write the PC's address
// to /var/jibo/sapphire-avatar.json ({"pc": "192.168.1.20"} or "192.168.1.20:8797"); it is used only when no
// announcement was heard for FIXED_AFTER_MS, and an announcement still wins. Without a port both are tried in turn:
// 8797 (the plugin) and 8798 (its Windows bridge, for a Sapphire inside WSL).
// v2 step 1 (2026-12-11): joining only; microphone and speaker come in later steps (v1 code in
// JiboWork/backups/sapphire-avatar-v1-20261211/skill-sapphire-avatar/lib/body_client.js).
'use strict';
var net = require('net'), fs = require('fs'), os = require('os'), dgram = require('dgram');
var EventEmitter = require('events');

var BEACON_PORT = 47474;
var RETRY_MS = 3000;
var PING_MS = 10000;
var FIXED_FILE = '/var/jibo/sapphire-avatar.json', FIXED_AFTER_MS = 8000, FIXED_PORTS = [8797, 8798];

function readJson(file) { try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { return {}; } }

function fixedPc() {
    var m = /^\s*([A-Za-z0-9.\-]+)(?::(\d{1,5}))?\s*$/.exec(String(readJson(FIXED_FILE).pc || ''));
    return m ? { host: m[1], ports: m[2] ? [Number(m[2])] : FIXED_PORTS } : null;
}

function identity() {
    // Skills run as jibo-skill: credentials.json is readable, identity.json is not; the hostname is the robot's name.
    var cred = readJson('/var/jibo/credentials.json'), id = readJson('/var/jibo/identity.json');
    return { key: cred.accessKeyId || id.serial_number || os.hostname(), name: id.name || os.hostname() || 'Jibo' };
}

class BodyClient extends EventEmitter {
    constructor(options) {
        super();
        this.options = options || {};
        var me = identity();
        this.key = me.key; this.name = me.name;
        this.version = this.options.version || '?';
        this.has = this.options.has || [];
        this.hub = null; this.port = 8797;
        this.sock = null; this.joined = false; this.closed = false; this.started = false;
        this.ping = null; this.retry = null;
        this.fixed = fixedPc(); this.byFixed = false; this.tries = 0;      // the PC's address from the file, if any
        this.listenBeacon();
    }
    log(t) { this.emit('log', t); }

    listenBeacon() {
        var self = this;
        try {
            var sock = this.beacon = dgram.createSocket({ type: 'udp4', reuseAddr: true });
            sock.on('message', function (msg, rinfo) {
                var b;
                try { b = JSON.parse(msg.toString()); } catch (e) { return; }     // other beacons share this port
                if (!b || !b.sapphirebody) return;
                var port = b.port || 8797;
                self.byFixed = false;                                    // heard: the announcement is the truth now
                if (rinfo.address === self.hub && port === self.port) return;
                self.log('Sapphire announced at ' + rinfo.address + ':' + port);
                self.hub = rinfo.address; self.port = port;
                if (self.sock && !self.joined) self.sock.destroy();                 // was trying an old address
                if (self.started && !self.sock && !self.closed) { clearTimeout(self.retry); self.start(); }
            });
            sock.on('error', function (e) { self.log('beacon: ' + e.message); });
            sock.bind(BEACON_PORT);
        } catch (e) { this.log('beacon listen failed: ' + e.message); }
    }

    start() {
        var self = this;
        this.started = true;
        if (!this.hub) {                                                // the beacon starts us
            this.emit('status', 'looking');
            if (this.fixed) this.retry = setTimeout(function () {
                if (self.closed || self.hub) return;
                self.log('no announcement heard: trying ' + self.fixed.host);
                self.byFixed = true; self.hub = self.fixed.host;
                self.start();
            }, FIXED_AFTER_MS);
            return;
        }
        if (this.byFixed) this.port = this.fixed.ports[this.tries++ % this.fixed.ports.length];
        this.emit('status', 'connecting');
        var buf = '';
        var sock = this.sock = net.connect(this.port, this.hub);
        sock.setNoDelay(true);
        sock.on('connect', function () {
            sock.write('JIBOBODY 1 control\n');
            self.send({ type: 'join', key: self.key, name: self.name, has: self.has, version: self.version,
                        animdb: self.options.animdb || null });      // 2.16.0: md5 of his animation library
        });
        sock.on('data', function (d) {
            buf += d.toString();
            var i;
            while ((i = buf.indexOf('\n')) >= 0) {
                var line = buf.slice(0, i); buf = buf.slice(i + 1);
                if (!line) continue;
                var m;
                try { m = JSON.parse(line); } catch (e) { self.log('bad message: ' + e.message); continue; }
                try { self.onMessage(m); } catch (e) { self.log('message failed: ' + e.stack); }
            }
        });
        sock.on('error', function (e) { self.log('hub: ' + e.message); });
        sock.on('close', function () {
            clearInterval(self.ping); self.sock = null;
            var was = self.joined; self.joined = false;
            if (was && self.byFixed) self.tries--;                      // it worked: the same port again
            if (was) self.emit('left');
            self.emit('status', 'looking');
            if (!self.closed) self.retry = setTimeout(function () { self.start(); }, RETRY_MS);
        });
        clearInterval(this.ping);
        this.ping = setInterval(function () { self.send({ type: 'ping' }); }, PING_MS);
    }
    stop() {
        this.closed = true; clearTimeout(this.retry); clearInterval(this.ping);
        if (this.sock) this.sock.destroy();
        if (this.beacon) { try { this.beacon.close(); } catch (e) {} }
    }
    send(msg) { if (this.sock && !this.sock.destroyed) this.sock.write(JSON.stringify(msg) + '\n'); }
    reply(id, body) { this.send(Object.assign({ type: 'result', id: id, ok: true }, body || {})); }
    fail(id, error) { this.send({ type: 'result', id: id, ok: false, error: String(error) }); }

    onMessage(m) {
        if (m.type === 'pong') return;
        if (m.type === 'joined') {
            this.joined = true;
            this.log('joined Sapphire at ' + this.hub + ' (hub ' + m.hub + ')');
            this.emit('joined', m); this.emit('status', 'joined');
            return;
        }
        if (m.id !== undefined) { this.emit('request', m); return; }        // the skill answers with reply/fail
        this.log('unknown message ' + m.type);
    }
}

module.exports = BodyClient;

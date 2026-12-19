// Jibo's cameras to the PC (robot side). Node 6.9 (ES2015). v2 step 5 (2026-12-11).
// Modes, one at a time (set(mode)):
//   live   the LEFT camera's live video: POST 127.0.0.1:8486/media/streaming/start {enable, ip 127.0.0.1, port 5000},
//          then TCP 127.0.0.1:5000 (WebM VP8 720p) relayed byte for byte to the hub: "JIBOBODY 1 cam <key> webm"
//          2018 software (SDK 13) has no streaming (HTTP 404): there live is the left photo loop (2.19.2, 2026-12-19)
//   left   photo loop from the left camera  } POST /media/photo {camera, type 1 = 640x360 preview, filters []} then
//   right  photo loop from the right camera } GET /media/photo?id=; sent as "JIBOBODY 1 cam <key> jpeg": frames of
//          4-byte big-endian length + JPEG. 2.15.1 (2026-12-16): the next photo only after the last one is here. Taken while it
//          still downloaded, full size photos were twice all lost for seconds, and nothing said so.
//   off
// size given ('half' / 'full'): ONE picture, then no more photos until the next set().
// size 'full' (2.15.0, 2026-12-16): type 2 = 1280x720 photos, for reading and small things; else type 1.
// The media service (lps, :8486) runs ONE job at a time; a second one at once crashed it (2026-12-09). So every
// switch waits for a photo in flight, stops the stream (POST /media/streaming/control {}, harmless when idle) and
// gives the service STOP_GAP_MS before the next job. The camera never streams anywhere but this robot's own
// 127.0.0.1 and the hub. Reused from jibo-call (JiboWork/localserver/robot/call_client.js).
'use strict';
var net = require('net'), http = require('http');

var STREAM_PORT = 5000;
var STOP_GAP_MS = 1500;
var PHOTO_CAMERA = { left: 0, right: 1 };

function local(method, path, body, cb) {
    var data = body ? JSON.stringify(body) : null;
    var req = http.request({ host: '127.0.0.1', port: 8486, path: path, method: method,
        headers: data ? { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) } : {} }, function (res) {
        var chunks = [];
        res.on('data', function (d) { chunks.push(d); });
        res.on('end', function () {
            if (res.statusCode >= 300) return cb(new Error('HTTP ' + res.statusCode));
            cb(null, Buffer.concat(chunks));
        });
    });
    req.on('error', cb);
    req.setTimeout(8000, function () { req.abort(); });
    req.end(data || undefined);
}

class Camera {
    constructor(client, log) {
        this.client = client;            // BodyClient: hub, port, key
        this.log = log || function () {};
        this.mode = 'off';
        this.token = null;               // the running job; a new set() replaces it
        this.streaming = false;          // the media service streams (live)
        this.noStream = false;           // this Jibo's media service cannot stream: live = photos
        this.photoBusy = false;          // a photo is being taken
        this.socks = [];
        this.frames = 0;
    }

    set(mode, size) {
        if (['off', 'live', 'left', 'right'].indexOf(mode) < 0) return Promise.reject(new Error('no camera mode ' + mode));
        var self = this, token = this.token = {};
        this.mode = mode;
        this.closeSocks();
        return new Promise(function (resolve) {
            (function go() {                                     // one job at a time
                if (token !== self.token) return resolve({ ok: true, note: 'replaced' });
                if (self.photoBusy) return setTimeout(go, 100);
                var next = function () {
                    if (token !== self.token) return resolve({ ok: true, note: 'replaced' });
                    if (mode === 'off') return resolve({ ok: true });
                    if (mode === 'live') self.startLive(token); else self.startPhotos(token, PHOTO_CAMERA[mode], size === 'full' ? 2 : 1, !!size);
                    resolve({ ok: true });
                };
                if (self.streaming || (mode === 'live' && !self.noStream)) {
                    self.streaming = false;
                    local('POST', '/media/streaming/control', {}, function () { setTimeout(next, STOP_GAP_MS); });
                } else setTimeout(next, 200);
            })();
        });
    }

    off() { return this.set('off'); }

    upSocket(kind) {
        var c = this.client;
        var s = net.connect(c.port, c.hub);
        s.setNoDelay(true);
        s.write('JIBOBODY 1 cam ' + c.key + ' ' + kind + '\n');
        s.on('error', function () {});
        this.socks.push(s);
        return s;
    }
    closeSocks() { this.socks.forEach(function (s) { try { s.destroy(); } catch (e) {} }); this.socks = []; }

    startLive(token) {
        var self = this;
        if (this.noStream) return this.startPhotos(token, PHOTO_CAMERA.left, 1, false);
        local('POST', '/media/streaming/start', { enable: true, ip: '127.0.0.1', port: String(STREAM_PORT) }, function (err) {
            if (token !== self.token) return;
            if (err && err.message === 'HTTP 404') {
                self.noStream = true;
                self.log('camera: this Jibo has no live video: photos one after another instead');
                return self.startPhotos(token, PHOTO_CAMERA.left, 1, false);
            }
            if (err) { self.log('camera: live video did not start: ' + err.message); return; }
            self.streaming = true;
            var tries = 0;
            (function open() {
                if (token !== self.token) return;
                var cam = net.connect(STREAM_PORT, '127.0.0.1');
                cam.on('error', function () {
                    cam.destroy();
                    if (token !== self.token) return;
                    if (++tries < 20) return setTimeout(open, 250);
                    self.log('camera: the live video never opened');
                });
                cam.on('connect', function () {
                    var up = self.upSocket('webm');
                    self.socks.push(cam);
                    cam.pipe(up);
                    up.on('close', function () { cam.destroy(); });
                    cam.on('close', function () { up.end(); });
                });
            })();
        });
    }

    startPhotos(token, camera, type, one) {
        var self = this, fails = 0, lost = 0;
        var up = this.upSocket('jpeg');
        var take = function () {
            if (token !== self.token) return;
            if (self.photoBusy) return setTimeout(take, 50);
            self.photoBusy = true;
            local('POST', '/media/photo', { camera: camera, type: type, filters: [] }, function (err, buf) {
                if (token !== self.token) { self.photoBusy = false; return; }
                var id = null;
                if (!err) { try { id = JSON.parse(buf.toString()).id; } catch (e) { err = new Error('bad photo reply'); } }
                if (!id) {
                    self.photoBusy = false;
                    self.log('camera: photo failed: ' + (err ? err.message : 'no id'));
                    if (++fails > 5) { self.log('camera: photos given up'); return; }
                    return setTimeout(take, 1000);
                }
                fails = 0;
                fetch(id);
            });
        };
        var fetch = function (id) {
            local('GET', '/media/photo?id=' + encodeURIComponent(id), null, function (err, jpeg) {
                self.photoBusy = false;
                if (token !== self.token || up.destroyed) return;
                if (err || !jpeg || !jpeg.length) {
                    if (++lost <= 3) self.log('camera: photo taken but not received: ' + (err ? err.message : 'empty'));
                    return setTimeout(take, 300);
                }
                lost = 0;
                if (up.bufferSize > 300000) return setTimeout(take, 100);    // the PC link is backed up: skip this picture
                var head = Buffer.alloc(4); head.writeUInt32BE(jpeg.length, 0);
                up.write(head); up.write(jpeg);
                self.frames++;
                if (!one) take();
            });
        };
        take();
    }

    // the page is closing: stop at once, without waiting for anything
    stopNow() {
        this.token = null; this.mode = 'off';
        this.closeSocks();
        if (this.streaming) { this.streaming = false; local('POST', '/media/streaming/control', {}, function () {}); }
    }
}

module.exports = Camera;

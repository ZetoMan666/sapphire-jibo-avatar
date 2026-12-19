// Jibo's look-at "base heading", read from his animation service (robot side). Node 6.9. v2 2026-12-11.
// WHY: in Jibo's animations the pelvis channel is counted FROM this heading (head and torso are absolute), and every
// look-at moves it. A turn written from the plain pelvis angle jumped after a Look (user 2026-12-11). The user chose
// to read the heading the way v1 did (JiboWork/backups/sapphire-avatar-v1-20261211/skill-sapphire-avatar/lib/teach.js).
// HOW (read only): the animation service (jibo-ssm) has a Node inspector on 127.0.0.1:10224. The heading lives in a
// LookatBlendGenerator that is not reachable by name, so ONCE a breakpoint inside its per-frame getDOFState catches
// `this` as global.__jlb (then the breakpoint is removed at once and the service resumed; 8 s guard). After that,
// heading() just evaluates one expression. The line number belongs to the 2019 file (SSM 16): when that line is not the
// expected one (other software), nothing is caught and heading() stays null, so a turn after a look may jump a little.
'use strict';
var http = require('http'), fs = require('fs');
var WS = null; try { WS = require('ws'); } catch (e) {}

var INSPECTOR = 'http://127.0.0.1:10224/json';
var HEADING_FILE = '/usr/local/bin/jibo-ssm/node_modules/animation-utilities/lib/animation-utilities.js';
var HEADING_LINE = 3728;                                  // 0-based: inside LookatBlendGenerator.getDOFState

// is the breakpoint line really the one inside getDOFState? Never stop his animation service anywhere else.
function lineFits() {
    try { return /_currentBaseBlendMode/.test(fs.readFileSync(HEADING_FILE, 'utf8').split('\n')[HEADING_LINE]); }
    catch (e) { return false; }
}

function inspectorUrl(cb) {
    http.get(INSPECTOR, function (r) {
        var b = ''; r.on('data', function (d) { b += d; });
        r.on('end', function () {
            var url = null; try { url = JSON.parse(b)[0].webSocketDebuggerUrl || null; } catch (e) {}
            cb(url ? null : new Error('inspector busy or not found'), url);
        });
    }).on('error', function (e) { cb(e); });
}

// Node 6's inspector takes ONE connection at a time: every use goes through this lane, one after another.
var lane = Promise.resolve();
function inLane(task) {
    var run = lane.then(task, task);
    lane = run.then(function () {}, function () {});
    return run;
}

function rawEval(js) {
    return new Promise(function (resolve, reject) {
        if (!WS) return reject(new Error('no websocket library'));
        inspectorUrl(function (err, url) {
            if (err) return reject(err);
            var ws, done = false;
            try { ws = new WS(url); } catch (e) { return reject(e); }
            var fin = function (e, v) { if (done) return; done = true; try { ws.close(); } catch (x) {} e ? reject(e) : resolve(v); };
            ws.on('open', function () { ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression: js, returnByValue: true } })); });
            ws.on('message', function (m) {
                var d = JSON.parse(m); if (d.id !== 1) return;
                var res = d.result || {};
                if (res.exceptionDetails) fin(new Error(JSON.stringify(res.exceptionDetails).slice(0, 300)));
                else fin(null, res.result && res.result.value);
            });
            ws.on('error', function (e) { fin(e); });
            setTimeout(function () { fin(new Error('inspector timeout')); }, 5000);
        });
    });
}
function evaluate(js) { return inLane(function () { return rawEval(js); }); }

var grabbing = null;
// catch the generator once (needs frames running: call it after the motors are awake); resolves true / false
function grab() {
    if (grabbing) return grabbing;
    grabbing = evaluate('!!global.__jlb').then(function (have) {
        if (have) return true;
        if (!lineFits()) return false;
        return inLane(function () {
            return new Promise(function (laneDone) {
                inspectorUrl(function (err, url) {
                    if (err) return laneDone(false);
                    var ws, id = 0, bp = null, done = false, caught = false;
                    try { ws = new WS(url); } catch (e) { return laneDone(false); }
                    var send = function (method, params) { try { ws.send(JSON.stringify({ id: ++id, method: method, params: params || {} })); } catch (e) {} };
                    var finish = function () {
                        if (done) return; done = true;
                        if (bp) send('Debugger.removeBreakpoint', { breakpointId: bp });
                        send('Debugger.resume'); send('Debugger.disable');
                        setTimeout(function () { try { ws.close(); } catch (e) {} laneDone(caught); }, 300);
                    };
                    ws.on('open', function () { send('Debugger.enable'); send('Debugger.setBreakpointByUrl', { lineNumber: HEADING_LINE, url: HEADING_FILE }); });
                    ws.on('message', function (m) {
                        var d = JSON.parse(m);
                        if (d.result && d.result.breakpointId) bp = d.result.breakpointId;
                        if (d.method === 'Debugger.paused' && !done) {
                            send('Debugger.evaluateOnCallFrame', { callFrameId: d.params.callFrames[0].callFrameId, expression: 'global.__jlb = this, 1' });
                            caught = true;
                            finish();
                        }
                    });
                    ws.on('error', function () { finish(); });
                    setTimeout(finish, 8000);                 // never leave a breakpoint behind
                });
            });
        });
    }).then(function (ok) { grabbing = null; return !!ok; }, function () { grabbing = null; return false; });
    return grabbing;
}

// the heading now, radians, or null when it cannot be read
function heading() {
    return evaluate('global.__jlb ? (global.__jlb._currentBaseBlendMode === "RELATIVE_TO_CURRENT" ? global.__jlb._currentBaseHeading : global.__jlb._targetBaseHeading) : null')
        .then(function (v) { return (typeof v === 'number' && isFinite(v)) ? v : null; }, function () { return null; });
}

module.exports = { grab: grab, heading: heading };

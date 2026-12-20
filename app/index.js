// Jibo Avatar page (Sapphire Apps): test Jibo's parts by hand. v2 step 2 (2026-12-11): the Light Ring;
// v2 step 3: the Eye (feelings, emoji, blink: screen only, never a motor).
// v2 step 4: the Ears (live microphone level and wake word score; read-only, polled only while the tab is in view).
// v2 step 7: the Body (jibo-diagnostics' motor spins at a capped speed, Jibo's own gestures and look-at, Home, Stop).
// He stays where the last command left him (Stop too); Home, or leaving / closing / hiding the page or switching tabs,
// brings him back to center (user rules 2026-12-11; the plugin does the going home when the test ends).
// v2 step 6: the Voice (her own voice from Jibo's speaker; Stop, or leaving the page, cuts it).
// v2 step 5: the Cameras (left live video on/off, one left or right photo; one at a time, Jibo's media service runs one job).
// The bottom line shows the plugin's version and that of the skill on the picked Jibo (2.59.4, user). PAGE_VERSION is the
// tooltip on it: Sapphire and the browser keep this script once loaded, so after an update the
// page needs a hard refresh (Ctrl+Shift+R) - the number tells which copy is on screen.
const PAGE_VERSION = '2.19.1';
// A test runs only while this page is open AND looked at. It ends when you
//   - leave the page (Sapphire calls cleanup)          - switch this page's own tabs
//   - switch browser tabs or minimise (visibilitychange) - close the window (pagehide)
// and, as a backstop, when the page misses its check-ins: it checks in every 2 s and the plugin ends a test after
// 5 s without one (routes/test.py, jibo_hub.Hub.test_*). The robot stays dark after a test.
const API = '/api/plugin/jibo/test/';
const ALIVE_MS = 2000;
const SEND_GAP_MS = 120;          // slider drags: at most one change sent this often

let root = null, aliveTimer = null, pollTimer = null, sendTimer = null, testing = false, lastSent = 0;
let devices = [], device = '', tab = 'ring', eyeWords = null, eyeWordsOf = '', idlePick = '', idleBody = true;
const eyeLast = {};              // 'f:happy' / 'e:pizza' -> the version played last (1-based); the badge shows it (user 2026-12-11)
const ring = { effect: '', hex: '#3d7bff' };      // '' = off

function get(path, params) {
    const q = params ? '?' + new URLSearchParams(params).toString() : '';
    return fetch(API + path + q, { credentials: 'same-origin', cache: 'no-store' })
        .then(r => r.json().then(j => (r.ok ? j : Promise.reject(new Error(j.error || ('HTTP ' + r.status))))));
}

function stopTest(why, closing) {
    stepHeld = null;                       // a held Turn button must not go on after the test
    ringGen++;
    clearTimeout(sendTimer); sendTimer = null;
    if (!testing) return;
    testing = false;
    clearInterval(aliveTimer); aliveTimer = null;
    const q = '?' + new URLSearchParams({ why }).toString();
    if (closing) { try { fetch(API + 'stop' + q, { credentials: 'same-origin', keepalive: true }); } catch (e) {} }
    else get('stop', { why }).catch(() => {});
    if (root) { mark(); say(`Test ended: ${why}.`); }
}

function onHidden() { if (document.visibilityState === 'hidden') stopTest('the page was hidden'); }
function onPageHide() { stopTest('the window was closed', true); }

const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const $ = sel => root.querySelector(sel);
function say(text, bad) { const el = $('#ja-msg'); if (el) { el.textContent = text || ''; el.style.color = bad ? 'var(--error,#e53935)' : 'var(--text-muted)'; } }

// ---- Light Ring (page 2.13.0, 2026-12-15, user): one big button per effect, green while it runs, pressed again = off;
// then the ring colour and Every: each effect keeps its own number (Glow = seconds per breath, Flicker = seconds between
// flickers, Rainbow = seconds per cycle; Solid has none), and beside the title what the ring does now. Colour and
// speed change a running effect at once; the colour also while the picker is still open, without restarting the effect.
const RING_EVERY = {
    glow: { min: 0.5, max: 20, step: 0.1, value: 2.4, what: 'per breath', ticks: [0.5, 1, 2, 3, 5, 10, 15, 20] },
    flicker: { min: 0.05, max: 5, step: 0.05, value: 0.1, what: 'between flickers', ticks: [0.05, 0.1, 0.2, 0.5, 1, 2, 3, 5] },
    rainbow: { min: 1, max: 120, step: 1, value: 6, what: 'per cycle', ticks: [1, 2, 5, 10, 20, 30, 60, 120] },
};
const RING_NAMES = { color: 'Solid', glow: 'Glow', flicker: 'Flicker', rainbow: 'Rainbow' };
// the slider runs 0..1000; its numbered ticks stand at even distances (user 2026-12-15) and it runs evenly from each to
// the next, so the small numbers get as much room as the big ones
const ringAt = (e, v) => {
    const k = e.ticks, n = k.length - 1;
    let i = 0;
    while (i < n - 1 && v > k[i + 1]) i++;
    return 1000 * (i + (v - k[i]) / (k[i + 1] - k[i])) / n;
};
const ringToSlider = e => Math.round(ringAt(e, e.value));
const ringFromSlider = (e, t) => {
    const k = e.ticks, n = k.length - 1, p = t / 1000 * n, i = Math.min(n - 1, Math.floor(p));
    const v = k[i] + (p - i) * (k[i + 1] - k[i]);
    return Math.min(e.max, Math.max(e.min, +(Math.round(v / e.step) * e.step).toFixed(2)));
};
// each tick where the handle stands at that number (.ja-ticks is inset by half a handle)
const ringTicks = e => !e ? '' : e.ticks.map((v, i) => `<i style="left:${100 * i / (e.ticks.length - 1)}%"><span>${v}</span></i>`).join('');

function mark() {                          // the tab follows the ring: also when a test ends by itself
    if (tab === 'camera') { camMark(); return; }
    if (tab !== 'ring' || !$('#ja-every')) return;
    const on = testing ? ring.effect : '', e = RING_EVERY[on], st = $('#ja-ringstate');
    root.querySelectorAll('[data-effect]').forEach(b => {
        b.classList.toggle('ja-live-on', b.dataset.effect === on); b.setAttribute('aria-pressed', String(b.dataset.effect === on));
    });
    st.classList.toggle('ja-on', !!on);
    st.textContent = on ? `● ${RING_NAMES[on]}` + (e ? ` · ${e.value} s` : '') : '○ Off';
    const own = on === 'rainbow', col = $('#ja-color');        // the rainbow has its own colours: no picker
    col.disabled = own; col.style.cursor = own ? 'default' : 'pointer';
    $('#ja-colorrow').style.opacity = own ? '.45' : ''; $('#ja-colorrow').style.cursor = own ? 'default' : 'pointer';
    $('#ja-colorrow').title = own ? 'Rainbow uses its own colors' : '';
    $('#ja-every').classList.toggle('ja-off', !e);
    $('#ja-every').title = e ? `${RING_NAMES[on]}: seconds ${e.what} (${e.min} to ${e.max})` : on === 'color' ? 'Solid has no speed' : 'Pick an effect first';
    $('#ja-period').disabled = !e;
    const ticks = $('#ja-ticks');
    if (ticks.dataset.of !== on) { ticks.dataset.of = on; ticks.innerHTML = ringTicks(e); }
    $('#ja-val').textContent = e ? `${e.value} s` : '–';
    if (e) $('#ja-period').value = ringToSlider(e);
}

function startAlive() {                    // a test is running: check in every ALIVE_MS until it ends
    if (testing) return;
    testing = true;
    clearInterval(aliveTimer);
    aliveTimer = setInterval(() => get('alive').then(j => {
        if (!j.running && testing) { testing = false; clearInterval(aliveTimer); mark(); say('Test ended by the plugin.'); }
    }).catch(() => {}), ALIVE_MS);
}

let ringGen = 0;                           // turned off meanwhile: a late answer must not light the button again
function send(recolor) {
    const gen = recolor ? ringGen : ++ringGen;
    clearTimeout(sendTimer); sendTimer = null; lastSent = Date.now();
    const effect = ring.effect, e = RING_EVERY[effect], n = parseInt(ring.hex.slice(1), 16);
    const p = { device, effect, r: n >> 16, g: (n >> 8) & 255, b: n & 255 };
    if (e) p.period = e.value;
    if (recolor) p.recolor = 1;
    get('ring', p).then(() => {
        if (recolor || !root || gen !== ringGen || tab !== 'ring') return;
        startAlive();
        mark();
        say(`${RING_NAMES[effect]}${e ? `, ${e.value} s ${e.what}` : ''}. Leave this page to end it.`);
    }).catch(err => { if (!root || gen !== ringGen) return; if (!recolor) { testing = false; mark(); } say(err.message, true); });
}
function recolorSoon() {                    // only a running effect; the rainbow has its own colours
    if (!testing || !ring.effect || ring.effect === 'rainbow' || sendTimer) return;
    sendTimer = setTimeout(() => send(true), Math.max(0, SEND_GAP_MS - (Date.now() - lastSent)));
}

// The Jibo to test, or a line saying why there is none (drawn into the pane).
function ready(pane) {
    const dev = devices.find(d => d.device === device);
    if (!dev) { pane.innerHTML = '<p class="text-muted">Add a Jibo Avatar device first (System › Devices › Add Device).</p>'; return null; }
    if (!dev.here) { pane.innerHTML = `<p class="text-muted">${esc(dev.label)}'s Jibo is not here. Start the Sapphire Avatar skill on the robot; this page notices when it joins.</p>`; return null; }
    return dev;
}

function drawPane() {
    stopEars(); stopFrames(); clearTimeout(voiceTimer);
    // the page is one width on every tab, so title and tabs never move (user 2026-12-16); only Body fills it (two columns)
    $('#ja-pane').style.maxWidth = tab === 'body' || tab === 'voice' ? '' : '724px';   // voice: two columns (2.18.1)
    if (tab === 'eye') drawEye(); else if (tab === 'ears') drawEars(); else if (tab === 'camera') drawCamera(); else if (tab === 'voice') drawVoice(); else if (tab === 'body') drawBody(); else drawRing();
}

// ---- Body (page 2.11.0, 2026-12-15): two columns of same-size buttons (user: this look fits Sapphire better than the
// Jibo Services card), with the Jibo Services functions: Turn = steps of Jibo's own planner (press = one Step, hold =
// keep stepping), where he faces, Re-Index. Stop ends a running move and he stays; leaving the page sends him home.
let bodySpeed = 50, bodyStep = 15;
const SPINS = [['spin_head', 'Head Spin'], ['spin_torso', 'Torso Spin'], ['spin_pelvis', 'Pelvis Spin'], ['twist', 'Twist All']];
const STEPS = [['left', 'Left'], ['right', 'Right'], ['up', 'Up'], ['down', 'Down']];
// Gestures: Jibo's own library (plugin gestures.py), by name, each with its versions; a press plays the next version.
const GESTURE_GROUPS = [                         // one line each; Greetings and Moves share one
    [['Answers', ['yes', 'no', 'dont_know', 'question', 'sorry']]],
    [['Greetings', ['hello', 'goodbye']], ['Moves', ['fidget', 'bow', 'dance']]],
    [['Feelings', ['happy', 'excited', 'laugh', 'proud', 'affection', 'embarrassed', 'relieved', 'surprised', 'sad', 'worried', 'scared', 'frustrated']]],
    [['Attention', ['thinking', 'checking', 'listening', 'present', 'hide', 'glance_left', 'glance_right', 'glance_up', 'glance_down']]],
];
let gestureList = null;                          // [{name, label, count}] from the plugin, once
const gestureLast = {};                          // name -> the version played last (1-based); the badge shows it (user 2026-12-11)
let stepHeld = null;                             // the Turn button held down now; null ends the stepping
const capWords = s => String(s).replace(/(^|\s)\S/g, c => c.toUpperCase());

function drawBody() {
    stepHeld = null;
    const pane = $('#ja-pane');
    const dev = ready(pane);
    if (!dev) return;
    if (!dev.body_on) { pane.innerHTML = `<p class="text-muted">Jibo's body is turned off for ${esc(dev.label)} (System › Devices › ${esc(dev.label)} › Body).</p>`; return; }
    // every Body button is one size; the small second line is always there (empty when he has one version)
    const btn = (attrs, label, sub, cls) => `<button type="button" class="btn ja-big ja-bb ${cls === undefined ? 'ja-move' : cls}" ${attrs}>${label}<small class="ja-gn">${sub || '&nbsp;'}</small></button>`;
    const group = (title, note, inner) => `<div style="margin-bottom:16px"><div style="font-weight:600;margin-bottom:2px">${title}</div>
        <div class="text-muted" style="font-size:var(--font-sm);margin-bottom:6px">${note}</div>${inner}</div>`;
    const grid = inner => `<div class="ja-bgrid">${inner}</div>`;
    pane.innerHTML = `
        <div class="text-muted" style="font-size:var(--font-sm);margin-bottom:12px">One move at a time. Jibo holds where the last command leaves him. <b>Stop</b> ends a move that is still running and he stays there; <b>Home</b> brings him back to center. For safety, leaving or closing this page, or switching tabs, also brings him home.</div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(630px, 1fr));gap:12px 28px;align-items:start">
          <div>
            ${group('Motor Test (from jibo-diagnostics)', 'One motor turns 720°, 360°, 180° and 90°, each time out and back to center. Twist All: all three motors, 180° to each side. Give him room to turn.',
                grid(btn('id="ja-home" style="border-color:var(--success,#43a047)"', 'Home') + btn('id="ja-body-stop" style="border-color:var(--error,#e53935)"', 'Stop', '', '') +
                    SPINS.map(([v, l]) => btn(`data-spin="${v}" data-label="${l}"`, l)).join('')) +
                `<div class="ja-brow"><span class="ja-blabel">Speed</span>
                    <input type="range" id="ja-speed" min="20" max="75" step="5" value="${bodySpeed}" style="width:200px">
                    <b id="ja-speed-n" style="min-width:13ch"></b>
                    <button type="button" class="btn ja-move" id="ja-reindex" title="If his motors act up: Jibo finds their zero points again (up to a minute).">Re-Index Motors</button></div>`)}
            ${group('Turn', "Jibo's own planner, at his normal speed. Each press moves one Step; hold a button to keep going. Left and Right turn his whole body and can go all the way round; Up and Down stop at his head's limits. Center levels his head and keeps the way he faces; Home faces him forward.",
                grid(STEPS.map(([v, l]) => btn(`data-step="${v}"`, l, '', 'ja-move ja-turn')).join('') + btn('id="ja-center"', 'Center')) +
                `<div class="ja-brow"><span class="ja-blabel">Step</span>
                    <input type="range" id="ja-step" min="1" max="180" step="1" value="${bodyStep}" style="width:200px">
                    <b id="ja-step-n" style="min-width:5ch"></b></div>
                <div id="ja-where" class="text-muted" style="font-size:var(--font-sm)">Where …</div>`)}
          </div>
          <div>
            ${group('Gestures', "Jibo's own silent animations, body and eye, at his normal speed; each starts and ends at rest. Most have several versions: each press plays the next one (the small number shows which).",
                '<div id="ja-gestures" class="text-muted">Loading…</div>')}
          </div>
        </div>`;
    const here = () => root && tab === 'body' && pane.contains(home);          // this drawing is still on screen
    const home = $('#ja-home');
    const speed = $('#ja-speed'), step = $('#ja-step');
    const showSpeed = () => { $('#ja-speed-n').textContent = `${bodySpeed}% (≤${Math.round(240 * bodySpeed / 100)}°/s)`; };
    const showStep = () => { $('#ja-step-n').textContent = `${bodyStep}°`; };
    showSpeed(); showStep();
    speed.addEventListener('input', () => { bodySpeed = Number(speed.value); showSpeed(); });
    step.addEventListener('input', () => { bodyStep = Number(step.value); showStep(); });
    const lock = (on, but) => pane.querySelectorAll('.ja-move').forEach(b => { if (b !== but) b.disabled = on; });
    const info = j => {
        if (!here()) return;
        const bits = ['seconds', 'where', 'turned', 'facing'].filter(k => j[k] !== undefined && j[k] !== null)
            .map(k => `${capWords(k)} ${JSON.stringify(j[k])}`);
        const text = (j.file ? `${j.file} (${j.n}/${j.total}) ` : '') + bits.join(' · ');
        if (text) $('#ja-where').textContent = text;
    };
    const run = (b, params, label) => {
        b.blur(); lock(true);
        say(`${label}…`);
        startAlive();
        get('body', Object.assign({ device }, params))
            .then(j => { info(j); if (here()) say(j.stopped ? 'Stopped.' : `${label}: done.`); })
            .catch(e => { if (here()) say(e.message, true); })
            .then(() => { if (here()) lock(false); });
    };
    // Turn: press = one step, hold = keep stepping, each waits for the last; Up / Down stop at his limit
    const stepping = async (b, dir, once) => {
        if (stepHeld) return;
        const me = stepHeld = { dir };
        lock(true, b); b.classList.add('ja-held');       // the held button stays enabled, or its release is never seen
        startAlive();
        say(`Turning ${dir}…`);
        try {
            do {
                const j = await get('body', { device, action: 'step', direction: dir, deg: bodyStep });
                if (!here()) return;
                info(j);
                say(j.limit ? `Limit: he can't go further ${dir}.` : j.stopped ? 'Stopped.' : `Turned ${dir}.`);
                if (j.limit || j.stopped) break;
            } while (stepHeld === me && !once);
        } catch (e) { if (here()) say(e.message, true); }
        finally {
            if (stepHeld === me) stepHeld = null;
            b.classList.remove('ja-held');
            if (here()) lock(false);
        }
    };
    pane.querySelectorAll('[data-step]').forEach(b => {
        const dir = b.dataset.step;
        let busy = false;                                // released, but its last step still runs
        const go = once => { if (busy) return; busy = true; stepping(b, dir, once).then(() => { busy = false; }); };
        b.addEventListener('pointerdown', e => { if (e.button === 0 && !b.disabled) { e.preventDefault(); go(false); } });
        b.addEventListener('click', e => { if (e.detail === 0) go(true); });       // the keyboard: one step a press
        ['pointerup', 'pointerleave', 'pointercancel'].forEach(ev => b.addEventListener(ev, () => {
            if (stepHeld && stepHeld.dir === dir) stepHeld = null;
        }));
    });
    $('#ja-center').addEventListener('click', e => run(e.currentTarget, { action: 'look', direction: 'center' }, 'Center'));
    pane.querySelectorAll('[data-spin]').forEach(b => b.addEventListener('click', () =>
        run(b, { action: 'play', name: b.dataset.spin, speed: bodySpeed / 100 }, `${b.dataset.label} at ${bodySpeed}%`)));
    home.addEventListener('click', () => run(home, { action: 'home' }, 'Home'));
    $('#ja-body-stop').addEventListener('click', e => {
        stepHeld = null;
        e.currentTarget.blur();
        get('body', { device, action: 'stop' }).then(j => { info(j); if (here()) say('Stopped where he is.'); }).catch(err => say(err.message, true));
    });
    $('#ja-reindex').addEventListener('click', e => {
        e.currentTarget.blur(); lock(true);
        testing = false; clearInterval(aliveTimer); aliveTimer = null;       // the plugin ends a running test itself
        say('Re-indexing his motors (up to a minute)…');
        get('reindex', { device }).then(j => { if (here()) { say(j.result); where(); } })
            .catch(err => { if (here()) say(err.message, true); }).then(() => { if (here()) lock(false); });
    });
    const where = () => get('body', { device, action: 'where' }).then(info).catch(() => { if (here()) $('#ja-where').textContent = 'Where unknown'; });
    where();                                             // asks him, moves nothing
    const drawGestures = () => {
        const box = $('#ja-gestures');
        if (!box) return;
        const by = {}; gestureList.forEach(g => { by[g.name] = g; });
        const listed = new Set([].concat(...GESTURE_GROUPS.map(l => [].concat(...l.map(g => g[1])))));
        const rest = gestureList.filter(g => !listed.has(g.name)).map(g => g.name);
        box.className = '';
        const one = ([title, gs], fixed) => `<div><div class="text-muted" style="font-size:var(--font-sm);margin-bottom:3px">${title}</div>
            <div class="ja-bgrid"${fixed ? ` style="grid-template-columns:repeat(${gs.length}, 100px)"` : ''}>${gs.map(g => btn(`data-gesture="${esc(g.name)}" data-label="${esc(capWords(g.label))}" data-count="${g.count}"`,
                esc(capWords(g.label)), g.count > 1 ? `${gestureLast[g.name] || 1}/${g.count}` : '')).join('')}</div></div>`;
        box.innerHTML = GESTURE_GROUPS.concat(rest.length ? [[['Other', rest]]] : []).map(line => {
            const groups = line.map(([title, names]) => [title, names.map(n => by[n]).filter(Boolean)]).filter(g => g[1].length);
            if (groups.length < 2) return groups.length ? `<div style="margin-bottom:8px">${one(groups[0])}</div>` : '';
            return `<div style="display:flex;gap:24px;align-items:start;margin-bottom:8px">${groups.map(g => one(g, true)).join('')}</div>`;   // a shared line
        }).join('');
        box.querySelectorAll('[data-gesture]').forEach(b => b.addEventListener('click', () => {
            const name = b.dataset.gesture, count = Number(b.dataset.count);
            const n = gestureLast[name] ? gestureLast[name] % count + 1 : 1;     // first press: 1; then the next, wrapping
            gestureLast[name] = n;
            const small = b.querySelector('.ja-gn');
            if (small && count > 1) small.textContent = `${n}/${count}`;                       // the one playing now
            run(b, { action: 'gesture', name, n }, b.dataset.label + (count > 1 ? ` (version ${n} of ${count})` : ''));
        }));
    };
    if (gestureList) drawGestures();
    else get('body', { device, action: 'gestures' }).then(j => { gestureList = j.gestures || []; if (here()) drawGestures(); })
        .catch(e => { if (here()) $('#ja-gestures').textContent = e.message; });
}

// ---- Voice: a test; it ends when the sentence has played, on Stop, or when the page goes (cut at once).
let voiceText = 'Hello! This is my voice, coming from Jibo.', voiceTimer = null;
const VOICE_SAMPLES = ['Hello! This is my voice, coming from Jibo.', 'Testing, one, two, three.',
    'The quick brown fox jumps over the lazy dog.', "Wow, that's amazing! I can't believe it worked!"];
let soundList = null;                            // {laugh: 2, ...} from the plugin, once
const soundLast = {};                            // sound -> the version played last (1-based)
function drawVoice() {
    const pane = $('#ja-pane');
    const dev = ready(pane);
    if (!dev) return;
    if (!dev.voice_on) { pane.innerHTML = `<p class="text-muted">Jibo's voice is turned off for ${esc(dev.label)} (System › Devices › ${esc(dev.label)} › Voice).</p>`; return; }
    // Page 2.18.1 (user 2026-12-17): Feelings sits to the right of the volume/say/sounds column, both sized to the width;
    // a narrow window stacks them (Feelings below).
    pane.innerHTML = `<div class="ja-voice-cols"><div>
        <div class="text-muted" style="font-size:var(--font-sm);margin-bottom:8px">The voice of the AI you talk to, played from Jibo's speaker.</div>
        <div style="margin:14px 0 22px">
            <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:12px">
                <span><b>Jibo's Volume</b> <span id="ja-vol-note" style="color:var(--error,#e53935);font-size:var(--font-sm);margin-left:10px"></span></span>
                <b id="ja-vol-n" style="font-size:18px">…</b></div>
            <input type="range" id="ja-vol" class="ja-slider" min="1" max="10" step="1" value="7" aria-label="Jibo's volume, 1 to 10">
            <div class="ja-ticks" aria-hidden="true">${[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(v => `<i style="left:${100 * (v - 1) / 9}%"><span>${v}</span></i>`).join('')}</div>
        </div>
        <textarea id="ja-say" rows="3" maxlength="600" autocomplete="off" style="width:100%;box-sizing:border-box;font-size:15px;padding:8px;border-radius:8px">${esc(voiceText)}</textarea>
        <div style="display:flex;gap:12px;flex-wrap:wrap;margin:12px 0 24px">
            <button type="button" class="btn ja-big" id="ja-say-go">Say it</button>
            <button type="button" class="btn ja-big" id="ja-say-stop">Stop</button>
        </div>
        <div style="font-weight:600;margin-bottom:8px">Or try one of these</div>
        <div class="ja-samples">${VOICE_SAMPLES.map((s, i) => [s, i]).sort((a, b) => a[0].length - b[0].length)
            .map(([s, i]) => `<button type="button" class="btn ja-sample" data-i="${i}">${esc(s)}</button>`).join('')}</div>
        <div id="ja-sounds"></div>
        </div><div id="ja-moods"></div></div>`;
    drawSounds();
    drawMoods();
    const box = $('#ja-say');
    box.addEventListener('input', () => { voiceText = box.value; });
    // Jibo's own volume (1-10, the same one "Hey Jibo, volume 5" sets): read from him, set on him as the slider moves.
    const vol = $('#ja-vol'), volN = $('#ja-vol-n'), volNote = $('#ja-vol-note');
    const showVol = (v) => { vol.value = v; volN.textContent = v; volNote.textContent = ''; };
    get('volume', { device }).then(j => showVol(j.volume)).catch(e => { volNote.textContent = e.message; });
    vol.addEventListener('input', () => { volN.textContent = vol.value; });
    vol.addEventListener('change', () => {
        get('volume', { device, set: vol.value }).then(j => showVol(j.volume)).catch(e => { volNote.textContent = e.message; });
    });
    const go = (text) => {
        text = (text || '').trim();
        if (!text) { say('Type something for Jibo to say.', true); return; }
        clearTimeout(voiceTimer);
        const btn = $('#ja-say-go');
        btn.disabled = true;
        say('Making the voice…');
        get('voice', { device, text }).then(j => {
            startAlive();
            say(`Speaking (${j.seconds} s)…`);
            voiceTimer = setTimeout(() => { if (testing && tab === 'voice') { stopTest('the sentence ended'); say('Done.'); } }, j.seconds * 1000 + 800);
        }).catch(e => say(e.message, true)).then(() => { if (root && tab === 'voice') btn.disabled = false; });
    };
    $('#ja-say-go').addEventListener('click', e => { e.currentTarget.blur(); go(box.value); });
    pane.querySelectorAll('.ja-sample').forEach(b => b.addEventListener('click', () => {
        b.blur(); voiceText = box.value = VOICE_SAMPLES[Number(b.dataset.i)]; go(box.value);
    }));
    $('#ja-say-stop').addEventListener('click', e => { e.currentTarget.blur(); clearTimeout(voiceTimer); stopTest('Stop pressed'); say('Stopped.'); });
}

// His own sounds (2026-12-16, user): one button each, with its versions like the Eye tab; Stop above cuts them too.
function drawSounds() {
    const el = $('#ja-sounds');
    if (!el) return;
    if (!soundList) {
        get('sounds').then(j => { soundList = j.sounds; if (root && tab === 'voice') drawSounds(); })
            .catch(e => { el.innerHTML = `<div class="text-muted" style="margin-top:22px">Sounds: ${esc(e.message)}</div>`; });
        return;
    }
    const badge = (w, total) => (total > 1 ? `version ${soundLast[w] || 1} of ${total}` : 'only one');
    el.innerHTML = `<div style="font-weight:600;margin:22px 0 2px">Sounds</div>
        <div class="text-muted" style="font-size:var(--font-sm);margin-bottom:8px">What the AI plays with *laughs*, *giggles*, *cries* and *sobs*. With Body on he moves too, as in a conversation (with Body off, his eye only). Each press plays the next version.</div>
        <div class="ja-egrid">${Object.entries(soundList).filter(([, n]) => n > 0).map(([w, n]) =>
            `<button type="button" class="btn ja-big" data-sound="${esc(w)}"><span>${esc(capWords(w))}</span><small class="ja-n">${badge(w, n)}</small></button>`).join('')}</div>`;
    el.querySelectorAll('[data-sound]').forEach(b => b.addEventListener('click', () => {
        const w = b.dataset.sound, total = soundList[w];
        const n = soundLast[w] ? soundLast[w] % total + 1 : 1;                  // first press: 1; then the next, wrapping
        soundLast[w] = n;
        b.blur();
        b.querySelector('.ja-n').textContent = badge(w, total);
        const label = capWords(w) + (total > 1 ? ` ${n} of ${total}` : '');
        clearTimeout(voiceTimer);
        say(`Playing ${label}…`);
        get('voice', { device, sound: w, n }).then(j => {
            if (!root || tab !== 'voice') { stopTest('left the Voice tab'); return; }
            startAlive();
            clearTimeout(voiceTimer);
            voiceTimer = setTimeout(() => { if (testing && tab === 'voice') { stopTest('the sound ended'); say(`Played ${label}${j.what ? ` with ${j.what}` : ''}.`); } }, j.seconds * 1000 + 800);
        }).catch(e => say(e.message, true));
    }));
}

// ---- Feelings in his voice (page 2.18.0, 2026-12-17, user: "a test feature so we can modify and tweak the speed/pitch
// to get it right ... save those settings in the test app"). One button per feeling, five sliders, Try on Jibo (the
// sliders as they are), Plain (no feeling, to compare), Save (used in every conversation from then on), Reset.
const MOOD_FIELDS = [
    ['tempo', 'Speed', 0.01, v => v === 1 ? 'normal' : `${Math.round(Math.abs(v - 1) * 100)}% ${v > 1 ? 'faster' : 'slower'}`],
    ['pitch', 'Pitch', 0.01, v => v === 1 ? 'normal' : `${Math.round(Math.abs(v - 1) * 100)}% ${v > 1 ? 'higher' : 'lower'}`],
    ['gain', 'Volume', 0.01, v => v === 1 ? 'normal' : `${Math.round(Math.abs(v - 1) * 100)}% ${v > 1 ? 'louder' : 'softer'}`],
    ['pause', 'Pause before', 0.05, v => v === 0 ? 'none' : `${v.toFixed(2)} s`],
    ['tremble', 'Tremble', 0.01, v => v === 0 ? 'none' : `${Math.round(v * 100)}%`],
];
let moodData = null, moodPick = 'excited';
let moodOn = true;                               // 2.18.4 (user): pressing the lit feeling turns it off = plain voice (no Plain button)
const moodEdit = {};                             // mood -> {field: value} being tried, not saved yet
const moodText = {};                             // mood -> the sentence typed for it
function drawMoods() {
    const el = $('#ja-moods');
    if (!el) return;
    if (!moodData) {
        get('moods').then(j => { moodData = j; if (root && tab === 'voice') drawMoods(); })
            .catch(e => { el.innerHTML = `<div class="text-muted" style="margin-top:22px">Feelings: ${esc(e.message)}</div>`; });
        return;
    }
    // 2.19.0 (user): no feeling lit = his NORMAL VOICE ('calm'), tunable and saved like a feeling; it is used for every
    // sentence, and a feeling is tried and spoken on top of it (an old plugin sends no base: normal voice untunable).
    const feel = moodData.moods.find(m => m.mood === moodPick) || moodData.moods[0];
    moodPick = feel.mood;
    const base = moodData.base;
    if (!base) moodOn = true;
    const row = moodOn ? feel : base;
    const baseVals = base ? (moodEdit.calm || (moodEdit.calm = Object.assign({}, base.current))) : null;
    const vals = moodEdit[row.mood] || (moodEdit[row.mood] = Object.assign({}, row.current));
    const same = (a, b) => MOOD_FIELDS.every(([k]) => Math.abs(a[k] - b[k]) < 1e-6);
    const state = !same(vals, row.current) ? 'changed, not saved yet' : row.saved ? 'your saved setting' : 'the default';
    el.innerHTML = `<div style="font-weight:600;margin:0 0 2px">Feelings in Jibo's Voice</div>
        <div class="text-muted" style="font-size:var(--font-sm);margin-bottom:10px">Each sentence is spoken in the feeling his light ring shows for it. Pick a feeling, move the sliders, press Try on Jibo; Save keeps it for every conversation. Press the lit feeling again to turn it off: the sliders then set his <b>normal voice</b>, used for every sentence, with each feeling on top of it. Feeling numbers are the Subtle ones: "Voice shows feelings: Strong" makes each change ${moodData.strong}× bigger.</div>
        <div class="ja-egrid">${moodData.moods.map(m => `<button type="button" class="btn ja-big${moodOn && m.mood === feel.mood ? ' ja-live-on' : ''}" data-mood="${esc(m.mood)}" aria-pressed="${moodOn && m.mood === feel.mood}"><span>${esc(capWords(m.mood))}</span><small class="ja-n">${m.saved ? 'saved' : 'default'}</small></button>`).join('')}</div>
        <div style="margin:18px 0 6px;display:flex;justify-content:space-between;align-items:baseline"><b>${moodOn ? `${esc(capWords(row.mood))} <span class="text-muted" style="font-weight:400;font-size:var(--font-sm)">on top of his normal voice</span>` : 'Normal voice (every sentence)'}</b><span id="ja-mood-state" class="text-muted">${esc(state)}</span></div>
        ${(() => {
            const one = ([k, label, step, words]) => {
            const [lo, hi] = moodData.limits[k];
            return `<div style="margin:14px 0 18px;min-width:0">
                <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px">
                    <span><b>${label}</b> <span class="text-muted" style="font-size:var(--font-sm);margin-left:8px">default: ${esc(words(row.default[k]))}</span></span>
                    <b data-out="${k}" style="font-size:16px">${esc(words(vals[k]))}</b></div>
                <input type="range" class="ja-slider" data-f="${k}" min="${lo}" max="${hi}" step="${step}" value="${vals[k]}" aria-label="${label}">
            </div>`;
            };
            // 2.18.2/2.18.3 (user): Speed + Pitch share one line, Pause before + Tremble another, half as wide each, to
            // save height; Volume stays full width between them.
            const by = (k) => one(MOOD_FIELDS.find(f => f[0] === k));
            const pair = (a, b) => `<div style="display:grid;grid-template-columns:1fr 1fr;gap:0 28px">${by(a)}${by(b)}</div>`;
            return pair('tempo', 'pitch') + by('gain') + pair('pause', 'tremble');
        })()}
        <textarea id="ja-mood-say" rows="2" maxlength="600" autocomplete="off" style="width:100%;box-sizing:border-box;font-size:15px;padding:8px;border-radius:8px">${esc(moodText[row.mood] || row.sample)}</textarea>
        <div style="display:flex;gap:12px;flex-wrap:wrap;margin:12px 0 8px">
            <button type="button" class="btn ja-big" id="ja-mood-try">Try on Jibo</button>
            <button type="button" class="btn ja-big" id="ja-mood-save">Save</button>
            <button type="button" class="btn ja-big" id="ja-mood-reset">Reset to default</button>
        </div>`;
    el.querySelectorAll('[data-mood]').forEach(b => b.addEventListener('click', () => {
        b.blur();
        if (b.dataset.mood === moodPick) moodOn = !moodOn;                     // the lit one again: off (plain) / back on
        else { moodPick = b.dataset.mood; moodOn = true; }
        drawMoods();
    }));
    const st = $('#ja-mood-state');
    const mark = () => { st.textContent = !same(vals, row.current) ? 'changed, not saved yet' : row.saved ? 'your saved setting' : 'the default'; };
    el.querySelectorAll('[data-f]').forEach(r => r.addEventListener('input', () => {
        const k = r.dataset.f, f = MOOD_FIELDS.find(x => x[0] === k);
        vals[k] = Math.round(Number(r.value) * 1000) / 1000;
        el.querySelector(`[data-out="${k}"]`).textContent = f[3](vals[k]);
        mark();
    }));
    const box = $('#ja-mood-say');
    box.addEventListener('input', () => { moodText[row.mood] = box.value; });
    const name = moodOn ? capWords(row.mood) : 'Normal voice';
    const speak = () => {                        // the sliders as they are; a feeling on top of the normal voice's sliders
        const text = (box.value || '').trim();
        if (!text) { say('Type something for Jibo to say.', true); return; }
        clearTimeout(voiceTimer);
        say(`Making the voice (${name})…`);
        const q = Object.assign({ device, text, mood: row.mood }, vals);
        if (moodOn && baseVals) for (const [k] of MOOD_FIELDS) q['base_' + k] = baseVals[k];
        get('voice', q).then(j => {
            startAlive();
            say(`Speaking: ${name} (${j.seconds} s)…`);
            voiceTimer = setTimeout(() => { if (testing && tab === 'voice') { stopTest('the sentence ended'); say('Done.'); } }, j.seconds * 1000 + 800);
        }).catch(e => say(e.message, true));
    };
    $('#ja-mood-try').addEventListener('click', e => { e.currentTarget.blur(); speak(); });
    const store = (reset) => get('mood_save', Object.assign({ mood: row.mood }, reset ? { reset: 1 } : vals)).then(j => {
        row.current = j.current; row.saved = j.saved;
        moodEdit[row.mood] = Object.assign({}, j.current);
        say(reset ? `${name} is back to its default.` : `${name} saved: used in every conversation from now on.`);
        drawMoods();
    }).catch(e => say(e.message, true));
    $('#ja-mood-save').addEventListener('click', e => { e.currentTarget.blur(); store(false); });
    $('#ja-mood-reset').addEventListener('click', e => { e.currentTarget.blur(); store(true); });
}

// ---- Cameras (page 2.12.0, 2026-12-15, user): Live Video is an on/off button, green while it runs (his left camera);
// Left Photo / Right Photo stop the live video and show ONE new still in its place. Nothing is saved. Live pictures come
// one by one: each <img> load asks for the next one (the server waits for it), so the page never asks too fast.
const CAM_QUIET_MS = 10000;                      // no live picture for this long: the video was cut, so say so
let frameGen = 0, frameSeq = 0, camLive = false;
function stopFrames() { frameGen++; }
function camMark() {                             // the button follows the video, also when the test ends by itself
    const b = $('#ja-live');
    if (camLive && !testing) { camLive = false; stopFrames(); camShow(null, ''); }
    if (b) { b.classList.toggle('ja-live-on', camLive); b.setAttribute('aria-pressed', String(camLive)); }
}
function camShow(url, text) {                    // a picture (or null = none) and the line under it
    const img = $('#ja-cam');
    if (!img) { if (url) URL.revokeObjectURL(url); return; }
    if (url) {
        img.onload = img.onerror = () => URL.revokeObjectURL(url);
        img.src = url;
    }
    img.style.visibility = url ? 'visible' : 'hidden';
    $('#ja-cam-none').style.display = url ? 'none' : '';
    $('#ja-cam-info').textContent = text;
}
function pullFrames() {
    const gen = ++frameGen;
    let last = Date.now();
    const on = () => gen === frameGen && root && tab === 'camera' && testing;
    const next = () => {
        if (!on()) return;
        if (Date.now() - last > CAM_QUIET_MS) {
            camLive = false; stopFrames(); stopTest('no live pictures'); camMark(); camShow(null, '');
            say('The live video stopped: no pictures from Jibo. Press Live Video to start it again.', true);
            return;
        }
        fetch(`${API}frame?` + new URLSearchParams({ device, after: frameSeq }), { credentials: 'same-origin', cache: 'no-store' })
            .then(r => {
                frameSeq = Number(r.headers.get('X-Seq') || frameSeq);
                const fps = r.headers.get('X-Fps');
                return r.status === 200 && r.headers.get('X-Source') === 'live' ? r.blob().then(blob => ({ blob, fps })) : null;
            })
            .then(p => {
                if (!on()) return;
                if (!p) { setTimeout(next, 100); return; }
                last = Date.now();
                camShow(URL.createObjectURL(p.blob), `Live video (left camera), ${p.fps} pictures a second`);
                const img = $('#ja-cam'), free = img.onload;
                img.onload = () => { free(); next(); };
                img.onerror = () => { free(); setTimeout(next, 300); };
            })
            .catch(() => setTimeout(next, 1000));
    };
    next();
}
function drawCamera() {
    camLive = false;
    const pane = $('#ja-pane');
    const dev = ready(pane);
    if (!dev) return;
    if (!dev.camera_on) { pane.innerHTML = `<p class="text-muted">Jibo's cameras are turned off for ${esc(dev.label)} (System › Devices › ${esc(dev.label)} › Camera).</p>`; return; }
    pane.innerHTML = `
        <div class="text-muted" style="font-size:var(--font-sm);margin-bottom:8px">Live Video shows his left camera; press it again to turn it off. A photo stops the live video and takes its place.</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">
            <button type="button" class="btn ja-big ja-cam" id="ja-live" aria-pressed="false">Live Video</button>
            <button type="button" class="btn ja-big ja-cam" data-photo="left">Left Photo</button>
            <button type="button" class="btn ja-big ja-cam" data-photo="right">Right Photo</button>
        </div>
        <div style="position:relative;background:#000;border-radius:10px;overflow:hidden;aspect-ratio:16/9;max-width:100%">
            <div id="ja-cam-none" class="text-muted" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center">No picture</div>
            <img id="ja-cam" alt="" style="position:relative;width:100%;height:100%;object-fit:contain;visibility:hidden">
        </div>
        <div id="ja-cam-info" class="text-muted" style="margin-top:6px;font-size:var(--font-sm);min-height:1.4em"></div>`;
    const live = $('#ja-live');
    const here = () => root && tab === 'camera' && pane.contains(live);        // this drawing is still on screen
    const lock = on => pane.querySelectorAll('.ja-cam').forEach(b => { b.disabled = on; });
    live.addEventListener('click', () => {
        live.blur();
        if (camLive) {
            camLive = false; stopFrames(); stopTest('Live Video turned off'); camMark(); camShow(null, '');
            say('Live video off.');
            return;
        }
        lock(true); camShow(null, '');
        say('Starting the live video… (a couple of seconds)');
        get('camera', { device, mode: 'live' }).then(() => {
            if (!here()) { get('stop', { why: 'the page was left' }).catch(() => {}); return; }
            camLive = true; startAlive(); camMark(); pullFrames();
            say('Live video on. Leaving this page ends it.');
        }).catch(e => { if (here()) { camMark(); say(e.message, true); } })
          .then(() => { if (here()) lock(false); });
    });
    pane.querySelectorAll('[data-photo]').forEach(b => b.addEventListener('click', () => {
        b.blur();
        const side = b.dataset.photo, name = side === 'left' ? 'Left' : 'Right';
        camLive = false; stopFrames(); camMark();              // the last live picture stays until the photo is here
        lock(true);
        say(`Taking a ${side} photo…`);
        startAlive();                                          // check in while Jibo works, or the plugin ends the test
        fetch(`${API}photo?` + new URLSearchParams({ device, side }), { credentials: 'same-origin', cache: 'no-store' })
            .then(r => (r.status === 200 ? r.blob() : r.json().catch(() => ({})).then(j => Promise.reject(new Error(j.error || ('HTTP ' + r.status))))))
            .then(blob => {
                if (!here()) return;
                camShow(URL.createObjectURL(blob), `${name} photo, ${new Date().toLocaleTimeString()}`);
                say('');
            })
            .catch(e => { if (here()) { camShow(null, ''); say(e.message, true); } })
            .then(() => {                                      // the plugin has turned the camera off: no test runs now
                if (!here()) return;
                testing = false; clearInterval(aliveTimer); aliveTimer = null;
                lock(false);
            });
    }));
}

// ---- Ears: read-only, so there is no robot-side test to end; the meters just stop asking when the tab or page goes.
const EARS_MS = 200;
let earsTimer = null, earsWakes = null;
function stopEars() { clearInterval(earsTimer); earsTimer = null; earsWakes = null; }
const pct = (db) => Math.max(0, Math.min(100, (db + 60) / 60 * 100));      // -60 dBFS .. 0 dBFS
function drawEars() {
    const pane = $('#ja-pane');
    const dev = ready(pane);
    if (!dev) return;
    if (!dev.ears_on) { pane.innerHTML = `<p class="text-muted">Jibo's ears are turned off for ${esc(dev.label)} (System › Devices › ${esc(dev.label)} › Ears).</p>`; return; }
    const bar = (id, extra) => `<div style="position:relative;height:22px;background:var(--bg-tertiary);border-radius:6px;overflow:hidden;flex:1">
            <div id="${id}" style="position:absolute;left:0;top:0;bottom:0;width:0;background:var(--accent-blue,#3a7bd5);transition:width .15s"></div>${extra || ''}</div>`;
    pane.innerHTML = `
        <div class="text-muted" style="font-size:var(--font-sm);margin-bottom:10px">What Jibo's microphone hears right now. Speak, clap, or say the wake word as often as you like: while this tab is open it is only counted, no conversation starts.</div>
        <div class="ja-row"><span style="width:130px">Sound level</span>${bar('ja-lvl', '<div id="ja-pk" style="position:absolute;top:0;bottom:0;width:3px;background:var(--text);opacity:.7"></div>')}<span id="ja-lvl-t" style="width:80px;text-align:right">–</span></div>
        <div class="ja-row"><span style="width:130px">Wake word score</span>${bar('ja-sc', '<div id="ja-th" style="position:absolute;top:0;bottom:0;width:2px;background:var(--error,#e53935)"></div>')}<span id="ja-sc-t" style="width:80px;text-align:right">–</span></div>
        <div id="ja-heard" style="margin-top:16px;padding:14px;border-radius:10px;text-align:center;font-size:18px;background:var(--bg-secondary);transition:background .3s">…</div>
        <div id="ja-ears-note" class="text-muted" style="margin-top:8px;font-size:var(--font-sm)"></div>`;
    const tick = () => get('ears', { device }).then(j => {
        if (!root || tab !== 'ears') return;
        if (!j.connected) {
            $('#ja-heard').textContent = 'No microphone stream from Jibo yet.';
            $('#ja-lvl').style.width = '0'; $('#ja-sc').style.width = '0';
            return;
        }
        $('#ja-lvl').style.width = pct(j.level_db) + '%';
        $('#ja-pk').style.left = pct(j.peak_db) + '%';
        $('#ja-lvl-t').textContent = `${Math.round(j.level_db)} dB`;
        $('#ja-sc').style.width = (j.score_peak * 100) + '%';
        $('#ja-th').style.left = (j.threshold * 100) + '%';
        $('#ja-sc-t').textContent = j.score_peak.toFixed(2);
        const heard = $('#ja-heard');
        if (j.failed) { heard.textContent = `The wake word could not load: ${j.failed}`; heard.style.background = 'var(--bg-secondary)'; return; }
        if (!j.ready) { heard.textContent = `Loading the wake word "${j.phrase}"…`; return; }
        const fresh = j.last_wake_ago !== null && j.last_wake_ago < 2.5;
        heard.style.background = fresh ? 'var(--success,#2e7d32)' : 'var(--bg-secondary)';
        heard.style.color = fresh ? '#fff' : '';
        heard.textContent = fresh ? `Heard "${j.phrase}"! (score ${j.last_wake_score})`
            : j.paused === 'speaking' ? 'Jibo is speaking: wait until he is done…'
            : j.paused ? 'Jibo is finishing a conversation…'
            : `Say "${j.phrase}"`;
        if (earsWakes === null) earsWakes = j.wakes;
        $('#ja-ears-note').textContent = `Heard ${j.wakes - earsWakes} time${j.wakes - earsWakes === 1 ? '' : 's'} since this tab opened` +
            (j.last_wake_ago !== null ? `, last ${Math.round(j.last_wake_ago)} s ago` : '') +
            `. It counts as heard at a score of ${j.threshold} (the red line; change it in the device's Ears settings).`;
    }).catch(e => { if (root && tab === 'ears') $('#ja-heard').textContent = e.message; });
    tick();
    earsTimer = setInterval(() => { if (document.visibilityState === 'visible') tick(); }, EARS_MS);
}

function drawEye() {
    const pane = $('#ja-pane');
    const dev = ready(pane);
    if (!dev) return;
    if (!dev.eye_on) { pane.innerHTML = `<p class="text-muted">Eye expressions are turned off for ${esc(dev.label)} (System › Devices › ${esc(dev.label)} › Eye).</p>`; return; }
    const whose = dev.device + '|' + dev.robot + '|' + (dev.lib || '');      // another Jibo may have other animations
    if (!eyeWords || eyeWordsOf !== whose) {
        pane.innerHTML = '<p class="text-muted">Loading Jibo\'s expressions…</p>';
        get('eyes', { device }).then(j => { eyeWords = j; eyeWordsOf = whose; if (tab === 'eye' && root) drawEye(); }).catch(e => say(e.message, true));
        return;
    }
    const nice = w => w[0].toUpperCase() + w.slice(1);
    const badge = (key, total) => `<small class="ja-n">${total > 1 ? `version ${eyeLast[key] || 1} of ${total}` : 'only one'}</small>`;
    const emojiList = Object.entries(eyeWords.emoji), idles = eyeWords.idles || [];
    pane.innerHTML = `
        <div class="text-muted" style="font-size:var(--font-sm);margin-bottom:8px">Feelings, eye only (never a motor). The number is the version the next press plays, out of how many Jibo has; each press moves to the next. Buttons wait until the eye is back to normal.</div>
        <div class="ja-egrid">
            ${Object.entries(eyeWords.feelings).filter(([, n]) => n > 0).map(([w, n]) => `<button type="button" class="btn ja-eye ja-big" data-feel="${esc(w)}" data-total="${n}"><span>${esc(nice(w))}</span>${badge('f:' + w, n)}</button>`).join('')}
            <button type="button" class="btn ja-eye ja-big" id="ja-blink"><span>Blink</span><small class="ja-n">&nbsp;</small></button>
        </div>
        <div style="font-weight:600;margin:22px 0 8px">Emoji</div>
        <div class="ja-egrid">            <!-- the same columns as the buttons above: the list takes two, Show one -->
            <select id="ja-emoji" aria-label="Emoji" style="grid-column:span 2;width:100%;height:100%;margin:0;box-sizing:border-box;font-size:15px">${emojiList.map(([w, n]) => `<option value="${esc(w)}" data-total="${n}">${esc(w)}${n > 1 ? ` (${n})` : ''}</option>`).join('')}</select>
            <button type="button" class="btn ja-eye ja-big" id="ja-emoji-go"><span>Show</span><small class="ja-n" id="ja-emoji-n"></small></button>
        </div>
        ${idles.length ? `<div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:12px;margin:22px 0 8px"><b style="font-weight:600">Idle Animations</b>
            <label style="display:inline-flex;gap:8px;align-items:center;cursor:pointer"><input type="checkbox" id="ja-idle-body" ${idleBody && dev.body_on ? 'checked' : ''} ${dev.body_on ? '' : 'disabled'}> Move Body</label></div>
        <div class="text-muted" style="font-size:var(--font-sm);margin-bottom:8px">What Jibo plays by himself when nothing is going on. With Move Body he does it with his motors: give him room. ♪ = with sound.</div>
        <div class="ja-egrid">
            <select id="ja-idle" aria-label="Idle animation" style="grid-column:span 2;width:100%;height:100%;margin:0;box-sizing:border-box;font-size:15px">${[...new Set(idles.map(a => a.group))].map(g => `<optgroup label="${esc(g)}">${idles.filter(a => a.group === g).map(a => `<option value="${esc(a.name)}" ${a.name === idlePick ? 'selected' : ''}>${esc(a.label)} · ${Math.max(1, Math.round(a.seconds))} s${a.sound ? ' ♪' : ''}</option>`).join('')}</optgroup>`).join('')}</select>
            <button type="button" class="btn ja-eye ja-big" id="ja-idle-go"><span>Play</span><small class="ja-n">${idles.length} animations</small></button>
        </div>` : ''}`;
    const emojiBadge = () => {
        const opt = $('#ja-emoji').selectedOptions[0];
        const w = opt.value, total = Number(opt.dataset.total);
        $('#ja-emoji-n').textContent = total > 1 ? `version ${eyeLast['e:' + w] || 1} of ${total}` : 'only one';
    };
    const lock = on => pane.querySelectorAll('.ja-eye, #ja-emoji, #ja-idle').forEach(b => { b.disabled = on; });
    const play = (params, key, total, label, btn) => {
        const n = total > 1 && eyeLast[key] ? eyeLast[key] % total + 1 : 1;     // first press: 1; then the next, wrapping
        if (total > 1) eyeLast[key] = n;
        if (btn && btn.dataset.feel && total > 1) { const s = btn.querySelector('.ja-n'); if (s) s.textContent = `version ${n} of ${total}`; }
        if (key.indexOf('e:') === 0) emojiBadge();                      // the one playing now
        if (document.activeElement && document.activeElement.blur) document.activeElement.blur();   // no lingering highlight
        lock(true);
        say(`Playing ${label}${total > 1 ? ` ${n} of ${total}` : ''}…`);
        get('eye', Object.assign({ device, n }, params))
            .then(j => {
                startAlive();
                say(`Played ${label}${total > 1 ? ` ${n} of ${total}` : ''} (${j.what || ''}).`);
            })
            .catch(e => say(e.message, true))
            .then(() => {
                if (!root || tab !== 'eye') return;
                lock(false);
                emojiBadge();
            });
    };
    pane.querySelectorAll('[data-feel]').forEach(b => b.addEventListener('click', () =>
        play({ feel: b.dataset.feel }, 'f:' + b.dataset.feel, Number(b.dataset.total), b.dataset.feel, b)));
    $('#ja-blink').addEventListener('click', () => play({ blink: 1 }, 'blink', 1, 'a blink'));
    $('#ja-emoji').addEventListener('change', emojiBadge);
    $('#ja-emoji-go').addEventListener('click', () => {
        const opt = $('#ja-emoji').selectedOptions[0];
        play({ emoji: opt.value }, 'e:' + opt.value, Number(opt.dataset.total), 'the ' + opt.value + ' emoji');
    });
    if (idles.length) {
        $('#ja-idle').addEventListener('change', e => { idlePick = e.target.value; });
        $('#ja-idle-body').addEventListener('change', e => { idleBody = e.target.checked; });
        $('#ja-idle-go').addEventListener('click', () => {
            const a = idles.find(x => x.name === $('#ja-idle').value);
            lock(true);
            say(`Playing ${a.label}…`);
            startAlive();                                   // a long one: the page checks in while it plays
            get('idle', { device, name: a.name, body: $('#ja-idle-body').checked ? 1 : 0 })
                .then(j => say(j.stopped ? `Stopped ${a.label}.` : `Played ${a.label}.`))
                .catch(e => say(e.message, true))
                .then(() => { if (root && tab === 'eye') lock(false); });
        });
    }
    emojiBadge();
}

function drawRing() {
    const pane = $('#ja-pane');
    const dev = ready(pane);
    if (!dev) return;
    if (!dev.ring_on) { pane.innerHTML = `<p class="text-muted">The light ring is turned off for ${esc(dev.label)} (System › Devices › ${esc(dev.label)} › Light Ring).</p>`; return; }
    pane.innerHTML = `
        <div style="display:flex;gap:32px;flex-wrap:wrap;align-items:center;margin:6px 0 24px">
            <label id="ja-colorrow" style="display:inline-flex;gap:14px;align-items:center"><b>Ring Color</b>
                <input type="color" id="ja-color" value="${ring.hex}" aria-label="Ring color picker" style="width:90px;height:40px;padding:3px;cursor:pointer"></label>
            <div style="display:inline-flex;align-items:center;line-height:1"><b>Light Ring</b><span id="ja-ringstate" class="ja-ringstate">○ Off</span></div>
        </div>
        <div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:26px">
            ${Object.keys(RING_NAMES).map(e => `<button type="button" class="btn ja-big" data-effect="${e}" aria-pressed="false">${RING_NAMES[e]}</button>`).join('')}
        </div>
        <div id="ja-every">
            <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:12px"><b>Every</b><b id="ja-val" style="font-size:18px">–</b></div>
            <input type="range" id="ja-period" class="ja-slider" min="0" max="1000" step="1" value="0" aria-label="Effect speed in seconds">
            <div id="ja-ticks" class="ja-ticks" aria-hidden="true"></div>
        </div>`;
    pane.querySelectorAll('[data-effect]').forEach(b => b.addEventListener('click', () => {
        b.blur();
        if (testing && ring.effect === b.dataset.effect) { stopTest('the ring was turned off'); say('Ring off.'); return; }
        ring.effect = b.dataset.effect; send();
    }));
    $('#ja-color').addEventListener('input', e => { ring.hex = e.target.value; recolorSoon(); });
    const period = $('#ja-period');
    period.addEventListener('input', () => {            // while dragging: show the number
        const r = RING_EVERY[ring.effect]; if (r) $('#ja-val').textContent = `${ringFromSlider(r, +period.value)} s`;
    });
    period.addEventListener('change', () => {           // let go: the running effect takes it
        const r = RING_EVERY[ring.effect]; if (!r || !testing) return;
        r.value = ringFromSlider(r, +period.value); send();
    });
    mark();
}

function drawDevices() {
    const sel = $('#ja-device');
    const want = device && devices.some(d => d.device === device) ? device : (devices.find(d => d.here) || devices[0] || {}).device || '';
    const changed = want !== device;
    if (changed && testing) stopTest('another device was picked');
    device = want;
    sel.innerHTML = devices.map(d => `<option value="${esc(d.device)}" ${d.device === device ? 'selected' : ''}>${esc(d.label)}${d.here ? ` (${esc(d.robot)} at IP: ${esc(d.address)})` : ' (not here)'}</option>`).join('');
    sel.style.display = devices.length > 1 ? '' : 'none';
    const one = $('#ja-one');
    const d = devices.find(x => x.device === device);
    one.textContent = devices.length === 1 && d ? (d.here ? `${d.label}: ${d.robot} at IP: ${d.address}` : `${d.label}: not here`) : '';
}

let lastKey = '', pluginVersion = '';
function drawVersion() {                   // "Vers 2.59.4 Skill 2.19.0"; no Jibo here = no skill to name
    const d = devices.find(x => x.device === device);
    $('#ja-version').textContent = [pluginVersion && `Vers ${pluginVersion}`, d && d.here && d.skill && `Skill ${d.skill}`].filter(Boolean).join(' ');
}

function refresh() {
    get('robots').then(j => {
        devices = j.devices || [];
        pluginVersion = j.version || '';
        const key = JSON.stringify([pluginVersion, devices]);
        if (key === lastKey) return;
        lastKey = key;
        drawDevices();
        drawVersion();
        if (!testing) drawPane();
    }).catch(e => say(e.message, true));
}

export function render(container) {
    voiceText = VOICE_SAMPLES[0];
    moodData = null;                         // the feelings' numbers fresh from the plugin (saved elsewhere meanwhile?)
    for (const k in moodEdit) delete moodEdit[k];            // a fresh page starts from the plain sample, not text typed last time
    root = container;
    container.innerHTML = `
        <style>
            #app-content-jibo { scrollbar-gutter:stable; }      /* a tall tab's scrollbar does not push the page aside */
            .ja-row { display:flex; gap:10px; align-items:center; margin:6px 0; }
            #ja-every.ja-off { opacity:.45; }
            /* #ja-wrap ...: stronger than Sapphire's own input[type="range"] rules (shared.css), which made the handle small
               and put it beside its ticks (2026-12-15) */
            #ja-wrap input[type="range"].ja-slider { -webkit-appearance:none; appearance:none; display:block; width:100%; min-width:0; max-width:none; height:26px; margin:0; padding:0; border:0; outline:none;
                         cursor:pointer; background:transparent; box-sizing:border-box; }
            #ja-wrap input[type="range"].ja-slider::-webkit-slider-runnable-track { height:14px; border-radius:7px; background:var(--bg-tertiary, #2a3040); border:1px solid var(--border); box-sizing:border-box; }
            #ja-wrap input[type="range"].ja-slider::-moz-range-track { height:14px; border-radius:7px; background:var(--bg-tertiary, #2a3040); border:1px solid var(--border); box-sizing:border-box; }
            #ja-wrap input[type="range"].ja-slider::-webkit-slider-thumb, #ja-wrap input[type="range"].ja-slider:hover::-webkit-slider-thumb, #ja-wrap input[type="range"].ja-slider:focus::-webkit-slider-thumb, #ja-wrap input[type="range"].ja-slider::-webkit-slider-thumb:hover { -webkit-appearance:none; box-sizing:border-box; width:26px; height:26px; border-radius:6px; border:2px solid #fff; background:var(--accent-blue, #3a7bd5); box-shadow:none; transform:none; cursor:grab; margin:-7px 0 0; }
            #ja-wrap input[type="range"].ja-slider::-moz-range-thumb { box-sizing:border-box; width:26px; height:26px; border-radius:6px; border:2px solid #fff; background:var(--accent-blue, #3a7bd5); box-shadow:none; transform:none; cursor:grab; }
            #ja-wrap input[type="range"].ja-slider:focus-visible::-webkit-slider-thumb { box-shadow:0 0 0 3px var(--text-muted); }
            #ja-wrap input[type="range"].ja-slider:active::-webkit-slider-thumb { cursor:grabbing; } #ja-wrap input[type="range"].ja-slider:active::-moz-range-thumb { cursor:grabbing; }
            #ja-wrap input[type="range"].ja-slider:disabled, #ja-wrap input[type="range"].ja-slider:disabled::-webkit-slider-thumb { cursor:default; }
            .ja-ticks { position:relative; height:36px; margin:8px 14px 0; }       /* 14 = half the handle + the track's border */
            .ja-ticks i { position:absolute; top:0; width:2px; height:12px; margin-left:-1px; background:var(--text-muted); }
            .ja-ticks span { position:absolute; top:16px; left:50%; transform:translateX(-50%); font-style:normal; font-size:13px; color:var(--text-muted); }
            .ja-slider:disabled, .ja-slider:disabled::-webkit-slider-thumb { cursor:default; }
            .ja-ringstate { font-size:14px; font-weight:400; color:var(--text-muted); margin-left:10px; }
            .ja-ringstate.ja-on { color:var(--success, #34c77b); font-weight:600; }
            .ja-big { display:inline-flex; flex-direction:column; align-items:center; justify-content:center; gap:2px;
                      min-width:118px; padding:10px 14px; font-size:15px; }
            .ja-big:focus { outline:none; box-shadow:none; }
            .ja-n { font-size:11px; color: var(--text-muted); white-space:nowrap; }
            .ja-egrid { display:grid; grid-template-columns:repeat(auto-fill, minmax(118px, 1fr)); gap:8px; }   /* Eye: one set of columns */
            .ja-egrid .ja-big { min-width:0; width:100%; box-sizing:border-box; margin:0; }
            #ja-say-go, #ja-say-stop { padding:6px 14px; }
            .ja-voice-cols { display:grid; grid-template-columns:repeat(auto-fit, minmax(440px, 1fr)); gap:28px 48px; align-items:start; }   /* Voice: left = volume/say/sounds, right = Feelings */
            .ja-voice-cols > * { min-width:0; }
            .ja-samples { display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:10px; }   /* the whole sentence, never cut */
            .ja-samples .ja-sample { width:100%; margin:0; padding:7px 14px; font-size:16px; line-height:1.3; text-align:left; white-space:normal; height:auto; box-sizing:border-box; }
            .ja-eye:disabled { opacity:.5; cursor:wait; }
            .ja-cam:disabled { opacity:.5; cursor:wait; }
            .ja-big.ja-live-on, .ja-big.ja-live-on:hover { background:var(--success, #2e7d32); border-color:var(--success, #2e7d32); color:#fff; }
            .ja-bb { width:100px; min-width:0; padding:8px 4px; font-size:14px; white-space:nowrap; }   /* Body: one size */
            .ja-bb small { font-size:11px; opacity:.7; line-height:1; }
            .ja-bgrid { display:grid; grid-template-columns:repeat(auto-fill, 100px); gap:6px; }
            .ja-brow { display:flex; gap:8px; align-items:center; margin:8px 0; } .ja-blabel { min-width:46px; }
            .ja-turn { touch-action:none; } .ja-big.ja-held { outline:2px solid var(--accent-blue, #3a7bd5); }
            .ja-tabs button { border:none; background:none; padding:8px 14px; color:var(--text-muted); border-bottom:2px solid transparent; cursor:pointer; }
            .ja-tabs button.active { color:var(--text); border-bottom-color: var(--accent-blue, #3a7bd5); }
        </style>
        <div id="ja-wrap" style="max-width:1360px;margin:0 auto;padding:18px">
            <div style="display:flex;align-items:center;gap:12px;margin-bottom:6px">
                <img src="/plugin-web/jibo/app/jibo-avatar-64.png" alt="" width="48" height="48">
                <div><h2 style="margin:0">Jibo Avatar</h2>
                    <div class="text-muted" style="font-size:var(--font-sm)">Try Jibo's parts by hand. A test runs only while this page is open and in view.</div></div>
            </div>
            <div style="display:flex;gap:10px;align-items:center;margin:10px 0">
                <select id="ja-device"></select><span id="ja-one" class="text-muted"></span>
            </div>
            <div class="ja-tabs" style="border-bottom:1px solid var(--border);margin-bottom:14px"><button type="button" class="${tab === 'ring' ? 'active' : ''}" data-tab="ring">Light Ring</button><button type="button" class="${tab === 'eye' ? 'active' : ''}" data-tab="eye">Eye</button><button type="button" class="${tab === 'ears' ? 'active' : ''}" data-tab="ears">Ears</button><button type="button" class="${tab === 'camera' ? 'active' : ''}" data-tab="camera">Camera</button><button type="button" class="${tab === 'voice' ? 'active' : ''}" data-tab="voice">Voice</button><button type="button" class="${tab === 'body' ? 'active' : ''}" data-tab="body">Body</button></div>
            <div id="ja-pane"></div>
            <div id="ja-msg" class="text-muted" style="margin-top:12px;min-height:1.4em"></div>
            <div id="ja-version" class="text-muted" title="Page ${PAGE_VERSION}" style="margin-top:24px;font-size:11px;text-align:right"></div>
        </div>`;
    $('#ja-device').addEventListener('change', e => { if (testing) stopTest('another device was picked'); device = e.target.value; drawVersion(); drawPane(); });
    container.querySelectorAll('.ja-tabs button').forEach(b => b.addEventListener('click', () => {
        if (b.dataset.tab === tab) return;
        if (testing) stopTest('the tab was switched');
        tab = b.dataset.tab;
        container.querySelectorAll('.ja-tabs button').forEach(x => x.classList.toggle('active', x === b));
        say('');
        drawPane();
    }));
    document.addEventListener('visibilitychange', onHidden);
    window.addEventListener('pagehide', onPageHide);
    lastKey = '';
    refresh();
    pollTimer = setInterval(refresh, 3000);
    return teardown;
}

function teardown() {
    stopTest('the page was left');
    stopEars(); stopFrames(); clearTimeout(voiceTimer);
    clearInterval(pollTimer); pollTimer = null;
    document.removeEventListener('visibilitychange', onHidden);
    window.removeEventListener('pagehide', onPageHide);
    root = null;
}

export function cleanup() { teardown(); }

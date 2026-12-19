// Jibo Avatar: our mini Jibo picture in place of the eye emoji wherever Sapphire shows the Jibo Avatar app
// (2026-12-11, user asked). Sapphire's icon setting takes an emoji only and writes it as text, so this script, which
// Sapphire loads for the plugin in its page (web/main.js), swaps that text for the picture after Sapphire draws it:
//   the Apps grid tile (.app-tile[data-app="jibo"] .app-tile-icon)
//   the open app's title (.app-host-title beside #app-content-jibo)
//   an Apps menu entry (.nav-flyout-item[data-app="jibo"]) and a rail button ([data-view="app-jibo"] .nav-icon)
// Nothing in Sapphire is changed: if its markup changes one day, the eye emoji simply shows again.
// Also (2026-12-11, user asked): in a Jibo Avatar device window, Sapphire's "Nothing to run yet." under a tab with no
// actions is hidden. A Jibo Avatar window is known by our own setting fields in it (OUR_FIELDS).
// The Try rows of Jibo's own actions are hidden too (2026-12-15, user: Apps > Jibo Avatar does all of that better). Only
// hidden in this window: the actions stay in device_driver.describe(), because the AI uses that same list.
// Sapphire's "Sapphire may use this" switch is hidden on Ears, Camera and Body (2026-12-15, user: On/Off is all we need).
// One found off is turned on, saved at once: hidden, it could not be turned on by hand.
// Voice tab (2026-12-11, user asked): "Jibo's volume" is a 1-10 slider that shows Jibo's own volume as he has it and
// sets him as it moves (the number field stays, hidden, so Save stores the same value).
// Camera tab (2026-12-15, user asked): Cameras on has the first line to itself, its text on the right of the switch.
// Touch tab (2026-12-15, user asked): six lights under the On/Off switch show the head pads as they are touched.
const APP = 'jibo';
const PIC = '/plugin-web/jibo/app/jibo-avatar-64.png';
const EMOJI = '\u{1F441}\u{FE0F}';
const MARK = 'jaPic';

function pic(sizeEm) {
    const img = document.createElement('img');
    img.src = PIC;
    img.alt = '';
    img.dataset[MARK] = '1';
    img.style.cssText = `height:${sizeEm}em;width:auto;vertical-align:middle;display:inline-block`;
    return img;
}

// Replace a leading eye emoji in a text node of el with the picture (once).
function swapLeading(el, sizeEm) {
    if (!el || el.querySelector(`img[data-${MARK.replace(/[A-Z]/g, c => '-' + c.toLowerCase())}]`)) return;
    const node = Array.from(el.childNodes).find(n => n.nodeType === 3 && n.nodeValue.trim());
    if (!node || !node.nodeValue.trimStart().startsWith(EMOJI.slice(0, 2))) return;
    node.nodeValue = node.nodeValue.trimStart().replace(/^\u{1F441}\u{FE0F}?/u, ' ');
    el.insertBefore(pic(sizeEm), node);
}

function patch() {
    document.querySelectorAll(`.app-tile[data-app="${APP}"] .app-tile-icon`).forEach(el => {
        if (el.dataset[MARK]) return;
        el.dataset[MARK] = '1';
        el.textContent = '';
        el.appendChild(pic(1.15));
    });
    const content = document.getElementById(`app-content-${APP}`);
    if (content) swapLeading(content.closest('.app-host')?.querySelector('.app-host-title'), 1.25);
    document.querySelectorAll(`.nav-flyout-item[data-app="${APP}"]`).forEach(el => swapLeading(el, 1.2));
    document.querySelectorAll(`[data-view="app-${APP}"] .nav-icon`).forEach(el => {
        if (el.dataset[MARK]) return;
        el.dataset[MARK] = '1';
        el.textContent = '';
        el.appendChild(pic(1.1));
    });
}

const SCRIPT_VERSION = '2.8.3';
const NOTHING = 'Nothing to run yet.';

function hideNothing() {
    document.querySelectorAll('#dev-modal').forEach(modal => {
        if (!modal.querySelector(OUR_FIELDS)) return;                    // another device's window: leave it alone
        modal.querySelectorAll('.setting-help').forEach(el => {
            if (el.textContent.trim() !== NOTHING) return;
            const block = el.parentElement;                              // the actions block: only that line inside
            if (block && block.children.length <= 3 && !block.querySelector('[data-action]')) block.style.display = 'none';
        });
    });
}

// Every action device_driver.describe() offers (a new one there must be added here, or its tab shows the Try rows again). A block with any other action in it (another connection of the same
// device) stays as Sapphire drew it.
const OUR_ACTIONS = new Set(['look', 'turn', 'search', 'gesture', 'play', 'home', 'stop', 'feel', 'blink', 'emoji', 'say', 'laugh', 'giggle', 'cry', 'sob',
    'color', 'glow', 'flicker', 'rainbow', 'off']);
function hideTry() {
    ourModals().forEach(modal => {
        new Set(Array.from(modal.querySelectorAll('[data-action]'), row => row.parentElement)).forEach(block => {
            if (block.dataset.jaTry || !block.querySelector('.dev-try')) return;
            block.dataset.jaTry = '1';
            const names = Array.from(block.querySelectorAll('[data-action]'), row => row.dataset.action);
            if (names.every(n => OUR_ACTIONS.has(n))) block.style.display = 'none';
        });
    });
}

const MAY_USE = ['mic', 'camera', 'ptz'];
function hideMayUse() {
    ourModals().forEach(modal => {
        const off = [];
        MAY_USE.forEach(cap => {
            const row = modal.querySelector(`.setting-row[data-key="lock.${cap}"]`);
            if (!row || row.dataset.ja) return;
            const box = row.querySelector('input[type="checkbox"]');
            if (!box) return;
            row.dataset.ja = '1';
            row.style.display = 'none';
            if (!box.checked) { box.checked = true; off.push([cap, row, box]); }     // Save reads the box too
        });
        const device = deviceOf(modal);
        if (!off.length) return;
        const back = () => off.forEach(([, row, box]) => { box.checked = false; row.style.display = ''; });
        if (!device) { back(); return; }
        fetch('/api/devices/' + encodeURIComponent(device), {
            method: 'PUT', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json',
                       'X-CSRF-Token': document.querySelector('meta[name="csrf-token"]')?.content || '' },
            body: JSON.stringify({ locked: Object.fromEntries(off.map(([cap]) => [cap, false])) }),
        }).then(r => { if (!r.ok) throw new Error('HTTP ' + r.status);
            console.log('[Jibo Avatar] the AI may now use: ' + off.map(([cap]) => cap).join(', ')); })
            .catch(e => { back(); console.warn('[Jibo Avatar] "Sapphire may use this" not saved: ' + e.message); });
    });
}

const API = '/api/plugin/jibo/test/';
function jget(path, params) {
    return fetch(API + path + '?' + new URLSearchParams(params || {}), { credentials: 'same-origin', cache: 'no-store' })
        .then(r => r.json().then(j => (r.ok ? j : Promise.reject(new Error(j.error || ('HTTP ' + r.status))))));
}
// A Jibo Avatar window: it holds our own setting fields. In the Devices window Sapphire names a field's input
// "ps-jibo.<key>" (the plugin's name in front: seen live 2026-12-11), elsewhere "ps-<key>": match both.
const fieldSel = key => `[id="ps-${key}"], [id="ps-jibo.${key}"]`;
const OUR_FIELDS = ['jibo_volume', 'light_enabled', 'eye_enabled', 'voice_enabled'].map(fieldSel).join(', ');
function ourModals() {
    return Array.from(document.querySelectorAll('#dev-modal')).filter(modal => modal.querySelector(OUR_FIELDS));
}
function deviceOf(modal) {                     // the window's title is "<icon> <device id>"
    const h = modal.closest('.modal, .modal-content, [role="dialog"]')?.querySelector('.modal-header h3')
        || document.querySelector('.modal-header h3');
    const words = (h?.textContent || '').trim().split(/\s+/);
    return words.length > 1 ? words.slice(1).join(' ') : '';
}

function voiceTab() {
    ourModals().forEach(modal => {
        const num = modal.querySelector(fieldSel('jibo_volume'));
        if (num && !num.dataset.ja) {
            num.dataset.ja = '1';
            num.style.display = 'none';
            const wrap = document.createElement('div');
            wrap.style.cssText = 'display:flex;align-items:center;gap:10px';
            wrap.innerHTML = '<input type="range" min="1" max="10" step="1" style="flex:1;min-width:120px">'
                + '<b style="min-width:2ch;text-align:right"></b><span style="color:var(--error,#e53935);font-size:var(--font-xs,12px)"></span>';
            num.after(wrap);
            const [slider, shown, note] = wrap.children;
            const show = (v) => { slider.value = v; shown.textContent = v; note.textContent = ''; };
            slider.value = Number(num.value) || 7; shown.textContent = '…';
            const device = deviceOf(modal);
            jget('volume', { device }).then(j => {
                show(j.volume);
                if (String(num.value) !== String(j.volume)) {
                    num.value = j.volume;                                  // the form now holds Jibo's own value
                }
            }).catch(e => { note.textContent = e.message; });
            slider.addEventListener('input', () => { shown.textContent = slider.value; });
            slider.addEventListener('change', () => {
                const v = slider.value;
                num.value = v;
                num.dispatchEvent(new Event('input', { bubbles: true }));
                num.dispatchEvent(new Event('change', { bubbles: true }));
                jget('volume', { device, set: v }).then(j => show(j.volume))
                    .catch(e => { note.textContent = e.message; });
            });
        }
    });
}

// The pads as Jibo sends them: front, middle, back on his left, then the same on his right.
const PADS = ['Front Left', 'Middle Left', 'Back Left', 'Front Right', 'Middle Right', 'Back Right'];
const TOUCH_EVERY_MS = 200;
function touchTab() {
    ourModals().forEach(modal => {
        const field = modal.querySelector(fieldSel('touch_enabled'));
        const row = field && field.closest('.setting-row');
        if (!row || row.dataset.ja) return;
        row.dataset.ja = '1';
        const box = document.createElement('div');
        box.style.cssText = 'grid-column:1/-1;margin:14px 0 6px';
        box.innerHTML = '<div style="display:grid;grid-template-columns:1fr 1fr;gap:10px 14px;max-width:420px">'
            + [0, 3, 1, 4, 2, 5].map(i => `<div data-pad="${i}" style="display:flex;align-items:center;gap:10px;padding:8px 12px;`
                + 'border:1px solid var(--border);border-radius:6px"><span style="width:14px;height:14px;border-radius:50%;'
                + `flex:none;background:var(--bg-tertiary,#444)"></span>${PADS[i]}</div>`).join('')
            + '</div><div class="setting-help" style="margin-top:8px;min-height:1.4em"></div>';
        row.after(box);
        const lights = Array.from(box.querySelectorAll('[data-pad]')), note = box.lastElementChild;
        const device = deviceOf(modal);
        const show = (pads, text) => {
            lights.forEach(el => {
                const on = !!pads[+el.dataset.pad], dot = el.firstElementChild;
                dot.style.background = on ? '#4caf50' : 'var(--bg-tertiary,#444)';
                dot.style.boxShadow = on ? '0 0 8px #4caf50' : '';
                el.style.borderColor = on ? '#4caf50' : 'var(--border)';
            });
            if (note.textContent !== text) note.textContent = text;
        };
        // The switch works on Jibo at once; Save keeps it. Left without Save, he goes back to the saved setting (the hub).
        let changed = false, asking = false, timer = 0;
        const tick = () => {
            clearTimeout(timer);
            if (asking || !box.isConnected) return;                        // the window was closed or drawn again
            if (document.hidden || !box.offsetParent) { timer = setTimeout(tick, 500); return; }      // another tab is open
            const want = field.checked;
            asking = true;
            jget('touch', changed ? { device, try: want ? 1 : 0 } : { device }).then(j => {
                if (want === field.checked) show(j.pads || [], (j.note || (j.on ? "Touch Jibo's head: left and right are his own." : ''))
                    + (changed && !j.note.startsWith('Jibo') ? ' Not saved yet.' : ''));
                return want === field.checked ? TOUCH_EVERY_MS : 0;
            }).catch(e => { show([], e.message); return 2000; }).then(ms => { asking = false; timer = setTimeout(tick, ms); });
        };
        field.addEventListener('change', () => { changed = true; if (!field.checked) show([], 'Touch is off. Not saved yet.'); tick(); });
        tick();
    });
}

function cameraTab() {
    ourModals().forEach(modal => {
        const row = modal.querySelector(fieldSel('camera_enabled'))?.closest('.setting-row');
        const label = row?.querySelector('.setting-label'), input = row?.querySelector('.setting-input');
        const name = label?.querySelector('label'), help = label?.querySelector('.setting-help');
        if (!name || !input || !help || row.dataset.ja) return;
        row.dataset.ja = '1';
        row.style.cssText += ';grid-column:1/-1;grid-template-columns:auto auto 1fr;gap:4px 14px;align-items:center';
        label.style.display = 'contents';                                 // its two parts stand in the row themselves
        name.style.cssText += ';order:1;margin:0;white-space:nowrap';
        input.style.cssText += ';order:2;min-width:0';
        help.style.cssText += ';order:3;margin:0 0 0 10px';
        ['curious', 'notices'].forEach(key => {                           // the menus side by side, level with each other
            const menu = modal.querySelector(fieldSel(key))?.closest('.setting-row');
            if (menu) menu.style.cssText += ';grid-template-rows:1fr auto;border-bottom:none';
        });
    });
}

let queued = false;
function soon() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; try { patch(); } catch (e) { /* cosmetic only */ }
        try { hideNothing(); } catch (e) { /* cosmetic only */ }
        try { hideTry(); } catch (e) { /* the rows just stay */ }
        try { hideMayUse(); } catch (e) { /* the switch just stays */ }
        try { cameraTab(); } catch (e) { /* Sapphire's own layout stays */ }
        try { touchTab(); } catch (e) { /* the switch still works */ }
        try { voiceTab(); } catch (e) { /* the plain field still works */ } });
}

export default {
    init() {
        console.log(`[Jibo Avatar] page script ${SCRIPT_VERSION}`);
        soon();
        new MutationObserver(soon).observe(document.body, { childList: true, subtree: true });
    },
};

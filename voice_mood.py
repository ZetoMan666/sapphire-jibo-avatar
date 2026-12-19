"""His voice carries the feeling of each sentence (2.49.0, user 2026-12-17: "adding excitement, anger or love to a message
along with our light ring and animations could be powerful").

The same mood that colours his ring (ring_talk.mood) now also shapes the sound of that one sentence, right before it
is sent to Jibo (device_driver._speak). Kokoro reads every sentence in one tone; this changes, per sentence:
  tempo   faster / slower, the pitch unchanged (WSOLA time-stretch: overlapping 40 ms pieces, each placed where it
          fits the last one best, so the voice does not warble)
  pitch   higher / lower, the tempo unchanged (stretched, then resampled back to its length)
  gain    louder / softer, with a soft limiter so nothing clips
  pause   a little silence first (sad, love: a breath before the words)
  tremble a slight shake in the loudness (scared), like his trembling violet ring; since 2.52.0 also in the pitch
Sapphire's own pitch setting (the AI's set_voice tool) resamples, so pitch and speed move together; here they are
apart: sad is slower AND lower. Numpy only (scipy if there, for a cleaner resample): nothing to install.
Setting "Voice shows feelings" (Voice tab): off | subtle (default) | strong.
2.50.0 (user 2026-12-17: "a test feature so we can modify and tweak the speed/pitch ... save those settings in the test
app"): Apps > Jibo Avatar > Voice > Feelings in his voice tunes each mood (speed, pitch, volume, pause, tremble), tries
it on Jibo, and saves it to user/plugin_state/jibo_voice_moods.json (kept through plugin updates). The saved numbers
are the Subtle ones; Strong is the same changes x STRONG.
2.51.0 (user 2026-12-17: "allow the user to change the default setting ... any user can make the voice any way they
want"): 'calm' is now the NORMAL VOICE, tunable and saved like a feeling. It shapes EVERY sentence on Jibo (also with
"Voice shows feelings: off", which only turns the feelings off); a feeling is applied on top of it (combine():
speed/pitch/volume multiply, pauses add, the stronger tremble wins). Only Jibo's speaker: Sapphire's own voice
settings and her web UI's voice are not touched.
"""
import json
import logging
import os
import threading

import numpy as np

logger = logging.getLogger('plugins.jibo')

# mood: tempo, pitch, gain, pause before (s), tremble depth  (subtle; strong = the changes x STRONG)
PROFILES = {
    'calm':      (1.00, 1.00, 1.00, 0.00, 0.00),
    'happy':     (1.04, 1.03, 1.06, 0.00, 0.00),
    'excited':   (1.10, 1.06, 1.14, 0.00, 0.00),
    'laugh':     (1.06, 1.05, 1.08, 0.00, 0.00),
    'surprised': (1.03, 1.07, 1.10, 0.00, 0.00),
    'curious':   (0.98, 1.02, 1.00, 0.00, 0.00),
    'love':      (0.93, 0.98, 0.85, 0.15, 0.00),
    'sad':       (0.88, 0.95, 0.80, 0.30, 0.00),
    'worried':   (1.04, 1.02, 0.90, 0.00, 0.00),
    'scared':    (1.08, 1.04, 0.85, 0.00, 0.18),
    'angry':     (1.05, 0.97, 1.22, 0.00, 0.00),
}
FIELDS = ('tempo', 'pitch', 'gain', 'pause', 'tremble')
LIMITS = {'tempo': (0.6, 1.5), 'pitch': (0.75, 1.3), 'gain': (0.4, 1.8), 'pause': (0.0, 1.5), 'tremble': (0.0, 0.5)}
SAMPLES = {
    'calm': "Hello! This is my normal voice, coming from Jibo.",
    'happy': "Good morning! It's a lovely day today.",
    'excited': "We found the cat! She was on the cushion the whole time!",
    'laugh': "Ha, that's the funniest thing I've heard all day.",
    'surprised': "Wow, I can't believe you did that!",
    'curious': "Hmm, what is that thing on the shelf?",
    'love': "I love having you here with me.",
    'sad': "I'm sorry. I couldn't find her anywhere.",
    'worried': "Be careful, that looks a little wobbly.",
    'scared': "Did you hear that noise? Something moved over there.",
    'angry': "That's not fair, and I won't let it go.",
}
STRONG = 1.8
_lock = threading.Lock()
_saved = {'stamp': None, 'moods': {}}


def _file():
    try:
        from core.paths import PLUGIN_STATE_DIR
        return os.path.join(str(PLUGIN_STATE_DIR), 'jibo_voice_moods.json')
    except Exception:
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'voice_moods.json')


def saved():
    """The tuned moods {mood: (tempo, pitch, gain, pause, tremble)} (re-read when the file changes)."""
    f = _file()
    try:
        stamp = os.path.getmtime(f)
    except OSError:
        return {}
    with _lock:
        if _saved['stamp'] != stamp:
            try:
                raw = json.load(open(f, encoding='utf-8'))
                _saved['moods'] = {m: clean(v) for m, v in (raw.get('moods') or {}).items() if m in PROFILES}
            except Exception as e:
                logger.warning(f"[JIBO] voice moods file unreadable ({e}): defaults used")
                _saved['moods'] = {}
            _saved['stamp'] = stamp
        return dict(_saved['moods'])


def clean(v):
    """5 numbers inside LIMITS, from a list or a {field: n} dict."""
    if isinstance(v, dict):
        v = [v.get(k) for k in FIELDS]
    out = []
    for k, x in zip(FIELDS, list(v) + [None] * 5):
        lo, hi = LIMITS[k]
        try:
            x = float(x)
        except (TypeError, ValueError):
            x = PROFILES['calm'][FIELDS.index(k)]
        out.append(round(min(hi, max(lo, x)), 3))
    return tuple(out)


def current(mood):
    """The values a mood speaks with now: saved, else the default."""
    return saved().get(mood) or PROFILES.get(mood)


def save(mood, values):
    """Keep these values for this mood (None = back to the default). Returns what it speaks with now."""
    if mood not in PROFILES:                        # 'calm' = the normal voice (2.51.0)
        raise ValueError(f"no mood '{mood}'")
    moods = saved()
    if values is None:
        moods.pop(mood, None)
    else:
        moods[mood] = clean(values)
    f = _file()
    os.makedirs(os.path.dirname(f), exist_ok=True)
    tmp = f + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump({'moods': {m: dict(zip(FIELDS, v)) for m, v in moods.items()}}, fh, indent=2)
    os.replace(tmp, f)
    with _lock:                                     # this copy knows at once (two saves within one mtime tick)
        _saved['moods'], _saved['stamp'] = dict(moods), os.path.getmtime(f)
    logger.info(f"[JIBO] voice mood {mood} " + (f"saved: {dict(zip(FIELDS, moods[mood]))}" if values is not None else "back to its default"))
    return current(mood)
TREMBLE_HZ = 6.0
TREMBLE_PITCH = 0.08     # 2.52.0 (user): tremble also wobbles the pitch: up to +-8% x the slider (50% -> +-4%, ~70 cents)
WIN_S, TOL_S = 0.040, 0.010


def wobble(y, rate, depth):
    """A shaky voice: the pitch bends up and down (vibrato), read through a delay that swings back and forth. The speed
    drifts between ~5 and 7 per second so it sounds nervous, not like a machine. `depth` = the Tremble slider (0..0.5)."""
    if depth <= 0 or len(y) < 2:
        return y
    t = np.arange(len(y), dtype=np.float64) / rate
    hz = TREMBLE_HZ + 0.9 * np.sin(2 * np.pi * 0.7 * t)                 # the wobble speed itself drifts
    phase = 2 * np.pi * np.cumsum(hz) / rate
    dev = depth * TREMBLE_PITCH                                          # the largest pitch change, as a fraction
    delay = dev * rate / (2 * np.pi * TREMBLE_HZ) * (1 - np.cos(phase))  # samples; its slope = the pitch change
    pos = np.clip(np.arange(len(y)) - delay, 0, len(y) - 1)
    return np.interp(pos, np.arange(len(y)), y).astype(np.float32)


def combine(base, feel):
    """The normal voice with a feeling on top: speed/pitch/volume multiply, pauses add, the stronger tremble wins."""
    t, f, g, pause, trem = base
    t2, f2, g2, pause2, trem2 = feel
    return clean([t * t2, f * f2, g * g2, pause + pause2, max(trem, trem2)])


def amounts(mood, level):
    """(tempo, pitch, gain, pause, tremble) for a sentence in a mood at a level ('off' | 'subtle' | 'strong'): the
    normal voice, with the mood on top unless it is calm or the level is off. None = leave the sound as it is."""
    base = current('calm')
    feel = current(mood) if mood and mood != 'calm' and level != 'off' else None
    if feel and level == 'strong':
        t, f, g, pause, trem = feel
        k = STRONG
        feel = (1 + (t - 1) * k, 1 + (f - 1) * k, 1 + (g - 1) * (k - 0.3), pause * 1.5, min(0.35, trem * 1.5))
    a = combine(base, feel) if feel else clean(base)
    return None if a == PROFILES['calm'] else a


def stretch(x, tempo, rate):
    """WSOLA: the same voice, `tempo` times as fast (len / tempo samples), the pitch kept."""
    if abs(tempo - 1.0) < 0.005 or len(x) < rate * WIN_S * 3:
        return x
    win = int(rate * WIN_S) // 2 * 2
    hop = win // 2
    tol = int(rate * TOL_S)
    w = np.hanning(win).astype(np.float32)
    xp = np.concatenate([np.zeros(tol, np.float32), x, np.zeros(win + tol, np.float32)])
    n_out = int(len(x) / tempo)
    frames = n_out // hop + 1
    y = np.zeros(frames * hop + win, np.float32)
    ws = np.zeros_like(y)
    prev = None
    for k in range(frames):
        nominal = tol + int(k * hop * tempo)
        if nominal + win + tol > len(xp):
            break
        if prev is None:
            start = nominal
        else:
            want = xp[prev + hop: prev + hop + win]           # what naturally follows the last piece
            lo = max(0, nominal - tol)
            region = xp[lo: nominal + tol + win]
            if len(want) < win or len(region) < win:
                start = nominal
            else:
                c = np.correlate(region, want, mode='valid')
                start = lo + int(np.argmax(c))
        y[k * hop: k * hop + win] += xp[start: start + win] * w
        ws[k * hop: k * hop + win] += w
        prev = start
    y = y / np.maximum(ws, 1e-3)
    return y[:n_out]


def _resample(x, n):
    if n == len(x) or n < 2:
        return x
    try:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(n, len(x))
        up, down = n // g, len(x) // g
        if up <= 4000 and down <= 4000:
            return resample_poly(x, up, down).astype(np.float32)[:n]
    except Exception:
        pass
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def shape_pcm(pcm, rate, mood, level='subtle', values=None, base=None):
    """S16LE mono PCM -> the same words in that mood. The test page passes its sliders: `values` (the feeling's, or the
    normal voice's when mood is 'calm') and `base` (the normal voice it is tried on; None = the saved one). (pcm, changed?)"""
    if values is not None:
        b = clean(base) if base is not None else clean(current('calm'))
        a = clean(values) if mood == 'calm' else combine(b, clean(values))
        if a == PROFILES['calm']:
            a = None
    else:
        a = amounts(mood, level)
    if a is None or not pcm:
        return pcm, False
    tempo, pitch, gain, pause, trem = a
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    n_final = int(len(x) / tempo)
    y = stretch(x, tempo / pitch, rate)                        # the length it needs before the pitch resample
    y = _resample(y, n_final)                                  # played back: pitch x `pitch`, length n / tempo
    if trem > 0:
        y = wobble(y, rate, trem)                              # the pitch shakes (2.52.0) ...
        t = np.arange(len(y), dtype=np.float32) / rate         # ... and so does the loudness
        y = y * (1.0 - trem * 0.5 * (1 + np.sin(2 * np.pi * TREMBLE_HZ * t)))
    y = y * gain
    peak = float(np.max(np.abs(y))) if len(y) else 0.0
    if peak > 0.9:                                             # soft limiter: louder, never clipped
        y = np.tanh(y * 1.2) / np.tanh(1.2)
    if pause > 0:
        y = np.concatenate([np.zeros(int(rate * pause), np.float32), y])
    out = (np.clip(y, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
    return out, True

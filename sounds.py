"""Jibo laughs, giggles, cries and sobs (user 2026-12-15).

WAV files, 24 kHz mono like the voice. The plugin ships none (2.59.0): the laughs and the giggle are Jibo's own recordings,
which every Jibo has, so the robot sends them once (fetch(); skill 2.19.0) and they are kept in Sapphire's plugin_state
folder. He has no crying sound: cry and sob are made from his own sad sounds (build()). They go to his speaker in one piece with the sentence that follows, so
the order is always right and the light ring blinks with them too (ring_talk.py).
"""
import base64
import glob
import os
import random
import re
import time
import wave

from . import animlib

_OWN = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sounds')      # used instead when the folder is there
RATE = 24000
CLIPS = ('laugh1', 'laugh2', 'giggle', 'sad1', 'sad2')       # what the skill sends (its lib/sounds.js knows the files)
KINDS = ('laugh', 'giggle', 'cry', 'sob')
AGAIN_S = 6                     # the same sound not again this soon (a reply can come twice: its stream, then whole)
_WANT = [(re.compile(p, re.I), k) for p, k in (
    (r'\b(giggl\w*|chuckl\w*|snicker\w*|titters?)\b', 'giggle'),
    (r'\b(laugh(?:s|ing|ter)?|cackl\w*|cracks up|bursts? out laughing)\b', 'laugh'),
    (r'\b(sob(?:s|bing)?|weep\w*|wail\w*|bawl\w*|bursts? into tears)\b', 'sob'),
    (r'\b(cry|cries|crying|whimper\w*|sniffl\w*|tears? up|tearful\w*|in tears)\b', 'cry'),
)]
_NOT = re.compile(r"\b(not|never|without|almost|nearly|tries|trying|holds? back|stops?|no longer)\b", re.I)


def _dir():
    return _OWN if os.path.isdir(_OWN) else os.path.join(animlib.STORE, 'sounds')


def complete():
    return all(versions(k) for k in KINDS)


def fetch(robot):
    """Jibo's own recordings, asked from the robot and turned into the sounds here. Returns a line for the log."""
    clips = {}
    for name in CLIPS:
        out = robot.request({'type': 'sound', 'name': name}, timeout=30)
        if not out.get('ok'):
            return f"his own sounds were not received ({name}: {out.get('error')}): no laughing or crying aloud"
        clips[name] = base64.b64decode(out.get('pcm') or '')
    made = build(clips)
    where = _dir()
    os.makedirs(where, exist_ok=True)
    for name, data in made.items():
        tmp = os.path.join(where, name + '.part')
        with wave.open(tmp, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(data)
        os.replace(tmp, os.path.join(where, name + '.wav'))
    return f"his own sounds stored: {len(made)} laughs, giggles, cries and sobs"


def build(clips):
    """{name: S16LE 24 kHz mono} of every sound, from Jibo's recordings {CLIPS: S16LE 24 kHz mono}."""
    import numpy as np
    rng = np.random.default_rng(4)

    def load(name):                                    # without the silence around it
        x = np.frombuffer(clips[name][:len(clips[name]) // 2 * 2], dtype='<i2').astype(float)
        loud = np.where(abs(x) > abs(x).max() * .02)[0] if len(x) else []
        if len(loud) < RATE // 10:
            raise ValueError(f'{name} is empty')
        return x[max(0, loud[0] - 240):loud[-1] + 480]

    def norm(x, rms=2600):                             # all equally loud
        e = np.sqrt(np.convolve(x ** 2, np.ones(1200) / 1200, 'same'))
        x = x * rms / np.percentile(e[e > e.max() * .1], 80)
        return x * min(1, 24000 / abs(x).max())

    def fade(x, a=.012, b=.05):
        x = x.copy()
        i, j = int(a * RATE), int(b * RATE)
        x[:i] *= np.linspace(0, 1, i)
        x[-j:] *= np.linspace(1, 0, j)
        return x

    def pitch(x, f):
        return np.interp(np.arange(0, len(x) - 1, f), np.arange(len(x)), x)

    def gap(s):
        return np.zeros(int(s * RATE))

    def breath(s, g=500):                              # a short shaky breath in
        n = int(s * RATE)
        w = rng.normal(size=n)
        w = np.convolve(w, np.ones(6) / 6, 'same') - np.convolve(w, np.ones(40) / 40, 'same')
        t = np.arange(n) / RATE
        return w / w.std() * g * np.sin(np.pi * np.arange(n) / n) ** 1.5 * (.75 + .25 * np.sin(2 * np.pi * 11 * t))

    l1, l2, g, s, e = load('laugh1'), load('laugh2'), load('giggle'), norm(load('sad1')), norm(load('sad2'))
    core = s[int(.15 * RATE):int(.75 * RATE)]

    def hic(f, secs, vol=1):
        return fade(pitch(core, f)[:int(secs * RATE)], .02, .07) * vol

    made = {
        'laugh_1': [norm(l1)],
        'laugh_2': [norm(l2), gap(.08), norm(pitch(l2, .94))],
        'giggle_1': [norm(g), gap(.06), norm(pitch(g, 1.06)) * .85],
        'cry_1': [fade(s), gap(.12), breath(.28), gap(.05), fade(pitch(s, .9)) * .85],
        'cry_2': [fade(e), gap(.1), breath(.25), gap(.05), fade(pitch(s, 1.08)), gap(.08), fade(pitch(e, .88)) * .7],
        'sob_1': [hic(1.3, .17), gap(.07), hic(1.22, .16), gap(.07), hic(1.14, .18), gap(.1), breath(.35, 650), gap(.06),
                  hic(1.2, .17, .9), gap(.08), hic(1.08, .17, .9), gap(.08), fade(pitch(s, .95), .02, .25) * .85],
        'sob_2': [breath(.2, 600), gap(.04), breath(.2, 650), gap(.05), fade(pitch(s, 1.18), .02, .2), gap(.08),
                  hic(1.1, .16, .9), gap(.07), hic(1.02, .2, .85), gap(.1), breath(.3, 550)],
    }
    return {name: np.clip(np.concatenate(x), -30000, 30000).astype('<i2').tobytes() for name, x in made.items()}


def wanted(feelings):
    """The sound her *feelings* ask for, or None."""
    for f in feelings or []:
        for rx, kind in _WANT:
            m = rx.search(str(f))
            if m and not _NOT.search(str(f)[:m.start()]):
                return kind
    return None


def versions(kind):
    """The recordings of a sound, in a fixed order (version 1, 2, ...)."""
    return sorted(glob.glob(os.path.join(_dir(), kind + '_*.wav'))) if kind in KINDS else []


def pcm(kind, volume=1.0, n=None):
    """Version n (1-based, wraps around) of a sound, or a random one, as S16LE 24 kHz mono, or b''."""
    files = versions(kind)
    if not files:
        return b''
    with wave.open(files[(int(n) - 1) % len(files)] if n else random.choice(files)) as w:
        data = w.readframes(w.getnframes())
    if abs(volume - 1.0) > 0.02:
        import numpy as np
        data = (np.frombuffer(data, dtype='<i2').astype('float32') * volume).astype('<i2').tobytes()
    return data


def take(robot, feelings):
    """wanted(), unless he made that sound just now."""
    kind = wanted(feelings)
    if not kind or time.time() - robot.sounded.get(kind, 0) < AGAIN_S:
        return None
    robot.sounded[kind] = time.time()
    return kind

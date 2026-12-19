"""Jibo's own animation library (animlib.py: the list the robot sent) turned into words.

v2 step 3 (2026-12-11): the Eye only. Every animation picked here is eye-only (no Body layer) and silent when one
exists, and the skill plays it on the SCREEN channels: no motor can move.

    feel(word)    -> (path, out_path|None) for a feeling, or (None, None)
    emoji(name)   -> (path, out_path|None) for an emoji, or (None, None)
    FEELINGS      -> the feeling words, in the order the test page shows them
    emoji_names() -> the emoji words the library has

An expression that ends posed ('.../happy/eye_happy_in_00.keys') has an 'out' that brings the eye back; the skill
plays it a moment later. Paths are relative to the animation package root on the robot.
Reused from v1 (JiboWork/backups/sapphire-avatar-v1-20261211/plugin-jibo/expressions.py), eye parts only.
"""
import random
import re

from . import animlib

_DB = None
_OUTS = None

# Not expressions: games, seasons, sound-only, poses, loops and parts of other sequences.
_SKIP = {'seasonal', 'rom', 'yoga', 'gift', 'roll-dice', 'audio-only', 'sfx-only', 'ssa-only',
         'pose-only', 'loop', 'outro', 'intro', 'transition', 'start-pose', 'center-pose', 'holiday'}

# feeling word -> the library's words (categories, metaTerms or a piece of the name)
FEELINGS = {
    'happy':     ['happy'],
    'laugh':     ['laugh'],
    'love':      ['affection', 'heart', 'love'],
    'sad':       ['sad'],
    'surprised': ['surprised', 'scared'],
    'confused':  ['confused'],
    'curious':   ['curious', 'question'],
    'thinking':  ['thinking', 'checking'],
    'angry':     ['angry'],
    'worried':   ['worried'],
    'bored':     ['bored'],
    'sleepy':    ['sleep'],
    'yes':       ['confirm', 'yes', 'agree'],
    'no':        ['thumbsdown', 'annoyed'],
    'hello':     ['hello'],
    'goodbye':   ['goodbye'],
    'success':   ['success'],
    'music':     ['music'],
}


def reset():
    """The first library has just arrived: look again."""
    global _DB, _OUTS
    _DB = _OUTS = None


def _db():
    global _DB
    if not _DB:                                          # nothing yet: looked for again
        raw = animlib.raw()
        rows = []
        for name, v in raw.items():
            path = v.get('path') or ''
            if not path.endswith('.keys'):
                continue
            tags = set(v.get('categories') or []) | set(v.get('metaTerms') or [])
            rows.append({'name': name, 'path': path, 'tags': tags,
                         'body': bool((v.get('layers') or {}).get('Body')),
                         'audio': bool(v.get('hasAudio')),
                         'ms': int(v.get('duration') or 0) * 1000 // 30,     # duration is in frames (30 fps)
                         'emoji': 'emoji' in tags or name.lower().startswith('emoji')})
        _DB = rows
    return _DB


def _words(name):
    return set(w for w in re.split(r'[^a-z]+', name.lower()) if w)


def out_for(path):
    """The 'out' that brings the eye back from an expression that ends posed; None when it ends neutral by itself."""
    global _OUTS
    if not path:
        return None
    name = path.rsplit('/', 1)[-1]
    m = re.match(r'(?i)eyeto([a-z]+)(_\d+)\.keys$', name)        # EyeToHappy_01 -> HappyToEye_01 (same folder)
    if m:
        back = f"{m.group(1)}ToEye{m.group(2)}.keys"
        hit = next((r['path'] for r in _db() if r['path'].rsplit('/', 1)[-1].lower() == back.lower()), None)
        if hit:
            return hit
    if _OUTS is None:
        _OUTS = {}
        for r in _db():
            if '_out_' in r['path'].rsplit('/', 1)[-1]:
                d = r['path'].rsplit('/', 1)[0]
                if d not in _OUTS or r['path'].endswith('_01.keys'):
                    _OUTS[d] = r['path']
    if '_out_' in name or ('_in_' not in name and '_pose' not in name):
        return None
    return _OUTS.get(path.rsplit('/', 1)[0])


# Parts of other expressions, never played alone: the way back, loops, held poses (0 s: they only hold a face,
# nothing moves) and Jibo's own system screens.
_NOT_ALONE = re.compile(r'(?i)(_out_|toeye_|_loop_|_pose_|no-face-found)')


# words that rule an animation out of a feeling it would otherwise match by name
_EXCLUDE = {'love': {'broken'}}


def _eye_rows(words, feeling=''):
    """Eye-only, silent animations whose tags or whole name-words match, in a fixed order (variant 1, 2, ...)."""
    rows = [r for r in _db() if not r['body'] and not r['audio'] and not (r['tags'] & _SKIP)
            and not _NOT_ALONE.search(r['path'].rsplit('/', 1)[-1])
            and any(w in r['tags'] or w in _words(r['name']) for w in words)
            and not (_words(r['name']) & _EXCLUDE.get(feeling, set()))]
    return sorted(rows, key=lambda r: r['path'].lower())


def variants(word):
    """How many versions a feeling has (0 = none)."""
    words = FEELINGS.get((word or '').strip().lower())
    return len(_eye_rows(words, word.strip().lower())) if words else 0


def feel(word, n=None):
    """Version n (1-based, wraps around) of a feeling, or a random one. -> (path, out|None)"""
    words = FEELINGS.get((word or '').strip().lower())
    rows = _eye_rows(words, word.strip().lower()) if words else []
    if not rows:
        return None, None
    path = (rows[(int(n) - 1) % len(rows)] if n else random.choice(rows))['path']
    return path, out_for(path)


def _emoji_rows(name):
    name = (name or '').strip().lower().replace(' ', '')
    if not name:
        return []
    rows = [r for r in _db() if r['emoji'] and not r['body'] and not (r['tags'] & {'seasonal'})]
    found = [r for r in rows if re.match(r'emoji' + re.escape(name) + r'(\d|$)', r['name'].lower().replace('_', ''))]
    found = [r for r in found if not r['audio']] or found
    return sorted(found, key=lambda r: r['path'].lower())


def emoji(name, n=None):
    """Version n (1-based, wraps around) of an emoji, or a random one. -> (path, out|None)"""
    rows = _emoji_rows(name)
    if not rows:
        return None, None
    path = (rows[(int(n) - 1) % len(rows)] if n else random.choice(rows))['path']
    return path, out_for(path)


def emoji_names():
    """{emoji word: how many versions}"""
    seen = set()
    for r in _db():
        if r['emoji'] and not r['body'] and not (r['tags'] & {'seasonal'}):
            m = re.match(r'emoji_([a-z]+)', r['name'].lower())
            if m:
                seen.add(m.group(1))
    return {w: len(_emoji_rows(w)) for w in sorted(seen) if _emoji_rows(w)}


# eye movement in a conversation (v2 step 9): eye-only expressions, never an emoji picture, never one without a way
# back ("thinking_short" left the eye posed, 2026-12-11)
SPEECH_EYES = ('happy', 'laugh', 'love', 'sad', 'surprised', 'curious', 'confused', 'worried', 'angry', 'bored')


def eye_move(word):
    """A random eye-only version of a feeling for a conversation: (path, out) or (None, None)."""
    word = (word or '').strip().lower()
    if word not in SPEECH_EYES:
        return None, None
    rows = [r for r in _eye_rows(FEELINGS[word], word) if '/emoji' not in r['path']]
    if not rows:
        return None, None
    path = random.choice(rows)['path']
    return path, out_for(path)


# "show me a whale" (user 2026-12-11): the emoji for a thing someone names, or None (then the chat shows it)
EMOJI_ALIASES = {
    'heart': 'heartred', 'love': 'heartred', 'blue heart': 'heartblue', 'red heart': 'heartred', 'flower': 'flowerred',
    'red flower': 'flowerred', 'blue flower': 'flowerblue', 'white flower': 'flowerwhite', 'rose': 'flowerred',
    'party': 'partypink', 'celebration': 'partypink', 'exclamation': 'exclamationyellow', 'exclamation mark': 'exclamationyellow',
    'thermometer': 'thermometerhot', 'hot': 'thermometerhot', 'cold': 'thermometercold', 'rain': 'raincloud',
    'rain cloud': 'raincloud', 'storm': 'stormcloud', 'storm cloud': 'stormcloud', 'cloud': 'clouds', 'sunny': 'sun',
    'world': 'earth', 'globe': 'earth', 'phone': 'cellphone', 'cell phone': 'cellphone', 'mobile': 'cellphone',
    'kitty': 'cat', 'kitten': 'cat', 'puppy': 'dog', 'doggy': 'dog', 'bunny': 'rabbit', 'hamburger': 'burger',
    'cheeseburger': 'burger', 'hot dog': 'hotdog', 'ice cream': 'icecream', 'french bulldog': 'frenchbulldog',
    'frenchie': 'frenchbulldog', 'plane': 'airplane', 'aeroplane': 'airplane', 'bike': 'bicycle', 'red apple': 'applered',
    'light bulb': 'lightbulb', 'idea': 'lightbulb', 'lightning': 'lightningbolt', 'lightning bolt': 'lightningbolt',
    'christmas tree': 'christmastree', 'easter egg': 'easteregg', 'toilet paper': 'toiletpaper', 'video game': 'videogame',
    'game': 'videogame', 'magnifying glass': 'magnifyingglass', 'thumbs up': 'thumbsup', 'thumbs down': 'thumbsdown',
    'fingers crossed': 'fingerscrossed', 'check': 'checkmark', 'check mark': 'checkmark', 'tick': 'checkmark',
    'television': 'tv', 'laptop': 'computer', 'mac': 'mac', 'chip': 'microchip', 'sea': 'ocean', 'wave': 'waving',
    'hello': 'waving', 'hi': 'waving', 'cash': 'money', 'dollar': 'money', 'gym': 'barbell', 'weights': 'barbell',
    'bath': 'bathtub', 'shoe': 'running', 'run': 'running', 'stars': 'star', 'planets': 'planet', 'saturn': 'planet',
    'pine tree': 'tree', 'magic wand': 'magic', 'wizard': 'magic', 'chicken': 'chickenfood', 'gift box': 'gift',
    'present': 'gift', 'graduation cap': 'graduation', 'medal': 'medal', 'cup': 'trophy', 'snow': 'snowflake',
}


def find_emoji(text):
    """The emoji word Jibo has for a named thing ('a whale', 'red apples', 'ice cream'), or None."""
    names = emoji_names()
    t = re.sub(r"[^a-z ]", ' ', str(text or '').lower())
    t = re.sub(r"\b(a|an|the|some|your|my|of|cute|little|big|nice|picture|image|emoji|emojis|icon|please|one|two|three|"
               r"four|five|six|seven|eight|nine|ten|few|many|lots|couple)\b", ' ', t)
    t = ' '.join(t.split())
    if not t:
        return None
    tries = [t]
    for w in (t, t[:-3] + 'y' if t.endswith('ies') else '', t[:-1] if t.endswith('s') else '',
              t[:-2] if t.endswith('es') else ''):
        if w and w not in tries:
            tries.append(w)
    for c in tries:
        if c in EMOJI_ALIASES and EMOJI_ALIASES[c] in names:
            return EMOJI_ALIASES[c]
        j = c.replace(' ', '')
        if j in names:
            return j
        parts = c.split()
        if len(parts) == 2 and parts[1] + parts[0] in names:          # "red apple" -> applered
            return parts[1] + parts[0]
    last = tries[-1].split()[-1] if tries[-1].split() else ''
    for c in (last, last[:-1] if last.endswith('s') else ''):          # "blue whale" -> whale
        if c and c in names:
            return c
        if c in EMOJI_ALIASES and EMOJI_ALIASES[c] in names:
            return EMOJI_ALIASES[c]
    return None

"""Jibo's own body gestures, from his animation library (animlib.py), by name, each with its versions.

v2 2026-12-11 (user: "build it, skip the jibojis for now"). Only animations that move the body, are SILENT, and start
AND end at rest (startsNeutral + endsNeutral), so one can follow another. Played on the robot at his normal speed,
body and eye together (skill lib/body.js gesture()). The names here are the later toolbox for the AI.
Left out on purpose: jibojis (long skits), system warnings, skill pieces (clock, commute, ...), indexing moves.
"""
import os
import re

from . import animlib


# name -> (label, [path prefixes under animations/], optional regex the file name must match, optional regex to skip)
GESTURES = {
    'yes':         ("Yes", ['socio_communicative/yes/', 'socio_communicative/confirm/', 'socio_communicative/politereply/'], None, None),
    'no':          ("No", ['socio_communicative/no/'], None, None),
    'dont_know':   ("Don't know", ['socio_communicative/dontknow/'], None, None),
    'question':    ("Question", ['socio_communicative/question/'], None, None),
    'sorry':       ("Sorry", ['socio_communicative/oops/'], None, None),
    'hello':       ("Hello", ['greetings-goodbyes/greetings/'], None, None),
    'goodbye':     ("Goodbye", ['greetings-goodbyes/goodbyes/'], None, None),
    'happy':       ("Happy", ['emotions/happy/'], None, r'^excited'),
    'excited':     ("Excited", ['emotions/excited/', 'emotions/happy/'], r'^excited', None),
    'laugh':       ("Laugh", ['socio_communicative/laughing/'], None, None),
    'proud':       ("Proud", ['emotions/proud/'], None, None),
    'affection':   ("Affection", ['emotions/affection/'], None, None),
    'embarrassed': ("Embarrassed", ['emotions/embarrassed/'], None, None),
    'relieved':    ("Relieved", ['emotions/relieved/'], None, None),
    'surprised':   ("Surprised", ['emotions/surprised/'], None, None),
    'sad':         ("Sad", ['emotions/sad/'], None, None),
    'worried':     ("Worried", ['emotions/worried/'], None, None),
    'scared':      ("Scared", ['emotions/scared/'], None, None),
    'frustrated':  ("Frustrated", ['emotions/frustrated/'], None, None),
    'thinking':    ("Thinking", ['thinking/'], None, None),
    'checking':    ("Look around", ['checking/'], None, None),
    'listening':   ("Listening", ['listening/'], None, None),
    'present':     ("Present", ['socio_communicative/present-hide/present/'], None, None),
    'hide':        ("Hide", ['socio_communicative/present-hide/hide/'], None, None),
    'glance_left': ("Glance left", ['glances/left/'], None, None),
    'glance_right': ("Glance right", ['glances/right/'], None, None),
    'glance_up':   ("Glance up", ['glances/up/'], None, None),
    'glance_down': ("Glance down", ['glances/down/'], None, None),
    'fidget':      ("Fidget", ['shifts/'], None, None),
    'bow':         ("Bow", ['skill-specific/yoga/segments/body_segments/'], r'bow', None),
    'dance':       ("Dance", ['dances/'], None, None),
}


def _db():
    return animlib.raw()


def _usable(v):
    return (v.get('layers', {}).get('Body') and not v.get('hasAudio')
            and v.get('startsNeutral') and v.get('endsNeutral') and str(v.get('path', '')).endswith('.keys'))


# The eye starts this many ms before the body (skill 2.14.0; user 2026-12-16: "movement too early before the eye"):
# in Jibo's files both start at once, but the laughing eye needs 0.3 s to form and the sad one 0.7-1 s.
EYE_LEAD_MS = (('animations/socio_communicative/laughing/', 150), ('animations/emotions/sad/', 400))


def eye_lead(path):
    return next((ms for start, ms in EYE_LEAD_MS if str(path or '').startswith(start)), 0)


_CACHE = {}


def reset():
    """The first library has just arrived: look again."""
    _CACHE.clear()


def versions(name):
    """The paths of one gesture, in a fixed order (so 'version n' is always the same one)."""
    if name in _CACHE:
        return _CACHE[name]
    spec = GESTURES.get(name)
    if not spec:
        return []
    _label, prefixes, want, skip = spec
    out = []
    for v in _db().values():
        p = str(v.get('path', ''))
        rel = p[len('animations/'):] if p.startswith('animations/') else p
        if not any(rel.startswith(px) for px in prefixes) or not _usable(v):
            continue
        base = os.path.basename(rel).lower()
        if want and not re.search(want, base, re.I):
            continue
        if skip and re.search(skip, base, re.I):
            continue
        out.append(p)
    out = sorted(set(out))
    _CACHE[name] = out
    return out


def listing():
    """[{name, label, count}] in the order of GESTURES, only those with at least one version."""
    return [{'name': n, 'label': spec[0], 'count': len(versions(n))} for n, spec in GESTURES.items() if versions(n)]


def pick(name, n):
    """(path, n, total) for version n (1-based, wraps), or (None, 0, 0)."""
    vs = versions(name)
    if not vs:
        return None, 0, 0
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 1
    n = (n - 1) % len(vs) + 1
    return vs[n - 1], n, len(vs)

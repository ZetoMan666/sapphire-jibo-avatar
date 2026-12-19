"""Jibo's animation libraries, one per robot (user 2026-12-12: robots may have more or fewer animations).

Copied from Jibo Services (localserver/agenthub/animlib.py) 2026-12-16, used by idles.py.
The Sapphire Avatar skill (2.16.0+) sends the md5 of its own animdb.json when it joins; the hub asks for the file
only when it has not seen that md5 before and keeps it in STORE as <md5>.json (in Sapphire's plugin_state folder, so a
plugin update does not lose it). Robots with the same library share one copy. The plugin ships no library of its own: the
first one a robot sent is the default, used wherever no robot is named. (An animdb.json beside this file, if there is
one, is the default instead.)

    DEFAULT          the name of the default library
    have(md5)        True when that library is already stored
    save(md5, text)  store a library sent by a robot (checked against its md5); True when stored
    raw(lib)         the library as a dict {name: entry} (cached); None or unknown -> the default
"""
import glob
import hashlib
import json
import os
import re
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))


def _store():
    try:
        from core.paths import PLUGIN_STATE_DIR
        return os.path.join(str(PLUGIN_STATE_DIR), 'jibo_library')
    except Exception:
        return os.path.join(_HERE, 'library')


STORE = _store()
DEFAULT = 'default'
_MD5 = re.compile(r'^[0-9a-f]{32}$')
_CACHE = {}
_LOCK = threading.Lock()


def _file(lib):
    if lib and _MD5.match(lib):
        return os.path.join(STORE, lib + '.json')
    own = os.path.join(_HERE, 'animdb.json')
    if os.path.isfile(own):
        return own
    got = [f for f in glob.glob(os.path.join(STORE, '*.json')) if _MD5.match(os.path.basename(f)[:-5])]
    return min(got, key=lambda f: (os.path.getmtime(f), f)) if got else own


_PC = []


def pc_md5():
    """md5 of the default library ('' = none yet): a robot with the same one needs nothing sent."""
    if not _PC:
        try:
            with open(_file(None), 'rb') as f:
                _PC.append(hashlib.md5(f.read()).hexdigest())
        except OSError:
            return ''
    return _PC[0]


def have(md5):
    return bool(md5) and md5 == pc_md5() or bool(md5 and _MD5.match(md5) and os.path.isfile(_file(md5)))


def save(md5, text):
    if not (md5 and _MD5.match(md5)) or not isinstance(text, str):
        return False
    data = text.encode('utf-8')
    if hashlib.md5(data).hexdigest() != md5:
        return False
    json.loads(text)                                   # must be a real library
    os.makedirs(STORE, exist_ok=True)
    tmp = _file(md5) + '.part'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, _file(md5))
    with _LOCK:
        _CACHE.clear()                                 # the default may be this one now
    return True


def raw(lib=None):
    lib = key(lib)
    with _LOCK:
        if lib not in _CACHE:
            try:
                with open(_file(lib), encoding='utf-8') as f:
                    _CACHE[lib] = json.load(f)
            except Exception:
                return {}                              # not there yet: looked for again next time
        return _CACHE[lib]


def key(lib=None):
    """The cache key a library is known by (unknown -> DEFAULT)."""
    return lib if lib != pc_md5() and have(lib) else DEFAULT

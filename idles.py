"""Jibo's own idle animations in Sapphire (user 2026-12-16: "these animations play a lot during his idle time to make him
look busy ... wire that up to the AI for random selection or load on certain words or actions").

The list is what his own idle skill (@be/idle) picks from: category "ib" of his animation library (small shifts of the
body, games and little skits, seasonal ones), read from THAT robot's library (animlib.py; skill 2.16.0 sends it once).
  by himself   Idler: now and then while nobody talks to him (setting "Idle animations"). As in real idle: silent ones
               only, nothing seasonal, and only those that end at rest. Any word, touch, test or other move ends it
  your words   "play pong", "do a magic trick", "do something funny" (asked, from talk.py): done at once
  the AI       *plays pong*, *plays something* (feeling, from jibo_hub.perform) or its body action `play`
Asked ones may have sound: his ears ignore the microphone meanwhile (robot.noise_until), like his own voice.
Many skits end one or more FULL turns round (animdb: endsNeutral false): after those he goes home, which unwinds him.
"""
import logging
import random
import re
import threading
import time

from . import animlib

logger = logging.getLogger('plugins.jibo')

GROUPS = ('Little Moves', 'Games & Skits', 'Seasonal')
EYE_MAX_S = 19.0                    # the skill's eye player cuts at 20 s
CLEAR = 'animations/clear-02.keys'  # his normal eye (eye.js reset() uses it too)
EVERY = {'sometimes': (90, 240), 'often': (30, 75)}     # seconds between two by himself
QUIET_S = 20                        # after a conversation or his own murmur
AGAIN_S = 25                        # your words started one: the AI's line in its answer does not start another
SHIFTS_PART = 0.3                   # his own idle skill: shifts 6 against 15 for the rest
_MOVES = ('belly-roll', 'spin', 'twirl', 'stretch', 'sway', 'nod', 'wiggle', 'nudge', 'settle')
_ROWS = {}


def reset():
    """The first library has just arrived: look again."""
    _ROWS.clear()


# ---- the list of one robot
def _label(name, tags):
    n = re.sub(r'(?i)^(jiboji|emoji|new)[_-]', '', name)
    m = re.match(r'(?i)shift_(\d+)$', n)
    if m:
        what = next((w for w in _MOVES if w in tags), '')
        return f"Shift {int(m.group(1))}" + (f" ({what.replace('-', ' ')})" if what else '')
    n = re.sub(r'([a-z])([A-Z])', r'\1 \2', n)
    words = [str(int(w)) if w.isdigit() else w for w in re.split(r'[^A-Za-z0-9]+', n) if w]
    return ' '.join(w[:1].upper() + w[1:] for w in words)


def rows(lib=None):
    k = animlib.key(lib)
    if k not in _ROWS:
        out = {}
        for name, v in animlib.raw(lib).items():
            path = str(v.get('path') or '')
            if 'ib' not in (v.get('categories') or []) or not path.endswith('.keys'):
                continue
            tags = set(v.get('metaTerms') or [])
            group = GROUPS[0] if path.startswith('animations/shifts/') else GROUPS[2] if 'seasonal' in tags else GROUPS[1]
            out[name] = {'name': name, 'label': _label(name, tags), 'group': group, 'path': path,
                         'seconds': round(int(v.get('duration') or 0) / 30, 1), 'sound': bool(v.get('hasAudio')),
                         'body': bool((v.get('layers') or {}).get('Body')), 'neutral': bool(v.get('endsNeutral'))}
        stem = lambda r: re.sub(r' \d+$', '', r['label'])           # "Eclipse 1" with no "Eclipse 2" -> "Eclipse"
        stems = [stem(r) for r in out.values()]
        for r in out.values():
            if stems.count(stem(r)) == 1 and r['group'] != GROUPS[0]:
                r['label'] = stem(r)
        _ROWS[k] = out
    return _ROWS[k]


def listing(lib=None):
    """[{name, label, group, seconds, sound, body}], by group, then label."""
    order = lambda r: (GROUPS.index(r['group']), [(0, int(p), '') if p.isdigit() else (1, 0, p)
                                                  for p in re.split(r'(\d+)', r['label'].lower()) if p])
    return [{k: r[k] for k in ('name', 'label', 'group', 'seconds', 'sound', 'body')}
            for r in sorted(rows(lib).values(), key=order)]


# ---- words -> animations: (verbs, the thing as you say it, its name for the AI's list, the names in his library)
THINGS = [
    ('play|do', r'(?:ping[- ]?)?pong', 'pong', r'pong'),
    ('play|do', r'paddle ?ball', 'paddleball', r'paddleb'),
    ('play|do|shoot', r'basket ?ball|hoops', 'basketball', r'basketball'),
    ('play|kick', r'soccer', 'soccer', r'soccer'),
    ('play|do', r'(?:mini(?:ature)?[- ]?)?golf', 'mini golf', r'mini_golf'),
    ('play|hit', r'base ?ball', 'baseball', r'baseball'),
    ('play|kick', r'foot ?ball|field goal', 'football', r'football'),
    ('play|bounce|hit', r'beach ?ball', 'beach ball', r'beach_ball'),
    ('blow|make|do', r'bubbles?', 'bubbles', r'bubbles'),
    ('chase|catch|play', r'butterfl(?:y|ies)', 'butterfly', r'butterfly'),
    ('fly|play', r'kites?', 'kite', r'kite'),
    ('do|play|spin|use', r'hula(?:[- ]?hoop\w*)?', 'hula hoop', r'hula'),
    ('jump|bounce|play|do|go|use', r'trampoline', 'trampoline', r'trampoline'),
    ('do|perform|play|show me|show us|show', r'magic', 'magic trick', r'magic'),
    ('do|play|solve', r'maze', 'maze', r'maze'),
    ('paint|draw', r'painting|picture|something|portrait', 'painting', r'painting'),
    ('make|bake|do', r'pizza', 'pizza', r'pizza'),
    ('drive|do|play', r'race ?car|(?:car|auto) rac\w+', 'race car', r'race_car'),
    ('drive', r'car', 'car', r'_car_\d'),
    ('drive|ride|take', r'bus', 'bus', r'_bus_'),
    ('ride|row|sail|do|play', r'boat', 'boat', r'boat'),
    ('play|do|watch|go', r'fish(?:ing)?', 'fish', r'_fish_'),
    ('do|play|watch|fly', r'ufo|flying saucer', 'ufo', r'ufo'),
    ('flip|toss', r'coin', 'coin flip', r'coin-flip'),
    ('spin|play|do|use', r'fidget spinner', 'fidget spinner', r'fidget_spinner'),
    ('use|do|look through|get', r'telescope', 'telescope', r'telescope'),
    ('eat|have|make', r'soup', 'soup', r'_soup_'),
    ('eat|have', r'cookies?', 'cookies', r'cookie'),
    ('plant|grow', r'seeds?|flowers?|sunflowers?', 'grow a flower', r'flowering'),
    ('do|go|play', r'ski[- ]?jump\w*', 'ski jump', r'ski_jump'),
    ('go|do|play', r'ski(?:ing)?', 'skiing', r'skiing'),
    ('go|do|play', r'snow ?board(?:ing)?', 'snowboarding', r'snowboarding'),
    ('go|do|play', r'ice[- ]?skat(?:e|ing)', 'ice skating', r'iceskat'),
    ('shake|do|play|show me|show us|show|use', r'snow ?globe', 'snow globe', r'snowglobe'),
    ('shovel', r'snow', 'shovel snow', r'shoveling'),
    ('drive|do', r'snow ?plow', 'snow plow', r'snow_plow'),
    ('find|track|scan for|look for|search for', r'santa', 'santa scanner', r'santa_scanner'),
    ('play|do|ring', r'jingle bells', 'jingle bells', r'jiboji_jingle'),
    ('carve', r'pumpkin|jack[- ]?o[- ]?lantern', 'carve a pumpkin', r'pumpkin_carving'),
    ('be|play|do|act like|pretend to be', r'ghost', 'ghost', r'ghost'),
]
SHIFTS = [(r'stretch', r'shift_(?:07|18)$'), (r'(?:wiggl|shimm)', r'shift_1[0167]$'), (r'twirl', r'shift_0[89]$')]
_CAN = r"(?:^|[.,!?;]\s*|\b(?:can you|could you|would you|will you|please|now|and|then|just|ok|okay|so|hey|jibo|try(?: to)?|" \
       r"let['\u2019]?s|go ahead and)\s+)"
_NOT = re.compile(r"\b(?:recipes?|songs?|music|radio|movies?|videos?|playlists?|lists?|news|timers?|reminders?|tutorials?|"
                  r"lessons?|story|stories|scores?)\b|\b(?:tell|explain|teach)\b.*\bhow\b|\bdid you\b", re.I)
_ANY = r"(?:(?:do|play|perform|show(?: me| us)?)\s+(?:me |us )?(?:(?:something|anything)(?: else)? (?:really |very )?(?:funny|fun|silly|" \
       r"cool|cute|random|crazy|entertaining|goofy)|(?:an?|another|one of your|some|one more)\s+(?:[\w-]+\s+){0,2}" \
       r"(?:animations?|skits?|tricks?))|(?:entertain|amuse) (?:me|us|yourself))\b"
# user 2026-12-17: also "play animation", "give me an animation", "animate for me", and a bare "play (me) something"
# (only when nothing else follows, so "play something by Queen" / "play something relaxing" stay with music)
_ANY2 = r"(?:(?:do|play|perform|show(?: me| us)?|give (?:me|us))\s+(?:me |us )?(?:(?:an?|another|one of your|some|one more)\s+" \
        r"(?:[\w-]+\s+){0,2})?(?:animations?|skits?)\b|animate\b(?!\s+(?:the|this|that|these|those|my|our|your|it|a|an)\b)" \
        r"|play\s+(?:me |us )?(?:something|anything)(?: else)?(?: for (?:me|us))?(?:,? please)?\s*[.!?]*$)"
_ANY_YOU = re.compile(_CAN + '(?:' + _ANY + '|' + _ANY2 + ')', re.I)
_ANY_AI = re.compile(r"^(?:\w+ly )?(?:(?:plays?|playing|does|doing|performs?|acts out|starts)\s+(?:something\b|(?:an?|another|one of "
                     r"(?:his|her|its|my|the))\s+(?:[\w-]+\s+){0,3}(?:animations?|skits?|tricks?|games?)\b)|entertains\b|amuses\b)", re.I)


def _forms(verbs):
    """do|fly -> do, does, doing, fly, flies, flying (for the AI's *flies a kite*)"""
    out = []
    for v in verbs.split('|'):
        head, _, tail = v.partition(' ')
        f = [head, head + 's', head + 'es', head + r'\w?ing']
        if head.endswith('e'):
            f.append(head[:-1] + 'ing')
        if head.endswith('y'):
            f.append(head[:-1] + 'ies')
        out += [x + (r'\s+' + tail if tail else '') for x in f]
    return '(?:' + '|'.join(out) + ')'


_GAP = r"\s+(?:[\w'-]+\s+){0,4}?(?:"
_YOURS = [(re.compile(_CAN + '(?:' + v + ')' + _GAP + t + r')\b', re.I), re.compile(n, re.I)) for v, t, _w, n in THINGS]
_HERS = [(re.compile(r'^(?:\w+ly |then |he |she |starts? to )?' + _forms(v) + _GAP + t + r')\b', re.I), re.compile(n, re.I))
         for v, t, _w, n in THINGS]
_SHIFTS = [(re.compile(r'^(?:\w+ly |then )?(?:does an? (?:\w+ )?)?' + w + r'\w*\b', re.I), re.compile(n, re.I)) for w, n in SHIFTS]


def _named(rx, lib):
    return [r for r in rows(lib).values() if rx.search(r['name'])]


def asked(words, lib=None):
    """The animations your words ask for, 'any', or None."""
    w = ' '.join(str(words or '').split())
    if not w or _NOT.search(w):
        return None
    for rx, name in _YOURS:
        if rx.search(w):
            found = _named(name, lib)
            if found:
                return found
    return 'any' if _ANY_YOU.search(w) else None


def feeling(text, lib=None):
    """The same for a stage direction of the AI's: *plays pong*, *plays something*, *stretches*."""
    t = ' '.join(str(text or '').split()).strip(' ,.;:')
    for rx, name in _HERS + _SHIFTS:
        if rx.search(t):
            found = _named(name, lib)
            if found:
                return found
    return 'any' if _ANY_AI.search(t) else None


def named(value, lib=None):
    """The AI's body action `play`: a name from the list, a thing ('pong'), or something/random. None = no such thing."""
    v = ' '.join(str(value or '').lower().replace('_', ' ').split())
    v = re.sub(r'^(?:(?:a|an|the|some|with|on)\s+)+', '', v)
    exact = [r for r in rows(lib).values() if v and v in (r['name'].lower().replace('_', ' '), r['label'].lower())]
    if exact:
        return exact
    for _v, thing, word, name in THINGS:
        rx = r'paint\w*' if word == 'painting' else thing
        if v and (v == word or re.search(r'\b(?:' + rx + r')\b', v)):
            return _named(re.compile(name, re.I), lib) or None
    for w, name in SHIFTS:
        if re.search(w, v):
            return _named(re.compile(name, re.I), lib) or None
    if not v or re.search(r'\b(?:something|anything|random|any|animation|skit|trick|game|funny|fun|surprise)\b', v):
        return 'any'
    return [r for r in rows(lib).values() if v in r['label'].lower()] or None


def things(lib=None):
    """What this Jibo can play, in words, for the AI's list."""
    return [word for _v, _t, word, name in THINGS if _named(re.compile(name, re.I), lib)]


# ---- playing
class Idler:
    # for the page's routes, which are loaded on their own
    listing = staticmethod(listing)
    CLEAR, EYE_MAX_S = CLEAR, EYE_MAX_S

    @staticmethod
    def get(name, lib=None):
        return rows(lib).get(name)

    def __init__(self, hub):
        self.hub = hub
        self.alive = True
        self.next_at = {}               # robot key -> when the next one by himself is due
        threading.Thread(target=self._loop, daemon=True, name='jibo-idles').start()

    def stop(self):
        self.alive = False

    def _loop(self):
        while self.alive and self.hub.alive:
            time.sleep(1)
            for robot in list(self.hub.robots.values()):
                try:
                    self.tick(robot)
                except Exception as e:
                    logger.debug(f"[JIBO] idles: {e}")

    def free(self, robot, now):
        """Nobody and nothing has him."""
        t, talk = self.hub.test, getattr(robot, 'talk', None)
        cur, op = getattr(self.hub, 'curious', None), getattr(self.hub, 'opener', None)
        return bool(robot.alive and robot.device_id and not (t and t.get('key') == robot.key) and not robot.idling
                    and not (talk is not None and talk.state != 'idle') and not robot.speaking() and not robot.asleep
                    and not robot.handled() and not (robot.felt and now - robot.felt['at'] < 8) and not robot.holds_look()
                    and not robot.searching() and not robot.following and not robot.body_lock.locked()
                    and not (cur is not None and cur.busy) and not (op is not None and op.busy))

    def tick(self, robot, now=None):
        now = now or time.time()
        often = str((robot.options or {}).get('idle_moves') or 'sometimes')
        want = robot.want_idle
        if want:                                       # the AI asked for it while he held a look
            if now - want[1] > 60:
                robot.want_idle = None
            elif self.free(robot, now):
                robot.want_idle = None
                robot.idle_asked_at = now
                self.play(robot, want[0], 'the AI asked')
            return
        if often not in EVERY or robot.stays_still() or robot.talk.state != 'idle' or robot.asleep:
            self.next_at.pop(robot.key, None)
            return
        due = self.next_at.setdefault(robot.key, now + random.uniform(*EVERY[often]) / 2)
        if now < due or not self.free(robot, now) or now - max(robot.last_active, robot.speaking_until) < QUIET_S:
            return
        self.next_at[robot.key] = now + random.uniform(*EVERY[often])
        row = self.choose(robot, 'any', own=True)
        if row:
            self.play(robot, row, 'by himself', own=True)

    def choose(self, robot, found, own=False):
        """One of them (or of everything that fits: 'any'), not one of the last few; rather one that ends at rest."""
        body, eye = robot.body_on is not False, robot.eye_on is not False
        every = list(rows(robot.lib).values()) if found == 'any' else list(found or [])
        if found == 'any':
            every = [r for r in every if r['group'] != GROUPS[2] and r['neutral'] and (not own or not r['sound'])]
            shifts = [r for r in every if r['group'] == GROUPS[0]]
            skits = [r for r in every if r['group'] == GROUPS[1]]
            every = shifts if not eye or own and body and shifts and random.random() < SHIFTS_PART else skits
        if not body:
            every = [r for r in every if r['group'] != GROUPS[0] and r['seconds'] <= EYE_MAX_S]
        if not eye:
            every = [r for r in every if r['group'] == GROUPS[0]]
        rest = [r for r in every if r['neutral']] or every
        fresh = [r for r in rest if r['name'] not in robot.idle_last] or rest
        return random.choice(fresh) if fresh else None

    def start(self, robot, found, why):
        """Asked for by you or the AI. The animation that plays now, or None."""
        t = self.hub.test
        if (t and t.get('key') == robot.key) or robot.idling.startswith('asked'):
            return None
        row = self.choose(robot, found)
        if row:
            robot.idle_asked_at = time.time()
            robot.search_gen += 1                      # ends a search, and one he plays by himself
            self.play(robot, row, why)
        return row

    def play(self, robot, row, why, own=False):
        robot.idle_last.append(row['name'])
        del robot.idle_last[:-8]
        robot.idling = mark = ('own ' if own else 'asked ') + row['name']
        threading.Thread(target=self._play, args=(robot, row, why, own, mark, robot.search_gen), daemon=True, name='jibo-idle').start()

    def _ends(self, robot, own, gen):
        """Why it must end now, or ''."""
        t = self.hub.test
        if not robot.alive:
            return 'he left'
        if t and t.get('key') == robot.key:
            return 'a page test'
        if robot.search_gen != gen:
            return 'another move'
        if own and robot.talk.state != 'idle':
            return 'somebody talks to him'
        if own and (robot.handled() or robot.asleep):
            return 'he sleeps' if robot.asleep else 'a hand on his head'
        return ''

    def _play(self, robot, row, why, own, mark, gen):
        out, cut, locked = {'ok': False, 'error': 'nothing played'}, '', False
        body = robot.body_on is not False and row['body']
        t0 = time.time()
        try:
            if body:
                locked = robot.body_lock.acquire(timeout=0.05 if own else 12)
            cut = self._ends(robot, own, gen)
            if cut or body and not locked:
                out['error'] = cut or 'Jibo is still moving'
                cut = ''
            else:
                out, cut = self._run(robot, row, body, own, gen)
            if out.get('ok') and not own:
                self.hub.motion.did(robot, f"{'started' if cut else 'played'} the animation '{row['label']}'" + (f" ({cut})" if cut else ''))
            logger.info(f"[JIBO] {robot.friendly}: idle animation {row['label']} ({why}, {'eye and body' if body else 'eye'}, "
                        f"{time.time() - t0:.1f} s)" + (f" ended early: {cut}" if cut else '')
                        + ('' if out.get('ok') else f" not done: {out.get('error')}"))
        except Exception as e:
            logger.info(f"[JIBO] {robot.friendly}: idle animation {row['label']} failed: {e}")
        finally:
            if locked:
                robot.body_lock.release()
            if robot.idling == mark:                   # not when a newer one has taken over
                robot.idling, robot.noise_until = '', 0.0

    def _run(self, robot, row, body, own, gen):
        """Plays it and watches over it: (his answer, why it was cut short or '')."""
        if body:
            msg = {'type': 'body', 'action': 'gesture', 'path': row['path'], 'lead': 0}        # eye and body together: one sound
        else:
            msg = {'type': 'eye', 'action': 'play', 'path': row['path']}
            if not row['neutral']:
                msg.update(out=CLEAR, hold=300)
        if row['sound']:
            robot.noise_until = time.time() + row['seconds'] + 0.8
        box, cut = [], ''
        th = threading.Thread(target=lambda: box.append(robot.request(msg, timeout=row['seconds'] + 30)), daemon=True, name='jibo-idle-play')
        if not own:
            robot.acting += 1                          # a tap on his head stops one that was asked for (touch.py)
        try:
            th.start()
            while th.is_alive():
                th.join(0.15)
                robot.eye_moved_at = time.time()
                if body:
                    robot.moved_at = robot.gesture_at = time.time()      # what he sees move now is himself
                if not cut and th.is_alive():
                    cut = self._ends(robot, own, gen)
                    if cut and robot.alive:
                        robot.request({'type': 'body' if body else 'eye', 'action': 'stop'}, timeout=10)
        finally:
            if not own:
                robot.acting -= 1
        out = box[0] if box else {'ok': False, 'error': 'no answer'}
        cut = cut or ('stopped' if out.get('stopped') else '')
        if body and robot.alive and cut != 'a page test' and (cut or not row['neutral']):
            robot.request({'type': 'eye', 'action': 'play', 'path': CLEAR}, timeout=8)
            if not cut:                                # it ended a full turn round
                robot.request({'type': 'body', 'action': 'home'}, timeout=45)
        return out, cut

    # ---- from your words (talk.py)
    def from_words(self, robot, words):
        found = asked(words, robot.lib)
        row = self.start(robot, found, 'from your words') if found else None
        if not row:
            return False
        flip = re.search(r'(heads|tails)$', row['name'], re.I)
        robot.hint = (f"They asked for it: Jibo is playing his animation '{row['label']}' right now"
                      + (f", and the coin lands on {flip.group(1).lower()}" if flip else '')
                      + ". Say one short sentence that fits, and do not start another.", time.time())
        return True

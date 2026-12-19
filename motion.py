"""How Jibo turns: in steps that add up, until he finds you, and home again (v2 step 13, 2026-12-11).

User 2026-12-11: "the robot does not understand turn left versus turning left and to keep turning left ... if the
robot knows how to turn it should be easy for it to do small increments."
  turn left            one step (TURN_DEG), and it STAYS: asked again, he turns further
  turn a little left   half a step; "turn left 90 degrees" that much; "turn around" 180
  keep turning left    a SEARCH: steps of SEARCH_DEG, after each one he waits for his face sense (LPS presence) and
  (until you see me)   stops, turned to the face, when he sees one; a full circle at most
  go home / center     back to rest, facing forward (body home)
  look left / up       a look that way from where he faces (LOOK_DEG; up / down a step)
Your own words are done at once (parse_command, from talk.py), so it never depends on the AI writing the right
action line; then the AI's own move lines in that reply are skipped (no double move). The AI's lines
(feelings.py 'turn' / 'search' / 'home') do the same when you did not ask.
2.18.0 (2026-12-15): every turn is ONE step of Jibo's own look-at planner (skill 2.11.0 'step', from Jibo Services),
not a row of 15 degree pelvis turns. "Look left / right" looks LOOK_DEG from where he faces now (it went to a fixed
spot, 90 degrees from home); "look center" comes back from looks but keeps turns; "look at me" without a face seen stays
put; where he faces is the robot's own answer (robot.pose), not a count kept here.
All moves of one Jibo run one after another (robot.body_lock): a gesture still playing no longer makes the next move
fail with "Jibo is still moving".
"""
import logging
import math
import re
import threading
import time

from . import regard

logger = logging.getLogger(__name__)

STEP = 15                     # "a little"
LOOK_DEG = 45                 # "look left": this far from where he faces now (user 2026-12-15)
REST_Z = 0.35                 # a look-at 1 m away at this height = his rest height (body.js PITCH_REST)
TURN_DEG = 30                 # "turn left": one step that adds up
SEARCH_DEG = 30               # a search turns this much between looks
LEVEL_FOR_SEARCH = 8          # tilted more than this (degrees): level first, a face is at eye height
VOICE_FRESH_S = 12            # a search uses the loudest sound this recent as the person's voice
VOICE_MIN = 0.15              # quieter is room noise (sounds read 0.15-0.58 in v1's live log)
VOICE_SWEEP_DEG = 30          # no face where the voice was: this far left, then as far right of it
HONE_TRIES, HONE_WAIT_S, HONE_DEG = 3, 1.0, 3.0     # face found: re-aim until it is this close to his middle (1.5 s until 2.57.2: faster)
VOICE_LOOK_S = 1.0            # at the voice: a face is checked for sooner than in the step-by-step search
TURN_PART_MAX = 90            # a bigger turn goes in steps this big (90 and less turned fully, live 2026-12-18)
SEARCH_LOOK_S = 1.8           # after a step: time for his face sense to settle (presence settles in 1.2 s)
WORDS_HOLD_S = 25             # after your words moved him: the AI's own move lines in its reply are skipped

_CLAUSE = r"(?:^|[.,!?;]\s*|\b(?:can you|could you|would you|please|now|and|then|just|ok|okay|so|hey|try(?: to)?|you to|start|come(?: here)?(?: and)?|go(?: and)?|(?:do|ca|wo)n['\u2019]?t you|let['\u2019]?s)\s+)"
_SEARCH = re.compile(r"\bkeep (?:on )?(?:turning|spinning)\b(?!\s+(?:up|down)\b)|\bturn\w*\b.{0,30}\b(?:until|till|til)\b"
                     r"|\b(?:find|look for|search for|look around for)\s+me\b(?!\s+(?:the|an?|my|your|our|that|this|those|some\w*|one|another)\b)|\bwhere am i\b|\bcan(?:'t| ?not) you see me\b",
                     re.I)
_HOME = re.compile(r"\b(?:go|come|turn|look|get)\s+(?:back\s+)?(?:home|to (?:the )?(?:center|centre|front|home))\b"
                   r"|\bface forward\b|\bback to (?:center|centre|home|the front)\b|\bgo home\b", re.I)
_TURN = re.compile(_CLAUSE + r"(?:turn|spin|rotate|swivel)\s+(?:your\s+)?(?:body\s+|yourself\s+)?"
                   r"(?P<amt>a little|a little bit|a bit|slightly|a lot|more|some more|further)?\s*(?:more\s+)?"
                   # "turn another 45 degrees left", "turn right about 90 degrees" (log 2026-12-18 07:34: 90 became 30)
                   r"(?:(?:another|about|around|roughly|maybe|like|by)\s+)*(?:(?P<deg0>\d{1,3})\s*(?:degrees?|\u00b0)\s+)?"
                   r"(?:to\s+(?:the|your)\s+)?(?P<dir>left|right|around)\b"
                   r"(?:,?\s+(?:(?:another|about|around|roughly|maybe|like|by|some)\s+)*(?P<deg>\d{1,3})\s*(?:degrees?|\u00b0))?", re.I)
# "why don't you look behind you", "what's behind you?" (2026-12-16: not known as a move, so the picture was the old view)
_BEHIND = re.compile(r"\b(?:look|turn|check|see|peek|glance|face|what(?:['\u2019]?s| is)|who(?:['\u2019]?s| is))\b[^.!?]{0,20}?"
                     r"\b(?:behind (?:you|yourself)|the other way|over your shoulder)\b"
                     # "turn and look behind me" (log 2026-12-18 08:10:24): he turns around
                     r"|\bturn\w*\b[^.!?]{0,25}?\bbehind me\b", re.I)
_NOT_BEHIND = re.compile(r"(?<!why )\b(?:do not|don['\u2019]?t) (?:you )?(?:look|turn|check|peek|face)\b|\bdid you\b", re.I)
_STOP = re.compile(r"^\W*(?:(?:ok(?:ay)?|jibo|now|please|hey)\W+)*(?:stop|freeze|halt|hold it|hold still|stay(?: there)?)"
                   r"(?:\s+(?:it|moving|turning|looking|searching|there|right there|now))?\W*$"
                   r"|\bstop (?:moving|turning|looking around|searching|spinning)\b"
                   r"|\byou(?:['\u2019]?ve)? (?:just )?(?:went|gone|go|turned|moved) (?:way |a (?:bit|little) )?(?:too (?:much|far)|past it)\b", re.I)
_LOOK_YOU = re.compile(_CLAUSE + r"(?:look|turn|face)\s+(?:back\s+)?(?:at|to|toward|towards)\s+me\b|\bmake eye contact\b"
                       r"|" + _CLAUSE + r"(?:turn\s+(?:around\s+)?(?:to|and)\s+)?face\s+me\b", re.I)
_LOOK_CENTER = re.compile(_CLAUSE + r"(?:look|turn your head|face)\s+(?:back\s+)?(?:to\s+(?:the\s+)?)?"
                          r"(?:center|centre|straight(?: ahead)?|ahead|forward|front)\b|^\W*(?:center|centre)\W*$", re.I)
_LOOK = re.compile(_CLAUSE + r"(?:look(?:ing)?|turn your head|move your head)\s+(?:to\s+(?:the|your)\s+)?(?P<dir>left|right|up|down)\b",
                   re.I)


_THEN_SIDE = re.compile(r"\b(?:and|then)\b.{0,25}?\b(?P<dir>left|right)\b", re.I)


def _side(text, default='left'):
    t = str(text or '').lower()
    return 'right' if re.search(r'\bright\b', t) and not re.search(r'\bleft\b', t) else \
        'left' if re.search(r'\bleft\b', t) else default


def _amount(amt, deg, direction):
    if direction == 'around':
        return 180
    if deg:
        return max(1, min(360, int(deg)))
    a = (amt or '').lower()
    return STEP if a in ('a little', 'a little bit', 'a bit', 'slightly') else 90 if a == 'a lot' else TURN_DEG


# "again", "more", "a bit more up", "keep going (up)": the last move once more, or over and over until "stop"
# (user 2026-12-11: telling it to go up or down step by step "is tedious and the AI then forgets")
_LEAD = r"^\W*(?:(?:ok(?:ay)?|now|please|and|yes|yeah|good|great)\W+)*"
_AGAIN = re.compile(_LEAD + r"(?:again|more|further|a (?:little|bit|little bit) (?:more|further)|some more|once more|"
                    r"one more (?:time|step)|do (?:it|that) again|another (?:step|one)|(?:go|turn|look|move) (?:a bit |a little )?"
                    r"(?:more|further))(?:\s+(?P<dir>up|down|left|right))?\W*$", re.I)
_MORE_DIR = re.compile(r"\b(?:more|further|a (?:little|bit) more)\s+(?:to\s+the\s+)?(?P<dir>up|down|left|right)\b", re.I)
_KEEP = re.compile(r"\bkeep (?:on )?(?:going|looking|moving|tilting|turning)?\s*(?P<dir>up|down|left|right)?\b"
                   r"|\bcontinue\b|\bkeep (?:it )?going\b", re.I)
KEEP_MAX = 12                 # "keep going": at most this many steps
# "higher" / "lower" (2.58.3; user 2026-12-18: "the bot does not look higher when I ask": "So look even higher up."
# moved nothing and the AI said it had): a step up / down, when the words are about looking or are only a few words
_HIGHER = re.compile(r"\b(?P<hl>higher|lower)\b", re.I)
_ABOUT_LOOK = re.compile(r"\b(?:look\w*|tilt\w*|head|gaze|eyes?|glance|aim|point|move|go)\b", re.I)
KEEP_GAP_S = 0.8


def parse_command(words):
    """A move your words ask for: ('stop',) | ('search', side) | ('home',) | ('turn', side, deg) |
    ('look', left|right|up|down|center|you) | None. Look up/down go a step further each time (the skill adds)."""
    w = str(words or '')
    if _STOP.search(w):
        return ('stop',)
    if _SEARCH.search(w):
        return ('search', _side(w))
    m = _KEEP.search(w)
    if m and (m.group('dir') or re.search(r'\b(keep (it )?going|keep moving|continue)\b', w, re.I)):
        return ('again', (m.group('dir') or '').lower() or None, True)
    m = _AGAIN.search(w) or _MORE_DIR.search(w)
    if m:
        return ('again', (m.group('dir') or '').lower() or None, False)
    if _BEHIND.search(w) and not _NOT_BEHIND.search(w):
        return ('turn', 'left', 180)
    if _HOME.search(w) or re.match(r'^\W*home\W*$', w, re.I):
        return ('home',)
    m = _HIGHER.search(w)
    if m and (_ABOUT_LOOK.search(w) or len(re.findall(r"[a-z']+", w, re.I)) <= 4):
        return ('look', 'up' if m.group('hl').lower() == 'higher' else 'down')
    if _LOOK_YOU.search(w):
        return ('look', 'you')
    if _LOOK_CENTER.search(w):
        return ('look', 'center')
    m = _LOOK.search(w)
    if m:
        d, then = m.group('dir').lower(), _THEN_SIDE.search(w[m.end():])
        if d in ('up', 'down') and then:
            return ('seq', [('look', d), ('turn', then.group('dir').lower(), TURN_DEG) if 'turn' in then.group(0).lower()
                            else ('look', then.group('dir').lower())])
        return ('look', d)
    m = _TURN.search(w)
    if m:
        d = m.group('dir').lower()
        return ('turn', 'left' if d == 'around' else d, _amount(m.group('amt'), m.group('deg') or m.group('deg0'), d))
    return None


def heard_sound(robot, msg):
    """senses.on_stir: every sound with a direction, while he is not speaking or moving himself (his own noise)."""
    pos = msg.get('position')
    if not pos or robot.speaking() or robot.body_lock.locked() or time.time() - robot.moved_at < 0.8:
        return
    sounds = getattr(robot, 'sounds', None)
    if sounds is None:
        sounds = robot.sounds = []
    sounds.append((time.time(), float(msg.get('value') or 0), pos))
    del sounds[:-40]


def voice_dir(robot):
    """Where the loudest sound of the last VOICE_FRESH_S came from (the person's words): (yaw deg, loudness, s ago) or None."""
    now = time.time()
    near = [s for s in getattr(robot, 'sounds', None) or [] if now - s[0] < VOICE_FRESH_S and s[1] >= VOICE_MIN]
    if not near:
        return None
    t, loud, pos = max(near, key=lambda s: s[1])
    return math.degrees(math.atan2(pos.get('y') or 0, pos.get('x') or 0)), loud, now - t


def toward_front(robot):
    """Which way to turn to find the person: back toward his front first, where people mostly are (log 2026-12-18 07:56:
    he faced the monitor at -121 deg, the user sat at about -20)."""
    return 'left' if (robot.pose.get('yaw') or 0) < 0 else 'right'


def already(robot, kind, where=None):
    """Did the person's own words just make this move? Then the AI's line for it would do it twice. Another move ("look
    down and then left": his down is done, the AI's left is not) goes ahead."""
    if time.time() - robot.words_moved_at >= WORDS_HOLD_S:
        return False
    cmd = robot.words_cmd
    steps = cmd[1] if cmd and cmd[0] == 'seq' else [cmd] if cmd else []
    return kind in ('home', 'search') or where in (None, 'center', 'centre', 'you', 'around') \
        or not steps or any(where in c[1:] or c[0] == 'again' for c in steps)


class Motion:
    def __init__(self, hub):
        self.hub = hub

    def start(self, robot, cmd, why):
        """Run a move command on its own thread (one at a time per Jibo); a new one stops a search."""
        if not cmd or (robot.options or {}).get('body_enabled') is False:
            return False
        if robot.curious_turn and robot.stays_still():
            return False                              # on watch: he holds his spot
        t = self.hub.test
        if t and t.get('key') == robot.key:
            return False
        robot.search_gen += 1                         # any new move ends a search
        gen = robot.search_gen
        if cmd[0] == 'search':
            robot.search_on = gen
        robot.move_gen = gen

        def go():
            try:
                self._run(robot, cmd, why, gen)
            finally:
                robot.move_done = max(robot.move_done, gen)
        threading.Thread(target=go, daemon=True, name='jibo-move').start()
        return True

    def _body(self, robot, msg, timeout=20, wait=-1):
        """One body move, after any still running (wait: at most this many seconds for its turn)."""
        if not robot.body_lock.acquire(timeout=wait):
            return {'ok': False, 'error': 'Jibo is still moving'}
        try:
            return robot.request(msg, timeout=timeout)
        finally:
            robot.body_lock.release()

    def _step(self, robot, side, deg, wait=-1):
        if 'step' not in robot.has:
            return {'ok': False, 'error': f"the Sapphire Avatar skill on Jibo is {robot.version}; turning needs 2.11.0"}
        return self._body(robot, {'type': 'body', 'action': 'step', 'direction': side, 'deg': deg}, wait=wait)

    def _turn(self, robot, side, deg):
        """Turn and stay: one planner step (more than 180 degrees: two). (degrees done, problem or None)"""
        deg = max(1, min(360, int(deg)))
        done, gen = 0, robot.search_gen
        if robot.talk.state != 'idle' and not robot.searching():
            regard.leaves(robot)
        # parts of at most TURN_PART_MAX: a 179-degree look-at stalled after 20-50 degrees and only finished with the next
        # gesture (log 2026-12-18 08:04:58, 08:10:27: the picture after "turn around" still showed the person)
        n = -(-deg // TURN_PART_MAX)
        for part in [deg // n + (1 if i < deg % n else 0) for i in range(n)]:
            if done and gen != robot.search_gen:
                return done, 'stopped'
            if done:
                time.sleep(max(0.0, min(4.0, robot.body_at - time.time())))     # the last part has really ended
            out = self._step(robot, side, part)
            if not out.get('ok'):
                return done, out.get('error')
            robot.front, robot.looked, robot.moved_at = robot.pose['yaw'], None, time.time()
            if out.get('stopped'):
                return done, 'stopped on the way'
            done += part
        return done, None

    def look_at(self, robot, position, wait=-1):
        """Turn to a point around him (a face, a sound) and stay."""
        out = self._body(robot, {'type': 'body', 'action': 'lookat', 'position': position}, 15, wait)
        if out.get('ok'):
            robot.away = None
            robot.front, robot.moved_at = robot.pose['yaw'], time.time()
        return out

    def look(self, robot, where, wait=-1):
        """left | right | up | down | center | you. (ok, what he did in words, at a limit)"""
        if where not in ('you', 'center') and robot.talk.state != 'idle':
            regard.leaves(robot)
        if where == 'you':
            p = robot.presence or {}
            face = p.get('face') if p.get('faces') and time.time() - p.get('at', 0) < 20 else None
            face, words = face or regard.you(robot), 'looked at the person' if face else 'looked where the person was'
            if not face:
                return False, 'could not look at the person: no face seen, so he stayed where he was', False
            out = self.look_at(robot, face, wait)
        elif where in ('left', 'right'):
            out, words = self._step(robot, where, LOOK_DEG, wait), f'looked {LOOK_DEG} degrees {where}'
        elif where == 'center':                        # back from his looks, level; a turn is kept
            a = math.radians(robot.front)
            out = self._body(robot, {'type': 'body', 'action': 'lookat', 'position': {
                'x': round(math.cos(a), 4), 'y': round(math.sin(a), 4), 'z': REST_Z}}, 15, wait)
            words = 'looked straight ahead'
        else:
            out, words = self._body(robot, {'type': 'body', 'action': 'look', 'direction': where}, 15, wait), f'looked {where}'
        if not out.get('ok'):
            return False, f"could not look {where}: {out.get('error')}", False
        robot.looked, robot.moved_at = where, time.time()
        if out.get('stopped'):
            return False, f'started to look {where} but was stopped', False
        if out.get('limit') and where in ('up', 'down'):
            return True, f'looked {where}: already as far {where} as his head goes', True
        return True, words, False

    def idle_look(self, robot, where):
        """His own curious look: only if he is not moving, and never more than one look away from where he was left
        (looks add up now, so left, left, left would turn him around). The direction he looked, or None."""
        if where in ('left', 'right'):
            off = (robot.pose['yaw'] - robot.front + 180) % 360 - 180          # left +
            if (off if where == 'left' else -off) > LOOK_DEG / 2:
                where = 'right' if where == 'left' else 'left'
        ok, words, _ = self.look(robot, where, wait=1)
        if not ok:
            logger.info(f"[JIBO] {robot.friendly}: curious look: {words}")
        return where if ok else None

    # ---- his spot (user 2026-12-15): with 'Stays still' he holds the way he faces, or the way he was last told to face
    def hold_post(self, robot):
        """Called after every settings look: take his spot when he starts staying still, forget it when he stops."""
        if not robot.stays_still():
            robot.post = None
        elif robot.post is None and (robot.options or {}).get('body_enabled') is not False:
            if not robot.body_lock.acquire(timeout=8):
                return                                # still moving: the next look takes it
            try:
                self.sync(robot)
            finally:
                robot.body_lock.release()
            robot.post = dict(robot.pose)
            logger.info(f"[JIBO] {robot.friendly}: holds his spot: {robot.post}")

    def told(self, robot):
        """You told him to move (your words, or the AI's tool): that is his spot now."""
        if robot.stays_still():
            robot.post = dict(robot.pose)
            logger.info(f"[JIBO] {robot.friendly}: his spot is now {robot.post}")

    def back_to_post(self, robot):
        """After a conversation (gestures and looks move him): back to his spot, if nobody talks to him again."""
        time.sleep(1.5)
        t = self.hub.test
        if not robot.alive or not robot.stays_still() or not robot.post or robot.talk.state != 'idle' \
                or (t and t.get('key') == robot.key) or (robot.options or {}).get('body_enabled') is False:
            return
        self.sync(robot)
        post = robot.post
        if abs((robot.pose['yaw'] - post['yaw'] + 180) % 360 - 180) < 4 and abs(robot.pose['pitch'] - post['pitch']) < 4:
            return
        a, up = math.radians(post['yaw']), math.atan(REST_Z) + math.radians(post['pitch'])
        out = self.look_at(robot, {'x': round(math.cos(a), 4), 'y': round(math.sin(a), 4), 'z': round(math.tan(up), 4)}, wait=20)
        logger.info(f"[JIBO] {robot.friendly}: back to his spot {post}" + ('' if out.get('ok') else f" not done: {out.get('error')}"))

    def sync(self, robot):
        """He (re)joined, maybe already turned: ask where he faces, without moving."""
        if 'step' in robot.has:
            robot.request({'type': 'body', 'action': 'where'}, timeout=10)

    # ---- what he did and where he is (hooks/body.py tells the AI every turn)
    def did(self, robot, text):
        robot.did.append((time.time(), text))
        del robot.did[:-8]

    def resolve(self, robot, cmd):
        """('again', dir|None, keep) -> the move to repeat: ('turn', side, deg) | ('look', dir) | None."""
        _, d, _keep = cmd
        last = robot.last_cmd
        if d in ('up', 'down'):
            return ('look', d)
        if d in ('left', 'right'):
            if last and last[0] in ('turn', 'look') and last[1] == d:
                return last                           # the same again: a look goes on as looks, a turn as turns
            return ('turn', d, TURN_DEG)
        if last and (last[0] == 'turn' or last[0] == 'look' and last[1] in ('left', 'right', 'up', 'down')):
            return last
        return None

    def _run(self, robot, cmd, why, gen):
        kind = cmd[0]
        try:
            if kind == 'seq':                         # "look down and then left": one after the other
                for c in cmd[1]:
                    if gen != robot.search_gen or not robot.alive:
                        return
                    self._run(robot, c, why, gen)
                return
            if kind == 'again':
                step = self.resolve(robot, cmd)
                if not step:
                    self.did(robot, "'again' asked, but there was no turn or look to repeat")
                    return
                if robot.left:
                    regard.again(robot)                   # "a bit more": from that look, not from you
                if not cmd[2]:
                    return self._run(robot, step, why, gen)
                logger.info(f"[JIBO] {robot.friendly}: keeps going: {step} until stop ({why})")
                for i in range(KEEP_MAX):
                    if gen != robot.search_gen or not robot.alive:
                        return
                    if not self._run(robot, step, why, gen):
                        return                            # at a limit, or it failed: said in did
                    time.sleep(KEEP_GAP_S)
                return
            if kind == 'turn':
                done, err = self._turn(robot, cmd[1], cmd[2])
                logger.info(f"[JIBO] {robot.friendly}: turned {done} deg {cmd[1]} ({why})" + (f": {err}" if err else ''))
                robot.last_cmd = cmd
                self.did(robot, f"turned {done} degrees {cmd[1]}" + (f" ({err})" if err else ''))
                return done > 0 and not err
            elif kind == 'stop':
                out = robot.request({'type': 'body', 'action': 'stop'}, timeout=15)    # not queued: at once
                logger.info(f"[JIBO] {robot.friendly}: stop ({why})" + ('' if out.get('ok') else f": {out.get('error')}"))
                self.did(robot, 'stopped moving')
            elif kind == 'look':
                ok, words, limit = self.look(robot, cmd[1])
                if ok and words.startswith('looked where the person was') and why == 'from your words':
                    time.sleep(SEARCH_LOOK_S)             # he remembers where you were; are you there?
                    ok, words = bool((robot.presence or {}).get('faces')), 'no face seen where the person was'
                    words = 'looked at the person' if ok else words
                if not ok and cmd[1] == 'you' and 'no face seen' in words and why == 'from your words' \
                        and gen == robot.search_gen:
                    robot.search_on = gen             # "look at me" from out of his sight: turn until he sees you
                    return self._search(robot, toward_front(robot), why, gen)
                logger.info(f"[JIBO] {robot.friendly}: {words} ({why}); faces {robot.pose}")
                self.did(robot, words)
                if cmd[1] not in ('you', 'center'):
                    robot.last_cmd = cmd
                return ok and not limit
            elif kind == 'home':
                out = self._body(robot, {'type': 'body', 'action': 'home'}, 40)
                robot.looked = None
                logger.info(f"[JIBO] {robot.friendly}: home, facing forward ({why})"
                            + ('' if out.get('ok') else f" not done: {out.get('error')}"))
                self.did(robot, 'went home, facing forward' if out.get('ok') else f"could not go home: {out.get('error')}")
                return bool(out.get('ok'))
            elif kind == 'search':
                self._search(robot, cmd[1], why, gen)
        except Exception as e:
            logger.info(f"[JIBO] {robot.friendly}: {kind} failed: {e}")
        finally:
            if robot.search_on == gen:
                robot.search_on = 0
            if why == 'from your words':
                self.told(robot)

    def _face(self, robot, since):
        """A face seen since then: from presence, or from tracking (which tells where it is while it is off the middle)."""
        f = getattr(robot, 'face_seen', None)
        if f and f[1] >= since:
            return f[0]
        p = robot.presence or {}
        return p.get('face') if p.get('faces') and p.get('at', 0) >= since else None

    def _face_wait(self, robot, since, wait):
        """A face reported within `wait` more seconds (checked every 0.1 s): found as soon as it comes."""
        t_end = time.time() + wait
        while time.time() < t_end:
            face = self._face(robot, since)
            if face:
                return face
            time.sleep(0.1)
        return None

    def _level_look(self, robot, yaw):
        a = math.radians(yaw)
        return self.look_at(robot, {'x': round(math.cos(a), 4), 'y': round(math.sin(a), 4), 'z': REST_Z})

    def _found(self, robot, face, turned, side, gen, how=''):
        out = self.look_at(robot, face)
        self.did(robot, f"{how or f'turned {turned} degrees {side} and'} found a face" + (
            ': now looking at the person' if out.get('ok') else f", but could not turn to it: {out.get('error')}"))
        logger.info(f"[JIBO] {robot.friendly}: found a face {how or f'after turning {turned} deg {side}'}"
                    + ('' if out.get('ok') else f" (could not turn to it: {out.get('error')})"))
        robot.search_result = ('found', turned, time.time())
        if out.get('ok'):
            self._hone(robot, gen)

    def _hone(self, robot, gen):
        """Squarely on the person (user 2026-12-18): tracking tells where the face is while it is off his middle; turn
        to it until it is within HONE_DEG or nothing more comes."""
        off = None
        for i in range(HONE_TRIES):
            t = time.time()
            time.sleep(HONE_WAIT_S)
            if gen != robot.search_gen or not robot.alive:
                return
            f = getattr(robot, 'face_seen', None)
            if not f or f[1] < t:
                break                                   # nothing reported off the middle: he has the person there
            off = (math.degrees(math.atan2(f[0].get('y') or 0, f[0].get('x') or 0)) - (robot.pose.get('yaw') or 0) + 180) % 360 - 180
            if abs(off) < HONE_DEG:
                break
            out = self.look_at(robot, f[0])
            logger.info(f"[JIBO] {robot.friendly}: hones in: the face was {abs(off):.0f} deg {'left' if off > 0 else 'right'} of his middle"
                        + ('' if out.get('ok') else f" (not done: {out.get('error')})"))
            off = None
        logger.info(f"[JIBO] {robot.friendly}: has the person in the middle of his view" if off is None or abs(off) < HONE_DEG
                    else f"[JIBO] {robot.friendly}: the face stays {abs(off):.0f} deg off his middle")

    def _search(self, robot, side, why, gen):
        logger.info(f"[JIBO] {robot.friendly}: turning {side} step by step until he sees a face ({why})")
        voice = voice_dir(robot)
        if voice:
            # where the voice came from first, level, then a little either side (a voice is known to 45-degree slices)
            yaw, loud, ago = voice
            out = self._level_look(robot, yaw)
            logger.info(f"[JIBO] {robot.friendly}: turns to where your voice came from: {yaw:.0f} deg (loudness {loud:.2f}, "
                        f"{ago:.1f} s ago)" + ('' if out.get('ok') else f" not done: {out.get('error')}"))
            for step, way in ((0, None), (VOICE_SWEEP_DEG, 'left'), (2 * VOICE_SWEEP_DEG, 'right')):
                if gen != robot.search_gen or not robot.alive:
                    return
                if way:
                    done, err = self._turn(robot, way, step)
                    if err:
                        break
                t0 = time.time()
                time.sleep(VOICE_LOOK_S)
                face = self._face(robot, t0 - 0.3) or self._face_wait(robot, t0 - 0.3, SEARCH_LOOK_S - VOICE_LOOK_S)
                if face:
                    return self._found(robot, face, 0, side, gen, how='near where your voice came from:')
            logger.info(f"[JIBO] {robot.friendly}: no face near the voice: looks around")
            side = toward_front(robot)
        else:
            up = robot.pose.get('pitch') or 0
            if abs(up) >= LEVEL_FOR_SEARCH:
                # tilted up at the monitor, he turned a full circle and saw only the wall above the person (log 2026-12-18 07:58)
                out = self._level_look(robot, robot.pose.get('yaw') or 0)
                logger.info(f"[JIBO] {robot.friendly}: levels his look first (was {up} deg {'up' if up > 0 else 'down'})"
                            + ('' if out.get('ok') else f" not done: {out.get('error')}"))
        if gen != robot.search_gen:
            return
        turned, t0 = 0, time.time()
        while turned < 360:
            if gen != robot.search_gen or not robot.alive:
                logger.info(f"[JIBO] {robot.friendly}: search stopped after {turned} deg (another move)")
                return
            # a face seen now, or reported since this step started (presence also beats every 15 s)
            face = self._face(robot, t0 - 0.5) or (None if voice else (robot.presence or {}).get('face')
                                                   if (robot.presence or {}).get('faces') else None)
            if face:
                return self._found(robot, face, turned, side, gen)
            done, err = self._turn(robot, side, SEARCH_DEG)
            turned += done
            if err:
                logger.info(f"[JIBO] {robot.friendly}: search stopped after {turned} deg: {err}")
                robot.search_result = ('stopped', turned, time.time())
                return
            t0 = time.time()
            time.sleep(SEARCH_LOOK_S)
        logger.info(f"[JIBO] {robot.friendly}: turned all the way around, no face seen")
        self.did(robot, f"turned all the way around ({turned} degrees {side}), no face seen")
        robot.search_result = ('none', turned, time.time())

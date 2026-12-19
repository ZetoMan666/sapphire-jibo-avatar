"""Alive while he talks (user 2026-12-18: "When someone speaks they are almost always moving their hands and feet and
eyes ... too robotic").

Before, each sentence got one move when it started (perform: an eye or a gesture) and then he stood still, often for
10-20 s. Now each sentence also gets small moves spread over its sound, the way the original Jibo moved with his own
speech (his library's embodied-dialog moves):
  a pause in his voice   at a comma, "but", "or", a dash: a posture shift, a thoughtful sway at "...", or an eye move
  the end                "?" a wondering eye, "!" an eye pop, "." now and then a small accent
  no move for a while    a weight shift or a speaking eye, so he never stands frozen
The pauses are found in the sound itself (ring_talk levels), so a move falls where he really pauses.
Only moves that start AND end in his neutral pose are used (animdb startsNeutral/endsNeutral): the original comma,
question and list moves end half-way and were chained by Jibo's own speech system; alone they would leave him stuck.
He keeps still where he must (same rules as lively.py): Body off, a hand on his head, a look he holds, a search, a
page test, watch mode while on his own. A murmur to himself gets fewer and mostly eye moves. Nothing waits: a real
move (your words, a turn, a feeling's gesture) goes first and the talking move is simply skipped.
"""
import logging
import random
import re
import threading
import time

from . import gestures, lively

logger = logging.getLogger('plugins.jibo')

_E = 'animations/'
POSTURE = [_E + 'embodieddialog/speak_posture_shift_01_01.keys']
ELLIPSIS = [_E + 'embodieddialog/auto-tagging/ellipsis/ellipsis_0%d_01.keys' % n for n in (1, 2, 3)]   # 04 drives the ring (LED)
PERIOD = [_E + 'embodieddialog/auto-tagging/period/period_01_01.keys']
SHIFTS = lively.SHIFTS
# 2.58.1: no eye moves that change the eye's texture (brightness): eye_speaking_loop, exclamation_00 and eye-bounce left
# it bright (user 2026-12-18: "the eye seems to get stuck at being bright again"). Only the plain moves lively.py uses.
EYE_TALK = [_E + p + '.keys' for p in (
    'faceid/eye-saccade-01', 'faceid/eye-saccade-03', 'faceid/eye-saccade-05', 'blinks/eye_quick_blink_01_01',
    'blinks/eye_blink_01_01', 'glances/left/glance_left_01_01', 'glances/right/glance_right_02_01')]
EYE_POP = [_E + 'blinks/eye_double_blink_01_01.keys', _E + 'emotions/happy/eye_happy_00.keys']
CLEAR = _E + 'clear-02.keys'     # one frame: his eye as it normally is (eye.js reset, idles.py, sleep.py)
EYE_WONDER = lively.EYE_WONDER
WONDER = [_E + 'socio_communicative/question/question_04_01.keys']

QUIET = 0.08                    # his voice below this (0-1) is a pause
PAUSE_MIN_S = 0.15              # this long at least
EDGE_S = 0.35                   # not in the first / last part of a sentence
SNAP_S = 0.7                    # a word mark (comma, but, or) moves to a real pause this close
GAP_S = 1.1                     # two talking moves at least this far apart (2.58.1: was 1.6, "too little")
FILL_S = (1.4, 2.4)             # no move this long: a filler (2.58.1: was 2.4-3.8)
END_LEAD_S = 0.45               # the end move this long before the sound ends
LEAD_S = 0.12                   # a move is asked for this early (the robot needs a moment)
MURMUR_BODY = 0.5               # to himself: this share of the moves may use the body
PERIOD_P = 0.35                 # a "." gets its small accent this often
FPS = 30.0                      # animdb durations are frames

_MARK = re.compile(r'(\.\.\.|\u2026)|([,;:]|\s[\u2014\u2013-]\s)|\b(but|or|and so|because|although)\b', re.I)


def plan(text, seconds, levels, step=0.1):
    """[(offset s, kind)] for one sentence of `seconds` with loudness `levels` (one per `step` s). Pure: tested alone."""
    text = (text or '').strip()
    if seconds < 1.2:
        return []
    pauses, run = [], 0
    for i, v in enumerate(list(levels or []) + [1.0]):
        if v < QUIET:
            run += 1
            continue
        if run * step >= PAUSE_MIN_S:
            mid = (i - run / 2.0) * step
            if EDGE_S <= mid <= seconds - EDGE_S:
                pauses.append((mid, run * step))
        run = 0
    beats = []
    n = max(1, len(text))
    for m in _MARK.finditer(text):
        t = m.start() / n * seconds
        near = [p for p in pauses if abs(p[0] - t) <= SNAP_S]
        if near:
            t = min(near, key=lambda p: abs(p[0] - t))[0]
        elif not EDGE_S <= t <= seconds - EDGE_S:
            continue
        beats.append((t, 'ellipsis' if m.group(1) else 'pause', 2 if m.group(1) or m.group(3) else 1))
    used = {round(b[0], 1) for b in beats}
    for t, length in pauses:                          # a long real pause with no word mark: he pauses there too
        if length >= 0.35 and round(t, 1) not in used:
            beats.append((t, 'pause', 1))
    end = text.rstrip('"\')\u201d ')[-1:] if text else ''
    t_end = max(EDGE_S, seconds - END_LEAD_S)
    if end == '?':
        beats.append((t_end, 'question', 3))
    elif end == '!':
        beats.append((t_end, 'exclaim', 3))
    elif end == '.' and random.random() < PERIOD_P:
        beats.append((t_end, 'period', 0))
    # strongest first, then keep only those GAP_S from every one kept
    kept = []
    for b in sorted(beats, key=lambda b: (-b[2], b[0])):
        if all(abs(b[0] - k[0]) >= GAP_S for k in kept):
            kept.append(b)
    kept.sort()
    out, last = [], 0.0
    for t, kind, _ in kept + [(seconds, None, 0)]:
        gap = random.uniform(*FILL_S)
        while t - last > gap + GAP_S * 0.5 and last + gap < seconds - EDGE_S:
            last += gap
            out.append((round(last, 2), 'fill'))
            gap = random.uniform(*FILL_S)
        if kind:
            out.append((round(t, 2), kind))
            last = t
    return out


def _have():
    return {v.get('path') for v in gestures._db().values()}


class Talking:
    def __init__(self, hub):
        self.hub = hub
        self.lock = threading.Lock()
        self.last = {}                  # robot key -> the last path played, never twice in a row
        self.done = {}                  # robot key -> [kinds played] for the log, flushed per reply
        self.check()

    def check(self):
        """Which of the moves named here his library does not have (again when the first library arrives)."""
        h = _have()
        self.missing = [p for p in POSTURE + ELLIPSIS + PERIOD + EYE_TALK + EYE_POP + WONDER if p not in h]
        if self.missing and h:
            logger.info(f"[JIBO] talking moves: not in his library, left out: {', '.join(self.missing)}")

    def sentence(self, robot, text, seconds, levels, start):
        """One sentence starts at `start` (time.time() clock) and lasts `seconds`: its moves are planned and timed."""
        try:
            beats = plan(text, seconds, levels)
        except Exception as e:
            logger.info(f"[JIBO] talking moves not planned: {e}")
            return
        if not beats:
            return
        end = start + seconds
        for t, kind in beats:
            delay = start + t - LEAD_S - time.time()
            if delay < 0:
                continue
            tm = threading.Timer(delay, self._beat, args=(robot, kind, end))
            tm.daemon = True
            tm.start()
        tm = threading.Timer(max(0.0, end + 1.0 - time.time()), self._flush, args=(robot,))
        tm.daemon = True
        tm.start()

    def _flush(self, robot):
        if not robot.speaking():                       # the reply is over (another sentence would have pushed this on)
            self.reply_over(robot)
            if getattr(robot, 'talk_eye_used', False) and robot.eye_on is not False and robot.alive:
                robot.talk_eye_used = False            # his eye back to normal after the moves (2.58.1, safety net)
                t = self.hub.test
                if not (t and t.get('key') == robot.key) and not robot.idling.startswith('asked'):
                    try:
                        robot.request({'type': 'eye', 'action': 'play', 'path': CLEAR}, timeout=5)
                    except Exception as e:
                        logger.debug(f"[JIBO] eye not cleared: {e}")

    # ---- one move
    def _still(self, robot):
        """Why he may not move his body now ('' = he may)."""
        o, t = robot.options or {}, self.hub.test
        if t and t.get('key') == robot.key:
            return 'a test'
        if o.get('body_enabled') is False or robot.body_on is False:
            return 'body off'
        if robot.handled():
            return 'a hand on his head'
        if robot.searching() or (hasattr(self.hub, 'seeking') and self.hub.seeking(robot)):
            return 'looking for someone'
        if robot.holds_look() or robot.keeping or robot.away:
            return 'holds a look'
        if robot.curious_turn and robot.stays_still():
            return 'on watch'
        if lively.keeps_look(robot) and abs(int((robot.pose or {}).get('pitch') or 0)) > lively.LEVEL_DEG:
            return 'keeps a look'
        if robot.idling.startswith('asked'):
            return 'plays an animation'
        return ''

    def _beat(self, robot, kind, end):
        now = time.time()
        if not robot.alive or robot.hush or now > end or not robot.speaking():
            return
        t = self.hub.test
        if t and t.get('key') == robot.key:
            return
        body_ok = not self._still(robot) and (not robot.murmur or random.random() < MURMUR_BODY)
        if kind == 'question':
            body, eye = (WONDER if random.random() < 0.4 else None), EYE_WONDER
        elif kind == 'exclaim':
            body, eye = None, EYE_POP
        elif kind == 'period':
            body, eye = PERIOD, None
        elif kind == 'ellipsis':
            body, eye = ELLIPSIS, EYE_TALK
        elif kind == 'pause':
            r = random.random()
            body, eye = (POSTURE if r < 0.35 else SHIFTS if r < 0.7 else ELLIPSIS), EYE_TALK
        else:                                          # fill
            body, eye = (SHIFTS if random.random() < 0.75 else POSTURE), EYE_TALK
        if not body_ok:
            body = None
        miss = set(self.missing)
        body = [p for p in (body or []) if p not in miss]
        eye = [p for p in (eye or []) if p not in miss]
        if not body and (not eye or robot.eye_on is False):
            return
        last = self.last.get(robot.key)
        pool = body or eye
        path = random.choice([p for p in pool if p != last] or pool)
        self.last[robot.key] = path
        try:
            if body:
                # never waits for its turn: a real move goes first, this one is then skipped
                out = self.hub.motion._body(robot, {'type': 'body', 'action': 'gesture', 'path': path}, 10, 0.05)
                if out.get('ok'):
                    robot.moved_at = max(robot.moved_at, time.time() - 2.2)   # his own move is not movement around him
            else:
                out = robot.request({'type': 'eye', 'action': 'play', 'path': path}, timeout=8)
            if out.get('ok'):
                robot.eye_moved_at = time.time()
                robot.talk_eye_used = True
                with self.lock:
                    self.done.setdefault(robot.key, []).append(kind + ('' if body else ' (eye)'))
        except Exception as e:
            logger.debug(f"[JIBO] talking move: {e}")

    def reply_over(self, robot):
        """The log line: what he did while he talked (one line per reply)."""
        with self.lock:
            done = self.done.pop(robot.key, None)
        if done:
            logger.info(f"[JIBO] {robot.friendly}: while talking he moved {len(done)} time(s): " + ', '.join(done[-16:]))

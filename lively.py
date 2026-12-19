"""Alive while he listens (user 2026-12-15: "When the robot is in Listening mode it acts frozen rather than a live
animated partner ... so it is not monkey see monkey do").

While the microphone is open for the person he used to do nothing but light his ring. Now, by himself and never twice
the same way in a row:
  waiting for words   looks about with his eye, blinks, shifts his weight; after a longer silence a wondering look
  being spoken to     keeps his eyes on the person (senses.py turns him to the face), blinks, small "I follow you" eye
  a pause in it       a small nod
All of it Jibo's own silent library moves. A place the person (or the AI) made him look at is kept: eye only then,
because every body gesture ends with a level head. Nothing here asks the AI or makes a sound.
"""
import logging
import random
import threading
import time

from . import gestures, regard

logger = logging.getLogger('plugins.jibo')

TICK_S = 0.15
WAIT_GAP_S = (2.0, 4.5)         # between two moves while he waits for words
TALK_GAP_S = (1.6, 3.6)         # and while the person speaks
NOD_PAUSE_S = (0.35, 0.8)       # a pause this long in the person's words is the moment for a nod
NOD_GAP_S = 4.5
NOD_AFTER_S = 1.2               # not before the person has spoken this long
LONG_WAIT_S = 11.0              # silence this long: he starts to wonder
KEEP_LOOK_S = 45.0              # a look somebody asked for is not undone by a gesture this long
LEVEL_DEG = 8

_E = 'animations/'
EYE_IDLE = [_E + p + '.keys' for p in (
    'glances/left/glance_left_01_01', 'glances/left/glance_left_02_01', 'glances/right/glance_right_02_01',
    'glances/up/glance_up_01_01', 'glances/down/glance_down_01_01', 'various/livability/segments/eye-darts/eye-dart-left-01',
    'various/livability/segments/eye-darts/eye-dart-right-01', 'various/livability/segments/eye-darts/eye-dart-left-right-00',
    'blinks/eye_double_blink_01_01', 'blinks/eye_long_blink_01')]
EYE_WITH_YOU = [_E + p + '.keys' for p in (
    'blinks/eye_blink_01_01', 'blinks/eye_quick_blink_01_01', 'blinks/eye_medium_blink_01', 'faceid/eye-saccade-01',
    'faceid/eye-saccade-03', 'faceid/eye-saccade-05', 'emotions/happy/eye_happy_00')]
EYE_WONDER = [_E + 'emotions/confused/eye_curious_01_01.keys', _E + 'glances/up/glance_up_01_01.keys']
NODS = [_E + 'socio_communicative/yes/yep_0%d.keys' % n for n in (1, 2, 3)] + [_E + 'socio_communicative/confirm/got_it_02_02.keys']
LISTEN = [_E + 'listening/listening_0%d.keys' % n for n in (0, 1, 4, 5)]
SHIFTS = [_E + 'shifts/shift_%02d.keys' % n for n in (1, 2, 3, 4, 5, 6, 8, 10, 16, 18, 19, 22)]
WONDER = [_E + 'socio_communicative/question/question_04_01.keys', _E + 'checking/checking_00_01.keys',
          _E + 'checking/checking_02_01.keys']


def keeps_look(robot):
    """Somebody made him look somewhere a short while ago: he stays with it."""
    return time.time() - max(robot.words_moved_at, robot.ai_moved_at) < KEEP_LOOK_S


class Lively:
    def __init__(self, hub):
        self.hub = hub
        self.alive = True
        self.state = {}                 # robot key -> {'t0', 'next', 'nod', 'talk', 'last', 'busy', 'n'}
        threading.Thread(target=self._loop, daemon=True, name='jibo-lively').start()

    def stop(self):
        self.alive = False

    def _loop(self):
        while self.alive and self.hub.alive:
            time.sleep(TICK_S)
            for robot in list(self.hub.robots.values()):
                try:
                    self.tick(robot)
                except Exception as e:
                    logger.debug(f"[JIBO] lively: {e}")

    def tick(self, robot, now=None):
        now = now or time.time()
        talk, t = getattr(robot, 'talk', None), self.hub.test
        if not robot.alive or talk is None or talk.state != 'capture' or (t and t.get('key') == robot.key):
            s = self.state.pop(robot.key, None)
            if s and s['n']:
                logger.info(f"[JIBO] {robot.friendly}: while listening he moved by himself {len(s['n'])} time(s): "
                            + ', '.join(s['n'][-12:]))
            return
        s = self.state.get(robot.key)
        if s is None or s['t0'] != talk.t0 and not s['talk'] and not robot.speaking():
            n = s['n'] if s else []
            s = self.state[robot.key] = {'t0': talk.t0, 'next': now + random.uniform(0.8, 1.8), 'nod': 0.0, 'talk': 0.0,
                                         'last': '', 'busy': False, 'n': n}
        if robot.speaking() or robot.searching() or s['busy']:
            return
        if regard.due(robot, now):
            s['next'] = now + random.uniform(*TALK_GAP_S)
            return
        if talk.speech_seen:
            s['talk'] = s['talk'] or now
            quiet = now - talk.last_voice
            if NOD_PAUSE_S[0] <= quiet <= NOD_PAUSE_S[1]:
                if now - s['nod'] > NOD_GAP_S and talk.last_voice - s['talk'] > NOD_AFTER_S:
                    s['nod'] = now
                    s['next'] = now + random.uniform(*TALK_GAP_S)
                    self._do(robot, s, 'nod', NODS, EYE_WITH_YOU)
                return
            if quiet < NOD_PAUSE_S[0] and now >= s['next']:
                s['next'] = now + random.uniform(*TALK_GAP_S)
                if random.random() < 0.25:
                    self._do(robot, s, 'lean in', LISTEN, EYE_WITH_YOU)
                else:
                    self._do(robot, s, 'eye', None, EYE_WITH_YOU)
            return
        if now < s['next']:
            return
        s['next'] = now + random.uniform(*WAIT_GAP_S)
        r = random.random()
        if now - talk.t0 > LONG_WAIT_S and r < 0.3:
            self._do(robot, s, 'wonder', WONDER, EYE_WONDER)
        elif r < 0.6:
            self._do(robot, s, 'shift', SHIFTS if random.random() < 0.75 else LISTEN, EYE_IDLE)
        else:
            self._do(robot, s, 'eye', None, EYE_IDLE)

    def _do(self, robot, s, what, body, eye):
        """One move: the body's when he may move and is not keeping a look, else the eye's."""
        o = robot.options or {}
        level = abs(int((robot.pose or {}).get('pitch') or 0)) <= LEVEL_DEG
        if body and (o.get('body_enabled') is False or robot.body_on is False or (keeps_look(robot) and not level)
                     or robot.handled() or robot.keeping or robot.away):
            body = None
        if not body and robot.eye_on is False:
            return
        path = random.choice([p for p in (body or eye) if p != s['last']])
        s['last'], s['busy'] = path, True

        def go():
            try:
                if body:
                    # never waits for its turn: a real move (your words, the face he follows) goes first
                    out = self.hub.motion._body(robot, {'type': 'body', 'action': 'gesture', 'path': path}, 10, 0.05)
                else:
                    out = robot.request({'type': 'eye', 'action': 'play', 'path': path}, timeout=8)
                if out.get('ok'):
                    s['n'].append(what if body or what == 'eye' else what + ' (eye)')
                    robot.eye_moved_at = time.time()
                    if body:
                        robot.moved_at = max(robot.moved_at, time.time() - 2.2)   # his own small move is not 'movement' around him
            except Exception as e:
                logger.debug(f"[JIBO] lively: {e}")
            finally:
                s['busy'] = False
        threading.Thread(target=go, daemon=True, name='jibo-alive').start()


def missing():
    """Library moves named here that this Jibo's library list does not have (a test asks)."""
    have = {v.get('path') for v in gestures._db().values()}
    return [p for p in EYE_IDLE + EYE_WITH_YOU + EYE_WONDER + NODS + LISTEN + SHIFTS + WONDER if p not in have]

"""He looks like he is thinking while the AI thinks (2.53.0, user 2026-12-17: "when Sapphire is thinking the robot is
motionless. It would be nice to see some fidgeting or random thinking behaviour with some kind of light activity. This
would give us the impression of thoughts").

From the 'thinking' / 'tool' cue (talk.show) until his first sentence plays (device_driver._speak) or the conversation
moves on:
  light   the ring breathes slowly in violet, with short flickers of a lighter violet now and then (sparks of
          thought); magenta while a tool runs. His first sentence takes the ring over (ring_talk), as before.
  moves   about a second in, a glance up or one of Jibo's own "thinking" animations (2.53.1), then every 2-3.5 s one
          small thing at random: a body move (glance, thinking animation, fidget) or an eye-only thinking expression
          (2.53.3: the eye half of his thinking/glance animations, curious, confused; never the bright
          embodieddialog/thinking_short, nor emoji) or a blink. Body
          moves at most every BODY_GAP_S and only with Body on; none while a tool runs (a camera picture waits for
          the body lock anyway), none while he holds a look, searches, is touched or 'Stays still'.
Setting "While thinking" (Body tab): off | light (light only) | all (light and moves, default).
Nothing new on the robot: Jibo's own library animations and the skill's ring effects (glow, flicker).
"""
import logging
import random
import threading
import time

logger = logging.getLogger('plugins.jibo')

VIOLET = [0.45, 0.0, 1.0]           # the thinking colour the skill's cue used (CUE_RGB.thinking)
SPARK = [0.75, 0.45, 1.0]           # a lighter violet for the sparks
MAGENTA = [1.0, 0.0, 0.8]           # a tool runs (CUE_RGB.tool)
BREATH_S = 2.4                      # one slow breath of the ring
SPARK_EVERY = (2.5, 5.0)            # seconds between sparks
FIRST_SPARK = (1.0, 1.8)            # the first one soon: many thoughts last only 4-5 s (2.53.1)
SPARK_S = 0.9                       # how long one spark flickers
FIRST_MOVE_S = 0.9                  # his first thinking thing (2.53.1: a body move first, the eye alone looked like a flash)
MOVE_EVERY = (2.0, 3.5)             # seconds between his small thinking things
BODY_GAP_S = 7.0                    # body moves at least this far apart
START_S = 0.35                      # after the cue's own "ring off" has reached him
MAX_S = 90.0                        # a thought this long: he stops fidgeting (the light stays until the reply)
BODY_THINGS = ('thinking', 'fidget', 'glance_up', 'glance_left', 'glance_right')


def mode(robot):
    m = str((robot.options or {}).get('thinking_moves') or 'all')
    return m if m in ('off', 'light', 'all') else 'all'


class Thinker:
    def __init__(self, hub):
        self.hub = hub

    # ---- from talk.show / device_driver._speak
    def start(self, robot, what):
        """'thinking' or 'tool' began (again). A tool after thinking only changes the colour and stops body moves."""
        if mode(robot) == 'off':
            return
        st = getattr(robot, 'thinker', None)
        if st and st['gen'] == robot.think_gen and st['alive']:
            if st['what'] != what:
                st['what'] = what
                st['recolor'] = True
            return
        robot.think_gen += 1
        st = {'gen': robot.think_gen, 'what': what, 'alive': True, 'recolor': False, 'ring': False}
        robot.thinker = st
        threading.Thread(target=self._run, args=(robot, st), daemon=True, name='jibo-think').start()

    def stop(self, robot, ring_off=True):
        """The thought is over. ring_off=False when his voice starts: its own light takes the ring over."""
        st = getattr(robot, 'thinker', None)
        if not st or not st['alive']:
            return
        st['alive'] = False
        robot.think_gen += 1
        if ring_off and st['ring'] and self._ring_free(robot):
            robot.send({'id': 'think', 'type': 'light', 'effect': 'off'})

    # ---- checks
    def _on(self, robot, st):
        t = self.hub.test
        return (st['alive'] and st['gen'] == robot.think_gen and robot.alive and self.hub.alive
                and not (t and t.get('key') == robot.key) and not robot.speaking())

    def _ring_free(self, robot):
        return robot.ring_on is not False and time.time() >= robot.ring_until     # the AI's own light stays

    def _body_free(self, robot, st):
        talk = getattr(robot, 'talk', None)
        return (mode(robot) == 'all' and st['what'] == 'thinking' and robot.body_on is not False and not robot.stays_still()
                and not robot.holds_look() and not robot.searching() and not robot.handled() and not robot.asleep
                and not robot.idling and not robot.acting and not robot.following and robot.move_done >= robot.move_gen
                and not (talk is not None and talk.seek))

    def _eye_free(self, robot):
        return mode(robot) == 'all' and robot.eye_on is not False and not robot.idling and not robot.holds_look()

    # ---- the light
    def _ring(self, robot, st, effect, rgb, **extra):
        if not self._ring_free(robot):
            return
        # an id, like ring_talk's: the skill acts only on messages that carry one (2.53.1: the light was dropped)
        msg = dict({'id': 'think', 'type': 'light', 'effect': effect, 'rgb': rgb}, **extra)
        robot.send(msg)
        st['ring'] = True

    def _breathe(self, robot, st):
        self._ring(robot, st, 'glow', MAGENTA if st['what'] == 'tool' else VIOLET, period=BREATH_S)

    # ---- his small thinking things
    def reset(self):
        self._pool = None                                 # the first library has just arrived: look again

    def _eye_pool(self):
        """Eye-only thinking expressions (2.53.3, user: "I want eye animations, they are the best! But the bright eye
        light-up is distracting"): the eye half of Jibo's own thinking animations and glances (the skill's eye player
        plays only the screen channels, never a motor), his curious and confused eyes. Not embodieddialog/thinking_short
        (the bright one), no emoji pictures."""
        if getattr(self, '_pool', None) is None:
            from . import gestures as gestures_mod, expressions
            pool = []
            for name in ('thinking', 'glance_up', 'glance_left', 'glance_right'):
                pool += [(p, None) for p in gestures_mod.versions(name)]
            for p in ('animations/emotions/confused/eye_curious_01_01.keys',
                      'animations/emotions/eye_expressions/curious/eye_curious_in_01.keys',
                      'animations/emotions/confused/confused_00.keys'):
                pool.append((p, expressions.out_for(p)))
            self._pool = [(p, o) for p, o in pool if p and '/emoji/' not in p and 'thinking_short' not in p]
        return self._pool

    def _eye_think(self, robot, st):
        pool = self._eye_pool()
        if not pool:
            return False
        recent = st.setdefault('eyes', [])
        path, out = random.choice([x for x in pool if x[0] not in recent] or pool)
        recent.append(path)
        del recent[:-4]
        robot.request({'type': 'eye', 'action': 'play', 'path': path, 'out': out, 'hold': 900}, timeout=15)
        robot.eye_moved_at = time.time()
        return True

    def _gesture(self, robot, st, name):
        from . import gestures as gestures_mod
        path, n, total = gestures_mod.pick(name, random.randint(1, 99))
        if not path or not robot.body_lock.acquire(timeout=0.05):
            return False
        try:
            if not self._on(robot, st) or not self._body_free(robot, st):
                return False
            robot.acting += 1                       # a tap on his head stops it, like the AI's gestures
            try:
                out = robot.request({'type': 'body', 'action': 'gesture', 'path': path}, timeout=20)
            finally:
                robot.acting -= 1
            robot.gesture_at = robot.eye_moved_at = time.time()
            return bool(out.get('ok'))
        finally:
            robot.body_lock.release()

    def _thing(self, robot, st, last_body):
        """One small thinking thing. Returns 'body', 'eye' or ''."""
        now = time.time()
        first = not last_body and not st.get('moved')
        st['moved'] = True
        if self._body_free(robot, st) and now - last_body >= BODY_GAP_S and (first or random.random() < 0.55):
            name = random.choice(('thinking', 'glance_up')) if first else random.choice(BODY_THINGS)
            if self._gesture(robot, st, name):
                logger.info(f"[JIBO] {robot.friendly}: thinking: {name}")
                return 'body'
        # between body moves: a thinking eye expression (not the bright one, 2.53.3) or now and then a blink
        if self._eye_free(robot):
            if random.random() < 0.7 and self._eye_think(robot, st):
                return 'eye'
            robot.request({'type': 'eye', 'action': 'blink'}, timeout=5)
            return 'eye'
        return ''

    def _run(self, robot, st):
        t0 = time.time()
        time.sleep(START_S)
        if not self._on(robot, st):
            return
        moves = 0
        try:
            if mode(robot) != 'off':
                self._breathe(robot, st)
            next_spark = time.time() + random.uniform(*FIRST_SPARK)
            next_move = t0 + FIRST_MOVE_S
            last_body = 0.0
            while self._on(robot, st):
                now = time.time()
                if st['recolor']:                              # thinking -> tool or back: the colour follows
                    st['recolor'] = False
                    self._breathe(robot, st)
                if now >= next_spark:                          # a spark of thought, then he breathes on
                    if st['what'] == 'thinking':
                        self._ring(robot, st, 'flicker', SPARK, period=0.08)
                        time.sleep(SPARK_S)
                        if not self._on(robot, st):
                            break
                        self._breathe(robot, st)
                    next_spark = time.time() + random.uniform(*SPARK_EVERY)
                if now >= next_move and now - t0 < MAX_S and mode(robot) == 'all':
                    did = self._thing(robot, st, last_body)
                    if did == 'body':
                        last_body = time.time()
                    moves += bool(did)
                    next_move = time.time() + random.uniform(*MOVE_EVERY)
                time.sleep(0.1)
        except Exception as e:                                 # he left, or the line broke
            logger.info(f"[JIBO] {robot.friendly}: thinking moves stopped: {e}")
        finally:
            if st['gen'] == robot.think_gen and st['alive']:   # ended by itself (not stopped): his ring goes dark
                st['alive'] = False
            logger.info(f"[JIBO] {robot.friendly}: thought for {time.time() - t0:.1f} s ({moves} thinking moves)")

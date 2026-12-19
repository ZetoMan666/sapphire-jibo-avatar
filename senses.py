"""Jibo notices: sounds, movement and faces around him (v2 step 12, 2026-12-11; v1 senses.py, ported and trimmed).

User 2026-12-11: "any noise, movement, new face detection should cause ACTION or NEW BEHAVIOR for evaluation as
well. Even a quick picture to see and evaluate the image to take further action."

From the skill (lib/presence.js, Jibo's own LPS awareness feed):
  {'type': 'stir', kind: motion|sound, value, bearing, rel (rad, left +, from where his face points), position}
  {'type': 'presence', faces, people, face: position|None}   (settled 1.2 s, and every 15 s)
What he does, only while nobody talks to him (no conversation, not speaking, no page test):
  1. TURNS to it at once with his own look-at (Body on): a clear movement or a loud sound, a new face.
  2. then, if nobody speaks to him first (REPORT_WAIT_S), takes a quick picture (Camera on) and the AI evaluates it
     (curious.start_now): a stir is murmured to himself in one short sentence, a new face gets a short greeting.
     The AI may look closer, look it up, or look elsewhere (*looks left*), or say nothing.
The setting has two choices (user 2026-12-15): 'off' ignores all; anything else ('track', or an older saved choice)
responds to all: turns, tracks, looks and thinks, whatever 'When on his own' is set to.
Tracking (user 2026-12-15): the skill (lib/follow.js, 2.13.0) tells where the person he
sees is, or what moves when nobody is in view, whenever that leaves the middle of his view; he turns to it each time.
v1 lessons kept: movement straight in front is usually the person sitting there (ignored); thresholds from v1's
live log (motion in front reads 1.00 while someone sits there; sounds 0.15-0.58); gaps so he is not jumpy.
"""
import logging
import math
import threading
import time

from . import regard

logger = logging.getLogger(__name__)

GLANCE_MIN = {'motion': 0.5, 'sound': 0.4}    # what makes him turn (v1, calibrated live 2026-12-10)
FRONT_DEG = 25                                # movement within this of where he looks: the person in front, ignored
REPORT_WAIT_S = 3.0                           # after turning: this long for someone to talk to him first
REPORT_GAP_S = 30                             # at most one look-and-think about a stir this often
FACE_GONE_S = 10                              # a face is new after nobody was seen this long
FACE_GAP_S = 120                              # at most one greeting this often
LOG_SOUND_MIN = 0.25                          # a sound this loud that did not turn him is logged (to tune GLANCE_MIN)
REACT_GAP_S = 2                               # at most one turn to a sound or movement outside his view this often
TALK_GAP_S, TALK_GAP_MAX_S = 60, 600            # at most one talk begun over a stir this often; twice as long each time nobody answers
WATCH_QUIET_S = 20                            # staying still: movement in front counts when it was quiet there this long
OWN_MOVE_S = 1.5                              # this long after he moved, 'movement' around him may be his own
OTHER_MOVE_S = 2.5                            # a look of his own (the AI's, your words') stands this long before tracking


def side_words(rel_rad):
    a = (math.degrees(float(rel_rad or 0)) + 180) % 360 - 180
    if abs(a) <= FRONT_DEG:
        return 'in front of you'
    if abs(a) >= 150:
        return 'behind you'
    side = 'left' if a > 0 else 'right'
    return f"to your {side}" if abs(a) < 110 else f"behind you to your {side}"


class Senses:
    def __init__(self, hub):
        self.hub = hub

    def _free(self, robot):
        """Nobody is talking to him and nothing else has him."""
        t = self.hub.test
        talk = getattr(robot, 'talk', None)
        cur = getattr(self.hub, 'curious', None)
        return not ((t and t.get('key') == robot.key) or robot.speaking() or (talk is not None and talk.state != 'idle')
                    or robot.curious_turn or robot.idling or (cur is not None and cur.busy))

    def _busy_why(self, robot):
        talk = getattr(robot, 'talk', None)
        cur = getattr(self.hub, 'curious', None)
        return ('he speaks' if robot.speaking() else f'a conversation ({talk.state})' if talk is not None and talk.state != 'idle'
                else 'his own thought' if robot.curious_turn or (cur is not None and cur.busy)
                else 'an idle animation' if robot.idling else 'busy')

    def _skipped(self, robot, text):
        """Why a clear stir did not turn him (at most every 10 s in the log)."""
        now = time.time()
        if now - getattr(robot, 'stir_skip_at', 0) >= 10:
            robot.stir_skip_at = now
            logger.info(f"[JIBO] {robot.friendly}: did not turn to {text}")

    def _mode(self, robot):
        """(responds to sounds, movement and faces; Body on)"""
        o = robot.options or {}
        return o.get('notices') != 'off', o.get('body_enabled') is not False

    # ---- tracking
    def follow_sync(self, robot):
        responds, body = self._mode(robot)
        talk = getattr(robot, 'talk', None)
        on = body and responds and not robot.asleep and (not robot.stays_still() or bool(talk and talk.engaged))   # in a conversation he looks at you
        if 'follow' not in robot.has:
            if on and robot.follow_on is not False:
                logger.warning(f"[JIBO] {robot.friendly}: tracking needs the Sapphire Avatar skill 2.13.0 (he has {robot.version})")
                robot.follow_on = False
            return
        if robot.follow_on is on:
            return
        out = robot.request({'type': 'follow', 'on': on}, timeout=5)
        if out.get('ok'):
            robot.follow_on = on
            logger.info(f"[JIBO] {robot.friendly}: tracking {'on' if on else 'off'}")
        else:
            logger.warning(f"[JIBO] {robot.friendly}: tracking {'on' if on else 'off'} failed: {out.get('error')}")

    def _may_follow(self, robot, kind=None):
        """Not while he thinks or murmurs about what he sees (his picture would not match his words, 2026-12-16). In a
        conversation: only the face, while he listens, and not away from a look somebody asked for (lively.py)."""
        t = self.hub.test
        talk = getattr(robot, 'talk', None)
        cur = getattr(self.hub, 'curious', None)
        if (t and t.get('key') == robot.key) or robot.handled() or robot.holds_look() or robot.idling:
            return False
        if talk is not None and (talk.state != 'idle' or talk.engaged):
            from . import lively
            if kind != 'face' or talk.state != 'capture' or robot.speaking() or robot.searching() or lively.keeps_look(robot):
                return False
        if not robot.curious_turn and (robot.speaking() or (cur is not None and cur.busy)):
            return False
        return robot.moved_at <= robot.followed_at or time.time() - robot.moved_at > OTHER_MOVE_S

    def on_follow(self, robot, msg):
        responds, body = self._mode(robot)
        talk = getattr(robot, 'talk', None)
        still = robot.stays_still() and not (talk and talk.engaged)
        if msg.get('kind') == 'face':
            regard.saw(robot, msg.get('position'), 'tracking')
            if msg.get('position'):
                robot.face_seen = (msg['position'], time.time())     # where the face is now (motion.py search, hone)
        if robot.asleep or not responds or not body or still or robot.following or not msg.get('position') or not self._may_follow(robot, msg.get('kind')):
            return
        robot.following = True

        def go():
            try:
                out = self.hub.motion.look_at(robot, msg['position'], wait=0.1)
                if out.get('ok'):
                    robot.looked, robot.followed_at = None, time.time()
                logger.info(f"[JIBO] {robot.friendly}: tracks a {msg.get('kind')} {side_words(msg.get('rel'))}: "
                            + (str(robot.pose) if out.get('ok') else str(out.get('error'))))
            except Exception as e:
                logger.info(f"[JIBO] {robot.friendly}: tracking: {e}")
            finally:
                robot.following = False
        threading.Thread(target=go, daemon=True, name='jibo-follow').start()

    # ---- a sound or a movement
    def on_stir(self, robot, msg):
        kind = msg.get('kind')
        if kind not in GLANCE_MIN:
            return
        value = float(msg.get('value') or 0)
        where = side_words(msg.get('rel'))
        if kind == 'sound':
            from . import motion
            motion.heard_sound(robot, msg)              # a face search turns to the voice first (motion.voice_dir)
        logger.debug(f"[JIBO] {robot.friendly}: stir {kind} {value:.2f} {where}")
        sleep = getattr(self.hub, 'sleep', None)
        if sleep is not None and value >= GLANCE_MIN[kind]:
            slept = robot.asleep
            sleep.activity(robot, 'movement' if kind == 'motion' else 'sound', msg.get('position'))
            if slept:
                return                                  # he wakes up and greets (sleep.py)
        responds, body = self._mode(robot)
        if robot.keeping:
            return                                      # he was told to keep looking at something
        now = time.time()
        still = robot.stays_still()                     # he keeps watch: says what he notices, does not turn
        ahead = kind == 'motion' and where == 'in front of you' and value >= GLANCE_MIN[kind]
        begins = ahead and now - robot.front_motion_at > WATCH_QUIET_S
        if ahead:
            robot.front_motion_at = now
        if responds and kind == 'sound' and LOG_SOUND_MIN <= value < GLANCE_MIN[kind] and where != 'in front of you':
            self._skipped(robot, f"a sound {where} ({value:.2f}): under {GLANCE_MIN[kind]}")    # how loud is loud enough here
        if not responds or value < GLANCE_MIN[kind] or now - robot.react_at < REACT_GAP_S:
            return
        if kind == 'motion' and (robot.following or now - max(robot.moved_at, robot.body_at) < OWN_MOVE_S or robot.body_lock.locked()):
            return                                      # his own turning or gesture, seen as movement
        if ahead and not (still and begins):
            return                                      # usually the person sitting there
        talk = getattr(robot, 'talk', None)
        if kind == 'sound' and not still and body and msg.get('position') and talk is not None and talk.open \
                and talk.state == 'capture' and where != 'in front of you' and not robot.handled():
            robot.react_at = now                        # somebody talks to him without the wake word: he turns to the voice
            threading.Thread(target=self.hub.motion.look_at, args=(robot, msg['position'], 0.1), daemon=True, name='jibo-to-voice').start()
            return
        what = 'movement' if kind == 'motion' else 'sound'
        t = self.hub.test
        if robot.handled() or (t and t.get('key') == robot.key):    # a hand on his head: it moves and it sounds (touch.py)
            return
        if not self._free(robot):
            # user 2026-12-18: "movement should always be acted upon, speaking or not", and a sound when he is busy with
            # his own thoughts. He turns to it; only the look-and-think waits until he is free. Not his own voice.
            busy = self._busy_why(robot)
            if kind == 'sound' and robot.speaking():
                self._skipped(robot, f"a sound {where} ({value:.2f}) while he speaks: may be his own voice")
                return
            if kind == 'sound' and where == 'in front of you':
                return                                  # what he faces already: in a conversation, the person talking
            if still or not body or not msg.get('position') or robot.searching() or self.hub.seeking(robot):
                self._skipped(robot, f"a {what} {where} ({value:.2f}) while {busy}: "
                              + ('he keeps watch' if still else 'Body off' if not body else 'he is looking for something'))
                return
            robot.react_at = now
            logger.info(f"[JIBO] {robot.friendly}: turns to a {what} {where} ({value:.2f}) while {busy}")
            threading.Thread(target=self.hub.motion.look_at, args=(robot, msg['position'], 0.5), daemon=True, name='jibo-to-stir').start()
            return
        robot.react_at = now
        logger.info(f"[JIBO] {robot.friendly}: noticed a {what} {where} ({value:.2f})")
        self._react(robot, 'stir', what, where, msg.get('position') if body and not still else None,
                    report=now - robot.report_at > REPORT_GAP_S)

    # ---- who is in front of him
    def on_presence(self, robot, msg):
        now = time.time()
        faces = int(msg.get('faces') or 0)
        before = robot.presence or {}
        robot.presence = {'faces': faces, 'people': list(msg.get('people') or []), 'at': now,
                          'face': msg.get('face') if faces else None}
        if faces:
            regard.saw(robot, msg.get('face'), 'presence')
            gone_for = now - (robot.face_seen_at or 0)
            robot.face_seen_at = now
            sleep = getattr(self.hub, 'sleep', None)
            if sleep is not None:
                slept = robot.asleep
                sleep.activity(robot, 'a face', msg.get('face'))
                if slept:
                    return
            if before.get('faces') or gone_for < FACE_GONE_S:
                return                                  # the same people still there
            responds, body = self._mode(robot)
            if not responds or robot.keeping or now - robot.greet_at < FACE_GAP_S or not self._free(robot):
                return
            robot.greet_at = robot.react_at = now
            logger.info(f"[JIBO] {robot.friendly}: a face came into view")
            self._react(robot, 'face', 'face', 'in front of you', msg.get('face') if body and not robot.stays_still() else None,
                        report=True)

    def _talk(self, robot, kind, what, where):
        """He stops being on his own: looks at what it is, says something to the person and listens, no wake word (user
        2026-12-16). Not when he keeps watch, cannot listen, or nobody answered a short while ago: then he murmurs."""
        o, talk, opener = robot.options or {}, robot.talk, getattr(self.hub, 'opener', None)
        if robot.stays_still() or o.get('ears_enabled') is False or o.get('voice_enabled') is False or opener is None or opener.busy:
            return False
        now = time.time()
        if talk.turns != robot.stir_turns:                  # you talked with him since
            robot.stir_turns, robot.stir_talks = talk.turns, 0
        gap = min(TALK_GAP_MAX_S, TALK_GAP_S * 2 ** max(0, robot.stir_talks - 1)) if robot.stir_talks else 0
        if kind != 'face' and now - robot.stir_at < gap:
            return False
        robot.stir_at, robot.stir_talks = now, robot.stir_talks + 1
        from . import look, opener as op
        opener.busy = True
        try:
            images = look.pictures(self.hub, robot) if o.get('camera_enabled') is not False else None
        except Exception:
            images = None
        seen = op.SEEN if images else ''
        text = op.FACE.format(seen=seen) if kind == 'face' else op.STIR.format(what=what, where=where, seen=seen)
        opener.open(robot, 'alone', touch=(text, op.NOTICED, lambda: None), reason=f'noticed a {what}', images=images)
        return True

    def _react(self, robot, kind, what, where, position, report):
        def go():
            if position:
                out = self.hub.motion.look_at(robot, position, wait=3)
                if out.get('ok'):
                    robot.looked = None
                    if kind != 'face' and report:
                        regard.leaves(robot, stir=True)
                else:
                    logger.info(f"[JIBO] {robot.friendly}: could not turn to it: {out.get('error')}")
            if not report:
                return
            time.sleep(REPORT_WAIT_S)                   # someone may talk to him first
            if not self._free(robot):
                return
            robot.report_at = time.time()
            if self._talk(robot, kind, what, where):
                return
            cur = getattr(self.hub, 'curious', None)
            if cur is not None:
                cur.start_now(robot, kind, what, where)
        threading.Thread(target=go, daemon=True, name='jibo-react').start()

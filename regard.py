"""He looks back at you, like a person does (user 2026-12-16: "After the robot speaks and after a small random amount of
time passes or if I speak again the robot should look at me again ... except if I told the robot to look at that and keep
looking until I tell you to look at something or me again").

  robot.you     where the person's face was last seen (a point around him: it stays right when he turns)
  robot.away    he looks at something else in a conversation: {'back', 'after', 'at', 'stir'}. lively.py calls due()
                while he listens: back after a few seconds, or at once when you speak
  robot.keeping "keep looking at that": nothing moves him from it, also after the conversation, until your words do
  robot.left    the look he came back from: "what else is there?" and "a bit more" go on from that one
On his own (curious.py): after a thought about something he looks back at you, if he saw you lately.
"""
import logging
import math
import random
import re
import threading
import time

from . import sight

logger = logging.getLogger('plugins.jibo')

BACK_S = (2.0, 5.0)             # he has said it: this long until he looks back
IDLE_BACK_S = (1.5, 4.0)        # the same after a thought of his own
YOU_S = 600                     # where you were is worth a look this long
AGAIN_GAP_S = 1.2               # a look sent sooner after another one was answered at once and not done (log 2026-12-18 07:48:06)
LEFT_S = 60                     # "what else is there" means the look he just left
NEAR_DEG = 12
NEAR_YAW = 4                    # beside you by more than this is not looking at you (user 2026-12-16)
REST_Z = 0.35                   # motion.py

_KEEP = re.compile(r"\bkeep (?:on )?(?:looking|watching|staring|facing|your eyes?)\b(?! (?:up|down|left|right|around|further|to the))|\bkeep an eye\b|\bstay (?:there|like that|put|on (?:it|that))\b"
                   r"|\b(?:don['\u2019]?t|do not) (?:look away|look back|stop (?:looking|watching))\b|\bhold (?:that|it there|your look)\b"
                   r"|\b(?:look|looking|watch|watching|there)\b.{0,30}\buntil i (?:tell|say|ask|talk)\b"
                   # "go back looking at that top monitor" (log 2026-12-18 07:47: he looked back at the user when spoken to)
                   r"|\b(?:go|turn|come) back (?:to )?(?:looking|look|staring|watching) at\b(?!\s+me\b)"
                   r"|\bstay (?:looking|watching|staring) at\b(?!\s+me\b)", re.I)
# "turn and look behind you", "turn around": his whole body turned on purpose, so he stays there (user 2026-12-18); a plain
# "look behind you" / "look at that" still looks, tells and looks back at the person
_TURN_STAYS = re.compile(r"\bturn\w*\b.{0,25}?\b(?:around|behind (?:you|yourself|me)|the other way)\b", re.I)
_AT_ME = re.compile(r"\b(?:at|to|toward|towards|face) me\b", re.I)
# "ok good", "thanks", "that's enough", "come back": he may turn freely again, and looks back at the person
_DONE = re.compile(r"^\W*(?:(?:ok(?:ay)?|yes|yeah|alright|all right)\W+)?(?:good|great|perfect|nice|thanks?|thank you|"
                   r"that['\u2019]?s (?:good|enough|it|fine|great)|(?:you can )?(?:come|turn|look) back|at ease)\b", re.I)
_COME_BACK = re.compile(r"\b(?:come|turn|look) back\b(?!\s+(?:at|to|toward|towards)\s+(?:the|that|it|those|this)\b)", re.I)
_SEARCHES = re.compile(r"\b(?:looking|watching) (?:around )?for\b|\b(?:until|till|til) you (?:see|find|spot)\b", re.I)
_KEEP_ME = re.compile(r"\bkeep (?:on )?(?:looking|watching|staring|facing)\s+(?:at\s+)?me\b|\bkeep your eyes? on me\b", re.I)
_NEW = re.compile(r"\b(?:look(?! like)|turn|face|search|find|come back|stop (?:looking|watching)|(?:can|may) (?:move|relax))\b", re.I)
_THERE = re.compile(r"\b(?:there|it|its|it['\u2019]s|those|them|they|else|again)\b", re.I)
_ASKS = re.compile(r"\b(?:what(?:['\u2019]?s)?|who(?:['\u2019]?s)?|how many|is there|are there|see|look|check|colou?r|which)\b", re.I)
_SHOW = re.compile(r"\bshow me\b|\bwhat (?:do|did) you see\b", re.I)
_FOR_ME = re.compile(r"\b(?:for|to|tell|show|give) me\b|\b(?:can|could|may) i\b|\bi (?:know|mean|meant|think|said|asked|want|see)\b", re.I)     # not about you
_HERE = re.compile(r"\b(?:me|my|this|here|i)\b", re.I)


def point(pose):
    """The way he faces (degrees) as a point to look at."""
    a, up = math.radians(pose.get('yaw') or 0), math.atan(REST_Z) + math.radians(pose.get('pitch') or 0)
    return {'x': round(math.cos(a), 4), 'y': round(math.sin(a), 4), 'z': round(math.tan(up), 4)}


def _yaw(p):
    return math.degrees(math.atan2(float(p.get('y') or 0), float(p.get('x') or 0)))


VIEW_HALF_DEG = 50             # his camera sees about this far either side of where he faces


def saw(robot, position, source='face'):
    """A face was seen. While he looks at something for you, another face there is not you. A face from his awareness
    feed ('presence') that is out of his view is not you either (2.58.1): at 16:55:41 on 2026-12-18 it named a face at
    97 deg while he faced -28 (125 deg off, behind his shoulder); every 'looks back at you' then went there and he no
    longer faced the person (also 08:19:23, 96 deg). Tracking only reports what his camera sees, so it is kept."""
    if position and source == 'presence' and robot.pose and robot.pose.get('yaw') is not None:
        off = abs((_yaw(position) - float(robot.pose.get('yaw') or 0) + 180) % 360 - 180)
        if off > VIEW_HALF_DEG:
            if time.time() - getattr(robot, 'out_of_view_said', 0) > 30:
                robot.out_of_view_said = time.time()
                logger.info(f"[JIBO] {robot.friendly}: a face at {_yaw(position):.0f} deg is out of his view (he faces "
                            f"{robot.pose.get('yaw')}): not taken as you")
            return
    if position and not robot.away and not robot.keeping:
        was = you(robot)
        if was is None or abs((_yaw(position) - _yaw(was) + 180) % 360 - 180) > 30:
            # where 'the person' is jumped (log 2026-12-18 08:19:23 / 08:20:44: back "to you" at 96 deg, 20 down)
            up = math.degrees(math.atan2(float(position.get('z') or 0), math.hypot(float(position.get('x') or 0), float(position.get('y') or 0))))
            logger.info(f"[JIBO] {robot.friendly}: the person is now at {_yaw(position):.0f} deg ({up:.0f} up), seen by {source}"
                        + (f"; was {_yaw(was):.0f} deg" if was else '') + f"; he faces {robot.pose}")
        robot.you = (dict(position), time.time())


def you(robot):
    return robot.you[0] if robot.you and time.time() - robot.you[1] < YOU_S else None


def leaves(robot, stir=False):
    """He is about to look at something else (motion.py, senses.py). Only in a conversation, or about to begin one."""
    if robot.away:
        robot.away['at'] = time.time()
        return
    if stir and not you(robot):
        return
    robot.away = {'back': you(robot) or point(robot.pose), 'after': random.uniform(*BACK_S), 'at': time.time(), 'stir': stir}


def words(robot, heard, cmd):
    """Your words, before they move him: "keep looking" holds his look, any new look ends that."""
    w = str(heard or '')
    if _KEEP_ME.search(w):
        robot.keeping = False
    elif (_KEEP.search(w) or cmd and cmd[0] == 'turn' and _TURN_STAYS.search(w) and not _AT_ME.search(w)) \
            and not _SEARCHES.search(w):                 # "keep looking for the dog" is a search (look.py)
        if not robot.keeping:
            logger.info(f"[JIBO] {robot.friendly}: keeps looking there until told otherwise")
            # where the person is now: what he sees while he stays there is not them (log 2026-12-18 08:19:23: back to a
            # 'face' at 96 deg, 20 down, behind him, instead of to the person at -30)
            robot.keep_you = you(robot)
        robot.keeping = True
        if not cmd or cmd[0] == 'stop':                  # he had looked back at you already: there again
            again(robot)
    elif robot.keeping and (cmd and cmd[0] != 'again' or not cmd and (_NEW.search(w) or _DONE.search(w))):
        robot.keeping = False
        logger.info(f"[JIBO] {robot.friendly}: no longer keeps that look")
        p, robot.keep_you = getattr(robot, 'keep_you', None) or you(robot), None
        if not cmd and p:
            come_back(robot, p, 'you let him go')
    elif not cmd and _COME_BACK.search(w) and you(robot):
        come_back(robot, you(robot), 'you asked him back')     # "you can come back": to the person, not home


def come_back(robot, p, why):
    """Back to the person at once; the AI's own home/look for the same words is then skipped (motion.already)."""
    robot.you, robot.away = (dict(p), time.time()), None
    robot.words_moved_at, robot.words_cmd = time.time(), ('look', 'you')
    back(robot, p, why, asked=True)


def again(robot):
    """To the look he just came back from, if there is one. True when he turned."""
    left, robot.left = robot.left, None
    if not left or time.time() - left[1] > LEFT_S:
        return False
    t = getattr(robot, 'backing', None)
    if t is not None and t.is_alive() and t is not threading.current_thread():
        t.join(timeout=5)                                # his look back at you first ends: never two looks at once
    gap = AGAIN_GAP_S - (time.time() - robot.body_at)
    if gap > 0:
        time.sleep(gap)
    back = you(robot) or point(robot.pose)
    turn = abs(((left[0].get('yaw') or 0) - (robot.pose.get('yaw') or 0) + 180) % 360 - 180)
    t0 = time.time()
    out = robot.hub.motion.look_at(robot, point(left[0]), wait=3)
    took = time.time() - t0
    if out.get('ok') and turn > 30 and took < turn / 150.0:
        # answered faster than he can turn: the robot did not do it. Once more, a hair off the same spot (the skill skips a
        # look at the very point it was last sent)
        logger.info(f"[JIBO] {robot.friendly}: the look back there ({turn:.0f} deg) was answered in {took:.2f} s: once more")
        time.sleep(AGAIN_GAP_S)
        nudge = dict(left[0], yaw=(left[0].get('yaw') or 0) + 1)
        out = robot.hub.motion.look_at(robot, point(nudge), wait=3)
    if out.get('ok'):
        robot.body_at = max(robot.body_at, time.time())  # his picture waits until he is steady after this look
    if out.get('ok'):
        robot.away = {'back': back, 'after': random.uniform(*BACK_S), 'at': time.time(), 'stir': False}
        logger.info(f"[JIBO] {robot.friendly}: looks there again: {robot.pose}")
    return bool(out.get('ok'))


def means_there(robot, heard):
    """"what else is there", "what colour is it", just after he looked back: about what he looked at, not about you."""
    w = str(heard or '')
    if robot.left and time.time() - robot.left[1] < 15 and _SHOW.search(w):
        return True                                      # "show me what you see", right after he turned back (log 10:25)
    # "take a closer look at that poster": he had just looked back at you, so the close picture was of you (log 11:47:40)
    if robot.left and time.time() - robot.left[1] < LEFT_S and sight.asks(w) and not _HERE.search(_FOR_ME.sub(' ', w)):
        return True
    return bool(robot.left and time.time() - robot.left[1] < LEFT_S and _THERE.search(w) and _ASKS.search(w)) and not _HERE.search(w)


def due(robot, now):
    """lively.py, while he listens: look back now? True = he does."""
    a, talk = robot.away, robot.talk
    if not a or robot.keeping or robot.searching() or robot.following or robot.handled():
        return False
    if not (talk.speech_seen or now - talk.t0 >= a['after']):
        return False
    robot.away = None
    p = robot.presence or {}
    if a['stir'] and p.get('faces') and p.get('at', 0) > a['at']:
        return False                                     # the noise was a person: he talks with that one
    back(robot, a['back'], 'you speak' if talk.speech_seen else 'he has said it')
    return True


def back(robot, position, why, asked=False):
    """Turn to the person, on its own thread."""
    if robot.body_on is False or (robot.options or {}).get('body_enabled') is False:
        return
    was = dict(robot.pose)
    robot.left = (was, time.time())                      # at once: your words may already ask him to go on from there

    def go():
        if abs((_yaw(position) - (was.get('yaw') or 0) + 180) % 360 - 180) < NEAR_YAW and abs(was.get('pitch') or 0) < NEAR_DEG:
            if not asked:                                # your words did it: the AI's home for them stays skipped
                robot.words_moved_at = robot.ai_moved_at = 0.0
            robot.left = None                            # he was looking at you all along
            return
        out = robot.hub.motion.look_at(robot, position, wait=3)
        if out.get('ok'):
            if not asked:
                robot.words_moved_at = robot.ai_moved_at = 0.0    # the look you asked for is over: he follows your face again
            robot.looked = None
            robot.hub.motion.did(robot, 'looked back at the person')
        logger.info(f"[JIBO] {robot.friendly}: looks back at you ({why})"
                    + (f": {robot.pose}" if out.get('ok') else f" not done: {out.get('error')}"))
    robot.backing = threading.Thread(target=go, daemon=True, name='jibo-look-back')
    robot.backing.start()


VOICE_NOW_S = 4.0               # a voice direction this fresh is the words just heard


def spoken_to(robot, wake=False):
    """Words reached him while he was on his own, maybe looking elsewhere (wake: the wake word). With no face seen yet
    (just after a reload) he turns to where the voice came from: live 2026-12-18 10:05 he answered "Hey Sapphire"
    facing away, at 161 deg."""
    if robot.keeping or robot.stays_still() or robot.asleep:
        return
    p = you(robot)
    if p:
        back(robot, p, 'the wake word' if wake else 'you speak')
        return
    from . import motion
    v = motion.voice_dir(robot)
    hub = getattr(robot, 'hub', None)
    if wake and hub and not robot.searching():
        # the wake word and no face known: the search turns to the voice first and hones in on your face (user
        # 2026-12-18: "the voice location should hone in fast"); with no voice either it turns step by step
        side = motion.toward_front(robot)
        logger.info(f"[JIBO] {robot.friendly}: the wake word, no face seen yet: "
                    + (f"to your voice at {v[0]:.0f} deg, then onto your face" if v and v[2] <= VOICE_NOW_S
                       else f"no voice direction either: turns {side} step by step to find you"))
        hub.motion.start(robot, ('search', side), 'the wake word, nobody seen yet')
        return
    if not v or v[2] > VOICE_NOW_S:
        logger.info(f"[JIBO] {robot.friendly}: spoken to, but no face seen and no voice direction: he stays")
        return
    a = math.radians(v[0])
    back(robot, {'x': round(math.cos(a), 4), 'y': round(math.sin(a), 4), 'z': REST_Z},
         f"{'the wake word' if wake else 'you speak'}, no face seen yet: to your voice at {v[0]:.0f} deg (loudness {v[1]:.2f})")


def after_thought(robot, quiet):
    """He has murmured about something: in a moment he looks back at you. quiet() = still nothing else going on."""
    if not you(robot) or robot.keeping or robot.stays_still():
        return 0.0
    wait = random.uniform(*IDLE_BACK_S)

    def go():
        time.sleep(wait)
        p = you(robot)
        if not p or robot.keeping or robot.asleep or not robot.alive or robot.handled() or not quiet():
            return
        back(robot, p, 'after a thought')
        time.sleep(6)
        seen = robot.presence or {}
        if quiet() and not seen.get('faces') and robot.you and robot.you[0] == p:
            robot.you = None                             # nobody there any more: not back to an empty chair each time
            logger.info(f"[JIBO] {robot.friendly}: nobody there any more")
    threading.Thread(target=go, daemon=True, name='jibo-glance-back').start()
    return wait

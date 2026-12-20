"""Jibo on his own: a curious little robot (v2 step 11, 2026-12-11; v1's muse.py, ported).

User 2026-12-11: "after a conversation or [when] it goes to idle mode it gets bored and should now be looking around
until spoken to. When looking around, the AI should want to SEE and TURN and LOOK to find things through its EYE
(Camera) ... Its thoughts can and should 'BE Spoken' very softly to himself. The AI can now grab an image and
evaluate it using its own knowledge or web. Then it may comment on it."

Now and then, while nobody talks to him (no conversation, not speaking, no turn running, no page test):
  1. he LOOKS somewhere: where the AI last wanted to look (its *looks left* etc., kept by the hub), else somewhere
     new. Only his own built-in look-at (body.look: left / right / up / down / center), and only with Body on.
  2. he SEES: one picture from his left camera (Camera on), for that turn only, never kept in the chat.
  3. the AI THINKS: one turn in Jibo's chat (core cadence.run_turn), spoken very softly (MURMUR) as he talks to
     himself. It may use its tools (web) to find out what something is. Nothing worth saying = an empty answer,
     which leaves no trace in the chat. Its *looks ...* direction is where the NEXT thought looks.
From the picture until he has said it he holds that look (Robot.holds_look, user 2026-12-16: "the robot reports the wrong
image they are looking at"): no home, gesture, tracking or new look in between, only his eye and ring.
The wake word still works while he murmurs: his murmur stops and the conversation starts (ears.py, hush()).
"""
import base64
import logging
import random
import threading
import time

from . import fresh, privacy, regard

logger = logging.getLogger(__name__)

EVERY = {'always': (3, 8), 'often': (60, 150), 'sometimes': (150, 360)}    # seconds between thoughts (random in the range)
ALWAYS_IDLE_S = 15              # 'always' (user 2026-12-15): quiet this long after a conversation; his own murmurs do not count,
                                # and the few seconds run from the END of a thought
IDLE_S = 45                     # quiet this long after a conversation or a reply before he gets curious
MURMUR = 0.3                    # his voice when he talks to himself (of his normal loudness)
LOOKS = ['left', 'right', 'up', 'left', 'right', 'down', 'center']

THOUGHT = (
    "(Nobody is talking to you right now. You are on your own in Jibo's body, a curious little robot looking "
    "around the room{seen}. Think aloud to yourself, very softly, in one or two short sentences, the way a curious "
    "person murmurs to themselves; it is not said to anyone. If you see something and wonder what it is, you may "
    "look it up with your tools first, then think about it. If you want to look somewhere else, add one action: "
    "*looks left*, *looks right*, *looks up* or *looks down* (you will see there next time). If nothing catches "
    "your interest, answer with nothing at all.)"
)
SEEN = ", and this picture is what your eye (camera) sees right now"
# senses.py: something stirred and he turned to it (v2 step 12). Lean on purpose (v1: every extra hint was overused).
STIR = (
    "(Nobody is talking to you. A {what} {where} caught your attention and you turned to it{seen}. Say to yourself, "
    "softly, in ONE short sentence what it is, like a person noticing something (\"Oh, it's just the cat.\"). If it "
    "is worth a closer look you may look it up, or add *looks left*, *looks right*, *looks up* or *looks down*. "
    "If there is nothing there, answer with nothing at all.)"
)
# he stays still and keeps watch (user 2026-12-15): he did not turn, so the picture is his spot, not the sound
WATCH = (
    "(Nobody is talking to you. You are keeping watch, holding still and facing your spot. You noticed a {what} {where}"
    "{seen}. Say softly in ONE short sentence what you notice. Only tell what the picture really shows; you cannot see "
    "what is beside or behind you. If there is nothing to tell, answer with nothing at all.)"
)
FACE = (
    "(Nobody is talking to you. Someone just came into view and you turned to them{seen}. Greet them in ONE short "
    "sentence, by name if you know them. If nobody is there after all, answer with nothing at all.)"
)


class Curious:
    def __init__(self, hub):
        self.hub = hub
        self.alive = True
        self.busy = False
        self.next_at = {}               # robot key -> when the next thought is due
        threading.Thread(target=self._loop, daemon=True, name='jibo-curious').start()

    def stop(self):
        self.alive = False

    def _loop(self):
        while self.alive and self.hub.alive:
            time.sleep(1)
            if self.busy:
                continue
            for robot in [r for r in list(self.hub.robots.values()) if r.alive and r.device_id]:
                try:
                    if self._due(robot):
                        self.busy = True
                        threading.Thread(target=self._think, args=(robot,), daemon=True, name='jibo-think').start()
                        break
                except Exception as e:
                    logger.debug(f"[JIBO] curious: {e}")

    def _due(self, robot):
        o = robot.options or {}
        often = str(o.get('curious') or 'sometimes')
        now = time.time()
        if often not in EVERY or o.get('voice_enabled') is False:
            self.next_at.pop(robot.key, None)
            return False
        t = self.hub.test
        talk = getattr(robot, 'talk', None)
        always = often == 'always'
        own = always and robot.speaking_until <= robot.mused_until       # the last thing he said was to himself
        quiet_since = getattr(robot, 'last_active', 0) if own else max(robot.speaking_until, getattr(robot, 'last_active', 0))
        if (t and t.get('key') == robot.key) or (robot.speaking() and not own) or (talk is not None and talk.state != 'idle'):
            robot.last_active, robot.curious_since = now, 0.0     # busy: he gets bored again only once left alone
            self.next_at.pop(robot.key, None)
            return False
        if robot.asleep:
            self.next_at.pop(robot.key, None)
            return False
        if robot.idling or robot.want_idle:
            return False                                          # one of his idle animations plays (idles.py)
        if robot.handled() or (robot.felt and now - robot.felt['at'] < 5):
            return False                                          # a hand on his head: touch.py answers that
        if now < robot.curious_now:                               # a new choice was just saved: begin with it
            robot.curious_now, robot.curious_since = 0.0, robot.curious_since or now
            self.next_at[robot.key] = now + random.uniform(*EVERY[often])
            return True
        if own and robot.speaking():
            return False                                          # still murmuring
        if now - quiet_since < (ALWAYS_IDLE_S if always else IDLE_S):
            self.next_at.pop(robot.key, None)
            return False
        try:
            from core.devices import voice
            if voice.answering(robot.device_id):
                return False
        except Exception:
            pass
        due = self.next_at.get(robot.key)
        if due is None:
            lo, hi = EVERY[often]
            self.next_at[robot.key] = now + (random.uniform(10, 30) if not robot.curious_since and not always
                                             else random.uniform(lo, hi))
            robot.curious_since = robot.curious_since or now
            return False
        if now < due:
            return False
        self.next_at[robot.key] = now + random.uniform(*EVERY[often])
        return True

    def start_now(self, robot, kind, what='', where=''):
        """A thought started by his senses (he just turned to a sound, a movement or a face), not by the clock."""
        if self.busy:
            return False
        self.busy = True
        lo, hi = EVERY.get(str((robot.options or {}).get('curious') or 'sometimes'), (150, 360))
        self.next_at[robot.key] = time.time() + random.uniform(lo, hi)     # no idle thought right after it
        threading.Thread(target=self._think, args=(robot, kind, what, where), daemon=True, name='jibo-notice').start()
        return True

    def _think(self, robot, kind='idle', what='', where=''):
        o, nothing_new = robot.options or {}, False
        try:
            if not robot.device_id:
                return                              # just joined, or the device was taken away
            looked = ''
            if kind == 'idle' and o.get('body_enabled') is not False and not robot.keeping:
                tilted = abs(int((robot.pose or {}).get('pitch') or 0)) >= 10
                where = robot.want_look or ('center' if tilted and robot.looked not in ('up', 'down') else    # not at the floor for long
                                            random.choice([d for d in LOOKS if d != robot.looked]))
                robot.want_look = None
                where = self.hub.motion.idle_look(robot, where)      # waits its turn, stays near where he was left
                if where:
                    looked, robot.looked = where, where
                    time.sleep(1.0)                 # let him settle before the picture
            images = []
            robot.holding = kind != 'face'              # what he sees now is what he talks about; a greeting is to you
            if o.get('camera_enabled') is not False:
                jpeg = self._picture(robot)
                if jpeg and fresh.same(robot, jpeg) and kind == 'idle':
                    nothing_new = True
                    logger.info(f"[JIBO] {robot.friendly}: curious, looked {looked or 'on'}: nothing new there")
                    return
                if jpeg:
                    images = [{'type': 'image', 'data': base64.b64encode(jpeg).decode('ascii'),
                               'media_type': 'image/jpeg'}]
            if not images and not looked and kind == 'idle':
                return
            if robot.talk.state != 'idle' or robot.speaking():
                return                              # spoken to meanwhile
            seen = SEEN if images else ''
            still = robot.stays_still()
            if kind == 'stir':
                text = (WATCH if still else STIR).format(what=what or 'movement', where=where or 'nearby', seen=seen)
            elif kind == 'face':
                text = (FACE.replace(' and you turned to them', '') if still else FACE).format(seen=seen)
            else:
                text = THOUGHT.format(seen=seen) + fresh.hint(robot)
            said = self._turn(robot, text, images, soft=kind != 'face')        # a greeting is said out loud
            logger.info(f"[JIBO] {robot.friendly}: " + ({'stir': f'noticed a {what} {where}', 'face': 'a face'}.get(kind)
                                                       or 'curious') + (f", looked {looked}" if looked else '')
                        + (' with a picture' if images else '')
                        + (f": {privacy.words(said, robot, 100)}" if said else ': kept it to himself'))
        except Exception as e:
            logger.info(f"[JIBO] {robot.friendly}: curious thought failed: {e}")
        finally:
            robot.murmur = robot.hush = False
            robot.mused_until = max(time.time(), robot.speaking_until)
            if robot.holding:
                robot.holding, robot.hold_until = False, robot.mused_until
            wait = 0.0
            if robot.talk.state == 'idle':
                robot.away = None
                if kind != 'face' and not robot.hush:
                    n = robot.mused_until
                    wait = regard.after_thought(robot, lambda: not self.busy and robot.talk.state == 'idle' and robot.mused_until == n
                                                and self.hub.test is None)
            if str(o.get('curious') or '') == 'always':
                self.next_at[robot.key] = robot.mused_until + random.uniform(*EVERY['always']) + (wait + 2 if wait else 0) \
                    + (random.uniform(6, 15) if nothing_new else 0)      # not turning about all the time
            self.busy = False

    def _picture(self, robot):
        return self.hub.picture(robot)

    def _turn(self, robot, text, images, soft=True):
        """One unprompted turn in Jibo's chat, murmured on Jibo. Her text ('' = nothing said)."""
        from core import cadence
        from core.devices import voice
        from core.chat.chat import ChatBusy
        if not robot.device_id:                     # the plugin was reloaded while he took the picture
            return ''
        chat, settings, why = voice.chat_for(robot.options or {}, robot.device_id)
        if settings is None:
            logger.info("[JIBO] curious: his chat cannot be opened now")
            return ''
        sp = voice.Speech(robot.device_id)
        robot.murmur, robot.curious_turn = soft, True

        def on_event(ev):
            if ev.get('type') == 'tts_chunk' and not robot.hush:
                sp.feed(ev)
        try:
            out = cadence.run_turn(chat, text, images=images or None, speak='device:' + robot.device_id,
                                   source='jibo-curious', on_event=on_event, stream_speech=True)
        except ChatBusy:
            return ''
        finally:
            sp.finish()
            sp.wait()
            robot.curious_turn = False
        return cadence.visible_text(out or '').strip()

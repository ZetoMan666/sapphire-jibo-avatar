"""He speaks first, once in a while (user 2026-12-15: "I do want him to speak first once in awhile. Make it once, first
or even at random times").

  in a conversation   you went quiet: at a random moment he says one thing by himself. Once per silence, and not in every
                      silence; after it he listens on as usual (no wake word needed)
  on his own          now and then, at a random time, when he sees a face: he says something TO the person, in his
                      normal voice, and listens for an answer. Not with 'Stays still' (he keeps watch)
One AI turn in Jibo's chat each time, the same way look.py runs its turns. The AI may answer with nothing: then he stays
quiet. Never over the person's words: the microphone decides last, after the picture is taken.
"""
import logging
import random
import threading
import time

logger = logging.getLogger('plugins.jibo')

CHANCE = 0.7                    # of the silences in a conversation, this share gets a word from him
AFTER_S = (9.0, 20.0)           # at a random moment this long into the silence
ALONE_S = {'always': (300, 720), 'often': (480, 1200), 'sometimes': (720, 1800)}    # between two openings on his own
REST_S = 90                     # not this soon after a conversation or anything else he said
FACE_S = 20                     # a face seen this recently (the robot reports who is there at least every few seconds)
GREET_S = 45                    # he just greeted them (senses.py)

ORIGIN = "[Jibo speaks first: the person said nothing. Your reply is spoken aloud by itself.]"
# senses.py: something happened while he was on his own; he starts a talk about it (user 2026-12-16)
STIR = ("(You were on your own. A {what} {where} caught your attention and you turned to it{seen}. Decide what it was. If someone "
        "is there or may want something, say ONE short sentence to them to start a talk, about what you really see or heard. "
        "If nobody is there and nothing is worth telling, answer with nothing at all.)")
FACE = ("(You were on your own. Someone just came into view and you turned to them{seen}. Start a talk: greet them in ONE short "
        "sentence, by name if you know them, about what you really see. If nobody is there after all, answer with nothing at all.)")
NOTICED = "[Jibo noticed something: the person said nothing. Your reply is spoken aloud by itself.]"
QUIET = ("(You were talking together and it went quiet{seen}. Say ONE short sentence to them by yourself, like a friend would: "
         "a thought about what you talked about, something you notice, or a question. Do not repeat yourself, do not ask "
         "if they are still there. If it is better to stay quiet, answer with nothing at all.)")
ALONE = ("(You have been on your own for a while and you can see someone{seen}. Start a little talk: say ONE short sentence to "
         "them, something you notice, remember or wonder about, or a small question. Say only what is really there. If nobody "
         "is there or they look busy, answer with nothing at all.)")
SEEN = ", and this picture is what your eye sees right now"


class Opener:
    def __init__(self, hub):
        self.hub = hub
        self.alive = True
        self.busy = False
        self.plan = {}                  # robot key -> (the silence it is for, when or None)
        self.next_at = {}               # robot key -> when he may open a talk on his own
        threading.Thread(target=self._loop, daemon=True, name='jibo-opener').start()

    def stop(self):
        self.alive = False

    def _loop(self):
        while self.alive and self.hub.alive:
            time.sleep(0.5)
            for robot in list(self.hub.robots.values()):
                try:
                    how = None if self.busy or robot.idling else self.due(robot)
                    if how:
                        self.busy = True
                        threading.Thread(target=self.open, args=(robot, how), daemon=True, name='jibo-opens').start()
                        break
                except Exception as e:
                    logger.debug(f"[JIBO] opener: {e}")

    def due(self, robot, now=None):
        """'quiet' (in a conversation) | 'alone' | None"""
        now = now or time.time()
        o, talk, t = robot.options or {}, getattr(robot, 'talk', None), self.hub.test
        if not robot.alive or not robot.device_id or talk is None or robot.asleep or o.get('voice_enabled') is False \
                or (t and t.get('key') == robot.key):
            return None
        if talk.state == 'capture':
            if not talk.follow or not talk.engaged or talk.ending or talk.speech_seen or talk.opened or robot.speaking():
                return None
            plan = self.plan.get(robot.key)
            if plan is None or plan[0] != talk.silence:
                hi = min(AFTER_S[1], talk.quiet_s - 6)          # well before the conversation would end
                lo = min(AFTER_S[0], hi)
                when = random.uniform(lo, hi) if hi >= 3 and random.random() < CHANCE else None
                plan = self.plan[robot.key] = (talk.silence, when)
            return 'quiet' if plan[1] is not None and now - talk.t0 >= plan[1] else None
        often = str(o.get('curious') or 'sometimes')
        if talk.state != 'idle' or talk.engaged or often not in ALONE_S or o.get('ears_enabled') is False:
            return None
        if robot.key not in self.next_at:
            self.next_at[robot.key] = now + random.uniform(*ALONE_S[often])
        if now < self.next_at[robot.key]:
            return None
        p = robot.presence or {}
        if not p.get('faces') or now - p.get('at', 0) > FACE_S or now - robot.greet_at < GREET_S:
            return None
        if now - max(getattr(robot, 'last_active', 0), robot.speaking_until if robot.speaking_until > robot.mused_until else 0) < REST_S:
            return None
        senses = getattr(self.hub, 'senses', None)
        if robot.searching() or (senses is not None and not senses._free(robot)):
            return None
        return 'alone'

    def open(self, robot, how, touch=None, reason='he was touched', images=None):
        """One turn of his own. touch = (words, origin line, taken()): he answers a hand on his head (touch.py) or wakes up (sleep.py)."""
        from core.devices import voice
        talk, o, taken = robot.talk, robot.options or {}, False
        dev = robot.device_id
        try:
            if how == 'alone':
                self.next_at[robot.key] = time.time() + random.uniform(*ALONE_S.get(str(o.get('curious') or 'sometimes'), (720, 1800)))
            row = voice._engine().rows().get(str(dev or '').strip().lower())
            part = voice._voice_part(row) if row and row.get('enabled', True) else None
            if not part:
                return
            chat, settings, why = voice.chat_for(part['config'], row['id'])
            if settings is None:
                return
            from . import look
            images = images if touch else look.pictures(self.hub, robot) if o.get('camera_enabled') is not False else None
            if not talk.take_floor(how):
                return                                  # spoken to meanwhile: listening goes first
            taken = True
            if touch:
                touch[2]()
            if how == 'alone':
                out = voice.woke(dev)                   # the same door as the wake word: another device may hold the room
                if not out.get('ok') or not out.get('yours'):
                    return talk.end('the room is taken')
                talk._eyes_on_you()
            if not voice._take_slot(row['id']):
                return talk.end('busy') if how == 'alone' else talk._listen(follow=True)
            robot.said, robot.feelings, robot.acted = [], [], []
            logger.info(f"[JIBO] {robot.friendly}: speaks first ({reason if touch else 'it went quiet' if how == 'quiet' else 'he sees someone'}"
                        + (', with a picture)' if images else ')'))
            text = touch[0] if touch else (QUIET if how == 'quiet' else ALONE).format(seen=SEEN if images else '')
            try:
                voice._spawn(voice._turn, row, chat, text, None, touch[1] if touch else ORIGIN, False, images)
            except Exception:
                voice._free_slot(row['id'])
                raise
        except Exception as e:
            logger.info(f"[JIBO] {robot.friendly}: speaking first failed: {e}")
            if taken:
                talk.end('speaking first failed')
        finally:
            self.busy = False

"""He feels your hand (user 2026-12-16: "Time to add the touch to Sapphire's plugin, or at least have the AI LLM use it").

From the skill (lib/touch.js 2.12.0): the six head pads [FL, ML, BL, FR, MR, BR] after every change, while Touch is on.
  1. what it was: a tap, pats, a stroke (which way), a hand resting on his head (feel())
  2. his EYE answers at once, by itself, without the AI. Never a motor move: a hand is on his head
  3. the AI is told, and answers in one sentence:
       on his own or in a silence   one turn of its own, the way he speaks first (opener.py); then he listens, no wake word
       you are talking, he is busy  it waits; the next turn's ghost line tells it (hooks/body.py), or he answers when free
  4. a TAP while he talks, searches or moves means stop: he stops at once and asks if you want something else.
     A stroke or a resting hand never stops him.
What he says instead of Jibo's own purr (user 2026-12-16): "I like it when you do that", "What's up?", a different mood
each time (MOODS); the words are the AI's own, as whoever it is.
While a hand is on his head he does not turn or fidget by himself (robot.handled()).
"""
import logging
import random
import threading
import time

from . import privacy

logger = logging.getLogger('plugins.jibo')

END_S = 0.7                     # no pad touched this long: the touch is over
HOLD_S = 1.5                    # one contact this long is a resting hand, not a tap
LONG_S = 6.0                    # still going after this long: answered now, not at its end
STROKE_S = 0.3                  # pads reached one after another over at least this long (a flat hand lands faster)
WAIT_S = 20.0                   # a touch he could not answer by then is only told (ghost)
NEWS_S = 90.0                   # and after this it is no news any more
GAP_S = 10.0                    # at most one answer this often
TRY_S = 1.5
PLACES = ('front left', 'middle left', 'back left', 'front right', 'middle right', 'back right')

ORIGIN = "[Jibo's head was touched: the person said nothing. Your reply is spoken aloud by itself.]"
FELT = ("(You felt it: someone {what}. {mood} Say ONE short sentence to them, in your own words and as yourself. "
        "Do not describe the touch back to them, and say it differently than before.)")
FOND = ("You like it: tell them so, like \"I like it when you do that.\"", "It makes you feel cozy and safe: let them hear that.",
        "You enjoy it and tease them a little.", "It is a sweet surprise: wonder aloud what you did to deserve it.",
        "You do not want them to stop: say so.", "It relaxes you: say how that feels.")
POKE = ("They want your attention: ask what they want, like \"What's up?\"", "You were daydreaming and they caught you: be playful.",
        "It tickles.", "You are glad they came by: a cheerful hello.", "You are curious what they are up to: ask.",
        "Pretend to be a little offended, in fun.")
MOODS = {'stroke': FOND, 'hold': FOND, 'pats': FOND + POKE, 'tap': POKE}
STOP = ("(Someone tapped your head while you were {doing}: that means stop, and you stopped. Do not go on with it. Ask them in "
        "ONE short sentence, in your own words, if they want you to do something else.)")


class Episode:
    """One touch, from the first pad until the hand has been away for END_S."""
    def __init__(self, now):
        self.t0 = self.last = now
        self.down = None                # this contact began then (None = no pad touched now)
        self.contacts = 0
        self.longest = 0.0
        self.onsets = []                # [(when, pad, contact)]
        self.loved = self.told = False
        self.doing = ''                 # what he was doing when the hand came

    def change(self, was, pads, now):
        self.last = now
        if any(pads) and self.down is None:
            self.down = now
            self.contacts += 1
        for i, on in enumerate(pads):
            if on and not (i < len(was) and was[i]):
                self.onsets.append((now, i, self.contacts))
        if not any(pads) and self.down is not None:
            self.longest = max(self.longest, now - self.down)
            self.down = None

    def held(self, now):
        return max(self.longest, now - self.down if self.down is not None else 0.0)


def place(pads):
    """'on the left side', 'at the front', ... from the pads touched; '' when it was all over."""
    rows, sides = {p % 3 for p in pads}, {p // 3 for p in pads}
    if len(pads) == 1:
        return 'at the ' + PLACES[next(iter(pads))]
    if len(sides) == 1:
        return 'on the ' + ('left' if 0 in sides else 'right') + ' side'
    return 'at the ' + ('front', 'middle', 'back')[next(iter(rows))] if len(rows) == 1 else ''


def feel(ep, now):
    """(kind, words): 'stroke' | 'hold' | 'pats' | 'tap'. Words go after 'someone'."""
    pads = {i for _, i, _ in ep.onsets}
    where = place(pads)
    at = f" {where}" if where else ''
    # a stroke = inside one contact the hand reaches new pads over time
    strokes, way = 0, 0.0
    for c in range(1, ep.contacts + 1):
        on = [(t, i) for t, i, k in ep.onsets if k == c]
        if len({i for _, i in on}) >= 2 and on[-1][0] - on[0][0] >= STROKE_S:
            strokes += 1
            way += on[-1][1] % 3 - on[0][1] % 3             # front to back = more
    if strokes:
        how = ' from front to back' if way > 0 else ' from back to front' if way < 0 else ''
        return 'stroke', ('kept stroking your head' if strokes > 1 else 'stroked your head') + how
    if ep.held(now) >= HOLD_S:
        s = round(ep.held(now))
        if ep.down is not None:
            return 'hold', f"has had a hand resting on your head{at} for {s} seconds, still there"
        return 'hold', f"rested a hand on your head{at} for {s} seconds"
    if ep.contacts > 1:
        return 'pats', f"patted your head {ep.contacts} times{at}"
    return 'tap', f"tapped your head once{at}"


def ghost(robot, now=None):
    """What he felt, for the next turn's facts line; told once. '' = nothing new."""
    now = now or time.time()
    if robot.curious_turn:                                  # a murmur to himself: keep it for the person
        return ''
    f, out = robot.felt, ''
    if f and now - f['at'] < NEWS_S:
        out = f" {max(1, round(now - f['at']))} seconds ago someone {f['what']}."
    robot.felt = None
    if any(robot.pads) and robot.handled():
        out += ' A hand is on your head right now.'
    return out


class Touch:
    def __init__(self, hub):
        self.hub = hub
        self.alive = True
        self.eps = {}                   # robot key -> Episode
        self.answered = {}              # robot key -> when he last answered a touch
        self.try_at = {}
        self.mood = {}                  # robot key -> the last one, never twice in a row
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True, name='jibo-touch').start()

    def stop(self):
        self.alive = False

    def _testing(self, robot):
        t = self.hub.test
        return bool(t and t.get('key') == robot.key)

    # ---- from the robot
    def on_touch(self, robot, was, now=None):
        """The pads changed (hub, on the control thread: quick). `was` = before; robot.pads = now."""
        pads, now = list(robot.pads), now or time.time()
        if not was or not pads or self._testing(robot):     # the first report after switching on is only how it stands
            return
        with self.lock:
            ep = self.eps.get(robot.key)
            begins = ep is None
            if begins:
                if not any(p and not w for p, w in zip(pads, was)):
                    return
                ep = self.eps[robot.key] = Episode(now)
                ep.doing = self._doing(robot)
                if getattr(self.hub, 'sleep', None):
                    self.hub.sleep.activity(robot, 'touch')
            ep.change(was, pads, now)
        if begins:
            self._eye(robot, 'happy')

    def _loop(self):
        while self.alive and self.hub.alive:
            time.sleep(0.1)
            for robot in list(self.hub.robots.values()):
                try:
                    self.tick(robot)
                except Exception as e:
                    logger.debug(f"[JIBO] touch: {e}")
            for key in [k for k in self.eps if k not in self.hub.robots]:
                self.eps.pop(key, None)

    def tick(self, robot, now=None):
        now = now or time.time()
        if not robot.pads and robot.key in self.eps:        # Touch was switched off under the hand
            self.eps.pop(robot.key, None)
        love = done = stop = None
        with self.lock:
            ep = self.eps.get(robot.key)
            if ep:
                kind, what = feel(ep, now)
                if kind in ('stroke', 'hold') and not ep.loved:
                    ep.loved = love = True
                if ep.doing and not ep.told and ep.down is None and kind in ('tap', 'pats'):
                    ep.told = True
                    stop = ep.doing                         # at once, not after END_S
                over = ep.down is None and now - ep.last >= END_S
                if over:
                    self.eps.pop(robot.key, None)
                if not ep.told and (over or now - ep.t0 >= LONG_S):
                    ep.told = done = True
        if ep and kind in ('tap', 'pats') and getattr(robot, 'picture_until', 0) > now:
            from . import screen                            # a picture from the chat covers his eye: back to the eye
            screen.hide(robot, 'a tap on his head')
        if stop:
            threading.Thread(target=self._stop, args=(robot, stop, what), daemon=True, name='jibo-tap-stop').start()
            return
        if love:
            self._eye(robot, 'love')
        if done:
            robot.felt = {'kind': kind, 'what': what, 'at': now}
            logger.info(f"[JIBO] {robot.friendly}: felt: someone {what}")
        self._answer(robot, now)

    def _doing(self, robot):
        """What a tap would stop, in words, or ''. His small moves while he listens do not count, nor his thinking."""
        if robot.murmur:
            return ''                                       # any touch ends a murmur (_answer)
        if robot.searching() or robot.talk.seek and robot.talk.seek['most']:      # not one picture of a question (look.glance)
            return 'looking for something'
        if robot.speaking():
            return 'talking'
        return 'moving' if robot.acting or robot.move_gen > robot.move_done else ''

    def _stop(self, robot, doing, what):
        """Everything he does now ends: his words, his search, his move."""
        talk, dev = robot.talk, robot.device_id
        logger.info(f"[JIBO] {robot.friendly}: felt: someone {what} while he was {doing}: he stops")
        talk.seek = None
        try:
            self.hub.motion.start(robot, ('stop',), 'from a tap on his head')
            if robot.speaking() or talk.state == 'busy':
                robot.hush = robot.curious_turn             # a greeting of his own is fed by curious.py
                if dev:
                    from core.devices import voice
                    voice.interrupt(dev)                    # the rest of the answer is not written or spoken
                    self.hub.clear_lines(dev)
                robot.request({'type': 'speak', 'action': 'stop'}, timeout=5)
                robot.speaking_until = min(robot.speaking_until, time.time())
                robot.glow.stop()
        except Exception as e:
            logger.warning(f"[JIBO] {robot.friendly}: stopping after a tap: {e}")
        robot.felt = {'kind': 'stop', 'what': f"tapped your head to stop you while you were {doing}", 'doing': doing, 'at': time.time()}

    def _words(self, robot, f):
        if f['kind'] == 'stop':
            return STOP.format(doing=f['doing'])
        mood = random.choice([m for m in MOODS[f['kind']] if m != self.mood.get(robot.key)])
        self.mood[robot.key] = mood
        if f['at'] - robot.woke_at < 12:
            mood = 'You were asleep and it woke you: be a little sleepy about it, and glad or surprised.'
        return FELT.format(what=f['what'], mood=mood)

    def _eye(self, robot, word):
        if robot.eye_on is False or self._testing(robot):
            return
        from . import expressions
        path, back = expressions.eye_move(word)
        if not path:
            return
        msg = {'type': 'eye', 'action': 'play', 'path': path}
        if back:
            msg['out'] = back
        robot.eye_moved_at = time.time()
        threading.Thread(target=robot.request, args=(msg,), kwargs={'timeout': 8}, daemon=True, name='jibo-felt').start()

    # ---- the AI's answer
    def _answer(self, robot, now):
        f, talk, o = robot.felt, robot.talk, robot.options or {}
        if not f or now - f['at'] > WAIT_S or not robot.device_id or o.get('voice_enabled') is False or self._testing(robot):
            return
        if now < self.try_at.get(robot.key, 0) or (f['kind'] != 'stop' and now - self.answered.get(robot.key, 0) < GAP_S):
            return
        if robot.murmur and not robot.hush:                 # he talks to himself: that stops, as for the wake word
            robot.hush = True
            self._end_thought(robot)
            robot.request({'type': 'speak', 'action': 'stop'}, timeout=5)
            robot.speaking_until = min(robot.speaking_until, time.time())
            logger.info(f"[JIBO] {robot.friendly}: touched while murmuring: murmur stopped")
            return
        opener, senses, cur = self.hub.opener, self.hub.senses, self.hub.curious
        if robot.searching() or opener.busy or robot.speaking():
            return
        if talk.state == 'capture':
            if talk.speech_seen or talk.speech_run:
                return                                      # your words go first; their turn is told of the touch
            how = 'quiet'
        elif talk.state == 'idle' and senses._free(robot):
            how = 'alone'
        else:
            return
        self.try_at[robot.key] = now + TRY_S
        text = self._words(robot, f)
        if how == 'alone' and o.get('ears_enabled') is False:     # he cannot listen: he only says it
            robot.felt, self.answered[robot.key], cur.busy = None, now, True
            threading.Thread(target=self._say, args=(robot, ORIGIN + '\n' + text), daemon=True, name='jibo-felt').start()
            return

        def taken():
            robot.felt = None if robot.felt is f else robot.felt
            self.answered[robot.key] = time.time()
        opener.busy = True
        threading.Thread(target=opener.open, args=(robot, how), kwargs={'touch': (text, ORIGIN, taken)}, daemon=True,
                         name='jibo-felt').start()

    def _end_thought(self, robot):
        """The AI's turn for his own thought ends too: it went on for 17 s with a hand on his head (live, 2026-12-16)."""
        if not robot.curious_turn:
            return
        try:
            from core.devices import voice
            chat, settings, _why = voice.chat_for(robot.options or {}, robot.device_id)
            if settings is not None:
                voice._system().llm_chat.cancel_streams(chat)
        except Exception as e:
            logger.info(f"[JIBO] {robot.friendly}: his thought could not be ended: {e}")

    def _say(self, robot, text, images=None, what='answered the touch'):
        cur = self.hub.curious
        try:
            said = cur._turn(robot, text, images, soft=False)
            logger.info(f"[JIBO] {robot.friendly}: {what}: {privacy.words(said, robot, 100)}")
        except Exception as e:
            logger.info(f"[JIBO] {robot.friendly}: {what}: failed: {e}")
        finally:
            robot.murmur = robot.hush = False
            cur.busy = False

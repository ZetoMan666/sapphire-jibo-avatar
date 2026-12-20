"""Live conversation through Jibo (v2 step 8, 2026-12-11).

The wake word (ears.py) starts a conversation. Jibo records what is said until the person stops (Sapphire's own
Silero VAD) and hands it to core.devices.voice.hear(), the same way a satellite does: the AI answers in the device's
chat and its voice comes back sentence by sentence through device_driver.play(). After the reply he listens again by
himself (no wake word) until a goodbye or `quiet_s` without speech (user's choice 2026-12-11: "stay in conversation").

What he shows (user's choice: ring and eye, no body moves; done the v1 way: one `cue` message, the skill shows it):
  the wake word    solid blue ring, a soft two-note chime, a blink, "Listening…" (v2 2.8.0's breathing ring alone was not seen)
  listening again  ring off, "Listening…"   (skill 2.9.1: 2.9.0's ring and thinking eye stayed on, user 2026-12-11)
  thinking / tool  ring off, "Thinking…" / "Using a tool…"; the text clears when he speaks
  done (no more)   ring off, no text;  error: ring red for 2 s
The text (lower left of his screen) goes once feelings drive his actions.
Core's cues (thinking, tool, idle, error, standdown) come through core.devices.voice.listen().

On his own ('When on his own' = curious, user 2026-12-16: "I can talk or respond without the wake word which seems
redundant") the microphone is open too: speech begins a conversation by itself (_overhear). The AI judges the first words:
not meant for him (TV, phone, people talking) = it answers with nothing, and he does not listen for a while, longer each
time (deaf_until). Not with 'Stays still' or 'Ignores all': there the wake word is needed.
Jibo has no echo cancelling: while his speaker plays (robot.speaking()), the wake word and the recording ignore the
microphone, so her own voice never wakes him or becomes the next question.
Reused in spirit from v1 (JiboWork/backups/sapphire-avatar-v1-20261211/plugin-jibo/jibo_hub.py, Ears), kept small.
"""
import io
import logging
import re
import threading
import time
import wave

import numpy as np

from . import privacy, regard

logger = logging.getLogger('plugins.jibo')

RATE = 16000
VAD_CHUNK = 512             # 32 ms, what Silero wants at 16 kHz
START_S = 7.0               # after the wake word: this long to start talking
END_SILENCE_S = 0.9         # the question is over after this much quiet
MAX_QUESTION_S = 25.0
BUSY_LIMIT_S = 300.0        # a turn that never says it ended frees him after this
AFTER_VOICE_S = 0.5         # his speaker's last sound fades before he listens again
OPEN_RUN = 8                # on his own: this many pieces of speech in a row (0.26 s) are somebody talking
OPEN_PRE_S = 1.2            # kept from before that, so the first word is whole
OPEN_AFTER_S = 15.0         # not this soon after a conversation: "bye", and then you talk to somebody else
DEAF_S, DEAF_MAX_S = 15.0, 300.0    # after words not meant for him; twice as long each time in a row
OPEN_LINE = ("\n(They said this without your wake word while you were on your own in the room. If it is clearly not meant for "
             "you, like a TV, a phone call or people talking to each other, answer with nothing at all.)")
# a follow-up (no wake word, after his answer): the room may have moved on to somebody else. Live 2026-12-18 09:57: a
# phone call next to him never let 30 s of quiet come, and he answered every sentence of it for two minutes.
FOLLOW_LINE = ("\n(They said this without your wake word, after your last answer. If it is clearly not meant for you, like "
               "people talking to each other, a phone call or a TV, answer with nothing at all and the conversation ends.)")
# the wake phrase as speech-to-text writes it when the wake word model missed it (live 2026-12-18 10:08-10:10:
# "Hey Sapphire", "Hate Sapphire", "8 Sapphire", "He said fire", "He, Sefar", "Hey, Steph, fire")
_WAKE_TEXT = re.compile(r"^\W*(?:hey|hay|hate|he|8|a|eh|hi)\W*(?:sapphire|saphire|sapphira|sefar|sephar|seffar|sofia|"
                        r"steph\W*fire|said fire|s[aeiou]f+[aeiou]?r[ea]?|s[ae]ph+[iy]re?)\W*$", re.I)
_WAKE_START = re.compile(r"^\W*(?:hey|hi|okay|ok)\W+sapphire\b", re.I)    # "Hey Sapphire, what time is it?"
_NOT_WORDS = re.compile(r"^\W*(thank you( (so|very) much)?( for watching)?|thanks for watching|you|uh+|um+|hm+|mm+|ah+|oh|"
                        r"subtitles.*|\[.*\]|\(.*\))?\W*$", re.I)      # what the speech recognizer makes of plain noise


_GOODBYE = re.compile(r"\b(good ?bye|bye( bye)?|good ?night|see you( later| soon| tomorrow)?\s*[.!]*\s*$|"
                      r"talk (to you )?later|(i|we) (need|have|gotta|got) to (go|leave|run)|"
                      r"that'?s all( for now)?|we'?re done|stop listening|go (back )?to sleep)\b", re.I)


def is_goodbye(text):
    """'Thanks, goodbye' ends the conversation; a question that only mentions one does not."""
    t = (text or '').strip()
    if not t or t.endswith('?'):
        return False
    return len(t.split()) <= 12 and bool(_GOODBYE.search(t))


def _wav(samples):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.astype(np.int16).tobytes())
    return buf.getvalue()


_SEE = re.compile(
    r"\bbehind you(rself)?\b|\b(take|snap|grab|get)\b.{0,25}\b(picture|photo|pic|snapshot|look)\b|\b(picture|photo|camera)\b"
    r"|\bwhat (do|can) you see\b|\b(can|do) you see\b|\bshow me what\b|\blook at (me|this|that|my|what|it)\b"
    r"|\bhow many fingers\b|\bwhat am i (holding|wearing|doing)\b|\bwhat(\'s| is) (this|that|in my hand)\b"
    r"|\b(this|that|here)(\'s| is| are) (my|our) \w|\b(meet|say (hi|hello) to) (my|our)\b|\bwhat colou?r\b|\bwho(\'s| is) (here|there|this|that|with me)\b|\bdescribe (what|the room|me|this)\b", re.I)


def wants_to_see(words):
    return bool(_SEE.search(str(words or '')))


def robot_said(robot):
    return any(str(s or '').strip() for s in robot.said)


def jibo_hub_running():
    from . import jibo_hub
    return jibo_hub.running()


class Talk:
    def __init__(self, robot):
        self.robot = robot
        self.lock = threading.Lock()
        self.state = 'idle'              # idle (waits for the wake word) | capture | busy (a turn runs)
        self.engaged = False             # a conversation is on
        self.ending = False              # a goodbye was heard: it ends after this reply
        self.quiet_s = 15.0              # follow-up listening ends after this long without speech (30 until 2026-12-18)
        self.follow_turn = False         # this turn's words came without the wake word, after his answer
        self.vad = None
        self.vad_failed = False
        self.buf = []
        self.vpend = np.zeros(0, dtype=np.int16)
        self.t0 = 0.0
        self.follow = False              # this listening is a follow-up (no wake word)
        self.speech_seen = False
        self.speech_run = 0
        self.last_voice = 0.0
        self.busy_since = 0.0
        self.turns = 0
        self.opened = False              # he spoke first in this silence already (opener.py)
        self.silence = 0                 # counts the times he listens
        self.alone = False               # this talk was begun by him
        self.hunt = None                 # a search that did not find it: "further left" goes on with it (look.py)
        self.seek = None                 # what he is looking for, picture after picture (look.py)
        self.open = False                # he listens without the wake word: words overheard on his own
        self.open_turn = False           # and the AI is judging them now
        self.ended_at = 0.0              # the last conversation ended then
        self.deaf_until = 0.0
        self.declined = 0                # times in a row that overheard words were not for him
        self.showing = None              # the stage his ring and eye show now

    # ---- what starts and ends it
    def woke(self):
        """The wake word was heard (ears.py). Runs on the microphone thread: quick."""
        dev = self.robot.device_id
        if not dev:
            return
        hub = self.robot.hub
        t = hub.test
        if t and t.get('key') == self.robot.key and t.get('what') == 'ears':
            logger.info(f"[JIBO] {self.robot.friendly}: wake word during the Ears test: no conversation")
            return
        if getattr(hub, 'sleep', None):
            hub.sleep.activity(self.robot, 'words')
        with self.lock:
            if self.open and self.state == 'capture':
                self.open, self.state = False, 'idle'    # the wake word after all
            if self.state != 'idle':
                if self.seek and self.state == 'busy':
                    self.seek['stop'] = True             # the wake word while he looks for something: that was enough
                elif self.state == 'capture':            # in a conversation: the wake word still turns him to you
                    threading.Thread(target=regard.spoken_to, args=(self.robot, True), daemon=True,
                                     name='jibo-wake-turn').start()
                return
            self.state = 'claiming'
        threading.Thread(target=self._claim, args=(dev,), daemon=True, name='jibo-talk-claim').start()

    def _claim(self, dev):
        try:
            from core.devices import voice
            out = voice.woke(dev)
        except Exception as e:
            out = {'ok': False, 'error': str(e)}
        if not out.get('ok') or not out.get('yours'):
            logger.info(f"[JIBO] {self.robot.friendly}: woke, but " +
                        (f"the room is {out.get('taken_by')}'s" if out.get('ok') else f"refused: {out.get('error')}"))
            with self.lock:
                self.state = 'idle'
            return
        if not self.engaged:
            logger.info(f"[JIBO] {self.robot.friendly}: conversation on (ends on a goodbye or {self.quiet_s:.0f} s quiet)")
        if not self.engaged:
            regard.spoken_to(self.robot)
        self.engaged, self.ending = True, False
        self._listen(follow=False)
        self._eyes_on_you()

    def _listen(self, follow):
        with self.lock:
            self.state = 'capture'
            self.follow, self.open, self.open_turn = follow, False, False
            self.silence += 1
            self.buf, self.vpend = [], np.zeros(0, dtype=np.int16)
            self.t0 = self.last_voice = time.time()
            self.speech_seen, self.speech_run = False, 0
            self._vad_reset()
        self.show('listening')

    def take_floor(self, how):
        """He wants to speak first (opener.py): only if nobody has begun to speak. True = the floor is his."""
        with self.lock:
            if how == 'quiet':
                if self.state != 'capture' or self.speech_seen or self.speech_run or self.ending or not self.engaged:
                    return False
            elif self.state != 'idle':
                return False
            self.state, self.busy_since, self.open, self.open_turn = 'busy', time.time(), False, False
            self.engaged, self.ending, self.opened, self.alone, self.seek = True, False, True, how == 'alone', None
            self.follow_turn = False
            self.buf = []
            return True

    def _eyes_on_you(self):
        """Staying still, he follows your face only in a conversation: tell the robot when that begins and ends."""
        senses = getattr(self.robot.hub, 'senses', None)
        if senses is not None and self.robot.stays_still():
            threading.Thread(target=senses.follow_sync, args=(self.robot,), daemon=True, name='jibo-eyes').start()

    def end(self, why, silent=False):
        """The conversation is over: back to waiting for the wake word. silent: there was none, he goes on being curious."""
        with self.lock:
            was = self.engaged or self.state != 'idle'
            self.engaged, self.ending, self.state, self.seek = False, False, 'idle', None
            self.opened = self.alone = self.open = self.open_turn = self.follow_turn = False
            self.robot.away = None
            self.buf = []
        if not silent:
            self.robot.last_active = self.ended_at = time.time()       # curious.py waits a while after a conversation
        if not was:
            return
        try:
            from core.devices import wake
            if self.robot.device_id:
                wake.release(self.robot.device_id)
        except Exception:
            pass
        self.show('off')
        self._eyes_on_you()
        if self.robot.stays_still():
            threading.Thread(target=self.robot.hub.motion.back_to_post, args=(self.robot,), daemon=True, name='jibo-post').start()
        logger.info(f"[JIBO] {self.robot.friendly}: conversation over ({why})")

    # ---- the microphone (ears.py calls this with every piece)
    def feed(self, samples):
        if self.state == 'busy' and time.time() - self.busy_since > BUSY_LIMIT_S:
            self.end('the turn never finished')
            return
        if self.state == 'idle':
            self._overhear(samples)
            return
        if self.state != 'capture':
            return
        done = None
        with self.lock:
            if self.state != 'capture':
                return
            now = time.time()
            if self.robot.speaking():            # his own voice is not the person talking
                self.buf, self.vpend = [], np.zeros(0, dtype=np.int16)
                self.t0 = self.last_voice = now
                self.speech_seen, self.speech_run = False, 0
                return
            self.buf.append(samples)
            self.vpend = np.concatenate([self.vpend, samples])
            while len(self.vpend) >= VAD_CHUNK:
                chunk, self.vpend = self.vpend[:VAD_CHUNK], self.vpend[VAD_CHUNK:]
                p = self._speech(chunk)
                if p >= 0.5:
                    self.speech_run += 1
                    if self.speech_run >= 3:
                        self.speech_seen = True
                    self.last_voice = now
                elif p < 0.35:
                    self.speech_run = 0
            took = now - self.t0
            if not self.speech_seen:
                if len(self.buf) > 40:               # keep only the moment before speech starts
                    self.buf = self.buf[-12:]
                if took > (self.quiet_s if self.follow else START_S):
                    done = 'quiet'
                    self.state = 'closing'               # once: end() takes it from here
            elif now - self.last_voice > END_SILENCE_S or took > MAX_QUESTION_S:
                done = np.concatenate(self.buf)
                self.state, self.busy_since = 'busy', now
        if isinstance(done, str):
            threading.Thread(target=self.end, args=('nothing said' if not self.follow else f'{self.quiet_s:.0f} s quiet',),
                             daemon=True).start()
        elif done is not None:
            threading.Thread(target=self._hand_over, args=(_wav(done),), daemon=True, name='jibo-hear').start()

    # ---- on his own: somebody talks, without the wake word
    def _open_ear(self, now):
        r = self.robot
        o, t = r.options or {}, r.hub.test
        return not (self.engaged or not r.device_id or str(o.get('curious') or 'sometimes') == 'off' or o.get('notices') == 'off'
                    or o.get('voice_enabled') is False or (t and t.get('key') == r.key) or now < self.deaf_until
                    or now - self.ended_at < OPEN_AFTER_S or now - r.speaking_until < AFTER_VOICE_S
                    or r.hub.opener.busy or (r.asleep and now - r.asleep < 10))

    def _overhear(self, samples):
        """The microphone while he is on his own (ears.py's thread: quick). His own voice never counts."""
        now = time.time()
        if not self._open_ear(now):
            if self.buf or len(self.vpend):
                self.buf, self.vpend, self.speech_run = [], np.zeros(0, dtype=np.int16), 0
            return
        if not self.buf:
            self._vad_reset()
            self.speech_run = 0
        self.buf.append(samples)
        while len(self.buf) > 1 and sum(len(b) for b in self.buf[1:]) > OPEN_PRE_S * RATE:
            self.buf.pop(0)
        self.vpend = np.concatenate([self.vpend, samples])
        while len(self.vpend) >= VAD_CHUNK:
            chunk, self.vpend = self.vpend[:VAD_CHUNK], self.vpend[VAD_CHUNK:]
            p = self._speech(chunk)
            self.speech_run = self.speech_run + 1 if p >= 0.5 else 0 if p < 0.35 else self.speech_run
        if self.speech_run < OPEN_RUN:
            return
        with self.lock:
            if self.state != 'idle':
                return
            self.state, self.open, self.follow, self.opened = 'capture', True, True, False
            self.silence += 1
            self.t0 = self.last_voice = now
            self.speech_seen = True
        logger.info(f"[JIBO] {self.robot.friendly}: somebody talks while he is on his own: he listens")
        threading.Thread(target=self._attend, daemon=True, name='jibo-attends').start()

    def _attend(self):
        """His own thought ends (it would talk over the person), he wakes up, and shows that he listens."""
        r = self.robot
        if r.curious_turn:
            r.hush = True
        if getattr(r.hub, 'sleep', None):
            r.hub.sleep.activity(r, 'words')
        self.show('listening')
        regard.spoken_to(r)
        if r.curious_turn and getattr(r.hub, 'touch', None):
            r.hub.touch._end_thought(r)

    def _not_for_him(self, why, judged):
        """Overheard words that start nothing. judged: the AI said so (not just noise): he stops listening for a while."""
        wait = 2.0
        if judged:
            self.declined += 1
            wait = min(DEAF_MAX_S, DEAF_S * 2 ** (self.declined - 1))
        self.end(why + f": on his own again, listens in {wait:.0f} s", silent=True)
        self.deaf_until = time.time() + wait

    def _hear(self, wav):
        """core voice.hear(), step for step, with one addition: when the words ask him to SEE ('take a picture',
        'what do you see', 'how many fingers'), a fresh picture from his camera goes with them, so the AI answers
        from what is really there (user 2026-12-11: the AI never called the camera and made up what it saw).
        Falls back to voice.hear when core's helpers are not the ones this was written for."""
        from core.devices import voice, wake
        robot = self.robot
        try:
            e = voice._engine()
            row = e.rows().get(str(robot.device_id or '').strip().lower())
            part = voice._voice_part(row) if row else None
            take, free, spawn, turn = voice._take_slot, voice._free_slot, voice._spawn, voice._turn
        except AttributeError:
            return voice.hear(robot.device_id, wav)
        why = e.refusal()
        if why:
            return {'ok': False, 'error': why}
        if not row or not row.get('enabled', True) or not part:
            return voice.hear(robot.device_id, wav)
        chat, settings, why = voice.chat_for(part['config'], row['id'])
        if settings is None:
            return {'ok': False, 'error': why}
        gate = voice.stt_refusal(settings)
        if gate:
            return {'ok': False, 'error': gate, 'chat': chat}
        others = wake.shadowed(row['id'])
        mine = not others
        if mine and not wake.holds(row['id']):
            wake.claim(row['id'])
        try:
            heard, problem = voice.transcribe(wav, '.wav', chat=chat)
            if problem:
                return {'ok': False, 'error': problem, 'chat': chat}
            if not heard:
                return {'ok': True, 'heard': '', 'accepted': False, 'chat': chat}
            if mine:
                wake.heard(row['id'], heard)
            else:
                twin = next((o for o in others if wake.same(wake.words_of(o), heard)), None)
                if twin:
                    return {'ok': True, 'heard': '', 'accepted': False, 'chat': chat, 'taken_by': twin['who']}
            overheard = self.open
            if _WAKE_TEXT.match(heard) or _WAKE_START.match(heard):                 # the wake word in words: turn to you (and answer)
                logger.info(f"[JIBO] {robot.friendly}: {privacy.words(heard, robot)} is the wake word in words (model peak "
                            f"{getattr(robot.ears, 'score_peak', 0):.2f}): turns to you")
                threading.Thread(target=regard.spoken_to, args=(robot, True), daemon=True, name='jibo-wake-turn').start()
            if overheard and _NOT_WORDS.match(heard):
                return {'ok': True, 'heard': heard, 'accepted': False, 'chat': chat}
            # pictures on his screen: "show me again", "keep going back", "stop", "close it" are done at once and get
            # NO reply, so he keeps listening and your "stop" lands (screen.py, 2.48.0)
            from . import screen
            hs = jibo_hub_running()
            said = screen.words(hs, robot, heard) if hs is not None else None
            if said == 'done':
                return {'ok': True, 'heard': heard, 'accepted': False, 'handled': True, 'chat': chat}
            screened = said == 'told'
            # your words that move him are done at once, not left to the AI (motion.py)
            from . import look, motion
            cmd = None if screened else motion.parse_command(heard)
            self.seek = look.task(heard, row, chat)
            if cmd and cmd[0] == 'search' and self.seek and look.is_thing(heard):
                # "until you see the dog": his face sense cannot find a dog, the pictures can (look.py)
                side = ('look', cmd[1])
                cmd = ('seq', [('look', 'down'), side]) if re.search(r'\bdown\b', heard, re.I) else side
            elif cmd and cmd[0] in ('search', 'stop'):
                self.seek = None                         # he looks for the person's face: motion.py does that
            h = jibo_hub_running()
            on = look.hunt_on(robot, heard, cmd) if h is not None else None
            if on:                                       # go on from where he stopped looking, with the same question
                pose = self.hunt['pose']
                self.seek, cmd = dict(on[0], row=row, chat=chat), on[1]
                logger.info(f"[JIBO] {robot.friendly}: goes on looking for {privacy.words(self.seek['ask'], robot, 60)}: {cmd[1]}")
                robot.keeping, robot.away = False, None
                if abs((pose['yaw'] - robot.pose['yaw'] + 180) % 360 - 180) > 12 or abs(pose['pitch'] - robot.pose['pitch']) > 8:
                    h.motion.look_at(robot, regard.point(pose), wait=3)
            elif self.seek and self.seek['find'] or cmd and cmd[0] in ('home', 'stop') or cmd == ('look', 'you'):
                self.hunt = None
            if not on:
                regard.words(robot, heard, cmd)
                if cmd and robot.left and cmd[0] in ('turn', 'look') and re.search(r'\b(more|further|again|little|bit|there)\b', heard, re.I):
                    regard.again(robot)                  # "turn left some more": from that look, not from you
            if robot.keeping and self.seek:
                self.seek.update(find=False, most=0)     # one picture of that look, no searching around
            if cmd and h is not None and h.motion.start(robot, cmd, 'from your words'):
                robot.words_moved_at, robot.words_cmd = time.time(), cmd
            images = None
            # "play pong", "do something funny": one of his own animations, at once (idles.py)
            plays = bool(h is not None and not cmd and not (self.seek and self.seek['find']) and h.idler.from_words(robot, heard))
            if plays:
                self.seek = None
            if screened:
                self.seek = None                         # "show me that again" with nothing to show: the AI says so
            if h is not None and not cmd and not plays and not screened:
                images = h.show_asked(robot, heard)      # "show me a whale": his emoji, else a web picture to the chat
            if images:
                self.seek = None                         # an emoji or a picture from the web was asked for
            # while he turns to find the person there is nothing to wait for or to show: the turn answers at once
            finding = bool(cmd and cmd[0] == 'search')
            from . import sight
            kind = sight.kind_for(heard)
            there_again = not cmd and regard.means_there(robot, heard)
            from . import showpic
            shown = showpic.wants(heard) and not images and not plays and not finding and not screened     # his photo, under the answer
            if not images and not plays and not screened and not finding and (self.seek or wants_to_see(heard) or there_again or sight.asks(heard) or shown):
                h = jibo_hub_running()
                # the picture is of where he looks AFTER the move; none while he still turns to find the person
                if there_again and h:
                    regard.again(robot)              # "what else is there?": he had looked back at you
                there = look.settled(robot) if cmd else True
                jpeg = h.picture(robot, kind) if h and there else None
                from . import screen as screen_mod
                screen_mod.saw(robot, jpeg)          # "show me that (on your monitor)" right after: what he saw
                if jpeg:
                    import base64
                    images = [{'type': 'image', 'data': base64.b64encode(jpeg).decode('ascii'),
                               'media_type': 'image/jpeg'}]
                    if self.seek:
                        self.seek['sharp'] = sight.sharp(kind)
                    else:
                        self.seek = look.glance(heard, row, chat, kind)
                    if shown:
                        self.seek['show'] = True
                        showpic.keep(robot, heard, jpeg, self.seek['find'])
                if shown and not (self.seek and self.seek['find']):
                    showpic.tell(robot, bool(jpeg))
                logger.info(f"[JIBO] {robot.friendly}: asked to see: "
                            + ('a fresh picture goes with the words' if images else 'no picture (still turning to find the person, or camera off or busy)'))
            if overheard and not images and not finding and (robot.options or {}).get('camera_enabled') is not False:
                images = look.pictures(h, robot) if h else None      # who is talking, and is it to him
            if not take(row['id']):
                return {'ok': False, 'busy': True, 'heard': heard, 'chat': chat,
                        'error': f"'{row['id']}' already has questions waiting."}
            line = None
            self.follow_turn = bool(self.follow and not overheard and not self.seek)
            if self.follow_turn:
                robot.said, robot.feelings = [], []     # did he answer THIS one (turn_over)
                line = voice.origin_line(row) + FOLLOW_LINE
            if overheard:
                robot.said, robot.feelings, robot.acted = [], [], []
                self.engaged, self.ending, self.alone, self.open_turn = True, False, True, True
                line = voice.origin_line(row) + OPEN_LINE
            if self.seek:
                look.begin(robot, self.seek)
                if self.seek['find'] and images:
                    line = (line or voice.origin_line(row)) + look.FIND_LINE \
                        + (f" They are looking for: \"{self.seek['ask']}\"" if on else '')
            try:
                spawn(turn, row, chat, heard, None, line, False, images)
            except Exception:
                free(row['id'])
                raise
            mine = False                                # the turn releases the room when it ends
            return {'ok': True, 'heard': heard, 'accepted': True, 'chat': chat}
        finally:
            if mine:
                wake.release(row['id'])

    def _hand_over(self, wav):
        robot = self.robot
        self.show('thinking')
        try:
            from core.devices import voice
            out = self._hear(wav)
        except Exception as e:
            out = {'ok': False, 'error': str(e)}
        heard = str(out.get('heard') or '')
        logger.info(f"[JIBO] {robot.friendly}: heard {privacy.words(heard, robot)} accepted={bool(out.get('accepted'))}"
                    + (f" error={out.get('error')}" if out.get('error') else ''))
        if out.get('handled'):                     # done on his screen (screen.py): no reply, he listens on
            self.engaged = True
            self._listen(follow=True)
            return
        if out.get('accepted'):
            self.turns += 1
            self.opened, self.alone = False, self.open_turn    # you spoke: the next silence is a new one
            if is_goodbye(heard):
                self.ending = True
                logger.info(f"[JIBO] {robot.friendly}: a goodbye: the conversation ends after this reply")
            return                                 # the turn runs; its idle/error cue comes to turn_over()
        if self.open:
            self._not_for_him(f"nothing to answer ({out.get('error') or heard or 'no words'})", False)
            return
        if out.get('error'):
            self.show('error')
            self.end(f"not heard: {out.get('error')}")
            return
        if self.engaged:                           # nothing usable (noise): keep listening
            self._listen(follow=True)
        else:
            self.end('nothing heard')

    def turn_over(self, state):
        """Core says the turn ended (cue idle or error): listen again once his voice has faded, or end."""
        if self.state != 'busy':
            return

        def after():
            t_end = time.time() + 120
            while self.robot.speaking() and time.time() < t_end:
                time.sleep(0.1)
            time.sleep(AFTER_VOICE_S)
            if self.state != 'busy':
                return
            if state == 'error':
                self.show('error')
                self.end('the answer failed')
            elif self.follow_turn and not robot_said(self.robot) and not self.robot.feelings:
                self.end('the words were not for him')   # FOLLOW_LINE: an empty answer (a feeling alone, like *looks left*, is one)
            elif self.alone and not robot_said(self.robot):
                if self.open_turn:
                    self._not_for_him('not meant for him', True)
                else:
                    self.end('he had nothing to say', silent=True)
            elif not self.ending and self.engaged and self._look_again():
                return                               # still looking: the next turn runs already
            elif self.ending or not self.engaged:
                self.end('goodbye' if self.ending else 'done')
            else:
                if self.open_turn:
                    self.declined = 0
                    self._eyes_on_you()
                self._listen(follow=True)
        threading.Thread(target=after, daemon=True, name='jibo-turn-over').start()

    def _look_again(self):
        if not self.seek:
            return False
        try:
            from . import look
            return look.go_on(self)
        except Exception as e:
            logger.info(f"[JIBO] {self.robot.friendly}: looking further failed: {e}")
            self.seek = None
            return False

    # ---- what he shows
    def show(self, what):
        """Ring and eye for a stage of the conversation; nothing while a test runs on this Jibo."""
        r = self.robot
        t = r.hub.test
        if t and t.get('key') == r.key:
            return
        if what == self.showing and what != 'listening':
            return                                   # already showing it (thinking comes twice: ours, then core's)
        self.showing = what
        th = getattr(r.hub, 'thinker', None)           # his thinking light and fidgets (thinker.py, 2.53.0)
        if th is not None:
            try:
                if what in ('thinking', 'tool'):
                    th.start(r, what)
                else:
                    th.stop(r)
            except Exception as e:
                logger.info(f"[JIBO] {r.friendly}: thinking moves not started: {e}")
        # the AI's light stays for its seconds: 'thinking' comes right after every tool call and turned it off at once
        hers = what in ('thinking', 'tool', 'off') and time.time() < r.ring_until
        msg = {'type': 'cue', 'state': what, 'ring': r.ring_on is not False and not hers, 'eye': r.eye_on is not False}
        if what == 'listening':
            if not self.follow:
                r.glow.stop()
            msg['first'] = not self.follow               # the wake word: chime and blink; a follow-up: ring only

        def go():
            out = r.request(msg, timeout=5)
            logger.info(f"[JIBO] {r.friendly}: shows {what}" + ('' if out.get('ok') else f" FAILED: {out.get('error')}"))
        threading.Thread(target=go, daemon=True, name='jibo-cue').start()

    # ---- Silero VAD (loudness when it cannot load)
    def _vad_reset(self):
        if self.vad is None and not self.vad_failed:
            try:
                from core.stt.silero_vad import SileroVAD
                self.vad = SileroVAD(sample_rate=RATE)
            except Exception as e:
                self.vad_failed = True
                logger.warning(f"[JIBO] Silero VAD unavailable, using loudness ({e})")
        if self.vad is not None:
            try:
                self.vad.reset()
            except Exception:
                pass

    def _speech(self, chunk):
        if self.vad is not None:
            try:
                return float(self.vad.score_chunk(chunk))
            except Exception as e:
                logger.warning(f"[JIBO] Silero VAD failed, using loudness ({e})")
                self.vad, self.vad_failed = None, True
        rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
        return 1.0 if rms > 900 else 0.0

"""The light ring while Jibo speaks (user 2026-12-15): it blinks with his voice, in the colour of what he feels.

  mood()    the feeling of a sentence: her own *feeling* first, then clear words in it, else the one she had earlier in
            the same reply, else 'calm'
  levels()  how loud the sentence is, every STEP_S, 0-1
  Glow      one thread per Jibo plays the sentences in step with his speaker: a colour message every STEP_S

Every message carries the seconds left, so the ring goes dark by itself whatever happens (robot's lib/ring.js fades it).
A light the AI asked for (robot.ring_until), a page test and a new wake word go first.
"""
import logging
import random
import re
import threading
import time

import numpy as np

logger = logging.getLogger(__name__)

STEP_S = 0.1
START_S = 0.17                  # the robot's speaker starts about this long after the sentence is sent

# mood: colour, how bright between the words (0 = dark), trembles (fear: the light shakes)
MOODS = {
    'calm':      ((0.15, 0.60, 1.00), 0.12, False),     # light blue: his ordinary speaking light (user 2026-12-15)
    'happy':     ((1.00, 0.72, 0.00), 0.10, False),     # sunny yellow
    'excited':   ((1.00, 0.35, 0.00), 0.00, False),     # orange
    'love':      ((1.00, 0.15, 0.45), 0.35, False),     # pink, softer blinks
    'laugh':     ((0.60, 1.00, 0.00), 0.00, False),     # lime
    'surprised': ((1.00, 1.00, 1.00), 0.00, False),     # bright white
    'curious':   ((0.00, 0.80, 0.50), 0.12, False),     # teal
    'sad':       ((0.00, 0.15, 1.00), 0.25, False),     # deep blue, softer blinks
    'worried':   ((0.45, 0.25, 1.00), 0.15, False),     # lavender
    'scared':    ((0.55, 0.00, 1.00), 0.05, True),      # violet, trembling
    'angry':     ((1.00, 0.00, 0.00), 0.00, False),     # red
}

# her own feelings (*smiles warmly*), first match wins
_FELT = [(re.compile(p, re.I), m) for p, m in (
    (r'\b(scared|afraid|fear\w*|frighten\w*|terrif\w*|trembl\w*|shiver\w*|cowers?|panic\w*)\b', 'scared'),
    (r'\b(angr\w*|furious\w*|glar(?:es?|ing)|scowl\w*|frustrat\w*|annoy\w*|growl\w*|huffs?)\b', 'angry'),
    (r'\b(lov(?:e|es|ing|ingly)|affection\w*|ador(?:es?|ing\w*)|hugs?|kiss\w*|tender\w*|heart|warmly|blush\w*)\b', 'love'),
    (r'\b(laugh\w*|giggl\w*|chuckl\w*)\b', 'laugh'),
    (r'\b(excit\w*|thrill\w*|bounc\w*|dances?|dancing|cheers?|eager\w*)\b', 'excited'),
    (r'\b(surpris\w*|gasp\w*|startl\w*|amaz\w*|awed?|wide[- ]eyed|shock\w*)\b', 'surprised'),
    (r'\b(sad\w*|sob(?:s|bing)?|weep\w*|wail\w*|whimper\w*|cr(?:y|ies|ying)|tear(?:s|y)|frown\w*|droop\w*|sniff\w*|sorry|apolog\w*|lonely|hurt)\b', 'sad'),
    (r'\b(worr\w*|nervous\w*|anxious\w*|concern\w*)\b', 'worried'),
    (r'\b(happ\w*|smil\w*|grin\w*|beam\w*|joy\w*|delight\w*|glee\w*|proud\w*)\b', 'happy'),
    (r'\b(curious\w*|tilts? (?:his |her |its |my )?head|intrigu\w*|puzzl\w*|confus\w*|thoughtful\w*|ponder\w*)\b', 'curious'),
    (r'\b(calm\w*|relax\w*|peaceful\w*|neutral)\b', 'calm'),
)]
# the words of a sentence: only clear cases
_SAID = [(re.compile(p, re.I), m) for p, m in (
    (r"\b(i(?:'m| am) (?:so |really |a little |a bit )?(?:scared|afraid of|afraid|frightened|terrified)|that(?:'s| is) (?:so )?"
     r"(?:scary|terrifying|creepy)|scares me|help me)\b", 'scared'),
    (r"\b(i(?:'m| am) (?:so |really |a little |a bit )?(?:angry|furious|mad at|annoyed|frustrated)|i hate|makes me (?:so )?"
     r"(?:mad|angry|furious)|how dare|that(?:'s| is) not fair)\b", 'angry'),
    (r"\b(love you|i love|i adore|adore you|my (?:love|dear|darling|sweetheart)|sweet of you|mean(?:s)? the world|aww+|hold (?:him|you)"
     r"|miss(?:ed)? you)\b", 'love'),
    (r"\b(ha(?:ha)+|hehe+|lol|that(?:'s| is) (?:so )?(?:funny|hilarious)|hilarious|just kidding)\b", 'laugh'),
    (r"\b(wow|whoa|woah|oh my|no way|unbelievable|i can't believe|what a surprise)\b", 'surprised'),
    (r"\b(i(?:'m| am) (?:so |really )?excited|can't wait|let's go|let's do (?:it|this)|yay|woo ?hoo|hooray)\b", 'excited'),
    (r"\b((?:i(?:'m| am) )(?:so |really )?(?:sorry|sad|lonely)|unfortunately|makes me sad|that(?:'s| is) (?:so |too )?(?:sad|bad)|oh no)\b", 'sad'),
    (r"\b(i(?:'m| am) (?:a little |a bit |so )?(?:worried|nervous)|worries me|be careful|be safe)\b", 'worried'),
    (r"\b(great|wonderful|awesome|fantastic|glad|happy|congrat\w*|lovely|perfect|good morning|welcome back|it worked)\b", 'happy'),
)]
_NOT = re.compile(r"(?:\bnot|n't|\bnever|\bno longer|\bwithout)\s+(?:\w+\s+){0,2}$", re.I)


def _first(table, text):
    for rx, name in table:
        for m in rx.finditer(text):
            if not _NOT.search(text[:m.start()]) and not re.search(r"\b(?:not|never)\b", m.group(0), re.I) or name == 'angry' and 'not fair' in m.group(0).lower():
                return name
    return None


def felt(feelings):
    """The mood her own *feelings* name, or None."""
    return next((m for m in (_first(_FELT, str(f)) for f in feelings or []) if m), None)


def mood(text, feelings, before=None):
    """The mood of one sentence; `before` = the one shown earlier in this reply."""
    got = felt(feelings)
    if got:
        return got
    t = str(text or '').replace('\u2019', "'")
    got = _first(_SAID, t)
    if got:
        return got
    if before and before not in ('calm', 'curious'):
        return before                                 # the same reply goes on in the same mood
    return 'curious' if t.rstrip(' "\')').endswith('?') else 'calm'


def levels(pcm, rate):
    """Loudness of S16LE mono sound, one number 0-1 for every STEP_S."""
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    n = max(1, int(rate * STEP_S))
    if not len(a):
        return []
    a = np.pad(a, (0, -len(a) % n)).reshape(-1, n)
    rms = np.sqrt((a ** 2).mean(axis=1))
    top = float(np.percentile(rms, 90))
    if top < 30:
        return [0.0] * len(rms)
    return [round(float(x), 3) for x in np.clip(rms / top, 0, 1) ** 1.5]


class Glow:
    def __init__(self, robot):
        self.robot = robot
        self.lock = threading.Lock()
        self.queue = []                               # (start, mood, levels)
        self.ends = 0.0                               # his speaker is busy until then (its sentences play back to back)
        self.running = False
        self.gen = 0
        self.mood = None                              # the mood of this reply so far
        self.felt = None                              # the feeling she named herself in this reply
        self.sent = self.got = 0                      # light messages sent and answered, for the log
        self.bad = ''

    def new_reply(self):
        self.mood = self.felt = None

    def answer(self, msg):
        if msg.get('ok'):
            self.got += 1
        else:
            self.bad = str(msg.get('error'))

    def stop(self):
        """Cut off, or the wake word was heard: nothing more from the sentences sent so far."""
        with self.lock:
            self.gen += 1
            self.queue, self.ends = [], 0.0

    def say(self, name, lv):
        """A sentence goes to his speaker now; its light starts when its sound does."""
        if self.robot.ring_on is False or not lv:
            return
        with self.lock:
            start = max(time.time() + START_S, self.ends)
            self.ends = start + len(lv) * STEP_S
            self.queue.append((start, name, lv))
            if self.running:
                return
            self.running = True
            gen = self.gen
        threading.Thread(target=self._run, args=(gen,), daemon=True, name='jibo-ring-talk').start()

    def _may(self):
        r = self.robot
        t = r.hub.test
        return r.alive and r.ring_on is not False and time.time() >= r.ring_until and not (t and t.get('key') == r.key)

    def _run(self, gen):
        r, fresh = self.robot, True
        try:
            while True:
                with self.lock:
                    if gen != self.gen:
                        gen, fresh = self.gen, True   # cut off: go on only with what came after it
                    if not self.queue:
                        self.running = False
                        break
                    start, name, lv = self.queue.pop(0)
                rgb, floor, shakes = MOODS[name]
                first = True
                while gen == self.gen:
                    i = int((time.time() - start) / STEP_S)
                    if i >= len(lv):
                        break
                    if i >= 0:
                        if not self._may():
                            fresh = True
                        else:
                            k = floor + (1 - floor) * lv[i]
                            if shakes:
                                k *= random.uniform(0.35, 1.0)
                            left = len(lv) * STEP_S - (time.time() - start)
                            self.sent += 1
                            r.send({'id': 'glow', 'type': 'light', 'effect': 'color', 'rgb': [round(c * k, 3) for c in rgb],
                                    'seconds': round(max(0.2, left + 0.1), 2), 'recolor': not (fresh or first)})
                            fresh = first = False
                    time.sleep(max(0.01, start + (max(i, -1) + 1) * STEP_S - time.time()))
            time.sleep(0.3)                           # the last answers
            if self.sent:
                logger.info(f"[JIBO] {r.friendly}: the ring blinked with his voice: {self.got} of {self.sent} lights "
                            f"set on the robot" + (f", refused: {self.bad}" if self.bad else ''))
                self.sent, self.got, self.bad = 0, 0, ''
        except Exception as e:                        # he left, or the line broke: the ring fades by itself
            logger.info(f"[JIBO] {r.friendly}: the ring stopped following his voice: {e}")
            with self.lock:
                self.running, self.queue = False, []


def speak(robot, text, feelings):
    """Choose the mood of the next sentence (device_driver._speak then calls glow.say with its sound)."""
    g = robot.glow
    g.felt = felt(feelings) or g.felt
    if g.felt and g.felt not in ('calm', 'curious'):
        name = g.felt                                 # what she says she feels holds: an angry 'congrats' stays red
    else:
        name = mood(text, feelings, g.mood)
    if name != (g.mood or 'calm'):
        logger.info(f"[JIBO] {robot.friendly}: the ring shows {name}")
    g.mood = name
    return name

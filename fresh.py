"""His thoughts stay new (user 2026-12-16; in half an hour alone he said "A gentle moment, and I'm right here for it" 30
times, and the same draped sheet kept its secret in most thoughts: the AI copies its own earlier ones from the chat).

Only for what he murmurs on his own (curious.py), never in a conversation:
  hint()   before a thought: another way of thinking each time, and what he has talked about enough
  keep()   while he speaks it (hooks/speech.py, device_driver.py): sentences he said before, and talk about his own
           turning and holding still, are not spoken. Nothing left = he keeps it to himself
  same()   the view has not changed since he last looked there: no thought needed (he looks on)
"""
import io
import logging
import random
import re
import time

from . import privacy

logger = logging.getLogger('plugins.jibo')

REMEMBER_S = 2 * 3600
SAME_S = 900                    # the same view within this time is nothing new
SPEAK_ANYWAY_S = 150            # but he is not silent longer than this
SAME_DIFF = 7.0                 # mean difference of two small grey pictures (0-255): below = the same view
ALIKE = 0.6                     # this share of a sentence's words in one earlier sentence = said before
WORN = 3                        # a pair of words used in this many thoughts is worn out

ANGLES = [
    "Wonder about one small detail you have never mentioned: how it works, or how it got there.",
    "Ask yourself a question you would really like answered, about something you see.",
    "Remember something you and the person talked about, and say what you make of it now.",
    "Make a small joke about something you see.",
    "Imagine what one thing here would say if it could talk.",
    "Notice what is different from before: the light, something moved, someone gone.",
    "Say something you would like to try or learn next, and why.",
    "Guess what the person might do next, or what they would need.",
    "Think of one surprising fact about something you see.",
    "Compare one thing you see to something from far away or long ago.",
]
_MOVING = re.compile(
    r"\bi(?:['\u2019]ll| will|['\u2019]m going to|['\u2019]m just| can just)?\s+(?:just\s+|gently\s+|simply\s+)*"
    r"(?:turn(?:ing)?|settl(?:e|ing)|hold(?:ing)?|stay(?:ing)?|eas(?:e|ing)|swing(?:ing)?|head(?:ing)?|sit(?:ting)?|rest(?:ing)?|keep(?:ing)?)\b"
    r".{0,60}\b(?:home|still|quiet|hush|here|back|company|stillness|peace)\b|\bright here for it\b", re.I)
_STOP = set("the and that this with just its it's for are was were still from over here there there's right into some all his her him "
            "they them their you your have has had not but what when like been being about down back other than then out off too very "
            "can could would will i'll i'm it'd let i've one little big".split())


_WHOLE = {}                     # stem -> the word as he said it, for hint()


def _words(text):
    out = []
    for w in re.findall(r"[a-z0-9'\u2019-]+", str(text or '').lower()):
        for p in w.replace('\u2019', "'").split('-'):
            p = re.sub(r"'(s|ll|re|ve|d|m)$", '', p)
            if len(p) > 2 and p not in _STOP:
                stem = re.sub(r'(ing|ed|es|s)$', '', p) if len(p) > 4 else p
                _WHOLE[stem] = p
                out.append(stem)
    return out


def _past(robot):
    now = time.time()
    robot.thoughts = [t for t in robot.thoughts if now - t['at'] < REMEMBER_S][-120:]
    return robot.thoughts


def _pairs(words):
    return {(a, b) for a, b in zip(words, words[1:]) if a != b}


def stale(robot, sentence):
    """Why this sentence is not worth saying again, or ''."""
    if _MOVING.search(sentence):
        return 'his own moving'
    w = _words(sentence)
    if len(set(w)) < 2:
        return ''
    past, pairs, used = _past(robot), _pairs(w), {}
    for t in past:
        if len(t['set'] & set(w)) / min(len(set(w)), max(3, len(t['set']))) >= ALIKE:
            return 'said before'
        for p in pairs & t['pairs']:
            used.setdefault(p, set()).add(t['n'])        # in how many different thoughts
    worn = [p for p, n in used.items() if len(n) >= WORN]
    return f"worn out: {' '.join(worn[0])}" if worn else ''


def keep(robot, text):
    """The sentences of `text` that are new; they count as said from now on."""
    out = []
    for s in re.split(r'(?<=[.!?\u2026])\s+', str(text or '').strip()):
        if not s:
            continue
        why = stale(robot, s)
        if why:
            logger.info(f"[JIBO] {robot.friendly}: not murmured again: {privacy.words(s[:70] + ' (' + why + ')', robot)}")
            continue
        out.append(s)
        w = _words(s)
        if w:
            robot.thoughts.append({'at': time.time(), 'n': robot.thought_n, 'set': set(w), 'pairs': _pairs(w), 'text': s})
    return ' '.join(out)


def thinking(robot):
    """He is murmuring to himself right now (a greeting is said to someone)."""
    return bool(robot.curious_turn and robot.murmur)


def hint(robot):
    """What goes with the next thought: a way of thinking, and what is worn out."""
    robot.thought_n += 1
    past = _past(robot)
    angle = random.choice([a for a in ANGLES if a not in robot.angles[-4:]])
    robot.angles = (robot.angles + [angle])[-4:]
    count = {}
    for t in past:
        for p in t['pairs']:
            count.setdefault(p, set()).add(t['n'])
    worn = [' '.join(_WHOLE.get(x, x) for x in p) for p, n in sorted(count.items(), key=lambda x: -len(x[1])) if len(n) >= 2][:8]
    last = [t['text'][:90] for t in past[-2:]]
    return (f" (This time: {angle}"
            + (" You have talked enough about: " + '; '.join(worn) + '.' if worn else '')
            + (" You just said: " + ' / '.join(last) if last else '')
            + " Say something new in new words, or answer with nothing at all. Do not move him, and do not talk about turning, going "
              "home, holding still or the quiet.)")


def _small(jpeg):
    from PIL import Image
    import numpy as np
    a = np.asarray(Image.open(io.BytesIO(jpeg)).convert('L').resize((32, 18)), dtype=np.float32)
    return a - a.mean()                                  # a cloud before the sun is not a new view


def same(robot, jpeg):
    """Is this what he saw there last time, with nothing changed, and did he say something a short while ago?"""
    try:
        import numpy as np
        now, pic, yaw, pitch = time.time(), _small(jpeg), int(robot.pose.get('yaw') or 0), int(robot.pose.get('pitch') or 0)
        views = [v for v in robot.views if now - v[0] < SAME_S]
        near = [v for v in views if abs((v[1] - yaw + 180) % 360 - 180) <= 4 and abs(v[2] - pitch) <= 4]
        diff = min((float(np.abs(v[3] - pic).mean()) for v in near), default=None)
        robot.views = ([v for v in views if not any(v is x for x in near)] + [(now, yaw, pitch, pic)])[-30:]
        return diff is not None and diff < SAME_DIFF and bool(robot.thoughts) and now - robot.thoughts[-1]['at'] < SPEAK_ANYWAY_S
    except Exception as e:
        logger.debug(f"[JIBO] view not compared: {e}")
        return False

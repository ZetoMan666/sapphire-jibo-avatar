"""The photo he took, full size under the AI's answer (2.46.0, 2026-12-16).

User 2026-12-16: "it has trouble showing images on her console". Asked for a picture, the AI saved it or described it and
said "There you go", but the photo was only a small thumbnail on the person's own message. Now words that ask to be SHOWN
his view, or to take a picture, put that photo in the chat under the answer:
  talk.py / look.py   keep() the picture that goes with those words
  hooks/photo.py      post_llm: under() stores it in the chat and adds Sapphire's own picture marker to the answer. The
                      marker is never spoken and never in the AI's copy of the chat (core/ui_markers.py).
Looking for something ("find the dog and show me a picture"): only the picture where the AI says *found*.
"""
import logging
import re
import time

logger = logging.getLogger('plugins.jibo')

KEEP_S = 300                    # an answer later than this is not about that picture any more
_PIC = r"(?:pictures?|photos?|pics?|selfies?|snapshots?|images?)"
_SHOWN = re.compile(
    r"\b(?:show|send|give) (?:me|us)\b.{0,30}\bwhat (?:you(?:['\u2019]?(?:re|ve|d))?|your (?:eyes?|camera)|jibo|he|she)\b.{0,15}\b(?:see(?:s|n|ing)?|saw|look(?:s|ing|ed)?)\b"
    r"|\blet (?:me|us) see what (?:you|your)\b"
    r"|\b(?:show|send|give) (?:me|us) (?:a |an |the |that |this |your |another |one more |some )?(?:\w+ )?" + _PIC + r"\b"
    r"|\b(?:take|snap|shoot|grab|get) (?:me |us )?(?:a|an|another|one more|one|some|the|our|my) (?:\w+ ){0,2}?" + _PIC + r"\b"
    r"|\b(?:take|snap) (?:pictures|photos)\b"
    r"|\b(?:put|show) (?:it|that|the (?:picture|photo)|what you(?:['\u2019]?re)? see(?:ing)?) (?:up )?(?:on|in) (?:the|my|your) (?:screen|monitor|chat|console)\b", re.I)
# "don't take a picture", "did you take a picture?", "let me take a picture": nobody asks him for one
_NOT = re.compile(
    r"\b(?:don['\u2019]?t|do not|never|stop|did|didn['\u2019]?t|have|had|has)(?: (?:you|he|she|they|we|i))?(?: \w+)? (?:show|send|give|take|snap|shoot|grab|get|put)\b"
    r"|\b(?:let me|let us|let['\u2019]?s|i['\u2019]?ll|i will|i['\u2019]?m (?:going to|gonna)|i (?:want|need|have) to|i['\u2019]?d like to|(?:can|may|could|should) i|i can|i could) "
    r"(?:just )?(?:take|snap|shoot|grab|get)\b", re.I)


def wants(words):
    """Do these words ask for his own picture to be shown?"""
    w = ' '.join(str(words or '').split())
    return bool(_SHOWN.search(w)) and not _NOT.search(w)


def keep(robot, words, jpeg, find=False):
    """This picture goes under the answer to these words."""
    robot.show_pic = {'words': ' '.join(str(words).split())[:300], 'jpeg': jpeg, 'at': time.time(), 'find': bool(find)}


def tell(robot, there):
    """One line for the AI, so that it says what is true (hooks/body.py)."""
    now = time.time()
    before = robot.hint[0] + ' ' if robot.hint and now - robot.hint[1] < 60 else ''
    robot.hint = (before + ("They asked to be shown a picture: this one appears in the chat under your answer by itself, no tool is needed "
                            "for that. Say in one short sentence that it is on the screen and what is in it." if there else
                            "They asked to be shown a picture, but the camera gave none this time: say so, do not claim one."), now)


def under(hub, said_to_her, answer, chat):
    """The answer with the picture under it. The answer itself when there is none for it."""
    words = ' '.join(str(said_to_her or '').split())
    if not str(answer or '').strip():
        return answer
    for robot in list(hub.robots.values()):
        p = getattr(robot, 'show_pic', None)
        if not p:
            continue
        if time.time() - p['at'] > KEEP_S:
            robot.show_pic = None
            continue
        if p['words'] not in words:
            continue
        robot.show_pic = None                   # one answer, one picture
        if p['find'] and not re.search(r'\*\s*(?:found|got it|there (?:he|she|it) is)\b', answer, re.I):
            return answer
        from core import images
        handle = images.stash(p['jpeg'], 'image/jpeg', visible=False, chat_name=chat or None)
        logger.info(f"[JIBO] {robot.friendly}: the photo is in the chat under the answer ({len(p['jpeg']) // 1024} KB)")
        from . import screen
        screen.show(robot, [p['jpeg']], 'the photo you asked to see')
        return f"{answer.rstrip()}\n\n<<IMG::tool:{handle[4:]}>>"
    return answer

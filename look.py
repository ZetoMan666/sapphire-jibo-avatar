"""Look, see, judge, look again (user 2026-12-15: "The robot continues to forget to look, then update its vision, then
re-evaluate and repeat or keep looking to solve the question or problem").

The AI's *looks down* moved him AFTER its answer and the turn was over: it never saw what was there and made it up. So
the plugin runs the loop, whatever tools the chat has:
  1. words that ask him to look get a fresh picture, taken after the move those words asked for has ended (talk.py)
  2. the AI answers; *found* = done. A move in its answer, or *not yet* (or words that say so) = go on
  3. the plugin lets the move end (or makes the next one itself), takes a new picture, and asks again with the question
Until found, or FIND_STEPS looks (one full circle), or the wake word is heard.
Pets and things on the floor: he looks down first and goes around like that (user 2026-12-16: "find my dog"). While he
looks for something no gesture lifts his head again (hub.perform).
Only the plugin steers a search, always the same way around (log 2026-12-16 10:19: the AI turned left, right, left, right).
An unfinished search is kept (talk.hunt): "turn left some more" or "keep looking" goes on with it from where he stopped.
"""
import base64
import logging
import re
import time

from . import privacy, showpic, sight

logger = logging.getLogger(__name__)

FIND_STEPS = 8                  # 8 looks of 45 degrees = once around
LOOK_STEPS = 3                  # "look left": go on this often while the AI keeps looking further by itself
SETTLE_S = 0.5                  # after a move, before the picture

_ASKS = re.compile(r"\b(look(?:ing)?|see|show me|check|picture|photo|watch|find|search|scan|hunt|sweep|spot|locate|where(?:'s| is| are)?|"
                   r"turn(?:ing)?|image)\b", re.I)
_NOT_EYES = re.compile(r"\b(light|ring|volume|music|look up (?:the|how|what|who|when|a(?! (?:little|bit|lot|tad))|an|some(?! more)|information|info)|"
                       r"look forward to|looks? like a lot|turns? out|where (?:are|were|do|did) you|(?:way|how) you look|stop (?:looking|watching))\b", re.I)
_FIND = re.compile(r"\b(find|search|locate|spot|hunt|(?:scan|sweep)\b.{0,40}\bfor|look(?:ing)? (?:around )?for|where(?:'s| is| are)|(?:if|until|till|til|when|do|"
                   r"can|could|should|can't|don't) you (?:can |could |do )?(?:see|find|spot)|you should see|until|till|"
                   r"go check|check (?:it|that|them) out|get a (?:better|good) look|look at (?!me\b|that\b|this\b|it\b|you\b))", re.I)
_WHAT = re.compile(r"\bwhat (?:do|can|did|are) you (?:see|seeing|looking)", re.I)
_PERSON = re.compile(r"\b(?:see|find|spot|face|facing|reach|(?:look|search|hunt)(?:ing)? (?:around )?for)\s+(?:me|my face|a face|someone|somebody|anyone|a person|people|"
                     r"us)\b(?!(?<=\bme)\s+(?:the|an?|my|your|our|that|this|those|some\w*|one|another)\b)", re.I)            # not him/her/them: "find the dog, look down to find her" is a dog (2026-12-16)
_LOW = re.compile(r"\b(dogs?|dogg(?:y|ie)|pupp(?:y|ies)|cats?|kitt(?:y|en)s?|pets?|floor|ground|carpet|rug|under|look(?:ing)? down|shoes?|slippers?|toys?)\b", re.I)
_UNTIL = re.compile(r"\b(?:until|till|til)\b.{0,25}\b(?:see|find|spot|reach|get to|face)\b\s*(?:a|an|the|my|your|our)?\s*\w+", re.I)
_NO = re.compile(r"\b(?:not yet|no sign|not seeing|(?:do|did|could|ca)(?:n't| not) (?:quite )?(?:see|spot|find|tell|make out)|cannot "
                 r"(?:see|find|tell)|haven't (?:found|spotted)|not sure (?:if|that|whether)|still (?:looking|searching|turning)|keep "
                 r"(?:looking|going|turning|searching)|no \w+ (?:here|anywhere|in (?:this|the) (?:shot|picture|view))|isn't (?:here|there)|"
                 r"nothing (?:here|there|on|in|but|yet|that)|no luck|keep (?:sweeping|scanning|hunting)|"
                 r"let me (?:look|turn|check|try|get|take))\b", re.I)


def wants_look(words):
    w = str(words or '')
    return bool(_ASKS.search(w)) and not _NOT_EYES.search(w)


def is_find(words):
    w = str(words or '').replace('\u2019', "'")
    return bool(_FIND.search(w)) and not _WHAT.search(w) and not _PERSON.search(w)


def is_thing(words):
    """'keep turning left until you see the dog': a thing only the pictures can find, not a face."""
    w = str(words or '')
    return bool(_UNTIL.search(w)) and not _PERSON.search(w)


def task(words, row, chat):
    """What the talk keeps while the person's words are being looked into, or None."""
    if not wants_look(words):
        return None
    find = is_find(words)
    side = 'right' if re.search(r'\bright\b', words, re.I) and not re.search(r'\bleft\b', words, re.I) else 'left'
    low = bool(find and _LOW.search(words))
    return {'low': low, 'ask': ' '.join(str(words).split())[:300], 'row': row, 'chat': chat, 'find': find, 'side': side, 'n': 0,
            'most': FIND_STEPS + low if find else LOOK_STEPS, 'at': time.time(), 'stop': False}


FIND_LINE = ("\n(Look for it only in this picture. If you see it, begin with *found* and say where. If not, answer only *not yet* and at "
             "most four words: Jibo then turns on by himself and you get the next picture. No moves, no tools, no questions.)")
HUNT_S = 180                    # "further left" still means the thing he was looking for
DOWN_DEG = -25                  # as low as this he sees the floor
_ON = re.compile(r"\b(?:keep (?:on )?(?:looking|going|searching|turning|trying|hunting|scanning|moving)|go on|continue|carry on|(?:look|try|search|check) "
                 r"(?:again|further|more|around|everywhere)|further|(?:some|a (?:bit|little)) more|other (?:way|side|direction))\b", re.I)


def hunt_on(robot, words, cmd):
    """Words that push an unfinished search on: (the search, the move to go on with), else None."""
    h, w = robot.talk.hunt, str(words or '')
    if not h or time.time() - h['left_at'] > HUNT_S or is_find(w) and not is_thing(w) and not _ON.search(w) or _WHAT.search(w) or _PERSON.search(w):
        return None
    moves = cmd and (cmd[0] in ('turn', 'again', 'search', 'seq') or cmd[0] == 'look' and cmd[1] in ('left', 'right', 'up', 'down'))
    if not moves and (cmd or not _ON.search(w)):
        return None
    m = re.search(r'\b(left|right)\b', w, re.I)
    side = m.group(1).lower() if m else {'left': 'right', 'right': 'left'}[h['side']] if re.search(r'\bother\b', w, re.I) else h['side']
    s = {k: h[k] for k in ('ask', 'find')}
    s.update(low=h['low'] or bool(re.search(r'\bdown\b|\bfloor\b', w, re.I)), side=side, n=0, most=FIND_STEPS, at=time.time(), stop=False)
    up = re.search(r'\bup\b', w, re.I)
    if up:
        s['low'] = False
    return s, ('seq', ([('look', 'up')] if up else lower(h['pose']) if s['low'] else []) + ([('look', side)] if m or not up else []))


def lower(pose):
    """The moves that bring his eye down to the floor."""
    p = int((pose or {}).get('pitch') or 0)
    return [('look', 'down')] * (0 if p <= DOWN_DEG else 1 if p <= -10 else 2)


def keep_hunt(talk, found=False):
    """A search ends: remembered unless it was found."""
    s = talk.seek
    if s and s['find']:
        talk.hunt = None if found else dict(s, pose=dict(talk.robot.pose), left_at=time.time())


def glance(words, row, chat, kind):
    """One picture goes with these words and no search: kept only so that the AI can ask to look closer at it."""
    return {'low': False, 'ask': ' '.join(str(words).split())[:300], 'row': row, 'chat': chat, 'find': False, 'side': 'left', 'n': 0,
            'most': 0, 'at': time.time(), 'stop': False, 'sharp': sight.sharp(kind)}


def closer(robot, s):
    """The AI said *looks closer* about a picture that was not the close one already."""
    return not s.get('sharp') and any(at >= s['at'] - 0.5 and sight.CLOSER.search(t) for at, t in robot.feelings)


def begin(robot, s):
    """A turn of this task starts now: what the AI says and does from here on is its answer to this picture."""
    s['at'] = time.time()
    robot.said, robot.feelings, robot.acted = [], [], []


def found(robot, since=0.0):
    """Did the AI say it found it? Its last word counts: "*found* ... *not yet*" is not found."""
    said = [t.lower().strip(' .!') for at, t in robot.feelings if at >= since]
    said = [t for t in said if re.match(r'(found|got it|there (?:he|she|it) is|not (?:yet|found|here))\b', t)]
    return bool(said) and not said[-1].startswith('not')


def verdict(robot, s):
    """'closer' (a detailed picture of the same) | 'done' | 'moved' (the AI looks somewhere new itself) | 'sweep' (not found, and it forgot to move)."""
    if not s or s['stop']:
        return 'done'
    if closer(robot, s):
        return 'closer'
    if s['n'] >= s['most']:
        return 'done'
    marks = [t.lower().strip(' .!') for at, t in robot.feelings if at >= s['at'] - 0.5]
    if found(robot, s['at'] - 0.5):
        return 'done'
    if not s['find'] and robot.ai_moved_at >= s['at']:
        return 'moved'
    if s['find'] and (any(re.match(r'(not (?:yet|found|here)|still|keeps?|nothing)\b', t) for t in marks)
                      or robot.tool_moved_at >= s['at']          # moved with its tool, and did not say *found*
                      or _NO.search(' '.join(robot.said).replace('\u2019', "'"))):
        return 'sweep'
    return 'done'


def settled(robot, gen=None, timeout=15):
    """Wait until his moves are over, so the picture is of where he looks now."""
    gen, t_end = robot.move_gen if gen is None else gen, time.time() + timeout
    while robot.move_done < gen and robot.alive and time.time() < t_end:
        if robot.searching():                # "turn to face me" with no face in view: step by step, up to a full circle
            return False
        time.sleep(0.05)
    time.sleep(SETTLE_S)
    return True


def pictures(hub, robot, kind='quick'):
    jpeg = hub.picture(robot, kind)
    from . import screen
    screen.saw(robot, jpeg)                  # "show me that" right after: what he saw
    return [{'type': 'image', 'data': base64.b64encode(jpeg).decode('ascii'), 'media_type': 'image/jpeg'}] if jpeg else None


def words_for(robot, s):
    last = s['n'] >= s['most']
    faces = robot.pose or {}
    where = f"{abs(int(faces.get('yaw') or 0))} degrees {'left' if (faces.get('yaw') or 0) >= 0 else 'right'} of home"
    up = int(faces.get('pitch') or 0)
    where += f", {abs(up)} degrees {'up' if up > 0 else 'down'}" if abs(up) >= 5 else ''
    t = (f"Your eye moved and this is a NEW picture of what it sees now (facing {where}). Forget the earlier pictures. "
         f"They asked: \"{s['ask']}\" ")
    if s.get('sharp'):
        t = (f"This is a NEW, detailed picture of the same view from your closer, sharper camera. Take your time and look at it carefully: "
             f"read what is written, notice the small things. They asked: \"{s['ask']}\" ")
        if not s['find'] or last:
            return t + ("Begin with *found* and answer in one or two short sentences. Say only what you can really see; if it is still "
                        "not clear, say so honestly. This is as close as you can see: do not look closer again.")
    if last:
        return t + ("This was the last look. Begin with *found* and say what you see if it is here; if not, say honestly in one "
                    "short sentence that you could not find it. Do not move any more.")
    if s['find']:
        return t + ("If you see it here, begin with *found* and say where in one short sentence. If not, answer only *not yet* and at "
                    "most four words: he turns on by himself. No moves, no tools, no questions. Say only what is in this picture.")
    return t + ("If this picture answers it, begin with *found* and say what you really see in one short sentence, without a move. "
                "If not, begin with *not yet*, say three or four words, and add one move to look somewhere new: *looks left*, "
                "*looks right*, *looks up* or *looks down*. Say only what is in this picture.")


def go_on(talk):
    """After an answer has been spoken: the next look of this task. True when another turn was started."""
    robot, s = talk.robot, talk.seek
    hub = robot.hub
    what = verdict(robot, s)
    opts = robot.options or {}
    if what == 'done' or hub is None or opts.get('camera_enabled') is False or what != 'closer' and opts.get('body_enabled') is False:
        if s and s['n']:
            logger.info(f"[JIBO] {robot.friendly}: looked {s['n']} more time(s) for: {privacy.words(s['ask'], robot, 60)}"
                        + (' (stopped by the wake word)' if s['stop'] else ''))
        keep_hunt(talk, found=found(robot))
        talk.seek = None
        return False
    from core.devices import voice
    if what == 'sweep':
        steps = lower(robot.pose) if s['low'] else []        # on the floor: down first, then around
        if not hub.motion.start(robot, ('seq', steps) if steps else ('look', s['side']), 'still looking'):
            talk.seek = None
            return False
    talk.show('thinking')
    if what != 'closer':
        settled(robot)
    images = pictures(hub, robot, 'detail' if what == 'closer' else 'quick')
    if s['stop'] or talk.state != 'busy' or not images or not voice._take_slot(s['row']['id']):
        logger.info(f"[JIBO] {robot.friendly}: stops looking for: {privacy.words(s['ask'], robot, 60)} ({'the wake word' if s['stop'] else 'no picture' if not images else 'busy'})")
        keep_hunt(talk)
        talk.seek = None
        return False
    s['n'] += what != 'closer'
    s['sharp'] = what == 'closer'            # a new view may be looked at closely again
    talk.busy_since = time.time()
    begin(robot, s)
    if s.get('show'):                        # they asked to be shown: this newer picture goes under this answer
        showpic.keep(robot, s['ask'], base64.b64decode(images[0]['data']), s['find'])
    logger.info(f"[JIBO] {robot.friendly}: look {s['n']} of at most {s['most']}: a new picture, facing {robot.pose} ({what})")
    try:
        voice._spawn(voice._turn, s['row'], s['chat'], words_for(robot, s), None,
                     f"[Jibo's eye, look {s['n']}: not the person speaking. Your reply is spoken aloud by itself.]", False, images)
    except Exception:
        voice._free_slot(s['row']['id'])
        raise
    return True

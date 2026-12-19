"""Feelings -> Jibo's own actions (v2 step 9, 2026-12-11).

A feeling is a stage direction the AI wrote ("*light ring pulses warm amber*"), never spoken (hooks/speech.py,
device_driver._without_feelings). First action: a feeling about the LIGHT RING plays on his ring for a few seconds
(user 2026-12-11: "no light ring action on the robot"). Words, not a model: a colour named in it, and how it moves:
  pulses / breathes / throbs        -> glow (breathing)
  flickers / twinkles / sparkles    -> flicker
  rainbow / cycles / shifts colors  -> rainbow
  anything else                     -> a steady colour
Only when the feeling names the ring or light (ring, light, glow, LED) and a colour or rainbow.

v2 step 10 (2026-12-11, user: "add animation eye movement to match spoken responses, also allow motor movements from
those actions"): every other feeling maps by its words to ONE of his own library moves (FEELING_MOVES): a gesture
from gestures.py (body and eye, starts and ends at rest) or an eye-only expression (expressions.eye_move). And each
spoken sentence may get an eye expression from its own words (sentence_eye). Nothing here plans a motor move: only
names of Jibo's built-in animations.
"""
import re

RING_S = 4                    # how long a ring feeling shows before it fades

# colour words, longest first where one contains another ("warm amber" before "amber")
COLOURS = [
    ('warm white', (1.0, 0.75, 0.45)), ('soft white', (0.9, 0.85, 0.75)), ('white', (1.0, 1.0, 1.0)),
    ('warm amber', (1.0, 0.5, 0.05)), ('amber', (1.0, 0.55, 0.0)), ('orange', (1.0, 0.35, 0.0)),
    ('gold', (1.0, 0.7, 0.05)), ('golden', (1.0, 0.7, 0.05)), ('yellow', (1.0, 0.85, 0.0)),
    ('red', (1.0, 0.0, 0.0)), ('crimson', (0.85, 0.0, 0.1)), ('scarlet', (1.0, 0.1, 0.0)),
    ('pink', (1.0, 0.3, 0.6)), ('rose', (1.0, 0.25, 0.45)), ('magenta', (1.0, 0.0, 0.8)),
    ('purple', (0.55, 0.0, 1.0)), ('violet', (0.45, 0.0, 1.0)), ('lavender', (0.7, 0.5, 1.0)),
    ('soft blue', (0.2, 0.45, 1.0)), ('light blue', (0.35, 0.65, 1.0)), ('sky blue', (0.35, 0.7, 1.0)),
    ('blue', (0.0, 0.3, 1.0)), ('teal', (0.0, 0.75, 0.7)), ('turquoise', (0.0, 0.85, 0.75)),
    ('cyan', (0.0, 0.85, 1.0)), ('aqua', (0.0, 0.9, 0.9)), ('green', (0.0, 1.0, 0.1)), ('lime', (0.5, 1.0, 0.0)),
    ('emerald', (0.0, 0.8, 0.35)), ('silver', (0.75, 0.8, 0.9)),
]
_RING = re.compile(r'\b(ring|light|lights|glow|glows|glowing|led|leds)\b', re.I)
_PULSE = re.compile(r'\b(puls\w*|breath\w*|throb\w*|beat\w*|fad\w* in and out)\b', re.I)
_FLICKER = re.compile(r'\b(flicker\w*|twinkl\w*|sparkl\w*|shimmer\w*|flash\w*)\b', re.I)
_RAINBOW = re.compile(r'\b(rainbow\w*|cycl\w*|shift\w* (through )?colou?rs|all colou?rs)\b', re.I)
_DIM = re.compile(r'\b(dim\w*|soft\w*|faint\w*|gentl\w*)\b', re.I)


def ring_action(text):
    """The light message for a ring feeling, or None when it is not one."""
    t = str(text or '')
    if not _RING.search(t):
        return None
    if _RAINBOW.search(t):
        return {'type': 'light', 'effect': 'rainbow', 'period': 4, 'seconds': RING_S + 2}
    low = t.lower()
    rgb = None
    for word, c in COLOURS:
        if re.search(r'\b' + re.escape(word) + r'\b', low):
            rgb = c
            break
    if rgb is None:
        return None
    if _DIM.search(t) and 'soft blue' not in low and 'soft white' not in low:
        rgb = tuple(round(x * 0.5, 3) for x in rgb)
    effect = 'glow' if _PULSE.search(t) else 'flicker' if _FLICKER.search(t) else 'color'
    return {'type': 'light', 'effect': effect, 'rgb': list(rgb), 'seconds': RING_S}


def _name():
    """The user's own name from Sapphire's settings, as one more word for "you" (*looks at Sam*); '' when not set."""
    try:
        import config
        name = str(getattr(config, 'DEFAULT_USERNAME', '') or '').split()[0].lower()
    except Exception:
        return ''
    return '|' + re.escape(name) if len(name) > 1 and name not in ('human', 'user') else ''


_NAME = _name()


# feeling words -> ('gesture', name in gestures.py) or ('eye', word in expressions.SPEECH_EYES); first match wins
FEELING_MOVES = [
    (r'\b(laugh\w*|giggl\w*|chuckl\w*)', ('gesture', 'laugh')),
    (r'\bnod\w*', ('gesture', 'yes')),
    (r'\bshak\w* (his |her |my |its )?head|\bhead ?shake', ('gesture', 'no')),
    (r'\bshrug\w*', ('gesture', 'dont_know')),
    (r'\bwav\w*.*\b(bye|goodbye|farewell)|\b(bye|goodbye|farewell)\b.*\bwav', ('gesture', 'goodbye')),
    (r'\bwav(e|es|ing)\b', ('gesture', 'hello')),
    (r'\bbow(s|ing)?\b', ('gesture', 'bow')),
    (r'\bdanc(e|es|ing)\b', ('gesture', 'dance')),
    # LOOK = his head to a spot; TURN = his whole body a step further each time (user 2026-12-11: "Look Left versus
    # Turn left"); keeps turning = a search until he sees a face; home = rest, facing forward
    (r'\b(keeps?|continues?|goes on) (turning|looking|spinning|scanning|searching)|\bturn\w*\b.{0,30}\b(until|till)\b'
     r'|\b(scans?|searches?|looks? around) (the room )?for (you|him|her|them|the person)', ('search', None)),
    (r'\b(turns?|looks?|goes|comes|swivels?|heads?)\b[\w\s]{0,12}\b(back )?(to )?(home|(the )?(center|centre|front|forward))\b'
     r'|\bfaces? forward\b|\bback to (center|centre|home|rest)\b', ('home', None)),
    (r'\b(turns?|looks?|faces?|glanc\w*|leans?|tilts?|swivels?)\b[\w\s]{0,20}\b(toward|towards|to|at|back to) '
     r'(you|him|her|them|the person|me' + _NAME + r')\b|\bfac(es|ing) (you|them|the person)\b|\bmakes? eye contact', ('look', 'you')),
    (r'\blooks? (straight )?(ahead|forward|straight)\b', ('look', 'center')),
    (r'\b(head|gaze|eyes?|looks?|glances? over)\b[\w\s]{0,15}\bleft\b', ('look', 'left')),
    (r'\b(head|gaze|eyes?|looks?|glances? over)\b[\w\s]{0,15}\bright\b', ('look', 'right')),
    (r'\blooks? (up|upward)\b|\b(head|gaze)\b[\w\s]{0,15}\b(up|upward)\b', ('look', 'up')),
    (r'\blooks? (down|downward)\b|\b(head|gaze)\b[\w\s]{0,15}\b(down|downward)\b', ('look', 'down')),
    (r'\b(turns?|spins?|rotates?|swivels?)\b[\w\s]{0,20}\baround\b', ('turn', 'around')),
    (r'\b(turns?|spins?|rotates?|swivels?)\b[\w\s]{0,20}\b(a little|a bit|slightly)\b[\w\s]{0,10}\bleft\b', ('turn', 'left little')),
    (r'\b(turns?|spins?|rotates?|swivels?)\b[\w\s]{0,20}\b(a little|a bit|slightly)\b[\w\s]{0,10}\bright\b', ('turn', 'right little')),
    (r'\b(turns?|spins?|rotates?|swivels?)\b[\w\s]{0,30}\bleft\b', ('turn', 'left')),
    (r'\b(turns?|spins?|rotates?|swivels?)\b[\w\s]{0,30}\bright\b', ('turn', 'right')),
    (r'\b(glanc\w*|eyes? dart\w*|peeks?)\b[\w\s]{0,10}\b(down|downward)\b', ('gesture', 'glance_down')),
    (r'\b(glanc\w*|eyes? dart\w*|peeks?)\b[\w\s]{0,10}\b(up|upward)\b', ('gesture', 'glance_up')),
    (r'\b(glanc\w*|eyes? dart\w*|peeks?)\b[\w\s]{0,10}\bleft\b', ('gesture', 'glance_left')),
    (r'\b(glanc\w*|eyes? dart\w*|peeks?)\b[\w\s]{0,10}\bright\b', ('gesture', 'glance_right')),
    (r'\b(looks? around|scans? the room|checks? around)', ('gesture', 'checking')),
    (r'\b(think\w*|ponder\w*|consider\w*|hmm+)\b', ('gesture', 'thinking')),
    (r'\b(listen\w*|leans? (in|forward|closer))', ('gesture', 'listening')),
    (r'\b(hides?|hiding|cowers?)\b', ('gesture', 'hide')),
    (r'\b(presents?|shows? (you|off)|ta-?da)\b', ('gesture', 'present')),
    (r'\b(proud\w*|puffs? up|stands? tall)', ('gesture', 'proud')),
    (r'\b(blush\w*|shy\w*|embarrass\w*|bashful)', ('gesture', 'embarrassed')),
    (r'\b(sigh\w* (in )?relie\w*|relie\w*)', ('gesture', 'relieved')),
    (r'\b(gasp\w*|startl\w*|surpris\w*|wide[- ]eyed|eyes widen)', ('eye', 'surprised')),
    (r'\b(scared|afraid|frighten\w*|trembl\w*|shiver\w*)', ('gesture', 'scared')),
    (r'\b(frustrat\w*|groan\w*|huff\w*)', ('gesture', 'frustrated')),
    (r'\bexcit\w*', ('gesture', 'excited')),
    (r'\b(worri\w*|nervous\w*|anxious\w*|fidget\w*)', ('eye', 'worried')),
    (r'\b(sad\w*|sigh\w*|droop\w*|frown\w*|sniffl\w*|sob(s|bing)?|cry|cries|crying|weep\w*|whimper\w*|tears)\b', ('eye', 'sad')),
    (r'\b(love|heart\w*|affection\w*|hug\w*|warm(ly)? at you|adoring\w*)', ('eye', 'love')),
    (r'\b(tilts? (his |her |its |my )?head|curious\w*|intrigu\w*|perks? (his |her )?ears?)', ('eye', 'curious')),
    (r'\b(confus\w*|puzzl\w*|squint\w*)', ('eye', 'confused')),
    (r'\b(angr\w*|glar\w*|scowl\w*)', ('eye', 'angry')),
    (r'\b(bored|yawn\w*|unimpress\w*|rolls? (his |her )?eyes?)', ('eye', 'bored')),
    (r'\b(smil\w*|grin\w*|beam\w*|happ\w*|cheer\w*|delight\w*|glee\w*)', ('eye', 'happy')),
]
_FEELING_MOVES = [(re.compile(p, re.I), a) for p, a in FEELING_MOVES]


def feeling_move(text):
    """The move a feeling asks for: ('gesture', name) / ('eye', word), or None. Ring words alone are not a move."""
    t = str(text or '')
    for rx, act in _FEELING_MOVES:
        if rx.search(t):
            return act
    return None


# spoken sentence -> an eye expression word (or None): only clear cases, the rest gets a blink now and then
_SENT = [
    (re.compile(r'\b(ha(ha)+|hehe+|lol|that\'?s (so )?funny|hilarious)\b', re.I), 'laugh'),
    (re.compile(r'\b(wow|whoa|woah|oh my|no way|amazing|incredible|unbelievable)\b', re.I), 'surprised'),
    (re.compile(r'\b(sorry|unfortunately|sad(ly)?|i miss|that\'?s too bad|oh no)\b', re.I), 'sad'),
    (re.compile(r'\b(love you|i love|adore|sweet of you|aww+)\b', re.I), 'love'),
    (re.compile(r'\b(worried|careful|be safe|hope (you|it)\'?s? ok)', re.I), 'worried'),
    (re.compile(r'\b(great|wonderful|awesome|fantastic|yay|glad|happy|congrat\w*|nice|lovely|perfect)\b', re.I), 'happy'),
]


def sentence_eye(text):
    t = str(text or '')
    for rx, word in _SENT:
        if rx.search(t):
            return word
    if t.rstrip().endswith('?'):
        return 'curious'
    return None


# an eye feeling with his head and body too (user 2026-12-11: "the eye does not seem to move or wiggle the head like
# it should"): with Body on, Jibo's own body+eye gesture for that feeling (gestures.py) instead of the eye alone
EYE_GESTURE = {'happy': 'happy', 'sad': 'sad', 'surprised': 'surprised', 'love': 'affection', 'curious': 'question',
               'worried': 'worried', 'confused': 'dont_know', 'angry': 'frustrated', 'laugh': 'laugh'}


def side_of(text, default='left'):
    t = str(text or '').lower()
    return 'right' if re.search(r'\bright\b', t) and not re.search(r'\bleft\b', t) else default


# "show me a whale" / *shows a whale emoji*: the thing asked to be SHOWN (expressions.find_emoji picks the emoji)
_SHOW_ASK = re.compile(r"\b(?:show|give|draw|display|put up|let me see)\s+(?:me|us)?\s*(?:an?\s+|the\s+|some\s+|your\s+)?"
                       r"(?:(?:picture|image|emoji|photo|drawing|icon)\s+of\s+(?:an?\s+|the\s+|some\s+)?)?"
                       r"(?P<what>[a-z][a-z ]{1,30}?)(?:\s+(?:emoji|emojis|icon|picture|image|(?:on|in) your (?:eye|screen|monitor|mind|face)))?"
                       r"\s*(?:please)?\s*[.!?]*$", re.I)
_NOT_A_THING = re.compile(r"^(what|how|where|who|why|that|this|these|those|it|them|me|us|you|around|again|more|something|anything|"
                          r"(?:the )?(?:pictures?|images?|photos?)$|(?:on|in|onto|into) (?:your|the|his)\b|(?:that|this|these|those) (?:pictures?|images?|photos?|ones?)|"
                          r"your|the way|off|up|a picture|a photo|an image)\b", re.I)
_SHOW_FEEL = re.compile(r"\b(?:shows?|displays?|draws?|flashes|puts? up)\s+(?:an?\s+|the\s+)?(?P<what>[a-z][a-z ]{1,25}?)"
                        r"\s+(?:emoji|icon|on (?:his|her|its|my|the) (?:eye|screen|monitor|face))", re.I)


def show_request(words):
    """What the person asks to be shown ('show me a whale' -> 'whale'), or None."""
    m = _SHOW_ASK.search(str(words or '').strip())
    if not m:
        return None
    what = m.group('what').strip()
    return None if _NOT_A_THING.match(what) else what


def feeling_emoji(text):
    """The emoji a stage direction shows (*shows a whale emoji*), or None."""
    m = _SHOW_FEEL.search(str(text or ''))
    if not m:
        return None
    try:
        from . import expressions
    except ImportError:
        import expressions
    return expressions.find_emoji(m.group('what'))


# ---- *stars* around words: a stage direction (never spoken), or a word she stresses (spoken)?
# User 2026-12-15: "He had a bad *byte* day" was said as "He had a bad day".
_ACTS = re.compile(r"^(?:(?:\w+ly|still|then|and)\s+)?(?:laugh|giggl|chuckl|snicker|smil|grin|beam|smirk|nod|wink|wav|shrug|sigh|gasp|"
                   r"sob|cri|cry|weep|whimper|sniffl|sniff|blush|blink|paus|lean|tilt|shak|bow|danc|yawn|groan|whisper|hug|frown|"
                   r"trembl|shiver|glanc|perk|clears?|takes?|pout|purr|hum|bounc|wiggl|stretch|scowl|glar|growl|huff)"
                   r"(?:s|es|e|ing|ies|y|ning|ging|bing|ming|ding)?\b", re.I)
_ACTS_MORE = re.compile(r"^(?:looks?|turns?|shows?|faces?|calls?|uses?|keeps?|stops?|moves?|goes|comes|spins?|searches|scans?|makes?|"
                        r"does|feels?|holds?|snaps?|softly|quietly|gently|slowly)\s+\w+", re.I)
_PLAYS = re.compile(r"^(?:plays|flies|blows|chases|shoots|flips|rides|drives|performs)\s+\w+", re.I)       # idles.py
MID = re.compile(r"[^\W_]['\"\u2019]?\s*$")             # a word just before them


def stressed(words, before):
    """True when the words between single stars are part of the sentence. `before` = what is said just before them."""
    w = ' '.join(str(words or '').split()).strip(' ,.;:')
    n = len(w.split())
    if not n or n > 4 or _ACTS.match(w) or (n > 1 and (_ACTS_MORE.match(w) or _PLAYS.match(w))) or ring_action(w):
        return False
    if MID.search(str(before or '')):                  # in the middle of a sentence: "a bad *byte* day"
        return True
    # it begins a sentence, or comes after a comma or dash: "*That* is new" is said; *happy*, *quietly* or *love* is how she says it
    from . import ring_talk
    return n == 1 and not (ring_talk.felt([w]) or feeling_move(w) or feeling_emoji(w) or (w.lower() not in ('really', 'actually', 'finally', 'only', 'exactly', 'definitely') and re.search(r'ly$', w, re.I))
                           or w.lower() in ('found', 'searching', 'looking', 'love', 'calm', 'soft', 'warm', 'tired', 'sleepy', 'shy', 'playful', 'awed', 'bored'))

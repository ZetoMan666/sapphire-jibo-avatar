"""Which of his two cameras takes the picture, how big, and squared on the person (user 2026-12-16).

His lenses differ (factory calibration): 'left' (photo camera 0) sees about 97 degrees, 'right' (camera 1) about 61: 1.37x
closer and hardly bent. The names are as you face him: the 'right' one sits on his own LEFT, about 5 cm off his middle
(checked with a pair of photos 2026-12-16: near things move right from camera 0 to camera 1).
  quick    left, 640x360: looking around, his own thoughts
  detail   right, 1280x720: reading, small things, "look closer". Needs skill 2.15.0 for the size; older: 640x360
  left / right   that camera at full size, when you name it
His camera pictures arrive mirrored (a poster read backwards, 2026-12-16): upright() turns them round, else the AI cannot read
and says left for right.
"""
import io
import logging
import math
import re
import time

logger = logging.getLogger('plugins.jibo')

KINDS = {'quick': ('left', 'half'), 'detail': ('right', 'full'), 'left': ('left', 'full'), 'right': ('right', 'full')}
EYE_M = {'left': -0.048, 'right': 0.048}      # how far each camera is to his own left (+) of his middle
FACE_FRESH_S = 20
AHEAD_DEG = 25                  # the face is what he looks at only when it is about this near the middle
MIN_DEG, MAX_DEG = 2, 12        # less is not worth a move

_CAMERA = re.compile(r"\b(left|right)(?:[- ]hand)?[ -](?:camera|eye|lens)\b", re.I)
# these words ask for a close picture by themselves ...
_CLOSE = re.compile(
    r"\b(?:look|looking|see|zoom|lean) (?:a (?:bit|little) |much |in )?closer\b|\bzoom in\b|\bclose[- ]?up\b|\b(?:closer|careful|detailed) look\b"
    r"|\b(?:look|check|examine|inspect) (?:at )?(?:this|that|it|me|my \w+)\b.{0,15}\b(?:closely|carefully|in detail)\b"
    r"|\bread (?:me )?(?:the|those|these|all the) (?:\w+ )?(?:text|words?|letters|writing|sign|label|title|screen|monitor|code|poster|page|note|card)\b"
    r"|\bread (?:this|that|what(?:['\u2019]?s| is| it| this| that))\b|\bwhat (?:does|do) (?:it|this|that|these|those)\b.{0,25}\bsay\b"
    r"|\bwhat(?:['\u2019]?s| is) (?:written|printed)\b|\bwhat am i (?:holding|wearing)\b|\bwhat(?:['\u2019]?s| is) (?:this|in my hand)\b|\bhow many fingers\b", re.I)
# ... and these only make a picture that was asked for a close one
_FINE = re.compile(r"\b(?:closely|carefully|in (?:more )?detail|details?|read|label|brand|written|text|sign|small|tiny)\b|\b(?:better|good) look\b", re.I)
_SEES = re.compile(r"\b(?:look|see|picture|photo|image|camera|examine|inspect|describe what)\b", re.I)
_NOT = re.compile(r"\b(?:don['\u2019]?t|do not) (?:zoom|look closer|read)\b", re.I)
# the AI's own *looks closer*
CLOSER = re.compile(r"\b(?:looks?|looking|peers?|leans?|moves?|gets?) (?:a (?:bit|little) |in |much )?closer\b|\b(?:closer|careful) look\b|\bzooms? in\b|\blooks? (?:closely|carefully)\b", re.I)


def kind_for(words):
    """The picture these words need: a camera you name, 'detail' or 'quick'."""
    w = str(words or '')
    m = _CAMERA.search(w)
    if m:
        return m.group(1).lower()
    return 'detail' if (_CLOSE.search(w) or _FINE.search(w) and _SEES.search(w)) and not _NOT.search(w) else 'quick'


def asks(words):
    """Words that need a picture now, also when nothing else in them says look."""
    w = str(words or '')
    return bool(_CAMERA.search(w) or _CLOSE.search(w)) and not _NOT.search(w)


def kind_of(value):
    """The AI's tool value: 'detail', 'right camera', 'quick' ..."""
    w = str(value or '').lower()
    m = re.search(r'\b(left|right)\b', w)
    if m:
        return m.group(1)
    return 'detail' if re.search(r'\b(detail\w*|close\w*|full|sharp|zoom\w*)\b', w) else 'quick'


def sharp(kind):
    return KINDS.get(kind, KINDS['quick'])[1] == 'full' and KINDS[kind][0] == 'right'


def upright(jpeg):
    """His mirrored picture as the room really is. The picture itself when it cannot be turned."""
    try:
        from PIL import Image, ImageOps
        out = io.BytesIO()
        ImageOps.mirror(Image.open(io.BytesIO(jpeg)).convert('RGB')).save(out, 'JPEG', quality=92)
        return out.getvalue()
    except Exception as e:
        logger.warning(f"[JIBO] picture not turned round: {e}")
        return jpeg


def squared(side, face, pose):
    """Degrees (left +) he must face so that this camera, not his middle, points at the face; and the face's own. None =
    no face about where he looks. How far off depends on how near the person is: 2.7 degrees at 1 m, 5.5 at half a metre."""
    try:
        x, y = float(face['x']), float(face['y'])
    except (TypeError, KeyError, ValueError):
        return None
    away = math.hypot(x, y)
    if away < 0.2:
        return None
    at = math.degrees(math.atan2(y, x))
    if abs((at - (pose.get('yaw') or 0) + 180) % 360 - 180) > AHEAD_DEG:
        return None
    off = math.degrees(math.atan(EYE_M[side] / away))      # the right camera is on his left: he turns a little right
    return at - max(-MAX_DEG, min(MAX_DEG, off)), at


def face_now(robot):
    p = robot.presence or {}
    return p.get('face') if p.get('faces') and time.time() - p.get('at', 0) < FACE_FRESH_S else None


def square_up(hub, robot, side):
    """Turn a little so that this camera is straight on the person. The way to face afterwards, or None (nothing done)."""
    if robot.keeping or robot.asleep or robot.searching() or robot.handled() or (robot.options or {}).get('body_enabled') is False \
            or (robot.stays_still() and not robot.talk.engaged):
        return None
    aim = squared(side, face_now(robot), robot.pose)
    if not aim or abs((aim[0] - (robot.pose.get('yaw') or 0) + 180) % 360 - 180) < MIN_DEG:
        return None
    pitch, was = robot.pose.get('pitch') or 0, robot.pose.get('yaw')
    if not turn_to(hub, robot, aim[0], pitch):
        return None
    logger.info(f"[JIBO] {robot.friendly}: squares his {side} camera on the person: {was} -> {aim[0]:.1f} degrees")
    return aim[1], pitch, robot.move_gen


def turn_to(hub, robot, yaw, pitch):
    from . import regard
    out = hub.motion._body(robot, {'type': 'body', 'action': 'lookat', 'position': regard.point({'yaw': yaw, 'pitch': pitch})}, 15, 3)
    if out.get('ok'):
        robot.moved_at = time.time()
    return bool(out.get('ok'))


def face_again(hub, robot, back):
    """After the picture: his middle, his eye, on the person again. Not when something else moved him meanwhile."""
    yaw, pitch, gen = back
    if robot.alive and gen == robot.move_gen and not robot.searching() and not robot.handled():
        turn_to(hub, robot, yaw, pitch)

"""Pictures on Jibo's screen (2.47.0, user 2026-12-17: "when Sapphire shows me a picture, can we change that to also
show me that picture on the robot?").

What the AI shows in the Jibo chat also covers his eye for a while (skill lib/picture.js), then the eye comes back by
itself; a tap on his screen or his head brings it back at once. Every picture stays in the chat too (user's wish).
Three ways a picture reaches the chat, all three end here:
  hooks/screen.py   post_execute: a tool's pictures (a web image search, web_view_images, ...) on a Jibo turn
  showpic.under     "show me what you see" / "take a picture": his own photo under the answer
  hub.show_asked    "show me a dolphin" with no emoji for it: the web pictures that go with the words
NOT shown: his own camera look for the AI (device_action camera): nobody asked to see that, and his eye would vanish
every time he looks.

2.48.0 (user 2026-12-17): "about 5 secs is plenty; 'show me again' = only the last picture; 'keep going back' goes
further back; 'Stop' keeps the picture up until I tap or say 'Ok, close it now'". So:
  * every picture shown is kept in robot.screen_hist (newest last, HIST_MAX, an hour); each shows EACH_S
  * the plugin times them itself (skill 2.18.0 'picture_hold': a picture stays until the next one / hide / tap)
  * your words (words(), called by talk.py BEFORE anything else) are done at once, with NO AI reply: his voice would
    shut his ears and your "stop" would be missed. He just keeps listening.
      "show me (that) again" / "can I see that again" / "show me the last picture"   the newest picture
      "keep going (back)" / "go back further" / "further back"                     older ones, one by one, to the oldest
      "go back one" / "the one before (that)" / "previous one"                      one older picture
      "stop" / "stop there" / "hold it" / "wait" / "pause" / "keep that up"        (while one is up) it stays
      "keep going" (while held)                                                     on going back
      "close it (now)" / "ok close it" / "that's enough" / "take it off (your screen)" / "back to your eye"   eye back
  Old skill (no picture_hold): shown for EACH_S each, no holding.
"""
import base64
import hashlib
import io
import logging
import re
import threading
import sys
import time

logger = logging.getLogger('plugins.jibo')

MAX_PICS = 4                    # a web image search brings 6-12: the first few are enough on a small screen
EACH_S = 5                      # each picture (user: "about 5 secs is plenty")
HIST_MAX = 30                   # pictures kept for "keep going back"
HIST_S = 3600                   # ... for an hour
ACTIVE_S = 60                   # "keep going" / "stop" are about pictures only this soon after one was up
W, H = 1280, 720                # his screen
SKIP_TOOLS = ('device_action',)  # his own camera look (see above)
HELD = float('inf')


def _fit(raw):
    """JPEG that fits his screen (smaller to send); the bytes themselves if Pillow can't read them."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        im.load()
        if im.mode not in ('RGB', 'L'):
            bg = Image.new('RGB', im.size, (0, 0, 0))
            bg.paste(im.convert('RGBA'), mask=im.convert('RGBA').split()[-1])
            im = bg
        im.thumbnail((W, H))
        out = io.BytesIO()
        im.convert('RGB').save(out, 'JPEG', quality=82)
        return out.getvalue(), 'image/jpeg'
    except Exception as e:
        logger.debug(f"[JIBO] picture not shrunk ({e}): sent as it is")
        head = raw[:12]
        return raw, ('image/png' if head.startswith(b'\x89PNG') else 'image/gif' if head[:3] == b'GIF'
                     else 'image/webp' if head[8:12] == b'WEBP' else 'image/jpeg')


def can(robot):
    return bool(robot and robot.alive and 'picture' in (robot.has or []))


def _holds(robot):
    return 'picture_hold' in (robot.has or [])


def _hist(robot):
    """His pictures. Kept on the sys module by robot key, like the hub, so a plugin reload or a rejoin (a new Robot)
    still has them: "show me the flowchart again" right after a reload found none (live 2026-12-18 09:35)."""
    h = getattr(robot, 'screen_hist', None)
    if h is None:
        store = getattr(sys, '_jibo_screen_hist', None)
        if store is None:
            store = sys._jibo_screen_hist = {}
        h = robot.screen_hist = store.setdefault(str(getattr(robot, 'key', '') or id(robot)), [])
    now = time.time()
    h[:] = [p for p in h if now - p['at'] < HIST_S][-HIST_MAX:]
    return h


def saw(robot, jpeg):
    """A camera picture that went to the AI with your words ("what do you see?"): not shown, but "show me that (on your
    monitor)" right after means it (live 2026-12-18 09:36: it showed the older web flowchart instead)."""
    if jpeg:
        robot.seen_pic = (jpeg, time.time())


def _seen_newer(robot):
    """What he last saw, if newer than the last picture on his screen (and within the hour)."""
    seen = getattr(robot, 'seen_pic', None)
    if not seen or time.time() - seen[1] > HIST_S:
        return None
    h = _hist(robot)
    return seen[0] if not h or seen[1] > h[-1]['at'] else None


# "show me the flowchart": a thing named, so the last picture on his screen, not what he just saw
_NAMED = re.compile(r"\bthe (?!(?:last|same|latest)\b|(?:pictures?|images?|photos?|pics?|one|screen|monitor|display)\b)[\w-]+", re.I)


def _remember(robot, raws):
    """Into the history (a picture shown again keeps its place). Their places in it."""
    h = _hist(robot)
    out = []
    for raw in raws:
        key = hashlib.md5(raw).hexdigest()
        hit = next((i for i, p in enumerate(h) if p['key'] == key), None)
        if hit is None:
            data, kind = _fit(raw)
            h.append({'key': key, 'at': time.time(), 'pic': {'data': base64.b64encode(data).decode('ascii'), 'type': kind},
                      'raw': raw})
            hit = len(h) - 1
        out.append(hit)
    return out


def showing(robot):
    return getattr(robot, 'picture_until', 0) > time.time()


def active(robot):
    """A picture is up, or was a moment ago."""
    return showing(robot) or time.time() - getattr(robot, 'screen_at', 0) < ACTIVE_S


def show(robot, raws, why):
    """Put these pictures (raw bytes) on his screen, one after the other, in the background. True if on their way."""
    raws = [r for r in (raws or []) if r][:MAX_PICS]
    if not raws:
        logger.info(f"[JIBO] {getattr(robot, 'friendly', '?')}: no picture to put on his screen ({why})")
        return False
    if robot is None:
        return False
    places = _remember(robot, raws)
    if not can(robot):
        if robot.alive:
            logger.info(f"[JIBO] {robot.friendly}: a picture is in the chat, but his skill {robot.version} can't show "
                        f"pictures (needs 2.17.0)")
        return False
    if robot.eye_on is False:                  # the device's Eye switch is off: his screen is not ours
        logger.info(f"[JIBO] {robot.friendly}: a picture is in the chat; not on his screen, the Eye switch is off")
        return False
    _play(robot, places, why)
    return True


def _play(robot, places, why):
    gen = robot.screen_gen = getattr(robot, 'screen_gen', 0) + 1
    robot.picture_until = time.time() + EACH_S * len(places) + 2
    robot.screen_at = time.time()
    logger.info(f"[JIBO] {robot.friendly}: {len(places)} picture(s) on his screen ({why})")
    threading.Thread(target=_run, args=(robot, places, gen), daemon=True, name='jibo-picture').start()


def _run(robot, places, gen):
    h = _hist(robot)
    if not _holds(robot):                      # old skill: it times them itself
        pics = [h[i]['pic'] for i in places if i < len(h)]
        robot.screen_pos = places[-1]
        robot.request({'type': 'picture', 'images': pics, 'seconds': EACH_S}, timeout=EACH_S * len(pics) + 20)
        if getattr(robot, 'screen_gen', 0) == gen:
            robot.picture_until = 0
        return
    for i in places:
        if getattr(robot, 'screen_gen', 0) != gen or i >= len(h):
            return
        robot.screen_pos = i
        robot.screen_at = time.time()
        out = robot.request({'type': 'picture', 'images': [h[i]['pic']], 'hold': True}, timeout=10)
        if not out.get('ok', True):
            logger.info(f"[JIBO] {robot.friendly}: the picture could not be shown: {out.get('error')}")
            robot.picture_until = 0
            return
        end = time.time() + EACH_S
        while time.time() < end:
            if getattr(robot, 'screen_gen', 0) != gen:
                return                         # stopped (held), hidden, tapped or a new picture
            time.sleep(0.1)
    if getattr(robot, 'screen_gen', 0) == gen:
        robot.picture_until = 0
        robot.screen_at = time.time()
        robot.request({'type': 'picture', 'action': 'hide'}, timeout=5)


def hold(robot):
    """'Stop': the picture that is up stays, until a tap or 'close it'. False if none is up or the skill can't."""
    if not showing(robot) or not _holds(robot):
        return False
    robot.screen_gen = getattr(robot, 'screen_gen', 0) + 1
    robot.picture_until = HELD
    logger.info(f"[JIBO] {robot.friendly}: picture {getattr(robot, 'screen_pos', '?')} held on his screen")
    return True


def back(robot, keep_going):
    """One older picture, or all older ones one by one. False if there is none older."""
    h = _hist(robot)
    pos = getattr(robot, 'screen_pos', None)
    start = (pos - 1) if (pos is not None and pos < len(h) and active(robot)) else len(h) - 2
    if start < 0 or not h:
        return False
    places = list(range(start, -1, -1)) if keep_going else [start]
    _play(robot, places, 'going back' if keep_going else 'one back')
    return True


def last(robot):
    h = _hist(robot)
    if not h:
        return False
    _play(robot, [len(h) - 1], 'the last picture again')
    return True


def hide(robot, why):
    """Back to the eye (a pat on his head, 'close it', ...)."""
    if can(robot) and showing(robot):
        robot.screen_gen = getattr(robot, 'screen_gen', 0) + 1
        robot.picture_until = 0
        robot.screen_at = time.time()
        threading.Thread(target=lambda: robot.request({'type': 'picture', 'action': 'hide'}, timeout=5),
                         daemon=True, name='jibo-picture-hide').start()
        logger.info(f"[JIBO] {robot.friendly}: picture taken off his screen ({why})")
        return True
    return False


def gone(robot, why):
    """The robot says the picture went (a tap on the screen)."""
    robot.screen_gen = getattr(robot, 'screen_gen', 0) + 1
    robot.picture_until = 0
    robot.screen_at = time.time()
    logger.info(f"[JIBO] {robot.friendly}: picture off his screen ({why})")


def from_tool(hub, function_name, result):
    """post_execute: a tool's pictures on a Jibo turn go to that Jibo's screen too."""
    if function_name in SKIP_TOOLS or not isinstance(result, dict):
        return
    raws = []
    for img in result.get('images') or []:
        try:
            raws.append(base64.b64decode(img.get('data') or ''))
        except Exception:
            pass
    if not raws:
        return
    robot = robot_for_turn(hub)
    if robot is not None:
        show(robot, raws, f"from the tool {function_name}")


def robot_for_turn(hub):
    """The Jibo whose chat this turn runs in, or None (a turn in another chat is not shown on him)."""
    try:
        from core.api_fastapi import get_system
        chat = get_system().llm_chat.session_manager._effective_chat_name()
    except Exception as e:
        logger.debug(f"[JIBO] no chat for this turn: {e}")
        return None
    chat = str(chat or '').strip().lower()
    if not chat:
        return None
    for r in list(hub.robots.values()):
        if r.alive and chat == str((r.options or {}).get('chat') or '').strip().lower():
            return r
    return None


# ---- your words (talk.py, before anything else)
def _rx(s):
    return re.compile(s, re.I)


_ON = r"(?:on|onto|to|up on|in|into) (?:your|his|the|jibo['\u2019]?s?) (?:own )?(?:screen|monitor|mind|face|display|eye)"
_IT = r"(?:it|that|this|these|those|them|the (?:last |same )?(?:pictures?|images?|photos?|pics?|one|[\w-]+(?: [\w-]+){0,2})|that (?:one|picture|image|photo))"
_LAST = _rx(r"\b(?:show|put|display|bring|give)\b(?: (?:me|us))?(?: " + _IT + r")?(?: (?:once )?(?:again|back|one more time))\b"
            r"|\b(?:see|view|have) " + _IT + r" (?:again|one more time)\b"
            r"|\bshow (?:me|us) (?:the )?(?:last|latest) (?:one|pictures?|images?|photos?)\b"
            r"|\b(?:show|put|display)\b(?: (?:me|us))?(?: " + _IT + r")? " + _ON)
_LAST_NOT = _rx(r"\b(?:what you see|around|your eye|your face|look)\b")
_PIC = r"(?:pictures?|images?|photos?|pics?|ones?)"
_LEAD = r"^(?:\W*(?:ok(?:ay)?|now|and|then|yes|yeah|please|jibo|can you|could you)\W*)*"
_TAIL = r"(?:\W*(?:please|again|now|jibo|thanks?|thank you))*$"
# "keep going back" / "further back" / "show me older ones" (recent pictures); bare "keep going" only while one is up
_MORE = _rx(_LEAD + r"(?:keep (?:on )?going back(?:wards?)?|go(?:ing)? (?:further|farther) back|go back (?:further|farther|more|some more)"
            r"|(?:further|farther|more) back|keep (?:showing|going)(?: me)? (?:the )?(?:older|earlier|previous) " + _PIC +
            r"|show (?:me )?(?:the )?(?:older|earlier) " + _PIC + r"|go back through (?:them|the " + _PIC + r"))" + _TAIL)
_MORE_UP = _rx(_LEAD + r"(?:keep (?:on )?going|go on|continue|next|carry on)" + _TAIL)
# one older picture: the whole sentence, or with picture words
_ONE = _rx(_LEAD + r"(?:go back(?: one| a (?:picture|photo|image)| one (?:picture|photo|image))?|back one|one back|"
           r"(?:show me )?(?:the )?previous(?: " + _PIC + r")?|(?:show me )?the (?:one|picture|photo|image) before(?: that)?|before that(?: one)?)" + _TAIL)
_HOLD = _rx(r"^(?:\W*(?:ok(?:ay)?|oh|yes|yeah|wait|hey|jibo|no)\W*)*(?:stop|stop(?: it)? (?:there|here|now|right there|on that one|that one)"
            r"|hold(?: it| on| that| that one)?|wait|pause|freeze|that one|this one|keep (?:it|that|this)(?: one)? (?:up|there|on)"
            r"|leave (?:it|that)(?: up| there| on)?|stay (?:there|on that one))\b(?!.*\b(?:moving|turning|looking|talking)\b)")
_HIDE = _rx(r"\b(?:close (?:it|that|this|them|the (?:pictures?|images?|photos?)|the screen|your screen|the monitor|your monitor)?(?: now)?$"
            r"|close (?:it|that|this|them|the (?:pictures?|images?|photos?))\b"
            r"|(?:take|get|put) (?:it|that|this|them|those|the (?:pictures?|images?|photos?))(?: away)?(?: off (?:of )?(?:your |the )?(?:screen|monitor|face|display))?(?: now)?$"
            r"|(?:take|get|put) (?:it|that|this|them|those|the (?:pictures?|images?|photos?)) off (?:of )?(?:your |the )?(?:screen|monitor|face|display)"
            r"|(?:hide|remove|clear) (?:it|that|the (?:pictures?|images?|photos?)|your screen|your monitor)|that['\u2019]?s enough"
            r"|(?:go )?back to (?:your|the) eye|show (?:me )?your eye(?: again)?|i['\u2019]?m done(?: looking)?)\b")


def words(hub, robot, heard):
    """Your words about his screen. 'done' = handled, no AI reply; 'told' = the AI answers from robot.hint (nothing to
    show); None = not about his screen."""
    w = ' '.join(str(heard or '').split()).strip()
    t = w.strip(' .!?,')
    up, recent = showing(robot), active(robot)
    if (up or recent) and _HIDE.search(t):
        if not hide(robot, 'you asked'):
            logger.info(f"[JIBO] {robot.friendly}: 'close it': it had already gone")
        return 'done'
    if up and _HOLD.search(t):
        if hold(robot):
            return 'done'
    if (recent and _MORE.search(t)) or (up and _MORE_UP.search(t)):
        if back(robot, True):
            return 'done'
        hide(robot, 'no older picture')
        logger.info(f"[JIBO] {robot.friendly}: going back: no older picture")
        return 'done'
    if recent and _ONE.search(t):
        if back(robot, False):
            return 'done'
        logger.info(f"[JIBO] {robot.friendly}: one back: no older picture")
        return 'done'
    if _LAST.search(t) and not _LAST_NOT.search(t):
        seen = _seen_newer(robot)
        if seen and not (_NAMED.search(t) and _hist(robot)) and show(robot, [seen], 'what he just saw'):
            return 'done'
        if _hist(robot) and last(robot):
            return 'done'
        if _hist(robot) or re.search(_ON, t, re.I):
            robot.hint = ("They asked to see a picture again" + (" on Jibo's screen" if re.search(_ON, t, re.I) else '') + ", but "
                          + ("his screen can't show it right now." if _hist(robot) else "there is no picture to show.")
                          + " Say so briefly; do not claim it is there.", time.time())
            return 'told'
    return None

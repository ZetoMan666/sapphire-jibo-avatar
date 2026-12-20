"""Jibo Avatar v2: the device driver.

Jibo the robot as the body of whoever you talk to in Sapphire. Tabs in the device window, in this order:
Status (core), Ears, Camera, Body, Eye, Voice, Light Ring.

  mic      Ears        hears the wake word and what is said after it
  camera   Camera      pictures from Jibo's eye camera (its On/Off switch is the only one)
  ptz      Body        Jibo's three motors
  face     Eye         feelings on Jibo's eye
  speaker  Voice       the persona's own voice from Jibo's speaker
  light    Light Ring  the ring on top of Jibo's head
  touch    Touch       the six touch pads on his head (the AI is told what he feels, touch.py; nothing for it to run)

v2 step 1 (2026-12-11): Jibo joins (jibo_hub.py) and Status shows him.
v2 step 2 (2026-12-11): Light Ring: on/off switch; tests on the Jibo Avatar page (Apps).
v2 step 3 (2026-12-11): Eye: on/off switch; feelings, emoji and blink tests on the Jibo Avatar page.
v2 step 4 (2026-12-11): Ears: on/off switch, wake word and sensitivity; level and wake word shown on the page.
v2 step 5 (2026-12-11): Cameras: on/off switch; left live video and left/right photo loops on the page.
v2 step 7 (2026-12-11): Body: on/off switch; diagnostics' motor spins, library gestures, look-at and home on the page.
v2 step 6 (2026-12-11): Voice: her own voice from Jibo's speaker (play + say), on/off switch, Jibo's own volume 1-10.
The other tabs' actions come in later steps; until then they answer that they are not built yet. v1 (0.27.4) is in JiboWork/backups/sapphire-avatar-v1-20261211.
"""
import logging
import random
import re
import threading
import time

from . import fresh
from . import jibo_hub
from . import privacy
from . import ring_talk
from . import sounds
from . import curious as curious_mod

logger = logging.getLogger('plugins.jibo')

NOT_YET = "This part of Jibo Avatar v2 is not built yet."
START_SKILL = "Start the Sapphire Avatar skill on the robot (its Skills page, port 8779); it joins by itself."


RING_EFFECTS = {
    'color': 'steady light',
    'glow': 'slow glow that breathes in and out',
    'flicker': 'candle-like flicker',
}
RING_ON = 'light_enabled'


def _ring_on(config):
    return config.get(RING_ON, True) is not False


def _light_actions(config):
    # the AI's own ring actions (user 2026-12-11: "turn on everything so the AI can learn to use what it can")
    if not _ring_on(config):
        return {}
    acts = {name: {'help': f"{what}: a colour name, or R G B each 0-255 (seconds after them = how long, {RING_S_DEFAULT:g} if not given, "
                           f"at most {RING_S_MAX:g}; then it fades off)",
                   'values': '<colour>|<R> <G> <B> [seconds]', 'example': ex}
            for (name, what), ex in zip(RING_EFFECTS.items(), ('blue', 'warm amber', 'orange'))}
    acts['rainbow'] = {'help': f'cycles through every colour for {RING_S_DEFAULT:g} s, then fades off; optional seconds '
                               'for one full cycle (default 6)',
                       'values': '[seconds per cycle]', 'example': '6'}
    acts['off'] = {'help': 'ring off', 'example': ''}
    return acts


# Every ring action fades off by itself (user 2026-12-11: "any light ring action should fade and turn off after a few
# seconds; we don't want it stuck on until a new light ring action").
RING_S_DEFAULT, RING_S_MAX = 5.0, 15.0


def _rgb(value):
    """'0 80 255' or '0,80,255' (each 0-255), maybe a 4th number = seconds. Returns ([r,g,b] 0-1, seconds|None)."""
    from . import feelings
    low = str(value or '').lower()
    nums = re.findall(r'-?\d+(?:\.\d+)?', low)
    named = next((c for word, c in sorted(feelings.COLOURS, key=lambda x: -len(x[0]))
                  if re.search(r'\b' + re.escape(word) + r'\b', low)), None)
    if named and len(nums) < 3:                        # 'blue', 'soft blue 8': a colour by name, maybe seconds
        secs = float(nums[0]) if nums else None
        return list(named), secs if secs and 0 < secs <= 3600 else None
    if len(nums) < 3:
        raise ValueError(f"give a colour name like blue, or R G B, three numbers 0-255, like 0 80 255 (got '{value}')")
    rgb = [float(n) for n in nums[:3]]
    if any(c < 0 or c > 255 for c in rgb):
        raise ValueError(f"each of R G B is 0-255 (got '{value}')")
    secs = float(nums[3]) if len(nums) > 3 else None
    if secs is not None and not 0 < secs <= 3600:
        raise ValueError('seconds is 1-3600')
    return [round(c / 255.0, 4) for c in rgb], secs


def _light(device, config, action, value):
    if not _ring_on(config):
        return "The light ring is turned off in Jibo Avatar's Light Ring settings.", False
    robot = _robot(device)
    if action == 'off':
        msg, words = {'effect': 'off'}, 'off'
    elif action == 'rainbow':
        nums = re.findall(r'\d+(?:\.\d+)?', value or '')
        period = float(nums[0]) if nums else 6.0
        if not 1 <= period <= 120:
            return 'rainbow takes the seconds for one full cycle, 1-120.', False
        msg, words = {'effect': 'rainbow', 'period': period, 'seconds': RING_S_DEFAULT}, \
            f"cycling the rainbow every {period:g} s for {RING_S_DEFAULT:g} s"
    elif action in RING_EFFECTS:
        try:
            rgb, secs = _rgb(value)
        except ValueError as e:
            return f"{action}: {e}.", False
        secs = min(RING_S_MAX, secs or RING_S_DEFAULT)
        msg = {'effect': action, 'rgb': rgb, 'seconds': secs}
        words = f"{RING_EFFECTS[action]} R{round(rgb[0]*255)} G{round(rgb[1]*255)} B{round(rgb[2]*255)} for {secs:g} s, then off"
    else:
        return f"The light ring has no '{action}'.", False
    # shown for its whole time: the thinking cue that follows a tool call leaves it (talk.show)
    robot.ring_until = time.time() + msg['seconds'] + 1.5 if msg.get('seconds') else 0.0
    out = robot.request(dict(msg, type='light'), timeout=8)
    if not out.get('ok'):
        return f"Jibo could not set the ring: {out.get('error')}", False
    return f"{device['label']}'s light ring: {words}.", True


class Problem(Exception):
    pass


def _robot(device):
    hub = jibo_hub.running()
    robot = hub.robot_for(device['id']) if hub else None
    if not robot:
        raise Problem(f"{device['label']} is not here. " + START_SKILL)
    return robot


def validate(config):
    try:
        t = float(config.get('wake_threshold') if config.get('wake_threshold') is not None else 0.5)
    except (TypeError, ValueError):
        return config, 'The wake word sensitivity is a number from 0.1 to 0.95.'
    config['wake_threshold'] = min(0.95, max(0.1, t))
    config['wake_model'] = str(config.get('wake_model') or 'hey_sapphire').strip() or 'hey_sapphire'
    return config, ''


def options(device, config, key):
    """The wake words Jibo can answer to: every openWakeWord (onnx) model in Sapphire's library."""
    if key != 'wake_model':
        return []
    try:
        from core.wakeword import library
        return [{'value': e['name'], 'label': f"{e['phrase'].title()} ({e['source']})"}
                for e in library.entries() if e['family'] == 'onnx' and e.get('ok', True)]
    except Exception:
        return [{'value': 'hey_sapphire', 'label': 'Hey Sapphire'}]


def describe(device, config):
    """The tabs and what each one does. Cheap and offline: core calls it often."""
    return {
        'mic': {'label': 'Ears', 'help': "Jibo's microphone: the wake word and what is said after it" +
                ('' if config.get('ears_enabled', True) is not False else ' (turned off in its settings)'), 'actions': {}},
        'camera': {'label': 'Camera', 'help': "Jibo's eye camera: what you see. Only a picture from a look shows "
                   "you anything; never say what you see without one" +
                   ('' if config.get('camera_enabled', True) is not False else ' (turned off in its settings)'),
                   'actions': {} if config.get('camera_enabled', True) is False else {
                       'look': {'help': 'take a picture of what is in front of Jibo right now (it is also shown in the '
                                        'chat). quick = wide view; detail = his closer, sharper camera, to read or for small '
                                        'things; left / right = that camera. Answer in one short sentence unless asked for details',
                                'values': '[quick|detail|left|right]', 'example': 'detail'}}},
        'ptz': {'label': 'Body', 'help': "move Jibo with his own built-in moves (never raw motor speeds)" +
                ('' if config.get('body_enabled', True) is not False else ' (turned off in its settings)'),
                'actions': {} if config.get('body_enabled', True) is False else {
                    'look': {'help': 'his HEAD looks: left, right, up, down, center, or you (the person in front of '
                                     'him). Left and right look 45 degrees from where he faces now, up and down go a step; '
                                     'center comes back. Then camera look',
                             'values': 'left|right|up|down|center|you', 'example': 'left'},
                    'turn': {'help': 'turn his whole body: left, right or around, maybe with degrees (default 30). It '
                                     'stays, and each turn adds to the last (turn left twice = 60 degrees)',
                             'values': 'left|right|around [degrees]', 'example': 'left 30'},
                    'search': {'help': 'keep turning step by step until he sees a face (to find the person)',
                               'values': 'left|right', 'example': 'left'},
                    'gesture': {'help': 'one of his own body+eye gestures: ' + ', '.join(_gesture_names()),
                                'values': '<gesture>', 'example': 'happy'},
                    'play': {'help': 'one of his own little animations with eye and body, when someone asks or to be playful: '
                                     + ', '.join(_idle_things()) + '; or something = a surprise',
                             'values': '<thing>|something', 'example': 'pong'},
                    'home': {'help': 'back to his rest pose, facing forward', 'example': ''},
                    'stop': {'help': 'stop moving', 'example': ''}}},
        'face': {'label': 'Eye', 'help': "feelings on Jibo's eye (never a motor)" +
                 ('' if config.get('eye_enabled', True) is not False else ' (turned off in its settings)'),
                 'actions': {} if config.get('eye_enabled', True) is False else {
                     'feel': {'help': 'show a feeling on his eye: ' + ', '.join(_eye_words()),
                              'values': '<feeling>', 'example': 'happy'},
                     'blink': {'help': 'blink', 'example': ''},
                     'emoji': {'help': 'show an emoji picture on his eye (153 kinds: animals, food, weather, sports, '
                                       'hearts, ...). If he has none for it, show it in the chat with web_view_images',
                               'values': '<thing>', 'example': 'whale'}}},
        'speaker': {'label': 'Voice', 'help': "your own voice from Jibo's speaker" +
                    ('' if _voice_on(config) else ' (turned off in its settings)'),
                    'actions': {} if not _voice_on(config) else {
                        'say': {'help': 'say this aloud through Jibo, in your voice', 'example': 'Hello, I am here.'},
                        'laugh': {'help': 'a real laugh', 'example': ''}, 'giggle': {'help': 'a little giggle', 'example': ''},
                        'cry': {'help': 'cry softly', 'example': ''}, 'sob': {'help': 'sob', 'example': ''}}},
        'light': {'label': 'Light Ring', 'help': "the light ring on top of Jibo's head" +
                  ('' if _ring_on(config) else ' (turned off in its settings)'), 'actions': _light_actions(config)},
        'touch': {'label': 'Touch', 'help': "the touch pads on Jibo's head; you are told by yourself when someone touches him" +
                  ('' if config.get('touch_enabled', True) is not False else ' (turned off in its settings)'), 'actions': {}},
    }


def status(device, config, secrets):
    """Never raises: a Jibo that is not here is simply offline."""
    hub = jibo_hub.running()
    if not hub:
        return {'online': False, 'detail': 'The Jibo hub is starting.'}
    if hub.error:
        return {'online': False, 'detail': f"The Jibo hub cannot listen: {hub.error}"}
    robot = hub.robot_for(device['id'])
    if not robot:
        here = ', '.join(r['name'] for r in hub.found())
        return {'online': False, 'detail': (f"Jibos here now, used by another device: {here}. " if here else
                                            "No Jibo has joined. ") + START_SKILL}
    mins = int((time.time() - robot.joined_at) // 60)
    e = robot.ears
    if config.get('ears_enabled', True) is False:
        ears = 'off'
    elif not e.connected:
        ears = 'no microphone stream'
    elif e.failed:
        ears = 'wake word failed: ' + e.failed
    else:
        ears = f"listening for '{e.phrase}'" + ('' if e.oww is not None else ' (loading)')
    return {'online': True, 'detail': f"{robot.name} at IP: {robot.addr}",
            'readings': {'robot': robot.name, 'address': robot.addr, 'skill': robot.version,
                         'joined': f"{mins} min ago" if mins else 'just now', 'ears': ears,
                         'wake words heard': str(e.wakes)}}


def _voice_on(config):
    return config.get('voice_enabled', True) is not False


def _jibo_volume(config):
    try:
        return min(10, max(1, int(round(float(config.get('jibo_volume'))))))
    except (TypeError, ValueError):
        return None


def _speak(robot, audio, kind, config, mood='calm', sound=None, text=None):
    """One sentence on Jibo; returns once he is about a second from needing the next one."""
    hub = jibo_hub.running()
    if getattr(hub, 'thinker', None) is not None:   # the thought is over: his voice's own light takes the ring (2.53.0)
        hub.thinker.stop(robot, ring_off=False)
    msg, seconds = hub.voice_for(audio, kind, volume=curious_mod.MURMUR if robot.murmur else 1.0)
    import base64
    level = str((config or {}).get('voice_mood') or 'subtle')
    # the voice: his normal voice (tunable, 2.51.0) with the sentence's feeling on top (voice_mood.py, 2.49.0);
    # level 'off' turns only the feelings off, the normal voice still applies
    from . import voice_mood
    try:
        pcm, changed = voice_mood.shape_pcm(base64.b64decode(msg['pcm']), msg['rate'], mood or 'calm', level)
        if changed:
            msg, seconds = dict(msg, pcm=base64.b64encode(pcm).decode('ascii')), len(pcm) / 2.0 / msg['rate']
            logger.info(f"[JIBO] {robot.friendly}: voice shaped: {mood or 'calm'} ({level})")
    except Exception as e:                       # his voice never waits for a feeling
        logger.info(f"[JIBO] {robot.friendly}: voice mood {mood} skipped: {e}")
    if sound:                                    # he laughs or cries first, then the words, in one piece
        extra = sounds.pcm(sound, curious_mod.MURMUR if robot.murmur else 1.0)
        if extra and msg['rate'] == 24000:
            data = extra + b'\0' * 4800 + base64.b64decode(msg['pcm'])
            msg, seconds = dict(msg, pcm=base64.b64encode(data).decode('ascii')), len(data) / 48000.0
            logger.info(f"[JIBO] {robot.friendly}: {sound} sound before the words")
    try:
        lv = ring_talk.levels(base64.b64decode(msg['pcm']), msg['rate'])
    except Exception as e:                       # his voice never waits for his light
        logger.info(f"[JIBO] no light with this sentence: {e}")
        lv = []
    robot.glow.say(mood, lv)
    if text and getattr(hub, 'talking', None) is not None:   # his body and eye move with his words (speaking.py, 2.58.0)
        try:
            hub.talking.sentence(robot, text, seconds, lv, max(robot.speaking_until, time.time()))
        except Exception as e:
            logger.info(f"[JIBO] talking moves skipped: {e}")
    robot.will_speak(seconds)                    # his ears ignore the microphone meanwhile (no echo cancelling)
    out = robot.request(dict(msg, wait=True), timeout=seconds + 20)
    if not out.get('ok') or out.get('stopped'):
        robot.glow.stop()
    if not out.get('ok'):
        raise Problem(out.get('error') or 'Jibo did not play it.')
    return out


# Stage directions in whole text (the `say` action, and core's whole-reply lane: cadence speaks a device's reply whole
# through `say` when none of it was spoken as it was made - which is what a reply that is ONLY a direction, muted by
# hooks/speech.py, leads to: Jibo said "light ring pulses warm amber" again, 2026-12-11 18:57:59). Same rule as the
# hook: *single stars* are a feeling, never spoken; **bold** is spoken.
_DIRECTION = re.compile(r'(?<!\*)\*(?![\s*])([^*\n]{1,300}?)(?<![\s*])\*(?!\*)')


def _without_feelings(device_id, text):
    """(the words to say, the feelings taken out); the feelings are kept on the hub."""
    from . import feelings as feelings_mod
    text, feelings = text or '', []

    def star(m):
        if feelings_mod.stressed(m.group(1), _DIRECTION.sub(' ', text[:m.start()])[-40:]):
            return m.group(1)                        # a word she stresses: spoken
        feelings.append(m.group(1).strip(' ,.;:'))
        return ' '
    spoken = _DIRECTION.sub(star, text)
    feelings[:] = [f for f in feelings if f]
    spoken = re.sub(r'\s+([,.;:!?])', r'\1', re.sub(r'\s+', ' ', spoken)).strip(' ,;:')
    hub = jibo_hub.running()
    for f in feelings:
        if hub is not None:
            hub.feeling(device_id, f)
    return spoken, feelings


def _speaker(device, config, action, value):
    if not _voice_on(config):
        raise Problem(f"{device['label']}'s voice is turned off in its settings.")
    robot = _robot(device)
    from core.devices import voice
    if action == 'stop':
        voice.halt(device['id'])
        out = robot.request({'type': 'speak', 'action': 'stop'}, timeout=5)
        return ('Stopped.' if out.get('stopped') else 'Nothing was playing.'), True
    if action in sounds.KINDS:
        robot.sounded[action] = time.time()
        jibo_hub.running().sound_move(robot, action)
        out = jibo_hub.running().sound(robot, action, 'laugh' if action in ('laugh', 'giggle') else 'sad')
        return (f"Jibo made his {action} sound. Do not write it again in your answer.", True) if out.get('ok') else \
            (f"No sound: {out.get('error')}", False)
    if action == 'say':
        value = (value or '').strip()
        if not value:
            return 'say takes the words to say.', False
        if voice.answering(device['id']):
            return 'Your reply is already being spoken on Jibo; just answer.', False
        value, feelings = _without_feelings(device['id'], value)
        hub = jibo_hub.running()
        if fresh.thinking(robot):
            value = fresh.keep(robot, value)
            if not value:
                if hub is not None:
                    hub.act_now(device['id'], feelings)
                return 'Kept to himself: he said that before.', True
        if not re.search(r'[^\W_]', value):
            if hub is not None:
                hub.act_now(device['id'], feelings)
            return 'Nothing said aloud: it was only a stage direction, kept as a feeling.', True
        robot.glow.new_reply()
        mood = ring_talk.speak(robot, value, feelings)
        if hub is not None:
            hub.perform(robot, value, feelings, max(0.0, robot.speaking_until - time.time()) + 0.15, mood=mood)
        audio, kind = voice.render(value)
        if audio is None:
            return str(kind), False
        out = _speak(robot, audio, kind, config, mood, sounds.take(robot, feelings), text=value)
        return ('Said, then stopped at Jibo.' if out.get('stopped') else f"Said on {device['label']}."), True
    return f'The voice has no {action}.', False


def _idle_things():
    try:
        from . import idles
        hub = jibo_hub.running()
        here = [r for r in list(hub.robots.values()) if r.alive and r.device_id] if hub else []
        return idles.things(here[0].lib if here else None)
    except Exception:
        return []


def _gesture_names():
    try:
        from . import gestures
        return list(gestures.GESTURES)
    except Exception:
        return []


def _eye_words():
    try:
        from . import expressions
        return list(expressions.SPEECH_EYES)
    except Exception:
        return []


def _not_tested(robot):
    hub = jibo_hub.running()
    t = hub.test if hub else None
    if t and t.get('key') == robot.key:
        raise Problem(f"Jibo is being tested on the Jibo Avatar page ({t.get('what')}); try again once the test ends.")


def _camera(device, config, action, value):
    """camera look: one picture (quick, detail, left or right: sight.py), returned to the AI (and shown in the chat)."""
    if config.get('camera_enabled', True) is False:
        return "Jibo's camera is turned off in its settings.", False
    if action != 'look':
        return f'The camera has no {action}.', False
    robot = _robot(device)
    _not_tested(robot)
    from . import sight
    jpeg = jibo_hub.running().picture(robot, sight.kind_of(value))
    if jpeg:
        robot.tool_seen_at = time.time()          # its words describe this picture: no *looks up* after them (hub.perform)
    if not jpeg:
        return ('No picture came from the camera this time. Say so in a few words and offer to try again; do not describe '
                'or guess what is there.'), False
    import base64
    return {'text': f"What {device['label']} sees right now through his eye camera. Answer in one short sentence "
                    "unless they asked for details.",
            'images': [{'data': base64.b64encode(jpeg).decode('ascii'), 'media_type': 'image/jpeg'}]}, True


def _now_sees(robot, config, words):
    """After a look or turn of the AI's: what he sees THERE. It had only the picture from before the move and described that
    (log 2026-12-16 10:06: "look behind you")."""
    jpeg, robot.tool_moved_at = None, time.time()
    if config.get('camera_enabled', True) is not False:
        try:
            jpeg = jibo_hub.running().picture(robot)
        except Exception as e:
            logger.info(f"[JIBO] {robot.friendly}: no picture after the move: {e}")
    if not jpeg:
        return words + ' There is no picture of what is there: do not describe it.'
    import base64
    return {'text': words + ' This NEW picture is what he sees there now. Forget the earlier pictures and say only what is in this one.',
            'images': [{'data': base64.b64encode(jpeg).decode('ascii'), 'media_type': 'image/jpeg'}]}


def _body(device, config, action, value):
    if config.get('body_enabled', True) is False:
        return "Jibo's body is turned off in its settings.", False
    robot = _robot(device)
    _not_tested(robot)
    v = str(value or '').strip().lower()
    if robot.curious_turn and robot.stays_still() and action != 'stop':
        return 'Jibo is keeping watch and holds his spot: he does not move now.', False
    if action != 'stop' and jibo_hub.running().seeking(robot):
        robot.tool_moved_at = time.time()
        return 'Jibo turns by himself while he looks for it. If this picture does not show it, just say *not yet*: the next one follows.', True
    if action == 'play':
        from . import idles
        idler = jibo_hub.running().idler
        if robot.idling.startswith('asked') or time.time() - robot.idle_asked_at < idles.AGAIN_S:
            return 'He already plays one. Just answer, do not start another.', True
        found = idles.named(v, robot.lib)
        if not found:
            return 'play takes one of: ' + ', '.join(idles.things(robot.lib)) + ', or something.', False
        if robot.keeping:
            return 'The person told Jibo to keep looking there: he does not play now.', False
        if robot.holds_look():
            row = idler.choose(robot, found)
            robot.want_idle = (row, time.time()) if row else None
            return ('He plays it in a moment, after your words.', True) if row else ('He cannot play it now.', False)
        row = idler.start(robot, found, 'the AI asked')
        return (f"Jibo is playing '{row['label']}' now ({row['seconds']:.0f} seconds). Do not start another.", True) if row else \
            ('He cannot play it now.', False)
    if action != 'stop' and robot.holds_look():
        # 91 'home' calls in his thoughts on 2026-12-16: each turned him away from what he was about to describe
        want = re.search(r'\b(left|right|up|down)\b', v) if action == 'look' else None
        if want:
            robot.want_look = want.group(1)
        if robot.keeping:
            robot.want_look = None
            return 'The person told Jibo to keep looking there: he holds that look until they say otherwise. No more moves.', True
        return (f"He looks {want.group(1)} next time. " if want else '') + 'Fine as it is: nothing to do, and nothing to say about it.', True   # he repeated longer answers aloud
    if action == 'home' and robot.talk and robot.talk.alone and not robot.talk.open_turn:
        return "Jibo stays turned to what caught his attention. No more moves, just say it.", True
    motions = jibo_hub.running().motion
    from . import motion as motion_mod
    if action != 'stop' and robot.searching():
        # her next call ended her own search half a second after it began (log 2026-12-15 14:27)
        return "Jibo is still turning to find the person's face; that ends by itself. Just answer now, no more moves.", True
    if action == 'turn':
        n = re.match(r'(\d+)', v)                     # 'turn 180' (log 2026-12-16)
        v = ('around' if 150 <= int(n.group(1)) <= 210 else 'left ' + n.group(1)) if n else v
    if action in ('look', 'turn', 'home') and motion_mod.already(robot, action, (v.split() or [None])[-1 if action == 'look' else 0]):
        # the person's own words moved him (motion.parse_command); the AI's move for the same words would double it
        return "Already done: he moved by himself as soon as the person's words were heard. Do not move him again.", True

    def move(msg, timeout):              # one body move at a time, after any still running
        robot.search_gen += 1
        with robot.body_lock:
            return robot.request(msg, timeout=timeout)
    if action == 'look':
        v = re.sub(r'^((at|to|the|straight|toward|towards)\s+)+', '', v)
        v = 'you' if v in ('me', 'person', 'them', 'him', 'her', 'face') else \
            'center' if v in ('centre', 'ahead', 'forward') else v
        if v not in ('left', 'right', 'up', 'down', 'center', 'you'):
            return 'look takes left, right, up, down, center or you.', False
        robot.search_gen += 1
        ok, words, _ = motions.look(robot, v)
        motions.told(robot)
        if ok:
            return _now_sees(robot, config, f'Jibo {words}.'), True
        if v == 'you' and 'no face seen' in words and not robot.searching():
            # the AI was told "action search" and did not (log 2026-12-18 07:56 "Come look at me!"): he searches himself
            side = motion_mod.toward_front(robot)
            motions.start(robot, ('search', side), 'the AI asked to look at the person')
            return (f"No face in view, so Jibo is turning {side} step by step until he sees the person (a full circle at "
                    "most). It ends by itself: just answer in a few words now, no more moves."), True
        return f'Jibo {words}.', ok
    if action == 'turn':
        m = re.match(r'(left|right|around)\s*(\d+)?', v)
        if not m:
            return "turn takes left, right or around, maybe with degrees: 'left 30'. Each turn adds to the last.", False
        from . import motion
        side = 'left' if m.group(1) == 'around' else m.group(1)
        deg = 180 if m.group(1) == 'around' else int(m.group(2) or motion.TURN_DEG)
        robot.search_gen += 1
        done, err = motions._turn(robot, side, deg)
        motions.told(robot)
        words = f"Jibo turned {done} degrees {side}" + (f" ({err})." if err else ". Turning again adds to it.")
        return (_now_sees(robot, config, words), True) if done > 0 else (words, False)
    if action == 'search':
        side = 'right' if 'right' in v else 'left'
        jibo_hub.running().motion.start(robot, ('search', side), 'the AI asked')
        return f"Jibo is turning {side} step by step until he sees a face (a full circle at most). It takes a while and " \
            "ends by itself: just answer now, no more moves.", True
    if action == 'gesture':
        from . import gestures
        name = v.replace(' ', '_').replace("'", '')
        if name not in gestures.GESTURES:
            return 'gesture takes one of: ' + ', '.join(gestures.GESTURES) + '.', False
        path, n, total = gestures.pick(name, random.randint(1, 99))
        robot.gesture_at = robot.eye_moved_at = time.time()      # his next sentence does not add another one

        def go():                        # not waited for: the AI's answer would come only after the whole gesture
            out = move({'type': 'body', 'action': 'gesture', 'path': path}, 40)
            if out.get('ok'):
                motions.did(robot, f"did the gesture '{name}'")
            else:
                logger.info(f"[JIBO] {robot.friendly}: gesture {name} not done: {out.get('error')}")
        threading.Thread(target=go, daemon=True, name='jibo-ai-gesture').start()
        return f"Jibo is doing '{name}' now.", True
    if action in ('home', 'stop'):
        out = move({'type': 'body', 'action': action}, 30)
        robot.looked = None
        motions.told(robot)
        return (f"Jibo {'is back at rest' if action == 'home' else 'stopped'}.", True) if out.get('ok') else \
            (f"Jibo could not: {out.get('error')}", False)
    return f'The body has no {action}.', False


# feelings the AI names that his eye has under another word
EYE_WORDS = {'sorry': 'sad', 'excited': 'happy', 'joy': 'happy', 'smile': 'happy', 'smiling': 'happy', 'joyful': 'happy',
             'affection': 'love', 'loving': 'love', 'surprise': 'surprised', 'scared': 'worried', 'thinking': 'curious',
             'mad': 'angry', 'frustrated': 'angry', 'sleepy': 'bored', 'laughing': 'laugh'}


def _eye(device, config, action, value):
    if config.get('eye_enabled', True) is False:
        return "Jibo's eye is turned off in its settings.", False
    robot = _robot(device)
    _not_tested(robot)
    if action == 'blink':
        out = robot.request({'type': 'eye', 'action': 'blink'}, timeout=5)
        return ('Blinked.', True) if out.get('ok') else (f"No blink: {out.get('error')}", False)
    if action == 'emoji':
        from . import expressions
        name = expressions.find_emoji(value)
        if not name:
            return (f"Jibo has no emoji for '{value}'. Show it in the chat instead: web_view_images with query "
                    f"'{value}'."), False
        ok = jibo_hub.running().show_emoji(robot, name, 'the AI asked')
        return (f"The {name} emoji is on his eye.", True) if ok else ('The emoji could not be shown.', False)
    if action == 'feel':
        from . import expressions
        word = str(value or '').strip().lower()
        if 'emoji' in word:                                        # 'face emoji heart'
            return _eye(device, config, 'emoji', word)
        word = EYE_WORDS.get(word, word)
        path, back = expressions.eye_move(word)
        if not path:
            return 'feel takes one of: ' + ', '.join(expressions.SPEECH_EYES) + '.', False
        robot.eye_moved_at = time.time()

        def go():                                                  # not waited for, like a gesture
            out = robot.request({'type': 'eye', 'action': 'play', 'path': path, 'out': back, 'hold': 1500}, timeout=20)
            if not out.get('ok'):
                logger.info(f"[JIBO] {robot.friendly}: {word} not shown on his eye: {out.get('error')}")
        threading.Thread(target=go, daemon=True, name='jibo-ai-eye').start()
        return f"Showing {word} on his eye.", True
    return f'The eye has no {action}.', False


def run(device, capability, action, value, config, secrets, call_tool):
    told, ok = _run(device, capability, action, value, privacy.allowed(device['id'], config))
    hub = jibo_hub.running()
    robot = hub.robot_for(device['id']) if hub else None
    words = told.get('text') if isinstance(told, dict) else told
    logger.info(f"[JIBO] {device['label']}: asked for {capability} {action} {privacy.words(value, robot, 60) if value else ''}".rstrip()
                + f" -> {'done' if ok else 'NOT done'}: {privacy.words(words, robot, 120)}")
    return told, ok


def _run(device, capability, action, value, config):
    try:
        if capability == 'light':
            return _light(device, config, action, value)
        if capability == 'speaker':
            return _speaker(device, config, action, value)
        if capability == 'camera':
            return _camera(device, config, action, value)
        if capability == 'ptz':
            return _body(device, config, action, value)
        if capability == 'face':
            return _eye(device, config, action, value)
    except Problem as e:
        return str(e), False
    return NOT_YET, False


def play(audio, kind, device, config, secrets, sid=None):
    """Her voice, one sentence as she makes it. Core waits for the answer before the next sentence."""
    if not _voice_on(config):
        raise RuntimeError(f"{device['label']}'s voice is turned off in its settings.")
    try:
        robot = _robot(device)
        if robot.hush:                           # spoken to while he murmured: the rest of the murmur is dropped
            return {'seconds': 0, 'stopped': True}
        hub, mood, sound = jibo_hub.running(), 'calm', None
        if hub is not None:                      # this sentence's moves start with its sound (step 10)
            text, feelings = hub.next_line(device['id'])
            mood, sound = ring_talk.speak(robot, text, feelings), sounds.take(robot, feelings)
            hub.perform(robot, text, feelings, max(0.0, robot.speaking_until - time.time()) + 0.15, mood=mood)
        out = _speak(robot, audio, kind, config, mood, sound, text=text if hub is not None else None)
    except Problem as e:
        raise RuntimeError(str(e))
    return {'seconds': out.get('seconds', 0), 'stopped': bool(out.get('stopped'))}


# --- presence: the hub runs while a Jibo Avatar device exists ---------------------------
def discover(config):
    """The Jibos that have joined: the 'Which Jibo' pick list."""
    hub = jibo_hub.running()
    return hub.found() if hub else []


def watch(changed, stopped):
    """Tell core whenever a Jibo joins or leaves, so the pick list and Status update by themselves."""
    while not stopped.wait(2):
        h = jibo_hub.running()
        if h and h.on_change is not changed:
            h.on_change = changed
            changed()


def tend(device, config, secrets, present, leaving):
    """Core calls this while the device exists: keep the hub running and this device bound to its Jibo."""
    if leaving:
        hub = jibo_hub.running()
        if hub:
            hub.unbind(device['id'])
            if not hub.bound:
                jibo_hub.stop()
        return
    config = privacy.allowed(device['id'], config)   # a part Sapphire may not use is off for everything he does
    try:
        from . import context
        context.ensure(device['id'], config)     # the Jibo note in his chat's Custom Context, once
    except Exception as e:
        logger.warning(f"[JIBO] Custom Context: {e}")
    try:
        hub = jibo_hub.ensure()
    except OSError as e:
        logger.error(f"[JIBO] hub could not start: {e}")
        return
    which = config.get('which') or {}
    key = present[0]['id'] if (present and isinstance(which, dict) and not which.get('all', True)) else None
    hub.bind(device['id'], key)
    # the Light Ring switch: turned off = dark now (once per change, and again whenever Jibo rejoins)
    robot = hub.robot_for(device['id'])
    if robot:
        on = _ring_on(config)
        if robot.ring_on is not on:
            if not on:
                robot.request({'type': 'light', 'effect': 'off'}, timeout=5)
            robot.ring_on = on
        robot.ears.set_wake(config.get('wake_model'), config.get('wake_threshold'))
        try:
            robot.talk.quiet_s = min(120.0, max(10.0, float(config.get('talk_quiet') or 15)))
        except (TypeError, ValueError):
            robot.talk.quiet_s = 15.0
        ears_on = config.get('ears_enabled', True) is not False
        if not ears_on:
            robot.talk.end('the ears were turned off')
        if robot.ears_on is not ears_on:
            out = robot.request({'type': 'ears', 'on': ears_on}, timeout=8)
            if out.get('ok'):
                robot.ears_on = ears_on
            else:
                logger.warning(f"[JIBO] {robot.friendly}: ears {'on' if ears_on else 'off'} failed: {out.get('error')}")
        if config.get('camera_enabled', True) is False and hub.test and hub.test['what'] == 'camera':
            hub.test_stop('the cameras were turned off')
        if config.get('body_enabled', True) is False and hub.test and hub.test['what'] == 'body':
            hub.test_stop('the body was turned off')
        if not _voice_on(config) and getattr(robot, 'voice_on', None) is not False:
            robot.request({'type': 'speak', 'action': 'stop'}, timeout=5)
            if hub.test and hub.test['what'] == 'voice':
                hub.test_stop('the voice was turned off')
        robot.voice_on = _voice_on(config)
        # Jibo's volume: when he joins, his own value stands (the slider reads it from him); after that, only a
        # CHANGED saved setting is sent (the slider has already set him; an unsaved slider move is not undone).
        vol = _jibo_volume(config)
        if not hasattr(robot, 'vol_setting'):
            robot.vol_setting = vol
        elif vol is not None and vol != robot.vol_setting:
            robot.vol_setting = vol
            out = robot.request({'type': 'volume', 'set': vol}, timeout=6)
            if not out.get('ok'):
                logger.warning(f"[JIBO] {robot.friendly}: volume {vol} not set: {out.get('error')}")
        robot.body_on = config.get('body_enabled', True) is not False
        before, robot.options = robot.options, dict(config or {})
        # a changed choice on the Camera tab starts now (user 2026-12-15): a conversation going on ends on Save
        if before and any(before.get(k) != robot.options.get(k) for k in ('curious', 'notices')):
            if before.get('curious') != robot.options.get('curious'):
                robot.curious_now = time.time() + 60
            robot.talk.end('a new choice was saved on the Camera tab')
        robot.touch_sync()
        if getattr(hub, 'senses', None):
            hub.senses.follow_sync(robot)
        hub.motion.hold_post(robot)
        eye = config.get('eye_enabled', True) is not False
        if robot.eye_on is not eye:
            if not eye:
                robot.request({'type': 'eye', 'action': 'stop'}, timeout=5)
            robot.eye_on = eye

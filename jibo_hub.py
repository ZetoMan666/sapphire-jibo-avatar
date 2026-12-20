"""Jibo Avatar hub: where Jibo robots join Sapphire (v2).

Robots JOIN this computer; nothing here ever connects to a robot. The hub:

  * announces itself with a UDP beacon on 47474 ({"sapphirebody": 1, "port": 8797}) to the broadcast address of
    every local IPv4 network; the robot takes the sender's address as the hub's.
  * takes TCP connections on 8797. First line "JIBOBODY 1 mic <robot key>": the robot's microphone, raw S16LE mono
    16 kHz without end (ears.py); "JIBOBODY 1 cam <robot key> jpeg|webm": a camera feed (camera.py); or first line
    "JIBOBODY 1 control", then JSON lines both ways:
      robot -> hub  join {key, name, has, version}, ping, log {text}, result {id, ok, ...}
      hub -> robot  joined {hub, device}, pong, and later requests that carry an id
  * when Sapphire runs inside WSL, keeps the Windows half (bridge.py) running: it beacons on the real network and
    pipes each robot in, first line "JIBOBRIDGE <robot ip>".

v2 step 8 (2026-12-11): live conversation (talk.py): the wake word starts it, core.devices.voice.hear() answers it,
her cues (core.devices.voice.listen, followed here per device) show on his ring and eye.
v2 step 1 (2026-12-11): joining only. Ears, voice, eye, ring, camera and body come in later steps (v1 code for them
is in JiboWork/backups/sapphire-avatar-v1-20261211/plugin-jibo).

One Hub per Sapphire process, kept on the sys module so a plugin reload finds the running one.
"""
import json
import logging
import os
import random
import re
import socket
import subprocess
import sys
import threading
import io
import time

from . import camera as camera_mod
from . import ears as ears_mod
from . import talk as talk_mod
from . import feelings as feelings_mod
from . import curious as curious_mod
from . import lively as lively_mod
from . import animlib
from . import idles as idles_mod
from . import opener as opener_mod
from . import senses as senses_mod
from . import motion as motion_mod
from . import touch as touch_mod
from . import sleep as sleep_mod
from . import privacy

logger = logging.getLogger('plugins.jibo')


def _version():
    """The plugin's version, from plugin.json: one place only. ensure() replaces a hub of another version, so a number
    forgotten here (it said 2.50.0 until 2.58.4) kept the old hub running after an update."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'plugin.json'), encoding='utf-8') as f:
            return str(json.load(f)['version'])
    except (OSError, ValueError, KeyError):
        return 'unknown'


VERSION = _version()
PORT = 8797
BRIDGE_PORT = 8798
BEACON_PORT = 47474
BEACON_EVERY = 2.0
SILENT_S = 30.0          # a robot that sent nothing (it pings every 10 s) this long is gone
TEST_ALIVE_S = 5.0       # a test from the Jibo Avatar page ends when the page has not checked in for this long


def _slot():
    return getattr(sys, '_jibo_avatar_hub', None)


def ensure():
    """The running hub, started on first use. A hub of another version (the plugin was updated) is replaced."""
    h = _slot()
    if h is not None and h.version == VERSION and h.alive:
        return h
    if h is not None:
        try:
            h.stop()
        except Exception:
            pass
        _release(getattr(h, 'listener', None))
        _poke()
    h = Hub()
    h.start()
    sys._jibo_avatar_hub = h
    return h


def running():
    h = _slot()
    return h if (h is not None and h.alive) else None


def stop():
    h = _slot()
    if h is not None:
        h.stop()
        sys._jibo_avatar_hub = None


def _release(sock):
    """Free a listening socket for good: on Linux close() alone does not wake a thread blocked in accept()."""
    if sock is None:
        return
    for fn in (lambda: sock.shutdown(socket.SHUT_RDWR), sock.close):
        try:
            fn()
        except OSError:
            pass


def _poke():
    """One connection to our own port, so an old hub's accept() returns and lets go of the port."""
    try:
        socket.create_connection(('127.0.0.1', PORT), timeout=1).close()
    except OSError:
        pass


def _media_type(data):
    if data[:3] == b'\xff\xd8\xff':
        return 'image/jpeg'
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png'
    if data[:4] == b'GIF8':
        return 'image/gif'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    return None


WEB_WAIT_S = 15


def _win_fetch(urls, timeout=12):
    """{url: bytes} fetched by Windows Python (winfetch.py), for a WSL without internet. Missing = failed."""
    import base64
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'winfetch.py')
    python = _windows_python()
    if not python or not urls:
        return {}
    try:
        win_path = subprocess.check_output(['wslpath', '-w', here], text=True).strip()
        out = subprocess.run([python, win_path] + list(urls), capture_output=True, text=True, timeout=timeout).stdout
    except Exception as e:
        logger.info(f"[JIBO] Windows fetch failed: {e}")
        return {}
    got = {}
    for line in out.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get('ok') and r.get('data'):
            got[r['url']] = base64.b64decode(r['data'])
    return got


# the mood of a sentence (ring_talk, the same one his ring and voice show) -> his eye feeling (with Body on, Jibo's own
# body+eye gesture via feelings.EYE_GESTURE): played when the mood starts, not on every sentence of it (2.49.0)
MOOD_EYE = {'happy': 'happy', 'excited': 'happy', 'laugh': 'laugh', 'surprised': 'surprised', 'love': 'love',
            'sad': 'sad', 'worried': 'worried', 'scared': 'worried', 'angry': 'angry'}
MOOD_AGAIN_S = 25.0


def _pic_bytes(pic):
    """A turn image {'data': base64, ...} as bytes (for his screen, screen.py); b'' if broken."""
    import base64                                     # (2.47.0 lacked it: every web picture came out empty, silently)
    try:
        return base64.b64decode(pic.get('data') or '')
    except Exception:
        return b''


def web_pictures(query, count=2, max_bytes=1_500_000):
    """Up to `count` pictures for a query from Sapphire's own image search (functions/web.py, Bing through core.net),
    as turn images [{'type','data','media_type'}]; [] when none or no network. Never raises."""
    import base64
    try:
        from functions import web
        if _in_wsl():                                 # WSL here has no internet (2026-12-11): Windows fetches
            import urllib.parse
            url = (f"{web._BING_IMAGES}?q={urllib.parse.quote_plus(query)}&form=HDRSC2&first=1"
                   f"&adlt={web._safesearch()}")
            page = _win_fetch([url]).get(url)
            results = web._parse_bing_images(page.decode('utf-8', 'replace'), 6) if page else []
            got = _win_fetch([r['full'] for r in results[:4]] + [r['thumb'] for r in results[:4]]) if results else {}
            fetch = got.get
        else:
            results = web.search_bing_images(query, 4, 1, web._safesearch())
            fetch = web._fetch_any
    except Exception as e:
        logger.info(f"[JIBO] web pictures: {e}")
        return []
    logger.info(f"[JIBO] web pictures: {len(results)} found" + (' (through Windows)' if _in_wsl() else ''))
    pics = []
    for r in results:
        data = None
        for u in (r.get('full'), r.get('thumb')):
            if not u:
                continue
            d = fetch(u)
            if d and len(d) <= max_bytes and _media_type(d):
                data = d
                break
        if data:
            pics.append({'type': 'image', 'data': base64.b64encode(data).decode('ascii'), 'media_type': _media_type(data)})
        if len(pics) >= count:
            break
    return pics


PICTURE_COME_S = 5.0             # a picture takes 0.1-0.4 s; nothing after this long = ask once more
TURN_SPEED_DEG_S = 35.0        # his real turning speed, about (a big turn's "done" comes early): his picture waits for it
PICTURE_MAX_WAIT_S = 8.0
PICTURE_WAIT_S, PICTURE_SETTLE_S = 5.0, 0.8      # a picture waits this long for a move to end, then until his head is steady


class Robot:
    def __init__(self, hub, sock, addr, join):
        self.hub = hub
        self.sock = sock
        self.addr = addr[0]
        self.key = str(join.get('key') or addr[0])
        self.name = str(join.get('name') or 'Jibo')
        self.version = str(join.get('version') or '?')
        self.has = [str(c) for c in (join.get('has') or [])]
        self.device_id = None
        self.ears = ears_mod.Ears(self)
        self.talk = talk_mod.Talk(self)
        self.acted = []                   # [(when, feeling)] already acted on (once per feeling)
        self.eye_moved_at = 0.0
        self.gesture_at = 0.0
        self.body_on = None               # the device's Body switch, as last applied
        self.feelings = []                # [(when, text)]: the AI's stage directions, newest last (hooks/speech.py)
        self.speaking_until = 0.0         # his speaker plays until about then (set as each sentence is sent)
        self.camera = camera_mod.Feed(self)
        self.options = {}                 # the device's settings, as last applied (driver tend)
        self.camera_lock = threading.Lock()  # one picture at a time
        self.body_lock = threading.Lock()    # one body move at a time (motion.py): they wait, never collide
        self.search_gen = 0                  # a new move ends a search
        self.search_on = 0                   # the search_gen of a search still going (searching())
        self.search_result = None
        self.move_gen = self.move_done = 0   # moves started / ended (motion.start): look.py waits for the picture
        self.tool_moved_at = 0.0             # the AI's look or turn by its tool: it got that picture already
        self.tool_seen_at = 0.0              # the AI's camera tool gave it a picture (2.53.5)
        self.ai_moved_at = 0.0               # the AI's own *looks left* started a move
        self.said = []                       # the sentences of the reply being made (look.py)
        self.words_cmd = None                # the move your words asked for
        self.words_moved_at = 0.0            # your own words moved him (motion.parse_command): the AI's lines wait
        self.pose = {'yaw': 0, 'pitch': 0}   # where he faces, degrees left (+) of home / up (+) of rest: the robot's own
                                             # answer to every move (request), never added up here (2.18.0)
        self.front = 0                       # the way he was last turned to; looks left / right are looks away from it
        self.last_cmd = None                 # the last turn/look, for "again" / "keep going"
        self.did = []                        # [(when, what)]: moves done, told to the AI on its next turn
        self.show_pic = None                 # the photo that goes under the next answer (showpic.py)
        self.hint = None                     # (text, when): one thing to tell the AI on its next turn (hooks/body.py)
        self.photo_at = 0.0
        self.picture_late = False            # the last picture asked for never came
        self.want_look = None             # where the AI wants to look next (its *looks left* when on his own)
        self.looked = None                # where his own curious look went last
        self.murmur = False               # he talks to himself: very softly (curious.py)
        self.sounded = {}                 # laugh/cry -> when he last made that sound (sounds.py)
        self.hush = False                 # spoken to while murmuring: the rest of the murmur is dropped
        self.curious_turn = False
        md5 = join.get('animdb')          # his own animation library (skill 2.16.0); None = older skill: the PC copy
        self.animdb = str(md5).lower() if md5 else None
        self.lib = animlib.key(self.animdb)
        self.idling = ''                  # an idle animation plays (idles.py): 'own <name>' or 'asked <name>'
        self.idle_last = []
        self.idle_asked_at = self.noise_until = 0.0
        self.want_idle = None             # (animation, when): the AI asked for it while he held a look
        self.holding = False              # a thought of his own is about what he sees now: he keeps looking there
        self.hold_until = 0.0             # and until his last words about it are out
        self.curious_since = 0.0
        self.curious_now = 0.0            # a new 'When on his own' was saved: start without the quiet wait, until then
        self.mused_until = 0.0            # his own last thought was spoken until about then (curious.py 'always')
        self.last_active = time.time()    # a conversation or a test was going on until about then
        self.presence = {}                # {'faces', 'people', 'at'} from the skill (senses.py)
        self.face_seen_at = 0.0
        self.react_at = self.report_at = self.greet_at = 0.0
        self.stir_at = 0.0                # he last began a talk over a sound or movement (senses._talk)
        self.stir_talks = self.stir_turns = 0    # how often since you last talked with him; talk.turns then
        self.ears_on = None               # the device's Ears switch, as last applied
        self.post = None                  # the spot he holds when he stays still: {'yaw', 'pitch'} (motion.hold_post)
        self.front_motion_at = 0.0        # movement straight in front was last seen then (senses.py)
        self.follow_on = None             # tracking on the robot, as last told (senses.follow_sync)
        self.following = False            # a tracking move is running
        self.moved_at = self.followed_at = 0.0
        self.touch_on = None              # the device's Touch switch, as last applied
        self.touch_error = ''
        self.touch_try = None             # (on, until): the Devices window's switch, changed but not saved yet
        self.touch_failed_at = 0.0
        self.touch_lock = threading.Lock()
        self.pads = []                    # head pads touched now: [FL, ML, BL, FR, MR, BR]
        self.pads_at = [0.0] * 6          # when each pad was last touched (a quick tap still shows)
        self.asleep = 0.0                 # since when he sleeps, 0 = awake (sleep.py, and the next lines)
        self.woke_at = 0.0
        self.active_at = time.time()      # something last happened around him: a face, a sound, a movement, a touch, words
        self.sleep_after = random.uniform(*sleep_mod.QUIET_S)
        self.light = None                 # {'at', 'mean', 'top', 'dark'}: his last picture's brightness
        self.dark_since = None
        self.quiet_cam = False            # a picture only to see if it is dark: not in the log
        self.thoughts, self.thought_n, self.angles, self.views = [], 0, [], []     # what he murmured and saw (fresh.py)
        self.you = self.away = self.left = None    # looking back at the person (regard.py)
        self.keeping = False              # "keep looking at that": until your words move him
        self.body_at = 0.0                # his last body move ended then: its noise is his own
        self.acting = 0                   # gestures of the AI's running now (_act): a tap stops them
        self.think_gen, self.thinker = 0, None    # his thinking light and fidgets while the AI thinks (thinker.py, 2.53.0)
        self.felt = None                  # {'kind', 'what', 'at'}: a touch the AI has not been told yet (touch.py)
        from . import ring_talk
        self.glow = ring_talk.Glow(self)  # the ring blinks with his voice, in the colour of the feeling
        self.mood_shown, self.mood_shown_at = 'calm', 0.0    # the mood his eye/body last showed (perform, 2.49.0)
        self.ring_until = 0.0             # a light the AI asked for shows until then: thinking/off cues leave it
        self.ring_on = None               # the device's Light Ring switch, as last applied
        self.eye_on = None                # the device's Eye switch, as last applied
        self.picture_until = 0            # a picture from the chat covers his eye until then (screen.py)
        self.joined_at = time.time()
        self.last_seen = time.time()
        self.alive = True
        self._wlock = threading.Lock()
        self._pending = {}                # request id -> [Event, reply]
        self._next_id = 1

    def touch_sync(self):
        """The head pads on or off on Jibo: the window's unsaved switch while its Touch tab is open, else the saved one."""
        if 'touch' not in self.has:
            return
        with self.touch_lock:
            now, t = time.time(), self.touch_try
            if t and now >= t[1]:
                self.touch_try = t = None             # the window was left without Save
            on = t[0] if t else (self.options or {}).get('touch_enabled', True) is not False
            if self.touch_on is on or now - self.touch_failed_at < 3:
                return
            out = self.request({'type': 'touch', 'on': on}, timeout=5)
            if out.get('ok'):
                self.touch_on, self.touch_error, self.touch_failed_at = on, '', 0.0
                if not on:
                    self.pads, self.pads_at = [], [0.0] * 6
            else:
                self.touch_failed_at = time.time()
                self.touch_error = str(out.get('error') or 'Jibo did not answer.')
                logger.warning(f"[JIBO] {self.friendly}: touch {'on' if on else 'off'} failed: {self.touch_error}")

    def touched(self, pads):
        now, old = time.time(), self.pads
        self.pads = [bool(p) for p in pads][:6] if isinstance(pads, list) else []
        for i, on in enumerate(self.pads):
            if on or (i < len(old) and old[i]):
                self.pads_at[i] = now

    def pads_lit(self, hold=0.4):
        """The six pads for the page: touched now, or a moment ago."""
        now = time.time()
        return [(i < len(self.pads) and self.pads[i]) or now - self.pads_at[i] < hold for i in range(6)]

    def handled(self):
        """A hand is on his head, or just left it: he does not move by himself. A pad stuck on for 30 s does not count."""
        return time.time() - max(self.pads_at) < (30 if any(self.pads) else 1.5)

    def searching(self):
        """Turning step by step to find the person: only the person's words or a stop end it, not the AI's extras."""
        return self.search_on != 0 and self.search_on == self.search_gen

    def stays_still(self):
        """'When on his own' = Stays still: he holds his spot (user 2026-12-15: like a watch dog)."""
        return (self.options or {}).get('curious') == 'off'

    def holds_look(self):
        """He thinks or murmurs about what he sees: nothing but a person talking to him or touching him moves him."""
        return self.keeping or (self.holding or time.time() < self.hold_until) and not (self.talk and self.talk.state != 'idle')

    def speaking(self):
        return time.time() < max(self.speaking_until, self.noise_until)      # noise: an animation with sound

    def will_speak(self, seconds):
        """A sentence of `seconds` starts now (queued after one still playing)."""
        self.speaking_until = max(self.speaking_until, time.time()) + seconds + 0.3

    @property
    def friendly(self):
        """Red-Maple-Cookie-River -> Black"""
        return self.name.split('-')[0] or self.name

    def send(self, msg):
        data = (json.dumps(msg) + '\n').encode()
        with self._wlock:
            self.sock.sendall(data)

    def request(self, msg, timeout=15):
        """Send one message that carries an id and wait for the robot's {type: result, id}."""
        if msg.get('type') == 'body' and msg.get('action') == 'gesture' and 'lead' in self.has and 'lead' not in msg:
            from . import gestures
            ms = gestures.eye_lead(msg.get('path'))          # his eye first, then the body (skill 2.14.0)
            if ms:
                msg = dict(msg, lead=ms)
        ev = threading.Event()
        with self._wlock:
            rid = self._next_id
            self._next_id += 1
        box = [ev, None]
        self._pending[rid] = box
        sent, was = time.time(), dict(self.pose)
        try:
            self.send(dict(msg, id=rid))
            if not ev.wait(timeout):
                return {'ok': False, 'error': 'Jibo did not answer in time.'}
            out = box[1] or {'ok': False, 'error': 'no answer'}
            if msg.get('type') == 'body':
                self.body_at = time.time()
                self.note_pose(msg.get('action'), out)
                if msg.get('action') in ('lookat', 'look', 'step', 'home') and out.get('ok'):
                    # his look-at planner says "done" long before a big turn ends (log 2026-12-18 08:04:58: turn 180
                    # answered, 0.8 s later only 50 deg done, the picture showed the person): count on his real speed
                    moved = max(abs((self.pose['yaw'] - was['yaw'] + 180) % 360 - 180), abs(self.pose['pitch'] - was['pitch']))
                    self.body_at = max(self.body_at, sent + moved / TURN_SPEED_DEG_S)
            return out
        except OSError as e:
            return {'ok': False, 'error': f'Jibo is not connected ({e}).'}
        finally:
            self._pending.pop(rid, None)

    def note_pose(self, action, out):
        w = out.get('where')
        if isinstance(w, dict):
            self.pose = {'yaw': int(w.get('yaw') or 0), 'pitch': int(w.get('pitch') or 0)}
            if action in ('home', 'index', 'play', 'where'):
                self.front = self.pose['yaw']

    def answered(self, msg):
        if msg.get('id') == 'glow':                   # the ring following his voice (ring_talk.py): only counted
            self.glow.answer(msg)
            return
        box = self._pending.get(msg.get('id'))
        if box:
            box[1] = msg
            box[0].set()

    def close(self):
        self.alive = False
        try:
            self.talk.end('Jibo left')
        except Exception:
            pass
        for box in list(self._pending.values()):
            box[1] = {'ok': False, 'error': 'Jibo left.'}
            box[0].set()
        try:
            self.sock.close()
        except OSError:
            pass


class Hub:
    def __init__(self):
        self.version = VERSION
        self.alive = False
        self.robots = {}                  # robot key -> Robot
        self.bound = {}                   # device id -> robot key (None = whichever Jibo joins)
        self.lock = threading.Lock()
        self.on_change = None             # core's presence callback (device_driver.watch sets it)
        self.listener = None
        self.error = None
        self.test = None                  # the running page test: {'key', 'what', 'alive_at'}
        self.test_lock = threading.Lock()
        self.lines = {}                   # device id -> [(sentence, feelings)] waiting for their sound (step 10)
        self.cue_streams = {}             # device id -> (loop, queue) we gave core.devices.voice.listen

    # ---- life
    def start(self):
        self.alive = True
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        last = None
        for _ in range(10):                       # an old hub's socket may take a moment to go
            try:
                self.listener.bind(('0.0.0.0', PORT))
                last = None
                break
            except OSError as e:
                last = e
                _poke()
                time.sleep(0.5)
        if last is not None:
            self.error = f"port {PORT} is in use ({last})"
            logger.error(f"[JIBO] hub cannot listen: {self.error}")
            self.alive = False
            _release(self.listener)
            raise last
        self.listener.listen(8)
        from . import sdserver as sdserver_mod
        self.sd = sdserver_mod.SdServer()                 # Sapphire's image server runs while a Jibo is joined (2.56.0)
        for target, name in ((self._accept, 'accept'), (self._beacon, 'beacon'), (self._reaper, 'reaper'),
                             (self._test_watch, 'tests')):
            threading.Thread(target=target, daemon=True, name='jibo-' + name).start()
        if _in_wsl():
            threading.Thread(target=self._keep_bridge, daemon=True, name='jibo-bridge').start()
        self.curious = curious_mod.Curious(self)
        self.lively = lively_mod.Lively(self)             # alive while he listens
        from . import speaking as speaking_mod
        self.talking = speaking_mod.Talking(self)         # and while he talks (2.58.0)
        self.opener = opener_mod.Opener(self)             # he speaks first, once in a while
        self.senses = senses_mod.Senses(self)
        self.motion = motion_mod.Motion(self)
        self.touch = touch_mod.Touch(self)                # he feels your hand
        self.sleep = sleep_mod.Sleep(self)                # he sleeps when nothing happens
        self.idler = idles_mod.Idler(self)                # his own idle animations
        from . import thinker as thinker_mod
        self.thinker = thinker_mod.Thinker(self)          # he looks like he thinks while the AI thinks (2.53.0)
        logger.info(f"[JIBO] hub {VERSION} listening on {PORT}, beacon on {BEACON_PORT}")

    def stop(self):
        self.alive = False
        if getattr(self, 'sd', None):
            self.sd.hub_stopped()                         # a reload: the next hub keeps the same image server
        if getattr(self, 'curious', None):
            self.curious.stop()
        if getattr(self, 'lively', None):
            self.lively.stop()
        if getattr(self, 'opener', None):
            self.opener.stop()
        if getattr(self, 'touch', None):
            self.touch.stop()
        if getattr(self, 'sleep', None):
            self.sleep.stop()
        if getattr(self, 'idler', None):
            self.idler.stop()
        for dev in list(self.cue_streams):
            self._unfollow(dev)
        _release(self.listener)
        for r in list(self.robots.values()):
            r.close()
        self.robots.clear()
        logger.info("[JIBO] hub stopped")

    def _changed(self):
        cb = self.on_change
        if cb:
            try:
                cb()
            except Exception:
                pass

    # ---- the beacon: how a robot finds this PC
    def _beacon(self):
        # In WSL only the Windows bridge announces itself. With WSL's mirrored networking (.wslconfig since 2026-12-13)
        # this beacon reaches the house network too, but PORT itself is not reachable from there: Jibo heard two
        # addresses, kept jumping between them and did not join (2026-12-15).
        if _in_wsl():
            return
        msg = json.dumps({'sapphirebody': 1, 'port': PORT, 'version': VERSION}).encode()
        while self.alive:
            for ip in _local_ipv4():
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    s.bind((ip, 0))
                    s.sendto(msg, (ip.rsplit('.', 1)[0] + '.255', BEACON_PORT))
                    s.close()
                except OSError:
                    pass
            time.sleep(BEACON_EVERY)

    # ---- WSL: the Windows half beacons on the real network and pipes Jibo in
    def _keep_bridge(self):
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bridge.py')
        try:
            win_path = subprocess.check_output(['wslpath', '-w', here], text=True).strip()
        except Exception as e:
            logger.error(f"[JIBO] WSL bridge: cannot name bridge.py for Windows ({e})")
            return
        python = _windows_python()
        if not python:
            logger.error("[JIBO] WSL bridge: no Windows Python found (py.exe or python.exe); Jibo cannot reach Sapphire")
            return
        logger.info(f"[JIBO] Sapphire runs in WSL: Jibo joins through the Windows bridge ({python} {win_path}), "
                    f"port {BRIDGE_PORT}")
        # A bridge from before a plugin reload keeps piping into the stopped hub (stale WSL relay): replace it.
        # Only our own bridge.py is matched.
        try:
            ps = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
            if os.path.exists(ps):
                subprocess.run([ps, '-NoProfile', '-NonInteractive', '-Command',
                                "Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='py.exe' OR "
                                "Name='pythonw.exe'\" | Where-Object { $_.CommandLine -like '*plugins\\jibo\\bridge.py*' }"
                                " | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
                logger.info("[JIBO] WSL bridge: any old bridge replaced")
        except Exception as e:
            logger.info(f"[JIBO] WSL bridge: old bridge not replaced ({e})")
        first = True
        while self.alive:
            try:          # a second copy exits at once when one already holds the port
                p = subprocess.Popen([python, win_path, '--listen', str(BRIDGE_PORT), '--hub', str(PORT)],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
                if first:                             # any old bridge is gone: a quick exit now means trouble
                    first = False
                    time.sleep(4)
                    if self.alive and p.poll() is not None:      # not when a reload just replaced this hub and its bridge
                        logger.error(f"[JIBO] WSL bridge stopped at once (exit {p.returncode}): another program probably "
                                     f"uses port {BRIDGE_PORT} on Windows; Jibo cannot join")
            except Exception as e:
                logger.warning(f"[JIBO] WSL bridge did not start: {e}")
            for _ in range(60):
                if not self.alive:
                    return
                time.sleep(1)

    # ---- connections
    def _accept(self):
        while self.alive:
            try:
                sock, addr = self.listener.accept()
            except OSError:
                return
            if not self.alive:
                sock.close()
                return
            threading.Thread(target=self._serve, args=(sock, addr), daemon=True, name='jibo-conn').start()

    def _serve(self, sock, addr):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        f = sock.makefile('rb')
        try:
            first = f.readline(200).decode('ascii', 'replace').split()
            if first[:1] == ['JIBOBRIDGE']:           # through the Windows bridge: the robot's real address
                if first[1:2] and first[1] != '127.0.0.1':
                    addr = (first[1], 0)
                first = f.readline(200).decode('ascii', 'replace').split()
        except (OSError, IndexError):
            sock.close()
            return
        if len(first) >= 3 and first[0] == 'JIBOBODY' and first[2] == 'control':
            self._control(sock, f, addr)
        elif len(first) >= 4 and first[0] == 'JIBOBODY' and first[2] == 'mic':
            self._mic(sock, f, first[3])
        elif len(first) >= 5 and first[0] == 'JIBOBODY' and first[2] == 'cam':
            self._cam(sock, f, first[3], first[4])
        else:
            sock.close()

    def _cam(self, sock, f, key, kind):
        robot = self.robots.get(key)
        if robot is None or kind not in ('jpeg', 'webm'):
            sock.close()
            return
        level = logging.DEBUG if robot.quiet_cam else logging.INFO
        logger.log(level, f"[JIBO] {robot.friendly}: camera feed open ({'live video' if kind == 'webm' else 'photos'})")
        try:
            if kind == 'jpeg':
                n = robot.camera.read_jpegs(f)
                logger.log(level, f"[JIBO] {robot.friendly}: camera photos ended ({n} pictures)")
            elif camera_mod.live_ok():
                logger.warning(f"[JIBO] {robot.friendly}: {camera_mod.live_ok()}")
            else:
                n, published = robot.camera.read_webm(f)
                logger.info(f"[JIBO] {robot.friendly}: live video ended ({n} frames, {published} shown)")
        except (OSError, ValueError) as e:
            logger.info(f"[JIBO] {robot.friendly}: camera feed ended: {e}")
        finally:
            try:
                sock.close()
            except OSError:
                pass

    def _mic(self, sock, f, key):
        robot = self.robots.get(key)
        if robot is None:
            sock.close()
            return
        ears = robot.ears
        ears.connected, ears.connected_at = True, time.time()
        logger.info(f"[JIBO] {robot.friendly}: microphone stream open")
        try:
            while self.alive and robot.alive:
                data = f.read1(4096) if hasattr(f, 'read1') else f.read(4096)
                if not data:
                    break
                ears.feed(data)
        except OSError:
            pass
        finally:
            ears.stream_ended()
            logger.info(f"[JIBO] {robot.friendly}: microphone stream closed")
            try:
                sock.close()
            except OSError:
                pass

    def _control(self, sock, f, addr):
        robot = None
        try:
            join = json.loads(f.readline(65536) or b'{}')
            if join.get('type') != 'join':
                sock.close()
                return
            robot = Robot(self, sock, addr, join)
            with self.lock:
                old = self.robots.get(robot.key)
                self.robots[robot.key] = robot
            if old:
                old.close()
            self._bind_all()
            robot.send({'type': 'joined', 'hub': VERSION, 'device': robot.device_id or ''})
            logger.info(f"[JIBO] {robot.name} joined from {robot.addr} (skill {robot.version}, has {robot.has})")
            self._changed()
            self.sd.robot_joined()
            threading.Thread(target=self.motion.sync, args=(robot,), daemon=True, name='jibo-where').start()
            threading.Thread(target=self._fetch_from, args=(robot,), daemon=True, name='jibo-library').start()
            for line in f:
                robot.last_seen = time.time()
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                self._on_message(robot, msg)
        except (OSError, ValueError) as e:
            logger.info(f"[JIBO] control connection ended: {e}")
        finally:
            if robot is not None:
                with self.lock:
                    if self.robots.get(robot.key) is robot:
                        del self.robots[robot.key]
                robot.close()
                self._bind_all()
                logger.info(f"[JIBO] {robot.name} left")
                self._changed()
                if self.alive and not self.robots:        # not while this hub is being replaced by a reload
                    self.sd.no_robots()
            else:
                try:
                    sock.close()
                except OSError:
                    pass

    def _fetch_from(self, robot):
        """What this computer does not have yet and Jibo does: the list of his animations and his own laughs. Asked for
        once and kept (animlib.STORE); none of it comes with the plugin."""
        try:
            if robot.animdb and not animlib.have(robot.animdb):
                self._fetch_library(robot)
            from . import sounds
            if 'sounds' in robot.has and not sounds.complete():
                logger.info(f"[JIBO] {robot.friendly}: {sounds.fetch(robot)}")
        except Exception as e:
            logger.warning(f"[JIBO] {robot.friendly}: his library or sounds were not stored: {e}")

    def _fetch_library(self, robot):
        """An animation library not seen before (animlib.py)."""
        first = not animlib.pc_md5()                      # none at all until now: everything that looked there found nothing
        out, ok = robot.request({'type': 'animdb'}, timeout=120), False
        try:
            ok = bool(out.get('ok')) and animlib.save(robot.animdb, out.get('text'))
        except (OSError, ValueError) as e:
            out = {'error': str(e)}
        if ok:
            robot.lib = robot.animdb
            if first:
                from . import expressions, gestures
                expressions.reset()
                gestures.reset()
                idles_mod.reset()
                self.talking.check()
                self.thinker.reset()
        logger.info(f"[JIBO] {robot.friendly}: animation library {robot.animdb[:8]} "
                    + (f"stored: {len(idles_mod.rows(robot.lib))} idle animations" if ok
                       else f"not received ({out.get('error') or 'bad file'}): asked again when he joins next"))

    def _on_message(self, robot, msg):
        t = msg.get('type')
        if t == 'ping':
            robot.send({'type': 'pong'})
        elif t == 'result':
            robot.answered(msg)
        elif t == 'log':
            logger.info(f"[JIBO] {robot.friendly} says: {str(msg.get('text') or '')[:2000]}")
        elif t == 'follow' and getattr(self, 'senses', None) and robot.device_id:
            self.senses.on_follow(robot, msg)
        elif t == 'picture':                       # a tap on his screen took the picture away (skill 2.18.0)
            from . import screen
            screen.gone(robot, str(msg.get('gone') or 'gone'))
        elif t == 'touch':
            was = robot.pads
            robot.touched(msg.get('pads'))
            if getattr(self, 'touch', None):
                try:
                    self.touch.on_touch(robot, was)
                except Exception as e:
                    logger.warning(f"[JIBO] {robot.friendly}: touch: {e}")
        elif t in ('stir', 'presence') and getattr(self, 'senses', None) and robot.device_id:
            try:
                (self.senses.on_stir if t == 'stir' else self.senses.on_presence)(robot, msg)
            except Exception as e:
                logger.warning(f"[JIBO] {robot.friendly}: {t}: {e}")

    def _reaper(self):
        """A robot that went away without closing (power off, Wi-Fi gone) is dropped after SILENT_S."""
        while self.alive:
            time.sleep(5)
            for r in list(self.robots.values()):
                if time.time() - r.last_seen > SILENT_S:
                    logger.info(f"[JIBO] {r.name} silent for {SILENT_S:.0f} s: dropped")
                    r.close()
                elif r.touch_try and time.time() >= r.touch_try[1]:
                    try:
                        r.touch_sync()
                    except Exception as e:
                        logger.warning(f"[JIBO] {r.friendly}: touch: {e}")

    # ---- tests from the Jibo Avatar page (app/index.js -> routes/test.py)
    # A test runs only while its page is open and looking at it: the page checks in every 2 s, and leaving the page,
    # switching browser or page tabs, or closing it ends the test (the page says so, or stops checking in).
    # ---- her voice -> Jibo's speaker
    PLAYS = {'type': 'audio/wav', 'rate': 24000, 'channels': 1}     # Kokoro's own rate: her voice kept rich

    def show_emoji(self, robot, name, why):
        """An emoji picture on his eye ('whale'); True if shown. Logged for the AI (robot.did)."""
        from . import expressions
        if robot.eye_on is False:
            return False
        path, back = expressions.emoji(name)
        if not path:
            return False
        out = robot.request({'type': 'eye', 'action': 'play', 'path': path, 'out': back, 'hold': 3000}, timeout=20)
        logger.info(f"[JIBO] {robot.friendly}: emoji {privacy.words(name, robot)} on his eye ({why})"
                    + ('' if out.get('ok') else f" not shown: {out.get('error')}"))
        if out.get('ok'):
            self.motion.did(robot, f"showed the {name} emoji on your eye")
            robot.eye_moved_at = time.time() + 3
        return bool(out.get('ok'))

    def show_asked(self, robot, words):
        """'show me a whale': his emoji if he has one. Else a picture from the web goes with the words to the chat
        (user 2026-12-11: the AI only WROTE *calls web_view_images ...*, never called it). Returns turn images."""
        from . import expressions
        what = feelings_mod.show_request(words)
        if not what:
            return None
        name = expressions.find_emoji(what)
        if name and robot.eye_on is not False and expressions.emoji(name)[0]:
            # shown on its own thread: his answer does not wait for the eye animation (it held it ~3 s)
            threading.Thread(target=self.show_emoji, args=(robot, name, 'from your words'), daemon=True).start()
            robot.hint = (f"They asked to see a {what}: the {name} emoji is on your eye now. Say so briefly.", time.time())
            return None
        if privacy.is_private(robot):                 # nothing from a private chat goes to the web
            robot.hint = (f"They asked to see a {what}. Jibo has no {what} emoji, and this chat is private, so the web was "
                          f"not searched. Say so briefly.", time.time())
            logger.info(f"[JIBO] {robot.friendly}: no emoji for what they asked to see; private chat: the web is not searched")
            return None
        query = what + (' emoji' if re.search(r'\bemoji', str(words), re.I) else '')
        box = []                                      # at most WEB_WAIT_S: his answer never waits long for the web
        th = threading.Thread(target=lambda: box.append(web_pictures(query)), daemon=True, name='jibo-web')
        th.start()
        th.join(WEB_WAIT_S)
        pics = box[0] if box else []
        if pics:
            robot.hint = (f"They asked to see a {what}. Jibo has no {what} emoji, so a picture of one from the web is "
                          f"with their words in the chat. Tell them it is on the screen; one short sentence.", time.time())
            logger.info(f"[JIBO] {robot.friendly}: no emoji for {privacy.words(what, robot)}: {len(pics)} web picture(s) go to the chat")
            from . import screen
            screen.show(robot, [_pic_bytes(p) for p in pics], 'a picture from the web')
            return pics
        robot.hint = (f"They asked to see a {what}. Jibo has no {what} emoji and the web search found no picture. "
                      f"Say so briefly.", time.time())
        logger.info(f"[JIBO] {robot.friendly}: no emoji and no web picture for {privacy.words(what, robot)}")
        return None

    def picture(self, robot, kind='quick'):
        """One JPEG right now, or None (the camera is off again afterwards); kind: which camera and size (sight.py). Not during a page
        test of this Jibo. Used by the AI's camera look, his curious looks, and words that ask him to see."""
        t = self.test
        if t and t.get('key') == robot.key:
            return None
        if (robot.options or {}).get('camera_enabled') is False:
            return None
        from . import sight
        side, size = sight.KINDS.get(kind, sight.KINDS['quick'])
        back = sight.square_up(self, robot, side) if size == 'full' else None
        # his body first stops and then stays still for the picture: what it shows is where he looks (user 2026-12-16:
        # "the image was too soon ... the description was wrong")
        still = robot.body_lock.acquire(timeout=PICTURE_WAIT_S)
        try:
            wait = min(PICTURE_MAX_WAIT_S, robot.body_at + PICTURE_SETTLE_S - time.time())
            if wait > PICTURE_SETTLE_S + 0.2:
                logger.info(f"[JIBO] {robot.friendly}: the picture waits {wait:.1f} s for his turn to end")
            time.sleep(max(0.0, wait))
            jpeg = self._picture(robot, side, size)
            if not jpeg and robot.alive and robot.picture_late:      # his photo service gave nothing for once (log 2026-12-16 11:50:55)
                logger.info(f"[JIBO] {robot.friendly}: no picture came from his {side} camera in {PICTURE_COME_S:.0f} s: once more")
                jpeg = self._picture(robot, side, size)
        finally:
            if still:
                robot.body_lock.release()
            if back:
                threading.Thread(target=sight.face_again, args=(self, robot, back), daemon=True, name='jibo-face-again').start()
        return jpeg or None                           # already the right way round (camera.py)

    def _picture(self, robot, side='left', size='half'):
        robot.picture_late = False
        with robot.camera_lock:
            feed, seq = robot.camera, robot.camera.seq
            out = robot.request({'type': 'camera', 'mode': side, 'size': size}, timeout=15)
            try:
                if not out.get('ok'):
                    logger.info(f"[JIBO] {robot.friendly}: no picture: {out.get('error')}")
                    return None
                _, jpeg = feed.wait_newer(seq, timeout=PICTURE_COME_S)
                robot.picture_late = not jpeg
            finally:
                robot.request({'type': 'camera', 'mode': 'off'}, timeout=10)
                feed.clear()
        if jpeg:
            if not robot.quiet_cam:
                robot.photo_at = time.time()
            sleep_mod.note_light(robot, jpeg)
            if size == 'full':
                logger.info(f"[JIBO] {robot.friendly}: a detailed picture from his {side} camera ({len(jpeg) // 1024} KB)"
                            + ('' if 'photo_full' in robot.has else ': small size, the full one needs skill 2.15.0'))
        return jpeg

    def voice_for(self, audio, kind, volume=1.0):
        """Her voice as Jibo plays it: {'type': 'speak', 'rate', 'pcm' (base64)} and its seconds."""
        import base64, wave
        import numpy as np
        from core.devices import voice
        wav, why = voice.fit(audio, kind, self.PLAYS)
        if wav is None:
            raise RuntimeError(f"her voice could not be made for Jibo: {why}")
        with wave.open(io.BytesIO(wav)) as w:
            rate, pcm = w.getframerate(), w.readframes(w.getnframes())
        if abs(volume - 1.0) > 0.02:
            a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) * volume
            pcm = np.clip(a, -32767, 32767).astype(np.int16).tobytes()
        return {'type': 'speak', 'rate': rate, 'pcm': base64.b64encode(pcm).decode('ascii')}, len(pcm) / 2.0 / rate

    def test_start(self, robot, what, msg, timeout=8):
        """Run one test on a robot (msg: a request without id), replacing any test that runs."""
        with self.test_lock:
            old = self.test
            self.test = {'key': robot.key, 'what': what, 'alive_at': time.time()}
        robot.keeping, robot.away = False, None
        if old and old['key'] != robot.key:
            self._test_end(old, 'another Jibo is being tested')
        return robot.request(msg, timeout=timeout)

    def test_alive(self):
        with self.test_lock:
            if self.test:
                self.test['alive_at'] = time.time()
                return True
        return False

    def test_stop(self, why):
        with self.test_lock:
            old, self.test = self.test, None
        if old:
            self._test_end(old, why)
        return bool(old)

    def _test_end(self, test, why):
        r = self.robots.get(test['key'])
        if r and r.alive:
            if test['what'] == 'light':
                r.request({'type': 'light', 'effect': 'off'}, timeout=5)
            elif test['what'] == 'eye':
                r.request({'type': 'eye', 'action': 'stop'}, timeout=5)
            elif test['what'] == 'body':
                # The Stop button (or a Re-Index / the body switched off): end a running move, he stays put. Any other
                # end means the page was left, closed or hidden: for safety he goes home (user rule 2026-12-11).
                if why in ('Stop pressed', 'Re-Index pressed', 'the body was turned off'):
                    r.request({'type': 'body', 'action': 'stop'}, timeout=10)
                else:
                    r.request({'type': 'body', 'action': 'home'}, timeout=45)     # unwinding 720 deg takes 16 s
                r.post = None                     # his spot is where the test left him
                self.motion.hold_post(r)
            elif test['what'] == 'voice':
                r.request({'type': 'speak', 'action': 'stop'}, timeout=5)
                if r.acting and why not in ('the sound ended', 'the sentence ended'):      # the move of a sound (sound_move)
                    r.request({'type': 'body', 'action': 'stop' if why == 'Stop pressed' else 'home'}, timeout=15)
                elif why == 'Stop pressed':
                    r.request({'type': 'eye', 'action': 'stop'}, timeout=5)
            elif test['what'] == 'camera':
                r.request({'type': 'camera', 'mode': 'off'}, timeout=10)
                r.camera.clear()
        logger.info(f"[JIBO] test {test['what']} on {test['key'][:12]} ended: {why}")

    def _test_watch(self):
        while self.alive:
            time.sleep(1)
            with self.test_lock:
                t = self.test
                gone = t and time.time() - t['alive_at'] > TEST_ALIVE_S
                if gone:
                    self.test = None
            if gone:
                self._test_end(t, f"the page stopped checking in ({TEST_ALIVE_S:.0f} s)")

    # ---- which robot is which device
    def bind(self, device_id, robot_key):
        with self.lock:
            self.bound[device_id] = robot_key
        self._bind_all()

    def unbind(self, device_id):
        with self.lock:
            self.bound.pop(device_id, None)
        self._bind_all()

    def _bind_all(self):
        with self.lock:
            robots = list(self.robots.values())
            bound = dict(self.bound)
            taken = set()
            for r in robots:
                r.device_id = None
            for dev, key in bound.items():            # devices that named their robot first
                if key and key in self.robots:
                    self.robots[key].device_id = dev
                    taken.add(key)
            for dev, key in bound.items():            # then "whichever Jibo joins"
                if not key:
                    free = [r for r in robots if r.key not in taken]
                    if free:
                        free[0].device_id = dev
                        taken.add(free[0].key)

        for dev in bound:                             # her cues for each Jibo device
            self._follow(dev)
        for dev in [d for d in self.cue_streams if d not in bound]:
            self._unfollow(dev)

    # ---- her cues for a device (core.devices.voice.cue): thinking, tool, idle, error, standdown
    # core hands them over with loop.call_soon_threadsafe(_offer, queue, item) and _offer calls queue.put_nowait:
    # a stand-in loop and queue take them straight here, no event loop needed.
    class _Now:
        @staticmethod
        def call_soon_threadsafe(fn, *args):
            fn(*args)

    class _Inbox:
        def __init__(self, hub, device_id):
            self.hub, self.device_id = hub, device_id

        def put_nowait(self, item):
            self.hub._cue(self.device_id, item)

        def get_nowait(self):
            raise IndexError

    def _follow(self, device_id):
        if device_id in self.cue_streams:
            return
        try:
            from core.devices import voice
        except Exception:
            return
        pair = (self._Now(), self._Inbox(self, device_id))
        self.cue_streams[device_id] = pair
        voice.listen(device_id, *pair)

    def _unfollow(self, device_id):
        pair = self.cue_streams.pop(device_id, None)
        if pair:
            try:
                from core.devices import voice
                voice.unlisten(device_id, *pair)
            except Exception:
                pass

    def _cue(self, device_id, item):
        if item is None:                              # core ended this stream (too many): follow again
            self.cue_streams.pop(device_id, None)
            threading.Timer(1.0, self._follow, args=(device_id,)).start()
            return
        state = item.get('state') if isinstance(item, dict) else None
        robot = self.robot_for(device_id)
        if not robot or state not in ('thinking', 'tool', 'idle', 'error', 'standdown'):
            return
        talk = robot.talk
        if state == 'standdown':
            talk.end('another listener took this wake')
        elif state in ('thinking', 'tool'):
            if talk.state == 'busy':
                talk.show(state)
        else:
            talk.turn_over(state)

    # ---- feelings: the AI's stage directions ("*light ring pulses warm amber*"), never spoken (hooks/speech.py).
    # Kept per Jibo for actions later (user 2026-12-11: "they are classified as feelings, we can use that later").
    def feeling(self, device_id, text):
        """Keep (and log) a feeling. Its action is played with its sentence: line() / act_now()."""
        text = str(text or '').strip()[:200]
        if not text:
            return False
        robot = self.robot_for(device_id)
        if robot is not None and any(t == text and time.time() - at < 10 for at, t in robot.feelings[-3:]):
            return False                              # the same one again (the stream, then core's whole-reply lane)
        logger.info(f"[JIBO] {robot.friendly if robot else device_id}: feeling (not spoken): {privacy.words(text, robot)}")
        if robot is not None:
            robot.feelings.append((time.time(), text))
            del robot.feelings[:-20]
        return True

    # ---- his reply, sentence by sentence (v2 step 10): what each one does as it starts playing.
    # hooks/speech.py hands over each spoken sentence of Jibo's stream with the feelings written before it (line);
    # device_driver.play() takes the next one as it sends that sentence's sound (next_line), and the moves start when
    # its sound starts (his speaker may still be playing the one before).
    def clear_lines(self, device_id):
        self.replies = getattr(self, 'replies', 0) + 1
        self.lines[device_id] = []
        robot = self.robot_for(device_id)
        if robot is not None:
            robot.glow.new_reply()

    def line(self, device_id, text, feelings):
        self.lines.setdefault(device_id, []).append((str(text or ''), list(feelings or [])))
        robot = self.robot_for(device_id)
        if robot is not None:
            robot.said = robot.said[-20:] + [str(text or '')]
        del self.lines[device_id][:-30]

    def next_line(self, device_id):
        q = self.lines.get(device_id) or []
        return q.pop(0) if q else (None, [])

    def act_now(self, device_id, feelings):
        """Feelings with no words after them (a reply that was only a stage direction): now."""
        robot = self.robot_for(device_id)
        if robot is None or not feelings:
            return
        self.perform(robot, None, feelings, 0.0)
        from . import ring_talk, sounds
        if sounds.wanted(feelings):                   # "... *laughs*" at the very end: after the last sentence
            reply = getattr(self, 'replies', 0)

            def after():
                t0 = time.time()
                while self.lines.get(device_id) and time.time() - t0 < 90:
                    time.sleep(0.2)
                time.sleep(0.6)                       # the last one is on its way to his speaker
                if self.lines.get(device_id) or reply != getattr(self, 'replies', 0) or robot.hush:
                    return                            # stopped, or a new reply already
                kind = sounds.take(robot, feelings)
                if kind:
                    self.sound(robot, kind, ring_talk.speak(robot, None, feelings))
            threading.Thread(target=after, daemon=True, name='jibo-sound').start()

    def sound(self, robot, kind, mood):
        """A laugh, giggle, cry or sob by itself, after whatever he is saying. The robot's answer."""
        import base64
        from . import curious, ring_talk, sounds
        if (robot.options or {}).get('voice_enabled') is False:
            return {'ok': False, 'error': "Jibo's voice is turned off in its settings."}
        data = sounds.pcm(kind, curious.MURMUR if robot.murmur else 1.0)
        if not data:
            return {'ok': False, 'error': f'no {kind} sound'}
        robot.glow.say(mood, ring_talk.levels(data, 24000))
        robot.will_speak(len(data) / 48000.0)
        out = robot.request({'type': 'speak', 'rate': 24000, 'pcm': base64.b64encode(data).decode('ascii')}, timeout=15)
        logger.info(f"[JIBO] {robot.friendly}: {kind} sound" + ('' if out.get('ok') else f" not played: {out.get('error')}"))
        return out

    SOUND_MOVES = {'laugh': 'laugh', 'giggle': 'laugh', 'cry': 'sad', 'sob': 'sad'}

    def sound_move(self, robot, kind, n=None):
        """The move that goes with a sound made by itself (the page's buttons, the AI's speaker action; in a reply
        perform() does it): one of his own body+eye gestures, or the eye alone with Body off. (seconds it takes, its name)"""
        from . import expressions, gestures
        name = self.SOUND_MOVES.get(kind)
        if robot.body_on is not False and not robot.holds_look():
            path, i, total = gestures.pick(name, n or random.randint(1, 99))
            if not path:
                return 0.0, ''
            frames = next((v.get('duration') for v in gestures._db().values() if v.get('path') == path), 0)
            msg, seconds, what = {'type': 'body', 'action': 'gesture', 'path': path}, \
                frames / 30.0 + (gestures.eye_lead(path) / 1000.0 if 'lead' in robot.has else 0), f'gesture {name} {i}/{total}'
        elif robot.eye_on is not False:
            path, back = expressions.eye_move(name)
            if not path:
                return 0.0, ''
            msg, seconds, what = {'type': 'eye', 'action': 'play', 'path': path, 'out': back, 'hold': 1200}, 2.5, f'eye {name}'
        else:
            return 0.0, ''
        robot.eye_moved_at = time.time()
        threading.Thread(target=self._act, args=(robot, what, msg, 40, f'{kind} sound'), daemon=True, name='jibo-sound-move').start()
        return seconds, what

    @staticmethod
    def seeking(robot):
        """He is looking for something, picture after picture (look.py)."""
        s = robot.talk.seek if robot.talk else None
        return bool(s and s['find'])

    @staticmethod
    def tool_moved(robot):
        """Did the AI's own look/turn tool move him, or its camera tool show it the view, during this answer? Its words
        describe that picture: a *looks up* after them points him away from it (log 2026-12-18 07:47:25)."""
        at = max(robot.tool_moved_at, getattr(robot, 'tool_seen_at', 0.0))
        talk = robot.talk
        start = talk.busy_since if talk and talk.busy_since else 0.0
        return at >= start - 0.5 and time.time() - at < motion_mod.WORDS_HOLD_S

    def perform(self, robot, text, feelings, delay, mood=None):
        """Ring, gesture and eye for one sentence (text may be None) and its feelings, `delay` s from now. `mood`: the one
        his ring and voice show for it (ring_talk): its eye/gesture plays when that mood starts (2.49.0)."""
        t = self.test
        if t and t.get('key') == robot.key:
            return                                    # a page test owns him
        from . import sight
        now = time.time()
        fresh = []
        for f in feelings or []:                      # the stream, then core's whole-reply lane: act once
            if any(f == g and now - at < 15 for at, g in robot.acted):
                continue
            robot.acted.append((now, f))
            fresh.append(f)
        del robot.acted[:-20]
        ring = gesture = eye = move = emoji = idle = None
        for f in fresh:
            ring = ring or feelings_mod.ring_action(f)
            em = feelings_mod.feeling_emoji(f)
            if em and emoji is None:
                emoji = em
                continue
            found = idles_mod.feeling(f, robot.lib)   # *plays pong*: one of his idle animations
            if found:
                idle = idle or found
                continue
            if sight.CLOSER.search(f):                # *looks closer*: a detailed picture follows (look.py), he holds still
                continue
            mv = feelings_mod.feeling_move(f)
            if mv and mv[0] in ('look', 'turn') and move is None:
                move = mv
            elif mv and mv[0] == 'gesture' and gesture is None:
                gesture = mv[1]
            elif mv and mv[0] == 'eye' and eye is None:
                eye = mv[1]
        if idle and not robot.idling.startswith('asked') and now - robot.idle_asked_at > idles_mod.AGAIN_S:
            if robot.holds_look():                    # he still talks about what he sees: after that
                row = None if robot.keeping else self.idler.choose(robot, idle)
                robot.want_idle = (row, now + delay) if row else None
            elif not self.seeking(robot):
                robot.idle_asked_at = now
                threading.Timer(max(0.0, delay), self.idler.start, args=(robot, idle, 'from the feeling')).start()
                gesture = eye = move = emoji = text = None
        if robot.idling.startswith('asked'):          # it plays: no other move or eye over it, his ring may
            gesture = eye = move = emoji = text = None
        why = 'feeling'
        if eye is None and gesture is None and move is None and emoji is None and text:
            eye, why = feelings_mod.sentence_eye(text), 'sentence'
            m_eye = MOOD_EYE.get(mood)
            if m_eye and (robot.mood_shown != mood or now - robot.mood_shown_at > MOOD_AGAIN_S):
                eye, why = m_eye, 'mood'              # the voice and ring change feeling: his face does too
            if eye and why == 'sentence' and now - robot.eye_moved_at < 4:
                eye = None                            # not one on every sentence
        body = robot.body_on is not False and not (robot.curious_turn and robot.stays_still())    # on watch: eye and ring only
        msgs = []
        if ring and robot.ring_on is not False:
            msgs.append(('ring ' + ring['effect'], ring, 5))
            robot.ring_until = now + delay + float(ring.get('seconds') or 0) + 1.5
        if gesture and gesture.startswith('glance_') and robot.curious_turn:
            move, gesture = ('look', gesture[len('glance_'):]), None   # on his own, a glance is a look that stays
        if move and body and motion_mod.already(robot, move[0], (move[1] or '').split(' ')[0]):
            logger.info(f"[JIBO] {robot.friendly}: {move[0]} {move[1] or ''} from the AI skipped: your words moved him already")
            move = None
        if move and body and move[0] in ('look', 'turn') and self.tool_moved(robot):
            # its tool look/turn already moved him and its words describe THAT picture: a second move from its *looks left*
            # turned him away from it and started another look (log 2026-12-18 07:35, 07:36: 45 + 45 deg, said twice)
            logger.info(f"[JIBO] {robot.friendly}: {move[0]} {move[1] or ''} from the AI skipped: its tool already moved him or gave it the picture")
            move = None
        if robot.holds_look():                        # his look belongs to these words: the eye shows the feeling
            if move and move[0] == 'look' and move[1] in ('left', 'right', 'up', 'down'):
                robot.want_look = move[1]             # he looks there with his next thought
            if gesture and eye is None:
                eye = next((e for e, g in feelings_mod.EYE_GESTURE.items() if g == gesture), None)
            move, gesture, body = None, None, False
        elif (gesture or eye) and body and lively_mod.keeps_look(robot) \
                and abs(int((robot.pose or {}).get('pitch') or 0)) > lively_mod.LEVEL_DEG:
            # you made him look up/down: a gesture ends with a level head and undid it, so "look higher" started from level
            # again (log 2026-12-18 17:36:41: happy_03 after "look up", then 15 deg again). The feeling goes to his eye.
            if gesture and eye is None:
                eye = next((e for e, g in feelings_mod.EYE_GESTURE.items() if g == gesture), None)
            gesture, body = None, False
        elif self.seeking(robot):                     # a gesture ends with a level head: he would look away from the floor
            if gesture and eye is None:
                eye = next((e for e, g in feelings_mod.EYE_GESTURE.items() if g == gesture), None)
            move = gesture = None                     # and look.py turns him, one way around
        cmd = None
        if move and body:
            kind, where = move
            if kind == 'turn':                        # his whole body, a step further each time (motion.py)
                side, little = (where or 'left').split(' ')[0], ' little' in (where or '')
                cmd = ('turn', 'left' if side == 'around' else side,
                       180 if side == 'around' else motion_mod.STEP if little else motion_mod.TURN_DEG)
            elif kind == 'search':
                cmd = ('search', feelings_mod.side_of(' '.join(fresh)))
            elif kind == 'home':
                cmd = ('home',)
            else:                                     # look left/right/up/down/center/you (motion.py logs and tracks it)
                cmd = ('look', where)
            if cmd:
                msgs.append(('motion', cmd, 0))
            robot.want_look, robot.looked = None, where
            gesture = None                            # a gesture ends at rest: it would undo the look
        # an eye feeling moves his head and body too (Jibo's own body+eye gesture), when Body is on
        if eye and body and not gesture and not move and not self.seeking(robot) and eye in feelings_mod.EYE_GESTURE \
                and (why == 'feeling' or why == 'mood' and now - robot.gesture_at > 4 or now - robot.gesture_at > 8):
            gesture, eye = feelings_mod.EYE_GESTURE[eye], None
        if gesture and body:
            from . import gestures as gestures_mod
            path, n, total = gestures_mod.pick(gesture, random.randint(1, 99))
            if path:
                msgs.append((f'gesture {gesture} {n}/{total}', {'type': 'body', 'action': 'gesture', 'path': path}, 40))
                robot.gesture_at = robot.eye_moved_at = now + delay
                eye = None                            # a gesture moves his eye too
        if mood in MOOD_EYE and (eye or gesture) or mood in ('calm', 'curious'):
            robot.mood_shown, robot.mood_shown_at = mood, now     # shown once when it starts, again after MOOD_AGAIN_S
        if emoji and robot.eye_on is not False:        # *shows a whale emoji*: his own emoji picture
            msgs.append((f'emoji {emoji}', ('emoji', emoji), 0))
            eye, gesture = None, None
        if eye and robot.eye_on is not False:
            from . import expressions
            path, out = expressions.eye_move(eye)
            if path:
                msgs.append((f'eye {eye}', {'type': 'eye', 'action': 'play', 'path': path, 'out': out, 'hold': 1200}, 20))
                robot.eye_moved_at = now + delay
        elif text and not msgs and robot.eye_on is not False and random.random() < 0.3:
            msgs.append(('blink', {'type': 'eye', 'action': 'blink'}, 5))
        if not msgs:
            return

        def go():
            for what, msg, timeout in msgs:
                threading.Thread(target=self._act, args=(robot, what, msg, timeout, why), daemon=True).start()
        if delay > 0.05:
            threading.Timer(delay, go).start()
        else:
            go()

    def _act(self, robot, what, msg, timeout, why):
        if robot.searching() and (what == 'motion' or what.startswith('gesture')):
            logger.info(f"[JIBO] {robot.friendly}: {what} (from the {why}) skipped: he is looking for the person")
            return
        if what == 'motion':                          # turn / search / home: motion.py, one move at a time
            if self.motion.start(robot, msg, f'from the {why}'):
                robot.ai_moved_at = time.time()
            return
        if what.startswith('emoji '):
            self.show_emoji(robot, msg[1], f'from the {why}')
            return
        out = {'ok': True}
        for m in (msg if isinstance(msg, list) else [msg]):      # a list: one after another
            if m.get('type') == 'body':
                robot.search_gen += 1                 # a move of the AI's ends a search
                robot.acting += 1
                try:
                    with robot.body_lock:             # after any move still running, never "still moving"
                        out = robot.request(m, timeout=timeout)
                finally:
                    robot.acting -= 1
            else:
                out = robot.request(m, timeout=timeout)
            if not out.get('ok'):
                break
        if what.startswith('gesture') and out.get('ok'):
            self.motion.did(robot, f"did the gesture '{what.split()[1]}'")
        if what != 'blink' or not out.get('ok'):
            logger.info(f"[JIBO] {robot.friendly}: {what} (from the {why})"
                        + ('' if out.get('ok') else f" not done: {out.get('error')}"))

    # the eye animation for a word (expressions.py), for the conversation's "thinking"
    def eye_for(self, word):
        try:
            from . import expressions
            return expressions.feel(word, 1)
        except Exception:
            return None, None

    def robot_for(self, device_id):
        for r in list(self.robots.values()):
            if r.device_id == device_id and r.alive:
                return r
        return None

    def found(self):
        return [{'id': r.key, 'name': r.friendly, 'kind': 'Jibo', 'note': f"{r.name} at {r.addr}"}
                for r in list(self.robots.values()) if r.alive]


def _in_wsl():
    try:
        with open('/proc/version') as f:
            return 'microsoft' in f.read().lower()
    except OSError:
        return False


def _windows_python():
    if os.path.exists('/mnt/c/Windows/py.exe'):
        return '/mnt/c/Windows/py.exe'
    import glob
    for pattern in ('/mnt/c/Users/*/AppData/Local/Programs/Python/Python3*/python.exe',
                    '/mnt/c/Users/*/miniconda3/python.exe', '/mnt/c/Users/*/anaconda3/python.exe',
                    '/mnt/c/Python3*/python.exe'):
        found = sorted(glob.glob(pattern))
        if found:
            return found[-1]
    return None


def _local_ipv4():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:                                   # the address of the default route, in case the name lookup missed it
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('10.255.255.255', 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return [ip for ip in ips if not ip.startswith('127.') and not ip.startswith('169.254.')]

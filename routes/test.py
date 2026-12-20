"""The Jibo Avatar page's doors (app/index.js): tests that run only while the page is open and looked at.

    GET /api/plugin/jibo/test/robots                       the Jibo Avatar devices and whether their Jibo is here
    GET /api/plugin/jibo/test/ring?device=&effect=&r=&g=&b=&period=
                                                           start or change a light ring test
    GET /api/plugin/jibo/test/eye?device=&feel=|emoji=|blink=1&n=
                                                           play version n of an eye expression or emoji, or a
                                                           blink; answers when the eye is back to normal
    GET /api/plugin/jibo/test/eyes                         feeling and emoji words with their number of versions
    GET /api/plugin/jibo/test/ears?device=                 the microphone level and wake word, right now
    GET /api/plugin/jibo/test/camera?device=&mode=live|left|right|off
                                                           start / switch / stop the camera feed (a test)
    GET /api/plugin/jibo/test/frame?device=&after=         the next camera picture newer than `after` (image/jpeg,
                                                           X-Seq header; waits up to 2 s; 204 when none came)
    GET /api/plugin/jibo/test/voice?device=&text=          say this on Jibo in her voice (a test: ends with the page)
        &mood=&tempo=&pitch=&gain=&pause=&tremble=        ... in that feeling, with exactly these numbers (2.50.0)
    GET /api/plugin/jibo/test/moods                        the feelings of his voice: default, saved and current numbers
    GET /api/plugin/jibo/test/mood_save?mood=&tempo=&pitch=&gain=&pause=&tremble=  | &reset=1
                                                           keep these numbers for a feeling (or its default again)
    GET /api/plugin/jibo/test/body?device=&action=play|look|turn|home|stop&name=&direction=&speed=
                                                           move Jibo (a test: Stop ends a running move and he stays put;
                                                           leaving / closing / hiding the page sends him home)
    GET /api/plugin/jibo/test/reindex?device=              the Devices window's Re-Index: index Jibo's motors again
    GET /api/plugin/jibo/test/body?action=gestures         the gesture list; action=gesture&name=&n= plays version n
    GET /api/plugin/jibo/test/alive                        the page is still open and looked at (every 2 s)
    GET /api/plugin/jibo/test/stop?why=                    the page was left, hidden or closed: end the test

All are GETs declared live (Sapphire's rate meter allows 30 POSTs a minute; slider moves and check-ins pass that).
Route files are exec'd on their own: the hub is reached through sys (jibo_hub keeps it at sys._jibo_avatar_hub).
"""
import sys
import time

EFFECTS = ('color', 'glow', 'flicker', 'rainbow', 'off')
TEST_HOLD_MS = 1200      # a held expression relaxes this soon in a test (the robot's own default is 3.5 s)


def _hub():
    h = getattr(sys, '_jibo_avatar_hub', None)
    return h if (h is not None and h.alive) else None


def _devices():
    """Jibo Avatar devices: {device id: (label, light_enabled, eye_enabled)}."""
    try:
        from core.devices import engine
        rows = engine.rows()
    except Exception:
        return {}
    out = {}
    for dev_id, row in rows.items():
        part = next((p for p in row.get('parts') or [] if p.get('driver') == 'jibo'), None)
        if part is None:
            continue
        cfg = part.get('config') or {}
        out[dev_id] = (row.get('label') or dev_id, cfg.get('light_enabled', True) is not False,
                       cfg.get('eye_enabled', True) is not False, cfg.get('ears_enabled', True) is not False,
                       cfg.get('camera_enabled', True) is not False, cfg.get('voice_enabled', True) is not False,
                       cfg.get('jibo_volume'), cfg.get('body_enabled', True) is not False)
    return out


def robots(**_):
    hub = _hub()
    out = []
    for dev_id, (label, ring_on, eye_on, ears_on, cam_on, voice_on, _vol, body_on) in _devices().items():
        r = hub.robot_for(dev_id) if hub else None
        out.append({'device': dev_id, 'label': label, 'here': bool(r), 'robot': r.name if r else '',
                    'address': r.addr if r else '', 'lib': r.lib if r else '', 'skill': r.version if r else '', 'ring_on': ring_on, 'eye_on': eye_on,
                    'ears_on': ears_on, 'camera_on': cam_on, 'voice_on': voice_on, 'body_on': body_on})
    from plugins.jibo import jibo_hub
    return {'devices': out, 'hub': bool(hub), 'version': jibo_hub.VERSION}


def _num(query, key, lo, hi, default):
    try:
        v = float(query.get(key, default))
    except (TypeError, ValueError):
        v = default
    return min(hi, max(lo, v))


def ring(query=None, **_):
    query = query or {}
    hub = _hub()
    if not hub:
        return {'ok': False, 'error': 'The Jibo hub is not running: add a Jibo Avatar device first.'}, 409
    dev_id = str(query.get('device') or '')
    dev = _devices().get(dev_id)
    if not dev:
        return {'ok': False, 'error': 'No such Jibo Avatar device.'}, 404
    if not dev[1]:
        return {'ok': False, 'error': "The light ring is turned off in this device's Light Ring settings."}, 409
    robot = hub.robot_for(dev_id)
    if not robot:
        return {'ok': False, 'error': f"{dev[0]}'s Jibo is not here: start the Sapphire Avatar skill on the robot."}, 409
    effect = str(query.get('effect') or 'off')
    if effect not in EFFECTS:
        return {'ok': False, 'error': f"No ring effect '{effect}'."}, 400
    if effect == 'off':
        hub.test_stop('Off pressed')
        return {'ok': True}
    msg = {'type': 'light', 'effect': effect}
    if effect == 'rainbow':
        msg['period'] = _num(query, 'period', 1, 120, 6)
    else:
        if effect == 'glow' and query.get('period'):           # Every: seconds per breath (skill 2.11.1)
            msg['period'] = _num(query, 'period', 0.5, 20, 2.4)
        if effect == 'flicker' and query.get('period'):        # Every: seconds between flickers
            msg['period'] = _num(query, 'period', 0.05, 5, 0.11)
        msg['rgb'] = [round(_num(query, k, 0, 255, 0) / 255.0, 4) for k in ('r', 'g', 'b')]
    if query.get('recolor'):                                   # the colour picker moved: same effect, new colour
        t = hub.test
        if not t or t['key'] != robot.key or t['what'] != 'light':
            return {'ok': True, 'ended': True}                 # a late one, after Off: never light the ring again
        msg['recolor'] = True
    out = hub.test_start(robot, 'light', msg)
    if not out.get('ok'):
        hub.test_stop('the robot refused')
        return {'ok': False, 'error': out.get('error') or 'Jibo did not answer.'}, 502
    return {'ok': True}


def _beside(name):
    """<name>.py beside this plugin. Route files are exec'd on their own, so "from . import" does not work here: the module
    comes from the running hub's own package (2.59.1; the same one, so what Jibo sent is in it). With no hub, the plugin
    folder is loaded as a package of its own, again whenever a file of it changes."""
    import glob
    import importlib
    import importlib.machinery
    import importlib.util
    import os
    hub = _hub()
    package = type(hub).__module__.rpartition('.')[0] if hub else ''
    if package:
        try:
            return importlib.import_module(package + '.' + name)
        except ImportError:
            pass
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    stamp = max(int(os.path.getmtime(f)) for f in glob.glob(os.path.join(here, '*.py')))
    package = f'_jibo_avatar_page_{stamp}'
    if package not in sys.modules:
        spec = importlib.machinery.ModuleSpec(package, None, is_package=True)
        spec.submodule_search_locations = [here]
        sys.modules[package] = importlib.util.module_from_spec(spec)
    return importlib.import_module(package + '.' + name)


def _expressions():
    return _beside('expressions')


def eyes(query=None, **_):
    ex, hub = _expressions(), _hub()
    robot = hub.robot_for(str((query or {}).get('device') or '')) if hub else None
    lib = robot.lib if robot else None                     # each Jibo has his own animation library (idles.py)
    return {'idles': hub.idler.listing(lib) if hub and getattr(hub, 'idler', None) else [], 'feelings': {w: ex.variants(w) for w in ex.FEELINGS}, 'emoji': ex.emoji_names()}


def eye(query=None, **_):
    query = query or {}
    hub = _hub()
    if not hub:
        return {'ok': False, 'error': 'The Jibo hub is not running: add a Jibo Avatar device first.'}, 409
    dev_id = str(query.get('device') or '')
    dev = _devices().get(dev_id)
    if not dev:
        return {'ok': False, 'error': 'No such Jibo Avatar device.'}, 404
    if not dev[2]:
        return {'ok': False, 'error': "Eye expressions are turned off in this device's Eye settings."}, 409
    robot = hub.robot_for(dev_id)
    if not robot:
        return {'ok': False, 'error': f"{dev[0]}'s Jibo is not here: start the Sapphire Avatar skill on the robot."}, 409
    ex = _expressions()
    if query.get('blink'):
        msg, what = {'type': 'eye', 'action': 'blink'}, 'a blink'
    else:
        word = str(query.get('feel') or query.get('emoji') or '').strip().lower()
        try:
            n = max(1, int(query.get('n') or 1))
        except ValueError:
            n = 1
        path, out = (ex.feel(word, n) if query.get('feel') else ex.emoji(word, n))
        if not path:
            return {'ok': False, 'error': f"Jibo has no animation for '{word}'."}, 404
        msg = {'type': 'eye', 'action': 'play', 'path': path, 'out': out, 'hold': TEST_HOLD_MS}
        what = path.rsplit('/', 1)[-1].replace('.keys', '')
    r = hub.test_start(robot, 'eye', msg, timeout=40)      # the robot answers when the eye is back to normal
    if not r.get('ok'):
        return {'ok': False, 'error': r.get('error') or 'Jibo did not answer.'}, 502
    return {'ok': True, 'what': what}


def idle(query=None, **_):
    """One of his idle animations: as he does it himself (eye and body), or body=0: the eye only, no motor."""
    query = query or {}
    hub = _hub()
    dev_id = str(query.get('device') or '')
    dev = _devices().get(dev_id)
    if not hub or not dev:
        return {'ok': False, 'error': 'No such Jibo Avatar device.'}, 404
    if not dev[2]:
        return {'ok': False, 'error': "Eye expressions are turned off in this device's Eye settings."}, 409
    robot = hub.robot_for(dev_id)
    if not robot:
        return {'ok': False, 'error': f"{dev[0]}'s Jibo is not here: start the Sapphire Avatar skill on the robot."}, 409
    a = hub.idler.get(str(query.get('name') or ''), robot.lib)
    if not a:
        return {'ok': False, 'error': f"Jibo has no idle animation '{query.get('name')}'."}, 404
    clear = {'type': 'eye', 'action': 'play', 'path': hub.idler.CLEAR}
    if str(query.get('body') or '1') == '0' or not a['body']:
        if a['seconds'] > hub.idler.EYE_MAX_S:
            return {'ok': False, 'error': f"{a['label']} is too long for the eye alone: switch Move Body on."}, 409
        msg = dict(clear, path=a['path'])
        if not a['neutral']:
            msg.update(out=hub.idler.CLEAR, hold=300)
        r = hub.test_start(robot, 'eye', msg, timeout=40)
    else:
        if not dev[7]:
            return {'ok': False, 'error': "Jibo's body is turned off in this device's Body settings: switch Move Body off."}, 409
        r = hub.test_start(robot, 'body', {'type': 'body', 'action': 'gesture', 'path': a['path'], 'lead': 0}, timeout=110)
        if r.get('ok') and (r.get('stopped') or not a['neutral']):
            robot.request(clear, timeout=8)
            if not r.get('stopped'):                       # it ended a full turn round: home unwinds him
                robot.request({'type': 'body', 'action': 'home'}, timeout=45)
    if not r.get('ok'):
        return {'ok': False, 'error': r.get('error') or 'Jibo did not answer.'}, 502
    return {'ok': True, 'what': a['name'], 'stopped': bool(r.get('stopped'))}


def ears(query=None, **_):
    """Read-only: what Jibo's ears hear now. Nothing to end when the page goes (the page just stops asking)."""
    query = query or {}
    hub = _hub()
    dev_id = str(query.get('device') or '')
    dev = _devices().get(dev_id)
    if not hub or not dev:
        return {'ok': False, 'error': 'No such Jibo Avatar device.'}, 404
    if not dev[3]:
        return {'ok': False, 'error': "Jibo's ears are turned off in this device's Ears settings."}, 409
    robot = hub.robot_for(dev_id)
    if not robot:
        return {'ok': False, 'error': f"{dev[0]}'s Jibo is not here."}, 409
    robot.ears.test_seen()          # while the tab asks, a wake word is only counted (ears.py)
    return dict(robot.ears.snapshot(), ok=True)


def camera(query=None, **_):
    query = query or {}
    hub = _hub()
    dev_id = str(query.get('device') or '')
    dev = _devices().get(dev_id)
    if not hub or not dev:
        return {'ok': False, 'error': 'No such Jibo Avatar device.'}, 404
    if not dev[4]:
        return {'ok': False, 'error': "Jibo's cameras are turned off in this device's Camera settings."}, 409
    robot = hub.robot_for(dev_id)
    if not robot:
        return {'ok': False, 'error': f"{dev[0]}'s Jibo is not here: start the Sapphire Avatar skill on the robot."}, 409
    mode = str(query.get('mode') or 'off')
    if mode not in ('live', 'left', 'right', 'off'):
        return {'ok': False, 'error': f"No camera mode '{mode}'."}, 400
    if mode == 'off':
        hub.test_stop('Off pressed')
        return {'ok': True}
    if mode == 'live':
        cam = sys.modules.get(type(robot.camera).__module__)       # the hub's own camera.py
        why = cam.live_ok() if cam else 'the camera code is not loaded'
        if why:
            return {'ok': False, 'error': why[0].upper() + why[1:] + '. The left and right photo loops work without it.'}, 409
    robot.camera.clear()
    r = hub.test_start(robot, 'camera', {'type': 'camera', 'mode': mode}, timeout=20)
    if not r.get('ok'):
        hub.test_stop('the robot refused')
        return {'ok': False, 'error': r.get('error') or 'Jibo did not answer.'}, 502
    return {'ok': True}


def photo(query=None, **_):
    """ONE picture from his left or right camera (side=left|right), as a JPEG; the camera is off again afterwards. A
    running live video is replaced (Jibo's media service does one job at a time)."""
    import time
    from starlette.responses import JSONResponse, Response

    def no(why, code):
        return JSONResponse({'ok': False, 'error': why}, status_code=code)
    query = query or {}
    hub = _hub()
    dev_id = str(query.get('device') or '')
    dev = _devices().get(dev_id)
    if not hub or not dev:
        return no('No such Jibo Avatar device.', 404)
    if not dev[4]:
        return no("Jibo's cameras are turned off in this device's Camera settings.", 409)
    robot = hub.robot_for(dev_id)
    if not robot:
        return no(f"{dev[0]}'s Jibo is not here: start the Sapphire Avatar skill on the robot.", 409)
    side = str(query.get('side') or '')
    if side not in ('left', 'right'):
        return no(f"No camera '{side}'.", 400)
    if not robot.camera_lock.acquire(timeout=20):
        return no('Another picture is still being taken.', 409)
    try:
        feed = robot.camera
        feed.clear()
        seq, jpeg = feed.seq, None
        r = hub.test_start(robot, 'camera', {'type': 'camera', 'mode': side}, timeout=20)
        if r.get('ok'):
            end = time.time() + 12
            while jpeg is None and time.time() < end:
                seq, jpeg = feed.wait_newer(seq, timeout=max(0.1, end - time.time()))
                if jpeg is not None and feed.source != 'photos':      # a last live picture still on its way
                    jpeg = None
        hub.test_stop('the photo is done')                            # camera off
    finally:
        robot.camera_lock.release()
    if jpeg is None:
        return no((r.get('error') if not r.get('ok') else '') or 'No picture came from Jibo in time.', 502)
    return Response(content=jpeg, media_type='image/jpeg', headers={'Cache-Control': 'no-store'})


def sounds(**_):
    """His laughs, giggles, cries and sobs, and how many versions of each: the Voice tab's buttons."""
    s = _beside('sounds')
    return {'sounds': {k: len(s.versions(k)) for k in s.KINDS}}


def voice(query=None, **_):
    query = query or {}
    hub = _hub()
    dev_id = str(query.get('device') or '')
    dev = _devices().get(dev_id)
    if not hub or not dev:
        return {'ok': False, 'error': 'No such Jibo Avatar device.'}, 404
    if not dev[5]:
        return {'ok': False, 'error': "Jibo's voice is turned off in this device's Voice settings."}, 409
    robot = hub.robot_for(dev_id)
    if not robot:
        return {'ok': False, 'error': f"{dev[0]}'s Jibo is not here: start the Sapphire Avatar skill on the robot."}, 409
    if query.get('sound'):                             # one of his sounds, version n, by itself; it cuts one still playing
        import base64
        kind = str(query['sound'])
        n = int(_num(query, 'n', 1, 99, 1))
        data = _beside('sounds').pcm(kind, n=n)
        if not data:
            return {'ok': False, 'error': f"Jibo has no sound '{kind}'."}, 404
        robot.request({'type': 'speak', 'action': 'stop'}, timeout=5)
        if robot.acting:                              # the move of the one before
            robot.request({'type': 'body', 'action': 'stop'}, timeout=10)
        seconds, robot.speaking_until = len(data) / 48000.0, 0.0
        robot.will_speak(seconds)
        moves, what = hub.sound_move(robot, kind, n)  # with its eye and body, as in a conversation
        r = hub.test_start(robot, 'voice', {'type': 'speak', 'rate': 24000, 'pcm': base64.b64encode(data).decode('ascii'),
                                            'wait': False}, timeout=15)
        if not r.get('ok'):
            hub.test_stop('the robot refused')
            return {'ok': False, 'error': r.get('error') or 'Jibo did not answer.'}, 502
        return {'ok': True, 'seconds': round(max(seconds, moves), 2), 'what': what}
    text = str(query.get('text') or '').strip()[:600]
    if not text:
        return {'ok': False, 'error': 'Type something for Jibo to say.'}, 400
    from core.devices import voice as core_voice
    audio, kind = core_voice.render(text)
    if audio is None:
        return {'ok': False, 'error': str(kind)}, 409
    try:
        msg, seconds = hub.voice_for(audio, kind)
        mood = str(query.get('mood') or '')
        if mood:                                       # the Feelings tuner: exactly the sliders' numbers; 'calm' = the
            import base64                              # normal voice (2.51.0); a feeling is tried on top of base_* (the
            vm = _beside('voice_mood')                 # normal voice's sliders as they are on the page)
            values = [query.get(k) for k in vm.FIELDS]
            base = [query.get('base_' + k) for k in vm.FIELDS] if query.get('base_tempo') is not None else None
            pcm, changed = vm.shape_pcm(base64.b64decode(msg['pcm']), msg['rate'], mood, values=values, base=base)
            if changed:
                msg, seconds = dict(msg, pcm=base64.b64encode(pcm).decode('ascii')), len(pcm) / 2.0 / msg['rate']
        robot.will_speak(seconds)
    except RuntimeError as e:
        return {'ok': False, 'error': str(e)}, 500
    r = hub.test_start(robot, 'voice', dict(msg, wait=False), timeout=15)
    if not r.get('ok'):
        hub.test_stop('the robot refused')
        return {'ok': False, 'error': r.get('error') or 'Jibo did not answer.'}, 502
    return {'ok': True, 'seconds': round(seconds, 2)}


def moods(**_):
    """The feelings of his voice for the Voice tab's tuner."""
    vm = _beside('voice_mood')
    saved = vm.saved()
    out = []
    for m, default in vm.PROFILES.items():
        out.append({'mood': m, 'default': dict(zip(vm.FIELDS, default)), 'current': dict(zip(vm.FIELDS, vm.current(m))),
                    'saved': m in saved, 'sample': vm.SAMPLES.get(m, '')})
    base = next(r for r in out if r['mood'] == 'calm')   # the normal voice (2.51.0): the page shows it when no feeling is lit
    return {'moods': [r for r in out if r['mood'] != 'calm'], 'base': base,
            'limits': {k: list(v) for k, v in vm.LIMITS.items()}, 'strong': vm.STRONG}


def mood_save(query=None, **_):
    query = query or {}
    vm = _beside('voice_mood')
    mood = str(query.get('mood') or '')
    try:
        now = vm.save(mood, None if query.get('reset') else [query.get(k) for k in vm.FIELDS])
    except ValueError as e:
        return {'ok': False, 'error': str(e)}, 404
    except OSError as e:
        return {'ok': False, 'error': f'Could not save: {e}'}, 500
    return {'ok': True, 'mood': mood, 'current': dict(zip(vm.FIELDS, now)), 'saved': mood in vm.saved()}


BODY_MOVES = {'spin_head', 'spin_torso', 'spin_pelvis', 'twist'}      # jibo-diagnostics' motor test (spins: left)
# the other side (skill 2.11.0, as in Jibo Services): spins to the right; twist starts right, twist_left left
BODY_MOVES_SIDE = {'spin_head_right', 'spin_torso_right', 'spin_pelvis_right', 'twist_left'}
BODY_LOOKS = {'left', 'right', 'up', 'down', 'center'}


def body(query=None, **_):
    query = query or {}
    hub = _hub()
    dev_id = str(query.get('device') or '')
    dev = _devices().get(dev_id)
    if not hub or not dev:
        return {'ok': False, 'error': 'No such Jibo Avatar device.'}, 404
    action = str(query.get('action') or '')
    if action == 'gestures':
        # the gesture list for the page: [{name, label, count}] (no robot needed)
        return {'ok': True, 'gestures': _beside('gestures').listing()}
    if action == 'stop':
        # The Stop button: end a running move, he stays put. The test stays open, so leaving the page afterwards
        # still sends him home (the pose he holds is part of the test).
        robot = hub.robot_for(dev_id)
        out = robot.request({'type': 'body', 'action': 'stop'}, timeout=10) if robot else {}
        return {'ok': True, 'where': out.get('where')}
    if not dev[7]:
        return {'ok': False, 'error': "Jibo's body is turned off in this device's Body settings."}, 409
    robot = hub.robot_for(dev_id)
    if not robot:
        return {'ok': False, 'error': f"{dev[0]}'s Jibo is not here: start the Sapphire Avatar skill on the robot."}, 409
    planner = 'step' in (robot.has or [])                     # skill 2.11.0 or newer
    if action == 'where':                                     # where he faces now; moves nothing, starts no test
        out = robot.request({'type': 'body', 'action': 'where'}, timeout=5) if planner else {}
        if not out.get('ok'):
            return {'ok': False, 'error': out.get('error') or "This Jibo's skill cannot say where he faces."}, 502
        return {'ok': True, 'where': out.get('where')}
    if action == 'play':
        name = str(query.get('name') or '')
        if name not in BODY_MOVES | BODY_MOVES_SIDE:
            return {'ok': False, 'error': f"No move '{name}'."}, 400
        if name in BODY_MOVES_SIDE and not planner:
            if name != 'twist_left':
                return {'ok': False, 'error': f"{robot.name}'s skill {robot.version} only spins left (needs 2.11.0)."}, 409
            name = 'twist'
        try:
            speed = min(0.75, max(0.2, float(query.get('speed') or 0.5)))
        except ValueError:
            speed = 0.5
        msg = {'type': 'body', 'action': 'play', 'name': name, 'speed': speed}
    elif action == 'gesture':
        # version n of a named gesture (n wraps around); the robot plays that library file
        path, n, total = _beside('gestures').pick(str(query.get('name') or ''), query.get('n') or 1)
        if not path:
            return {'ok': False, 'error': f"No gesture '{query.get('name')}'."}, 400
        msg = {'type': 'body', 'action': 'gesture', 'path': path}
    elif action == 'look':
        direction = str(query.get('direction') or '')
        if direction not in BODY_LOOKS:
            return {'ok': False, 'error': f"No direction '{direction}'."}, 400
        msg = {'type': 'body', 'action': 'look', 'direction': direction}
    elif action == 'step':                                    # deg further that way, by his own planner
        direction = str(query.get('direction') or '')
        if direction not in ('left', 'right', 'up', 'down'):
            return {'ok': False, 'error': f"No step '{direction}'."}, 400
        try:
            deg = min(180.0, max(1.0, float(query.get('deg') or 15)))
        except ValueError:
            deg = 15.0
        msg = {'type': 'body', 'action': 'step', 'direction': direction, 'deg': deg}
        if not planner:                                       # an older skill: its own fixed step
            msg = {'type': 'body', 'action': 'turn' if direction in ('left', 'right') else 'look', 'direction': direction}
    elif action == 'turn':
        direction = str(query.get('direction') or '')
        if direction not in ('left', 'right'):
            return {'ok': False, 'error': f"No turn '{direction}'."}, 400
        msg = {'type': 'body', 'action': 'turn', 'direction': direction}
    elif action == 'home':
        msg = {'type': 'body', 'action': 'home'}
    else:
        return {'ok': False, 'error': f"No body action '{action}'."}, 400
    # the first move also wakes the motors (index, up to 60 s); a slow spin takes about 79 s after an unwind of up to 16 s
    r = hub.test_start(robot, 'body', msg, timeout=130 if action == 'play' else 90)
    if not r.get('ok'):
        return {'ok': False, 'error': r.get('error') or 'Jibo did not answer.'}, 502
    return {'ok': True, 'seconds': r.get('seconds'), 'speed': r.get('speed'), 'stopped': bool(r.get('stopped')),
            'limit': bool(r.get('limit')), 'where': r.get('where'), 'turned': r.get('turned'),
            'facing': r.get('facing'),
            **({'n': n, 'total': total, 'file': path.rsplit('/', 1)[-1][:-5]} if action == 'gesture' else {})}


def reindex(query=None, **_):
    """Re-Index (Devices › Body): any running test ends, then Jibo indexes his motors again (up to a minute)."""
    query = query or {}
    hub = _hub()
    robot = _one_robot(hub, str(query.get('device') or '')) if hub else None
    if not robot:
        return {'ok': False, 'error': "Jibo is not here: start the Sapphire Avatar skill on the robot."}, 409
    if hub.test and hub.test.get('key') == robot.key:
        hub.test_stop('Re-Index pressed')
    out = robot.request({'type': 'body', 'action': 'index'}, timeout=90)
    if not out.get('ok'):
        return {'ok': False, 'error': out.get('error') or 'Jibo did not answer.'}, 502
    return {'ok': True, 'result': f"{robot.name} re-indexed: his motors are ready."}


def _one_robot(hub, dev_id):
    """The device's Jibo; with no (or an unknown) device: the only Jibo here, if just one."""
    r = hub.robot_for(dev_id) if dev_id in _devices() else None
    if r is None:
        here = [x for x in hub.robots.values() if x.alive]
        r = here[0] if len(here) == 1 else None
    return r


def volume(query=None, **_):
    """Jibo's own volume (1-10): read it, or set it with set=N (the Devices window's slider)."""
    query = query or {}
    hub = _hub()
    robot = _one_robot(hub, str(query.get('device') or '')) if hub else None
    if not robot:
        return {'ok': False, 'error': 'Jibo is not here.'}, 409
    msg = {'type': 'volume'}
    if query.get('set') not in (None, ''):
        try:
            msg['set'] = min(10, max(1, int(round(float(query['set'])))))
        except ValueError:
            return {'ok': False, 'error': 'The volume is 1 to 10.'}, 400
    out = robot.request(msg, timeout=6)
    if not out.get('ok'):
        return {'ok': False, 'error': out.get('error') or 'Jibo did not answer.'}, 502
    return {'ok': True, 'volume': out.get('volume')}


def touch(query=None, **_):
    """The head pads for the Devices window's Touch lights: [FL, ML, BL, FR, MR, BR].
    try=1|0: the tab's switch, changed but not saved: Jibo follows it while the tab keeps asking (jibo_hub touch_sync)."""
    hub = _hub()
    robot = _one_robot(hub, str((query or {}).get('device') or '')) if hub else None
    if not robot:
        return {'ok': True, 'on': False, 'pads': [], 'note': 'Jibo is not here.'}
    if 'touch' not in robot.has:
        return {'ok': True, 'on': False, 'pads': [],
                'note': f'The Sapphire Avatar skill on Jibo ({robot.version}) has no touch yet; it needs 2.12.0.'}
    want = (query or {}).get('try')
    if want in ('0', '1'):
        robot.touch_try = (want == '1', time.time() + 3)
        robot.touch_sync()
    if robot.touch_error:
        return {'ok': True, 'on': False, 'pads': [], 'note': f'Touch did not start: {robot.touch_error}'}
    return {'ok': True, 'on': bool(robot.touch_on), 'pads': robot.pads_lit() if robot.touch_on else [],
            'note': '' if robot.touch_on else 'Touch is off.' if robot.touch_on is False else 'Starting…'}


def hush(query=None, **_):
    """The Devices window's Stop beside Say: cut her voice on Jibo now."""
    query = query or {}
    hub = _hub()
    dev_id = str(query.get('device') or '')
    robot = _one_robot(hub, dev_id) if hub else None
    if not robot:
        return {'ok': False, 'error': 'Jibo is not here.'}, 409
    try:
        from core.devices import voice as core_voice
        if robot.device_id:
            core_voice.halt(robot.device_id)
    except Exception:
        pass
    out = robot.request({'type': 'speak', 'action': 'stop'}, timeout=5)
    return {'ok': True, 'stopped': bool(out.get('stopped'))}


def frame(query=None, **_):
    from starlette.responses import Response
    query = query or {}
    hub = _hub()
    robot = hub.robot_for(str(query.get('device') or '')) if hub else None
    if not robot:
        return Response(status_code=404)
    try:
        after = int(query.get('after') or 0)
    except ValueError:
        after = 0
    seq, jpeg = robot.camera.wait_newer(after, timeout=2.0)
    headers = {'X-Seq': str(seq), 'X-Fps': str(robot.camera.fps()), 'X-Source': robot.camera.source,
               'Cache-Control': 'no-store'}
    if jpeg is None:
        return Response(status_code=204, headers=headers)
    return Response(content=jpeg, media_type='image/jpeg', headers=headers)


def alive(**_):
    hub = _hub()
    return {'running': bool(hub and hub.test_alive())}


def stop(query=None, **_):
    hub = _hub()
    why = str((query or {}).get('why') or 'the page asked')[:60]
    return {'stopped': bool(hub and hub.test_stop(why))}

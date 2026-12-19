"""He falls asleep when nothing happens, and any activity wakes him (user 2026-12-16: "he goes to sleep and his eye shows
him sleeping. Then new activity of any kind is a wakeup and a response like perhaps Who's there? or Hi, you're back!").

  asleep when   no face, movement, sound, touch or words for a random 15-30 minutes, or 1 minute when it is dark.
                Never with 'Stays still' (watch dog). What he does by himself (murmurs, looks, gestures) is no activity.
  he shows it   his head sinks (his own look down, Body on), his eye falls asleep and breathes: his own library
                animations, on the eye only. No thoughts, no tracking, no talk of his own meanwhile
  wakes up by   a movement or sound (as strong as what he would turn to), a face, a touch, the wake word, the light going on
                -> eye wakes up, he turns to it; with a face a picture goes to the AI, which says hello ("you're back!"),
                without one "Who's there?" (at most every WHO_GAP_S: a noisy night must not keep him talking).
                The wake word and a touch have their own answer (talk.py, touch.py); they are told he was asleep
Dark = his camera's picture (note_light, every picture that is taken; one every LIGHT_EVERY_S while it is quiet).
"""
import io
import logging
import random
import threading
import time

logger = logging.getLogger('plugins.jibo')

QUIET_S = (900, 1800)           # random for each time
DARK_S = 60
LIGHT_EVERY_S = 25              # a look at how bright it is, while nothing happens
LIGHT_AFTER_S = 15
DARK_MEAN, DARK_TOP = 35, 70    # of 255 (live 2026-12-16: dark room 24/51, lit 113/184, lit with his head down 61/117): the whole picture, and its brightest 5 %: a lit lamp or screen is not dark
LIGHT_MEAN = 45                 # asleep in the dark: this bright = somebody switched the light on
SETTLE_S = 10.0                 # his own falling asleep makes a sound and a move: not a reason to wake
FACE_WAIT_S = 2.5               # after turning to what woke him: this long to see who it is
WHO_GAP_S = 300
TELL_S = 600                    # how often the log says what keeps him awake

_S = 'animations/sleep/'
FALL = [_S + 'fallasleep/idle_to_sleep_%s.keys' % n for n in ('01_03', '02_03', '03_03', '04')]
SLEEP = [_S + 'sleeping/sleeping_idle_%s.keys' % n for n in ('01_01', '02_01', '03')]
SHIFT = [_S + 'shift/sleeping_shift_%s.keys' % n for n in ('01_01', '02_01', '03_01')]
WAKE = [_S + 'wakeup/wake_up_%s.keys' % n for n in ('02_03', '03_03')]
CLEAR = 'animations/clear-02.keys'      # one frame: his eye as it normally is

ORIGIN = "[Jibo woke up: the person said nothing. Your reply is spoken aloud by itself.]"
BACK = ("(You were asleep{long} and {what} woke you. You see someone{seen}. Greet them in ONE short sentence, a little sleepy and glad, "
        "by name if you know who it is, like \"Hi, you're back!\" Say it differently than before.)")
WHO = ("(You were asleep{long} and {what} woke you, but you see nobody. Say ONE short sentence, a little sleepy, like \"Who's there?\" "
       "Say it differently than before, and do not claim to see anyone.)")


def note_light(robot, jpeg):
    """How bright a picture is: keeps robot.light and since when it has been dark."""
    try:
        from PIL import Image
        px = sorted(Image.open(io.BytesIO(jpeg)).convert('L').resize((64, 48)).tobytes())
    except Exception as e:
        if robot.light is None:
            logger.warning(f"[JIBO] {robot.friendly}: cannot tell if it is dark: {e}")
        robot.light = {'at': time.time(), 'mean': 255, 'top': 255, 'dark': False}
        return
    mean, top, was = sum(px) / len(px), px[int(len(px) * 0.95)], robot.light
    dark = mean < DARK_MEAN and top < DARK_TOP
    robot.light = {'at': time.time(), 'mean': mean, 'top': top, 'dark': dark}
    robot.dark_since = (robot.dark_since or time.time()) if dark else None
    if was is None or was['dark'] != dark:
        logger.info(f"[JIBO] {robot.friendly}: it is {'dark' if dark else 'light'} (brightness {mean:.0f}, brightest {top})")


class Sleep:
    def __init__(self, hub):
        self.hub = hub
        self.alive = True
        self.lock = threading.Lock()
        self.seen = {}                  # robot key -> {'why': what happened -> times, 'told': when the log said so}
        self.who_at = {}
        self.looking = set()
        threading.Thread(target=self._loop, daemon=True, name='jibo-sleep').start()

    def stop(self):
        """The plugin goes: his eye is not left closed."""
        with self.lock:
            self.alive = False
        for r in list(self.hub.robots.values()):
            if r.asleep:
                r.asleep = 0.0
                r.request({'type': 'eye', 'action': 'play', 'path': CLEAR}, timeout=3)

    # ---- what counts as activity
    def activity(self, robot, why, position=None):
        """Something happened around him (senses.py, touch.py, talk.py)."""
        now = time.time()
        if why in ('movement', 'sound'):
            if robot.body_lock.locked() or now - robot.body_at < 2 or robot.speaking() or now - robot.speaking_until < 1.5:
                return                                      # himself
            if robot.asleep and now - robot.asleep < SETTLE_S:
                return
        robot.active_at = now
        s = self.seen.setdefault(robot.key, {'why': {}, 'told': now})
        s['why'][why] = s['why'].get(why, 0) + 1
        if robot.asleep:
            self.wake(robot, why, position)

    def _loop(self):
        while self.alive and self.hub.alive:
            time.sleep(0.5)
            for robot in list(self.hub.robots.values()):
                try:
                    self.tick(robot)
                except Exception as e:
                    logger.debug(f"[JIBO] sleep: {e}")

    def _busy(self, robot):
        """Somebody has him: a conversation, a page test, or something said aloud to the room."""
        t = self.hub.test
        return bool((t and t.get('key') == robot.key) or robot.talk.state != 'idle' or robot.talk.engaged
                    or (robot.speaking() and not robot.murmur and not robot.curious_turn and robot.speaking_until > robot.mused_until))

    def tick(self, robot, now=None):
        now = now or time.time()
        if not robot.alive or not robot.device_id:
            return
        if robot.key not in self.seen:                      # just joined: an eye left closed by a crash opens
            self.seen[robot.key] = {'why': {}, 'told': now}
            if robot.eye_on is not False:
                threading.Thread(target=robot.request, args=({'type': 'eye', 'action': 'play', 'path': CLEAR},),
                                 kwargs={'timeout': 8}, daemon=True).start()
        if self._busy(robot) or robot.stays_still():
            robot.active_at = now
            if robot.asleep:
                self.wake(robot, 'told')
            return
        s = self.seen[robot.key]
        if now - s['told'] > TELL_S and not robot.asleep:
            if s['why']:
                logger.info(f"[JIBO] {robot.friendly}: awake because of: "
                            + ', '.join(f"{k} {n}x" for k, n in sorted(s['why'].items(), key=lambda x: -x[1])))
            s['why'], s['told'] = {}, now
        quiet = now - robot.active_at
        if quiet > LIGHT_AFTER_S and (robot.light is None or now - robot.light['at'] > LIGHT_EVERY_S):
            self._look_at_light(robot)
        if robot.asleep:
            return
        dark = robot.dark_since is not None and now - robot.dark_since >= DARK_S and now - robot.light['at'] < 3 * LIGHT_EVERY_S
        if quiet >= robot.sleep_after or (dark and quiet >= DARK_S):
            if self.hub.senses._free(robot) and not (self.hub.opener.busy or robot.searching() or robot.handled() or robot.felt
                                                     or robot.body_lock.locked()):
                self.fall_asleep(robot, f"dark for {now - robot.dark_since:.0f} s" if dark and quiet < robot.sleep_after
                                 else f"nothing happened for {quiet / 60:.0f} min")

    def _look_at_light(self, robot):
        if (robot.options or {}).get('camera_enabled') is False or robot.key in self.looking or robot.camera_lock.locked():
            return
        self.looking.add(robot.key)

        def go():
            robot.quiet_cam = True
            was = robot.dark_since
            try:
                at = robot.light['at'] if robot.light else 0
                self.hub.picture(robot)                     # note_light reads it there
                if robot.light is None or robot.light['at'] == at:            # no picture: not again at once
                    robot.light = dict(robot.light or {'mean': 255, 'top': 255, 'dark': False}, at=time.time())
                    robot.dark_since = None
                elif robot.asleep and was and robot.light['mean'] >= LIGHT_MEAN:
                    self.activity(robot, 'the light going on')
            finally:
                robot.quiet_cam = False
                self.looking.discard(robot.key)
        threading.Thread(target=go, daemon=True, name='jibo-light').start()

    # ---- asleep
    def fall_asleep(self, robot, why):
        with self.lock:
            if robot.asleep or not self.alive:
                return
            robot.asleep = time.time()
            robot.keeping, robot.away = False, None
        logger.info(f"[JIBO] {robot.friendly}: falls asleep ({why})")
        threading.Thread(target=self._sleeps, args=(robot, robot.asleep), daemon=True, name='jibo-asleep').start()

    def _sleeps(self, robot, since):
        def still():
            return self.alive and robot.alive and robot.asleep == since
        self.hub.senses.follow_sync(robot)
        if (robot.options or {}).get('body_enabled') is not False and still():
            self.hub.motion.look(robot, 'down', wait=2)
        if robot.eye_on is False:
            return
        path, bad = random.choice(FALL), 0
        while still() and robot.eye_on is not False:
            t0 = time.time()
            out = robot.request({'type': 'eye', 'action': 'play', 'path': path}, timeout=25)
            if not still():
                return
            bad = 0 if out.get('ok') else bad + 1
            if bad >= 5:
                logger.warning(f"[JIBO] {robot.friendly}: his eye cannot show him sleeping: {out.get('error')}")
                return
            if bad or time.time() - t0 < 0.5:
                time.sleep(1)
            path = random.choice(SHIFT if random.random() < 0.08 else SLEEP)

    # ---- awake
    def wake(self, robot, why, position=None):
        """why: movement | sound | a face | the light going on (he greets) | touch | words | told (they have their own answer)"""
        with self.lock:
            if not robot.asleep:
                return
            now = time.time()
            slept, robot.asleep = now - robot.asleep, 0.0
            robot.active_at = robot.woke_at = now
            robot.sleep_after = random.uniform(*QUIET_S)
            robot.dark_since = None                         # dark still? then a minute from now
        logger.info(f"[JIBO] {robot.friendly}: woke up: {why} (slept {slept / 60:.1f} min)")
        long = f" for {slept / 60:.0f} minutes" if slept >= 120 else ''
        if why == 'words':
            robot.hint = (f"You were asleep{long}; their words just woke you.", now)
        greets = why not in ('touch', 'words', 'told')
        if greets:
            robot.greet_at = robot.react_at = robot.report_at = now         # senses.py does not answer the same thing too
        threading.Thread(target=self._wakes, args=(robot, why, position, long, greets), daemon=True, name='jibo-wakes').start()

    def _wakes(self, robot, why, position, long, greets):
        try:
            if robot.eye_on is not False:
                # first the eye, then the head: a look-at takes the eye too, and Jibo rejected the animation (live 2026-12-16).
                # A sleeping one cut a moment ago may still hold it: tried again
                for path in (random.choice(WAKE), WAKE[0], CLEAR):
                    if robot.request({'type': 'eye', 'action': 'play', 'path': path}, timeout=12).get('ok') or robot.asleep:
                        break
                    time.sleep(0.4)
            o = robot.options or {}
            t_end = time.time() + 30
            while robot.handled() and time.time() < t_end:                  # a hand on his head: no move
                time.sleep(0.2)
            t = self.hub.test
            if o.get('body_enabled') is not False and not (t and t.get('key') == robot.key) and not robot.asleep:
                if position:
                    self.hub.motion.look_at(robot, position, wait=5)
                elif robot.move_gen <= robot.move_done:                     # his head comes up, unless your words move him
                    self.hub.motion.look(robot, 'center', wait=5)
            self.hub.senses.follow_sync(robot)
            if greets:
                self._greet(robot, why, long)
        except Exception as e:
            logger.info(f"[JIBO] {robot.friendly}: waking up: {e}")

    def _greet(self, robot, why, long):
        o, t_end = robot.options or {}, time.time() + FACE_WAIT_S
        while not self._face(robot) and time.time() < t_end:
            time.sleep(0.1)
        face = self._face(robot)
        if o.get('voice_enabled') is False or self._busy(robot) or robot.felt:
            return
        if not face and time.time() - self.who_at.get(robot.key, 0) < WHO_GAP_S:
            logger.info(f"[JIBO] {robot.friendly}: sees nobody and asked a short while ago: stays quiet")
            return
        images = None
        if face and o.get('camera_enabled') is not False:
            from . import look
            images = look.pictures(self.hub, robot)
        if not face:
            self.who_at[robot.key] = time.time()
        robot.greet_at = time.time()
        what = {'movement': 'a movement', 'sound': 'a sound', 'a face': 'someone coming into view'}.get(why, why)
        text = (BACK if face else WHO).format(long=long, what=what, seen=', and this picture is what your eye sees right now' if images else '')
        for _ in range(20):                                 # the opener or a thought may still hold him for a moment
            if self._busy(robot) or robot.felt:
                return
            if not self.hub.opener.busy and not self.hub.curious.busy:
                break
            time.sleep(0.5)
        else:
            return
        if o.get('ears_enabled') is False:
            self.hub.curious.busy = True
            self.hub.touch._say(robot, ORIGIN + '\n' + text, images, 'greeted after sleeping')
        else:
            self.hub.opener.busy = True
            self.hub.opener.open(robot, 'alone', touch=(text, ORIGIN, lambda: None), reason='he woke up', images=images)

    def _face(self, robot):
        p = robot.presence or {}
        return bool(p.get('faces')) and time.time() - p.get('at', 0) < 20


def missing():
    """Library animations named here that his library list does not have (a test asks)."""
    from . import gestures
    have = {v.get('path') for v in gestures._db().values()}
    return [p for p in FALL + SLEEP + SHIFT + WAKE + [CLEAR] if p not in have]

"""Jibo's ears on the PC (v2 step 4, 2026-12-11): his microphone stream, how loud it is, and the wake word.

The robot streams raw S16LE mono 16 kHz on its own connection ("JIBOBODY 1 mic <key>", jibo_hub.Hub._mic) while the
device's Ears are on. Here:
  * level: loudness of each 100 ms, in dBFS (0 = the loudest a sample can be; a quiet room is about -60)
  * wake word: openWakeWord with a model from Sapphire's own wake word library (core.wakeword), 80 ms frames; a score
    at or above the device's sensitivity counts as heard
What is said after the wake word: talk.py (step 8), which gets every piece of the microphone from feed().
While his speaker plays (robot.speaking()) or a conversation is already on, the wake word is not listened for:
Jibo has no echo cancelling, and the AI's own voice must not wake him.
Reused from v1 (JiboWork/backups/sapphire-avatar-v1-20261211/plugin-jibo/jibo_hub.py, class Ears), wake part only.
"""
import logging
import math
import threading
import time

import numpy as np

logger = logging.getLogger('plugins.jibo')

RATE = 16000
OWW_FRAME = 1280            # 80 ms, what openWakeWord wants
LEVEL_FRAME = 1600          # 100 ms per loudness reading
SILENT_DB = -90.0


def _db(x):
    return 20 * math.log10(x / 32768.0) if x > 0 else SILENT_DB


class Ears:
    def __init__(self, robot):
        self.robot = robot
        self.lock = threading.Lock()
        self.connected = False            # the microphone stream is open
        self.connected_at = 0.0
        self.model = 'hey_sapphire'       # a name in Sapphire's wake word library
        self.threshold = 0.5
        self.oww = None
        self.failed = None                # why the wake word model could not load
        self.loading = False
        self._odd = b''                   # an odd byte left from the last read (samples are 2 bytes)
        self._pend = np.zeros(0, dtype=np.int16)
        self._lpend = np.zeros(0, dtype=np.int16)
        self.level_db = SILENT_DB         # the last 100 ms
        self.peak_db = SILENT_DB          # loudest 100 ms, falling back slowly
        self.score = 0.0                  # the last wake word score (0..1)
        self.score_peak = 0.0             # highest score, falling back slowly
        self.wakes = 0
        self.last_wake_at = 0.0
        self.last_wake_score = 0.0
        self.test_until = 0.0             # the page's Ears tab is open until then (each poll renews it)

    @property
    def testing(self):
        return time.time() < self.test_until

    def test_seen(self):
        """The page's Ears tab asked: for the next 2 s a wake word is only counted, no conversation starts."""
        self.test_until = time.time() + 2.0

    @property
    def phrase(self):
        return self.model.replace('_', ' ')

    def set_wake(self, model, threshold):
        self.threshold = min(0.95, max(0.1, float(threshold or 0.5)))
        model = (model or 'hey_sapphire').strip() or 'hey_sapphire'
        if model != self.model:
            with self.lock:
                self.model = model
                self.oww, self.failed = None, None          # the next audio loads the new word

    def _ensure_model(self):
        if self.oww is None and self.failed is None and not self.loading:
            self.loading = True
            threading.Thread(target=self._load, daemon=True, name='jibo-ears-load').start()

    def _load(self):
        name = self.model
        try:
            from openwakeword.model import Model
            from core.wakeword import resolve_model_path
            path = resolve_model_path(name)
            oww = Model(wakeword_models=[path], inference_framework='onnx')
            with self.lock:
                if name == self.model:
                    self.oww = oww
            logger.info(f"[JIBO] {self.robot.friendly}: wakes up to '{name.replace('_', ' ')}' ({path})")
        except Exception as e:
            self.failed = f"{name}: {e}"
            logger.error(f"[JIBO] wake word '{name}' failed to load: {e}")
        finally:
            self.loading = False

    def feed(self, data):
        """Bytes from the microphone socket (any length). Runs on that socket's thread."""
        data = self._odd + data
        if len(data) % 2:
            data, self._odd = data[:-1], data[-1:]
        else:
            self._odd = b''
        if not data:
            return
        samples = np.frombuffer(data, dtype=np.int16)
        self._levels(samples)
        self._ensure_model()
        talk = getattr(self.robot, 'talk', None)
        testing = self.testing
        if talk is not None:
            if testing and talk.state == 'capture':      # a conversation was waiting for words: the test takes over
                threading.Thread(target=talk.end, args=('the Ears test is open',), daemon=True).start()
                return
            talk.feed(samples)
            if talk.state != 'idle' and not (talk.state == 'busy' and talk.seek) and talk.state != 'capture':
                return                                   # thinking or answering: no wake word (while he looks for
                                                         # something, picture after picture, it stops him: look.py).
                                                         # Waiting for your words it does count: it turns him to you
                                                         # (2.57.2; his own voice is kept out below)
        if self.robot.speaking() and not self.robot.murmur:      # his murmur to himself may be talked over
            if self.oww is not None and self._pend.size:
                self.oww.reset()
                self._pend = np.zeros(0, dtype=np.int16)
            return
        fired = False
        with self.lock:
            oww = self.oww
            if oww is None:
                return
            self._pend = np.concatenate([self._pend, samples])
            while len(self._pend) >= OWW_FRAME:
                frame, self._pend = self._pend[:OWW_FRAME], self._pend[OWW_FRAME:]
                scores = oww.predict(frame)
                s = float(max(scores.values())) if scores else 0.0
                self.score = s
                self.score_peak = max(self.score_peak * 0.93, s)
                if s >= self.threshold and time.time() - self.last_wake_at > 1.5:
                    self.wakes += 1
                    self.last_wake_at = time.time()
                    self.last_wake_score = s
                    logger.info(f"[JIBO] {self.robot.friendly}: '{self.phrase}' heard (score {s:.2f})")
                    oww.reset()
                    self._pend = np.zeros(0, dtype=np.int16)
                    fired = True
                    break
        if fired and testing:
            logger.info(f"[JIBO] {self.robot.friendly}: wake word during the Ears test: no conversation")
            return
        if fired and talk is not None:
            if self.robot.murmur:                        # spoken to while murmuring: stop it, then listen
                self.robot.hush = True
                threading.Thread(target=self.robot.request, args=({'type': 'speak', 'action': 'stop'},),
                                 kwargs={'timeout': 5}, daemon=True).start()
                logger.info(f"[JIBO] {self.robot.friendly}: spoken to while murmuring: murmur stopped")
            talk.woke()

    def _levels(self, samples):
        self._lpend = np.concatenate([self._lpend, samples])
        while len(self._lpend) >= LEVEL_FRAME:
            frame, self._lpend = self._lpend[:LEVEL_FRAME], self._lpend[LEVEL_FRAME:]
            rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))
            self.level_db = max(SILENT_DB, _db(rms))
            self.peak_db = max(self.peak_db - 1.5, self.level_db)

    def snapshot(self):
        now = time.time()
        talk = getattr(self.robot, 'talk', None)
        paused = ('speaking' if self.robot.speaking() and not self.robot.murmur
                  else 'conversation' if talk is not None and talk.state != 'idle' else None)
        return {'paused': paused, 'connected': self.connected, 'level_db': round(self.level_db, 1), 'peak_db': round(self.peak_db, 1),
                'score': round(self.score, 3), 'score_peak': round(self.score_peak, 3), 'threshold': self.threshold,
                'phrase': self.phrase, 'ready': self.oww is not None, 'failed': self.failed,
                'wakes': self.wakes, 'last_wake_ago': round(now - self.last_wake_at, 1) if self.last_wake_at else None,
                'last_wake_score': round(self.last_wake_score, 2)}

    def stream_ended(self):
        self.connected = False
        self.level_db = self.peak_db = SILENT_DB
        self.score = self.score_peak = 0.0
        self._pend = np.zeros(0, dtype=np.int16)
        self._lpend = np.zeros(0, dtype=np.int16)
        self._odd = b''
        if self.oww is not None:
            try:
                self.oww.reset()
            except Exception:
                pass

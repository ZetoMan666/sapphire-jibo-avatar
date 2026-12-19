"""Jibo's cameras on the PC (v2 step 5, 2026-12-11): the newest picture from whichever camera feed runs.

The robot opens "JIBOBODY 1 cam <key> <kind>" to the hub (jibo_hub.Hub._cam):
  jpeg   a photo loop (left or right camera): frames of 4-byte big-endian length + JPEG (640x360)
  webm   the left camera's live video (WebM, VP8 720p), decoded here with PyAV and kept as JPEG (LIVE_W x LIVE_H) at
         no more than LIVE_FPS. PyAV is an OPTIONAL package of the plugin (manifest "extra"): without it live video
         is refused and the photo loops still work.
Each new picture bumps `seq`; wait_newer() lets a page ask for the next picture without busy polling.
Reused from jibo-call (JiboWork/localserver/call_hub.py VideoFeed).
"""
import io
import logging
import struct
import threading
import time

from . import sight

logger = logging.getLogger('plugins.jibo')

LIVE_W, LIVE_H = 640, 360        # default live size = Jibo's own lower photo size (user 2026-12-12; was 960x540)
LIVE_FPS = 15
JPEG_Q = 80
MAX_JPEG = 4 * 1024 * 1024


def live_ok():
    """'' when live video can be decoded here, else why not."""
    try:
        import av  # noqa: F401
        from PIL import Image  # noqa: F401
        return ''
    except Exception:
        return "live video needs the PyAV package: Settings › Plugins › Jibo Avatar › Install"


class Feed:
    def __init__(self, robot):
        self.robot = robot
        self.cond = threading.Condition()
        self.jpeg = None
        self.seq = 0
        self.at = 0.0
        self.source = ''                  # 'live' | 'photos' while a feed runs
        self.times = []                   # arrival times of the last pictures (for fps)

    def publish(self, jpeg, source):
        with self.cond:
            self.jpeg, self.seq, self.at, self.source = jpeg, self.seq + 1, time.time(), source
            self.times = [t for t in self.times if self.at - t < 3.0] + [self.at]
            self.cond.notify_all()

    def fps(self):
        now = time.time()
        recent = [t for t in self.times if now - t < 3.0]
        return round(len(recent) / 3.0, 1) if len(recent) > 1 else 0.0

    def wait_newer(self, after, timeout=2.0):
        """(seq, jpeg) of a picture newer than `after`, waiting up to timeout; (seq, None) if none came."""
        end = time.time() + timeout
        with self.cond:
            while self.seq <= after:
                left = end - time.time()
                if left <= 0:
                    return self.seq, None
                self.cond.wait(left)
            return self.seq, self.jpeg

    def clear(self):
        with self.cond:
            self.jpeg, self.source, self.times = None, '', []
            self.seq += 1
            self.cond.notify_all()

    # ---- the robot's sockets (each on its own thread)
    def read_jpegs(self, f):
        n = 0
        while True:
            head = f.read(4)
            if not head or len(head) < 4:
                break
            size = struct.unpack('>I', head)[0]
            if not 0 < size <= MAX_JPEG:
                logger.warning(f"[JIBO] {self.robot.friendly}: camera sent a bad picture size ({size})")
                break
            data = f.read(size)
            if not data or len(data) < size:
                break
            n += 1
            self.publish(sight.upright(data), 'photos')   # his cameras send mirrored pictures, live video too
        return n

    def read_webm(self, f):
        import av
        from PIL import ImageOps
        n = published = 0
        gap, next_t = 1.0 / LIVE_FPS, None
        try:
            container = av.open(f, format='webm')
            stream = container.streams.video[0]
            stream.codec_context.thread_count = 2
            for packet in container.demux(stream):
                if packet.size == 0:
                    continue
                for frame in packet.decode():            # VP8 needs every frame decoded; JPEG only at LIVE_FPS
                    n += 1
                    ts = float(frame.time) if frame.time is not None else time.time()
                    if next_t is not None and ts < next_t:
                        continue
                    next_t = ts + gap if next_t is None or ts - next_t > 1.0 else next_t + gap
                    img = ImageOps.mirror(frame.reformat(width=LIVE_W, height=LIVE_H, format='rgb24').to_image())
                    out = io.BytesIO()
                    img.save(out, 'JPEG', quality=JPEG_Q)
                    published += 1
                    self.publish(out.getvalue(), 'live')
        except Exception as e:
            logger.info(f"[JIBO] {self.robot.friendly}: live video ended ({e})")
        return n, published

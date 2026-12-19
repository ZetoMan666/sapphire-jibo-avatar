"""The image server rides along with Jibo (user 2026-12-18: "the skill ... automatically launch the sd-server as a
requirement and also when the Skill is Stopped to stop it").

OFF unless it is set up (2.59.0): without the file user/plugin_state/jibo_sd_server.json nothing here does anything.
    {"dir": "C:\\\\path\\\\to\\\\sd-server",   the folder (a Windows path) with bin\\sd-server.exe and models\\
     "gpu": "1",                        optional: the one GPU it may use (nvidia-smi numbering)
     "models": ["--diffusion-model", "models\\\\x.gguf", ...]}      optional: other models than MODELS below

sd-server (stable-diffusion.cpp, Z-Image Turbo) serves Sapphire's own "SD Server" image plugin at 127.0.0.1:7861. All
its files are in one folder (SD_DIR: bin, models). The robot cannot start a PC program, so the hub does it:
  a robot's skill joins      -> start it (unless something already answers on the port)
  the last robot leaves      -> after STOP_AFTER_S with none back, stop it: only the one WE started (its pid is kept in
                                SD_DIR/sd-server.pid, so a plugin reload still knows it is ours); one started by hand stays
With "gpu" set it runs on that GPU only, so another one can stay with the LLM.
"""
import json
import logging
import os
import socket
import subprocess
import threading
import time

logger = logging.getLogger('plugins.jibo')


def _settings():
    try:
        from core.paths import PLUGIN_STATE_DIR
        with open(os.path.join(str(PLUGIN_STATE_DIR), 'jibo_sd_server.json'), encoding='utf-8') as f:
            got = json.load(f)
        return got if isinstance(got, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.warning(f"[JIBO] image server: jibo_sd_server.json cannot be read ({e}): not used")
        return {}


_SET = _settings()
SD_DIR = str(os.environ.get('JIBO_SD_SERVER_DIR') or _SET.get('dir') or '').rstrip('\\/')     # Windows path; '' = off
PORT = 7861
GPU = str(_SET.get('gpu') or '')   # nvidia-smi index (PCI order); '' = sd-server's own choice
STOP_AFTER_S = 60               # no robot this long: stop it (a reload or a short drop does not)
READY_S = 60
MODELS = tuple(_SET.get('models') or ()) or (
          '--diffusion-model', r'models\z_image_turbo-Q4_K.gguf', '--vae', r'models\ae.safetensors',
          '--llm', r'models\Qwen3-4B-Instruct-2507-Q4_K_M.gguf')
_WSL_PS = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'


def _powershell():
    return _WSL_PS if os.path.exists(_WSL_PS) else 'powershell.exe'


def _local(win_path):
    """The Windows path as this Python sees it (WSL: /mnt/c/...)."""
    if os.name == 'nt':
        return win_path
    p = win_path.replace('\\', '/')
    return f"/mnt/{p[0].lower()}{p[2:]}" if len(p) > 2 and p[1] == ':' else p


def _ps(script, timeout=30):
    out = subprocess.run([_powershell(), '-NoProfile', '-NonInteractive', '-Command', script], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    return (out.stdout or '').strip()


def answering(timeout=0.5):
    try:
        with socket.create_connection(('127.0.0.1', PORT), timeout=timeout):
            return True
    except OSError:
        return False


class SdServer:
    def __init__(self):
        self.lock = threading.Lock()
        self.starting = threading.Lock()                  # two robots joining at once start one server
        self.timer = None
        if not SD_DIR:                                    # not set up: every other call here does nothing
            return
        self.pidfile = os.path.join(_local(SD_DIR), 'sd-server.pid')
        # Which hub looks after the server now (2.57.4). A plugin switched OFF left it running for hours (12:41-15:19,
        # 2026-12-18): the old hub only cancelled its timer. Now the newest hub writes its mark here; an old hub
        # that stops stops the server after STOP_AFTER_S unless a newer hub has put its own mark in (a reload).
        self.ownerfile = os.path.join(_local(SD_DIR), 'sd-server.owner')
        self.me = f"{os.getpid()}-{time.time_ns()}"
        try:
            with open(self.ownerfile, 'w') as f:
                f.write(self.me)
        except OSError:
            pass
        # A hub that starts with no robot yet (a reload, or Sapphire restarted with ours still running): stop it
        # STOP_AFTER_S from now unless a robot joins first. stop() only ever stops the one we started.
        self.no_robots()

    # ---- what the hub tells us
    def robot_joined(self):
        if not SD_DIR:
            return
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
        threading.Thread(target=self.start, daemon=True, name='jibo-sd-server').start()

    def no_robots(self):
        self._later(self.stop)

    def hub_stopped(self):
        """The hub stops: a reload (a newer hub takes over the same server; the pid file says it is ours) or the
        plugin switched off (no newer hub: the server is stopped after STOP_AFTER_S, as when the last robot leaves)."""
        self._later(self._stop_if_left)

    def _later(self, fn):
        if not SD_DIR:
            return
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.timer = threading.Timer(STOP_AFTER_S, fn)
            self.timer.daemon = True
            self.timer.start()

    def _stop_if_left(self):
        try:
            with open(self.ownerfile) as f:
                if f.read().strip() != self.me:
                    return                                # a newer hub looks after it now
        except OSError:
            pass
        logger.info("[JIBO] image server: the Jibo plugin is off")
        self.stop()

    # ---- the server
    def _our_pid(self):
        try:
            with open(self.pidfile) as f:
                return int(f.read().strip() or 0)
        except (OSError, ValueError):
            return 0

    def _alive(self, pid):
        """Is that pid still OUR sd-server.exe (not a new process that got the same number)?"""
        if not pid:
            return False
        try:
            path = _ps(f"(Get-Process -Id {pid} -ErrorAction SilentlyContinue).Path")
        except Exception:
            return False
        return path.lower() == (SD_DIR + r'\bin\sd-server.exe').lower()

    def start(self):
        if not self.starting.acquire(blocking=False):
            return
        try:
            if answering():
                ours = self._alive(self._our_pid())
                logger.info(f"[JIBO] image server: already running on {PORT}" + (' (started by Jibo)' if ours else ' (not ours: left alone)'))
                return
            exe = os.path.join(_local(SD_DIR), 'bin', 'sd-server.exe')
            if not os.path.exists(exe):
                logger.warning(f"[JIBO] image server: {SD_DIR}\\bin\\sd-server.exe not found: Sapphire's image tool stays off")
                return
            args = ' '.join(f'"{SD_DIR}\\{a}"' if a.startswith('models') else a for a in MODELS)
            args += f' --attn-type auto --listen-ip 127.0.0.1 --listen-port {PORT}'
            one_gpu = f"$env:CUDA_DEVICE_ORDER='PCI_BUS_ID'; $env:CUDA_VISIBLE_DEVICES='{GPU}'; " if GPU else ''
            script = (one_gpu + f"$p = Start-Process -FilePath '{SD_DIR}\\bin\\sd-server.exe' -ArgumentList '{args}' "
                      f"-WorkingDirectory '{SD_DIR}' -WindowStyle Hidden -PassThru "
                      f"-RedirectStandardOutput '{SD_DIR}\\sd-server.log' -RedirectStandardError '{SD_DIR}\\sd-server.err.log'; "
                      f"Set-Content -Path '{SD_DIR}\\sd-server.pid' -Value $p.Id -NoNewline")
            self._forget()
            # Not waited for: WSL keeps powershell.exe until the server it started ends (a wait hung 30 s,
            # 2026-12-18 test). A thread reaps it then.
            ps = subprocess.Popen([_powershell(), '-NoProfile', '-NonInteractive', '-Command', script],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  start_new_session=True)
            threading.Thread(target=ps.wait, daemon=True, name='jibo-sd-server-reap').start()
            t_end = time.time() + 20
            while time.time() < t_end and not self._our_pid():
                time.sleep(0.5)
            pid = self._our_pid()
            if not pid:
                logger.warning("[JIBO] image server: did not start (no process id)")
                return
            t_end = time.time() + READY_S
            while time.time() < t_end and not answering():
                time.sleep(1)
            logger.info(f"[JIBO] image server started for Jibo (pid {pid}, GPU {GPU or 'any'}, port {PORT})"
                        + ('' if answering() else f": not answering after {READY_S} s, see {SD_DIR}\\sd-server.err.log"))
        except Exception as e:
            logger.warning(f"[JIBO] image server: could not start: {e}")
        finally:
            self.starting.release()

    def stop(self):
        with self.lock:
            self.timer = None
        pid = self._our_pid()
        if not self._alive(pid):
            if pid:
                logger.info("[JIBO] image server: ours had already stopped")
            self._forget()
            return
        try:
            _ps(f"Stop-Process -Id {pid} -Force")
            logger.info(f"[JIBO] image server stopped: no Jibo for {STOP_AFTER_S} s (pid {pid})")
        except Exception as e:
            logger.warning(f"[JIBO] image server: could not stop pid {pid}: {e}")
            return
        self._forget()

    def _forget(self):
        try:
            os.remove(self.pidfile)
        except OSError:
            pass

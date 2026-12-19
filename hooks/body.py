"""Jibo's body, told to the AI on every turn in his chat (v2 step 14, 2026-12-11).

User 2026-12-11: "Telling it to go up or down or to keep going up or down is tedious and the AI then forgets. Can we
wire this into the AI somehow better?" The static note lives in the chat's Custom Context (context.py, the user's
box); what changes turn to turn goes here, in Sapphire's per-turn ghost message (never kept in the chat):
  * where his body and head point now (motion.py keeps it)
  * a touch on his head it was not told about yet (touch.py)
  * what his body REALLY did since the last reply, limits included (v1 lesson: it stops her claiming moves)
FACTS ONLY (user 2026-12-15: "the ghost prompt was probably not designed to keep growing"): how to use him is in the
Custom Context note (context.py); a new ability is described there, never here.
Only on turns in a Jibo's chat (his own voice turns, and his curious ones). Kept short on purpose: v1 learned that
every extra hint gets overused.
"""
import re
import time

_FROM = re.compile(r'\[(?:Voice from|Typed on|Button pressed on) device "([^"]+)"')
DID_MAX = 4                     # the latest moves only: this line stays short
DID_S = 300                     # moves older than this are not news


def _hub():
    try:
        from plugins.jibo import jibo_hub
        return jibo_hub.running()
    except Exception:
        return None


def _robot_for(event, hub):
    m = _FROM.search(str(getattr(event, 'input', '') or '')[:400])
    if m and m.group(1) in getattr(hub, 'bound', {}):
        return hub.robot_for(m.group(1))
    chat = str(getattr(event, 'chat_name', '') or '').strip().lower()
    for r in list(hub.robots.values()):
        if r.alive and r.device_id and chat and chat == str((r.options or {}).get('chat') or '').strip().lower():
            return r
    return None


def pose_words(robot):
    p = robot.pose or {}
    yaw, pitch = int(p.get('yaw') or 0), int(p.get('pitch') or 0)
    return ('facing forward (home)' if abs(yaw) < 8 else f"facing {abs(yaw)} degrees {'left' if yaw > 0 else 'right'} of home") \
        + ('' if abs(pitch) < 5 else f", looking {abs(pitch)} degrees {'up' if pitch > 0 else 'down'}")


def ghost_inject(event):
    try:
        hub = _hub()
        if hub is None:
            return
        robot = _robot_for(event, hub)
        if robot is None:
            return
        from plugins.jibo import touch
        felt = touch.ghost(robot)
        if (robot.options or {}).get('body_enabled') is False:
            if felt:
                event.ghost_text = felt.strip()
            return
        now = time.time()
        did = [w for at, w in robot.did if now - at < DID_S]
        robot.did = []                                # told once
        hint = robot.hint[0] if robot.hint and now - robot.hint[1] < 60 else ''
        robot.hint = None
        event.ghost_text = (f"Jibo is {pose_words(robot)}."
                            + (' He is still turning to find the person and has NOT seen them yet.' if robot.searching() else '')
                            + (f" His body did since your last reply: {'; '.join(did[-DID_MAX:])}." if did else '')
                            + felt + (f" {hint}" if hint else ''))
    except Exception:
        pass

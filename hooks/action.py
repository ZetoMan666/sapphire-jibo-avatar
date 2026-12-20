"""The AI's device_action calls for Jibo, sorted out before Sapphire runs them (ai_calls.py, 2026-12-15).

Only calls for a Jibo Avatar device are touched; every other device and tool is left exactly as it is."""
import logging

logger = logging.getLogger('plugins.jibo')


def pre_execute(event):
    if getattr(event, 'function_name', None) != 'device_action':
        return
    try:
        a = event.arguments if isinstance(event.arguments, dict) else {}
        from plugins.jibo import ai_calls, jibo_hub, privacy
        hub = jibo_hub.running()
        device = str(a.get('device') or '').strip().lower()
        if hub is None or device not in hub.bound:
            return
        got = ai_calls.sort_out(a.get('capability'), a.get('action'), a.get('value'))
        if got:
            event.arguments = dict(a, capability=got[0], action=got[1], value=got[2])
        elif str(a.get('action') or '').strip() and not str(a.get('capability') or '').strip():
            logger.info(f"[JIBO] {device}: the AI asked for {privacy.words(a.get('action'), hub.robot_for(device))}, which he does not have")
            event.skip_llm = True
            event.result = (f"Nothing was done: Jibo has no '{a.get('action')}'. Give capability, action and value, for "
                            "example capability light, action color, value blue. device_action with only the device "
                            "lists everything he can do.")
    except Exception as e:
        logger.warning(f"[JIBO] a device_action was left as it came: {e}")

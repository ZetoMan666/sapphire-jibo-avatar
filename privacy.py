"""What stays out of the log, and what the AI may use (2.59.3).

Private chats: plugin.json says privacy_aware, so nothing said in a private chat may be written to the log or sent to
the web by this plugin.
    is_private(robot)     True when that Jibo's chat (or the turn running now) is private. Any doubt counts as private
    words(text, robot)    the text for a log line, or only its length when the chat is private

Sapphire's own switch "Sapphire may use this" (Ears, Camera, Body in the device window): core refuses the AI's
device_action for a part that is switched off, but Jibo also acts on stage directions and by himself.
    allowed(device_id, config)    the device's settings, with every part that is switched off there turned off here too
"""
import logging

logger = logging.getLogger('plugins.jibo')

PARTS = {'mic': 'ears_enabled', 'camera': 'camera_enabled', 'ptz': 'body_enabled'}


def is_private(robot=None):
    try:
        from core.chat.function_manager import scope_private
        if scope_private.get():                       # this turn's own chat, also when it is not Jibo's
            return True
        from core.api_fastapi import get_system
        from core.chat.history import landing_chat, sanitize_chat_name
        sm = get_system().llm_chat.session_manager
        named = str((getattr(robot, 'options', None) or {}).get('chat') or '').strip()
        chat = named or landing_chat(sm)              # the same chat core.devices.voice.chat_for() picks
        settings = sm.get_settings_for(chat)
        if settings is None and named and not sm.chat_exists(named):
            settings = sm.get_settings_for(sanitize_chat_name(named))
        return True if settings is None else bool(settings.get('private_chat'))
    except Exception:
        return True


def words(text, robot=None, most=None):
    text = str(text or '')
    if not text:
        return "''"
    if is_private(robot):
        return f'({len(text)} characters, not logged: private chat)'
    return repr(text[:most] if most else text)


def allowed(device_id, config):
    config = dict(config or {})
    try:
        from core.devices import engine
        shut = engine.locked(engine.rows()[device_id])
    except Exception as e:
        logger.warning(f"[JIBO] cannot read what Sapphire may use ({e}): ears, camera and body stay off")
        shut = list(PARTS)
    for part in shut:
        if part in PARTS:
            config[PARTS[part]] = False
    return config

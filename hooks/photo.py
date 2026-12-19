"""The photo someone asked to see goes into the chat under the AI's answer (showpic.py, 2026-12-16)."""
import logging

logger = logging.getLogger('plugins.jibo')


def post_llm(event):
    try:
        from plugins.jibo import jibo_hub, showpic
        hub = jibo_hub.running()
        if hub is not None and event.response:
            event.response = showpic.under(hub, event.input, event.response, event.chat_name)
    except Exception as e:
        logger.warning(f"[JIBO] the photo could not be put under the answer: {e}")

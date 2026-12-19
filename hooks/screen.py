"""A tool's pictures on a Jibo turn also go to his screen (screen.py, 2.47.0, 2026-12-17)."""
import logging

logger = logging.getLogger('plugins.jibo')


def post_execute(event):
    try:
        from plugins.jibo import jibo_hub, screen
        hub = jibo_hub.running()
        if hub is not None:
            screen.from_tool(hub, getattr(event, 'function_name', ''), getattr(event, 'result', None))
    except Exception as e:
        logger.warning(f"[JIBO] a tool's picture could not go to his screen: {e}")

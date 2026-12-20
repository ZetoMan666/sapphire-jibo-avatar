"""The Jibo note in Jibo's chat's Custom Context (v2, 2026-12-11; keeps itself up to date since 2026-12-15).

User 2026-12-11: the note belongs in the chat's Custom Context (system prompt, beside the character's own prompt,
never in place of it), "If the plugin is enabled we should do this automatically. A user can then decide to remove
it if they like. If the plugin is disabled, a new chat does not include the custom context."
User 2026-12-15: "the context can be improved as Sapphire evolves and the ghost prompt is kept short and up to date".

So EVERYTHING FIXED is here: how to talk, what he can do, how to ask for it. No tools are named:
a chat's toolset may not have them, and then she made something up (2026-12-15). Only what changes from turn to turn goes in
the ghost (hooks/body.py). A new ability = a line in note() here, never in the ghost.

  * only while the plugin runs (driver tend), only in the chat named in the Ears' "Talks in chat"
  * made from the device's settings: what is switched off is not mentioned
  * the text we wrote is kept in the chat's settings (WROTE). When note() changes, our text is replaced where it stands;
    words of the user's around it stay. If it is no longer there as we wrote it, the user edited or removed it: it is
    left alone for good.
"""
import logging

logger = logging.getLogger(__name__)

MARK = 'jibo_context_added'                     # the note was added to this chat once
WROTE = 'jibo_context_text'                     # exactly what we wrote last

# the note as it was before WROTE existed (2.0 - 2.28): recognised, so it can be brought up to date
OLD = (
    "You are talking through Jibo, a small social robot that is your body in the room: his speaker is your voice, "
    "his round eye on the screen is your face. Always answer in spoken words, the way you would talk to someone in "
    "the room: short and natural (one to three sentences), no lists, markdown or emoji. A reply that is only an "
    "action is never an answer. You may add one short action between single asterisks, like *smiles*, *nods*, "
    "*shakes head*, *shrugs*, *waves*, *laughs*, *tilts head*, *looks down*, *bows* or *does a little dance*: "
    "Jibo acts it out with his own moves and it is never spoken. Most replies need no action. The light ring "
    "(*light ring glows soft blue*) is only for a real change of mood, rarely, and fades by itself."
)
_done = {}                                      # chat -> the note checked in this run (no DB read on every tend)


def _on(config, key):
    return (config or {}).get(key) is not False


def note(config, device_id='jibo'):
    """The fixed instructions for this Jibo, from what is switched on."""
    body, eye, voice = _on(config, 'body_enabled'), _on(config, 'eye_enabled'), _on(config, 'voice_enabled')
    light, camera = _on(config, 'light_enabled'), _on(config, 'camera_enabled')
    out = ["You are talking through Jibo, a small social robot that is your body in the room: his speaker is your voice, "
           "his round eye is your face. Answer in spoken words, short and natural (one to three sentences), no lists, "
           "markdown or emoji."]
    if body or eye or voice or light:
        out.append("ACTIONS: words between single asterisks are acted out by Jibo and never spoken. At most one or two in a "
                   "reply, most replies need none, and an action alone is never an answer.")
        shows = [w for w, on in (('light ring', light), ('eye', eye), ('body', body)) if on]
        if shows:
            out.append("FEELINGS: when you feel something, begin that sentence with it: *happy*, *excited*, *love*, "
                       "*surprised*, *curious*, *sad*, *worried*, *scared* or *angry*. His "
                       + (' and '.join([', '.join(shows[:-1]), shows[-1]]) if len(shows) > 1 else shows[0])
                       + " show" + ('' if len(shows) > 1 else 's') + " it by themselves; do not talk about that unless asked."
                       .replace('themselves', 'themselves' if len(shows) > 1 else 'itself'))
        if voice:
            out.append("SOUNDS: *laughs*, *giggles*, *cries* and *sobs* play the real sound, so do not also write haha.")
    if body:
        out.append("MOVES: *looks left*, *looks right* (45 degrees from where he faces), *looks up*, *looks down*, "
                   "*looks at you*; *turns left*, *turns right* (his whole body, 30 degrees, adds up), *turns "
                   "around*, *turns until he sees you*, *goes home* (faces forward); *nods*, *shakes head*, *shrugs*, "
                   "*waves*, *bows*, *dances*. A move the person asks for is already done when you read their words: do "
                   "not do it again.")
        if eye:
            out.append("PLAYING: Jibo has little animations of his own, with eye and body: *plays pong*, *flies a kite*, *does a magic "
                       "trick*, *blows bubbles*, *plays basketball*, or *plays something* for a surprise. Only when someone asks or it "
                       "really fits, never two in a row.")
        out.append("Each turn a short line from the jibo plugin says where he faces and what his body really did. Claim "
                   "only moves listed there or answered as done.")
    if _on(config, 'touch_enabled'):
        out.append("TOUCH: you really feel hands on your head. When someone taps, pats, strokes or holds it you are told, and which "
                   "part; react as yourself. A tap while you talk or move means stop. Never claim a touch you were not told about.")
    if str((config or {}).get('curious') or '') != 'off':
        out.append("SLEEP: Jibo falls asleep by himself when nothing happens or it is dark, and anything wakes him; you are told when he "
                   "just woke up.")
    if camera:
        out.append("SEEING: when someone asks you to look, the picture that comes with their words is what his eye sees right now, "
                   "after the move they asked for. Say only what is in the newest picture; without one, say you have not looked. "
                   "You need no tool to see, and web pages are not his eye.")
    if camera:
        out.append("LOOKING CLOSER: Jibo has a second camera that sees closer and sharper. When something in the picture is too small or "
                   "unclear to read or to be sure of, do not guess: say a few words with *looks closer* and you get a detailed picture at once. "
                   "Take your time with that one.")
    if camera and body:
        out.append("LOOKING FOR SOMETHING: begin with *found* when the picture shows it. If it does not, say only *not yet* and a few "
                   "words: Jibo turns on by himself and you get a new picture, until it is found. Do not move him yourself then.")
    if eye:
        out.append("PICTURES: *shows a whale emoji* puts an emoji on his eye (animals, food, weather, sports, hearts). For "
                   "anything else show it in the chat with web_view_images.")
    if light:
        out.append("LIGHT: only when someone asks for a light: *light ring blue* (any colour), *light ring glows red*, *light ring "
                   "flickers orange* or *light ring rainbow*.")
    return '\n'.join(out)


def ensure(device_id, config):
    named = str((config or {}).get('chat') or '').strip()
    if not named:
        return
    new = note(config, device_id)
    if _done.get(named) == new:
        return
    try:
        from core.devices import voice
        chat, settings, why = voice.chat_for(config, device_id)      # makes the chat if it is not there yet
        if settings is None:
            logger.info("[JIBO] Custom Context not added: his chat cannot be opened now")
            return
        ctx = str(settings.get('custom_context') or '').replace('\r\n', '\n')
        wrote = str(settings.get(WROTE) or '')
        patch, what = {}, ''
        if not settings.get(MARK):
            patch, what = {MARK: True, WROTE: new}, 'added to'
            if new not in ctx:
                patch['custom_context'] = (ctx.strip() + '\n\n' + new).strip()
        elif new in ctx:
            if wrote != new:
                patch = {WROTE: new}
        else:
            ours = next((t for t in (wrote, OLD) if t and t in ctx), '')
            if ours:
                patch, what = {WROTE: new, 'custom_context': ctx.replace(ours, new, 1)}, 'brought up to date in'
            else:
                logger.info("[JIBO] the Jibo note in his chat was edited or removed by you: left as it is")
        if patch and not voice._system().llm_chat.session_manager.set_named_chat_settings(chat, patch):
            return                              # could not be saved now: the next tend tries again
        _done[named] = new
        if what:
            logger.info(f"[JIBO] the Jibo note was {what} the Custom Context of his chat "
                        "(edit or remove it there as you like; then it is left alone)")
    except Exception as e:
        logger.warning(f"[JIBO] Custom Context not added: {e}")

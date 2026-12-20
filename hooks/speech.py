"""What Jibo says aloud: stage directions are never spoken, they are FEELINGS (v2 step 9, 2026-12-11).

The AI writes stage directions between single stars: "*light ring pulses warm amber*", "*smiles*". Sapphire's voice
reads them out with a pause around them (core/tts/streaming.py, stage prosody), so Jibo said "light ring pulses warm
amber" (log 2026-12-11 18:34). User rule: light ring actions are never spoken; they are feelings, used for actions
later. So, for Jibo's own speech streams only (the stream's device is a Jibo Avatar device; the main app and every
other device are left exactly as they are):

  tts_stream_start  finds that stream's text chunker (the pump calling this hook, found up the call stack: core puts it
                    in its _LIVE list only after the hook) and wraps its _clean(): a single-star pair becomes
                    OPEN ... CLOSE (private characters Sapphire's cleaning leaves alone); **bold** keeps its words.
  tts_chunk_text    takes OPEN ... CLOSE out of each chunk (a direction may span chunks), mutes a chunk left with no
                    words, and hands each feeling to the hub (hub.feeling: logged and kept per Jibo for actions later).
  tts_stream_end    forgets the stream.
Words she only stresses ("a bad *byte* day") ARE spoken: feelings.stressed() (2026-12-15).
A lone star with a space after it ("5 * 3") is not a stage direction. (X) asides are spoken as before.
"""
import logging
import re
import sys
import threading

logger = logging.getLogger('plugins.jibo')

OPEN, CLOSE = '', ''          # private use, outside the avatar marks (core uses U+E000-U+EFFF)
_streams = {}                             # stream id -> {'device', 'in', 'feeling'}
_WORDS = re.compile(r'[^\W_]', re.UNICODE)


def _hub():
    h = getattr(sys, '_jibo_avatar_hub', None)
    return h if (h is not None and getattr(h, 'alive', False)) else None


def _is_jibo(device):
    h = _hub()
    return bool(device) and h is not None and device in getattr(h, 'bound', {})


def _find_pump(stream_id):
    f = sys._getframe(1)
    for _ in range(12):
        if f is None:
            return None
        me = f.f_locals.get('self')
        if me is not None and getattr(me, '_stream_id', None) == stream_id and hasattr(me, 'chunker'):
            return me
        f = f.f_back
    return None


def _wrap(chunker):
    """Single stars become OPEN/CLOSE before Sapphire's own cleaning sees them (it would make them a spoken aside)."""
    if getattr(chunker, '_jibo_wrapped', False):
        return
    orig = chunker._clean
    # The model streams a star as a token of its own ("*", "light ring", ...): stars at the END of a piece wait
    # (`stars`) until the next piece shows what follows them (2.9.1 dropped them as lone stars: the user heard
    # "light ring pulses warm amber" again, 2026-12-11 18:55).
    st = {'in': False, 'stars': 0}

    def decide(run, nxt, out):
        if run == 1:
            if st['in']:
                out.append(CLOSE)
                st['in'] = False
            elif nxt and not nxt.isspace():
                out.append(OPEN)
                st['in'] = True
            # a lone star before a space (or at the very end): dropped, as Sapphire would
        # two or more: **bold**, its words are spoken

    def clean(piece):
        out, i, n = [], 0, len(piece)
        if st['stars'] and n:
            j = 0
            while j < n and piece[j] == '*':
                j += 1
            if j == n:                                   # still only stars: keep waiting
                st['stars'] += n
                return orig('')
            decide(st['stars'] + j, piece[j], out)
            st['stars'], i = 0, j
        while i < n:
            ch = piece[i]
            if ch != '*':
                out.append(ch)
                i += 1
                continue
            j = i
            while j < n and piece[j] == '*':
                j += 1
            if j == n:                                   # stars at the end of the piece: decide with the next one
                st['stars'] = j - i
                break
            decide(j - i, piece[j], out)
            i = j
        return orig(''.join(out))

    def flush_stars():
        if st['stars']:
            out = []
            decide(st['stars'], '', out)
            st['stars'] = 0
            return ''.join(out)
        return ''
    chunker._jibo_flush_stars = flush_stars

    chunker._clean = clean
    chunker._jibo_wrapped = True


def _stressed(words, before):
    try:
        from plugins.jibo import feelings
        return feelings.stressed(words, before)
    except Exception as e:
        logger.warning(f"[JIBO] speech filter: {e}")
        return False


_SENT = re.compile(r'(?<=[.!?\u2026])\s+')
_NORM = re.compile(r'[^a-z0-9]+')


def _log_words(st, text):
    """The text for the log; only its length when the chat is private (privacy.py)."""
    try:
        from plugins.jibo import privacy
        h = _hub()
        return privacy.words(text, h.robot_for(st['device']) if h is not None else None)
    except Exception:
        return f'({len(text)} characters)'


def _not_again(st, words):
    """A sentence already said in this reply is not said again (2.58.2). After a tool call mid-answer the model can
    write its whole answer a second time and Sapphire speaks both (log 2026-12-18 17:05:22-25: iteration 2 repeated all
    815 characters of iteration 1 after search_memory; "Higher up...", "And you...", "Honestly?" twice)."""
    if not words:
        return words
    said = st.setdefault('said_set', set())
    keep, dropped = [], []
    for part in _SENT.split(words):
        key = _NORM.sub(' ', part.lower()).strip()
        if key and key in said:
            dropped.append(part)
            continue
        if key:
            said.add(key)
        keep.append(part)
    if dropped:
        logger.info(f"[JIBO] said already in this reply, not again: {_log_words(st, ' | '.join(d[:50] for d in dropped))}")
    return ' '.join(keep)


THOUGHT_MAX_CHARS = 500        # a murmured thought of his own: about 30 s of speech at most (2.57.5)


def _new(hub, device, words, st=None):
    """His murmured thoughts: without what he said before (fresh.py), and short. A thought ran away on 2026-12-18
    15:41: 18,694 characters, then a web page, ~13 minutes of speech queued. Past THOUGHT_MAX_CHARS the rest is
    dropped (robot.hush, as when he is spoken to) and the AI's turn is ended. Anything else is left alone."""
    try:
        robot = hub.robot_for(device) if hub is not None and words else None
        if robot is not None:
            from plugins.jibo import fresh
            if fresh.thinking(robot):
                if robot.hush:
                    return ''
                words = fresh.keep(robot, words)
                if st is not None and words:
                    st['thought'] = st.get('thought', 0) + len(words)
                    if st['thought'] > THOUGHT_MAX_CHARS and st['thought'] - len(words) > 0:
                        _cut_thought(robot, st['thought'])
                        return ''
    except Exception as e:
        logger.warning(f"[JIBO] thoughts not checked for repeats: {e}")
    return words


def _cut_thought(robot, chars):
    robot.hush = True                                         # what is queued for his speaker is dropped too
    logger.info(f"[JIBO] {robot.friendly}: his thought ran on ({chars} characters): the rest is not said, the turn ends")

    def end():
        try:
            from core.devices import voice
            chat, settings, _why = voice.chat_for(robot.options or {}, robot.device_id)
            if settings is not None:
                voice._system().llm_chat.cancel_streams(chat)
        except Exception as e:
            logger.info(f"[JIBO] {robot.friendly}: his thought could not be ended: {e}")
    threading.Thread(target=end, daemon=True, name='jibo-thought-cut').start()


def tts_stream_start(event):
    md = event.metadata or {}
    sid, device = md.get('stream_id'), str(md.get('device') or '')
    if not sid or not _is_jibo(device):
        h = _hub()
        logger.info(f"[JIBO] speech filter: stream {sid} for device {device!r} is not Jibo's "
                    f"(Jibo devices: {sorted(getattr(h, 'bound', {}) or {}) if h else 'no hub'})")
        return
    pump = _find_pump(sid)
    if pump is None:
        logger.warning(f"[JIBO] speech filter: stream {sid} not found: stage directions will be spoken this turn")
        return
    _wrap(pump.chunker)
    _streams[sid] = {'device': device, 'in': False, 'feeling': '', 'pending': []}
    h = _hub()
    if h is not None and hasattr(h, 'clear_lines'):
        h.clear_lines(device)
    logger.info(f"[JIBO] speech filter on for {device}'s stream {sid}: stage directions are feelings, not spoken")


def tts_chunk_text(event):
    md = event.metadata or {}
    st = _streams.get(md.get('stream_id'))
    if st is None:
        return
    text = event.tts_text or ''
    spoken, done = [], []
    for ch in text:
        if ch == OPEN:
            st['in'], st['feeling'], st['before'] = True, '', (st.get('said', '') + ''.join(spoken))[-40:]
        elif ch == CLOSE:
            if st['in'] and st['feeling'].strip():
                if _stressed(st['feeling'], st.get('before', '')):
                    spoken.append(st['feeling'])          # "a bad *byte* day": a word of the sentence
                else:
                    done.append(st['feeling'].strip(' ,.;:'))
            st['in'], st['feeling'] = False, ''
        elif st['in']:
            st['feeling'] += ch
        else:
            spoken.append(ch)
    if spoken:
        st['said'] = (st.get('said', '') + ''.join(spoken) + ' ')[-40:]
    words = re.sub(r'\s+', ' ', ''.join(spoken)).strip()
    words = re.sub(r'^[\s,.;:]+', '', words)                 # the pause Sapphire put before the direction
    words = re.sub(r'\s+([,.;:!?])', r'\1', words)
    words = re.sub(r'([,;:])\1+', r'\1', words)
    h = _hub()
    words = _new(h, st['device'], words, st)
    words = _not_again(st, words)
    for f in done:
        if h is not None and hasattr(h, 'feeling'):
            try:
                h.feeling(st['device'], f)
            except Exception as e:
                logger.warning(f"[JIBO] feeling not kept: {e}")
        else:
            logger.info(f"[JIBO] feeling (not spoken): {_log_words(st, f)}")
    st['pending'].extend(done)
    if not _WORDS.search(words):
        event.tts_text = ''                                   # nothing left to say: this chunk is muted
        return
    if words != text:
        event.tts_text = words
    # this sentence will be spoken: its moves (and the feelings written before it) play when its sound starts
    if h is not None and hasattr(h, 'line'):
        h.line(st['device'], words, st['pending'])
    st['pending'] = []


def tts_stream_end(event):
    md = event.metadata or {}
    st = _streams.pop(md.get('stream_id'), None)
    if not st:
        return
    h = _hub()
    if st['in'] and st['feeling'].strip():
        left = st['feeling'].strip(' ,.;:')
        if h is not None and hasattr(h, 'feeling'):
            h.feeling(st['device'], left)
        st['pending'].append(left)
    if st['pending'] and h is not None and hasattr(h, 'act_now'):
        h.act_now(st['device'], st['pending'])                # no words came after them: now

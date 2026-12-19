"""What the AI asked Jibo to do, put in the form Sapphire's device_action takes (2026-12-15).

All 80 device_action calls in Jibo's chat said {"device": "jibo", "action": "face happy"}: the part of him and the
value inside `action`, no `capability`. Or the wrong part is named: speaker + gesture happy (2026-12-16). Core answers that with the list of what he can do and does nothing, so no move,
feeling or light the AI asked for that way ever happened. hooks/action.py runs sort_out() on such a call first.
"""
import re

PARTS = {
    'light': 'light', 'lights': 'light', 'ring': 'light', 'light ring': 'light', 'led': 'light', 'leds': 'light',
    'face': 'face', 'eye': 'face', 'eyes': 'face', 'ptz': 'ptz', 'body': 'ptz', 'head': 'ptz', 'neck': 'ptz',
    'camera': 'camera', 'speaker': 'speaker', 'voice': 'speaker',
}
ACTIONS = {
    'light': {'color': 'color', 'colour': 'color', 'solid': 'color', 'steady': 'color', 'glow': 'glow', 'glows': 'glow',
              'glowing': 'glow', 'pulse': 'glow', 'breathe': 'glow', 'flicker': 'flicker', 'rainbow': 'rainbow', 'off': 'off'},
    'face': {'feel': 'feel', 'feeling': 'feel', 'blink': 'blink', 'emoji': 'emoji'},
    'ptz': {'look': 'look', 'turn': 'turn', 'search': 'search', 'gesture': 'gesture', 'home': 'home', 'stop': 'stop',
            'play': 'play', 'plays': 'play', 'skit': 'play', 'animation': 'play', 'perform': 'play'},
    'camera': {'look': 'look', 'picture': 'look', 'photo': 'look', 'snapshot': 'look', 'see': 'look'},
    'speaker': {'say': 'say', 'speak': 'say', 'laugh': 'laugh', 'giggle': 'giggle', 'cry': 'cry', 'sob': 'sob'},
}
# an action word that names its part by itself ('off' and 'stop' could mean more than one thing: 'off' needs its part)
ALONE = {w: (part, act) for part in ('speaker', 'face', 'light', 'ptz') for w, act in ACTIONS[part].items() if w != 'off'}
_LOOKS = re.compile(r'^(at |to |the |straight )*(left|right|up|down|center|centre|ahead|forward|you|me|him|her|them|person|face)\b')


def sort_out(capability, action, value):
    """(capability, action, value) as Sapphire takes them, or None when it cannot be told what was meant."""
    cap = str(capability or '').strip().lower()
    act = str(action or '').strip()
    val = '' if value is None else str(value).strip()
    if cap in ACTIONS and act.lower() in set(ACTIONS[cap].values()):
        return cap, act.lower(), val                  # already right
    if not act and not (cap and val):
        return None                                   # only asking what he can do
    text = re.sub(r'[\s:=/,()"]+', ' ', act).strip()
    said = bool(re.match(r'(?i)(speaker |voice )?(say|speak)\b', text))
    words = (act if said else text).split()
    low = [w.lower() for w in words]
    part = PARTS.get(cap) or PARTS.get(cap.replace('_', ' '))
    if cap and not part:
        return None                                   # no such part: core's answer says so
    if not part or (low and PARTS.get(low[0]) == part) or ' '.join(low[:2]) == 'light ring':
        for n in (2, 1):                              # 'light ring blue', 'face happy'
            head = ' '.join(low[:n])
            if len(low) >= n and head in PARTS and (not part or PARTS[head] == part):
                part, words, low = PARTS[head], words[n:], low[n:]
                break
    rest = lambda k: ' '.join(words[k:] + ([val] if val else []))
    if not part:
        if not low:
            return None
        if low[0] in ('look', 'looks'):
            r = rest(1).lower()
            return ('ptz', 'look', r) if _LOOKS.match(r) else ('camera', 'look', r)
        if low[0] == 'rainbow' and 'emoji' in low:
            return 'face', 'emoji', 'rainbow'
        if low[0] not in ALONE:
            return None
        part, act = ALONE[low[0]]
        return part, act, rest(1)
    if low and low[0] in ACTIONS[part]:
        return part, ACTIONS[part][low[0]], rest(1)
    # an action of another part of him, or that part's name: the action tells what was meant, not the part. 'stop' is
    # left alone: which one should stop is not clear
    if low and low[0] != 'stop' and (low[0] in ALONE or low[0] in PARTS or ' '.join(low[:2]) in PARTS) and PARTS.get(low[0]) != part \
            and not (part == 'ptz' and low[0] == 'face' and low[1:2] and low[1] in ('you', 'me', 'him', 'her', 'them', 'the', 'left', 'right')):
        moved = sort_out('', ' '.join(words), val)
        if moved and moved[0] != part:
            return moved
    if low and part == 'light':                       # 'light blue', 'ring soft blue glow'
        for w in low:
            if w in ACTIONS['light'] and ACTIONS['light'][w] != 'color':
                return 'light', ACTIONS['light'][w], ' '.join([x for x in words if x.lower() != w] + ([val] if val else []))
        return 'light', 'color', rest(0)
    if part == 'light' and val:
        return 'light', 'color', val
    if part == 'face' and (low or val):               # 'face happy'
        return 'face', 'feel', rest(0)
    if part == 'camera':
        return 'camera', 'look', rest(0)
    if part == 'ptz' and _LOOKS.match(rest(0).lower()):
        return 'ptz', 'look', rest(0)
    return None

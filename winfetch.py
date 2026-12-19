"""Fetch web pages or pictures through WINDOWS, for a Sapphire inside WSL whose internet does not work.

User 2026-12-11 chose this workaround: WSL here reaches the house network but not the internet (every site timed out
from WSL, Bing answered Windows in 0.3 s), so "show me a dolphin" found no picture. Run with Windows Python (the
plugin starts it through WSL interop, like bridge.py); standard library only:

    py winfetch.py <url> [<url> ...]      -> one JSON line per url on stdout:
                                             {"url", "ok", "status", "type", "data" (base64)} or {"url", "ok": false, "error"}

Only http(s); at most MAX_BYTES each; a plain browser User-Agent and nothing about the user.
"""
import base64
import json
import sys
import urllib.request

MAX_BYTES = 3_000_000
TIMEOUT_S = 10
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/124.0 Safari/537.36')


def fetch(url):
    if not url.startswith(('http://', 'https://')):
        return {'url': url, 'ok': False, 'error': 'only http(s)'}
    try:
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'en-US,en;q=0.9'})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                return {'url': url, 'ok': False, 'error': 'too large'}
            return {'url': url, 'ok': True, 'status': r.status, 'type': r.headers.get('Content-Type', ''),
                    'data': base64.b64encode(data).decode('ascii')}
    except Exception as e:
        return {'url': url, 'ok': False, 'error': f"{type(e).__name__}: {e}"[:200]}


if __name__ == '__main__':
    for u in sys.argv[1:]:
        sys.stdout.write(json.dumps(fetch(u)) + '\n')
        sys.stdout.flush()

#!/usr/bin/env python3
"""
server.py - local web server for Chess Coach.

Run:   python3 server.py            (then open http://localhost:8000)
       python3 server.py --port 9000 --no-browser
       python3 server.py --host 0.0.0.0   (let other devices on your network play)

Uses only the Python standard library. The AI runs entirely on this machine;
the page is served with a Content-Security-Policy that lets it talk to this
server and nothing else. The only Internet access is when the player clicks
a YouTube link in the explanations.

API (all JSON):
  POST /api/play  {"moves": ["e2e4", ...], "ai": "w"|"b", "level": 1|2|3,
                   "go": true, "explain": true}
    Replays the moves (the client keeps the game; the server is stateless),
    explains the player's last move, lets the AI reply if it's its turn, and
    returns the new board, legal moves and explanations.
"""

import argparse
import base64
import gzip
import hashlib
import json
import os
import random
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from engine import (WHITE, BLACK, Position, Searcher, parse_uci, move_uci, sq_name)
from explain import explain_move, game_over_note, book_moves

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE_PATH = os.path.join(HERE, 'static', 'index.html')

LEVELS = {
    1: {'max_depth': 2, 'time': 0.5, 'noise': 80},    # Easy: shallow + randomness
    2: {'max_depth': 64, 'time': 1.0, 'noise': 0},    # Normal
    3: {'max_depth': 64, 'time': 3.0, 'noise': 0},    # Hard
}
MAX_BODY = 32 * 1024
MAX_MOVES = 1000
SEARCH_SLOTS = threading.BoundedSemaphore(2)          # at most 2 searches at once


class BadRequest(Exception):
    pass


# --------------------------------------------------------------------------
# Game logic
# --------------------------------------------------------------------------
def pick_ai_move(pos, moves, level):
    cfg = LEVELS[level]
    legal = {move_uci(m): m for m in pos.legal_moves()}
    book = [u for u in book_moves(moves) if u in legal]
    if book:
        return {'move': legal[random.choice(book)], 'book': True, 'score': None,
                'depth': 0, 'pv': []}
    with SEARCH_SLOTS:
        res = Searcher().search(pos, cfg['max_depth'], cfg['time'], cfg['noise'])
    tmp, pv = pos.copy(), []
    for m in res['pv']:
        pv.append(tmp.san(m))
        tmp.make(m)
    res['pv'] = pv
    res['book'] = False
    return res


def play(data):
    if not isinstance(data, dict):
        raise BadRequest('expected a JSON object')
    moves = data.get('moves', [])
    if (not isinstance(moves, list) or len(moves) > MAX_MOVES or
            not all(isinstance(m, str) and 4 <= len(m) <= 5 for m in moves)):
        raise BadRequest('moves must be a list of UCI strings like "e2e4"')
    ai_side = WHITE if data.get('ai') == 'w' else BLACK
    level = data.get('level', 2)
    if level not in LEVELS:
        level = 2
    go = data.get('go', True) is not False
    explain = data.get('explain', True) is not False

    pos = Position()
    user_part = None
    prev_capture = None            # square of the previous move if it captured
    for i, u in enumerate(moves):
        m = parse_uci(u, pos.legal_moves())
        if m is None:
            raise BadRequest('illegal move %r at ply %d' % (u, i + 1))
        if explain and i == len(moves) - 1 and pos.side != ai_side:
            note, san = explain_move(pos, m, moves[:i], 'user', prev_capture=prev_capture)
            user_part = {'san': san, 'note': note}
        undo = pos.make(m)
        prev_capture = m[1] if undo[2] else None

    last = moves[-1] if moves else None
    legal = pos.legal_moves()
    over = pos.outcome(legal)
    ai_part = None
    if go and over is None and pos.side == ai_side:
        info = pick_ai_move(pos, moves, level)
        m = info['move']
        note, san = explain_move(pos, m, moves, 'ai', info, prev_capture=prev_capture)
        last = move_uci(m)
        pos.make(m)
        ai_part = {'uci': last, 'san': san, 'note': note}
        legal = pos.legal_moves()
        over = pos.outcome(legal)

    resp = {
        'board': pos.board_string(),
        'turn': 'w' if pos.side == WHITE else 'b',
        'legal': [] if over else [move_uci(m) for m in legal],
        'last': [last[:2], last[2:4]] if last else None,
        'check': sq_name(pos.kings[pos.side]) if pos.in_check() else None,
        'fen': pos.fen(),
        'user': user_part,
        'ai': ai_part,
        'over': None,
    }
    if over:
        reason, winner = over
        resp['over'] = {
            'result': '1-0' if winner == WHITE else '0-1' if winner == BLACK else '½-½',
            'reason': reason,
            'note': game_over_note(reason, winner, -ai_side),
        }
    return resp


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
def _load_page():
    with open(PAGE_PATH, 'rb') as f:
        page = f.read()
    text = page.decode('utf-8')

    def hashes(tag):
        found = re.findall(r'<%s>(.*?)</%s>' % (tag, tag), text, re.S)
        return ' '.join("'sha256-%s'" % base64.b64encode(
            hashlib.sha256(s.encode('utf-8')).digest()).decode() for s in found)

    # Only this page's own inline script/style may run, and it may only talk
    # to this server: the AI can't reach the Internet even by accident.
    csp = ("default-src 'none'; script-src %s; style-src %s; connect-src 'self'; "
           "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
           % (hashes('script'), hashes('style')))
    etag = '"%s"' % hashlib.sha1(page).hexdigest()[:16]
    return page, gzip.compress(page, 9), etag, csp


PAGE, PAGE_GZ, PAGE_ETAG, PAGE_CSP = _load_page()


class Handler(BaseHTTPRequestHandler):
    server_version = 'ChessCoach/1.0'
    sys_version = ''

    def _send(self, code, body, ctype, headers=(), precompressed=None):
        gz = 'gzip' in self.headers.get('Accept-Encoding', '')
        if gz and precompressed is not None:
            body = precompressed
        elif gz and len(body) > 600:
            body = gzip.compress(body, 6)
        else:
            gz = False
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Vary', 'Accept-Encoding')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        if gz:
            self.send_header('Content-Encoding', 'gzip')
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        self._send(code, body, 'application/json; charset=utf-8', [('Cache-Control', 'no-store')])

    def do_GET(self):
        path = self.path.split('?', 1)[0]
        if path in ('/', '/index.html'):
            if self.headers.get('If-None-Match') == PAGE_ETAG:
                self.send_response(304)
                self.send_header('ETag', PAGE_ETAG)
                self.end_headers()
                return
            self._send(200, PAGE, 'text/html; charset=utf-8',
                       [('ETag', PAGE_ETAG), ('Cache-Control', 'no-cache'),
                        ('Content-Security-Policy', PAGE_CSP)], precompressed=PAGE_GZ)
        elif path == '/favicon.ico':
            self.send_response(204)
            self.end_headers()
        else:
            self._json(404, {'error': 'not found'})

    do_HEAD = do_GET

    def do_POST(self):
        if self.path != '/api/play':
            return self._json(404, {'error': 'not found'})
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            return self._json(413, {'error': 'request too large'})
        try:
            data = json.loads(self.rfile.read(length) or b'{}')
            self._json(200, play(data))
        except (BadRequest, ValueError) as e:
            self._json(400, {'error': str(e)})
        except Exception as e:  # keep the server alive, report the problem
            self.log_error('internal error: %r', e)
            self._json(500, {'error': 'internal server error'})

    def log_message(self, fmt, *args):
        sys.stderr.write('%s  %s\n' % (self.address_string(), fmt % args))


def main():
    ap = argparse.ArgumentParser(description='Chess Coach local server')
    ap.add_argument('--host', default='127.0.0.1',
                    help='address to listen on (default 127.0.0.1 = this computer only)')
    ap.add_argument('--port', type=int, default=8000)
    ap.add_argument('--no-browser', action='store_true', help="don't open a browser tab")
    args = ap.parse_args()

    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    shown = 'localhost' if args.host in ('127.0.0.1', '0.0.0.0', '') else args.host
    url = 'http://%s:%d/' % (shown, args.port)
    print('Chess Coach is running at %s  (press Ctrl+C to stop)' % url)
    if not args.no_browser:
        threading.Timer(0.6, webbrowser.open, (url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')
    finally:
        httpd.server_close()


if __name__ == '__main__':
    main()

"""
explain.py - turns moves into plain-English explanations and links famous
chess ideas (openings, tactics, special moves) to YouTube.

Everything is generated locally from the engine; nothing here uses the
network. The only Internet access happens when the player clicks a link.

Explanations are returned as a list of "segments": [text] for plain text or
[text, url] for a link. The web page turns these into text nodes and <a>
tags, so no HTML is ever sent from the server.

To point a term at one specific video instead of a YouTube search, replace
its search text in TERMS (or add the opening to OPENING_VIDEOS) with a full
URL, for example:
    'fork': ('fork', 'https://www.youtube.com/watch?v=VIDEO_ID'),
"""

import re
from urllib.parse import quote_plus

from engine import (WHITE, PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING,
                    PIECE_VALUE, PIECE_NAME, SQUARES, SLIDE_DIRS, KING_STEPS,
                    MATE, MATE_BOUND, sq_name, parse_sq, move_uci)

YOUTUBE_SEARCH = 'https://www.youtube.com/results?search_query='

# key: (link text, YouTube search text OR a full https:// URL)
TERMS = {
    'check': ('check', 'chess check explained for beginners'),
    'checkmate': ('checkmate', 'chess checkmate explained for beginners'),
    'castling': ('castling', 'chess castling rules explained'),
    'en_passant': ('en passant', 'en passant chess rule explained'),
    'promotion': ('pawn promotion', 'chess pawn promotion explained'),
    'underpromotion': ('underpromotion', 'chess underpromotion explained'),
    'fork': ('fork', 'chess fork tactic explained'),
    'royal_fork': ('royal fork', 'chess royal fork explained'),
    'pin': ('pin', 'chess pin tactic explained'),
    'absolute_pin': ('absolute pin', 'chess absolute pin vs relative pin explained'),
    'skewer': ('skewer', 'chess skewer tactic explained'),
    'discovered_attack': ('discovered attack', 'chess discovered attack explained'),
    'discovered_check': ('discovered check', 'chess discovered check explained'),
    'double_check': ('double check', 'chess double check explained'),
    'sacrifice': ('sacrifice', 'chess sacrifice explained'),
    'hanging_piece': ('hanging piece', 'chess hanging pieces explained'),
    'exchange': ('trade', 'chess when to trade pieces explained'),
    'fianchetto': ('fianchetto', 'chess fianchetto explained'),
    'development': ('development', 'chess piece development opening principles'),
    'center': ('control of the center', 'chess control the center explained'),
    'passed_pawn': ('passed pawn', 'chess passed pawn explained'),
    'back_rank_mate': ('back-rank mate', 'chess back rank mate explained'),
    'smothered_mate': ('smothered mate', 'chess smothered mate explained'),
    'scholars_mate': ("Scholar's Mate", 'scholars mate chess explained'),
    'fools_mate': ("Fool's Mate", 'fools mate chess explained'),
    'forced_mate': ('forced checkmate', 'chess forced checkmate calculation explained'),
    'stalemate': ('stalemate', 'chess stalemate explained'),
    'threefold': ('threefold repetition', 'chess threefold repetition rule explained'),
    'fifty_move': ('fifty-move rule', 'chess fifty move rule explained'),
    'insufficient': ('insufficient material', 'chess insufficient material draw explained'),
}

# Optional: map an opening name to one specific video URL.
OPENING_VIDEOS = {
    # "Italian Game": "https://www.youtube.com/watch?v=VIDEO_ID",
}

# (name, moves in UCI, use in the AI's opening book?)
OPENINGS = [
    ("King's Pawn Opening", "e2e4", True),
    ("Queen's Pawn Opening", "d2d4", True),
    ("English Opening", "c2c4", True),
    ("Zukertort Opening", "g1f3", True),
    ("Bird's Opening", "f2f4", False),
    ("Réti Opening", "g1f3 d7d5 c2c4", True),
    ("Open Game", "e2e4 e7e5", True),
    ("Sicilian Defense", "e2e4 c7c5", True),
    ("French Defense", "e2e4 e7e6", True),
    ("Caro-Kann Defense", "e2e4 c7c6", True),
    ("Scandinavian Defense", "e2e4 d7d5", True),
    ("Alekhine's Defense", "e2e4 g8f6", False),
    ("Modern Defense", "e2e4 g7g6", False),
    ("Pirc Defense", "e2e4 d7d6 d2d4 g8f6", False),
    ("King's Gambit", "e2e4 e7e5 f2f4", False),
    ("Vienna Game", "e2e4 e7e5 b1c3", True),
    ("King's Knight Opening", "e2e4 e7e5 g1f3", True),
    ("Petrov's Defense", "e2e4 e7e5 g1f3 g8f6", True),
    ("Stafford Gambit", "e2e4 e7e5 g1f3 g8f6 f3e5 b8c6", False),
    ("Philidor Defense", "e2e4 e7e5 g1f3 d7d6", False),
    ("Italian Game", "e2e4 e7e5 g1f3 b8c6 f1c4", True),
    ("Giuoco Piano", "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5", True),
    ("Evans Gambit", "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 b2b4", False),
    ("Two Knights Defense", "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6", True),
    ("Fried Liver Attack", "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 f3g5 d7d5 e4d5 f6d5 g5f7", False),
    ("Ruy Lopez", "e2e4 e7e5 g1f3 b8c6 f1b5", True),
    ("Ruy Lopez, Morphy Defense", "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6", True),
    ("Ruy Lopez, Berlin Defense", "e2e4 e7e5 g1f3 b8c6 f1b5 g8f6", True),
    ("Scotch Game", "e2e4 e7e5 g1f3 b8c6 d2d4", True),
    ("Four Knights Game", "e2e4 e7e5 g1f3 b8c6 b1c3 g8f6", True),
    ("Open Sicilian", "e2e4 c7c5 g1f3 d7d6 d2d4", True),
    ("Sicilian Najdorf", "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6", True),
    ("Sicilian Dragon", "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 g7g6", True),
    ("Alapin Sicilian", "e2e4 c7c5 c2c3", False),
    ("Smith-Morra Gambit", "e2e4 c7c5 d2d4 c5d4 c2c3", False),
    ("French Defense, Advance Variation", "e2e4 e7e6 d2d4 d7d5 e4e5", True),
    ("Caro-Kann Defense, Advance Variation", "e2e4 c7c6 d2d4 d7d5 e4e5", True),
    ("Queen's Gambit", "d2d4 d7d5 c2c4", True),
    ("Queen's Gambit Declined", "d2d4 d7d5 c2c4 e7e6", True),
    ("Queen's Gambit Accepted", "d2d4 d7d5 c2c4 d5c4", True),
    ("Slav Defense", "d2d4 d7d5 c2c4 c7c6", True),
    ("London System", "d2d4 d7d5 c1f4", True),
    ("London System", "d2d4 g8f6 c1f4", True),
    ("Indian Defense", "d2d4 g8f6", True),
    ("King's Indian Defense", "d2d4 g8f6 c2c4 g7g6 b1c3 f8g7", True),
    ("Grünfeld Defense", "d2d4 g8f6 c2c4 g7g6 b1c3 d7d5", True),
    ("Nimzo-Indian Defense", "d2d4 g8f6 c2c4 e7e6 b1c3 f8b4", True),
    ("Queen's Indian Defense", "d2d4 g8f6 c2c4 e7e6 g1f3 b7b6", True),
    ("Catalan Opening", "d2d4 g8f6 c2c4 e7e6 g2g3", True),
    ("Benoni Defense", "d2d4 g8f6 c2c4 c7c5", False),
    ("Budapest Gambit", "d2d4 g8f6 c2c4 e7e5", False),
    ("Dutch Defense", "d2d4 f7f5", False),
    ("Englund Gambit", "d2d4 e7e5", False),
    ("English Opening, Reversed Sicilian", "c2c4 e7e5", True),
    ("Symmetrical English", "c2c4 c7c5", True),
]

OPENING_LINES = [(name, tuple(seq.split()), book) for name, seq, book in OPENINGS]
_EXACT = {}
for _name, _seq, _book in OPENING_LINES:
    _EXACT.setdefault(_seq, _name)


def opening_at(moves):
    """Name of the opening whose main line ends exactly at this move list."""
    return _EXACT.get(tuple(moves))


def opening_family(moves):
    """Most specific named opening that this move list has passed through."""
    for n in range(min(len(moves), 12), 0, -1):
        name = _EXACT.get(tuple(moves[:n]))
        if name:
            return name
    return None


def in_theory(moves):
    """True if the move list is still on (a prefix of) a known opening line."""
    t, n = tuple(moves), len(moves)
    return any(seq[:n] == t for _, seq, _ in OPENING_LINES if len(seq) >= n)


def book_moves(moves):
    """Next moves the AI may play from its opening book (duplicates = weight)."""
    t, n = tuple(moves), len(moves)
    return [seq[n] for _, seq, book in OPENING_LINES
            if book and len(seq) > n and seq[:n] == t]


# --------------------------------------------------------------------------
# Links / segments
# --------------------------------------------------------------------------
def _url(target):
    if target.startswith('https://') or target.startswith('http://'):
        return target
    return YOUTUBE_SEARCH + quote_plus(target)


def term_link(key, label=None):
    if key.startswith('op:'):
        name = key[3:]
        return [label or name, OPENING_VIDEOS.get(name) or _url(name + ' chess opening explained')]
    text, target = TERMS[key]
    return [label or text, _url(target)]


_LINK_RE = re.compile(r'\[\[([^\]|]+)(?:\|([^\]]+))?\]\]')


def to_segments(text):
    """'Plain [[fork]] text' -> [['Plain '], ['fork', url], [' text']]"""
    out, pos = [], 0
    for m in _LINK_RE.finditer(text):
        if m.start() > pos:
            out.append([text[pos:m.start()]])
        out.append(term_link(m.group(1), m.group(2)))
        pos = m.end()
    if pos < len(text):
        out.append([text[pos:]])
    return out


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
class _Voice:
    """Pronouns for 'I' (the AI) or 'you' (the player)."""

    def __init__(self, ai):
        if ai:
            self.subj, self.poss, self.opp_subj, self.opp_obj, self.opp_poss = (
                'I', 'my', 'you', 'you', 'your')
        else:
            self.subj, self.poss, self.opp_subj, self.opp_obj, self.opp_poss = (
                'you', 'your', 'I', 'me', 'my')
        self.Subj = _cap(self.subj)
        self.Poss = _cap(self.poss)
        self.Opp_poss = _cap(self.opp_poss)


def _cap(s):
    return s[:1].upper() + s[1:]


def _nm(t):
    return PIECE_NAME[t]


def _val(t):
    return 10000 if t == KING else PIECE_VALUE[t]


def _join(items):
    if len(items) <= 1:
        return ''.join(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1]


HOME = {WHITE: {KNIGHT: (parse_sq('b1'), parse_sq('g1')), BISHOP: (parse_sq('c1'), parse_sq('f1'))},
        -1: {KNIGHT: (parse_sq('b8'), parse_sq('g8')), BISHOP: (parse_sq('c8'), parse_sq('f8'))}}
CENTER = {parse_sq(s) for s in ('d4', 'e4', 'd5', 'e5')}
FIANCHETTO = {WHITE: {parse_sq('g2'): parse_sq('g3'), parse_sq('b2'): parse_sq('b3')},
              -1: {parse_sq('g7'): parse_sq('g6'), parse_sq('b7'): parse_sq('b6')}}


def _is_passed(pos, sq, side):
    f, r = sq & 7, sq >> 4
    for s in SQUARES:
        if pos.board[s] == -PAWN * side and abs((s & 7) - f) <= 1:
            if (side == WHITE and (s >> 4) > r) or (side != WHITE and (s >> 4) < r):
                return False
    return True


def _slider_targets(pos, side, skip):
    """{(slider_square, enemy_square)} for every direct slider attack by `side`."""
    b, out = pos.board, set()
    for s in SQUARES:
        p = b[s]
        if p * side <= 0 or s in skip:
            continue
        t = abs(p)
        if t not in (BISHOP, ROOK, QUEEN):
            continue
        for d in SLIDE_DIRS[t]:
            x = s + d
            while not x & 0x88:
                if b[x]:
                    if b[x] * side < 0:
                        out.add((s, x))
                    break
                x += d
    return out


def _rays(pos, sq, side):
    """For the slider on sq: [(front, back)] pairs of enemy pieces on one line."""
    b, out = pos.board, []
    for d in SLIDE_DIRS[abs(b[sq])]:
        x, front = sq + d, None
        while not x & 0x88:
            if b[x]:
                if front is None:
                    if b[x] * side > 0:
                        break
                    front = x
                else:
                    if b[x] * side < 0:
                        out.append((front, x))
                    break
            x += d
    return out


def _mate_pattern(after, to, side, ply, captured):
    enemy = -side
    ek = after.kings[enemy]
    piece = abs(after.board[to])
    early = ply == 2 * after.fullmove - (1 if after.side == -1 else 2)  # history starts at move 1
    if early and ply <= 4 and piece == QUEEN:
        return " That's [[fools_mate|Fool's Mate]], the fastest checkmate possible in chess."
    if (early and piece == QUEEN and captured == PAWN and ply <= 11 and
            to == parse_sq('f7' if side == WHITE else 'f2')):
        return (" That's the famous [[scholars_mate|Scholar's Mate]]: the queen, backed up "
                "by the bishop, strikes the weak f-pawn next to the king.")
    checkers = after.attackers(ek, side)
    if len(checkers) == 1:
        c = checkers[0]
        ct = abs(after.board[c])
        if ct == KNIGHT and all((ek + d) & 0x88 or after.board[ek + d] * enemy > 0
                                for d in KING_STEPS):
            return (" It's a [[smothered_mate|smothered mate]]: the king is boxed in "
                    "by its own pieces and the knight jumps over them.")
        home = 0 if enemy == WHITE else 7
        if ct in (ROOK, QUEEN) and (ek >> 4) == home and (c >> 4) == home:
            return (" It's a [[back_rank_mate|back-rank mate]]: the king is trapped "
                    "on its back rank with no escape square.")
    return ''


def _verdict(cp):
    if cp >= 300:
        return 'clearly better for me'
    if cp >= 100:
        return 'better for me'
    if cp >= 35:
        return 'slightly better for me'
    if cp > -35:
        return 'about equal'
    if cp > -100:
        return 'slightly better for you'
    if cp > -300:
        return 'better for you'
    return 'clearly better for you'


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------
def explain_move(pos, move, history, actor, info=None, prev_capture=None):
    """Explain `move` played in `pos` (the position before the move).

    history: UCI moves played before this one.
    actor:   'ai' (first person) or 'user' (second person).
    info:    for AI moves, the engine result: score, depth, pv (SAN list), book.
    prev_capture: square of the previous move if it was a capture (to spot recaptures).
    Returns (segments, san).
    """
    ai = actor == 'ai'
    W = _Voice(ai)
    side, enemy = pos.side, -pos.side
    frm, to, promo = move
    b = pos.board
    t = abs(b[frm])
    is_ep = t == PAWN and to == pos.ep
    capsq = to - 16 * side if is_ep else to
    captured = abs(b[capsq])
    castle = t == KING and abs(to - frm) == 2
    san = pos.san(move)
    seq = list(history) + [move_uci(move)]
    ply = len(seq)

    after = pos.copy()
    after.make(move)
    nt = abs(after.board[to])                  # piece type after the move (promotion!)
    legal_after = after.legal_moves()
    checkers = after.attackers(after.kings[enemy], side)
    mate = bool(checkers) and not legal_after
    stalemate = not checkers and not legal_after
    safe = not after.is_hanging(to)
    theory = in_theory(seq)
    lines = []

    # ---- what the move does --------------------------------------------------
    if pos.in_check():
        lines.append("I'm in check, so I have to deal with that first." if ai
                     else "You get out of check.")

    if castle:
        wing = 'kingside' if to > frm else 'queenside'
        lines.append(f"{W.Subj} castle {wing}. [[castling|Castling]] tucks {W.poss} king into "
                     f"safety and brings {W.poss} rook toward the center.")
    elif captured and prev_capture == capsq and not is_ep:
        lines.append(f"{W.Subj} recapture on {sq_name(to)}, taking {W.opp_poss} {_nm(captured)} "
                     f"with {W.poss} {_nm(t)}.")
    elif captured:
        if is_ep:
            lines.append(f"{W.Subj} capture {W.opp_poss} pawn [[en_passant|en passant]], a special "
                         f"pawn capture that's only allowed right after a pawn jumps two squares "
                         f"and lands beside an enemy pawn.")
        else:
            lines.append(f"{W.Subj} capture {W.opp_poss} {_nm(captured)} on {sq_name(capsq)} "
                         f"with {W.poss} {_nm(t)}.")
        recapture = after.attackers(to, enemy)
        cv, mv = PIECE_VALUE[captured], PIECE_VALUE[t]
        if not recapture:
            lines.append(f"{W.Opp_poss} {_nm(captured)} wasn't protected, so this wins material "
                         f"for free. It was a [[hanging_piece|hanging piece]].")
        elif t != KING and abs(cv - mv) <= 30:
            lines.append(f"It's an even [[exchange|trade]], since {W.opp_subj} can recapture "
                         f"on {sq_name(to)}.")
        elif t != KING and cv > mv + 30:
            lines.append(f"Even if {W.opp_subj} recapture, {W.subj} come out ahead: a "
                         f"{_nm(captured)} is worth more than a {_nm(t)}.")
    elif t in (KNIGHT, BISHOP) and frm in HOME[side][t] and not (
            t == BISHOP and to in FIANCHETTO[side]):
        lines.append(f"{W.Subj} develop {W.poss} {_nm(t)} to {sq_name(to)}. "
                     f"[[development|Developing]] pieces quickly is a key opening principle.")
    elif t == BISHOP and to in FIANCHETTO[side] and after.board[FIANCHETTO[side][to]] == PAWN * side:
        lines.append(f"{W.Subj} [[fianchetto]] {W.poss} bishop on {sq_name(to)}, aiming it down "
                     f"the long diagonal.")
    elif t == PAWN and to in CENTER:
        lines.append(f"{W.Subj} push {W.poss} pawn to {sq_name(to)} to fight for "
                     f"[[center|control of the center]].")
    elif pos.is_hanging(frm) and safe and t != KING and not checkers:
        lines.append(f"{W.Poss} {_nm(t)} on {sq_name(frm)} was under attack, so {W.subj} move it "
                     f"to safety on {sq_name(to)}.")
    elif t == PAWN:
        if not promo:
            lines.append(f"{W.Subj} push {W.poss} pawn to {sq_name(to)}.")
    else:
        lines.append(f"{W.Subj} move {W.poss} {_nm(t)} from {sq_name(frm)} to {sq_name(to)}.")

    if promo == QUEEN:
        lines.append(f"{W.Subj} promote {W.poss} pawn to a queen on {sq_name(to)}. "
                     f"That's [[promotion|pawn promotion]].")
    elif promo:
        lines.append(f"{W.Subj} promote {W.poss} pawn to a {_nm(promo)} instead of a queen, "
                     f"which is called an [[underpromotion]].")

    # ---- checks and mates ----------------------------------------------------
    if mate:
        lines.append('[[checkmate|Checkmate]]!' + _mate_pattern(after, to, side, ply, captured))
    elif checkers:
        rook_to = (frm + 1 if to > frm else frm - 1) if castle else -1
        disc = [c for c in checkers if c != to and c != rook_to]
        if len(checkers) >= 2:
            lines.append(f"[[double_check|Double check]]! Two pieces attack {W.opp_poss} king at "
                         f"once, so the king itself has to move.")
        elif disc:
            s = disc[0]
            lines.append(f"[[discovered_check|Discovered check]]: moving the {_nm(t)} uncovers "
                         f"{W.poss} {_nm(abs(after.board[s]))} on {sq_name(s)}, which now attacks "
                         f"{W.opp_poss} king.")
        else:
            lines.append(f"This puts {W.opp_poss} king in [[check]].")
    elif stalemate:
        lines.append(f"That leaves {W.opp_obj} with no legal moves while not in check. That's "
                     f"[[stalemate]], so the game is a draw.")

    # ---- opening -------------------------------------------------------------
    name = opening_at(seq) if ply <= 14 else None
    if ai and info and info.get('book'):
        if name:
            lines.append(f"This is the [[op:{name}]]. I'm playing it from my opening book.")
        else:
            fam = opening_family(seq)
            lines.append(f"It's a standard move in the [[op:{fam}]], straight from my opening book."
                         if fam else "It's a standard opening move from my book.")
    elif name:
        lines.append(f"This is the [[op:{name}]]." if ai else f"You've entered the [[op:{name}]].")

    # ---- tactics -------------------------------------------------------------
    tactic = False
    if not mate and not stalemate:
        if safe:
            targets = []
            for s in after.attacks_from(to):
                q = after.board[s]
                if q * side < 0:
                    qt = abs(q)
                    if qt == KING or _val(qt) > _val(nt) or (
                            qt != PAWN and not after.attackers(s, enemy)):
                        targets.append(s)
            if len(targets) >= 2:
                kinds = [abs(after.board[s]) for s in targets]
                key = 'royal_fork' if KING in kinds and QUEEN in kinds else 'fork'
                names = _join([f"{_nm(abs(after.board[s]))} on {sq_name(s)}" for s in targets])
                lines.append(f"It's a [[{key}]]: {W.poss} {_nm(nt)} attacks {W.opp_poss} {names} "
                             f"at the same time.")
                tactic = True

        if not tactic and safe and nt in (BISHOP, ROOK, QUEEN):
            for front, back in _rays(after, to, side):
                ft, bt = abs(after.board[front]), abs(after.board[back])
                if (ft != KING and _val(bt) > _val(ft) and bt in (ROOK, QUEEN, KING) and
                        (bt == KING or _val(bt) > _val(nt))):
                    if bt == KING:
                        lines.append(f"{W.Poss} {_nm(nt)} [[pin|pins]] {W.opp_poss} {_nm(ft)} on "
                                     f"{sq_name(front)} to the king. It's an [[absolute_pin|absolute "
                                     f"pin]], so that {_nm(ft)} can't legally move.")
                    else:
                        lines.append(f"{W.Poss} {_nm(nt)} [[pin|pins]] {W.opp_poss} {_nm(ft)} on "
                                     f"{sq_name(front)} to the {_nm(bt)} behind it on {sq_name(back)}.")
                    tactic = True
                    break
                if ft in (KING, QUEEN, ROOK) and _val(ft) > _val(bt) and bt != PAWN:
                    lines.append(f"It's a [[skewer]]: {W.opp_poss} {_nm(ft)} on {sq_name(front)} is "
                                 f"attacked, and when it moves, the {_nm(bt)} behind it on "
                                 f"{sq_name(back)} is exposed.")
                    tactic = True
                    break

        if not tactic and not checkers:
            skip_b, skip_a = {frm}, {to}
            if castle:
                skip_b.add(frm + 3 if to > frm else frm - 4)
                skip_a.add(frm + 1 if to > frm else frm - 1)
            new = _slider_targets(after, side, skip_a) - _slider_targets(pos, side, skip_b)
            for s, x in sorted(new):
                xt, st = abs(after.board[x]), abs(after.board[s])
                if xt not in (KING, PAWN) and (_val(xt) >= _val(st) or not after.attackers(x, enemy)):
                    lines.append(f"Moving the {_nm(t)} opens a [[discovered_attack|discovered "
                                 f"attack]]: {W.poss} {_nm(st)} on {sq_name(s)} now hits "
                                 f"{W.opp_poss} {_nm(xt)} on {sq_name(x)}.")
                    tactic = True
                    break

        if not tactic and safe and not checkers:
            for s in after.attacks_from(to):
                q = after.board[s]
                if q * side < 0:
                    qt = abs(q)
                    if qt not in (KING, PAWN) and (_val(qt) > _val(nt) or not after.attackers(s, enemy)):
                        lines.append(f"{W.Subj} now attack {W.opp_poss} {_nm(qt)} on {sq_name(s)}.")
                        break

        # pieces left en prise
        if not safe and nt not in (KING, PAWN) and not theory and not (
                captured and PIECE_VALUE[captured] + 30 >= PIECE_VALUE[nt]):
            if ai:
                sc = info.get('score') if info else None
                if sc is not None and sc > -150:
                    lines.append(f"This is a [[sacrifice]]: my {_nm(nt)} on {sq_name(to)} can be "
                                 f"taken, but my search says the follow-up is worth it.")
            else:
                lines.append(f"Careful: your {_nm(nt)} on {sq_name(to)} can now be captured. "
                             f"Watch out for a [[hanging_piece|hanging piece]].")

        if t == PAWN and not promo and _is_passed(after, to, side):
            rel = (to >> 4) if side == WHITE else 7 - (to >> 4)
            if rel >= 4:
                lines.append(f"{W.Poss} pawn on {sq_name(to)} is a [[passed_pawn|passed pawn]]: "
                             f"no enemy pawn can stop it on its way to promotion.")

    # ---- engine assessment (AI only) -----------------------------------------
    if ai and info and not info.get('book') and not mate and not stalemate:
        sc, depth = info.get('score', 0), info.get('depth', 0)
        if abs(sc) >= MATE_BOUND:
            n = (MATE - abs(sc) + 1) // 2
            if sc > 0:
                lines.append(f"I've found a [[forced_mate|forced checkmate]] in {n}. Watch out!")
            else:
                lines.append(f"My search sees a [[forced_mate|forced checkmate]] for you in {n}, "
                             f"so I'm making it as hard as I can.")
        else:
            lines.append(f"Looking {depth} half-move{'s' if depth != 1 else ''} ahead, I rate "
                         f"the position as {_verdict(sc)} ({sc / 100:+.1f}).")
        pv = info.get('pv') or []
        if len(pv) >= 2:
            lines.append(f"I expect you might reply {pv[1]}.")

    return to_segments(' '.join(lines)), san


def game_over_note(reason, winner, user_side):
    if reason == 'checkmate':
        text = ('[[checkmate|Checkmate]]. You win, nicely done!' if winner == user_side else
                '[[checkmate|Checkmate]]. I win this time. Start a new game and try again!')
    elif reason == 'stalemate':
        text = 'The game is a draw by [[stalemate]].'
    elif reason == 'insufficient material':
        text = ("It's a draw: neither side has enough pieces left to checkmate "
                "([[insufficient]]).")
    elif reason == 'fifty-move rule':
        text = "It's a draw by the [[fifty_move|fifty-move rule]]."
    else:
        text = "It's a draw by [[threefold|threefold repetition]]."
    return to_segments(text)

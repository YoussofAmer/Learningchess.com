"""
engine.py - a small chess engine in pure Python (standard library only).

It never touches the network. It provides:
  * Position - board state, legal moves, make/unmake, SAN, FEN and
    game-over detection (mate, stalemate, 50-move rule, repetition,
    insufficient material).
  * Searcher - alpha-beta search with iterative deepening, a transposition
    table, quiescence search, null-move pruning, killer/history move
    ordering and late-move reductions.

Board layout is "0x88": square = rank * 16 + file, so a1 = 0, h1 = 7,
a8 = 112, h8 = 119. A square is off the board when (square & 0x88) != 0.
Pieces are ints: +1..+6 for White, -1..-6 for Black
(pawn, knight, bishop, rook, queen, king); empty squares are 0.
A move is a tuple (from_square, to_square, promotion_piece_type or 0).
"""

import random
import time
from operator import itemgetter

WHITE, BLACK = 1, -1
PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 1, 2, 3, 4, 5, 6

PIECE_VALUE = (0, 100, 320, 330, 500, 900, 20000)
PIECE_NAME = ('', 'pawn', 'knight', 'bishop', 'rook', 'queen', 'king')
PIECE_LETTER = ' PNBRQK'

KNIGHT_STEPS = (33, 31, 18, 14, -14, -18, -31, -33)
KING_STEPS = (1, -1, 16, -16, 15, 17, -15, -17)
BISHOP_DIRS = (15, 17, -15, -17)
ROOK_DIRS = (1, -1, 16, -16)
SLIDE_DIRS = {BISHOP: BISHOP_DIRS, ROOK: ROOK_DIRS, QUEEN: BISHOP_DIRS + ROOK_DIRS}

SQUARES = tuple(r * 16 + f for r in range(8) for f in range(8))
START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

WK, WQ, BK, BQ = 1, 2, 4, 8
CASTLE_MASK = [15] * 128
for _sq, _rights in ((4, WK | WQ), (7, WK), (0, WQ), (116, BK | BQ), (119, BK), (112, BQ)):
    CASTLE_MASK[_sq] = 15 & ~_rights


def sq_name(sq):
    return 'abcdefgh'[sq & 7] + str((sq >> 4) + 1)


def parse_sq(name):
    if len(name) != 2 or name[0] not in 'abcdefgh' or name[1] not in '12345678':
        raise ValueError('bad square: %r' % (name,))
    return (int(name[1]) - 1) * 16 + 'abcdefgh'.index(name[0])


def move_uci(move):
    frm, to, promo = move
    return sq_name(frm) + sq_name(to) + ('nbrq'[promo - KNIGHT] if promo else '')


def parse_uci(text, legal):
    """Return the legal move matching a UCI string such as 'e2e4' or 'e7e8q', else None."""
    for m in legal:
        if move_uci(m) == text:
            return m
    return None


# --------------------------------------------------------------------------
# Zobrist hashing (for the transposition table and repetition detection)
# --------------------------------------------------------------------------
_rng = random.Random(20261213)
Z_PIECE = [[_rng.getrandbits(64) for _ in range(128)] for _ in range(13)]
Z_SIDE = _rng.getrandbits(64)
Z_CASTLE = [_rng.getrandbits(64) for _ in range(16)]
Z_EP = [_rng.getrandbits(64) for _ in range(128)]

# --------------------------------------------------------------------------
# Evaluation tables (classic "simplified evaluation function" values).
# Written from White's point of view with rank 8 on the first line.
# --------------------------------------------------------------------------
_MG = {
    PAWN: """
      0   0   0   0   0   0   0   0
     50  50  50  50  50  50  50  50
     10  10  20  30  30  20  10  10
      5   5  10  25  25  10   5   5
      0   0   0  20  20   0   0   0
      5  -5 -10   0   0 -10  -5   5
      5  10  10 -20 -20  10  10   5
      0   0   0   0   0   0   0   0""",
    KNIGHT: """
    -50 -40 -30 -30 -30 -30 -40 -50
    -40 -20   0   0   0   0 -20 -40
    -30   0  10  15  15  10   0 -30
    -30   5  15  20  20  15   5 -30
    -30   0  15  20  20  15   0 -30
    -30   5  10  15  15  10   5 -30
    -40 -20   0   5   5   0 -20 -40
    -50 -40 -30 -30 -30 -30 -40 -50""",
    BISHOP: """
    -20 -10 -10 -10 -10 -10 -10 -20
    -10   0   0   0   0   0   0 -10
    -10   0   5  10  10   5   0 -10
    -10   5   5  10  10   5   5 -10
    -10   0  10  10  10  10   0 -10
    -10  10  10  10  10  10  10 -10
    -10   5   0   0   0   0   5 -10
    -20 -10 -10 -10 -10 -10 -10 -20""",
    ROOK: """
      0   0   0   0   0   0   0   0
      5  10  10  10  10  10  10   5
     -5   0   0   0   0   0   0  -5
     -5   0   0   0   0   0   0  -5
     -5   0   0   0   0   0   0  -5
     -5   0   0   0   0   0   0  -5
     -5   0   0   0   0   0   0  -5
      0   0   0   5   5   0   0   0""",
    QUEEN: """
    -20 -10 -10  -5  -5 -10 -10 -20
    -10   0   0   0   0   0   0 -10
    -10   0   5   5   5   5   0 -10
     -5   0   5   5   5   5   0  -5
      0   0   5   5   5   5   0  -5
    -10   5   5   5   5   5   0 -10
    -10   0   5   0   0   0   0 -10
    -20 -10 -10  -5  -5 -10 -10 -20""",
    KING: """
    -30 -40 -40 -50 -50 -40 -40 -30
    -30 -40 -40 -50 -50 -40 -40 -30
    -30 -40 -40 -50 -50 -40 -40 -30
    -30 -40 -40 -50 -50 -40 -40 -30
    -20 -30 -30 -40 -40 -30 -30 -20
    -10 -20 -20 -20 -20 -20 -20 -10
     20  20   0   0   0   0  20  20
     20  30  10   0   0  10  30  20""",
}
_KING_EG = """
    -50 -40 -30 -20 -20 -30 -40 -50
    -30 -20 -10   0   0 -10 -20 -30
    -30 -10  20  30  30  20 -10 -30
    -30 -10  30  40  40  30 -10 -30
    -30 -10  30  40  40  30 -10 -30
    -30 -10  20  30  30  20 -10 -30
    -30 -30   0   0   0   0 -30 -30
    -50 -30 -30 -30 -30 -30 -30 -50"""

EVAL_VALUE = (0, 100, 320, 330, 500, 900, 0)
FULL_NPM = 2 * (2 * 320 + 2 * 330 + 2 * 500 + 900)  # non-pawn material at the start


def _table(text):
    vals = [int(x) for x in text.split()]
    assert len(vals) == 64
    return vals


PST = [[0] * 128 for _ in range(13)]      # PST[piece + 6][square], signed, White's view
KEG_W = [0] * 128                          # endgame-minus-middlegame king bonus (White)
KEG_B = [0] * 128                          # same for Black, from Black's view
_keg = _table(_KING_EG)
for _t, _txt in _MG.items():
    _tbl = _table(_txt)
    for _s in SQUARES:
        _f, _r = _s & 7, _s >> 4
        PST[6 + _t][_s] = EVAL_VALUE[_t] + _tbl[(7 - _r) * 8 + _f]
        PST[6 - _t][_s] = -(EVAL_VALUE[_t] + _tbl[_r * 8 + _f])
        if _t == KING:
            KEG_W[_s] = _keg[(7 - _r) * 8 + _f] - _tbl[(7 - _r) * 8 + _f]
            KEG_B[_s] = _keg[_r * 8 + _f] - _tbl[_r * 8 + _f]


# --------------------------------------------------------------------------
# Position
# --------------------------------------------------------------------------
class Position:
    __slots__ = ('board', 'side', 'castling', 'ep', 'halfmove', 'fullmove',
                 'kings', 'npm', 'hash', 'score', 'history')

    def __init__(self, fen=START_FEN):
        self.set_fen(fen)

    # ---- setup / copy -----------------------------------------------------
    def set_fen(self, fen):
        parts = fen.split()
        rows = parts[0].split('/') if parts else []
        if len(parts) < 4 or len(rows) != 8:
            raise ValueError('bad FEN: %r' % (fen,))
        board = [0] * 128
        for i, row in enumerate(rows):
            r, f = 7 - i, 0
            for ch in row:
                if ch.isdigit():
                    f += int(ch)
                else:
                    t = 'pnbrqk'.index(ch.lower()) + 1
                    board[r * 16 + f] = t if ch.isupper() else -t
                    f += 1
        self.board = board
        self.side = WHITE if parts[1] == 'w' else BLACK
        self.castling = 0
        for ch in parts[2]:
            self.castling |= {'K': WK, 'Q': WQ, 'k': BK, 'q': BQ}.get(ch, 0)
        self.ep = parse_sq(parts[3]) if parts[3] != '-' else -1
        self.halfmove = int(parts[4]) if len(parts) > 4 else 0
        self.fullmove = int(parts[5]) if len(parts) > 5 else 1
        self.kings = {WHITE: board.index(KING), BLACK: board.index(-KING)}
        self.history = []
        self._recompute()

    def _recompute(self):
        h = 0 if self.side == WHITE else Z_SIDE
        score = 0
        npm = {WHITE: 0, BLACK: 0}
        for sq in SQUARES:
            p = self.board[sq]
            if p:
                h ^= Z_PIECE[p + 6][sq]
                score += PST[p + 6][sq]
                t = abs(p)
                if KNIGHT <= t <= QUEEN:
                    npm[WHITE if p > 0 else BLACK] += PIECE_VALUE[t]
        h ^= Z_CASTLE[self.castling]
        if self.ep >= 0:
            h ^= Z_EP[self.ep]
        self.hash, self.score, self.npm = h, score, npm

    def copy(self):
        p = Position.__new__(Position)
        p.board = self.board[:]
        p.side, p.castling, p.ep = self.side, self.castling, self.ep
        p.halfmove, p.fullmove = self.halfmove, self.fullmove
        p.kings = dict(self.kings)
        p.npm = dict(self.npm)
        p.hash, p.score = self.hash, self.score
        p.history = self.history[:]
        return p

    # ---- attacks ----------------------------------------------------------
    def attacked(self, sq, by):
        """True if side `by` attacks square `sq`."""
        b = self.board
        if by == WHITE:
            s = sq - 15
            if not s & 0x88 and b[s] == PAWN:
                return True
            s = sq - 17
            if not s & 0x88 and b[s] == PAWN:
                return True
        else:
            s = sq + 15
            if not s & 0x88 and b[s] == -PAWN:
                return True
            s = sq + 17
            if not s & 0x88 and b[s] == -PAWN:
                return True
        piece = KNIGHT * by
        for d in KNIGHT_STEPS:
            s = sq + d
            if not s & 0x88 and b[s] == piece:
                return True
        piece = KING * by
        for d in KING_STEPS:
            s = sq + d
            if not s & 0x88 and b[s] == piece:
                return True
        bishop, rook, queen = BISHOP * by, ROOK * by, QUEEN * by
        for d in BISHOP_DIRS:
            s = sq + d
            while not s & 0x88:
                p = b[s]
                if p:
                    if p == bishop or p == queen:
                        return True
                    break
                s += d
        for d in ROOK_DIRS:
            s = sq + d
            while not s & 0x88:
                p = b[s]
                if p:
                    if p == rook or p == queen:
                        return True
                    break
                s += d
        return False

    def attackers(self, sq, by):
        """List of squares holding pieces of side `by` that attack `sq`."""
        b = self.board
        res = []
        pawn = PAWN * by
        for d in ((-15, -17) if by == WHITE else (15, 17)):
            s = sq + d
            if not s & 0x88 and b[s] == pawn:
                res.append(s)
        for steps, piece in ((KNIGHT_STEPS, KNIGHT * by), (KING_STEPS, KING * by)):
            for d in steps:
                s = sq + d
                if not s & 0x88 and b[s] == piece:
                    res.append(s)
        for dirs, kinds in ((BISHOP_DIRS, (BISHOP * by, QUEEN * by)),
                            (ROOK_DIRS, (ROOK * by, QUEEN * by))):
            for d in dirs:
                s = sq + d
                while not s & 0x88:
                    p = b[s]
                    if p:
                        if p in kinds:
                            res.append(s)
                        break
                    s += d
        return res

    def attacks_from(self, sq):
        """Squares attacked by the piece standing on `sq`."""
        b = self.board
        p = b[sq]
        t = abs(p)
        res = []
        if t == PAWN:
            for d in ((15, 17) if p > 0 else (-15, -17)):
                s = sq + d
                if not s & 0x88:
                    res.append(s)
        elif t == KNIGHT or t == KING:
            for d in (KNIGHT_STEPS if t == KNIGHT else KING_STEPS):
                s = sq + d
                if not s & 0x88:
                    res.append(s)
        elif t:
            for d in SLIDE_DIRS[t]:
                s = sq + d
                while not s & 0x88:
                    res.append(s)
                    if b[s]:
                        break
                    s += d
        return res

    def is_hanging(self, sq):
        """True if the piece on `sq` can be won: attacked and undefended,
        or attacked by something cheaper than itself."""
        p = self.board[sq]
        if not p:
            return False
        side = WHITE if p > 0 else BLACK
        atk = self.attackers(sq, -side)
        if not atk:
            return False
        if not self.attackers(sq, side):
            return True
        return min(PIECE_VALUE[abs(self.board[a])] for a in atk) < PIECE_VALUE[abs(p)]

    def in_check(self):
        return self.attacked(self.kings[self.side], -self.side)

    # ---- move generation --------------------------------------------------
    def gen_moves(self, captures_only=False):
        """Pseudo-legal moves (may leave own king in check)."""
        b = self.board
        side = self.side
        ep = self.ep
        moves = []
        add = moves.append
        promo_rank = 7 if side == WHITE else 0
        start_rank = 1 if side == WHITE else 6
        fwd = 16 * side
        promos = (QUEEN,) if captures_only else (QUEEN, ROOK, BISHOP, KNIGHT)
        for sq in SQUARES:
            p = b[sq]
            if p * side <= 0:
                continue
            t = p if p > 0 else -p
            if t == PAWN:
                to = sq + fwd
                last = (to >> 4) == promo_rank
                for c in (to - 1, to + 1):
                    if c & 0x88:
                        continue
                    if b[c] * side < 0:
                        if last:
                            for pr in promos:
                                add((sq, c, pr))
                        else:
                            add((sq, c, 0))
                    elif c == ep:
                        add((sq, c, 0))
                if not b[to]:
                    if last:
                        for pr in promos:
                            add((sq, to, pr))
                    elif not captures_only:
                        add((sq, to, 0))
                        if (sq >> 4) == start_rank and not b[to + fwd]:
                            add((sq, to + fwd, 0))
            elif t == KNIGHT or t == KING:
                for d in (KNIGHT_STEPS if t == KNIGHT else KING_STEPS):
                    to = sq + d
                    if to & 0x88:
                        continue
                    q = b[to]
                    if q * side > 0 or (captures_only and not q):
                        continue
                    add((sq, to, 0))
            else:
                for d in SLIDE_DIRS[t]:
                    to = sq + d
                    while not to & 0x88:
                        q = b[to]
                        if q:
                            if q * side < 0:
                                add((sq, to, 0))
                            break
                        if not captures_only:
                            add((sq, to, 0))
                        to += d
        if not captures_only and self.castling:
            c = self.castling
            if side == WHITE:
                if b[4] == KING:
                    if (c & WK and not b[5] and not b[6] and b[7] == ROOK and
                            not self.attacked(4, BLACK) and not self.attacked(5, BLACK) and
                            not self.attacked(6, BLACK)):
                        add((4, 6, 0))
                    if (c & WQ and not b[1] and not b[2] and not b[3] and b[0] == ROOK and
                            not self.attacked(4, BLACK) and not self.attacked(3, BLACK) and
                            not self.attacked(2, BLACK)):
                        add((4, 2, 0))
            else:
                if b[116] == -KING:
                    if (c & BK and not b[117] and not b[118] and b[119] == -ROOK and
                            not self.attacked(116, WHITE) and not self.attacked(117, WHITE) and
                            not self.attacked(118, WHITE)):
                        add((116, 118, 0))
                    if (c & BQ and not b[113] and not b[114] and not b[115] and b[112] == -ROOK and
                            not self.attacked(116, WHITE) and not self.attacked(115, WHITE) and
                            not self.attacked(114, WHITE)):
                        add((116, 114, 0))
        return moves

    def legal_moves(self):
        side = self.side
        res = []
        for m in self.gen_moves():
            u = self.make(m)
            if not self.attacked(self.kings[side], -side):
                res.append(m)
            self.unmake(u)
        return res

    # ---- make / unmake ----------------------------------------------------
    def make(self, move):
        frm, to, promo = move
        b = self.board
        side = self.side
        p = b[frm]
        t = p if p > 0 else -p
        cap = b[to]
        capsq = to
        old = (self.castling, self.ep, self.halfmove, self.hash, self.score,
               self.npm[WHITE], self.npm[BLACK], self.fullmove)
        self.history.append(self.hash)
        h = self.hash ^ Z_SIDE ^ Z_CASTLE[self.castling]
        if self.ep >= 0:
            h ^= Z_EP[self.ep]
        h ^= Z_PIECE[p + 6][frm]
        s = self.score - PST[p + 6][frm]
        b[frm] = 0
        if t == PAWN and to == self.ep:          # en passant
            capsq = to - 16 * side
            cap = b[capsq]
            b[capsq] = 0
        if cap:
            h ^= Z_PIECE[cap + 6][capsq]
            s -= PST[cap + 6][capsq]
            ct = -cap if cap < 0 else cap
            if ct != PAWN:
                self.npm[-side] -= PIECE_VALUE[ct]
        if promo:
            p2 = promo * side
            self.npm[side] += PIECE_VALUE[promo]
        else:
            p2 = p
        b[to] = p2
        h ^= Z_PIECE[p2 + 6][to]
        s += PST[p2 + 6][to]
        if t == KING:
            self.kings[side] = to
            if to - frm == 2 or frm - to == 2:   # castling: move the rook too
                rf, rt = (frm + 3, frm + 1) if to > frm else (frm - 4, frm - 1)
                r = b[rf]
                b[rf] = 0
                b[rt] = r
                h ^= Z_PIECE[r + 6][rf] ^ Z_PIECE[r + 6][rt]
                s += PST[r + 6][rt] - PST[r + 6][rf]
        self.castling &= CASTLE_MASK[frm] & CASTLE_MASK[to]
        h ^= Z_CASTLE[self.castling]
        self.ep = -1
        if t == PAWN and (to - frm == 32 or frm - to == 32):
            # only record an en-passant square if an enemy pawn could use it
            enemy_pawn = -side * PAWN
            if ((not (to + 1) & 0x88 and b[to + 1] == enemy_pawn) or
                    (not (to - 1) & 0x88 and b[to - 1] == enemy_pawn)):
                self.ep = (frm + to) >> 1
                h ^= Z_EP[self.ep]
        self.halfmove = 0 if (t == PAWN or cap) else self.halfmove + 1
        if side == BLACK:
            self.fullmove += 1
        self.side = -side
        self.hash = h
        self.score = s
        return (move, p, cap, capsq) + old

    def unmake(self, undo):
        (move, p, cap, capsq, self.castling, self.ep, self.halfmove, self.hash,
         self.score, npm_w, npm_b, self.fullmove) = undo
        frm, to, _ = move
        b = self.board
        self.npm[WHITE] = npm_w
        self.npm[BLACK] = npm_b
        self.side = side = -self.side
        b[to] = 0
        b[frm] = p
        if cap:
            b[capsq] = cap
        if p == KING * side:
            self.kings[side] = frm
            if to - frm == 2:
                b[frm + 3] = b[frm + 1]
                b[frm + 1] = 0
            elif frm - to == 2:
                b[frm - 4] = b[frm - 1]
                b[frm - 1] = 0
        self.history.pop()

    def make_null(self):
        undo = (self.ep, self.hash)
        self.history.append(self.hash)
        h = self.hash ^ Z_SIDE
        if self.ep >= 0:
            h ^= Z_EP[self.ep]
        self.ep = -1
        self.hash = h
        self.side = -self.side
        return undo

    def unmake_null(self, undo):
        self.ep, self.hash = undo
        self.side = -self.side
        self.history.pop()

    # ---- notation ---------------------------------------------------------
    def san(self, move, legal=None):
        """Standard algebraic notation for a legal move in this position."""
        frm, to, promo = move
        b = self.board
        p = b[frm]
        t = abs(p)
        if t == KING and abs(to - frm) == 2:
            s = 'O-O' if to > frm else 'O-O-O'
        else:
            cap = bool(b[to]) or (t == PAWN and to == self.ep)
            if t == PAWN:
                s = (sq_name(frm)[0] + 'x' if cap else '') + sq_name(to)
                if promo:
                    s += '=' + PIECE_LETTER[promo]
            else:
                s = PIECE_LETTER[t]
                if legal is None:
                    legal = self.legal_moves()
                others = [o for o in legal if o[1] == to and o[0] != frm and b[o[0]] == p]
                if others:
                    if all((o[0] & 7) != (frm & 7) for o in others):
                        s += sq_name(frm)[0]
                    elif all((o[0] >> 4) != (frm >> 4) for o in others):
                        s += sq_name(frm)[1]
                    else:
                        s += sq_name(frm)
                if cap:
                    s += 'x'
                s += sq_name(to)
        u = self.make(move)
        if self.in_check():
            s += '#' if not self.legal_moves() else '+'
        self.unmake(u)
        return s

    def board_string(self):
        """64 chars, a8..h8 then a7..h7 ... a1..h1; '.' = empty."""
        out = []
        for r in range(7, -1, -1):
            for f in range(8):
                p = self.board[r * 16 + f]
                out.append('.' if not p else
                           PIECE_LETTER[p] if p > 0 else PIECE_LETTER[-p].lower())
        return ''.join(out)

    def fen(self):
        rows = []
        for r in range(7, -1, -1):
            row, empty = '', 0
            for f in range(8):
                p = self.board[r * 16 + f]
                if not p:
                    empty += 1
                    continue
                if empty:
                    row += str(empty)
                    empty = 0
                row += PIECE_LETTER[p] if p > 0 else PIECE_LETTER[-p].lower()
            rows.append(row + (str(empty) if empty else ''))
        castle = ''.join(c for bit, c in ((WK, 'K'), (WQ, 'Q'), (BK, 'k'), (BQ, 'q'))
                         if self.castling & bit) or '-'
        ep = sq_name(self.ep) if self.ep >= 0 else '-'
        return '%s %s %s %s %d %d' % ('/'.join(rows), 'w' if self.side == WHITE else 'b',
                                      castle, ep, self.halfmove, self.fullmove)

    # ---- game state -------------------------------------------------------
    def insufficient_material(self):
        minors = []
        for sq in SQUARES:
            t = abs(self.board[sq])
            if t in (PAWN, ROOK, QUEEN):
                return False
            if t in (KNIGHT, BISHOP):
                minors.append((t, sq))
        if len(minors) <= 1:
            return True
        if all(t == BISHOP for t, _ in minors):
            return len({((sq & 7) + (sq >> 4)) & 1 for _, sq in minors}) == 1
        return False

    def outcome(self, legal=None):
        """None while the game goes on, else (reason, winner) with winner 1/-1/0."""
        if legal is None:
            legal = self.legal_moves()
        if not legal:
            return ('checkmate', -self.side) if self.in_check() else ('stalemate', 0)
        if self.insufficient_material():
            return ('insufficient material', 0)
        if self.halfmove >= 100:
            return ('fifty-move rule', 0)
        if self.history.count(self.hash) >= 2:
            return ('threefold repetition', 0)
        return None

    # ---- evaluation -------------------------------------------------------
    def evaluate(self):
        """Static evaluation in centipawns from the side to move's view."""
        s = self.score
        total = self.npm[WHITE] + self.npm[BLACK]
        if total < FULL_NPM:
            wk, bk = self.kings[WHITE], self.kings[BLACK]
            s += (KEG_W[wk] - KEG_B[bk]) * (FULL_NPM - total) // FULL_NPM
            if total <= 1800 and (s > 300 or s < -300):
                # "mop-up": the winning side walks its king toward the enemy king
                dist = abs((wk & 7) - (bk & 7)) + abs((wk >> 4) - (bk >> 4))
                bonus = (14 - dist) * 6
                s += bonus if s > 0 else -bonus
        return s if self.side == WHITE else -s


# --------------------------------------------------------------------------
# Search
# --------------------------------------------------------------------------
MATE = 100000
MATE_BOUND = MATE - 1000
INF = 10 ** 9
EXACT, LOWER, UPPER = 0, 1, 2
HIST_MAX = (1 << 18) - 2


class _Timeout(Exception):
    pass


def _to_tt(score, ply):
    if score >= MATE_BOUND:
        return score + ply
    if score <= -MATE_BOUND:
        return score - ply
    return score


def _from_tt(score, ply):
    if score >= MATE_BOUND:
        return score - ply
    if score <= -MATE_BOUND:
        return score + ply
    return score


class Searcher:
    """Finds a move. Create one per search; it keeps no global state."""

    def __init__(self):
        self.tt = {}
        self.nodes = 0

    def search(self, position, max_depth=64, time_limit=1.0, noise=0):
        """Return dict(move, score, depth, pv, nodes) or None if no legal move.
        score is in centipawns from the side to move's view; mate scores are
        near +/-MATE. `noise` (centipawns) randomizes root choices (easy mode)."""
        pos = position.copy()          # searched on a copy: a timeout can't corrupt the caller
        self.pos = pos
        self.nodes = 0
        self.noise = noise
        self.start = time.time()
        legal = pos.legal_moves()
        if not legal:
            return None
        if len(legal) == 1:
            time_limit = min(time_limit, 0.2)
        self.deadline = self.start + time_limit
        self.killers = [[None, None] for _ in range(256)]
        self.hist = {}
        self.can_stop = False          # depth 1 always completes, so there is always a real score
        best_move, best_score, depth_done = legal[0], 0, 0
        for depth in range(1, max_depth + 1):
            self.root_best = None
            self.root_score = 0
            try:
                self._negamax(depth, -INF, INF, 0, False)
            except _Timeout:
                break
            if self.root_best is not None:
                best_move, best_score = self.root_best, self.root_score
            depth_done = depth
            self.can_stop = True
            if abs(best_score) >= MATE_BOUND:
                break
            if time.time() - self.start > time_limit * 0.45:
                break               # the next iteration would not finish in time
        return {'move': best_move, 'score': best_score, 'depth': depth_done,
                'pv': self._pv(position, best_move, max(depth_done, 1)), 'nodes': self.nodes}

    def _pv(self, root, first, depth):
        pos = root.copy()
        pv, seen, m = [], set(), first
        while m and len(pv) < depth and pos.hash not in seen:
            if m not in pos.legal_moves():
                break
            seen.add(pos.hash)
            pv.append(m)
            pos.make(m)
            entry = self.tt.get(pos.hash)
            m = entry[3] if entry else None
        return pv

    def _negamax(self, depth, alpha, beta, ply, allow_null):
        pos = self.pos
        self.nodes += 1
        if not self.nodes & 1023 and self.can_stop and time.time() > self.deadline:
            raise _Timeout
        if ply:
            hm = pos.halfmove
            if hm >= 100:
                return 0
            if hm >= 4 and pos.hash in pos.history[-hm:]:
                return 0                                    # repetition = draw
            if alpha < -MATE + ply:
                alpha = -MATE + ply
            if beta > MATE - ply - 1:
                beta = MATE - ply - 1
            if alpha >= beta:
                return alpha
        side = pos.side
        in_check = pos.attacked(pos.kings[side], -side)
        if in_check:
            depth += 1                                      # check extension
        if depth <= 0:
            return self._quiesce(alpha, beta, ply)

        key = pos.hash
        entry = self.tt.get(key)
        tt_move = None
        if entry is not None:
            e_depth, e_score, e_flag, tt_move = entry
            if ply and e_depth >= depth:
                e_score = _from_tt(e_score, ply)
                if (e_flag == EXACT or (e_flag == LOWER and e_score >= beta) or
                        (e_flag == UPPER and e_score <= alpha)):
                    return e_score

        if (allow_null and not in_check and depth >= 3 and pos.npm[side] and
                beta < MATE_BOUND and pos.evaluate() >= beta):
            u = pos.make_null()
            score = -self._negamax(depth - 3, -beta, -beta + 1, ply + 1, False)
            pos.unmake_null(u)
            if score >= beta:
                return beta

        b = pos.board
        killers = self.killers[ply]
        hist = self.hist
        scored = []
        for m in pos.gen_moves():
            if m == tt_move:
                sc = 1 << 30
            else:
                cap = b[m[1]]
                if cap:
                    sc = (1 << 20) + PIECE_VALUE[-cap if cap < 0 else cap] * 16 - abs(b[m[0]])
                elif m[2]:
                    sc = (1 << 19) + m[2]
                elif m == killers[0]:
                    sc = 1 << 18
                elif m == killers[1]:
                    sc = (1 << 18) - 1
                else:
                    sc = hist.get(m, 0)
            scored.append((sc, m))
        scored.sort(key=itemgetter(0), reverse=True)

        noise = self.noise if ply == 0 else 0
        best, best_move, legal, orig_alpha = -INF, None, 0, alpha
        for _, m in scored:
            u = pos.make(m)
            if pos.attacked(pos.kings[side], -side):
                pos.unmake(u)
                continue
            legal += 1
            if noise:                       # easy mode: full-window root, randomized pick
                score = -self._negamax(depth - 1, -INF, INF, ply + 1, True)
                pos.unmake(u)
                noisy = score if abs(score) >= MATE_BOUND else score + random.randint(-noise, noise)
                if noisy > best:
                    best, best_move = noisy, m
                    self.root_best, self.root_score = m, score
                continue
            quiet = not u[2] and not m[2]
            if legal == 1:
                score = -self._negamax(depth - 1, -beta, -alpha, ply + 1, True)
            else:
                r = 0
                if (quiet and depth >= 3 and legal > 4 and not in_check and
                        m != killers[0] and m != killers[1] and
                        not pos.attacked(pos.kings[-side], side)):
                    r = 1                                   # late-move reduction
                score = -self._negamax(depth - 1 - r, -alpha - 1, -alpha, ply + 1, True)
                if r and score > alpha:
                    score = -self._negamax(depth - 1, -alpha - 1, -alpha, ply + 1, True)
                if alpha < score < beta:
                    score = -self._negamax(depth - 1, -beta, -alpha, ply + 1, True)
            pos.unmake(u)
            if score > best:
                best, best_move = score, m
                if ply == 0:
                    self.root_best, self.root_score = m, score
            if score > alpha:
                alpha = score
                if alpha >= beta:
                    if quiet:
                        if m != killers[0]:
                            killers[1] = killers[0]
                            killers[0] = m
                        hist[m] = min(hist.get(m, 0) + depth * depth, HIST_MAX)
                    break
        if not legal:
            return -MATE + ply if in_check else 0
        flag = UPPER if best <= orig_alpha else (LOWER if best >= beta else EXACT)
        if len(self.tt) > 300000:
            self.tt.clear()
        self.tt[key] = (depth, _to_tt(best, ply), flag, best_move)
        return best

    def _quiesce(self, alpha, beta, ply):
        pos = self.pos
        self.nodes += 1
        if not self.nodes & 1023 and self.can_stop and time.time() > self.deadline:
            raise _Timeout
        stand = pos.evaluate()
        if stand >= beta:
            return stand
        if stand > alpha:
            alpha = stand
        if ply >= 64:
            return stand
        b = pos.board
        side = pos.side
        moves = pos.gen_moves(True)
        moves.sort(key=lambda m: PIECE_VALUE[abs(b[m[1]])] * 16 - abs(b[m[0]]) +
                   (800 if m[2] else 0), reverse=True)
        for m in moves:
            if not m[2] and stand + PIECE_VALUE[abs(b[m[1]])] + 200 < alpha:
                continue                                    # delta pruning
            u = pos.make(m)
            if pos.attacked(pos.kings[side], -side):
                pos.unmake(u)
                continue
            score = -self._quiesce(-beta, -alpha, ply + 1)
            pos.unmake(u)
            if score >= beta:
                return score
            if score > alpha:
                alpha = score
        return alpha

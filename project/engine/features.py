"""Extracao de caracteristicas posicionais (peoes, reis, material).

Todo termo e calculado como (brancas - pretas) e convertido para a visao do
jogador da vez ao final. O modelo aprende o peso de cada termo; o sinal e a
orientacao sao fixos e representam regras classicas de xadrez.
"""
from __future__ import annotations

import chess


class _BitboardProxy:
    """Adaptador para python-chess 2.x (SquareSet)."""

    def __init__(self, board):
        self._board = board

    @staticmethod
    def _bits(obj):
        if isinstance(obj, _BitboardProxy):
            return int(obj._board)
        return int(obj)

    def __contains__(self, sq):
        return bool(self._bits(self) & (1 << sq))

    def __and__(self, other):
        return _BitboardProxy(self._bits(self) & self._bits(other))

    def __int__(self):
        return int(self._board)



MATE = 100000.0

# ordem fixa das caracteristicas (o modelo salvo depende desta ordem)
F_PAWN_STRUCT = 0      # peoes sem dobrados em relacao ao total
F_PAWN_ISOLATED = 1    # penalidade de peao isolado
F_PAWN_DOUBLED = 2     # penalidade de peoes dobrados
F_PAWN_PASSED = 3      # bonus de peao passado
F_KING_SHIELD = 4      # bonus de seguranca do rei (escudo de peoes)
F_KING_CENTRAL = 5     # penalidade de rei no centro (meio jogo)
F_MOBILITY = 6         # diferenca de mobilidade de pecas
F_ROOK_OPEN = 7        # torre em coluna aberta/semiaberta
F_BISHOP_PAIR = 8      # par de bispos
F_CENTER = 9           # peoes no centro
F_MINOR_DEVELOPED = 10 # pecas menores desenvolvidas
F_PAWN_RANK = 11       # soma dos ranks dos peoes (avanco)
F_COUNT = 12

_RANK_IDX = {2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 7: 6}
def _bit_count(x) -> int:
    """Contagem de bits compativel com SquareSet ou int."""
    value = int(x)
    try:
        return value.bit_count()
    except AttributeError:
        return bin(value).count("1")


def _iter_bits(mask):
    """Itera casas (indices 0..63) presentes em um bitboard."""
    m = int(mask)
    while m:
        lsb = m & -m
        yield lsb.bit_length() - 1
        m ^= lsb


def _pawn_profile(board: chess.Board, white: bool):
    """(estruturados, isolados, dobrados, passados, avanco) do lado indicado.

    ``estruturados`` e a fracao de peoes sem dobrados (0..1) ponderada pelo
    numero de peoes (poucos peoes -> peso menor).
    """
    own = board.pawns & board.occupied_co[chess.WHITE if white else chess.BLACK]
    opp = board.pawns & board.occupied_co[chess.BLACK if white else chess.WHITE]
    files = [0] * 8
    pawns = []
    for sq in _iter_bits(own):
        f = chess.square_file(sq)
        r = chess.square_rank(sq)
        files[f] += 1
        pawns.append((sq, f, r))
    n = len(pawns)
    if not n:
        return 0.0, 0.0, 0.0, 0.0, 0.0
    opp_files = [0] * 8
    for osq in _iter_bits(opp):
        opp_files[chess.square_file(osq)] += 1

    isolated = 0
    doubled = 0
    passed = 0
    advanced = 0.0
    for _sq, f, r in pawns:
        if files[f] >= 2:
            doubled += 1
        if not ((f > 0 and files[f - 1]) or (f < 7 and files[f + 1])):
            isolated += 1
        # rel = rank relativo do ponto de vista do dono (1..6)
        rel = (r - 1) if white else (6 - r)
        is_passed = True
        for df in (-1, 0, 1):
            nf = f + df
            if 0 <= nf <= 7 and opp_files[nf]:
                # existe peao adversario na coluna nf. Ele esta a frente?
                # verifica se algum deles esta em rank relativo maior
                # (mais perto da ultima fileira do dono do peao).
                for osq in _iter_bits(opp):
                    if chess.square_file(osq) != nf:
                        continue
                    orr = chess.square_rank(osq)
                    orel = (orr - 1) if white else (6 - orr)
                    if orel > rel:
                        is_passed = False
                        break
            if not is_passed:
                break
        if is_passed:
            passed += 1
        advanced += ((7 - r) if white else r)
    structured = (n - doubled) / n * (0.5 if n == 1 else 1.0)
    return structured, float(isolated), float(doubled), float(passed), advanced


def _king_terms(board: chess.Board, white: bool):
    """(seguranca do rei, rei centralizado)."""
    ks = board.king(chess.WHITE if white else chess.BLACK)
    if ks is None:
        return 0.0, 0.0
    f = chess.square_file(ks)
    r = chess.square_rank(ks)
    home = 0 if white else 7
    central = 1.0 if (3 <= f <= 4 and abs(r - home) <= 1) else 0.0
    shield = 0.0
    own_pawns = board.pawns & board.occupied_co[chess.WHITE if white else chess.BLACK]
    for df in (-1, 0, 1):
        nf = f + df
        if not 0 <= nf <= 7:
            continue
        for dr in (1, 2):
            nr = r + dr if white else r - dr
            if 0 <= nr <= 7 and (own_pawns & chess.BB_SQUARES[chess.square(nf, nr)]):
                shield += 1.0
                break
    if f in (1, 2, 5, 6) and abs(r - home) <= 1:
        shield += 0.5
    return shield, central


def _mobility(board: chess.Board, white: bool) -> int:
    occ = board.occupied_co[chess.WHITE if white else chess.BLACK]
    total = 0
    for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        for sq in _iter_bits(board.pieces_mask(pt, chess.WHITE if white else chess.BLACK)):
            total += _bit_count(board.attacks_mask(sq) & ~occ)
    return total


def _center(board: chess.Board, white: bool) -> float:
    own = board.pawns & board.occupied_co[chess.WHITE if white else chess.BLACK]
    return sum(1.0 for sq in (chess.D4, chess.E4, chess.D5, chess.E5) if own & chess.BB_SQUARES[sq])


def _developed(board: chess.Board, white: bool) -> float:
    home = chess.BB_RANK_1 if white else chess.BB_RANK_8
    minors = (board.knights | board.bishops) & board.occupied_co[chess.WHITE if white else chess.BLACK]
    return float(_bit_count(minors & ~home))


def _rooks_open(board: chess.Board, white: bool) -> float:
    own = board.pawns & board.occupied_co[chess.WHITE if white else chess.BLACK]
    allp = board.pawns
    count = 0.0
    for sq in _iter_bits(board.pieces_mask(chess.ROOK, chess.WHITE if white else chess.BLACK)):
        mask = chess.BB_FILES[chess.square_file(sq)]
        if not (allp & mask):
            count += 1.0
        elif not (own & mask):
            count += 0.5
    return count


def _bishop_pair(board: chess.Board, white: bool) -> float:
    bishops = board.bishops & board.occupied_co[chess.WHITE if white else chess.BLACK]
    return 1.0 if _bit_count(bishops) >= 2 else 0.0


def side_terms(board: chess.Board, white: bool) -> list[float]:
    """Termos do lado indicado, normalizados e com sinal (positivo = bom)."""
    s, iso, dbl, passed, adv = _pawn_profile(board, white)
    ks, kc = _king_terms(board, white)
    return [
        s,
        -iso,
        -dbl,
        passed,
        ks,
        -kc,
        _mobility(board, white) / 10.0,
        _rooks_open(board, white),
        _bishop_pair(board, white),
        _center(board, white),
        _developed(board, white) / 4.0,
        adv / 8.0,
    ]


def position_features(board: chess.Board) -> list[float]:
    """Vetor de caracteristicas na visao do jogador da vez."""
    w = side_terms(board, True)
    b = side_terms(board, False)
    diff = [w[i] - b[i] for i in range(F_COUNT)]
    if not board.turn:
        diff = [-v for v in diff]
    return diff


def phase_factor(board: chess.Board) -> float:
    """1 no inicio (muitas pecas), 0 no final."""
    pieces = _bit_count(board.occupied_co[chess.WHITE] | board.occupied_co[chess.BLACK]) - _bit_count(board.pawns)
    return min(1.0, pieces / 20.0)








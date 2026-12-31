"""Verificador rapido de regras (perft) usando python-chess.

Serve para confirmar que o nosso uso de lances legais/estado do tabuleiro
esta coerente com as regras oficiais.
"""
from __future__ import annotations

import sys
import time

import chess


def perft(board: chess.Board, depth: int) -> int:
    if depth == 0:
        return 1
    if depth == 1:
        return board.legal_moves.count()
    total = 0
    for move in board.legal_moves:
        board.push(move)
        total += perft(board, depth - 1)
        board.pop()
    return total


def main() -> int:
    b = chess.Board()
    t = time.time()
    n = perft(b, 3)
    print(f"perft(3) inicial = {n} (esperado 8902) em {time.time() - t:.2f}s")
    return 0 if n == 8902 else 1


if __name__ == "__main__":
    sys.exit(main())

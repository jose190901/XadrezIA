"""Busca negamax com poda alfa-beta, ordenacao de lances e quiescencia.

O objetivo e ser rapido o suficiente para rodar em Python (profundidade 3-4
no jogo interativo) e melhorar com o tempo: a forca da busca cresce junto com
o nivel do modelo (profundidade extra e tempo maior).
"""
from __future__ import annotations

import contextlib
import time
from typing import Iterable, Optional

import chess

from .features import MATE
from .model import EvaluationModel

INF = 1_000_000
# valores para ordenacao de lances (MVV-LVA simplificado)
_CAPTURE_BONUS = 10_000


class SearchResult:
    __slots__ = ("move", "score", "depth", "nodes", "pv")

    def __init__(self) -> None:
        self.move: Optional[chess.Move] = None
        self.score = 0.0
        self.depth = 0
        self.nodes = 0
        self.pv: list[chess.Move] = []


class Searcher:
    def __init__(self, model: EvaluationModel, time_limit: float = 1.0, max_depth: int = 4):
        self.model = model
        self.time_limit = time_limit
        self.max_depth = max_depth
        self.nodes = 0
        self._deadline = 0.0
        self._aborted = False
        self.exact_scores: dict[chess.Board, float] = {}

    # ------------------------------------------------------------ utilitarios
    def _order(self, board: chess.Board, moves: Iterable[chess.Move]) -> list[chess.Move]:
        scored = []
        for m in moves:
            score = 0
            if board.is_capture(m):
                score += _CAPTURE_BONUS + (board.piece_type_at(m.to_square) or 0) * 10
                if board.is_en_passant(m) or board.piece_type_at(m.to_square) == chess.PAWN:
                    score += 50
            if m.promotion:
                score += 8_000 + m.promotion
            scored.append((score, m))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [m for _, m in scored]

    def _quiesce(self, board: chess.Board, alpha: float, beta: float, depth: int = 0) -> float:
        self.nodes += 1
        if self.nodes % 1024 == 0 and time.time() > self._deadline:
            self._aborted = True
            raise _Abort()
        if board.is_checkmate():
            return -MATE + depth
        if board.is_stalemate() or board.is_insufficient_material() or board.is_repetition(2):
            return 0.0
        stand = self.model.evaluate(board)
        if depth > 4:
            return stand
        if stand >= beta:
            return beta
        if stand > alpha:
            alpha = stand
        for m in self._order(board, (m for m in board.legal_moves if board.is_capture(m))):
            board.push(m)
            try:
                score = -self._quiesce(board, -beta, -alpha, depth + 1)
            finally:
                board.pop()
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    def _negamax(self, board: chess.Board, depth: int, alpha: float, beta: float, ply: int) -> float:
        self.nodes += 1
        if self.nodes % 1024 == 0 and time.time() > self._deadline:
            self._aborted = True
            raise _Abort()
        if board.is_checkmate():
            return -MATE + ply
        if board.is_stalemate() or board.is_insufficient_material() or board.is_repetition(2):
            return 0.0
        if depth <= 0:
            return self._quiesce(board, alpha, beta)
        # extensao: em xeque a busca continua um pouco
        if board.is_check() and depth < 2:
            depth += 1
        moves = self._order(board, board.legal_moves)
        if not moves:
            return self.model.evaluate(board)
        best = -INF
        for m in moves:
            board.push(m)
            try:
                score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1)
            finally:
                board.pop()
            if score > best:
                best = score
            if best > alpha:
                alpha = best
            if alpha >= beta:
                break
        return best

    # --------------------------------------------------------------- interface
    def search(self, board: chess.Board, depth: Optional[int] = None, time_limit: Optional[float] = None,
               randomness: float = 0.0) -> SearchResult:
        """Busca o melhor lance. `randomness` > 0 adiciona chill de nivel fraco."""
        depth = self.max_depth if depth is None else depth
        self.time_limit = self.time_limit if time_limit is None else time_limit
        self.nodes = 0
        self._aborted = False
        self._deadline = time.time() + self.time_limit
        result = SearchResult()

        root_moves = self._order(board, board.legal_moves)
        if not root_moves:
            return result

        # iterative deepening para respeitar o tempo
        best_move: Optional[chess.Move] = None
        best_score = -INF
        reached = 0
        iteration_scores: list[tuple[chess.Move, float]] = []
        for d in range(1, depth + 1):
            iteration_scores = []
            alpha = -INF
            beta = INF
            try:
                current_best = None
                current_score = -INF
                for m in root_moves:
                    board.push(m)
                    try:
                        score = -self._negamax(board, d - 1, -beta, -alpha, 1)
                    finally:
                        board.pop()
                    iteration_scores.append((m, score))
                    if score > current_score:
                        current_score = score
                        current_best = m
                    if score > alpha:
                        alpha = score
            except _Abort:
                # parcial: usa o melhor lance da iteracao atual, se houver
                if current_best is not None and d > reached:
                    best_move = current_best
                    best_score = current_score
                    reached = d
                break
            if current_best is not None:
                best_move = current_best
                best_score = current_score
                reached = d
                # reordena raizes para a proxima iteracao
                root_moves.sort(key=lambda m: next(s for mm, s in iteration_scores if mm == m), reverse=True)
                result.pv = [current_best]

        if best_move is None:
            best_move = root_moves[0]
            best_score = 0.0
        # ruido para niveis fracos
        if randomness > 0:
            cands = [(m, s) for m, s in iteration_scores if s >= best_score - randomness]
            if not cands and iteration_scores:
                top = max(s for _, s in iteration_scores)
                cands = [(m, s) for m, s in iteration_scores if s >= top - max(randomness, abs(top) * 0.1)]
            import random
            best_move = random.choice(cands)[0] if cands else best_move

        result.move = best_move
        result.score = best_score
        result.depth = reached
        result.nodes = self.nodes
        return result


class _Abort(Exception):
    pass


@contextlib.contextmanager
def quiet():
    yield

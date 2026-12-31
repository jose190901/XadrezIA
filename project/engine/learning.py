"""Treinamento estilo TD(lambda) sobre posicoes de partidas.

Ideia: a rede/materiais dao um valor V(s) da posicao. Depois de cada lance,
o alvo de aprendizado da posicao anterior e:

    target = V(s')                 (se s' e terminal, usa o resultado real)
    (sem bonus)                    (nao damos bonus artificial de material)

O modelo aprende assim a prever o valor das posicoes e refina os termos
posicionais. Usamos um pequeno bonus de "pressao" (quao melhor ficou a
posicao media apos o lance) para accelerar o aprendizado dos termos.

A funcao `train_on_game` recebe a lista de posicoes visitadas e o resultado
(1.0 vitoria das brancas, 0.0 vitoria das pretas, 0.5 empate).
"""
from __future__ import annotations

from typing import Sequence

import chess

from .model import EvaluationModel

TD_LAMBDA = 0.9
TARGET_SCALE = 1000.0  # centipeoes correspondentes a |valor|=1


def _terminal_white(board: chess.Board) -> float | None:
    """Retorno terminal na visao das brancas (1/0/0.5), ou None."""
    if board.is_checkmate():
        return 0.0 if board.turn == chess.WHITE else 1.0
    if board.is_stalemate() or board.is_insufficient_material() or board.is_repetition(3):
        return 0.5
    return None


def train_on_game(model: EvaluationModel, positions: Sequence[chess.Board], result_white: float,
                  lr: float | None = None) -> dict:
    """Atualiza o modelo usando as posicoes de uma partida.

    positions: lista de copias do tabuleiro ANTES de cada lance, mais a
        posicao final (apos o ultimo lance).
    result_white: 1.0 vitoria brancas, 0.0 vitoria pretas, 0.5 empate.
    """
    n = len(positions)
    if n == 0:
        return {"updates": 0}
    targets = [0.0] * n
    last = positions[-1]
    term = _terminal_white(last)
    final_white = term if term is not None else result_white
    targets[-1] = final_white if last.turn == chess.WHITE else 1.0 - final_white
    for i in range(n - 2, -1, -1):
        board = positions[i]
        next_board = positions[i + 1]
        v_next_white = model.evaluate_norm_white(next_board)
        v_next = v_next_white if board.turn == chess.WHITE else 1.0 - v_next_white
        v_next = max(0.0, min(1.0, v_next))
        targets[i] = (1.0 - TD_LAMBDA) * v_next + TD_LAMBDA * targets[i + 1]
    max_delta = 0.0
    for i, board in enumerate(positions):
        before = model.weights[:]
        model.learn(board, targets[i] * TARGET_SCALE, lr=lr)
        max_delta = max(max_delta, max(abs(a - b) for a, b in zip(model.weights, before)))
    return {"updates": n, "max_weight_delta": max_delta}


def blend_result(result_white: float, engine_white: bool) -> float:
    """Converte resultado (visao brancas) para a visao do motor."""
    return result_white if engine_white else 1.0 - result_white

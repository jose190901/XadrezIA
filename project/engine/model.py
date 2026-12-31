"""Modelo linear de avaliacao aprendido por regressao (SGD online).

A avaliacao de uma posicao e:
    score = material(centipeoes) + sum(w[i] * feature[i] * escala[i]) + vies
onde ``vies`` e um pequeno termos de tempo/ajuste. O material usa valores
classicos (P=100, C=300, B=320, T=500, D=900).

O modelo pode ser salvo/carregado em JSON (pesos, taxa de aprendizado,
contador de atualizacoes). O "nivel" sobe conforme o numero de atualizacoes.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

import chess

from .features import F_COUNT, MATE, phase_factor, position_features

# pesos iniciais (aproximadamente bons): o modelo ja nasce decente
DEFAULT_WEIGHTS = [
    30.0,   # F_PAWN_STRUCT
    -15.0,  # F_PAWN_ISOLATED
    -12.0,  # F_PAWN_DOUBLED
    40.0,   # F_PAWN_PASSED
    10.0,   # F_KING_SHIELD
    -25.0,  # F_KING_CENTRAL
    12.0,   # F_MOBILITY
    20.0,   # F_ROOK_OPEN
    35.0,   # F_BISHOP_PAIR
    18.0,   # F_CENTER
    10.0,   # F_MINOR_DEVELOPED
    12.0,   # F_PAWN_RANK
]
# escala das caracteristicas para que os pesos fiquem em centipeoes
FEATURE_SCALE = [40.0, 20.0, 15.0, 40.0, 15.0, 25.0, 1.0, 12.0, 20.0, 20.0, 15.0, 20.0]

PIECE_VALUES = {chess.PAWN: 100, chess.KNIGHT: 300, chess.BISHOP: 320, chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}

LEVEL_THRESHOLDS = [15, 60, 150, 400, 900, 2000, 4000]  # atualizacoes -> nivel


class EvaluationModel:
    """Modelo linear de avaliacao de posicoes."""

    def __init__(self, path: Optional[str | Path] = None):
        self.path = Path(path) if path else None
        self.weights: list[float] = list(DEFAULT_WEIGHTS)
        self.bias = 0.0
        self.learning_rate = 0.02
        self.updates = 0
        self.games_played = 0
        self.wins = 0
        self.losses = 0
        self.draws = 0
        self.created_at = time.time()
        if self.path and self.path.exists():
            self.load()

    # ------------------------------------------------------------------ io
    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return
        w = data.get("weights")
        if isinstance(w, list) and len(w) == F_COUNT:
            self.weights = [float(x) for x in w]
        self.bias = float(data.get("bias", 0.0))
        self.learning_rate = float(data.get("learning_rate", 0.02))
        self.updates = int(data.get("updates", 0))
        self.games_played = int(data.get("games_played", 0))
        self.wins = int(data.get("wins", 0))
        self.losses = int(data.get("losses", 0))
        self.draws = int(data.get("draws", 0))
        self.created_at = float(data.get("created_at", time.time()))

    def save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "weights": [round(w, 4) for w in self.weights],
            "bias": round(self.bias, 4),
            "learning_rate": self.learning_rate,
            "updates": self.updates,
            "games_played": self.games_played,
            "wins": self.wins,
            "losses": self.losses,
            "draws": self.draws,
            "created_at": self.created_at,
            "saved_at": time.time(),
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # -------------------------------------------------------------- avaliacao
    def level(self) -> int:
        lvl = 1
        for i, th in enumerate(LEVEL_THRESHOLDS, start=2):
            if self.updates >= th:
                lvl = i
        return lvl

    def level_progress(self) -> float:
        """Progresso 0..1 rumo ao proximo nivel."""
        lvl = self.level()
        cur = LEVEL_THRESHOLDS[lvl - 2] if lvl >= 2 else 0
        nxt = LEVEL_THRESHOLDS[lvl - 1] if lvl - 1 < len(LEVEL_THRESHOLDS) else None
        if nxt is None:
            return 1.0
        return max(0.0, min(1.0, (self.updates - cur) / (nxt - cur)))

    def material(self, board: chess.Board, color: bool) -> int:
        """Material de `color` em centipeoes."""
        total = 0
        for pt, val in PIECE_VALUES.items():
            total += val * int(board.pieces(pt, color)).bit_count()
        return total

    def evaluate(self, board: chess.Board) -> float:
        """Avaliacao em centipeoes na visao do jogador da vez."""
        if board.is_checkmate():
            return -MATE
        if board.is_stalemate() or board.is_insufficient_material():
            return 0.0
        feats = position_features(board)
        score = 0.0
        for i in range(F_COUNT):
            score += self.weights[i] * feats[i] * FEATURE_SCALE[i]
        phase = phase_factor(board)
        pos = score * (0.85 + 0.15 * phase)
        # material: (material da vez - material do adversario) em centipeoes
        mat = self.material(board, board.turn) - self.material(board, not board.turn)
        # bias treinavel (ficou junto do modelo salvo em versoes anteriores)
        score = mat + pos + self.bias * 100.0
        # pequeno bonus para a vez de jogar
        score += 5.0
        return float(score)

    def evaluate_white(self, board: chess.Board) -> float:
        """Avaliacao em centipeoes do ponto de vista das brancas."""
        s = self.evaluate(board)
        return s if board.turn else -s

    def evaluate_norm_white(self, board: chess.Board) -> float:
        """Avaliacao das brancas normalizada e saturada em [0, 1]."""
        if board.is_checkmate():
            return 0.0 if board.turn == chess.WHITE else 1.0
        if board.is_stalemate() or board.is_insufficient_material():
            return 0.5
        v = self.evaluate_white(board) / 1000.0
        return 0.5 + 0.5 * max(-1.0, min(1.0, v))

    def evaluate_black_white(self, board: chess.Board) -> float:
        return self.evaluate_norm_white(board)

    # -------------------------------------------------------------- aprendizado
    def learn(self, board: chess.Board, target: float, lr: Optional[float] = None) -> None:
        """Atualiza os pesos por descida de gradiente em erro quadrado.

        `target` e o valor alvo (centipeoes) na visao do jogador da vez.
        """
        lr = self.learning_rate if lr is None else lr
        feats = position_features(board)
        pred = self.evaluate(board)
        err = target - pred
        # erro em "unidades de valor" (-1..1) para o passo ser estavel
        err_u = max(-1.0, min(1.0, err / 1000.0))
        # so atualiza termos posicionais (material e fixo)
        for i in range(F_COUNT):
            delta = lr * err_u * feats[i] * FEATURE_SCALE[i] * 0.02
            self.weights[i] = max(-250.0, min(250.0, self.weights[i] + delta))
        self.bias = max(-2.0, min(2.0, self.bias + lr * err_u * 0.02))
        self.updates += 1

    def record_result(self, result_for_engine: float) -> None:
        """Registra resultado (1.0 vitoria, 0.5 empate, 0.0 derrota)."""
        self.games_played += 1
        if result_for_engine >= 0.75:
            self.wins += 1
        elif result_for_engine <= 0.25:
            self.losses += 1
        else:
            self.draws += 1

    def summary(self) -> str:
        return (
            f"nivel {self.level()} (updates={self.updates}, jogos={self.games_played}, "
            f"V={self.wins}/D={self.draws}/D={self.losses})"
        )





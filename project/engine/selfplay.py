"""Self-play: duas copias do modelo jogam entre si para gerar treino.

Cada partida registra as posicoes e o resultado. Ao final, o modelo aprende
com a partida (TD) e o nivel dele tende a subir. Quanto mais partidas, mais
forte; o loop e interrompivel.
"""
from __future__ import annotations

import random
import time
from pathlib import Path

import chess

from .learning import train_on_game
from .model import EvaluationModel
from .search import Searcher


class SelfPlayTrainer:
    def __init__(self, model: EvaluationModel, time_per_move: float = 0.05, max_depth: int = 3,
                 max_moves: int = 120, log_path: str | Path | None = None):
        self.model = model
        self.time_per_move = time_per_move
        self.max_depth = max_depth
        self.max_moves = max_moves
        self.log_path = Path(log_path) if log_path else None
        self.games = 0
        self.total_moves = 0
        self.last_result: str | None = None
        self.running = False
        self._stop = False

    # ------------------------------------------------------------------ jogo
    def play_one_game(self, rng: random.Random | None = None) -> tuple[float, list[chess.Board]]:
        """Joga uma partida self-play. Retorna (resultado_white, posicoes)."""
        rng = rng or random.Random()
        board = chess.Board()
        searcher = Searcher(self.model, time_limit=self.time_per_move, max_depth=self.max_depth)
        positions: list[chess.Board] = []
        move_no = 0
        while not board.is_game_over(claim_draw=False) and move_no < self.max_moves:
            positions.append(board.copy(stack=True))
            # leve aleatoriedade para diversificar partidas (nivel 1 = explorador)
            noise = 25.0 if self.model.level() <= 2 else 5.0
            res = searcher.search(board, depth=self.max_depth, time_limit=self.time_per_move, randomness=noise)
            move = res.move
            if move is None or move not in board.legal_moves:
                legal = list(board.legal_moves)
                if not legal:
                    break
                move = rng.choice(legal)
            board.push(move)
            move_no += 1
        positions.append(board.copy(stack=True))
        # resultado na visao das brancas
        if board.is_checkmate():
            result_white = 0.0 if board.turn == chess.WHITE else 1.0
            self.last_result = "vitoria das %s" % ("brancas" if result_white == 1.0 else "pretas")
        elif board.is_stalemate() or board.is_insufficient_material() or board.is_repetition(3) or move_no >= self.max_moves:
            result_white = 0.5
            self.last_result = "empate"
        else:
            result_white = 0.5
            self.last_result = "empate"
        self.games += 1
        self.total_moves += len(positions) - 1
        return result_white, positions

    # ------------------------------------------------------------ treino loop
    def train(self, games: int | None = None, minutes: float | None = None, verbose: bool = False,
              on_game=None) -> dict:
        """Roda self-play + aprendizado. Pare com `request_stop`."""
        self.running = True
        self._stop = False
        started = time.time()
        rng = random.Random()
        done = 0
        results = {"games": 0, "updates": 0, "white_wins": 0, "black_wins": 0, "draws": 0}
        while not self._stop:
            if games is not None and done >= games:
                break
            if minutes is not None and (time.time() - started) / 60.0 >= minutes:
                break
            result_white, positions = self.play_one_game(rng)
            info = train_on_game(self.model, positions, result_white)
            self.model.record_result(0.5)  # self-play nao conta como vitoria/derrota
            results["games"] += 1
            results["updates"] += info.get("updates", 0)
            if result_white == 1.0:
                results["white_wins"] += 1
            elif result_white == 0.0:
                results["black_wins"] += 1
            else:
                results["draws"] += 1
            done += 1
            if self.log_path:
                self._log(f"partida {self.games}: {self.last_result} | nivel={self.model.level()} "
                          f"updates={self.model.updates} pesos={[round(w,2) for w in self.model.weights]}")
            if verbose:
                print(f"[selfplay] jogo {done}: {self.last_result} | nivel {self.model.level()} | upd {self.model.updates}", flush=True)
            if on_game:
                on_game(done, result_white, self.model)
        self.running = False
        return results

    def request_stop(self) -> None:
        self._stop = True

    def _log(self, line: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

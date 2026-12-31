"""Controlador central: junta modelo, busca, treino e experiencia.

Este modulo e usado pela GUI, pela CLI e pela automacao (que rodam em
processos SEPARADOS). Para evitar corrupcao quando dois processos escrevem
o model.json, a escrita usa arquivo temporario unico + os.replace, e a
leitura sempre tolera JSON parcial.

Uso:
    python -m engine.roles --selfplay-minutes 10
    python -m engine.roles --benchmark 5
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time
from pathlib import Path

import chess

from .learning import train_on_game
from .model import EvaluationModel
from .search import Searcher
from .selfplay import SelfPlayTrainer

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = ROOT / "memory" / "model.json"
DEFAULT_LOG = ROOT / "logs" / "automation.log"


def _log_jsonl(name: str, payload: dict) -> None:
    """Registra um evento (uma linha JSON) em logs/<name>."""
    try:
        path = ROOT / "logs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    except OSError:
        pass


class Experience:
    """Estatisticas da IA contra humanos (persistidas no model.json)."""

    def __init__(self, model: EvaluationModel):
        self.model = model

    @property
    def matches(self) -> int:
        return self.model.games_played

    @property
    def human_wins(self) -> int:
        return self.model.losses

    @property
    def human_losses(self) -> int:
        return self.model.wins

    @property
    def human_draws(self) -> int:
        return self.model.draws

    def human_result(self, engine_won: bool, draw: bool) -> None:
        if draw:
            self.model.record_result(0.5)
        elif engine_won:
            self.model.record_result(1.0)
        else:
            self.model.record_result(0.0)

    def to_dict(self) -> dict:
        return {
            "total": self.model.games_played,
            "ia_ganhou": self.model.wins,
            "humano_ganhou": self.model.losses,
            "empates": self.model.draws,
        }

class Controller:
    def __init__(self, model_path: str | Path | None = None, log_path: str | Path | None = None,
                 time_limit: float = 0.6, depth: int = 4):
        self.model_path = Path(model_path) if model_path else DEFAULT_MODEL
        self.log_path = Path(log_path) if log_path else DEFAULT_LOG
        self.model = EvaluationModel(self.model_path)
        self.experience = Experience(self.model)
        self.time_limit = time_limit
        self.depth = depth
        try:
            st = self.model_path.stat()
            self._model_mtime = (st.st_mtime_ns, st.st_size)
        except OSError:
            self._model_mtime = None
        self._train_lock_path = self.model_path.parent / "train.lock"
        self._train_lock_handle = None

    # ---------------------------------------------------------------- ligadas a GUI
    def acquire_train_lock(self) -> bool:
        """Trava entre processos para so um treino escrever no modelo por vez."""
        self._train_lock_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fh = open(self._train_lock_path, "r+b")
        except FileNotFoundError:
            fh = open(self._train_lock_path, "w+b")
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._train_lock_handle = fh
        return True

    def release_train_lock(self) -> None:
        fh = self._train_lock_handle
        if fh is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            fh.close()
            self._train_lock_handle = None
    def reload_if_changed(self) -> bool:
        """Recarrega o modelo se o arquivo foi atualizado por outro processo."""
        try:
            st = self.model_path.stat()
        except OSError:
            return False
        sig = (st.st_mtime_ns, st.st_size)
        if sig == self._model_mtime:
            return False
        if sig != self._model_mtime:
            self._model_mtime = sig
            self.model.load()
            return True
        return False

    def save(self) -> None:
        self.model.save()
        try:
            st = self.model_path.stat()
            self._model_mtime = (st.st_mtime_ns, st.st_size)
        except OSError:
            pass

    def choose_move(self, board: chess.Board, think_time: float | None = None) -> chess.Move | None:
        """Escolhe o lance do motor. `think_time` forca um tempo de busca fixo."""
        level = self.model.level()
        depth = min(2 + (level - 1) // 2, self.depth)
        time_limit = (0.6 + 0.3 * level) if think_time is None else think_time
        noise = 35.0 if level <= 1 else (12.0 if level == 2 else 0.0)
        searcher = Searcher(self.model, time_limit=time_limit, max_depth=depth)
        res = searcher.search(board, depth=depth, time_limit=time_limit, randomness=noise)
        self.last_search = res
        return res.move

    def on_game_end(self, board: chess.Board, engine_color: chess.Color,
                    positions: list[chess.Board]) -> str:
        """Aprende com o fim de uma partida: registra resultado e treina."""
        outcome = board.outcome(claim_draw=True)
        if outcome is None:
            return "sem resultado"
        if outcome.winner is None:
            engine_result = 0.5
        elif outcome.winner == engine_color:
            engine_result = 1.0
        else:
            engine_result = 0.0
        self.experience.human_result(engine_result == 1.0, engine_result == 0.5)
        result_white = engine_result if engine_color == chess.WHITE else 1.0 - engine_result
        train_on_game(self.model, positions, result_white, lr=1.0)
        self.save()
        return f"aprendido: resultado do motor = {engine_result:.1f}"

    # ---------------------------------------------------------------- cli
    def selfplay(self, games: int | None, minutes: float | None, verbose: bool = True, on_game=None) -> dict:
        if not self.acquire_train_lock():
            if verbose:
                print("Ja existe um treino rodando em outro processo; ignorando este.", flush=True)
            return {"games": 0, "updates": 0, "white_wins": 0, "black_wins": 0, "draws": 0, "skipped": True}
        try:
            self.model.load()
            trainer = SelfPlayTrainer(self.model, time_per_move=0.08, max_depth=3, log_path=self.log_path)
            res = trainer.train(games=games, minutes=minutes, verbose=verbose, on_game=on_game)
            self.save()
            return res
        finally:
            self.release_train_lock()

    def benchmark(self, n: int = 5) -> dict:
        """Mede a forca: motor (pretas) vs random (brancas)."""
        wins = draws = losses = 0
        for _ in range(n):
            board = chess.Board()
            searcher = Searcher(self.model, time_limit=0.25, max_depth=3)
            rng = random.Random()
            while not board.is_game_over(claim_draw=True) and board.ply() < 100:
                if board.turn == chess.BLACK:
                    r = searcher.search(board, depth=3, time_limit=0.25)
                    m = r.move
                else:
                    m = rng.choice(list(board.legal_moves))
                if m is None or m not in board.legal_moves:
                    m = rng.choice(list(board.legal_moves))
                board.push(m)
            if board.is_checkmate():
                if board.turn == chess.WHITE:  # brancas (random) sem lances -> pretas venceram
                    wins += 1
                else:
                    losses += 1
            else:
                draws += 1
        return {"games": n, "engine_wins": wins, "draws": draws, "losses": losses}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Xadrez IA - treino e benchmark")
    ap.add_argument("--selfplay-minutes", type=float, default=None)
    ap.add_argument("--games", type=int, default=None)
    ap.add_argument("--benchmark", type=int, default=0)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    ctl = Controller()
    print(f"Modelo carregado: nivel {ctl.model.level()} | updates={ctl.model.updates} | "
          f"pesos={[round(w, 1) for w in ctl.model.weights]}")
    if args.selfplay_minutes is not None or args.games is not None:
        res = ctl.selfplay(args.games, args.selfplay_minutes, verbose=not args.quiet)
        print("Self-play concluido:", json.dumps(res))
    if args.benchmark:
        res = ctl.benchmark(args.benchmark)
        print("Benchmark:", json.dumps(res))
    if args.selfplay_minutes is None and args.games is None and not args.benchmark:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



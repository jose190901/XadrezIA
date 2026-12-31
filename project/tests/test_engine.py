"""Testes do motor: regras, avaliacao, busca, aprendizado e controller."""
from __future__ import annotations

import copy
import sys
import tempfile
from pathlib import Path

import chess

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from engine.learning import train_on_game  # noqa: E402
from engine.model import EvaluationModel  # noqa: E402
from engine.roles import Controller  # noqa: E402
from engine.search import Searcher  # noqa: E402


def test_initial_position_eval_symmetric() -> None:
    m = EvaluationModel()
    v = m.evaluate(chess.Board())
    assert abs(v) < 50, v  # quase igual (bonus de iniciativa)


def test_material_advantage_detected() -> None:
    m = EvaluationModel()
    b = chess.Board("4k3/8/8/8/8/8/8/4K2R w - - 0 1")  # brancas com torre a mais
    assert m.evaluate_white(b) > 300


def test_search_finds_mate_in_one() -> None:
    m = EvaluationModel()
    b = chess.Board("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1")
    r = Searcher(m, time_limit=1.0, max_depth=2).search(b, depth=2, time_limit=1.0)
    assert r.move is not None and r.move.uci() == "a1a8", r.move


def test_search_returns_legal_move() -> None:
    m = EvaluationModel()
    b = chess.Board()
    r = Searcher(m, time_limit=1.0, max_depth=2).search(b, depth=2, time_limit=1.0)
    assert r.move in b.legal_moves


def test_learning_updates_weights_and_counts() -> None:
    m = EvaluationModel()
    before = m.weights[:]
    b = chess.Board()
    positions = [b.copy(stack=True)]
    for san in ["e4", "e5", "Nf3", "Nc6", "Bb5"]:
        b.push_san(san)
        positions.append(b.copy(stack=True))
    info = train_on_game(m, positions, 1.0, lr=1.0)
    assert info["updates"] == len(positions)
    assert m.updates == len(positions)
    assert m.weights != before
    assert m.level() >= 1
    assert all(-250.0 <= w <= 250.0 for w in m.weights)


def test_learning_after_three_games_levels_up() -> None:
    m = EvaluationModel()
    for _ in range(3):
        b = chess.Board()
        positions = [b.copy(stack=True)]
        for san in ["e4", "e5", "Nf3", "Nc6"]:
            b.push_san(san)
            positions.append(b.copy(stack=True))
        train_on_game(m, positions, 0.5, lr=1.0)
    assert m.updates >= 15
    assert m.level() >= 2, (m.level(), m.updates)


def test_model_saves_and_loads() -> None:
    tmp = Path(tempfile.mkdtemp())
    path = tmp / "model.json"
    m = EvaluationModel(path)
    m.weights[0] = 12.34
    m.updates = 77
    m.learning_rate = 0.02
    m.save()
    assert path.exists()
    m2 = EvaluationModel(path)
    assert m2.updates == 77
    assert abs(m2.weights[0] - 12.34) < 1e-6


def test_controller_choose_move_and_on_game_end() -> None:
    tmp = Path(tempfile.mkdtemp())
    ctl = Controller(model_path=tmp / "model.json", log_path=tmp / "log.txt")
    b = chess.Board()
    mv = ctl.choose_move(b, think_time=0.2)
    assert mv in b.legal_moves
    positions = [b.copy(stack=True)]
    b.push_san("e4")
    b.push_san("e5")
    positions.append(b.copy(stack=True))
    positions.append(b.copy(stack=True))
    # posicao nao terminal: nao aprende ainda
    assert ctl.on_game_end(b, chess.BLACK, positions) == "sem resultado"
    # partida terminal: xeque-mate do campiao branco
    mate = chess.Board("6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 1")
    mate.push(chess.Move.from_uci("e1e8"))
    assert mate.is_checkmate()
    before = ctl.model.updates
    msg = ctl.on_game_end(mate, chess.BLACK, [mate.copy(stack=True)] * 3)
    assert msg.startswith("aprendido"), msg
    assert ctl.model.updates > before


def test_controller_reload_detects_changes() -> None:
    tmp = Path(tempfile.mkdtemp())
    path = tmp / "model.json"
    ctl = Controller(model_path=path, log_path=tmp / "log.txt")
    assert ctl.reload_if_changed() is False
    ctl.save()
    assert ctl.reload_if_changed() is False  # a propria escrita sincroniza mtime
    other = EvaluationModel(path)
    other.updates = 999
    other.save()
    import time

    time.sleep(0.05)
    assert ctl.reload_if_changed() is True
    assert ctl.model.updates == 999


def test_search_timeout_returns_legal_move_and_respects_deadline() -> None:
    import time

    m = EvaluationModel()
    b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 4 4")
    t0 = time.time()
    r = Searcher(m, time_limit=0.15, max_depth=6).search(b)  # profundidade alta: aborta no meio
    elapsed = time.time() - t0
    assert r.move in b.legal_moves
    assert r.depth >= 1
    assert elapsed < 2.0, elapsed

if __name__ == "__main__":
    import traceback

    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception:
                failed += 1
                print(f"FAIL {name}")
                traceback.print_exc()
    raise SystemExit(1 if failed else 0)

"""Testes da integracao com Stockfish (avaliacao, analise e rating estimado).

Pulam automaticamente se o executavel do Stockfish nao estiver em engines/stockfish/.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "server"))

import sf  # noqa: E402

HAVE_SF = sf.find_stockfish() is not None
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class StockfishLogicTest(unittest.TestCase):
    def test_classify_thresholds(self):
        self.assertEqual(sf.classify_move(0.5), "best")
        self.assertEqual(sf.classify_move(4.9), "excellent")
        self.assertEqual(sf.classify_move(9.9), "good")
        self.assertEqual(sf.classify_move(19.9), "inaccuracy")
        self.assertEqual(sf.classify_move(39.9), "mistake")
        self.assertEqual(sf.classify_move(40.0), "blunder")

    def test_win_prob_is_symmetric_and_monotonic(self):
        self.assertAlmostEqual(sf.win_prob_white(0), 0.5)
        self.assertAlmostEqual(sf.win_prob_white(300) + sf.win_prob_white(-300), 1.0)
        self.assertGreater(sf.win_prob_white(150), sf.win_prob_white(50))
        self.assertEqual(sf.win_prob_white(99999), 1.0)
        self.assertEqual(sf.win_prob_white(-99999), 0.0)

    def test_accuracy_formula(self):
        self.assertAlmostEqual(sf.accuracy_from_winloss(0.5, 0.5), 100.0, places=2)
        self.assertLess(sf.accuracy_from_winloss(0.8, 0.3), 50.0)
        self.assertAlmostEqual(sf.accuracy_from_winloss(0.2, 0.9), 100.0, places=2)  # melhora nao vira nota negativa

    def test_estimate_rating_range(self):
        low = sf.estimate_rating({"w": 10, "b": 20})
        mid = sf.estimate_rating({"w": 60, "b": 60})
        high = sf.estimate_rating({"w": 95, "b": 99})
        self.assertLess(low["w"], 400)
        self.assertTrue(1200 < mid["w"] < 1800)
        self.assertGreater(high["b"], 2500)
        self.assertEqual(sf.estimate_rating({"w": 0, "b": 100})["w"], 250)


@unittest.skipUnless(HAVE_SF, "Stockfish nao encontrado em engines/stockfish/")
class StockfishEngineTest(unittest.TestCase):
    def test_initial_position_is_balanced(self):
        res = sf.analyze_moves(START, [], depth=8)
        self.assertTrue(res["ok"])
        self.assertLess(abs(res["evals"][0]), 2.0)
        self.assertEqual(res["counts"]["w"]["best"], 0)

    def test_matador_scholar_classifies_blunder(self):
        moves = ["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"]
        res = sf.analyze_moves(START, moves, depth=8)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["moves"]), len(moves))
        # g8f6 permite Qxf7# -> erro grave das pretas
        self.assertEqual(res["moves"][5]["kind"], "blunder")
        self.assertEqual(res["moves"][6]["kind"], "best")
        self.assertGreater(res["evals"][-1], 50)
        self.assertGreater(res["accuracy"]["w"], res["accuracy"]["b"])
        self.assertGreater(res["estimated"]["w"], res["estimated"]["b"])

    def test_invalid_move_stops_gracefully(self):
        res = sf.analyze_moves(START, ["e2e4", "e2e4"], depth=6)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["moves"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

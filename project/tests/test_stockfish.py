"""Testes da integracao com Stockfish V4 (classificacao, simbolos, rating 100-2900)."""
import sys
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "server"))
import sf  # noqa: E402

HAVE_SF = sf.find_stockfish() is not None
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
SCHOLAR = ["e2e4", "e7e5", "f1c4", "b8c6", "d1h5", "g8f6", "h5f7"]


class StockfishLogicTest(unittest.TestCase):
    def test_classify_thresholds(self):
        self.assertEqual(sf.classify_move(0.5), "best")
        self.assertEqual(sf.classify_move(1.0), "excellent")
        self.assertEqual(sf.classify_move(4.9), "good")
        self.assertEqual(sf.classify_move(6.0), "inaccuracy")
        self.assertEqual(sf.classify_move(19.9), "mistake")
        self.assertEqual(sf.classify_move(25.0), "blunder")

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
        # estimador pela perda media por lance (win%); 100% de precisao em partida curta
        # nao pode mais dar rating acima do slider (2900)
        perfect = sf.estimate_rating({"w": [0.0] * 12, "b": [0.0] * 12})
        for c in ("w", "b"):
            self.assertGreaterEqual(perfect[c], 2500)
            self.assertLessEqual(perfect[c], sf.RATING_MAX)
        rnd = sf.estimate_rating({"w": [22.0] * 20, "b": [22.0] * 20})
        self.assertLess(rnd["w"], 400)
        mid = sf.estimate_rating({"w": [1.8] * 20, "b": [1.8] * 20})
        self.assertTrue(1400 <= mid["w"] <= 1600)
        empty = sf.estimate_rating({"w": [], "b": []})
        self.assertEqual(empty["w"], 250)
        # ambos acima do teto (ex.: 100% precisao) nunca passam de 2900
        top = sf.estimate_rating({"w": [0.01] * 30, "b": [0.0] * 30})
        self.assertLessEqual(top["w"], sf.RATING_MAX)
        # lista longa de erros graves derruba o rating
        bad = sf.estimate_rating({"w": [30.0] * 10, "b": [0.0] * 10})
        self.assertLess(bad["w"], 300)
        self.assertGreater(bad["b"], bad["w"])

    def test_rating_from_loss_is_monotonic(self):
        prev = sf.RATING_MAX
        for m in (0.0, 0.1, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 40.0):
            r = sf.rating_from_loss(m)
            self.assertLessEqual(r, prev)
            self.assertGreaterEqual(r, sf.RATING_MIN)
            prev = r


@unittest.skipUnless(HAVE_SF, "Stockfish nao encontrado em engines/stockfish/")
class StockfishEngineTest(unittest.TestCase):
    def test_initial_position_is_balanced(self):
        res = sf.analyze_moves(START, [], depth=8)
        self.assertTrue(res["ok"])
        self.assertLess(abs(res["evals"][0]), 2.0)
        self.assertEqual(res["counts"]["w"]["best"], 0)

    def test_matador_scholar_classifies_moves(self):
        res = sf.analyze_moves(START, SCHOLAR, depth=8)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["moves"]), len(SCHOLAR))
        self.assertIn("Stockfish", res["engine"])
        kinds = [m["kind"] for m in res["moves"]]
        self.assertEqual(kinds[0], "book")
        self.assertEqual(kinds[1], "book")
        self.assertEqual(kinds[5], "blunder")
        self.assertEqual(kinds[6], "best")
        for m in res["moves"]:
            self.assertTrue(m["symbol"])
            self.assertTrue(m["label"])
        self.assertGreater(res["evals"][-1], 50)
        self.assertEqual(res["evals"][-1], res["evals"][-2])
        self.assertGreater(res["accuracy"]["w"], res["accuracy"]["b"])
        self.assertGreater(res["estimated"]["w"], res["estimated"]["b"])

    def test_invalid_move_stops_gracefully(self):
        res = sf.analyze_moves(START, ["e2e4", "e2e4"], depth=6)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["moves"]), 1)

    def test_classify_played_uci_realtime(self):
        ok = sf.classify_played_uci(START, "e2e4", depth=8)
        self.assertTrue(ok.get("ok"), ok)
        self.assertEqual(ok["san"], "e4")
        self.assertEqual(ok["kind"], "book")
        self.assertEqual(ok["symbol"], "\u2615")
        self.assertEqual(ok["label"], "Teoria")
        self.assertIsInstance(ok["loss"], float)
        self.assertTrue(ok.get("bestSan"))
        import chess
        b = chess.Board()
        for u in ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "g8f6", "e1g1", "f8e7", "f1e1", "d7d6"]:
            b.push(chess.Move.from_uci(u))
        r = sf.classify_played_uci(b.fen(), "h2h3", depth=8)
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(r["kind"], "excellent")
        self.assertEqual(r["symbol"], "\u2713")
        self.assertGreaterEqual(len((r.get("bestSan") or "").split()), 1)
        self.assertFalse(sf.classify_played_uci(START, "e2e5", depth=8)["ok"])
        self.assertFalse(sf.classify_played_uci(START, "xyz", depth=8)["ok"])
    def test_choose_move_by_rating_is_legal(self):
        import chess

        for rating, expect_strong in ((100, False), (900, False), (1600, True), (2900, True)):
            res = sf.choose_move_by_rating(START, rating)
            self.assertIsNotNone(res["move"])
            mv = chess.Move.from_uci(res["move"])
            self.assertIn(mv, chess.Board(START).legal_moves)
            self.assertEqual(res["rating"], rating)
            self.assertIn("Stockfish", res["engine"])
            self.assertGreaterEqual(len(res["pvSan"]), 1)
            prof = res["profile"]
            self.assertEqual(prof["elo"] is not None, expect_strong)

    def test_strong_ai_finds_mate_in_one(self):
        import chess

        b = chess.Board(START)
        for u in SCHOLAR[:6]:
            b.push(chess.Move.from_uci(u))
        res = sf.choose_move_by_rating(b.fen(), 2900)
        self.assertEqual(res["move"], "h5f7")


if __name__ == "__main__":
    unittest.main(verbosity=2)

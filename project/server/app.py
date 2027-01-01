"""Servidor local do Xadrez IA (Python).

Serve a interface (frontend/) e expoe a API usada pelo jogo:

    GET  /api/status            estado do modelo aprendido (nivel, jogos, pesos)
    POST /api/move              {"fen": "...", "label": "club"|"novice"|...} -> lance da IA python
    POST /api/game/end          {"moves": ["e2e4", ...], "engine_color": "w"|"b"} -> aprende com a partida
    POST /api/train/start       {"games": n} inicia self-play em segundo plano
    POST /api/train/stop        interrompe o self-play
    GET  /api/train/status      progresso do self-play (jogos, ultimo resultado)
    POST /api/benchmark         mede a forca atual contra jogadas aleatorias
    GET  /api/eval?fen=...      avaliacao em tempo real da posicao com Stockfish
    POST /api/eval              {"fen": "..."} idem (JSON)
    POST /api/analyze           {"fen": "...", "moves": [...]} analisa partida com Stockfish
    GET  /api/rating            historico de rating estimado (linha do tempo)
    POST /api/rating            {"rating": 1200, "accuracy": 78.5, ...} registra partida

Roda totalmente offline, em 127.0.0.1. Uso:
    python -m server.app --port 8765 [--no-browser]
"""
from __future__ import annotations

import argparse
import datetime
import json
import uuid
import mimetypes
import os
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "project"
FRONTEND = ROOT / "frontend"
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

import chess  # noqa: E402

from engine.roles import Controller  # noqa: E402
from server import sf as stockfish_mod  # noqa: E402

HOST = "127.0.0.1"
#: rotulos da interface -> (profundidade, tempo, ruido) para a IA python
UA_LABELS = {
    "random": (1, 0.05, 400.0),
    "novice": (1, 0.15, 150.0),
    "club": (2, 0.35, 60.0),
    "expert": (3, 1.0, 15.0),
    "master": (4, 1.5, 0.0),
}

STATE_LOCK = threading.RLock()
CONTROLLER: Controller | None = None
SF_POOL = stockfish_mod.Pool()
SF_LOCK = threading.Lock()
TRAIN = {"running": False, "games": 0, "target": 0, "last": None, "started": None, "error": None}


def controller() -> Controller:
    global CONTROLLER
    with STATE_LOCK:
        if CONTROLLER is None:
            CONTROLLER = Controller()
        return CONTROLLER


def status_payload() -> dict:
    ctl = controller()
    ctl.reload_if_changed()
    m = ctl.model
    lvl = m.level()
    thresholds = [15, 60, 150, 400, 900, 2000, 4000]
    cur = thresholds[lvl - 2] if lvl >= 2 else 0
    nxt = thresholds[lvl - 1] if lvl - 1 < len(thresholds) else None
    with STATE_LOCK:
        train = dict(TRAIN)
        if train["running"] and train["started"]:
            train["elapsed"] = round(time.time() - train["started"], 1)
        train["games"] = TRAIN.get("games", 0)
    return {
        "name": "XadrezIA",
        "version": "4.0",
        "level": lvl,
        "levelProgress": round(m.level_progress(), 4),
        "updates": m.updates,
        "nextLevelAt": nxt,
        "gamesPlayed": m.games_played,
        "wins": m.wins,
        "losses": m.losses,
        "draws": m.draws,
        "weights": [round(w, 3) for w in m.weights],
        "bias": round(m.bias, 4),
        "training": train,
        "stockfish": bool(stockfish_mod.find_stockfish()),
        "modelPath": str(m.path) if m.path else None,
        "updatedAt": time.time(),
    }


def stockfish_name() -> str | None:
    try:
        return SF_POOL.name()
    except Exception:
        return None


def eval_position(fen: str, depth: int = 14, time_ms: int | None = None) -> dict:
    """Avaliacao em tempo real (Stockfish) de uma posicao, do ponto de vista das brancas."""
    board = chess.Board(fen)
    try:
        info = SF_POOL.analyse(fen, depth=depth, time_ms=time_ms)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "fen": fen}
    cp = int(info.get("whiteCp") or 0)
    mate = info.get("mate")
    # mate em N para quem joga: converte para "mate para as brancas"
    mate_white = None
    if mate is not None:
        white_to_move = board.turn == chess.WHITE
        mate_white = mate if white_to_move else -mate
    wp = stockfish_mod.win_prob_white(cp)
    if mate_white is not None and mate_white > 0:
        wp = 1.0
    elif mate_white is not None and mate_white < 0:
        wp = 0.0
    return {
        "ok": True,
        "engine": stockfish_name() or "Stockfish",
        "fen": fen,
        "cp": cp,
        "mate": mate_white,
        "whiteWinPct": round(wp * 1000, 2) / 10.0,
        "best": info.get("best"),
        "pv": info.get("pv")[:12],
        "depth": info.get("depth"),
        "score": round(cp / 100.0, 2) if mate_white is None else (99.0 if cp > 0 else -99.0),
    }


def analyze_game(fen: str, moves: list[str], depth: int = 12, time_ms: int | None = None) -> dict:
    try:
        return stockfish_mod.analyze_moves(fen, moves, depth=depth, time_ms=time_ms)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


MEMORY_DIR = ROOT / "memory"
RATING_FILE = MEMORY_DIR / "rating.json"
RATING_KEEP = 500


def rating_payload() -> dict:
    with STATE_LOCK:
        try:
            data = json.loads(RATING_FILE.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
        # registros antigos (estimador v1: precisao -> rating, teto 3400) ficam fora
        # da linha do tempo; o grafico usa apenas o estimador atual (v2, teto 2900)
        hist = [h for h in (data.get("history") or []) if isinstance(h, dict) and h.get("v", 0) >= 2]
        ratings = [float(h.get("rating", 0)) for h in hist if h.get("rating")]
        wins = sum(1 for h in hist if h.get("result") == "win")
        losses = sum(1 for h in hist if h.get("result") == "loss")
        draws = len(hist) - wins - losses
        return {
            "ok": True,
            "history": hist,
            "count": len(hist),
            "best": max(ratings) if ratings else None,
            "current": ratings[-1] if ratings else None,
            "wins": wins,
            "losses": losses,
            "draws": draws,
        }


def record_rating(entry: dict) -> dict:
    """Acrescenta uma partida analisada ao historico de rating (rating estimado pelo Stockfish)."""
    rating = entry.get("rating")
    try:
        rating = max(100.0, min(float(stockfish_mod.RATING_MAX), float(rating)))
    except (TypeError, ValueError):
        return {"ok": False, "error": "rating invalido"}
    rec = {
        "v": 2,
        "id": str(entry.get("id") or uuid.uuid4().hex[:12]),
        "date": entry.get("date") or datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "rating": round(rating, 1),
        "accuracy": round(float(entry.get("accuracy") or 0), 1),
        "result": entry.get("result") if entry.get("result") in ("win", "loss", "draw") else "draw",
        "level": str(entry.get("level") or ""),
        "moves": int(entry.get("moves") or 0),
        "engine": str(entry.get("engine") or "Stockfish")[:40],
        "blunders": int(entry.get("blunders") or 0),
        "mistakes": int(entry.get("mistakes") or 0),
        "inaccuracies": int(entry.get("inaccuracies") or 0),
    }
    with STATE_LOCK:
        data = rating_payload()
        hist = list(data["history"])
        # idempotente: mesma partida nao entra duas vezes
        # partidas registradas com o estimador antigo (v<2, precisao -> rating)
        # sao descartadas do grafico para a linha do tempo ficar consistente
        hist = [h for h in hist if h.get("v", 0) >= 2]
        hist = [h for h in hist if h.get("id") != rec["id"]]
        hist.append(rec)
        hist = hist[-RATING_KEEP:]
        ratings = [float(h.get("rating", 0)) for h in hist if h.get("rating")]
        out = {
            "history": hist,
            "count": len(hist),
            "best": max(ratings) if ratings else None,
            "current": ratings[-1] if ratings else None,
            "wins": sum(1 for h in hist if h.get("result") == "win"),
            "losses": sum(1 for h in hist if h.get("result") == "loss"),
            "draws": sum(1 for h in hist if h.get("result") == "draw"),
        }
        out["ok"] = True
        tmp = RATING_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        tmp.replace(RATING_FILE)
    return out


def choose_move(fen: str, label: str) -> dict:
    ctl = controller()
    ctl.reload_if_changed()
    board = chess.Board(fen)
    label = label if label in UA_LABELS else "club"
    depth, time_limit, noise = UA_LABELS[label]
    # niveis baixos jogam mais rapido; niveis altos ganham profundidade extra com o nivel
    if label == "expert":
        depth = min(depth + max(0, ctl.model.level() - 3), 5)
    from engine.search import Searcher

    started = time.time()
    searcher = Searcher(ctl.model, time_limit=time_limit, max_depth=depth)
    res = searcher.search(board, depth=depth, time_limit=time_limit, randomness=noise)
    move = res.move.uci() if res.move else None
    if move is None or move not in [m.uci() for m in board.legal_moves]:
        legal = list(board.legal_moves)
        move = legal[0].uci() if legal else None
    return {
        "move": move,
        "score": round(float(res.score), 1),
        "depth": res.depth,
        "nodes": res.nodes,
        "timeMs": int((time.time() - started) * 1000),
        "label": label,
    }


def choose_move_rating(fen: str, rating) -> dict:
    """Escolhe o lance da IA usando o rating 100-2900 (Stockfish 19 real)."""
    try:
        r = int(float(rating))
    except (TypeError, ValueError):
        r = 1500
    r = max(stockfish_mod.RATING_MIN, min(stockfish_mod.RATING_MAX, r))
    if not stockfish_mod.find_stockfish():
        out = choose_move(fen, "master")
        out["rating"] = r
        out["opponentName"] = stockfish_mod.name_for_rating(r)
        return out
    try:
        res = stockfish_mod.choose_move_by_rating(fen, r)
    except Exception as exc:
        out = choose_move(fen, "club")
        out["engine"] = "Python fallback"
        out["error"] = str(exc)
        out["rating"] = r
        return out
    res["opponentName"] = stockfish_mod.name_for_rating(r)
    return res


def learn_from_game(payload: dict) -> dict:
    ctl = controller()
    moves = payload.get("moves") or []
    engine_color = chess.WHITE if payload.get("engine_color", "b") == "w" else chess.BLACK
    board = chess.Board()
    positions = [board.copy()]
    for uci in moves:
        try:
            mv = chess.Move.from_uci(str(uci))
        except ValueError:
            break
        if mv not in board.legal_moves:
            break
        board.push(mv)
        positions.append(board.copy())
    if not positions or board.outcome(claim_draw=True) is None:
        return {"learned": False, "reason": "partida sem resultado registravel"}
    with STATE_LOCK:
        msg = ctl.on_game_end(board, engine_color, positions)
    return {"learned": True, "message": msg, "status": status_payload()}


def _train_worker(games: int) -> None:
    ctl = controller()

    def on_game(done: int, result_white: float, model) -> None:
        with STATE_LOCK:
            TRAIN["games"] = int(done)
            TRAIN["last"] = {"games": int(done), "result_white": float(result_white), "level": model.level()}

    try:
        for _ in range(max(1, int(games))):
            with STATE_LOCK:
                if not TRAIN.get("running"):
                    break
            ctl.selfplay(games=1, minutes=None, verbose=False, on_game=on_game)
    except Exception as exc:  # pragma: no cover - defensive
        with STATE_LOCK:
            TRAIN["error"] = str(exc)
    finally:
        with STATE_LOCK:
            TRAIN["running"] = False


def start_training(games: int = 5) -> dict:
    with STATE_LOCK:
        if TRAIN["running"]:
            return {"started": False, "reason": "treino ja em andamento"}
        TRAIN.update({"running": True, "games": 0, "target": games, "last": None,
                      "started": time.time(), "error": None})
    t = threading.Thread(target=_train_worker, args=(games,), name="xadrezia-selfplay", daemon=True)
    t.start()
    return {"started": True}


def api_json(handler: BaseHTTPRequestHandler, obj: dict, code: int = 200) -> None:
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(data)


class Handler(BaseHTTPRequestHandler):
    server_version = "XadrezIA/4.0"

    # ---------------------------------------------------------------- helpers
    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            n = 0
        raw = self.rfile.read(n) if n > 0 else b"{}"
        try:
            return json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        if os.environ.get("XADREZIA_DEBUG"):
            super().log_message(fmt, *args)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        try:
            if path == "/api/ping":
                return api_json(self, {"ok": True, "name": "XadrezIA", "version": "4.0", "stockfish": bool(stockfish_mod.find_stockfish()), "stockfishVersion": stockfish_name()})
            if path == "/api/rating":
                return api_json(self, rating_payload())
            if path == "/api/eval":
                qs = urllib.parse.parse_qs(parsed.query)
                fen = (qs.get("fen") or [chess.STARTING_FEN])[0]
                try:
                    chess.Board(fen)
                except ValueError:
                    return api_json(self, {"ok": False, "error": "FEN invalido"}, 400)
                try:
                    depth = max(6, min(24, int((qs.get("depth") or ["12"])[0])))
                except ValueError:
                    depth = 12
                return api_json(self, eval_position(fen, depth=depth))
            if path == "/api/status":
                return api_json(self, status_payload())
            if path == "/api/train/status":
                return api_json(self, status_payload())
            self._static(path)
        except ConnectionAbortedError:
            pass
        except Exception as exc:  # pragma: no cover - defensive
            try:
                api_json(self, {"error": str(exc)}, 500)
            except OSError:
                pass

    def _static(self, path: str) -> None:
        rel = urllib.parse.unquote(path.lstrip("/")) or "index.html"
        if rel.endswith("/"):
            rel += "index.html"
        target = (FRONTEND / rel).resolve()
        try:
            target.relative_to(FRONTEND.resolve())
        except ValueError:
            target = FRONTEND.resolve() / "index.html"
        if not target.is_file():
            if "." in Path(rel).name:
                self.send_error(404, "Not found")
                return
            target = FRONTEND.resolve() / "index.html"
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if target.suffix == ".wasm":
            ctype = "application/wasm"
        elif target.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        elif target.suffix == ".mjs":
            ctype = "text/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".svg":
            ctype = "image/svg+xml"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        try:
            body = self._body()
            if path == "/api/move":
                fen = str(body.get("fen") or chess.STARTING_FEN)
                try:
                    chess.Board(fen)
                except ValueError:
                    return api_json(self, {"error": "FEN invalido"}, 400)
                label = str(body.get("label") or body.get("level") or "club")
                rating = body.get("rating")
                if isinstance(body.get("moves"), list):
                    board = chess.Board(fen)
                    engine_turn = body.get("engine_color") and board.turn == (chess.WHITE if body.get("engine_color") == "w" else chess.BLACK)
                    if not engine_turn:
                        return api_json(self, {"registered": True, "move": None, "status": status_payload()})
                    if rating is not None:
                        return api_json(self, choose_move_rating(fen, rating))
                    label = "master"
                if rating is not None:
                    return api_json(self, choose_move_rating(fen, rating))
                return api_json(self, choose_move(fen, label))
            if path == "/api/classify":
                fen = str(body.get("fen") or chess.STARTING_FEN)
                uci = str(body.get("uci") or "")
                try:
                    chess.Board(fen)
                except ValueError:
                    return api_json(self, {"ok": False, "error": "FEN invalido"}, 400)
                try:
                    depth = max(6, min(16, int(body.get("depth", 10) or 10)))
                except (TypeError, ValueError):
                    depth = 10
                if not stockfish_mod.find_stockfish():
                    return api_json(self, {"ok": False, "error": "Stockfish nao encontrado"})
                try:
                    res = stockfish_mod.classify_played_uci(fen, uci, depth=depth)
                except Exception as exc:
                    res = {"ok": False, "error": str(exc)}
                res["rating"] = None
                res.pop("rating", None)
                return api_json(self, res)
            if path == "/api/rating":
                return api_json(self, record_rating(body if isinstance(body, dict) else {}))
            if path == "/api/eval":
                fen = str(body.get("fen") or chess.STARTING_FEN)
                try:
                    chess.Board(fen)
                except ValueError:
                    return api_json(self, {"ok": False, "error": "FEN invalido"}, 400)
                depth = max(6, min(24, int(body.get("depth", 12) or 12)))
                return api_json(self, eval_position(fen, depth=depth))
            if path == "/api/analyze":
                fen = str(body.get("fen") or chess.STARTING_FEN)
                moves = body.get("moves") or []
                try:
                    chess.Board(fen)
                except ValueError:
                    return api_json(self, {"ok": False, "error": "FEN invalido"}, 400)
                if not isinstance(moves, list):
                    return api_json(self, {"ok": False, "error": "moves invalido"}, 400)
                depth = max(6, min(18, int(body.get("depth", 12) or 12)))
                return api_json(self, analyze_game(fen, [str(m) for m in moves], depth=depth))
            if path == "/api/game/end":
                return api_json(self, learn_from_game(body))
            if path == "/api/train/start":
                return api_json(self, start_training(int(body.get("games", 5) or 5)))
            if path == "/api/train/stop":
                with STATE_LOCK:
                    TRAIN["running"] = False
                return api_json(self, {"stopped": True, **status_payload()})
            if path == "/api/benchmark":
                n = max(1, min(20, int(body.get("games", 4) or 4)))
                return api_json(self, controller().benchmark(n))
            if path == "/api/quit":
                import threading as _t

                _t.Timer(0.4, self.server.shutdown).start()
                _t.Timer(0.6, SF_POOL.close).start()
                return api_json(self, {"bye": True})
            return api_json(self, {"error": "endpoint desconhecido"}, 404)
        except (BrokenPipeError, ConnectionAbortedError):
            pass
        except Exception as exc:  # pragma: no cover
            try:
                api_json(self, {"error": str(exc)}, 500)
            except OSError:
                pass


def _find_edge() -> str | None:
    for cand in (
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)") + r"\Microsoft\Edge\Application\msedge.exe",
        os.environ.get("ProgramFiles", r"C:\Program Files") + r"\Microsoft\Edge\Application\msedge.exe",
        os.environ.get("ProgramFiles", r"C:\Program Files") + r"\Google\Chrome\Application\chrome.exe",
    ):
        if os.path.isfile(cand):
            return cand
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Xadrez IA - servidor local")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default=HOST)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args(argv)

    url = f"http://{args.host}:{args.port}/"
    try:
        srv = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError:
        # Ja existe um Xadrez IA rodando nesta porta: so abre a janela e sai.
        if not args.no_browser:
            import subprocess
            import webbrowser

            edge = _find_edge()
            if edge and os.environ.get("XADREZIA_TAB", "0") != "1":
                subprocess.Popen([edge, f"--app={url}", "--window-size=1400,900"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                webbrowser.open(url)
        return 0
    srv.daemon_threads = True
    print(f"Xadrez IA disponivel em {url}", flush=True)
    if not args.no_browser:
        try:
            import subprocess
            import webbrowser

            edge = _find_edge()
            if edge and os.environ.get("XADREZIA_TAB", "0") != "1":
                subprocess.Popen([edge, f"--app={url}", "--window-size=1400,900"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

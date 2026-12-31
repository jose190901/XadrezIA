"""Servidor local do Xadrez IA (Python).

Serve a interface (frontend/) e expoe a API usada pelo jogo:

    GET  /api/status            estado do modelo aprendido (nivel, jogos, pesos)
    POST /api/move              {"fen": "...", "label": "club"|"novice"|...} -> lance da IA python
    POST /api/game/end          {"moves": ["e2e4", ...], "engine_color": "w"|"b"} -> aprende com a partida
    POST /api/train/start       {"games": n} inicia self-play em segundo plano
    POST /api/train/stop        interrompe o self-play
    GET  /api/train/status      progresso do self-play (jogos, ultimo resultado)
    POST /api/benchmark         mede a forca atual contra jogadas aleatorias

Roda totalmente offline, em 127.0.0.1. Uso:
    python -m server.app --port 8765 [--no-browser]
"""
from __future__ import annotations

import argparse
import json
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
        "version": "2.0",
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
        "modelPath": str(m.path) if m.path else None,
        "updatedAt": time.time(),
    }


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
    server_version = "XadrezIA/2.0"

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
                return api_json(self, {"ok": True, "name": "XadrezIA", "version": "2.0"})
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
                # sync do jogo (moves presente): so responde com lance para os niveis altos; quem pensa e o WASM
                if isinstance(body.get("moves"), list):
                    board = chess.Board(fen)
                    engine_turn = body.get("engine_color") and board.turn == (chess.WHITE if body.get("engine_color") == "w" else chess.BLACK)
                    if not engine_turn:
                        return api_json(self, {"registered": True, "move": None, "status": status_payload()})
                    label = "master"
                return api_json(self, choose_move(fen, label))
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

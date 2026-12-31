"""Integracao com Stockfish (UCI) para avaliacao em tempo real e analise de partidas.

Stockfish e um motor GPLv3 e fica em engines/stockfish/. O cerebro que evolui
continua sendo o XadrezIA (Rust/Python); o Stockfish e usado como juiz externo
de posicao, como os sites de xadrez fazem.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STOCKFISH_DIR = ROOT / "engines" / "stockfish"
MATE_CP = 100000


def find_stockfish() -> str | None:
    env = os.environ.get("XADREZIA_STOCKFISH", "").strip()
    if env and os.path.isfile(env):
        return env
    if STOCKFISH_DIR.is_dir():
        for cand in sorted(STOCKFISH_DIR.glob("stockfish*.exe")):
            return str(cand)
    for name in ("stockfish", "stockfish.exe"):
        found = shutil.which(name)
        if found:
            return found
    return None


class StockfishError(RuntimeError):
    pass


class Stockfish:
    """Um processo UCI; nao e thread-safe, use uma instancia por thread."""

    def __init__(self, path: str | None = None, threads: int = 1, hash_mb: int = 64):
        self.path = path or find_stockfish()
        if not self.path:
            raise StockfishError("stockfish nao encontrado")
        kw = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                  text=True, bufsize=1, encoding="utf-8", errors="replace")
        if os.name == "nt":
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen([self.path], **kw)
        self.name = "Stockfish"
        try:
            self._send("uci")
            for line in self._until("uciok"):
                if line.startswith("id name "):
                    self.name = line[len("id name "):].strip()
            self._setoption("Threads", threads)
            self._setoption("Hash", hash_mb)
            self._send("isready")
            self._until("readyok")
        except Exception:
            self.close()
            raise

    # ------------------------------------------------------------- E/S basica
    def _send(self, cmd: str) -> None:
        if self.proc.poll() is not None:
            raise StockfishError("processo do Stockfish encerrou")
        self.proc.stdin.write(cmd + "\n")
        self.proc.stdin.flush()

    def _until(self, tag: str) -> list[str]:
        lines: list[str] = []
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise StockfishError("EOF do Stockfish")
            line = line.rstrip("\r\n")
            lines.append(line)
            if line.startswith(tag):
                return lines

    def _setoption(self, name: str, value) -> None:
        self._send(f"setoption name {name} value {value}")

    def new_game(self) -> None:
        self._send("ucinewgame")
        self._send("isready")
        self._until("readyok")

    # ------------------------------------------------------------- analise
    @staticmethod
    def _parse_info(lines: list[str]) -> dict:
        out = {"depth": None, "seldepth": None, "nodes": None, "cp": None, "mate": None, "pv": []}
        for line in lines:
            if not line.startswith("info ") or " score " not in line:
                continue
            parts = line.split()
            i = 1
            while i < len(parts):
                key = parts[i]
                if key in ("depth", "seldepth", "nodes") and i + 1 < len(parts):
                    try:
                        out[key] = int(parts[i + 1])
                    except ValueError:
                        pass
                    i += 2
                elif key == "score" and i + 2 < len(parts):
                    kind, val = parts[i + 1], parts[i + 2]
                    try:
                        n = int(val)
                    except ValueError:
                        n = 0
                    if kind == "cp":
                        out["cp"] = n
                    elif kind == "mate":
                        out["mate"] = n
                    i += 3
                elif key == "pv":
                    out["pv"] = parts[i + 1:]
                    break
                elif key in ("lowerbound", "upperbound"):
                    out["_bound"] = True
                    i += 1
                else:
                    i += 2
        return out

    def analyse(self, fen: str, depth: int = 16, time_ms: int | None = None) -> dict:
        self._send(f"position fen {fen}")
        if time_ms:
            self._send(f"go depth {int(depth)} movetime {int(time_ms)}")
        else:
            self._send(f"go depth {int(depth)}")
        lines = self._until("bestmove")
        last = lines[-1].split()
        best = last[1] if len(last) > 1 and last[1] not in ("(none)", "0000") else None
        info = self._parse_info(lines)
        turn = fen_turn(fen)
        if info.get("mate") is not None:
            cp_for_mover = MATE_CP if info["mate"] > 0 else -MATE_CP
            cp_cp = cp_for_mover
        else:
            cp_for_mover = int(info.get("cp") or 0)
            cp_cp = cp_for_mover
        out = {"fen": fen, **info, "best": best, "cp": cp_cp}
        out["whiteCp"] = cp_for_mover if turn == "w" else -cp_for_mover
        return out

    def close(self) -> None:
        try:
            if self.proc.poll() is None:
                self._send("quit")
                self.proc.wait(timeout=3)
        except Exception:
            pass
        finally:
            if self.proc.poll() is None:
                self.proc.kill()


def fen_turn(fen: str) -> str:
    parts = fen.split()
    return parts[1] if len(parts) > 1 and parts[1] in ("w", "b") else "w"


# ================================================================ avaliacao
class Pool:
    """Um processo Stockfish persistente protegido por lock (reaproveitado entre chamadas)."""

    def __init__(self):
        self._sf: Stockfish | None = None
        import threading

        self._lock = threading.Lock()

    def analyse(self, fen: str, depth: int = 16, time_ms: int | None = None) -> dict:
        with self._lock:
            if self._sf is None or self._sf.proc.poll() is not None:
                self._sf = Stockfish(hash_mb=128)
            return self._sf.analyse(fen, depth=depth, time_ms=time_ms)

    def name(self) -> str:
        with self._lock:
            if self._sf is None:
                self._sf = Stockfish(hash_mb=128)
            return self._sf.name

    def close(self) -> None:
        with self._lock:
            if self._sf is not None:
                self._sf.close()
                self._sf = None


def win_prob_white(white_cp: int) -> float:
    """Probabilidade (0..1) de as brancas vencerem, sigmoide estilo Lichess."""
    cp = max(-MATE_CP, min(MATE_CP, white_cp))
    if cp >= MATE_CP // 2:
        return 1.0
    if cp <= -MATE_CP // 2:
        return 0.0
    return 1.0 / (1.0 + pow(10.0, -cp / 360.0))


def accuracy_from_winloss(win_before: float, win_after: float) -> float:
    """Acuracia 0..100 de um lance (formula da Lichess: 100 = melhor lance)."""
    drop = max(0.0, win_before - win_after)
    acc = 103.1668 * pow(2.71828, -0.04354 * drop * 100.0) - 3.1669
    return max(0.0, min(100.0, acc))


def classify_move(winloss: float) -> str:
    """Classificacao tipo chess.com a partir da queda de win% (0..100 pontos percentuais)."""
    if winloss < 2:
        return "best"
    if winloss < 5:
        return "excellent"
    if winloss < 10:
        return "good"
    if winloss < 20:
        return "inaccuracy"
    if winloss < 40:
        return "mistake"
    return "blunder"


KINDS = ("best", "excellent", "good", "inaccuracy", "mistake", "blunder")


def review_moves(fens: list[str], ucis: list[str], evals_white: list[int],
                 bests: list[str | None]) -> list[dict]:
    """Classifica cada lance pela queda de win% entre posicao antes e depois."""
    import chess

    items: list[dict] = []
    for i, uci in enumerate(ucis):
        board = chess.Board(fens[i])
        try:
            san = board.san(chess.Move.from_uci(uci))
        except Exception:
            san = uci
        mover = "w" if board.turn == chess.WHITE else "b"
        sign = 1 if mover == "w" else -1
        cp_before = evals_white[i] * sign     # ponto de vista de quem move
        cp_after = evals_white[i + 1] * sign  # idem apos o lance (troca de lado compensa o sinal)
        wl = max(0.0, win_prob_white(cp_before) - win_prob_white(cp_after)) * 100.0
        legal = board.legal_moves.count()
        kind = "best" if legal == 1 else classify_move(wl)
        items.append({
            "index": i,
            "uci": uci,
            "san": san,
            "kind": kind,
            "loss": round(wl, 2),
            "evalAfter": round(cp_after / 100.0, 2),
            "evalWhite": round((evals_white[i + 1]) / 100.0, 2),
            "best": bests[i],
            "forced": legal == 1,
        })
    return items


def estimate_rating(accuracy: dict[str, float]) -> dict[str, int]:
    """Rating estimado 100..3000 a partir da acuracia (curva calibrada)."""
    out = {}
    for color in ("w", "b"):
        acc = max(0.0, min(100.0, accuracy.get(color, 0.0)))
        if acc <= 30:
            rating = 250 + 150 * (acc / 30.0)            # 0% -> 250, 30% -> 400 (iniciante)
        elif acc <= 75:
            rating = 400 + 1300 * ((acc - 30) / 45.0) ** 1.15  # 75% -> 1700
        else:
            rating = 1700 + 1700 * ((acc - 75) / 25.0) ** 1.4  # 100% -> 3400
        out[color] = int(round(max(100, min(3400, rating))))
    return out


def finalize_review(san_list: list[str], items: list[dict], evals_white: list[int],
                    start_fen: str, meta: dict | None = None) -> dict:
    import chess

    board = chess.Board(start_fen)
    acc: dict[str, list[float]] = {"w": [], "b": []}
    counts = {"w": {k: 0 for k in KINDS}, "b": {k: 0 for k in KINDS}}
    for i, it in enumerate(items):
        mover = "w" if board.turn == chess.WHITE else "b"
        cp_before = evals_white[i] if mover == "w" else -evals_white[i]
        cp_after = evals_white[i + 1] if mover == "w" else -evals_white[i + 1]
        acc[mover].append(accuracy_from_winloss(win_prob_white(cp_before), win_prob_white(cp_after)))
        counts[mover][it["kind"]] += 1
        try:
            board.push(chess.Move.from_uci(it["uci"]))
        except Exception:
            break
    accuracy = {c: round(sum(acc[c]) / len(acc[c]), 1) if acc[c] else 0.0 for c in ("w", "b")}
    return {
        "ok": True,
        "engine": "Stockfish",
        "startFen": start_fen,
        "sans": san_list,
        "moves": items,
        "evals": [round(cp / 100.0, 2) if abs(cp) < MATE_CP else (99.0 if cp > 0 else -99.0) for cp in evals_white],
        "accuracy": accuracy,
        "counts": counts,
        "estimated": estimate_rating(accuracy),
        "meta": meta or {},
    }


def analyze_moves(fen: str, moves: list[str], depth: int = 12, time_ms: int | None = None) -> dict:
    """Analisa a partida lance a lance com o Stockfish."""
    import chess

    board = chess.Board(fen)
    sf = Stockfish()
    fens: list[str] = []
    evals_white: list[int] = []
    bests: list[str | None] = []
    san_list: list[str] = []
    used: list[str] = []
    try:
        sf.new_game()
        for uci in moves:
            mv = chess.Move.from_uci(uci)
            if mv not in board.legal_moves:
                break
            fens.append(board.fen())
            san_list.append(board.san(mv))
            used.append(uci)
            info = sf.analyse(board.fen(), depth=depth, time_ms=time_ms)
            evals_white.append(int(info["whiteCp"]))
            bests.append(info.get("best"))
            board.push(mv)
        info = sf.analyse(board.fen(), depth=depth, time_ms=time_ms)
        evals_white.append(int(info["whiteCp"]))
        name = sf.name
    finally:
        sf.close()
    items = review_moves(fens, used, evals_white, bests)
    res = finalize_review(san_list, items, evals_white, fen, {"depth": depth, "timeMs": time_ms})
    res["engine"] = name
    return res

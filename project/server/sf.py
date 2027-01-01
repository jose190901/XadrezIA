"""Integracao com Stockfish (UCI) - V4.

Stockfish (GPLv3, em engines/stockfish/) roda como processo externo e e usado como:
  * juiz de posicao (barra de vantagem em tempo real)
  * classificador de lances (símbolos na frente do lance, em tempo real)
  * adversario por rating 100..2900 (UCI_LimitStrength/UCI_Elo na faixa oficial
    1320..3190 e "Skill Level" + imprecisoes para ratings abaixo de 1320)
  * analista pos-partida (precisao, estimativa de rating, grafico)

O cerebro que evolui (Rust/WASM + Python) continua no XadrezIA.
"""
from __future__ import annotations

import math
import os
import random
import shutil
import subprocess
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STOCKFISH_DIR = ROOT / "engines" / "stockfish"
MATE_CP = 100000

RATING_MIN = 100
RATING_MAX = 2900
SF_ELO_MIN = 1320   # faixa oficial do UCI_Elo do Stockfish
SF_ELO_MAX = 3190

# símbolo (prefixo do lance), rótulo PT, cor  -- estilo chess.com
KIND_META: dict[str, tuple[str, str, str]] = {
    "brilliant":   ("!!", "Brilhante",  "#26c2a3"),
    "great":       ("!",  "Ótimo",      "#5c8bb0"),
    "best":        ("★",  "Melhor",     "#81b64c"),
    "excellent":   ("✓",  "Excelente",  "#95b776"),
    "good":        ("·",  "Bom",        "#a8b3a0"),
    "book":        ("☕",  "Teoria",     "#d6b48a"),
    "forced":      ("→",  "Forçado",    "#8f8c86"),
    "miss":        ("✕",  "Perdido",    "#ff7769"),
    "inaccuracy":  ("?!", "Imprecisão", "#f0b429"),
    "mistake":     ("?",  "Erro",       "#e07a2f"),
    "blunder":     ("??", "Erro grave", "#d9544d"),
}
KINDS = tuple(KIND_META)

# ------------------------------------------------------------------ teoria (book)
BOOK_LINES = [
    # Italian / Giuoco Piano
    "e4 e5 Nf3 Nc6 Bc4", "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4 exd4 cxd4 Bb4",
    "e4 e5 Nf3 Nc6 Bc4 Nf6 d3", "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5",
    "e4 e5 Nf3 Nc6 d3 Bc5 c3 Nf6", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7",
    # Ruy Lopez
    "e4 e5 Nf3 Nc6 Bb5 a6 Bxc6 dxc6", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 b5 Bb3 Bb7",
    "e4 e5 Nf3 Nc6 Bb5 Nf6", "e4 e5 Nf3 Nc6 Bb5 f5", "e4 e5 Nf3 Nc6 Bb5 Nd4",
    # Scotch
    "e4 e5 Nf3 Nc6 d4 exd4 Nxd4", "e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Nf6 Nxc6 bxc6 e5 Qe7",
    # King's Gambit
    "e4 e5 f4 exf4 Nf3", "e4 e5 f4 d5 exd5",
    # Four Knights
    "e4 e5 Nf3 Nc6 Nc3 Nf6 Bb5 Bb4", "e4 e5 Nf3 Nc6 Nc3 Nf6 d4 exd4",
    # Petroff
    "e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4", "e4 e5 Nf3 Nf6 d4",
    # Philidor / Latvian
    "e4 e5 Nf3 d6 d4 exd4 Nxd4 Nf6 Nc3", "e4 e5 Nf3 d6 Bc4 Be7",
    "e4 e5 Nf3 f5 Nxe5",
    # Sicilian
    "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6",
    "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 Nf6 Nc3 e5", "e4 c5 Nf3 e6 d4 cxd4 Nxd4 Nf6 Nc3",
    "e4 c5 Nf3 e6 d4 cxd4 Nxd4 a6", "e4 c5 Nf3 d6 Bb5+", "e4 c5 c3 Nf6 e5 Nd5 d4",
    "e4 c5 Nc3 Nc6 g3 g6 Bg2 Bg7", "e4 c5 b3",
    # French
    "e4 e6 d4 d5 Nc3 Nf6 e5 Nfd7", "e4 e6 d4 d5 Nc3 Bb4", "e4 e6 d4 d5 Nd2 c5",
    "e4 e6 d4 d5 e5 c5 c3 Nc6", "e4 e6 d4 d5 exd5 exd5 Nf3 Nf6",
    # Caro-Kann
    "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5", "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7",
    "e4 c6 d4 d5 e5 Bf5 Nf3 e6", "e4 c6 d4 d5 exd5 cxd5 c4 Nf6 Nc3 e6",
    "e4 c6 d4 d5 Nd2 dxe4 Nxe4 Nf6",
    # Pirc / Modern / Alekhine
    "e4 d6 d4 Nf6 Nc3 g6 Nf3 Bg7", "e4 d6 d4 Nf6 Nc3 g6 f4", "e4 d6 d4 g6 Nc3 Bg7",
    "e4 g6 d4 Bg7 Nc3 d6", "e4 Nf6 e5 Nd5 d4 d6 Nf3",
    # Scandinavian
    "e4 d5 exd5 Qxd5 Nc3 Qa5 d4 Nf6 Nf3 c6",
    # Nimzowitsch
    "e4 Nc6 d4 d5 Nc3",
    # 1.d4
    "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7", "d4 d5 c4 e6 Nc3 Nf6 Nf3 c5",
    "d4 d5 c4 e6 Nc3 Nf6 e3", "d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 a4 Bf5",
    "d4 d5 c4 dxc4 Nf3 Nf6 e3 e6 Bxc4 c5", "d4 d5 c4 c6 Nc3 Nf6 Bg5",
    "d4 d5 c4 e6 Nd2", "d4 d5 Nf3 Nf6 e3 e6 Bd3 c5 c3 Nc6",
    "d4 d5 Nf3 Nf6 c4 e6 Nc3", "d4 d5 c4 Nf6 Nc3 e6 Nf3", "d4 d5 c4 Nf6 cxd5",
    # Gruenfeld / King's Indian / Benoni / Dutch / Benko
    "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 Nf3 O-O", "d4 Nf6 c4 g6 Nc3 d5 cxd5 Nxd5 e4 Nxc3",
    "d4 Nf6 c4 g6 Nf3 Bg7 g3 O-O Bg2 d6", "d4 Nf6 c4 c5 d5 e6 Nc3 exd5 cxd5 d6 e4",
    "d4 Nf6 c4 e6 Nc3 Bb4 e3 O-O Bd3 d5 Nf3 c5",
    "d4 Nf6 c4 e6 Nf3 Bb4+ Bd2", "d4 Nf6 c4 e6 Nf3 d5 Nc3", "d4 Nf6 Nf3 e6 c4 Bb4+",
    "d4 Nf6 c4 e6 g3 d5 Bg2", "d4 f5 g3 Nf6 Bg2 g6", "d4 f5 c4 Nf6 Nc3 e6",
    "d4 Nf6 c4 e6 Nc3 Bb4 Qc2", "d4 Nf6 Nf3 g6 c4 Bg7 Nc3 d5",
    # London / Torre / Colle / Trompowsky / English / Reti / Bird
    "d4 Nf6 Bf4 g6 Nf3 Bg7 e3 d6 c3", "d4 Nf6 Bf4 e6 e3 b6 Nf3 Bb7",
    "d4 Nf6 Bf4 d5 e3 c5 c3", "d4 d5 Bf4 c5 e3 Nc6 c3", "d4 e6 Nf3 Nf6 Bf4",
    "d4 c5 d5 Nf6 Nc3", "d4 c5 d5 e6 c4 exd5 cxd5", "d4 c5 c3 Nf6 Nf3",
    "d4 f5 Bg5", "d4 g6 c4 Bg7 Nc3 d6 e4", "d4 Nf6 Nf3 e6 g3 d5 Bg2",
    "d4 Nf6 c4 e6 Nc3 c5 d5 exd5 cxd5 d6 e4 g6",
    # Grand Prix etc.
    "c4 e5 Nc3 Nf6 g3 d5 cxd5 Nxd5 Bg2 Nb6", "c4 e5 Nc3 Nc6 g3 g6 Bg2 Bg7",
    "c4 c5 Nf3 Nf6 g3 d5 cxd5 Nxd5 Bg2 Nc6", "c4 c5 Nf3 Nf6 Nc3 e6 g3 d5",
    "c4 Nf6 Nc3 e6 e4 d5 e5 d4", "c4 Nf6 Nf3 e6 g3 d5 Bg2 Be7 O-O",
    "c4 Nf6 Nc3 g6 e4 d6 d4 Bg7", "c4 e6 Nc3 d5 d4 Nf6 Nf3 Be7 Bf4 O-O",
    "c4 f5 Nc3 Nf6 g3 e6 Bg2",
    "Nf3 d5 d4 Nf6 c4 e6 Nc3 Be7 Bf4 O-O", "Nf3 d5 g3 Nf6 Bg2 c6 O-O Bg4",
    "Nf3 d5 c4 e6 g3 Nf6 Bg2 Be7 O-O O-O d4 dxc4",
    "Nf3 Nf6 c4 g6 Nc3 d5 cxd5 Nxd5 g3", "Nf3 Nf6 c4 e6 g3 d5 Bg2 Be7 O-O",
    "Nf3 d5 b3 Nf6 Bb2 e6 e3 Be7",
    "Nf3 Nf6 g3 g6 Bg2 Bg7 O-O O-O d3 d6",
    "f4 d5 Nf3 Nf6 e3 g6 Be2 Bg7 O-O O-O",
    "g3 d5 Nf3 Nf6 Bg2 c6 d3 Bg4",
    "b3 d5 Bb2 Nf6 e3 e6 Bb5+ Bd7",
    "e3 e5 d4 exd4 exd4 d5 Nf3 Nf6",
]
_BOOK_CACHE: set[str] | None = None


def _book_set() -> set[str]:
    global _BOOK_CACHE
    if _BOOK_CACHE is None:
        s: set[str] = set()
        for line in BOOK_LINES:
            toks = line.split()
            for n in range(1, len(toks) + 1):
                s.add(" ".join(toks[:n]))
        _BOOK_CACHE = s
    return _BOOK_CACHE


def is_book_move(sans_so_far: list[str]) -> bool:
    """True se a sequencia de lances SAN (inclusive o ultimo) esta na teoria."""
    return " ".join(sans_so_far) in _book_set()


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
        self._multipv = 1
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

    def set_strength(self, elo: int | None = None, skill: int = 20) -> None:
        """Elo oficial do Stockfish (1320..3190) ou Skill Level (0..20) puro."""
        if elo is not None:
            elo = max(SF_ELO_MIN, min(SF_ELO_MAX, int(elo)))
            self._setoption("UCI_LimitStrength", "true")
            self._setoption("UCI_Elo", elo)
        else:
            self._setoption("UCI_LimitStrength", "false")
            self._setoption("Skill Level", max(0, min(20, int(skill))))

    def set_multipv(self, n: int) -> None:
        n = max(1, min(8, int(n)))
        if n != self._multipv:
            self._setoption("MultiPV", n)
            self._multipv = n
            self._send("isready")
            self._until("readyok")

    def set_threads(self, n: int) -> None:
        self._setoption("Threads", max(1, int(n)))
        self._send("isready")
        self._until("readyok")

    # ------------------------------------------------------------- analise
    @staticmethod
    def _parse_infos(lines: list[str], multipv: int = 1) -> list[dict]:
        """Extrai a ultima informacao completa de cada linha MultiPV."""
        best: dict[int, dict] = {}
        for line in lines:
            if not line.startswith("info ") or " score " not in line or " pv " not in line:
                if " score " not in line or not line.startswith("info "):
                    continue
            parts = line.split()
            idx = 1
            out = {"depth": None, "seldepth": None, "nodes": None, "cp": None, "mate": None,
                   "pv": [], "multipv": 1, "bound": False}
            while idx < len(parts):
                key = parts[idx]
                if key in ("lowerbound", "upperbound"):
                    out["bound"] = True
                    idx += 1
                elif key in ("depth", "seldepth", "nodes", "multipv") and idx + 1 < len(parts):
                    try:
                        out[key] = int(parts[idx + 1])
                    except ValueError:
                        pass
                    idx += 2
                elif key == "score" and idx + 2 < len(parts):
                    kind, val = parts[idx + 1], parts[idx + 2]
                    try:
                        n = int(val)
                    except ValueError:
                        n = 0
                    if kind == "cp":
                        out["cp"] = n
                    elif kind == "mate":
                        out["mate"] = n
                    idx += 3
                elif key == "pv":
                    out["pv"] = parts[idx + 1:]
                    break
                elif key in ("wdl", "nps", "hashfull", "tbhits", "currmove", "currmovenumber",
                             "time", "ebf", "refutation"):
                    idx += 2
                else:
                    idx += 1
            if not out["pv"]:
                continue
            if out.get("bound"):
                continue
            best[out.get("multipv") or 1] = out
        return [best[k] for k in sorted(best)]

    def analyse(self, fen: str, depth: int = 16, time_ms: int | None = None, multipv: int = 1) -> dict:
        multipv = max(1, min(8, int(multipv)))
        self.set_multipv(multipv)
        try:
            import chess as _ch
            _b = _ch.Board(fen)
            if _b.is_checkmate():
                # lado que vai mover esta em mate: perdeu
                mover_cp = -MATE_CP
                wc = mover_cp if _b.turn == _ch.WHITE else -mover_cp
                return {"fen": fen, "depth": 0, "seldepth": 0, "nodes": 0, "cp": mover_cp, "mate": -1,
                        "pv": [], "best": None, "whiteCp": wc,
                        "lines": [{"multipv": 1, "cp": mover_cp, "mate": -1, "pv": [], "best": None,
                                   "depth": 0, "seldepth": 0, "whiteCp": wc}]}
            if _b.is_stalemate() or _b.is_insufficient_material() or _b.is_repetition(3) or _b.halfmove_clock >= 100:
                return {"fen": fen, "depth": 0, "seldepth": 0, "nodes": 0, "cp": 0, "mate": None,
                        "pv": [], "best": None, "whiteCp": 0,
                        "lines": [{"multipv": 1, "cp": 0, "mate": None, "pv": [], "best": None,
                                   "depth": 0, "seldepth": 0, "whiteCp": 0}]}
        except Exception:
            pass
        self._send(f"position fen {fen}")
        if multipv == 1:
            cmd = f"go depth {int(depth)}" + (f" movetime {int(time_ms)}" if time_ms else "")
        else:
            cmd = f"go depth {int(depth)}" + (f" movetime {int(time_ms)}" if time_ms else "")
        self._send(cmd)
        lines = self._until("bestmove")
        last = lines[-1].split()
        best = last[1] if len(last) > 1 and last[1] not in ("(none)", "0000") else None
        infos = self._parse_infos(lines, multipv)
        turn = fen_turn(fen)
        sign = 1 if turn == "w" else -1

        def score_for_mover(raw: dict) -> tuple[int, int | None]:
            mate = raw.get("mate")
            if mate is not None:
                mv = int(mate)
                return (1 if mv > 0 else -1) * (MATE_CP - (abs(mv) - 1) * 10), mv
            return int(raw.get("cp") or 0), None

        result_lines: list[dict] = []
        for raw in infos:
            cp, mate = score_for_mover(raw)
            result_lines.append({
                "multipv": raw.get("multipv") or 1,
                "cp": cp,
                "mate": mate,
                "pv": raw.get("pv") or [],
                "best": (raw.get("pv") or [None])[0],
                "depth": raw.get("depth"),
                "seldepth": raw.get("seldepth"),
                "whiteCp": cp * sign,
            })
        if not result_lines:
            result_lines = [{"multipv": 1, "cp": 0, "mate": None, "pv": [], "best": best,
                             "depth": None, "seldepth": None, "whiteCp": 0}]
        # garante que a linha 1 use o bestmove anunciado pelo motor (mate encontrado no fim)
        if best and result_lines[0].get("best") != best and not result_lines[0]["pv"]:
            result_lines[0]["best"] = best
        top = result_lines[0]
        info = infos[0] if infos else {}
        return {
            "fen": fen,
            "depth": info.get("depth"),
            "seldepth": info.get("seldepth"),
            "nodes": info.get("nodes"),
            "cp": top["cp"],            # ponto de vista de quem move
            "mate": top["mate"],        # idem (None se nao ha mate forcado)
            "pv": top["pv"],
            "best": top["best"] or best,
            "whiteCp": top["whiteCp"],
            "lines": result_lines,
        }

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


# ================================================================ pool
class Pool:
    """Um processo Stockfish persistente protegido por lock (reaproveitado entre chamadas)."""

    def __init__(self):
        self._sf: Stockfish | None = None
        self._eval: Stockfish | None = None
        self._lock = threading.Lock()

    def _ensure(self) -> Stockfish:
        if self._sf is None or self._sf.proc.poll() is not None:
            self._sf = Stockfish(hash_mb=128)
        return self._sf

    def _ensure_eval(self) -> Stockfish:
        if self._eval is None or self._eval.proc.poll() is not None:
            self._eval = Stockfish(hash_mb=128, threads=2)
            self._eval.new_game()
            self._eval.set_strength(elo=None, skill=20)
        return self._eval

    def analyse(self, fen: str, depth: int = 16, time_ms: int | None = None, multipv: int = 1) -> dict:
        # processo separado do de jogar: a IA com Elo limitado nunca contamina a avaliacao
        with self._lock:
            sf = self._ensure_eval()
            return sf.analyse(fen, depth=depth, time_ms=time_ms, multipv=multipv)

    def name(self) -> str:
        with self._lock:
            return self._ensure().name

    def close(self) -> None:
        with self._lock:
            if self._sf is not None:
                self._sf.close()
                self._sf = None
            if self._eval is not None:
                self._eval.close()
                self._eval = None


# ================================================================ win% / precisao
def _clamp_score(cp: int) -> int:
    lim = MATE_CP - 5001
    return max(-lim, min(lim, int(cp)))


def win_prob(win_cp: int) -> float:
    """Probabilidade de vitoria (0..100) para o lado com vantagem `win_cp` (POV do jogador)."""
    cp = _clamp_score(win_cp)
    x = -0.00368208 * cp
    if x > 700:
        return 0.0
    if x < -700:
        return 100.0
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(x)) - 1.0)


def win_prob_white(white_cp: int) -> float:
    """0..1 (fracao) - usada pela barra de vantagem."""
    return win_prob(white_cp) / 100.0


def accuracy_from_winloss(win_before: float, win_after: float) -> float:
    """Precisao 0..100 do lance; win_before/win_after em fracao 0..1."""
    drop = max(0.0, win_before - win_after) * 100.0
    try:
        acc = 103.1668 * math.exp(-0.04354 * drop) - 3.1669
    except OverflowError:
        acc = 0.0
    return max(0.0, min(100.0, acc))


def classify_move(winloss: float) -> str:
    """Classificacao pela queda de win% (0..100 pontos percentuais)."""
    if winloss < 1:
        return "best"
    if winloss < 3:
        return "excellent"
    if winloss < 6:
        return "good"
    if winloss < 10:
        return "inaccuracy"
    if winloss < 20:
        return "mistake"
    return "blunder"


def kind_meta(kind: str) -> dict:
    sym, label, color = KIND_META.get(kind, ("·", "Bom", "#a8b3a0"))
    return {"symbol": sym, "label": label, "color": color}


# ================================================================ classificacao
def _pv_to_san(fen: str, pv: list[str]) -> list[str]:
    """Converte uma PV UCI em SAN (para mostrar a melhor continuacao)."""
    import chess
    board = chess.Board(fen)
    out: list[str] = []
    for u in pv[:16]:
        try:
            mv = chess.Move.from_uci(u)
            if mv not in board.legal_moves:
                break
            out.append(board.san(mv))
            board.push(mv)
        except Exception:
            break
    return out


def _is_sacrifice(board, mv) -> bool:
    """Lance que entrega material de forma nao forcada imediatamente (sacrificio)."""
    import chess
    piece = board.piece_at(mv.from_square)
    if piece is None or piece.piece_type not in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT):
        return False
    captured = board.piece_at(mv.to_square)
    gain = captured.piece_type if captured else 0
    b2 = board.copy(stack=False)
    b2.push(mv)
    # peca no destino e atacada por algo de menor valor e nao defendida o suficiente?
    target = b2.piece_at(mv.to_square)
    if target is None:
        return False
    attackers = b2.attackers(not target.color, mv.to_square)   # do lado adversario
    if not attackers:
        return False
    min_attacker_val = min(_VAL[b2.piece_at(s).piece_type] for s in attackers)
    defenders = b2.attackers(target.color, mv.to_square)
    min_def_val = min((_VAL[b2.piece_at(s).piece_type] for s in defenders), default=0)
    value = _VAL[piece.piece_type]
    return value - gain >= 2 and min_attacker_val < value and min_def_val <= gain + 0


_VAL = {1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 0}


def _is_missed_win(cp_before_mover: int, cp_after_mover: int) -> bool:
    """Estava ganhando (win% >= 90) e depois do lance deixou de ganhar (win% < 50)."""
    return win_prob(cp_before_mover) >= 90.0 and win_prob(cp_after_mover) < 50.0


def classify_played(board_fen: str, uci: str, info_before: dict, info_after: dict,
                    san_history: list[str] | None = None, depth: int | None = None,
                    final_move: bool = False) -> dict:
    """Classifica um lance ja jogado (tempo real ou pos-analise).

    info_before: analise da posicao ANTES do lance (MultiPV>=2), POV de quem move.
    info_after : analise da posicao DEPOIS do lance, POV de quem move (recalculado).
    """
    import chess

    board = chess.Board(board_fen)
    mv = chess.Move.from_uci(uci)
    san = board.san(mv)
    mover = board.turn
    sign = 1 if mover == chess.WHITE else -1

    # cp do ponto de vista de quem jogou
    cp_before = int(info_before.get("cp") or 0)          # POV de quem jogou
    # info_after vem no POV do lado que vai jogar agora (o adversario). O valor em
    # POV de quem jogou e o simetrico: -cp_after
    cp_after = -int(info_after.get("cp") or 0)           # POV de quem jogou
    # Se o lance jogado e uma das linhas MultiPV de valor equivalente, o cp apos
    # (POV de quem jogou) pode ser comparado com o cp dessa linha (evita falso erro
    # quando o Stockfish escolhe outra linha de mesmo valor no apos).
    _lines_pv = info_before.get("lines") or []
    _played_cp_before = cp_before
    for _ln in _lines_pv:
        if _ln.get("best") == uci and _ln.get("cp") is not None:
            _played_cp_before = int(_ln.get("cp") or 0)
            break
    wp_before = win_prob(_played_cp_before)
    wp_after = win_prob(cp_after)
    loss = max(0.0, wp_before - wp_after)
    acc = accuracy_from_winloss(wp_before / 100.0, wp_after / 100.0)

    lines = info_before.get("lines") or [{"cp": cp_before, "best": info_before.get("best"), "pv": info_before.get("pv") or []}]
    best_line = lines[0]
    best_uci = best_line.get("best") or info_before.get("best")
    legal = board.legal_moves.count()
    san_hist = list(san_history or []) + [san]
    # Lance jogado aparece na MultiPV do "antes" com valor equivalente ao melhor?
    # Com MultiPV>=5 o Stockfish lista variacoes empatadas; se o lance jogado esta
    # entre elas, a perda calculada ja e ~0 e ele merece "best". Um lance levemente
    # inferior mas ainda muito bom (cash <= 15) cai em excellent/good por perda.
    played_in_multipv = False
    played_line_cp = None
    for _ln in (info_before.get("lines") or []):
        if _ln.get("best") == uci and _ln.get("cp") is not None:
            played_in_multipv = True
            played_line_cp = int(_ln.get("cp") or 0)
            break
    # "Melhor": o lance e a primeira linha do Stockfish (o melhor da posicao).
    is_best = bool(best_uci) and uci == best_uci
    # "Excelente": lance que o Stockfish lista entre as melhores alternativas
    # (MultiPV) e que perde no maximo 15cp em relacao ao topo. Na pratica classifica
    # (ex: h2h3 no italiano) como lance muito bom, melhor que "Bom".
    _excellent_showcase = (
        bool(best_uci) and uci != best_uci and played_in_multipv
        and played_line_cp is not None
        and (int(best_line.get("cp") or cp_before) - played_line_cp) <= 15
    )

    if legal == 1:
        kind = "forced"
    elif is_book_move(san_hist):
        kind = "book"
    elif _excellent_showcase:
        kind = "excellent"
    elif uci == best_uci:
        # "great": melhor lance quando as alternativas sao claramente piores
        second_cp = None
        if len(lines) > 1 and lines[1].get("best") and lines[1].get("cp") is not None:
            second_cp = int(lines[1].get("cp") or 0)
            best_cp_play = cp_before
            for _ln in lines:
                if _ln.get("best") == uci and _ln.get("cp") is not None:
                    best_cp_play = int(_ln.get("cp") or 0)
                    break
            # alternativas empatadas (MultiPV) nao transformam o melhor lance em "great"
            kind = "great" if (best_cp_play - second_cp) >= 60 else "best"
        else:
            kind = "great"
    elif is_best:
        kind = "excellent"
    else:
        kind = classify_move(loss)

    if kind in ("best", "great") and is_best and _is_sacrifice(board, mv) and cp_after >= -50:
        kind = "brilliant"
    if kind in ("inaccuracy", "mistake", "blunder", "good", "excellent") and _is_missed_win(cp_before, cp_after):
        kind = "miss"
    if final_move and kind in ("inaccuracy", "mistake", "blunder"):
        # o ultimo lance que define o resultado nunca e punido como erro
        kind = "best" if is_best else "good"
    if final_move and kind == "great":
        kind = "best"

    meta = kind_meta(kind)
    best_san_list = _pv_to_san(board_fen, best_line.get("pv") or ([best_uci] if best_uci else []))
    gap = None
    if len(lines) > 1:
        gap = None
    ev_after_cp = cp_after
    wp_after_for_mover = wp_after
    return {
        "index": None,
        "uci": uci,
        "san": san,
        "kind": kind,
        "symbol": meta["symbol"],
        "label": meta["label"],
        "color": meta["color"],
        "loss": round(loss, 2),
        "accuracy": round(acc, 1),
        "evalAfter": round(ev_after_cp / 100.0, 2) if abs(ev_after_cp) < MATE_CP // 2 else (99.0 if ev_after_cp > 0 else -99.0),
        "evalAfterRaw": ev_after_cp,
        "evalWhite": round((ev_after_cp if mover == chess.WHITE else -ev_after_cp) / 100.0, 2) if abs(ev_after_cp) < MATE_CP // 2 else (99.0 if (ev_after_cp if mover == chess.WHITE else -ev_after_cp) > 0 else -99.0),
        "evalBefore": round((cp_before if mover == chess.WHITE else -cp_before) / 100.0, 2) if abs(cp_before) < MATE_CP // 2 else (99.0 if (cp_before if mover == chess.WHITE else -cp_before) > 0 else -99.0),
        "evalBeforeRaw": cp_before,
        "evalAfterRaw": cp_after,
        "evalBeforeWhiteRaw": cp_before if mover == chess.WHITE else -cp_before,
        "evalAfterWhiteRaw": cp_after if mover == chess.WHITE else -cp_after,

        "best": best_uci,
        "bestSan": " ".join(best_san_list[:4]) if best_san_list else (best_uci or ""),
        "gap": None,
        "forced": legal == 1 and kind == "forced",
        "depth": depth or info_before.get("depth"),
    }


def review_moves(fens: list[str], ucis: list[str], infos_before: list[dict], infos_after: list[dict]) -> list[dict]:
    """Classifica todos os lances de uma partida a partir das analises antes/depois."""
    import chess

    items: list[dict] = []
    sans: list[str] = []
    for i, uci in enumerate(ucis):
        it = classify_played(fens[i], uci, infos_before[i], infos_after[i], sans,
                             final_move=(i == len(ucis) - 1))
        it["index"] = i
        sans.append(it["san"])
        items.append(it)
    return items


# ------------------------------------------------------------------ rating estimado
# A precisao (%) satura em ~100% para qualquer jogador razoavel em partidas curtas,
# entao sozinha nao estima rating. O estimador usa a PERDA MEDIA em pontos de
# probabilidade de vitoria (win% antes - win% depois do lance jogado) por lado,
# com encolhimento bayesiano para uma partida finita (poucos lances = incerteza).
_LOSS_ANCHORS: list[tuple[float, int]] = [
    (0.05, 2900), (0.10, 2850), (0.20, 2700), (0.30, 2500), (0.45, 2300),
    (0.65, 2100), (0.90, 1900), (1.30, 1700), (1.80, 1500), (2.50, 1300),
    (3.40, 1120), (4.50, 930), (6.00, 760), (8.00, 600), (11.0, 470),
    (16.0, 360), (25.0, 270), (40.0, 220),
]
_RATING_PRIOR_LOSS = 1.80   # perda media "esperada" de uma partida generica
_RATING_PRIOR_WEIGHT = 2.0  # peso (em lances) dado ao prior


def rating_from_loss(mean_loss: float) -> int:
    """Converte perda media (win% por lance) em rating 100..2900."""
    xs = [a for a, _ in _LOSS_ANCHORS]
    ys = [r for _, r in _LOSS_ANCHORS]
    m = max(0.0, min(40.0, float(mean_loss)))
    if m <= xs[0]:
        return int(ys[0])
    for i in range(len(xs) - 1):
        if xs[i] <= m <= xs[i + 1]:
            t = (m - xs[i]) / (xs[i + 1] - xs[i])
            return int(round(ys[i] + (ys[i + 1] - ys[i]) * t))
    return int(ys[-1])


def estimate_rating(losses: dict[str, list[float]] | dict[str, float]) -> dict[str, int]:
    """Rating estimado 100..2900 por lado a partir das perdas (win%) por lance.

    Aceita lista de perdas por cor (formatos {"w":[..],"b":[..]}) ou a media ja
    agregada ({"w": media}). Lances de abertura/teoria e forcados chegam como 0.
    """
    out: dict[str, int] = {}
    for color in ("w", "b"):
        raw = losses.get(color, [])
        if isinstance(raw, (int, float)):
            vals = [float(raw)] if raw else []
        else:
            vals = [float(v) for v in raw]
        n = len(vals)
        if n == 0:
            out[color] = 250
            continue
        mean = (sum(vals) + _RATING_PRIOR_LOSS * _RATING_PRIOR_WEIGHT) / (n + _RATING_PRIOR_WEIGHT)
        out[color] = int(round(max(RATING_MIN, min(RATING_MAX, rating_from_loss(mean)))))
    return out


def finalize_review(san_list: list[str], items: list[dict], infos: list[dict],
                    start_fen: str, meta: dict | None = None) -> dict:
    """Monta o objeto de revisao: precisao por lado, contagem por tipo, evals em peoes."""
    import chess

    board = chess.Board(start_fen)
    acc: dict[str, list[float]] = {"w": [], "b": []}
    losses: dict[str, list[float]] = {"w": [], "b": []}
    counts = {"w": {k: 0 for k in KINDS}, "b": {k: 0 for k in KINDS}}
    evals: list[float] = []
    for inf in infos:
        wc = int(inf.get("whiteCp") or 0)
        if abs(wc) >= MATE_CP // 2:
            evals.append(99.0 if wc > 0 else -99.0)
        else:
            evals.append(round(max(-99.0, min(99.0, wc / 100.0)), 2))
    if items:
        # evals consistentes (POV brancas): antes do lance 0 + depois de cada lance
        e2: list[float] = []
        if items[0].get("evalBeforeWhiteRaw") is not None:
            w0 = int(items[0]["evalBeforeWhiteRaw"])
            e2.append(99.0 if w0 > 0 else -99.0 if w0 < 0 else 0.0) if abs(w0) >= MATE_CP // 2 else e2.append(round(max(-99.0, min(99.0, w0 / 100.0)), 2))
        for it in items:
            w = it.get("evalAfterWhiteRaw")
            if w is None:
                break
            w = int(w)
            e2.append((99.0 if w > 0 else -99.0) if abs(w) >= MATE_CP // 2 else round(max(-99.0, min(99.0, w / 100.0)), 2))
        if len(e2) == len(items) + 1:
            evals = e2

    for i, it in enumerate(items):
        mover = "w" if board.turn == chess.WHITE else "b"
        # perda em pontos de win% do ponto de vista de quem jogou o lance i
        if it.get("evalBeforeRaw") is not None and it.get("evalAfterRaw") is not None:
            loss_pts = max(0.0, win_prob(int(it["evalBeforeRaw"])) - win_prob(int(it["evalAfterRaw"])))
        else:
            wb = win_prob_white(int(infos[i].get("whiteCp") or 0))
            wa = win_prob_white(int(infos[i + 1].get("whiteCp") or 0))
            loss_pts = max(0.0, (wa - wb) * 100.0) if mover == "b" else max(0.0, (wb - wa) * 100.0)
        try:
            a = 103.1668 * math.exp(-0.04354 * loss_pts) - 3.1669
        except OverflowError:
            a = 0.0
        a = max(0.0, min(100.0, a))
        if it["kind"] in ("book", "forced") or (it["loss"] < 1 and it["kind"] in ("best", "great", "brilliant")):
            a = 100.0
        acc[mover].append(a)
        if it["kind"] not in ("book", "forced"):
            losses[mover].append(loss_pts)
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
        "evals": evals,
        "evalsWhiteCp": ([int(items[0].get("evalBeforeWhiteRaw") or 0)] + [int(it.get("evalAfterWhiteRaw") or 0) for it in items]) if items and items[0].get("evalBeforeWhiteRaw") is not None else [int(inf.get("whiteCp") or 0) for inf in infos],
        "accuracy": accuracy,
        "counts": counts,
        "estimated": estimate_rating(losses),
        "meta": meta or {},
    }


def _analyse_position_for_review(sf: Stockfish, fen: str, depth: int, time_ms: int | None) -> dict:
    return sf.analyse(fen, depth=depth, time_ms=time_ms, multipv=2)


def analyze_moves(fen: str, moves: list[str], depth: int = 12, time_ms: int | None = None) -> dict:
    """Analisa a partida lance a lance com o Stockfish (MultiPV=2 para achar Brilhante/Otimo)."""
    import chess

    board = chess.Board(fen)
    sf = Stockfish()
    fens: list[str] = []
    infos_before: list[dict] = []
    infos_after: list[dict] = []
    san_list: list[str] = []
    used: list[str] = []
    name = sf.name
    try:
        sf.new_game()
        sf.set_strength(elo=None, skill=20)
        for uci in moves:
            mv = chess.Move.from_uci(uci)
            if mv not in board.legal_moves:
                break
            fens.append(board.fen())
            san_list.append(board.san(mv))
            used.append(uci)
            before = _analyse_position_for_review(sf, board.fen(), depth, time_ms)
            infos_before.append(before)
            board.push(mv)
            after = sf.analyse(board.fen(), depth=max(6, depth - 2), time_ms=time_ms, multipv=1)
            infos_after.append(after)
        final = sf.analyse(board.fen(), depth=max(6, depth - 2), time_ms=time_ms, multipv=1)
        name = sf.name
    finally:
        sf.close()
    if not used:
        # linha vazia: devolve a avaliacao da posicao inicial (usado para testar o motor)
        return {"ok": True, "engine": name, "startFen": fen, "sans": [], "moves": [],
                "evals": [round((int(infos_before[0].get("whiteCp") or 0)) / 100.0, 2) if abs(int(infos_before[0].get("whiteCp") or 0)) < MATE_CP // 2 else (99.0 if int(infos_before[0].get("whiteCp") or 0) > 0 else -99.0)] if infos_before else [0.0],
                "accuracy": {"w": 0.0, "b": 0.0},
                "counts": {"w": {k: 0 for k in KINDS}, "b": {k: 0 for k in KINDS}},
                "estimated": estimate_rating({"w": [], "b": []}),
                "meta": {"depth": depth, "timeMs": time_ms}}
    infos_after.append(final)
    items = review_moves(fens, used, infos_before, infos_after)
    # evals para o grafico (POV das brancas): usa o "whiteCp" do "depois" de cada lance
    infos_white = [dict(infos_before[0])] + [dict(x) for x in infos_after]
    # Recalcula de forma simples e segura para qualquer start_fen:
    import chess as _ch
    _b = _ch.Board(fen)
    info_list = [dict(infos_before[0])]
    for i, inf in enumerate(infos_after):
        cp_stm = int(inf.get("cp") or 0)
        d = dict(inf)
        turn_after = _b.turn  # quem move DEPOIS do lance i
        d["whiteCp"] = cp_stm if turn_after == _ch.WHITE else -cp_stm
        info_list.append(d)
        if i < len(used):
            _b.push(_ch.Move.from_uci(used[i]))
    res = finalize_review(san_list, items, info_list, fen, {"depth": depth, "timeMs": time_ms})
    res["engine"] = name
    return res


_CLASSIFY_LOCK = threading.Lock()
_classifiers: list[Stockfish] = []


def _classifier() -> Stockfish:
    """Processo Stockfish persistente e forte (hash 128MB) usado para classificar."""
    global _classifiers
    if _classifiers and _classifiers[-1].proc.poll() is None:
        return _classifiers[-1]
    sf = Stockfish(hash_mb=128, threads=1)
    try:
        sf.new_game()
        sf.set_strength(elo=None, skill=20)
        # busca deterministica: sem MultiPV e sem limite de tempo o Resultado e
        # reproduzivel, entao o mesmo lance recebe sempre o mesmo simbolo
    except Exception:
        pass
    _classifiers = [sf]
    return sf


CLASSIFY_TOP_N = 5


def _reanalyse_stronger(sf: Stockfish, fen: str, uci: str, depth: int, time_ms: int | None) -> tuple[dict, int]:
    """Se o lance joga fora a vantagem e a analise mais fraca o apontou como
    melhor (tatica profunda que nao apareceu), refaz mais fundo para confirmar."""
    strong_depth = min(22, depth + 6)
    before = _classify_before(sf, fen, uci, strong_depth, None)
    return before, strong_depth


def _classify_before(sf: Stockfish, fen: str, uci: str, depth: int, time_ms: int | None) -> dict:
    """Analise pre-lance com MultiPV que garante o lance jogado na lista.
    Comeca em CLASSIFY_TOP_N e sobe ate 8 se o lance nao aparecer (raro)."""
    best = _classify_analyse(sf, fen, depth, time_ms, CLASSIFY_TOP_N)
    lines = best.get("lines") or []
    if any((ln.get("best") == uci) for ln in lines):
        return best
    top = len(lines) + 2
    if top <= 8:
        wider = _classify_analyse(sf, fen, depth, time_ms, top)
        if any((ln.get("best") == uci) for ln in (wider.get("lines") or [])):
            return wider
    return best


def _classify_analyse(sf: Stockfish, fen: str, depth: int, time_ms: int | None, multipv: int) -> dict:
    """Analise usada SO para classificar; chamada com _CLASSIFY_LOCK ja adquirido.
    Nao mexe em UCI_LimitStrength: o classificador e um processo dedicado que nunca
    recebe UCI_Elo, entao o motor ja esta no nivel maximo (skill 20).
    Profundidade pura (sem limite de tempo) garante resultado reproduzivel; piso
    de 12 ply evita oscilacoes de horizonte de busca em meio-lance."""
    eff_depth = max(12, int(depth or 12))
    # Hash alinhado ao DTZ como no Lichess/Stockfish: sem isso a ordem das linhas da
    # MultiPV oscila de uma busca para outra e o mesmo lance muda de simbolo.
    try:
        sf._send("setoption name Clear Hash")
    except Exception:
        pass
    return sf.analyse(fen, depth=eff_depth, time_ms=None, multipv=multipv)


def classify_played_uci(fen: str, uci: str, depth: int = 12, time_ms: int | None = None) -> dict:
    """Classifica UM lance em tempo real (chamado logo apos o lance).

    Passos:
      1. antes do lance: Stockfish forte analisa com MultiPV (captura cp/best/PV do
         ponto de vista de quem vai jogar);
      2. depois do lance: analise na MESMA profundidade, com o mesmo processo. Usamos
         o `evaluate` pos-lance para o POV de quem jogou (o Stockfish pode escolher um
         lance igual ou melhor que o jogado - e o valor da posicao, nao do lance);
      3. o lance recebe simbolo conforme perda de chance de vitoria (win%).
    """
    import chess

    board = chess.Board(fen)
    try:
        mv = chess.Move.from_uci(uci)
    except Exception:
        return {"ok": False, "error": "lance invalido"}
    if mv not in board.legal_moves:
        return {"ok": False, "error": "lance ilegal"}
    name = None
    try:
        with _CLASSIFY_LOCK:
            sf = _classifier()
            try:
                before = _classify_before(sf, fen, uci, depth, time_ms)
            except Exception:
                sf.close()
                _classifiers.clear()
                sf = _classifier()
                before = _classify_before(sf, fen, uci, depth, time_ms)
            board.push(mv)
            over = board.is_game_over()
            played_legal = {m.uci() for m in chess.Board(fen).legal_moves}
            after = _classify_analyse(sf, board.fen(), depth, time_ms, 3)
            b_lines = before.get("lines") or []
            b_best = (b_lines[0].get("best") if b_lines else None) or before.get("best")
            b_cp = int(before.get("cp") or 0)
            a_cp_mover = -int(after.get("cp") or 0)
            if uci == b_best and (b_cp - a_cp_mover) >= 150 and depth < 16:
                before, depth = _reanalyse_stronger(sf, fen, uci, depth, time_ms)
                after = _classify_analyse(sf, board.fen(), depth, None, 1)
            name = sf.name
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    # O apos-lance vem no POV de quem vai jogar (adversario); classify_played
    # converte para o POV de quem jogou via "-cp". Aqui so normalizamos o caso de
    # empate: se o lance jogado e o melhor da posicao (ou esta entre os melhores
    # da MultiPV), a perda tem que ser 0 para nao punir variacoes equivalentes.
    after_for_mover = dict(after)
    cp_after_calc = -int(after.get("cp") or 0)          # POV de quem jogou
    try:
        b_cp = int(before.get("cp") or 0)
        best_moves = set()
        for line in (before.get("lines") or []):
            lb = line.get("best")
            if lb:
                best_moves.add(lb)
        pvs = before.get("multipv") or {}
        for line in pvs.values():
            lm = str(line).replace(",", " ").split()
            if lm and lm[0] in played_legal:
                best_moves.add(lm[0])
        # Empate COM o melhor (ou lance da MultiPV dentro de 8cp): a avaliacao pos-lance
        # passa a ser a da linha jogada, nao a do melhor lance alternativo.
        _played_line_cp = None
        _best_line_cp = int(before.get("cp") or 0)
        _first_best = ((before.get("lines") or [{}])[0]).get("best")
        for line in (before.get("lines") or []):
            if line.get("best") == uci and line.get("cp") is not None:
                _played_line_cp = int(line.get("cp") or 0)
                break
        _tie_cp = None
        if uci in best_moves or (uci in played_legal and b_cp - cp_after_calc <= 8):
            if _played_line_cp is not None and _first_best and uci != _first_best:
                _tie_cp = _played_line_cp
            elif uci == _first_best or not _first_best:
                _tie_cp = _best_line_cp
            elif _best_line_cp - cp_after_calc <= 8:
                _tie_cp = cp_after_calc
        if _tie_cp is not None:
            after_for_mover["cp"] = -_tie_cp
            cp_after_calc = _tie_cp
    except Exception:
        pass
    it = classify_played(fen, uci, before, after_for_mover, None, depth=depth, final_move=over)
    # evalAfter no POV de quem jogou (cp_after), evalWhite no POV das brancas
    import chess as _chess
    _b = _chess.Board(fen)
    mover_white = (_b.turn == _chess.WHITE)
    cp_after_mover = cp_after_calc
    if abs(cp_after_mover) >= MATE_CP // 2:
        it["evalAfter"] = 99.0 if cp_after_mover > 0 else -99.0
    else:
        it["evalAfter"] = round(cp_after_mover / 100.0, 2)
    wcp = cp_after_mover if mover_white else -cp_after_mover
    it["evalWhite"] = 99.0 if abs(wcp) >= MATE_CP // 2 and wcp > 0 else (-99.0 if abs(wcp) >= MATE_CP // 2 else round(wcp / 100.0, 2))
    it["ok"] = True
    it["engine"] = name
    it["fenAfter"] = board.fen()
    it["isCheck"] = board.is_check()
    it["gameOver"] = over
    it["best"] = before.get("best")
    it["depth"] = before.get("depth")
    # linha principal (PV) em SAN a partir da posicao jogada
    try:
        pv_uci = before.get("pv") or []
        it["pvSan"] = _pv_to_san(fen, pv_uci)
    except Exception:
        it["pvSan"] = []
    return it


# ================================================================ adversario por rating
def rating_to_profile(rating: int) -> dict:
    """Perfil do adversario para um rating de 100 a 2900 (forca real do Stockfish).

    * 1320..2900: UCI_LimitStrength + UCI_Elo = rating (faixa oficial do Stockfish).
    * 2300+: tambem pensa mais fundo (depth sobe ate 18) para nao parecer aleatorio.
    * 100..1299: abaixo do Elo minimo do Stockfish; usa Skill Level e probabilidade
      de escolher um lance "humano" menos preciso (imprecisao calibrada).
    """
    r = max(RATING_MIN, min(RATING_MAX, int(rating)))
    if r >= SF_ELO_MIN:
        if r >= 2300:
            depth = 16 if r < 2600 else 18
            time_ms = 900 if r < 2600 else 1400
            return {"rating": r, "elo": r, "skill": None, "depth": depth, "timeMs": time_ms,
                    "alternatives": 0, "altProb": 0.0, "multipv": 1, "full": True}
        depth = min(16, 8 + (r - SF_ELO_MIN) // 100)
        return {"rating": r, "elo": r, "skill": None, "depth": depth, "timeMs": 500,
                "alternatives": 0, "altProb": 0.0, "multipv": 1, "full": False}
    frac = (r - RATING_MIN) / float(SF_ELO_MIN - RATING_MIN)   # 0..1
    skill = int(round((frac ** 1.25) * 20))
    alt_prob = ((1.0 - frac) ** 1.8) * 0.85
    if r < 400:
        depth = 1
    elif r < 700:
        depth = 2
    elif r < 1000:
        depth = 4
    else:
        depth = 6
    time_ms = 260 if r < 700 else 420
    return {"rating": r, "elo": None, "skill": max(0, min(20, skill)), "depth": depth,
            "timeMs": time_ms, "alternatives": 5 if alt_prob > 0 else 0,
            "altProb": alt_prob, "multipv": 5 if alt_prob > 0 else 1, "full": False}


def choose_move_by_rating(fen: str, rating: int, pool: Pool | None = None) -> dict:
    """Escolhe um lance jogando com a forca do rating pedido (100..2900)."""
    import chess

    board = chess.Board(fen)
    if board.is_game_over():
        return {"move": None, "score": 0.0, "depth": 0, "pv": [], "pvSan": [], "timeMs": 0,
                "rating": int(rating), "engine": "Stockfish", "profile": rating_to_profile(rating)}
    prof = rating_to_profile(rating)
    sf = Stockfish(hash_mb=64)
    t0 = __import__("time").time()
    try:
        sf.new_game()
        if prof["elo"] is not None:
            sf.set_strength(elo=prof["elo"])
        else:
            sf.set_strength(elo=None, skill=prof["skill"])
        info = sf.analyse(fen, depth=prof["depth"], time_ms=prof["timeMs"], multipv=max(1, prof["multipv"]))
        name = sf.name
    finally:
        sf.close()
    elapsed = int((__import__("time").time() - t0) * 1000)
    lines = info.get("lines") or []
    chosen = info.get("best")
    if prof["alternatives"] > 1 and len(lines) > 1 and random.random() < prof["altProb"]:
        cands = [ln for ln in lines[1:prof["alternatives"]] if ln.get("best")]
        if cands:
            weights = [max(0.05, 1.0 / (1.0 + 0.04 * max(0, (int(lines[0].get("cp") or 0) - int(c.get("cp") or 0))))) for c in cands]
            chosen = random.choices(cands, weights=weights, k=1)[0]["best"]
    if not chosen:
        legal = list(board.legal_moves)
        chosen = random.choice(legal).uci() if legal else None
    return {
        "move": chosen,
        "score": round(int(info.get("whiteCp") or 0) / 100.0, 2),
        "depth": info.get("depth"),
        "pv": info.get("pv") or [],
        "pvSan": _pv_to_san(fen, info.get("pv") or []),
        "timeMs": elapsed,
        "rating": int(rating),
        "engine": name,
        "profile": prof,
    }


def name_for_rating(rating: int) -> str:
    """Nome/apelido do adversario conforme a faixa de rating."""
    r = int(rating)
    if r < 500:
        return "Iniciante"
    if r < 1000:
        return "Amador"
    if r < 1500:
        return "Intermediário"
    if r < 1900:
        return "Avançado"
    if r < 2300:
        return "Especialista"
    if r < 2700:
        return "Mestre"
    return "Grande Mestre"

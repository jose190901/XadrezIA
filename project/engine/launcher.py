"""Inicializador do Xadrez IA: escolhe entre interface grafica (padrao) e CLI.

Uso:
    python launcher.py            -> abre a janela do jogo
    python launcher.py --cli      -> jogo em modo texto
    python launcher.py --train    -> self-play em segundo plano (treino)
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Xadrez IA - jogo com IA que aprende")
    ap.add_argument("--cli", action="store_true", help="jogar em modo texto")
    ap.add_argument("--train", action="store_true", help="executar self-play (treino) em modo texto")
    ap.add_argument("--games", type=int, default=None)
    ap.add_argument("--minutes", type=float, default=None)
    args = ap.parse_args(argv)
    if args.train:
        from engine.roles import Controller, _log_jsonl

        ctl = Controller()
        print("Treinando por self-play... (Ctrl+C para parar)", flush=True)

        def on_game(done: int, result_white: float, model) -> None:
            _log_jsonl(
                "automation_runs.jsonl",
                {"ts": time.time(), "evento": "selfplay", "jogo": done,
                 "resultado": "brancas" if result_white == 1.0 else ("pretas" if result_white == 0.0 else "empate"),
                 "nivel": model.level(), "updates": model.updates, "pesos": [round(w, 2) for w in model.weights]},
            )

        try:
            res = ctl.selfplay(args.games, args.minutes, verbose=True, on_game=on_game)
            print("Resultado:", res, flush=True)
        except KeyboardInterrupt:
            ctl.save()
            print("\nTreino interrompido (modelo salvo).", flush=True)
        return 0
    if args.cli:
        from engine.cli import run_cli

        return run_cli()
    try:
        from gui.app import run_app

        return run_app()
    except Exception as exc:  # tkinter ausente / tela sem display
        print("Nao foi possivel abrir a interface grafica:", exc)
        print("Tentando modo texto...")
        from engine.cli import run_cli

        return run_cli()


if __name__ == "__main__":
    raise SystemExit(main())

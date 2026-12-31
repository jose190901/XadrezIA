"""Modo texto do Xadrez IA (caso a janela nao esteja disponivel).

Permite jogar partidas completas contra a IA que aprende. Lances em UCI
(ex.: e2e4, g1f3, e7e8q) ou 'sair'.
"""
from __future__ import annotations

import sys

import chess

from .roles import Controller


def _show(board: chess.Board, perspective: bool = True) -> None:
    print(board.unicode(invert_color=False, borders=True))


def run_cli() -> int:
    ctl = Controller()
    print(f"Xadrez IA - nivel {ctl.model.level()} | updates={ctl.model.updates}")
    board = chess.Board()
    positions = [board.copy(stack=True)]
    engine_color = chess.BLACK
    human_color = chess.WHITE
    print("Voce joga de brancas. Ex.: e2e4 (UCI). 'sair' encerra, 'dica' sugere lance, 'estado' mostra o modelo.")
    while not board.is_game_over(claim_draw=True):
        _show(board)
        if board.turn == human_color:
            try:
                text = input("Seu lance (UCI): ").strip().lower()
            except EOFError:
                print()
                return 0
            if text in ("sair", "quit", "exit"):
                print("Ate a proxima!")
                return 0
            if text == "estado":
                print(f"nivel={ctl.model.level()} updates={ctl.model.updates} pesos={[round(w,1) for w in ctl.model.weights]}")
                continue
            if text == "dica":
                mv = ctl.choose_move(board, think_time=0.4)
                print("Sugestao:", mv)
                continue
            try:
                move = chess.Move.from_uci(text)
            except ValueError:
                print("Lance invalido (use UCI, ex.: e2e4).")
                continue
            if move not in board.legal_moves:
                print("Lance ilegal.")
                continue
            board.push(move)
            positions.append(board.copy(stack=True))
        else:
            print("IA pensando...")
            ctl.reload_if_changed()
            move = ctl.choose_move(board)
            if move is None:
                break
            board.push(move)
            positions.append(board.copy(stack=True))
            print("IA joga:", move.uci())
    _show(board)
    print("Fim de jogo:", board.result(claim_draw=True))
    if board.outcome(claim_draw=True) is not None:
        ctl.reload_if_changed()
        msg = ctl.on_game_end(board, engine_color, positions)
        print(msg)
    print(f"Nivel {ctl.model.level()} | atualizacoes {ctl.model.updates}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_cli())

"""Interface grafica do Xadrez IA (Tkinter, 100% local)."""
from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import chess

from engine.roles import Controller

LIGHT = "#f0d9b5"
DARK = "#b58863"
HIGHLIGHT = "#f6f669"
LAST_MOVE = "#cdd26a"
SELECTED = "#7cb342"
CHECK_RED = "#e06666"
SEL_BORDER = "#2e7d32"
UNICODE = {
    (chess.PAWN, chess.WHITE): "♙", (chess.KNIGHT, chess.WHITE): "♘",
    (chess.BISHOP, chess.WHITE): "♗", (chess.ROOK, chess.WHITE): "♖",
    (chess.QUEEN, chess.WHITE): "♕", (chess.KING, chess.WHITE): "♔",
    (chess.PAWN, chess.BLACK): "♟", (chess.KNIGHT, chess.BLACK): "♞",
    (chess.BISHOP, chess.BLACK): "♝", (chess.ROOK, chess.BLACK): "♜",
    (chess.QUEEN, chess.BLACK): "♛", (chess.KING, chess.BLACK): "♚",
}
COLOR_LABEL = {chess.WHITE: "brancas", chess.BLACK: "pretas"}


class ChessApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Xadrez IA — jogo com IA que aprende")
        self.resizable(False, False)
        self.ctl = Controller()
        self.board = chess.Board()
        self.positions: list[chess.Board] = [self.board.copy(stack=True)]
        self.engine_color = chess.BLACK
        self.human_color = chess.WHITE
        self.selected: int | None = None
        self.legal_targets: set[int] = set()
        self.thinking = False
        self.engine_thread: threading.Thread | None = None
        self.last_move: chess.Move | None = None
        self.game_over = False
        self.square_size = 78
        self.board_px = self.square_size * 8
        self.flipped = False
        self._build_ui()
        self._refresh(redraw=True)

    # -------------------------------------------------------------- montagem
    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=10)
        root.grid(row=0, column=0, sticky="nsew")
        board_frame = ttk.Frame(root)
        board_frame.grid(row=0, column=0, rowspan=4, sticky="n")
        self.canvas = tk.Canvas(board_frame, width=self.board_px, height=self.board_px,
                                highlightthickness=0, bg=DARK)
        self.canvas.grid(row=0, column=0)
        self.canvas.bind("<Button-1>", self._on_click)

        side = ttk.Frame(root, padding=(12, 0, 0, 0))
        side.grid(row=0, column=1, sticky="nsew")
        self.status_lbl = tk.Label(side, text="", font=("Segoe UI", 11, "bold"), anchor="w", width=30)
        self.status_lbl.grid(row=0, column=0, sticky="w", pady=(0, 6))

        self.info_lbl = tk.Label(side, text="", font=("Segoe UI", 10), anchor="nw", justify="left", width=34)
        self.info_lbl.grid(row=1, column=0, sticky="w")

        self.progress = ttk.Progressbar(side, orient="horizontal", length=250, mode="determinate")
        self.progress.grid(row=2, column=0, sticky="w", pady=(6, 2))
        self.lvl_lbl = tk.Label(side, text="", font=("Segoe UI", 9), anchor="w", fg="#555")
        self.lvl_lbl.grid(row=3, column=0, sticky="w", pady=(0, 8))

        controls = ttk.LabelFrame(side, text="Controles", padding=6)
        controls.grid(row=4, column=0, sticky="ew")
        ttk.Button(controls, text="Nova partida (brancas)", command=lambda: self.new_game(chess.WHITE)).grid(row=0, column=0, sticky="ew", pady=2)
        ttk.Button(controls, text="Nova partida (pretas)", command=lambda: self.new_game(chess.BLACK)).grid(row=1, column=0, sticky="ew", pady=2)
        ttk.Button(controls, text="Desfazer lance", command=self.undo).grid(row=2, column=0, sticky="ew", pady=2)
        ttk.Button(controls, text="Girar tabuleiro", command=self.flip).grid(row=3, column=0, sticky="ew", pady=2)

        learn = ttk.LabelFrame(side, text="IA que aprende", padding=6)
        learn.grid(row=5, column=0, sticky="ew", pady=(8, 0))
        self.train_btn = ttk.Button(learn, text="Treinar agora (self-play)", command=self.train_in_background)
        self.train_btn.grid(row=0, column=0, sticky="ew", pady=2)
        self.reload_btn = ttk.Button(learn, text="Recarregar modelo", command=self.reload_model)
        self.reload_btn.grid(row=1, column=0, sticky="ew", pady=2)
        self.train_state = tk.Label(learn, text="", font=("Segoe UI", 9), anchor="w", justify="left", wraplength=240)
        self.train_state.grid(row=2, column=0, sticky="w", pady=(4, 0))

        self.moves_text = tk.Text(side, height=9, width=34, font=("Consolas", 9), state="disabled")
        self.moves_text.grid(row=6, column=0, sticky="ew", pady=(8, 0))

        self._trainer = None

    # ---------------------------------------------------------- regras / UI
    def new_game(self, human_color: chess.Color) -> None:
        if self.thinking:
            messagebox.showinfo("Aguarde", "A IA esta pensando...")
            return
        self.human_color = human_color
        self.engine_color = not human_color
        self.board = chess.Board()
        self.positions = [self.board.copy(stack=True)]
        self.selected = None
        self.legal_targets = set()
        self.last_move = None
        self.game_over = False
        self.flipped = human_color == chess.BLACK
        self._refresh(redraw=True)
        self._maybe_engine_move()

    def flip(self) -> None:
        self.flipped = not self.flipped
        self._refresh(redraw=True)

    def undo(self) -> None:
        if self.thinking:
            messagebox.showinfo("Aguarde", "A IA esta pensando...")
            return
        # desfaz o ultimo par (ia + humano) para voltar a vez do humano
        undone = 0
        while self.positions and undone < 2:
            if len(self.positions) <= 1:
                break
            self.positions.pop()
            self.board.pop()
            undone += 1
            if self.board.turn == self.human_color:
                break
        self.game_over = False
        self.last_move = self.board.peek() if self.board.move_stack else None
        self.selected = None
        self.legal_targets = set()
        self._refresh(redraw=True)

    def _on_click(self, event) -> None:
        if self.game_over or self.thinking:
            return
        if self.board.turn != self.human_color:
            return
        sq = self._event_to_square(event.x, event.y)
        if sq is None:
            return
        piece = self.board.piece_at(sq)
        if self.selected is not None and sq in self.legal_targets:
            self._push_human_move(self.selected, sq)
            return
        if piece and piece.color == self.human_color:
            self.selected = sq
            self.legal_targets = {m.to_square for m in self.board.legal_moves if m.from_square == sq}
            self._redraw()
        else:
            self.selected = None
            self.legal_targets = set()
            self._redraw()

    def _push_human_move(self, from_sq: int, to_sq: int) -> None:
        move = None
        for m in self.board.legal_moves:
            if m.from_square == from_sq and m.to_square == to_sq:
                # promocao: escolhe dama por padrao
                if m.promotion is not None and m.promotion != chess.QUEEN:
                    continue
                move = m
                break
        if move is None:
            return
        self.board.push(move)
        self.positions.append(self.board.copy(stack=True))
        self.last_move = move
        self.selected = None
        self.legal_targets = set()
        self._refresh(redraw=True)
        self._maybe_engine_move()

    def _maybe_engine_move(self) -> None:
        if self.game_over or self.board.turn != self.engine_color or self.board.is_game_over(claim_draw=True):
            if self.board.is_game_over(claim_draw=True):
                self._finish_game()
            return
        self.thinking = True
        self._refresh(redraw=True)
        board_snapshot = self.board.copy(stack=True)

        def worker() -> None:
            t0 = time.time()
            move = self.ctl.choose_move(board_snapshot)
            elapsed = time.time() - t0
            self.after(0, lambda: self._engine_done(move, elapsed))

        self.engine_thread = threading.Thread(target=worker, daemon=True)
        self.engine_thread.start()

    def _engine_done(self, move: chess.Move | None, elapsed: float) -> None:
        self.thinking = False
        if move is None or move not in self.board.legal_moves:
            legal = list(self.board.legal_moves)
            move = legal[0] if legal else None
        if move is not None and not self.game_over:
            self.board.push(move)
            self.positions.append(self.board.copy(stack=True))
            self.last_move = move
        if self.board.is_game_over(claim_draw=True):
            self._finish_game()
        self._refresh(redraw=True)

    def _finish_game(self) -> None:
        if self.game_over:
            return
        self.game_over = True
        outcome = self.board.outcome(claim_draw=True)
        if outcome is not None:
            msg = self.ctl.on_game_end(self.board, self.engine_color, self.positions)
            self.train_state.config(text=msg + f"\nNivel {self.ctl.model.level()} | updates {self.ctl.model.updates}")

    def reload_model(self) -> None:
        self.ctl.model.load()
        try:
            st = self.ctl.model_path.stat()
            self.ctl._model_mtime = (st.st_mtime_ns, st.st_size)
        except OSError:
            pass
        self.train_state.config(text="Modelo recarregado do disco.")
        self._refresh()

    def train_in_background(self) -> None:
        if self._trainer is not None and getattr(self._trainer, "running", False):
            self._trainer.request_stop()
            self.train_state.config(text="Parando treino...")
            return
        from engine.roles import Controller
        from engine.selfplay import SelfPlayTrainer
        # controlador proprio: a thread de treino nao disputa o modelo da partida
        trainer_ctl = Controller()
        if not trainer_ctl.acquire_train_lock():
            self.train_state.config(text="Ja existe um treino rodando (automacao ou outra janela).")
            return
        trainer_ctl.model.load()
        trainer = SelfPlayTrainer(trainer_ctl.model, time_per_move=0.05, max_depth=2, max_moves=80,
                                  log_path=self.ctl.log_path)
        self._trainer = trainer
        self.train_btn.config(text="Parar treino")
        self.train_state.config(text="Self-play rodando em segundo plano...")

        def on_game(done: int, result_white: float, model) -> None:
            # thread de fundo: nunca tocar em widgets do Tk daqui (usar after)
            trainer_ctl.save()
            level, updates = model.level(), model.updates
            try:
                self.after(0, lambda: self.train_state.config(
                    text=f"Self-play: {done} partidas | nivel {level} | updates {updates}"))
                self.after(0, self._refresh)
            except tk.TclError:
                pass

        def runner() -> None:
            try:
                trainer.train(games=None, minutes=1.0, verbose=False, on_game=on_game)
            finally:
                try:
                    trainer_ctl.save()
                except Exception:
                    pass
                trainer_ctl.release_train_lock()
                level, updates = trainer_ctl.model.level(), trainer_ctl.model.updates
                try:
                    self.after(0, lambda: (self.train_btn.config(text="Treinar agora (self-play)"),
                                           self.train_state.config(
                                               text=f"Treino pausado. Nivel {level} | updates {updates}"),
                                           self._refresh()))
                except tk.TclError:
                    pass

        threading.Thread(target=runner, daemon=True).start()

    # ------------------------------------------------------------- desenho
    def _event_to_square(self, x: int, y: int) -> int | None:
        col = x // self.square_size
        row = y // self.square_size
        if not (0 <= col <= 7 and 0 <= row <= 7):
            return None
        if self.flipped:
            file_idx = 7 - col
            rank_idx = row
        else:
            file_idx = col
            rank_idx = 7 - row
        return chess.square(file_idx, rank_idx)

    def _square_to_xy(self, sq: int) -> tuple[int, int]:
        f = chess.square_file(sq)
        r = chess.square_rank(sq)
        if self.flipped:
            col = 7 - f
            row = r
        else:
            col = f
            row = 7 - r
        return col * self.square_size, row * self.square_size

    def _redraw(self) -> None:
        c = self.canvas
        c.delete("all")
        ss = self.square_size
        for sq in range(64):
            x, y = self._square_to_xy(sq)
            f = chess.square_file(sq)
            r = chess.square_rank(sq)
            color = LIGHT if (f + r) % 2 == 1 else DARK
            if self.last_move and sq in (self.last_move.from_square, self.last_move.to_square):
                color = LAST_MOVE
            if sq == self.selected:
                color = SELECTED
            c.create_rectangle(x, y, x + ss, y + ss, fill=color, outline="")
            piece = self.board.piece_at(sq)
            if piece:
                glyph = UNICODE[(piece.piece_type, piece.color)]
                c.create_text(x + ss / 2, y + ss / 2, text=glyph, font=("Segoe UI Symbol", int(ss * 0.72)),
                              fill="#111111" if piece.color == chess.WHITE else "#202020")
            if sq in self.legal_targets:
                c.create_oval(x + ss / 2 - 8, y + ss / 2 - 8, x + ss / 2 + 8, y + ss / 2 + 8, fill="#388e3c", outline="")
            # coordenadas
            if (self.flipped and f == 7) or (not self.flipped and f == 0):
                c.create_text(x + 6, y + ss - 8, text="abcdefgh"[f], font=("Segoe UI", 8),
                              fill="#333333", anchor="w")
            if (self.flipped and r == 7) or (not self.flipped and r == 0):
                c.create_text(x + ss - 4, y + 10, text=str(r + 1), font=("Segoe UI", 8), fill="#333333", anchor="e")
        # xeque no rei
        if self.board.is_check():
            ksq = self.board.king(self.board.turn)
            if ksq is not None:
                x, y = self._square_to_xy(ksq)
                c.create_rectangle(x + 2, y + 2, x + ss - 2, y + ss - 2, outline=CHECK_RED, width=4)

    def _refresh(self, redraw: bool = False) -> None:
        if redraw:
            self._redraw()
        if self.ctl.reload_if_changed():
            self.train_state.config(text=f"Modelo atualizado: nivel {self.ctl.model.level()} | "
                                          f"{self.ctl.model.updates} atualizacoes")
        if self.game_over:
            res = self.board.result(claim_draw=True)
            if res == "1-0":
                text = "Fim: 1-0 (brancas venceram)"
            elif res == "0-1":
                text = "Fim: 0-1 (pretas venceram)"
            else:
                text = "Fim: empate"
            self.status_lbl.config(text=text)
        elif self.thinking:
            self.status_lbl.config(text="IA pensando...")
        elif self.board.is_check():
            self.status_lbl.config(text=f"Xeque! Vez das {COLOR_LABEL[self.board.turn]}")
        else:
            self.status_lbl.config(text=f"Vez das {COLOR_LABEL[self.board.turn]}")
        m = self.ctl.model
        self.info_lbl.config(
            text=(f"Nivel da IA: {m.level()}\n"
                  f"Atualizacoes: {m.updates}\n"
                  f"Partidas: {m.games_played} (IA {m.wins} | voce {m.losses} | empates {m.draws})\n"
                  f"Avaliacao atual: {m.evaluate_white(self.board) / 100:+.2f} peoes"))
        self.progress.config(value=int(m.level_progress() * 100))
        self.lvl_lbl.config(text=f"Progresso para o proximo nivel: {int(m.level_progress() * 100)}%")
        self._refresh_moves()

    def _refresh_moves(self) -> None:
        try:
            text = self.board.san
        except Exception:
            text = None
        # monta lista de lances em SAN
        b = chess.Board()
        parts: list[str] = []
        for i, mv in enumerate(self.board.move_stack):
            try:
                san = b.san(mv)
            except Exception:
                san = mv.uci()
            if i % 2 == 0:
                parts.append(f"{i // 2 + 1}. {san}")
            else:
                parts.append(san)
            b.push(mv)
        s = " ".join(parts)
        self.moves_text.config(state="normal")
        self.moves_text.delete("1.0", "end")
        self.moves_text.insert("1.0", s)
        self.moves_text.see("end")
        self.moves_text.config(state="disabled")


def run_app() -> int:
    app = ChessApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(run_app())

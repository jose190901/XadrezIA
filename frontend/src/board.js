// Representacao visual do tabuleiro: 64 casas, pecas Neo PNG, coordenadas,
// combinacao de arrastar e clicar, destaques de lance/check.

const FILES = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'];

export function parseFenBoard(fen) {
  const [placement, turn = 'w', castling = '', ep = '-', half = '0', full = '1'] = fen.split(' ');
  const board = {};
  let r = 7, f = 0;
  for (const ch of placement) {
    if (ch === '/') { r--; f = 0; continue; }
    if (ch >= '1' && ch <= '8') { f += Number(ch); continue; }
    const color = ch === ch.toUpperCase() ? 'w' : 'b';
    const type = ch.toLowerCase();
    board[FILES[f] + (r + 1)] = color + type;
    f++;
  }
  return { board, turn, castling, ep: ep === '-' ? null : ep, half: Number(half), full: Number(full) };
}

export function squareName(fileIndex, rankIndex) {
  return FILES[fileIndex] + (rankIndex + 1);
}

export function squareToIndex(sq) {
  return { file: FILES.indexOf(sq[0]), rank: Number(sq[1]) - 1 };
}

export class BoardView {
  constructor(el, opts = {}) {
    this.el = el;
    this.opts = opts;
    this.orientation = 'w';
    this.squares = new Map();
    this.build();
  }

  build() {
    this.el.innerHTML = '';
    const order = this.orderedSquares();
    for (const sq of order) {
      const { file, rank } = squareToIndex(sq);
      const isLight = (file + rank) % 2 === 1;
      const cell = document.createElement('div');
      cell.className = `sq ${isLight ? 'light' : 'dark'}`;
      cell.dataset.sq = sq;
      cell.setAttribute('role', 'gridcell');
      cell.tabIndex = -1;
      const piece = document.createElement('div');
      piece.className = 'piece';
      cell.appendChild(piece);
      // coordenadas nas bordas
      const showFile = (this.orientation === 'w' ? rank : 7 - rank) === (this.orientation === 'w' ? 0 : 7);
      const showRank = (this.orientation === 'w' ? file : 7 - file) === 0;
      if (showFile) {
        const c = document.createElement('span'); c.className = 'coord file'; c.textContent = FILES[file]; cell.appendChild(c);
      }
      if (showRank) {
        const c = document.createElement('span'); c.className = 'coord rank'; c.textContent = String(rank + 1); cell.appendChild(c);
      }
      const marker = document.createElement('span'); marker.className = 'marker'; cell.appendChild(marker);
      this.squares.set(sq, cell);
      this.el.appendChild(cell);
    }
  }

  orderedSquares() {
    const result = [];
    const ranks = this.orientation === 'w' ? [7, 6, 5, 4, 3, 2, 1, 0] : [0, 1, 2, 3, 4, 5, 6, 7];
    const files = this.orientation === 'w' ? [0, 1, 2, 3, 4, 5, 6, 7] : [7, 6, 5, 4, 3, 2, 1, 0];
    for (const r of ranks) for (const f of files) result.push(FILES[f] + (r + 1));
    return result;
  }

  setOrientation(orientation) {
    if (this.orientation === orientation) return;
    this.orientation = orientation;
    // preserva estado atual do DOM ao reconstruir
    const snapshot = new Map();
    for (const [sq, cell] of this.squares) {
      snapshot.set(sq, {
        piece: cell.querySelector('.piece')?.dataset.piece || null,
        classes: [...cell.classList].filter((c) => !['light', 'dark'].includes(c)),
      });
    }
    this.build();
    for (const [sq, snap] of snapshot) {
      const cell = this.squares.get(sq);
      if (!cell) continue;
      if (snap.piece) this.setPiece(sq, snap.piece);
      for (const c of snap.classes) cell.classList.add(c);
    }
  }

  setPiece(sq, code) {
    const cell = this.squares.get(sq);
    if (!cell) return;
    const piece = cell.querySelector('.piece');
    if (!code) {
      piece.style.backgroundImage = '';
      delete piece.dataset.piece;
      cell.removeAttribute('aria-label');
      return;
    }
    piece.style.backgroundImage = `url(assets/pieces/${code}.png)`;
    piece.dataset.piece = code;
    const names = { p: 'pe\u00e3o', n: 'cavalo', b: 'bispo', r: 'torre', q: 'dama', k: 'rei' };
    cell.setAttribute('aria-label', `${names[code[1]]} ${code[0] === 'w' ? 'branco' : 'preto'} em ${sq}`);
  }

  render(board) {
    for (const [sq, cell] of this.squares) {
      const code = board[sq] || null;
      const piece = cell.querySelector('.piece');
      if (!code) { piece.style.backgroundImage = ''; delete piece.dataset.piece; continue; }
      if (piece.dataset.piece !== code) {
        piece.style.backgroundImage = `url(assets/pieces/${code}.png)`;
        piece.dataset.piece = code;
      }
    }
  }

  clearHighlights() {
    for (const cell of this.squares.values()) {
      cell.classList.remove('selected', 'last', 'check', 'hint');
      const marker = cell.querySelector('.marker');
      if (marker) { marker.className = 'marker'; marker.innerHTML = ''; }
    }
  }

  setLastMove(from, to) {
    this.squares.get(from)?.classList.add('last');
    this.squares.get(to)?.classList.add('last');
  }

  setShowEval(show) {
    const bar = document.querySelector('.board-shell');
    if (bar) bar.classList.toggle('no-eval', !show);
    const ev = document.getElementById('evalBar');
    if (ev) ev.hidden = !show;
  }

  // Selecao da peca + bolinhas cinza translucidas (movimentos legais) e anel de captura.
  setSelected(sq) {
    if (!sq) return;
    this.squares.get(sq)?.classList.add('selected');
  }

  // moves: lista UCI (ex. "e2e4"); destinos com peca recebem anel, casas vazias recebem bolinha.
  setMoves(moves) {
    if (!moves || !moves.length) return;
    const seen = new Set();
    for (const uci of moves) {
      const to = uci.slice(2, 4);
      if (seen.has(to)) continue;
      seen.add(to);
      const cell = this.squares.get(to);
      if (!cell) continue;
      const marker = cell.querySelector('.marker');
      if (!marker) continue;
      const isCapture = Boolean(cell.querySelector('.piece')?.dataset.piece);
      marker.className = `marker ${isCapture ? 'ring' : 'dot'}`;
    }
  }

  setCheck(sq) {
    if (!sq) return;
    this.squares.get(sq)?.classList.add('check');
  }

  squareFromPoint(clientX, clientY) {
    const rect = this.el.getBoundingClientRect();
    const fx = (clientX - rect.left) / rect.width;
    const fy = (clientY - rect.top) / rect.height;
    if (fx < 0 || fx >= 1 || fy < 0 || fy >= 1) return null;
    let file = Math.floor(fx * 8);
    let rank = Math.floor(fy * 8);
    if (this.orientation === 'w') { file = Math.floor(fx * 8); rank = 7 - Math.floor(fy * 8); }
    else { file = 7 - Math.floor(fx * 8); rank = Math.floor(fy * 8); }
    return FILES[file] + (rank + 1);
  }
}

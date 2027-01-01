import { loadCore } from './wasm.js';
import { sound as sharedSound } from './sound.js';
import { BoardView } from './board.js';
import * as api from './api.js';

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const RATING_MIN = 100, RATING_MAX = 2900;
const RATING_BANDS = [
  [500, 'Iniciante', 'aprende os primeiros lances'],
  [1000, 'Amador', 'táticas simples e alguns erros'],
  [1500, 'Intermediário', 'jogo sólido de clube'],
  [1900, 'Avançado', 'tática forte e cálculo preciso'],
  [2300, 'Especialista', 'jogo de mestre'],
  [2700, 'Mestre', 'força de GM'],
  [99999, 'Grande Mestre', 'Stockfish 19 no máximo'],
];
const ratingName = (r) => { const v = clampRating(r); for (const b of RATING_BANDS) if (v < b[0]) return b[1]; return 'Grande Mestre'; };
const clampRating = (r) => Math.max(RATING_MIN, Math.min(RATING_MAX, Math.round((Number(r) || 1500) / 10) * 10));

// Metadados dos 11 símbolos de classificação (espelham server/sf.py KIND_META).
const KIND_META = {
  brilliant:  { symbol: '!!', label: 'Brilhante',   color: '#26c2a3', desc: 'sacrifício correto que muda o jogo' },
  great:      { symbol: '!',  label: 'Ótimo',      color: '#5c8bb0', desc: 'melhor lance quando a 2ª opção é muito pior' },
  best:       { symbol: '★', label: 'Melhor',     color: '#81b64c', desc: 'a primeira escolha do Stockfish' },
  excellent:  { symbol: '✓', label: 'Excelente',  color: '#95b776', desc: 'quase tão bom quanto o melhor' },
  good:       { symbol: '·', label: 'Bom',        color: '#a8b3a0', desc: 'lance sólido, perde pouco' },
  book:       { symbol: '☕', label: 'Teoria',     color: '#d6b48a', desc: 'abertura consagrada (livro)' },
  forced:     { symbol: '→', label: 'Forçado',    color: '#8f8c86', desc: 'era o único lance legal' },
  miss:       { symbol: '✕', label: 'Perdido',     color: '#ff7769', desc: 'deixou escapar uma vitória' },
  inaccuracy: { symbol: '!?', label: 'Imprecisão', color: '#f0b429', desc: 'perde entre 6% e 10% de chances' },
  mistake:    { symbol: '?',  label: 'Erro',        color: '#e07a2f', desc: 'perde entre 10% e 20% de chances' },
  blunder:    { symbol: '??', label: 'Erro grave',  color: '#d9544d', desc: 'perde mais de 20% de chances' },
};
const KIND_ORDER = ['brilliant', 'great', 'best', 'excellent', 'good', 'book', 'forced', 'miss', 'inaccuracy', 'mistake', 'blunder'];
const kindMeta = (k) => KIND_META[k] || { symbol: '', label: k || '', color: '#a8b3a0', desc: '' };
const symHtml = (k, cls = '') => { const m = KIND_META[k]; if (!m) return ''; return `<span class="sym k-${k} ${cls}" style="color:${m.color}" title="${esc(m.label)}">${esc(m.symbol)}</span>`; };

const $ = (id) => document.getElementById(id);
const SOUND_ON_ICON = "data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27%23ffffff%27 stroke-width=%272%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M11 5 6 9H2v6h4l5 4V5z%27 fill=%27%23ffffff%27 stroke=%27%23ffffff%27/%3E%3Cpath class=%27wave%27 d=%27M15.5 8.5a5 5 0 0 1 0 7%27/%3E%3Cpath class=%27wave%27 d=%27M19 5a10 10 0 0 1 0 14%27/%3E%3C/svg%3E";
const SOUND_OFF_ICON = "data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27%23ffffff%27 stroke-width=%272%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M11 5 6 9H2v6h4l5 4V5z%27 fill=%27%23ffffff%27 stroke=%27%23ffffff%27/%3E%3Cpath d=%27M23 9l-6 6M17 9l6 6%27 stroke=%27%23ef6b64%27/%3E%3C/svg%3E";
const START_TIME_MS = 10 * 60 * 1000;

class Game {
  constructor(core, sound) {
    this.core = core;
    this.sound = sound;
    this.board = new BoardView($('board'));
    this.moves = [];            // UCI
    this.promotionUi = null;    // {from, to}
    this.thinking = false;
    this.over = false;
    this.engineColor = 'b';
    this.playerColor = 'w';
    this.rating = 1500;          // rating da IA: 100..2900 (linha do tempo)
    this.result = null;
    this.hintMove = null;
    this.liveMarks = {};         // indice do lance -> {kind,symbol,label,color,...} (Stockfish em tempo real)
    this.arrows = [];            // setas do usuario (botao direito)
    this.liveInfo = null;        // ultima classificacao ao vivo
    this.clock = { w: START_TIME_MS, b: START_TIME_MS };
    this.timer = null;
    this.lastTick = 0;
    this.clockEnabled = true;
    // Preferencias (persistidas no navegador). Ultimo lance fica destacado; ao clicar
    // numa peca aparecem as bolinhas cinzas translucidas dos movimentos legais.
    let prefs = {};
    try { prefs = JSON.parse(localStorage.getItem('xa_prefs') || '{}') || {}; } catch (_) { prefs = {}; }
    this.showEval = prefs.showEval !== false;
    this.realtimeEval = prefs.realtimeEval !== false;
    if (prefs.sound === false) this.sound.enabled = false;
    this.showDots = prefs.showDots !== false;
    this._evalToken = 0;
    this.userRating = 1200;
    this.lastReview = null;
    this._fsWatcher = null;
    this.history = [];          // snapshots para "voltar"
    this.sessionId = 0;
    if (prefs.rating) this.rating = clampRating(prefs.rating);
    this.renderLegend();

    this.bindBoard();
    this.bindUi();
    this.renderAll();
    this.newGame({ flip: false, clock: true, color: 'w' });
  }

  savePrefs() {
    try { localStorage.setItem('xa_prefs', JSON.stringify({ sound: this.sound.enabled, showEval: this.showEval, realtimeEval: this.realtimeEval, showDots: this.showDots, rating: this.rating })); } catch (_) { /* ignora */ }
  }

  // ------------------------------------------------------------ estado
  async newGame({ flip = false, clock = true, color = 'w' } = {}) {
    this.sessionId++;
    const session = this.sessionId;
    this.thinking = false;
    this.engineRunning = false;
    this.hintMove = null;
    this.clockEnabled = clock;
    this.extraFen = null;
    this._stateKey = null;
    this.engineRunning = false;
    if (color === 'r' || flip) color = Math.random() < 0.5 ? 'w' : 'b';
    this.playerColor = color;
    this.engineColor = this.playerColor === 'w' ? 'b' : 'w';
    this.engineTurnColor = this.engineColor;
    this.moves = [];
    this.selected = null;
    this._stateCache = null;
    this.over = false;
    this.result = null;
    this.promotionUi = null;
    this.thinking = false;
    this.hintMove = null;
    this.liveMarks = {};
    this.arrows = [];
    this.liveInfo = null;
    this.updateLivePanel();
    this.clock = { w: START_TIME_MS, b: START_TIME_MS };
    this.board.setOrientation(this.playerColor);
    this.sound.play('game-start');
    this.refreshStatus();
    this.stopClock();
    $('modalResult').hidden = true;
    this.lastReview = null;
    const rv = $('resultReview');
    if (rv) { rv.hidden = true; rv.innerHTML = ''; }
    const ri = $('reviewInline');
    if (ri) ri.hidden = true;
    const rcard = document.querySelector('#modalResult .result-card');
    if (rcard) rcard.classList.remove('wide');
    this.applySettings();
    this.renderSoundIcon();
    this.renderAll();
    if (this.clockEnabled) this.startClock();
    // se a IA e branca, ela comeca
    if (this.state.turn === this.engineTurnColor) {
      await this.enginePlay(session);
    } else {
      this.syncServer();
    }
  }

  get state() {
    const ms = this.moves || [];
    const key = (this.extraFen || '') + '|' + ms.join(' ');
    if (this._stateKey === key && this._stateCache) return this._stateCache;
    this._stateKey = key;
    if (!this.extraFen) {
      const st = this.core.position(ms);
      this._stateCache = (!st || st.error) ? { fen: START_FEN, turn: 'w', legal: 0, check: false, mate: false, over: false, status: 'ongoing', moves: [] } : st;
      const c = this._stateCache;
      if (!c.turn) c.turn = (c.fen && c.fen.split(' ')[1]) || 'w';
      if (!Array.isArray(c.moves)) c.moves = [];
      c.mate = c.status === 'checkmate';
      c.over = c.status === 'checkmate' || c.status === 'stalemate' || c.status === 'draw';
      if (c.legal == null) c.legal = c.moves.length;
      return c;
    }
    const fen = this.replayFen(this.extraFen, ms);
    const moves = this.core.legalMoves(fen) || [];
    const check = this.isCheck(fen);
    this._stateCache = {
      fen, moves, check,
      mate: check && moves.length === 0,
      over: moves.length === 0,
      status: moves.length === 0 ? (check ? 'checkmate' : 'stalemate') : 'ongoing',
      turn: fen.split(' ')[1] === 'b' ? 'b' : 'w',
    };
    return this._stateCache;
  }

  // reaplica lances UCI numa FEN (puzzles e posicoes customizadas)
  replayFen(fen, moves) {
    const board = this.parseBoard(fen);
    const parts = fen.split(' ');
    let turn = parts[1] || 'w';
    let ep = parts[3] || '-';
    for (const mv of moves) {
      const from = mv.slice(0, 2), to = mv.slice(2, 4);
      const piece = board[from];
      if (piece) {
        delete board[from];
        if (piece[1] === 'k' && Math.abs(from.charCodeAt(0) - to.charCodeAt(0)) === 2) {
          const rank = from[1];
          if (to[0] === 'g') { board['f' + rank] = board['h' + rank]; delete board['h' + rank]; }
          if (to[0] === 'c') { board['d' + rank] = board['a' + rank]; delete board['a' + rank]; }
        }
        if (piece[1] === 'p' && from[0] !== to[0] && !board[to]) delete board[to[0] + from[1]];
        board[to] = piece[0] + (mv.length === 5 ? mv[4] : piece[1]);
        if (piece[1] === 'p' && Math.abs(from[1] - to[1]) === 2) ep = from[0] + ((Number(from[1]) + Number(to[1])) / 2);
        else ep = '-';
      }
      turn = turn === 'w' ? 'b' : 'w';
    }
    return `${this.boardToFen(board)} ${turn} - ${ep} 0 1`;
  }

  boardToFen(board) {
    const rows = [];
    for (let r = 8; r >= 1; r--) {
      let empty = 0, row = '';
      for (const f of 'abcdefgh') {
        const p = board[f + r];
        if (!p) { empty++; continue; }
        if (empty) { row += empty; empty = 0; }
        row += p[0] === 'w' ? p[1].toUpperCase() : p[1];
      }
      if (empty) row += empty;
      rows.push(row);
    }
    return rows.join('/');
  }

  isCheck(fen) {
    const board = this.parseBoard(fen);
    const turn = fen.split(' ')[1] === 'b' ? 'b' : 'w';
    let king = null;
    for (const [sq, p] of Object.entries(board)) if (p === turn + 'k') { king = sq; break; }
    if (!king) return false;
    const kf = king.charCodeAt(0) - 97, kr = Number(king[1]);
    const opp = turn === 'w' ? 'b' : 'w';
    const at = (f, r) => (f >= 0 && f < 8 && r >= 1 && r <= 8) ? board['abcdefgh'[f] + r] : null;
    for (const [df, dr] of [[1,2],[2,1],[2,-1],[1,-2],[-1,-2],[-2,-1],[-2,1],[-1,2]]) {
      if (at(kf + df, kr + dr) === opp + 'n') return true;
    }
    for (const [df, dr] of [[1,1],[1,-1],[-1,1],[-1,-1]]) {
      for (let i = 1; i < 8; i++) {
        const p = at(kf + df * i, kr + dr * i);
        if (!p) continue;
        if (p[0] === opp && (p[1] === 'b' || p[1] === 'q' || (p[1] === 'p' && i === 1 && dr === (opp === 'w' ? 1 : -1)))) return true;
        break;
      }
    }
    for (const [df, dr] of [[1,0],[-1,0],[0,1],[0,-1]]) {
      for (let i = 1; i < 8; i++) {
        const p = at(kf + df * i, kr + dr * i);
        if (!p) continue;
        if (p[0] === opp && (p[1] === 'r' || p[1] === 'q' || (p[1] === 'k' && i === 1))) return true;
        break;
      }
    }
    return false;
  }

  get turn() { return this.state.turn; }

  legalFrom(sq) {
    return this.state.moves.filter((m) => m.startsWith(sq));
  }

  // ------------------------------------------------------------ regras
  applyMove(uci) {
    if (this.over || this.thinking) return false;
    const st = this.state;
    if (!st.moves.includes(uci)) { this.sound.play('illegal'); return false; }
    this.arrows = [];
    this.hintMove = null;
    const beforeFen = st.fen;
    this.sessionId++;
    this.moves.push(uci);
    const session = this.sessionId;
    const idx = this.moves.length - 1;
    this.afterMove(uci, st);
    this.classifyLive(beforeFen, uci, idx, session);
    this.syncServer();
    this.maybeEngineTurn();
    return true;
  }

  // Classificacao em tempo real (Stockfish): busca o simbolo do lance assim que ele e jogado.
  async classifyLive(beforeFen, uci, idx, session) {
    if (!this.serverOnline) return;
    try {
      const r = await api.classifyMove({ fen: beforeFen, uci, depth: 10 });
      if (!r || !r.ok) return;
      if (idx >= this.moves.length || this.moves[idx] !== uci) return;
      this.liveMarks[idx] = { kind: r.kind, symbol: r.symbol, label: r.label, color: r.color, bestSan: r.bestSan, pvSan: r.pvSan, depth: r.depth, evals: r.evalWhite, loss: r.loss, accuracy: r.accuracy };
      this.liveInfo = { idx, ...this.liveMarks[idx], uci, san: r.san };
      this.updateLivePanel();
      this.renderMoves();
    } catch (_) { /* classificacao indisponivel */ }
  }

  updateLivePanel() {
    const info = this.liveInfo;
    const box = $('liveEvalBox');
    if (!box) return;
        $('liveEvalValue').textContent = info ? (info.evals != null ? (info.evals >= 0 ? '+' : '') + Number(info.evals).toFixed(2) : '—') : '—';
    if (info) {
      $('liveEvalMark').innerHTML = `${symHtml(info.kind)} ${esc(info.label || '')} ${esc(info.san || '')}`;
    } else $('liveEvalMark').textContent = '—';
    $('liveEvalBest').textContent = info && info.bestSan ? info.bestSan : '—';
    $('liveEvalPv').textContent = info && info.pvSan ? info.pvSan : '—';
    $('liveEvalDepth').textContent = info && info.depth ? `Stockfish d${info.depth}` : '—';
  }

  afterMove(uci, beforeState) {
    const fig = this.figureOutSound(uci, beforeState);
    const st = this.state;
    if (st.mate) this.sound.play('game-end');
    else if (st.check) this.sound.play('move-check');
    else this.sound.play(fig);
    this.flushPromotion(uci);
    this.renderAll();
    if (st.over) {
      this.finish(st);
    } else if (this.clockEnabled) {
      this.startClock();
    }
  }

  figureOutSound(uci, before) {
    const from = uci.slice(0, 2);
    const to = uci.slice(2, 4);
    const piece = this.pieceAt(before, from);
    const target = this.pieceAt(before, to);
    const isEngine = before.turn === this.engineColor;
    if (uci.length === 5) return 'promote';
    if (piece && piece[1] === 'k' && Math.abs(from.charCodeAt(0) - to.charCodeAt(0)) === 2) return 'castle';
    if (piece && piece[1] === 'p' && from[0] !== to[0] && !target) return 'capture';
    if (target) return 'capture';
    return isEngine ? 'move-opponent' : 'move-self';
  }

  pieceAt(state, sq) {
    const fen = state.fen;
    const rows = fen.split(' ')[0].split('/');
    const rank = 8 - Number(sq[1]);
    let file = 0;
    const idx = sq.charCodeAt(0) - 97;
    for (const ch of rows[rank] || '') {
      if (ch >= '1' && ch <= '8') { file += Number(ch); continue; }
      if (file === idx) return ch === ch.toUpperCase() ? 'w' + ch.toLowerCase() : 'b' + ch.toLowerCase();
      file++;
    }
    return null;
  }

  flushPromotion(uci) {
    this.promotionUi = null;
    $('promo').hidden = true;
  }

  // ------------------------------------------------------------ IA
  async maybeEngineTurn() {
    if (this.over || this.thinking) return;
    if (this.state.turn !== this.engineColor) return;
    const session = this.sessionId;
    await this.enginePlay(session);
  }

  wasmBest(fen, label) {
    const wasmLabel = label === 'master' ? 'master' : label;
    const time = label === 'random' ? 40 : label === 'novice' ? 150 : label === 'club' ? 500 : label === 'expert' ? 1200 : 2200;
    try {
      const res = this.core.search(fen, wasmLabel, time);
      if (res && res.move) return res.move;
      if (res && res.error) console.warn('WASM search:', res.error);
    } catch (err) {
      console.warn('WASM search falhou, usando fallback JS:', err);
    }
    return null;
  }

  async enginePlay(session) {
    if (this.over || this.engineRunning) return;
    this.engineRunning = true;
    this.thinking = true;
    this.refreshStatus();
    const started = performance.now();
    try {
      const st = this.state;
      let move = null;
      const label = this.rating >= 1900 ? 'master' : this.rating >= 1300 ? 'club' : 'novice';
      // A IA usa o Stockfish 19 com força calibrada pelo rating (100..2900) escolhido na linha do tempo.
      if (this.serverOnline) {
        const res = await api.engineMove(st.fen, this.rating);
        if (res && res.move) move = res.move;
      }
      if (!move) {
        move = this.wasmBest(st.fen, label);
        if (!move) console.warn('WASM sem lance para', label, st.fen);
      }
      if (!move) {
        const legal = st.moves;
        move = legal[Math.floor(Math.random() * legal.length)];
      }
      // pequena pausa estetica para o spinner aparecer
      const minDelay = this.rating < 600 ? 260 : this.rating < 1320 ? 320 : 420;
      const elapsed = performance.now() - started;
      if (elapsed < minDelay) await new Promise((r) => setTimeout(r, minDelay - elapsed));
      if (session !== this.sessionId || this.over) return;
      if (this.state.turn !== this.engineColor) return;
      if (!this.state.moves.includes(move)) {
        const legal = this.state.moves;
        move = legal[Math.floor(Math.random() * legal.length)];
      }
      const before = this.state;
      const beforeFen = before.fen;
      this.moves.push(move);
      this.classifyLive(beforeFen, move, this.moves.length - 1, session);
      const after = this.state;
      const piece = this.pieceAt(before, move.slice(0, 2));
      const target = this.pieceAt(before, move.slice(2, 4));
      if (after.mate) this.sound.play('game-end');
      else if (after.check) this.sound.play('move-check');
      else if (move.length === 5) this.sound.play('promote');
      else if (piece && piece[1] === 'k' && Math.abs(move.charCodeAt(0) - move.charCodeAt(2)) === 2) this.sound.play('castle');
      else if (target || (piece && piece[1] === 'p' && move[0] !== move[2] && !target)) this.sound.play('capture');
      else this.sound.play('move-opponent');
      this.renderAll();
      if (after.over) this.finish(after);
      else this.syncServer();
    } finally {
      this.engineRunning = false;
      this.thinking = false;
      this.refreshStatus();
    }
  }

  renderSoundIcon() {
    const btn = $('btnSound');
    const img = btn.querySelector('img');
    if (img) img.src = this.sound.enabled ? SOUND_ON_ICON : SOUND_OFF_ICON;
    btn.setAttribute('aria-pressed', String(!this.sound.enabled));
  }

  // ------------------------------------------------------------ UI
  bindUi() {
    $('btnNew').addEventListener('click', () => this.showModal('modalNew'));
    $('btnCancelNew').addEventListener('click', () => { $('modalNew').hidden = true; });
    $('btnStart').addEventListener('click', () => {
      let color = this.selectedColor();
      if (color === 'r') color = Math.random() < 0.5 ? 'w' : 'b';
      const flip = color === 'b';
      const clock = $('optClock').checked;
      $('modalNew').hidden = true;
      $('modalResult').hidden = true;
      this.newGame({ flip, clock, color });
    });
    $('btnFlip').addEventListener('click', () => {
      this.board.setOrientation(this.board.orientation === 'w' ? 'b' : 'w');
    });
    $('btnSound').addEventListener('click', () => {
      this.sound.enabled = !this.sound.enabled;
      this.renderSoundIcon();
      $('btnSound').setAttribute('aria-pressed', String(!this.sound.enabled));
      $('setSound').checked = this.sound.enabled;
      this.sound.unlock();
      if (this.sound.enabled) this.sound.play('move-self');
      this.savePrefs();
    });
    $('btnHint').addEventListener('click', () => this.hint());
    $('btnUndo').addEventListener('click', () => this.undo());
    $('btnResign').addEventListener('click', () => this.resign());
    $('btnCloseResult').addEventListener('click', () => { $('modalResult').hidden = true; });
    $('btnRematch').addEventListener('click', () => {
      $('modalResult').hidden = true;
      this.newGame({ flip: this.playerColor === 'b', clock: this.clockEnabled, color: this.playerColor });
    });
    $('btnSettings').addEventListener('click', () => {
      $('setSound').checked = this.sound.enabled;
      $('setEval').checked = this.showEval;
      if ($('setRealtimeEval')) $('setRealtimeEval').checked = this.realtimeEval;
      if ($('setDots')) $('setDots').checked = this.showDots;
      this.showModal('modalSettings');
    });
    $('btnSaveSettings').addEventListener('click', () => {
      this.sound.enabled = $('setSound').checked;
      this.showEval = $('setEval').checked;
      if ($('setRealtimeEval')) this.realtimeEval = $('setRealtimeEval').checked;
      if ($('setDots')) this.showDots = $('setDots').checked;
      this.savePrefs();
      this.applySettings();
      $('modalSettings').hidden = true;
      this.renderAll();
    });

    // linha do tempo de rating (slider 100..2900) no painel e no modal
    for (const id of ['ratingSlider', 'modalRating']) {
      const input = $(id);
      if (!input) continue;
      input.addEventListener('input', () => { this.paintRating(input.value, id === 'modalRating'); });
      input.addEventListener('change', () => { this.setRating(input.value); });
    }

    // cor
    $('sideSelect').addEventListener('click', (e) => {
      const btn = e.target.closest('button');
      if (!btn) return;
      for (const b of $('sideSelect').children) {
        b.classList.toggle('active', b === btn);
        b.setAttribute('aria-checked', String(b === btn));
      }
      $('optFlip').checked = btn.dataset.side === 'b';
    });

    // atalhos
    window.addEventListener('keydown', (e) => {
      if (e.target.matches('input, textarea')) return;
      if (e.key === 'n' || e.key === 'N') { if ($('modalNew').hidden) this.showModal('modalNew'); else $('modalNew').hidden = true; }
      else if (e.key === 'f' || e.key === 'F') this.board.setOrientation(this.board.orientation === 'w' ? 'b' : 'w');
      else if (e.key === 'h' || e.key === 'H') this.hint();
      else if (e.key === 'z' || e.key === 'Z') this.undo();
      else if (e.key === 'r' || e.key === 'R') this.resign();
      else if (e.key === 'Escape') {
        for (const id of ['modalNew', 'modalSettings', 'modalResult']) $(id).hidden = true;
        this.flushPromotion();
        this.clearSelection();
      }
    });

    // abas
    for (const btn of document.querySelectorAll('.side-item[data-view]')) {
      btn.addEventListener('click', () => {
        for (const b of document.querySelectorAll('.side-item[data-view]')) b.classList.toggle('active', b === btn);
        for (const v of document.querySelectorAll('.view')) v.classList.toggle('active', v.id === `view-${btn.dataset.view}`);
        if (btn.dataset.view === 'analysis') { this.renderLegend(); this.updateLivePanel(); }
        if (btn.dataset.view === 'engine') refreshEnginePanel();
        if (btn.dataset.view === 'progress') refreshProgress();
      });
    }
  }

  // Atualiza a linha do tempo (visual) com o rating escolhido.
  paintRating(r, modal = false) {
    const v = clampRating(r);
    const name = ratingName(v);
    const pct = ((v - RATING_MIN) / (RATING_MAX - RATING_MIN)) * 100;
    const set = (valId, nameId, fillId, sliderId) => {
      const val = $(valId), nm = $(nameId), fill = $(fillId), sl = $(sliderId);
      if (val) val.textContent = String(v);
      if (nm) { nm.textContent = name; nm.dataset.band = name; }
      if (fill) fill.style.width = `${pct.toFixed(1)}%`;
      if (sl) {
        sl.value = String(v);
        sl.style.setProperty('--pct', `${pct.toFixed(1)}%`);
        sl.setAttribute('aria-valuetext', `${v}, ${name}`);
      }
    };
    set('ratingValue', 'ratingName', 'ratingFill', 'ratingSlider');
    set('modalRatingValue', 'modalRatingName', 'modalRatingFill', 'modalRating');
    if (!modal && v !== this.rating) {
      // arrastando: antecipa o nome do oponente no cartao, sem reiniciar a partida ainda
      const top = $('playerTop'), bottom = $('playerBottom');
      const topIsEngine = this.engineColor === 'b';
      const engRating = topIsEngine ? top.querySelector('.player-rating') : bottom.querySelector('.player-rating');
      if (engRating) engRating.textContent = `${name} · ${v}`;
    }
  }

  setRating(newRating) {
    const r = clampRating(newRating);
    const changed = r !== this.rating;
    this.rating = r;
    this.savePrefs();
    this.paintRating(r);
    if (!changed) { this.updatePlayerCards(); return; }
    // mudou a forca: comeca uma nova partida contra o novo rating (como trocar de bot no chess.com)
    this.newGame({ flip: this.playerColor === 'b', clock: this.clockEnabled, color: this.playerColor });
  }

  renderLegend() {
    const grid = $('legendGrid');
    if (!grid || grid.dataset.rendered) return;
    grid.dataset.rendered = '1';
    grid.innerHTML = KIND_ORDER.map((k) => {
      const m = KIND_META[k];
      return `<div class="legend-item"><span class="legend-sym k-${k}" style="color:${m.color}">${esc(m.symbol)}</span><div><strong style="color:${m.color}">${esc(m.label)}</strong><small>${esc(m.desc)}</small></div></div>`;
    }).join('');
  }

  selectedColor() {
    const active = $('sideSelect').querySelector('button.active');
    return active ? active.dataset.side : 'w';
  }

  showModal(id) {
    if (id === 'modalNew') {
      this.paintRating(this.rating, true);
      const side = this.playerColor === 'b' ? 'b' : 'w';
      for (const b of $('sideSelect').children) {
        b.classList.toggle('active', b.dataset.side === side);
        b.setAttribute('aria-checked', String(b.dataset.side === side));
      }
      $('optFlip').checked = this.playerColor === 'b';
      $('optClock').checked = this.clockEnabled;
    }
    $(id).hidden = false;
  }

  // ------------------------------------------------------------ tabuleiro: input
  bindBoard() {
    const el = $('board');
    const wrap = $('boardWrap');
    let drag = null;
    let arrowDrag = null; // {from, sq}

    // botao direito: seta laranja estilo chess.com; varias setas; some com clique esquerdo/lance
    const renderArrows = () => this.renderArrows();

    const onPointerDown = (e) => {
      if (e.button === 2) {
        const sq = this.board.squareFromPoint(e.clientX, e.clientY);
        if (!sq) return;
        e.preventDefault();
        arrowDrag = { from: sq, sq: null };
        try { wrap.setPointerCapture?.(e.pointerId); } catch (_) { /* sintetico */ }
        return;
      }
      if (e.button !== 0) return;
      // clique esquerdo: apaga todas as setas
      if (this.arrows.length) { this.arrows = []; this.renderArrows(); }
      if (this.over || this.thinking) return;
      this.sound.unlock();
      const sq = this.board.squareFromPoint(e.clientX, e.clientY);
      if (!sq) return;
      const st = this.state;
      if (this.promotionUi) return;
      if (st.turn !== this.playerColor) return;
      const piece = this.pieceAt(st, sq);
      const legal = this.legalFrom(sq);
      if (piece && piece[0] === this.playerColor && legal.length) {
        this.clearHint();
        this.selected = sq;
        this.paintSelection();
        drag = { from: sq, x: e.clientX, y: e.clientY, moved: false };
        try { el.setPointerCapture?.(e.pointerId); } catch (_) { /* sintetico */ }
      } else if (this.selected) {
        const target = this.tryMove(this.selected, sq);
        if (!target) this.clearSelection();
      }
    };

    const onPointerMove = (e) => {
      if (arrowDrag) {
        const sq = this.board.squareFromPoint(e.clientX, e.clientY);
        arrowDrag.sq = sq && sq !== arrowDrag.from ? sq : null;
        renderArrows();
        return;
      }
      if (!drag) return;
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) > 6) drag.moved = true;
    };

    const onPointerUp = (e) => {
      if (arrowDrag) {
        const a = arrowDrag;
        arrowDrag = null;
        const to = this.board.squareFromPoint(e.clientX, e.clientY);
        if (to && to !== a.from) {
          const i = this.arrows.findIndex((x) => x.from === a.from && x.to === to);
          if (i >= 0) this.arrows.splice(i, 1); // arrastar de novo a mesma seta apaga
          else this.arrows.push({ from: a.from, to });
        }
        renderArrows();
        return;
      }
      if (!drag) return;
      const from = drag.from;
      const wasDrag = drag.moved;
      drag = null;
      if (!wasDrag) {
        // clique simples: selecao ja feita no pointerdown; reaplica marcas (inclui bolinhas)
        this.paintSelection();
        return;
      }
      const to = this.board.squareFromPoint(e.clientX, e.clientY);
      if (to && to !== from) {
        const ok = this.tryMove(from, to);
        if (!ok) this.clearSelection();
      } else {
        this.paintSelection();
      }
    };

    el.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', onPointerUp);
    el.addEventListener('pointercancel', () => { arrowDrag = null; drag = null; renderArrows(); });
    window.addEventListener('blur', () => { if (arrowDrag) { arrowDrag = null; renderArrows(); } });
    // suprime o menu de contexto sobre o tabuleiro (necessario para as setas)
    for (const t of [el, wrap]) t.addEventListener('contextmenu', (e) => e.preventDefault());
    el.addEventListener('mousedown', (e) => { if (e.button === 2) e.preventDefault(); });
  }

  // Desenha as setas laranja (usuario + dica) em SVG sobre o tabuleiro.
  renderArrows() {
    const svg = $('boardOverlay');
    if (!svg) return;
    const wrap = $('boardWrap');
    if (!wrap || !this.board.squares) return;
    const wr = wrap.getBoundingClientRect();
    if (!wr.width || !wr.height) return;
    const list = [...(this.arrows || [])];
    if (this.hintMove && this.hintMove.length >= 4) list.push({ from: this.hintMove.slice(0, 2), to: this.hintMove.slice(2, 4), hint: true });
    const S = 100; // tamanho de cada casa no viewBox 800x800
    const center = (sq) => {
      const c = this.board.squares.get(sq);
      if (!c) return null;
      const r = c.getBoundingClientRect();
      return { x: ((r.left + r.width / 2) - wr.left) / wr.width * 800, y: ((r.top + r.height / 2) - wr.top) / wr.height * 800 };
    };
    const parts = [];
    for (const a of list) {
      const p = center(a.from), q = center(a.to);
      if (!p || !q) continue;
      const dx = q.x - p.x, dy = q.y - p.y;
      const len = Math.hypot(dx, dy) || 1;
      const ux = dx / len, uy = dy / len;
      const head = S * 0.42, shaft = S * 0.30, width = S * 0.24;
      const sx = p.x + ux * S * 0.34, sy = p.y + uy * S * 0.34; // inicio da haste (dentro da casa de origem)
      const ex = q.x - ux * head, ey = q.y - uy * head; // base da ponta
      const bx = q.x - ux * S * 0.04, by = q.y - uy * S * 0.04; // ponta no centro do destino
      const nx = -uy, ny = ux;
      const fill = a.hint ? 'rgba(255,158,0,.86)' : 'rgba(255,158,0,.82)';
      const stroke = a.hint ? 'rgba(255,120,0,.95)' : 'rgba(255,140,0,.92)';
      const poly = [
        [sx + nx * shaft / 2, sy + ny * shaft / 2],
        [ex + nx * shaft / 2, ey + ny * shaft / 2],
        [ex + nx * width / 2, ey + ny * width / 2],
        [bx, by],
        [ex - nx * width / 2, ey - ny * width / 2],
        [ex - nx * shaft / 2, ey - ny * shaft / 2],
        [sx - nx * shaft / 2, sy - ny * shaft / 2],
      ].map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
      parts.push(`<polygon points="${poly}" fill="${fill}" stroke="${stroke}" stroke-width="5" stroke-linejoin="round" data-arrow="${a.from}${a.to}"/>`);
    }
    svg.innerHTML = parts.join('');
  }

  parseBoard(fen) {
    const board = {};
    const rows = fen.split(' ')[0].split('/');
    for (let r = 0; r < 8; r++) {
      let f = 0;
      for (const ch of rows[r]) {
        if (ch >= '1' && ch <= '8') { f += Number(ch); continue; }
        board['abcdefgh'[f] + (8 - r)] = ch === ch.toUpperCase() ? 'w' + ch.toLowerCase() : 'b' + ch.toLowerCase();
        f++;
      }
    }
    return board;
  }

  clearSelection() {
    this.selected = null;
    this.board.clearHighlights();
    this.board.setLastMove(...this.lastMoveSquares());
    this.renderAll();
  }

  // Pinta a selecao atual: casa selecionada + bolinhas cinzas (ou anel de captura) dos lances legais.
  paintSelection() {
    this.board.clearHighlights();
    this.board.setLastMove(...this.lastMoveSquares());
    if (!this.selected || !this.showDots) return;
    const legal = this.legalFrom(this.selected);
    if (!legal.length) return;
    this.board.setSelected(this.selected);
    this.board.setMoves(legal);
  }

  clearHint() {
    this.hintMove = null;
    this.renderAll();
  }

  lastMoveSquares() {
    if (!this.moves.length) return [null, null];
    const last = this.moves[this.moves.length - 1];
    return [last.slice(0, 2), last.slice(2, 4)];
  }

  // tenta executar um lance do jogador; retorna true se consumiu o input
  tryMove(from, to) {
    const st = this.state;
    const candidates = st.moves.filter((m) => m.startsWith(from + to));
    if (!candidates.length) { this.sound.play('illegal'); return false; }
    if (candidates.length === 1) {
      this.applyMove(candidates[0]);
      return true;
    }
    // promocao: mostra seletor
    const color = st.turn;
    this.openPromotion(from, to, color, candidates);
    return true;
  }

  openPromotion(from, to, color, candidates) {
    this.promotionUi = { from, to };
    const promo = $('promo');
    promo.innerHTML = '';
    const order = ['q', 'r', 'b', 'n'];
    promo.hidden = false;
    // posiciona sobre a casa de destino
    const cell = this.board.squares.get(to);
    const wrap = $('boardWrap');
    if (cell && wrap) {
      const wrapRect = wrap.getBoundingClientRect();
      const cellRect = cell.getBoundingClientRect();
      const columns = 4;
      const totalW = columns * 60;
      let left = cellRect.left - wrapRect.left + cellRect.width / 2 - totalW / 2;
      left = Math.max(4, Math.min(wrapRect.width - totalW - 4, left));
      let top = cellRect.top - wrapRect.top - 62;
      if (top < 4) top = cellRect.bottom - wrapRect.top + 4;
      top = Math.max(4, Math.min(wrapRect.height - 62, top));
      promo.style.left = `${left}px`;
      promo.style.top = `${top}px`;
    } else {
      promo.style.left = '50%';
      promo.style.top = '50%';
    }
    for (const p of order) {
      const mv = candidates.find((c) => c.length === 5 && c[4] === p);
      if (!mv) continue;
      const btn = document.createElement('button');
      btn.style.backgroundImage = `url(assets/pieces/${color}${p}.png)`;
      btn.setAttribute('aria-label', { q: 'Promover a dama', r: 'Promover a torre', b: 'Promover a bispo', n: 'Promover a cavalo' }[p]);
      btn.addEventListener('click', () => {
        this.flushPromotion();
        this.applyMove(mv);
      });
      promo.appendChild(btn);
    }
  }

  // ------------------------------------------------------------ render
  renderAll() {
    const st = this.state;
    const cap = this.parseBoard(st.fen);
    this.board.render(cap);
    this.board.clearHighlights();
    this.board.setLastMove(...this.lastMoveSquares());
    if (this.selected && !this.over) this.paintSelection();
    this.applySettings();
    this.renderMoves();
    this.renderArrows();
    this.renderEval(st);
    this.refreshStatus();
    this.updatePlayerCards();
  }

  // aplica preferencias visiveis (barra de vantagem etc.)
  applySettings() {
    const shell = document.querySelector('.board-shell');
    if (shell) shell.classList.toggle('no-eval', !this.showEval);
    this.board.setShowEval(this.showEval);
  }

  // Atualiza a barra de vantagem: Stockfish em tempo real (se ligado) ou avaliacao rapida do WASM.
  renderEval(st) {
    const token = ++this._evalToken;
    if (!this.showEval) {
      this.paintEval(null);
      return;
    }
    const useRealtime = this.realtimeEval && this.serverOnline;
    // pinta imediatamente com a avaliacao rapida local
    const e = this.core.evalFen(st.fen);
    const cpFast = e ? Math.max(-1000, Math.min(1000, e.score || 0)) : 0;
    this.paintEval({ cp: cpFast, mate: null, depth: 0, engine: 'WASM' });
    if (!useRealtime) return;
    api.evalPos(st.fen, { depth: 12 }).then((res) => {
      if (token !== this._evalToken) return; // posicao mudou
      if (!res || !res.ok) return;
      this.paintEval({ cp: res.cp, mate: res.mate, depth: res.depth, engine: res.engine });
    });
  }

  paintEval(info) {
    const fill = $('evalFill');
    const badge = $('evalBadge');
    if (!fill || !badge) return;
    let pct = 50;
    let label = '0.0';
    if (info) {
      if (info.mate != null) {
        // mate a favor das brancas (info.mate positivo) ou das pretas (negativo)
        pct = info.mate > 0 ? 100 : 0;
        label = (info.mate > 0 ? '+' : '-') + 'M' + Math.abs(info.mate);
      } else {
        pct = info.whiteWinPct != null ? info.whiteWinPct : 100 / (1 + Math.pow(10, -info.cp / 360));
        const pawns = info.cp / 100;
        label = (pawns > 0 ? '+' : '') + pawns.toFixed(1);
      }
    }
    pct = Math.max(2, Math.min(98, pct));
    fill.style.transform = `scaleY(${(pct / 100).toFixed(3)})`;
    const bar = $('evalBar');
    bar.setAttribute('aria-valuenow', String(Math.round(pct)));
    bar.title = info && info.engine ? `Avaliacao (${info.engine}${info.depth ? ' d' + info.depth : ''})` : 'Avaliacao';
    badge.textContent = label;
    badge.style.color = pct > 55 ? '#1c1b19' : '#e8e7e5';
    badge.style.background = pct > 55 ? 'rgba(255,255,255,.6)' : 'rgba(0,0,0,.45)';
  }

  renderMoves() {
    const list = $('movesList');
    if (!this.moves.length) {
      list.innerHTML = '<div class="moves-empty">Nenhum lance ainda. Fa\u00e7a o primeiro lance!</div>';
      return;
    }
    const parts = [];
    for (let i = 0; i < this.moves.length; i += 2) {
      const n = i / 2 + 1;
      const w = this.san(i);
      const b = i + 1 < this.moves.length ? this.san(i + 1) : '';
      const latest = i + 2 >= this.moves.length ? 'latest' : '';
      const latestB = i + 1 === this.moves.length - 1 ? 'latest' : '';
      const rv = this.lastReview && this.lastReview.moves ? this.lastReview.moves : null;
      const mark = (idx) => {
        // 1) classificacao em tempo real (Stockfish logo apos o lance)
        const live = this.liveMarks[idx];
        if (live && live.kind) return symHtml(live.kind, 'sym-live');
        // 2) revisao final da partida (quando disponivel)
        if (rv && rv[idx] && rv[idx].kind) return symHtml(rv[idx].kind, 'sym-review');
        return '';
      };
      parts.push(`<div class="moves-row"><span class="num">${n}.</span><span class="mv ${latest}">${mark(i)}<span class="san">${esc(w)}</span></span><span class="mv ${latestB}">${b ? mark(i + 1) + `<span class="san">${esc(b)}</span>` : ''}</span></div>`);
    }
    list.innerHTML = parts.join('');
    list.scrollTop = list.scrollHeight;
  }

  // SAN simples a partir dos lances UCI (usa o nucleo para desambiguar).
  san(index) {
    const prefix = this.moves.slice(0, index);
    const uci = this.moves[index];
    if (!uci) return '';
    try {
      const before = this.core.position(prefix);
      const after = this.core.position([...prefix, uci]);
      if (!before || !after) return uci;
      const cap = this.parseBoard(before.fen);
      const from = uci.slice(0, 2), to = uci.slice(2, 4);
      const piece = cap[from] || '';
      const type = piece[1] || 'p';
      const target = cap[to];
      const legal = before.moves;
      const prefixMoves = legal.filter((m) => m !== uci && m.slice(2, 4) === to);
      const sameType = prefixMoves.filter((m) => (cap[m.slice(0, 2)] || '')[1] === type);
      let san;
      if (type === 'p') {
        san = (from[0] !== to[0] ? from[0] : '') + (target || from[0] !== to[0] ? '' : '');
        if (from[0] !== to[0]) san = from[0] + 'x';
        san += to;
        if (uci.length === 5) san += '=' + uci[4].toUpperCase();
      } else {
        san = type.toUpperCase();
        const fileConflict = sameType.some((m) => m[0] === from[0]);
        const rankConflict = sameType.some((m) => m[1] === from[1]);
        if (fileConflict && rankConflict) san += from;
        else if (fileConflict) san += from[1];
        else if (rankConflict) san += from[0];
        if (target) san += 'x';
        san += to;
      }
      if (after.check) san += after.mate ? '#' : '+';
      return san;
    } catch { return uci; }
  }

  refreshStatus() {
    const st = this.state;
    const dot = $('turnDot');
    const text = $('statusText');
    dot.classList.toggle('black', st.turn === 'b');
    $('thinkSpinner').hidden = !this.thinking;
    if (this.over) {
      text.textContent = this.result ? `${this.result.title} \u2014 ${this.result.text}` : 'Fim de jogo';
      return;
    }
    if (st.mate) { text.textContent = st.turn === 'w' ? 'Xeque-mate! Pretas vencem' : 'Xeque-mate! Brancas vencem'; return; }
    if (st.over) { text.textContent = 'Empate'; return; }
    if (this.thinking) { text.textContent = 'Xadrez IA pensando\u2026'; return; }
    if (st.turn === this.playerColor) text.textContent = st.check ? 'Voc\u00ea est\u00e1 em xeque!' : 'Sua vez';
    else text.textContent = st.check ? 'IA em xeque \u2014 pense r\u00e1pido!' : 'Vez do Xadrez IA';
  }

  updatePlayerCards() {
    const r = this.rating;
    const ai = { name: `Xadrez IA (${r})`, rating: ratingName(r) };
    const topIsEngine = this.engineColor === 'b';
    const topName = $('playerTop').querySelector('.player-name');
    const topRating = $('playerTop').querySelector('.player-rating');
    const bottomName = $('playerBottom').querySelector('.player-name');
    const bottomRating = $('playerBottom').querySelector('.player-rating');
    topName.textContent = topIsEngine ? 'Xadrez IA' : 'Voc\u00ea';
    topRating.textContent = topIsEngine ? `${ai.name} \u00b7 ${ai.rating}` : 'Partida casual';
    bottomName.textContent = topIsEngine ? 'Voc\u00ea' : 'Xadrez IA';
    bottomRating.textContent = topIsEngine ? 'Partida casual' : `${ai.name} \u00b7 ${ai.rating}`;
    $('playerTop').querySelector('.avatar').className = topIsEngine ? 'avatar ai-avatar' : 'avatar me-avatar';
    const bottomIsEngine = !topIsEngine;
    $('playerBottom').querySelector('.avatar').className = bottomIsEngine ? 'avatar ai-avatar' : 'avatar me-avatar';
    $('playerTop').querySelector('.avatar').textContent = topIsEngine ? '\u265b' : 'V';
    $('playerBottom').querySelector('.avatar').textContent = bottomIsEngine ? '\u265b' : 'V';
    const turnSide = this.over ? null : this.state.turn;
    const topSide = topIsEngine ? this.engineColor : this.playerColor;
    const bottomSide = bottomIsEngine ? this.engineColor : this.playerColor;
    for (const [el, side] of [[$('playerTop'), topSide], [$('playerBottom'), bottomSide]]) {
      el.classList.toggle('turn-active', turnSide === side);
      el.classList.toggle('turn-wait', turnSide !== null && turnSide !== side);
    }
  }

  // ------------------------------------------------------------ relogios
  startClock() {
    this.stopClock();
    if (!this.clockEnabled) return;
    this.lastTick = performance.now();
    this.timer = setInterval(() => this.tickClock(), 250);
  }

  stopClock() { if (this.timer) { clearInterval(this.timer); this.timer = null; } }

  tickClock() {
    if (this.over) return;
    const now = performance.now();
    const dt = now - this.lastTick;
    this.lastTick = now;
    const st = this.state;
    const turn = st.turn;
    this.clock[turn] = Math.max(0, this.clock[turn] - dt);
    this.renderClock();
    if (this.clock[turn] <= 0) {
      const loser = turn;
      const winner = loser === 'w' ? 'Pretas' : 'Brancas';
      this.tagResult(winner, 'por tempo no rel\u00f3gio', loser === 'w' ? 0 : 1);
      this.finish(this.state);
    }
  }

  renderClock() {
    for (const [id, side] of [['clockTop', 'b'], ['clockBottom', 'w']]) {
      const el = $(id);
      if (!el) continue;
      const ms = this.clock[side];
      const totalSec = Math.ceil(ms / 1000);
      const m = Math.floor(totalSec / 60);
      const s = totalSec % 60;
      el.textContent = `${m}:${String(s).padStart(2, '0')}`;
      el.classList.toggle('active', !this.over && this.state.turn === side && this.clockEnabled);
      el.classList.toggle('low', ms < 30000);
    }
  }

  // ------------------------------------------------------------ fim de jogo
  tagResult(winner, reason, winnerSide) {
    // winner: 'Brancas'|'Pretas'|'Empate'; winnerSide: 1|-1|0 em relacao ao jogador
    const playerWon = winnerSide > 0;
    const title = winner === 'Empate' ? 'Empate' : playerWon ? 'Voc\u00ea venceu! \u{1F3C6}' : 'Voc\u00ea perdeu';
    const text = winner === 'Empate' ? reason : `${winner} vencem ${reason}`;
    this.result = { title, text, winner, reason, playerWon };
  }

  finish(st) {
    if (this.over) return;
    this.over = true;
    this.stopClock();
    this.thinking = false;
    let winner = 'Empate';
    let reason = '';
    let winnerSide = 0;
    if (st.mate) {
      if (st.turn === 'w') { winner = 'Pretas'; winnerSide = this.playerColor === 'b' ? 1 : -1; }
      else { winner = 'Brancas'; winnerSide = this.playerColor === 'w' ? 1 : -1; }
      reason = 'por xeque-mate';
    } else if (st.status === 'flagged') {
      this.tagResult(st.winner || 'Empate', 'por tempo', 0);
    } else {
      reason = st.status === 'stalemate' ? 'por afogamento' : 'por repeti\u00e7\u00e3o/regras';
      winner = 'Empate';
    }
    if (!this.result) this.tagResult(winner, reason, winnerSide);
    this.sound.play('game-end');
    this.refreshStatus();
    const wins = JSON.parse(localStorage.getItem('xa_wins') || '0');
    if (this.result && this.result.playerWon) {
      localStorage.setItem('xa_wins', String(Number(wins) + 1));
      unlock('win1', 'Conquista: primeira vitória!');
    }
    this.reportGame();
    const badge = $('resultBadge');
    badge.textContent = winner === 'Empate' ? '\u00bd' : winner === 'Brancas' ? '\u2654' : '\u265a';
    badge.style.color = winner === 'Empate' ? '#d3d1cc' : this.result.playerWon ? '#81b64c' : '#d9544d';
    $('resultTitle').textContent = this.result.title;
    $('resultText').textContent = this.result.text;
    const rcard = document.querySelector('#modalResult .result-card');
    if (rcard) rcard.classList.add('wide');
    const rv = $('resultReview');
    if (rv) { rv.hidden = true; rv.innerHTML = ''; }
    $('modalResult').hidden = false;
    this.analyzeFinishedGame();
  }

  // Envia a partida ao Stockfish para analise lance a lance e registra o rating estimado.
  async analyzeFinishedGame() {
    if (!this.serverOnline) return;
    const moves = this.moves.slice();
    if (!moves.length) return;
    const startFen = this.extraFen || START_FEN;
    const session = this.sessionId;
    const playerColor = this.playerColor;
    const ratingOfBot = this.rating;
    const rv = $('resultReview');
    if (rv) { rv.hidden = false; rv.innerHTML = '<div class="review-head"><h3>Análise do Stockfish</h3><span class="review-engine">Stockfish</span></div><div class="review-status">Analisando lance a lance…</div>'; }
    const res = await api.analyzeGame(startFen, moves, 12);
    if (session !== this.sessionId) return; // jogador iniciou outra partida
    if (!res || !res.ok) {
      if (rv) rv.innerHTML = '<div class="review-head"><h3>Análise do Stockfish</h3></div><div class="review-status">Análise indisponível offline.</div>';
      return;
    }
    res.ratingBot = ratingOfBot;
    this.lastReview = res;
    this.renderReview(res, playerColor);
    // registra o rating estimado do jogador no historico
    const side = playerColor === 'w' ? 'w' : 'b';
    const rating = res.estimated ? res.estimated[side] : null;
    const acc = res.accuracy ? res.accuracy[side] : 0;
    const counts = (res.counts && res.counts[side]) || {};
    if (rating != null) {
      this.userRating = rating;
      const entry = {
        id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
        rating: Math.round(rating * 10) / 10,
        accuracy: acc,
        result: this.result ? (this.result.winner === 'Empate' ? 'draw' : this.result.playerWon ? 'win' : 'loss') : 'draw',
        level: String(ratingOfBot),
        ratingBot: ratingOfBot,
        moves: moves.length,
        engine: res.engine || 'Stockfish',
        blunders: counts.blunder || 0,
        mistakes: counts.mistake || 0,
        inaccuracies: counts.inaccuracy || 0,
      };
      await api.recordRating(entry);
      refreshProgress();
    }
  }

  renderReview(res, playerColor) {
    const rv = $('resultReview');
    if (!rv) return;
    const side = playerColor === 'w' ? 'w' : 'b';
    const accW = res.accuracy ? res.accuracy.w : 0;
    const accB = res.accuracy ? res.accuracy.b : 0;
    const estW = res.estimated ? res.estimated.w : 0;
    const estB = res.estimated ? res.estimated.b : 0;
    const accPlayer = side === 'w' ? accW : accB;
    const estPlayer = side === 'w' ? estW : estB;
    const c = res.counts ? res.counts[side] || {} : {};
    const items = res.moves || [];
    const parts = [];
    parts.push(`<div class="review-head"><h3>Análise do Stockfish</h3><span class="review-engine">${esc(res.engine || 'Stockfish')}</span></div>`);
    parts.push(`<div class="review-side">
      <div class="review-card"><span>Precisão (você)</span><strong>${accPlayer.toFixed(1)}%</strong><small>Rating estimado ${Math.round(estPlayer)}</small></div>
      <div class="review-card"><span>Adversário (IA ${res.ratingBot != null ? res.ratingBot : this.rating})</span><strong>${(side === 'w' ? accB : accW).toFixed(1)}%</strong><small>Rating estimado ${Math.round(side === 'w' ? estB : estW)}</small></div>
    </div>`);
    parts.push(`<div class="review-counts">${KIND_ORDER.map((k) => `<span title="${esc(KIND_META[k].label)}"><span class="rc-sym" style="color:${KIND_META[k].color}">${esc(KIND_META[k].symbol)}</span>${esc(KIND_META[k].label)}: ${c[k] || 0}</span>`).join('')}</div>`);
    parts.push(reviewGraphSvg(res));
    parts.push(`<div class="review-list" id="reviewList">${reviewRowsHtml(res)}</div>`);
    rv.innerHTML = parts.join('');
    // pinta a lista de lances do painel com as classificacoes
    this.renderMoves();
  }

  async reportGame() {
    if (!this.serverOnline) return;
    try {
      const res = await api.gameEnd(this.moves, this.engineColor, this.result ? this.result.winner : 'Empate');
      if (res && res.status) this.updateStats(res.status);
      else this.refreshStats();
    } catch (e) { /* offline */ }
  }

  // ------------------------------------------------------------------ socket
  // Envia o estado atual para o servidor Python: ele responde com o lance da IA
  // (quando o nivel usa a IA estudada) e registra a partida para treinar o modelo.
  async syncServer() {
    if (!this.serverOnline) return;
    try {
      const res = await api.reportMove({ moves: this.moves, fen: this.state.fen, engine_color: this.engineColor, level: String(this.rating), rating: this.rating });
      if (res && res.status) updateStats(res.status);
    } catch (e) { /* servidor pode estar reiniciando */ }
  }

  resign() {
    if (this.over) return;
    const winner = this.playerColor === 'w' ? 'Pretas' : 'Brancas';
    this.tagResult(winner, 'por desist\u00eancia', -1);
    this.finish({ mate: false, status: 'resign' });
  }

  // desfaz o ultimo lance do jogador (e o lance da IA que veio depois)
  undo() {
    if (this.thinking || !this.moves.length) return;
    this.sessionId++;
    this.over = false;
    this.result = null;
    this.arrows = [];
    this.hintMove = null;
    $('modalResult').hidden = true;
    let removed = 0;
    while (this.moves.length) {
      const st = this.state;
      const last = this.moves[this.moves.length - 1];
      // remove o lance mais recente; queremos parar apos remover um lance do jogador
      const moverColor = st.turn === 'w' ? 'b' : 'w';
      this.moves.pop();
      removed++;
      if (moverColor === this.playerColor) break;
    }
    if (removed === 0) return;
    // remove tambem as classificacoes ao vivo dos indices apagados
    for (const k of Object.keys(this.liveMarks)) if (Number(k) >= this.moves.length) delete this.liveMarks[k];
    this.lastReview = null;
    this.liveInfo = null;
    this.updateLivePanel();
    this.clearSelection();
    if (this.clockEnabled) this.startClock();
    this.renderAll();
    this.syncServer();
    // se a vez ficou com a IA, ela precisa jogar (ex.: voltou antes do lance dela)
    if (this.state.turn === this.engineColor) this.maybeEngineTurn();
  }

  async hint() {
    if (this.over || this.thinking) return;
    const st = this.state;
    if (st.turn !== this.playerColor) { toast('Espere a IA jogar.'); return; }
    let move = null;
    if (this.serverOnline && this.realtimeEval) {
      const r = await api.evalPos(st.fen, { depth: 14 });
      if (r && r.ok && r.best && st.moves.includes(r.best)) move = r.best;
    }
    if (!move) {
      const res = this.core.search(st.fen, 'club', 600);
      if (res && res.move) move = res.move;
    }
    if (move) {
      this.hintMove = move;
      this.renderArrows();
      toast(`Dica: ${this.sanPreview(move)}`);
      this.sound.play('move-self');
    }
  }

  // converte o proximo lance em SAN aproximado para o toast da dica
  sanPreview(uci) {
    const before = this.state;
    const cap = this.parseBoard(before.fen);
    const piece = cap[uci.slice(0, 2)] || 'p';
    const to = uci.slice(2, 4);
    const target = cap[to];
    if (piece[1] === 'p') return `${target ? uci[0] + 'x' : ''}${to}${uci.length === 5 ? '=' + uci[4].toUpperCase() : ''}`;
    return piece[1].toUpperCase() + (target ? 'x' : '') + to;
  }
}

function esc(v) {
  return String(v == null ? '' : v).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

// Grafico de avaliacao (linha) da partida analisada: eixo y = vantagem das brancas (-1..1 em probabilidade).
function reviewGraphSvg(res) {
  const evals = res.evals || [];
  const pts = []; // 0 = posicao inicial -> n = apos cada lance
  const startCp = res.startFen === START_FEN ? 0.5 : 0.5;
  pts.push(startCp);
  for (const e of evals) {
    let p;
    if (e != null && Math.abs(e) >= 90) p = e > 0 ? 1 : 0;
    else p = 100 / (1 + Math.exp(-(e || 0) / 3)); // eval em peoes -> % brancas
    pts.push(Math.max(0, Math.min(100, p)) / 100);
  }
  const W = 520, H = 84, pad = 4;
  const n = pts.length;
  const x = (i) => pad + (n <= 1 ? 0 : (i / (n - 1)) * (W - 2 * pad));
  const y = (p) => pad + (1 - p) * (H - 2 * pad);
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p).toFixed(1)}`).join(' ');
  const area = `${line} L${x(n - 1).toFixed(1)},${H - pad} L${x(0).toFixed(1)},${H - pad} Z`;
  const mid = y(0.5);
  let circles = '';
  const items = res.moves || [];
  for (let i = 0; i < items.length; i++) {
    const k = items[i].kind;
    if (k === 'blunder' || k === 'mistake' || k === 'inaccuracy') {
      const col = k === 'blunder' ? '#d9544d' : k === 'mistake' ? '#e07a2f' : '#f0b429';
      circles += `<circle cx="${x(i + 1).toFixed(1)}" cy="${y(pts[i + 1]).toFixed(1)}" r="3.2" fill="${col}"/>`;
    }
  }
  return `<svg class="review-graph" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Grafico de avaliacao da partida">
    <rect x="0" y="0" width="${W}" height="${mid.toFixed(1)}" fill="#1b1a19"/>
    <rect x="0" y="${mid.toFixed(1)}" width="${W}" height="${(H - mid).toFixed(1)}" fill="#2c2b29"/>
    <line x1="0" y1="${mid.toFixed(1)}" x2="${W}" y2="${mid.toFixed(1)}" stroke="#3b3a38" stroke-width="1"/>
    <path d="${area}" fill="rgba(129,182,76,.18)"/>
    <path d="${line}" fill="none" stroke="#e8e7e5" stroke-width="1.6" stroke-linejoin="round"/>
    ${circles}
  </svg>`;
}

function reviewRowsHtml(res) {
  const items = res.moves || [];
  const sans = res.sans || [];
  if (!items.length) return '<div class="review-status">Sem lances registrados.</div>';
  const rows = [];
  for (let i = 0; i < items.length; i += 2) {
    const n = Math.floor(i / 2) + 1;
    const w = items[i], b = items[i + 1];
    const fmt = (m, idx) => {
      if (!m) return '<span></span>';
      const san = sans[idx] || m.san || m.uci || '';
      return `<span class="rv">${symHtml(m.kind)}<span class="san">${esc(san)}</span></span>`;
    };
    rows.push(`<div class="review-row"><span class="num">${n}.</span>${fmt(w, i)}${fmt(b, i + 1)}</div>`);
  }
  return rows.join('');
}

// ================================================================ Progresso / rating (Stockfish)
async function refreshProgress() {
  const statsBox = $('ratingStats');
  const chartBox = $('ratingChartBox');
  const tableBox = $('ratingTableBox');
  if (!statsBox || !chartBox || !tableBox) return;
  if (!state.serverOnline) {
    chartBox.innerHTML = '<div class="rating-empty">Servidor local offline — o histórico de rating precisa da API Python.</div>';
    return;
  }
  const data = await api.ratingHistory();
  if (!data || !data.ok) { chartBox.innerHTML = '<div class="rating-empty">Não foi possível carregar o histórico.</div>'; return; }
  const hist = data.history || [];
  const cur = data.current;
  statsBox.innerHTML = `
    <div class="stat-card"><span>Rating atual</span><strong>${cur != null ? Math.round(cur) : '—'}</strong></div>
    <div class="stat-card"><span>Melhor rating</span><strong>${data.best != null ? Math.round(data.best) : '—'}</strong></div>
    <div class="stat-card"><span>Partidas analisadas</span><strong>${data.count || 0}</strong></div>
    <div class="stat-card"><span>V / E / D</span><strong>${data.wins || 0}/${data.draws || 0}/${data.losses || 0}</strong></div>`;
  const info = $('ratingChartInfo');
  if (info) info.textContent = hist.length ? `${hist.length} partida(s) · eval por Stockfish` : '';
  if (!hist.length) {
    chartBox.innerHTML = '<div class="rating-empty">Nenhuma partida analisada ainda. Termine uma partida para o Stockfish calcular seu rating e começar a linha do tempo.</div>';
    tableBox.innerHTML = '<div class="rating-empty">Nenhuma partida analisada ainda.</div>';
    return;
  }
  chartBox.innerHTML = ratingChartSvg(hist);
  const rows = hist.slice().reverse().slice(0, 100).map((h) => {
    const d = h.date ? new Date(h.date) : null;
    const ds = d && !isNaN(d) ? d.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
    const cls = h.result === 'win' ? 'res-win' : h.result === 'loss' ? 'res-loss' : 'res-draw';
    const rl = h.result === 'win' ? 'Vitória' : h.result === 'loss' ? 'Derrota' : 'Empate';
    return `<tr><td>${esc(ds)}</td><td class="num">${Math.round(h.rating)}</td><td class="num">${Number(h.accuracy || 0).toFixed(1)}%</td><td class="${cls}">${rl}</td><td>${esc(/^\d+$/.test(String(h.level || '')) ? `IA ${h.level}` : (h.level || ''))}</td><td class="num">${h.moves || 0}</td><td class="num">${h.blunders || 0}/${h.mistakes || 0}/${h.inaccuracies || 0}</td></tr>`;
  }).join('');
  tableBox.innerHTML = `<table class="rating-table"><thead><tr><th>Data</th><th>Rating</th><th>Precisão</th><th>Resultado</th><th>IA</th><th>Lances</th><th>EG/Er/Imp</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function ratingChartSvg(hist) {
  const W = 720, H = 260, padL = 44, padR = 16, padT = 16, padB = 28;
  const n = hist.length;
  const vals = hist.map((h) => Number(h.rating) || 0);
  let mn = Math.min(...vals), mx = Math.max(...vals);
  if (mx - mn < 50) { mn -= 25; mx += 25; }
  mn = Math.floor((mn - 20) / 50) * 50; mx = Math.ceil((mx + 20) / 50) * 50;
  const x = (i) => padL + (n <= 1 ? (W - padL - padR) / 2 : (i / (n - 1)) * (W - padL - padR));
  const y = (v) => padT + (1 - (v - mn) / (mx - mn)) * (H - padT - padB);
  const line = vals.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const area = `${line} L${x(n - 1).toFixed(1)},${(H - padB).toFixed(1)} L${x(0).toFixed(1)},${(H - padB).toFixed(1)} Z`;
  let grid = '';
  const steps = 4;
  for (let s = 0; s <= steps; s++) {
    const v = mn + (mx - mn) * (s / steps);
    const yy = y(v);
    grid += `<line x1="${padL}" y1="${yy.toFixed(1)}" x2="${W - padR}" y2="${yy.toFixed(1)}" stroke="#2b2a28" stroke-width="1"/><text x="${padL - 8}" y="${(yy + 4).toFixed(1)}" text-anchor="end" fill="#a3a19d" font-size="11">${Math.round(v)}</text>`;
  }
  // pontos: vitoria/derrota/empate
  let dots = '';
  vals.forEach((v, i) => {
    const r = hist[i].result;
    const col = r === 'win' ? '#81b64c' : r === 'loss' ? '#e07a2f' : '#a8b3a0';
    dots += `<circle cx="${x(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="${n > 60 ? 1.6 : 2.6}" fill="${col}"/>`;
  });
  // linha do melhor rating
  const best = Math.max(...vals);
  const bestIdx = vals.indexOf(best);
  const bestLine = `<line x1="${padL}" y1="${y(best).toFixed(1)}" x2="${W - padR}" y2="${y(best).toFixed(1)}" stroke="#81b64c" stroke-width="1" stroke-dasharray="4 4" opacity=".7"/>
    <text x="${W - padR - 4}" y="${(y(best) - 6).toFixed(1)}" text-anchor="end" fill="#81b64c" font-size="12" font-weight="700">Máx ${Math.round(best)}</text>
    <circle cx="${x(bestIdx).toFixed(1)}" cy="${y(best).toFixed(1)}" r="4.5" fill="none" stroke="#81b64c" stroke-width="2"/>`;
  // eixo x: primeiras/ultimas datas
  const firstDate = hist[0].date ? new Date(hist[0].date).toLocaleDateString('pt-BR') : '';
  const lastDate = hist[n - 1].date ? new Date(hist[n - 1].date).toLocaleDateString('pt-BR') : '';
  const xlabels = `<text x="${padL}" y="${H - 8}" fill="#a3a19d" font-size="11">${esc(firstDate)}</text><text x="${W - padR}" y="${H - 8}" text-anchor="end" fill="#a3a19d" font-size="11">${esc(lastDate)}</text>`;
  return `<svg class="rating-chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Linha do tempo de rating">
    <defs><linearGradient id="rg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#81b64c" stop-opacity=".35"/><stop offset="1" stop-color="#81b64c" stop-opacity="0"/></linearGradient></defs>
    ${grid}
    <path d="${area}" fill="url(#rg)"/>
    <path d="${line}" fill="none" stroke="#81b64c" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
    ${bestLine}
    ${dots}
    ${xlabels}
  </svg>`;
}

window.__xa_refreshProgress = refreshProgress;

// ================================================================ global app
const state = { core: null, sound: null, game: null, serverOnline: false };

function unlock(id, msg) {
  try {
    const list = JSON.parse(localStorage.getItem('xa_achievements') || '[]');
    if (!list.includes(id)) {
      list.push(id);
      localStorage.setItem('xa_achievements', JSON.stringify(list));
    }
  } catch (err) { /* ignora */ }
  toast(msg, 2600);
}

function toast(msg, ms = 2200) {
  const el = $('toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { el.hidden = true; }, ms);
}

function updateStats(status) {
  if (!status) return;
  $('statLevel').textContent = state.game ? state.game.rating : (status.level ?? '—');
  $('statProgress').textContent = `${Math.round((status.levelProgress || 0) * 100)}%`;
  $('statGames').textContent = status.gamesPlayed ?? '0';
  $('statProgressFill').style.transform = `scaleX(${status.levelProgress || 0})`;
  $('engLevel').textContent = status.level ?? '—';
  $('engUpdates').textContent = status.updates ?? '0';
  $('engGames').textContent = status.gamesPlayed ?? '0';
  $('engRecord').textContent = `${status.wins ?? 0}/${status.draws ?? 0}/${status.losses ?? 0}`;
  renderWeights(status.weights || []);
  if (status.training) {
    const t = status.training;
    $('trainStatus').textContent = t.running
      ? `Treinando\u2026 jogo ${t.games}/${t.target}${t.last ? ` \u00b7 \u00faltimo: ${t.last.result ?? ''}` : ''}`
      : (t.error ? `Erro: ${t.error}` : 'Parado');
    $('btnTrain').disabled = Boolean(t.running);
    $('btnStopTrain').disabled = !t.running;
  }
}

const WEIGHT_NAMES = ['Estrutura de pe\u00f5es', 'Pe\u00e3o isolado', 'Pe\u00e3o dobrado', 'Pe\u00e3o passado', 'Escudo do rei', 'Rei central', 'Mobilidade', 'Torre aberta', 'Par de bispos', 'Centro', 'Menores desenvolvidas', 'Avan\u00e7o de pe\u00f5es'];

function renderWeights(weights) {
  const box = $('weightsList');
  if (!box) return;
  box.innerHTML = weights.map((w, i) => {
    const pct = Math.min(50, Math.abs(w) / 250 * 50);
    const left = w >= 0 ? 50 : 50 - pct;
    return `<div class="weight-row"><span>${WEIGHT_NAMES[i] || 'Peso ' + i}</span><div class="weight-track"><div class="weight-fill" style="left:${left}%;width:${pct}%"></div></div><span class="val">${Number(w).toFixed(1)}</span></div>`;
  }).join('');
}

async function refreshStats() {
  if (!state.serverOnline) return;
  try { updateStats(await api.status()); } catch (e) { /* offline */ }
}

async function refreshEnginePanel() {
  if (!state.serverOnline) return;
  try { updateStats(await api.trainStatus()); } catch (e) { /* offline */ }
}

async function boot() {
  const sound = sharedSound;
  await sound.preload();
  state.sound = sound;
  let core;
  try {
    core = await loadCore();
  } catch (err) {
    $('statusText').textContent = 'Erro ao carregar o n\u00facleo WASM';
    console.error(err);
    return;
  }
  state.core = core;
  state.game = new Game(core, sound);
  state.game.serverOnline = false;
  // conquistas persistentes no navegador
  try {
    window.addEventListener('xa:achievement', (e) => {
      const list = JSON.parse(localStorage.getItem('xa_achievements') || '[]');
      if (!list.includes(e.detail)) { list.push(e.detail); localStorage.setItem('xa_achievements', JSON.stringify(list)); }
    });
  } catch (err) { /* ignora */ }
  // sessao do jogo: tenta conectar ao servidor local
  api.ping().then((ok) => {
    state.serverOnline = ok;
    const game = state.game;
    if (game) game.serverOnline = ok;
    if (ok) {
      api.ping().then(() => {});
      fetch('/api/ping').then((r) => r.json()).then((p) => {
        const nm = (p && (p.stockfishVersion || p.stockfish_name || '')) || '';
        $('engineTag').textContent = p && p.stockfish ? (nm ? `Rust + Python + ${nm}` : 'Rust + Python + Stockfish') : 'Rust WASM + Python';
        const tag = $('sfVersionTag');
        if (tag && p && p.stockfish) tag.textContent = nm || 'Stockfish';
      }).catch(() => { $('engineTag').textContent = 'Rust WASM + Python'; });
      refreshStats();
      refreshProgress();
    } else {
      $('engineTag').textContent = 'Rust WASM (offline)';
    }
  });
  setInterval(() => {
    if (!state.serverOnline) return;
    if (document.getElementById('view-engine').classList.contains('active')) refreshEnginePanel();
  }, 3000);

  $('btnTrain').addEventListener('click', async () => {
    if (!state.serverOnline) { toast('Servidor Python n\u00e3o est\u00e1 rodando.'); return; }
    const games = Math.max(1, Math.min(50, Number($('trainGames').value) || 5));
    try {
      const res = await api.startTraining(games);
      toast(res.started ? `Treino iniciado: ${games} partidas` : 'Treino j\u00e1 est\u00e1 em andamento');
      refreshEnginePanel();
    } catch (e) { toast('N\u00e3o foi poss\u00edvel iniciar o treino'); }
  });
  $('btnStopTrain').addEventListener('click', async () => {
    try { await api.stopTraining(); toast('Parando\u2026'); refreshEnginePanel(); } catch (e) { toast('Falha ao parar'); }
  });

  window.__xa = state; // util para testes automatizados
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();

// Carregador do nucleo Rust (xadrezia_core.wasm) com ABI simples.
// Todas as strings trafegam em UTF-8 dentro da memoria linear do modulo.

const encoder = new TextEncoder();
const decoder = new TextDecoder();

export class XaCore {
  constructor(instance) {
    this.exports = instance.exports;
    this.memory = instance.exports.memory;
    this.scratch = 1_000_000; // area de entrada (fora dos dados estaticos)
    this.outCap = 1_000_000;  // area de saida
  }

  // aviso: memory.buffer pode crescer e invalidar views antigas
  ensure(bytes) {
    const need = bytes + 4096;
    const missing = need - (this.memory.buffer.byteLength - this.scratch);
    if (missing > 0) this.exports.memory.grow(Math.ceil(missing / 65536));
  }

  writeString(str, ptr) {
    const bytes = encoder.encode(str);
    this.ensure(bytes.length + 1);
    const view = new Uint8Array(this.memory.buffer);
    view.set(bytes, ptr);
    view[ptr + bytes.length] = 0;
    return ptr;
  }

  readOut(len) {
    const view = new Uint8Array(this.memory.buffer, this.outCap, len);
    return decoder.decode(view.subarray(0, len));
  }

  callWithOut(fn) {
    const len = fn(this.outCap, 512 * 1024);
    if (len < 0) return null;
    const view = new Uint8Array(this.memory.buffer, this.outCap, len);
    return decoder.decode(view);
  }

  version() {
    this.exports.xa_version();
    const len = this.exports.xa_out_len();
    return decoder.decode(new Uint8Array(this.memory.buffer, this.outCap, len));
  }

  // Retorna {fen, legal, check, mate, over, status, moves} de uma lista de lances UCI.
  position(uciMoves) {
    const movesStr = (uciMoves || []).join(' ');
    const raw = this.callWithOut((dst, cap) => {
      const p = this.writeString(movesStr, this.scratch);
      return this.exports.xa_position(p, dst, cap);
    });
    return raw ? JSON.parse(raw) : null;
  }

  legalMoves(fen) {
    const raw = this.callWithOut((dst, cap) => {
      const p = this.writeString(fen, this.scratch);
      return this.exports.xa_legal_moves(p, dst, cap);
    });
    return raw ? JSON.parse(raw).moves : [];
  }

  evalFen(fen) {
    const raw = this.callWithOut((dst, cap) => {
      const p = this.writeString(fen, this.scratch);
      return this.exports.xa_eval(p, dst, cap);
    });
    return raw ? JSON.parse(raw) : null;
  }

  // Busca nativa no WASM (Rust): {move, score, depth, nodes, timeMs, label}
  search(fen, label = 'master', timeMs = 1500) {
    const raw = this.callWithOut((dst, cap) => {
      const pf = this.writeString(fen, this.scratch);
      const pl = this.writeString(label, this.scratch + 2048);
      return this.exports.xa_search(pf, pl, timeMs, dst, cap);
    });
    return raw ? JSON.parse(raw) : null;
  }
}

export async function loadCore(url = 'assets/wasm/xadrezia_core.wasm') {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error('falha ao carregar WASM');
  const bytes = await resp.arrayBuffer();
  const { instance } = await WebAssembly.instantiate(bytes, {});
  return new XaCore(instance);
}

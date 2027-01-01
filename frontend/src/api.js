// Cliente da API local (Python). Degrada com elegancia quando offline.
const BASE = '';

async function req(path, opts) {
  const res = await fetch(BASE + path, opts);
  if (!res.ok) throw new Error('HTTP ' + res.status);
  return res.json();
}

function post(path, body) {
  return req(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
}

export async function ping() {
  try { const r = await req('/api/ping'); return Boolean(r && r.ok); } catch { return false; }
}

export async function status() {
  try { return await req('/api/status'); } catch { return null; }
}

export async function engineMove(fen, rating) {
  try { return await post('/api/move', { fen, rating }); } catch { return null; }
}

// Classifica um lance em tempo real com o Stockfish (simbolo estilo chess.com).
export async function classifyMove(payload) {
  try { return await post('/api/classify', payload); } catch { return null; }
}

export async function reportMove(payload) {
  try { return await post('/api/move', payload); } catch { return null; }
}

export async function gameEnd(moves, engineColor, result) {
  try { return await post('/api/game/end', { moves, engine_color: engineColor, result }); } catch { return null; }
}

export async function startTraining(games) {
  try { return await post('/api/train/start', { games }); } catch { return { started: false, reason: 'offline' }; }
}

export async function stopTraining() {
  try { return await post('/api/train/stop', {}); } catch { return null; }
}

export async function trainStatus() {
  try { return await req('/api/train/status'); } catch { return null; }
}

export async function benchmark(games) {
  try { return await post('/api/benchmark', { games }); } catch { return null; }
}

export async function evalPos(fen, opts) {
  try { return await post('/api/eval', Object.assign({ fen }, opts || {})); } catch { return null; }
}

export async function analyzeGame(fen, moves, depth) {
  try { return await post('/api/analyze', { fen, moves, depth }); } catch { return null; }
}

export async function ratingHistory() {
  try { return await req('/api/rating'); } catch { return null; }
}

export async function recordRating(entry) {
  try { return await post('/api/rating', entry); } catch { return null; }
}

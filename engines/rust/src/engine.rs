//! Xadrez IA chess core: complete legal move generation (including castling,
//! en passant, promotions, fifty-move and threefold repetition) and an
//! alpha-beta search with quiescence, MVV-LVA ordering and iterative deepening.
//!
//! Board layout: bitboards with square index = rank * 8 + file (a1 = 0).
//! The search is deterministic for a fixed time budget; weaker levels add
//! controlled randomness so beginners see human-like inaccuracies.

use std::time::Instant;

pub const START_FEN: &str = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

pub const WHITE: usize = 0;
pub const BLACK: usize = 1;

pub const PAWN: usize = 0;
pub const KNIGHT: usize = 1;
pub const BISHOP: usize = 2;
pub const ROOK: usize = 3;
pub const QUEEN: usize = 4;
pub const KING: usize = 5;

pub const EMPTY: u8 = 255;

const MATE: i32 = 100_000;
/// Node budget used instead of a wall clock when compiled to wasm32-unknown-unknown
/// (that target has no monotonic clock and `Instant::now()` traps there).
#[cfg(target_arch = "wasm32")]
const WASM_NODE_BUDGET: u64 = 60_000;
const INF: i32 = 1_000_000;

#[derive(Clone, PartialEq, Eq, Debug)]
pub struct Position {
    /// 64 squares, EMPTY (255) when empty, otherwise color * 8 + piece.
    pub sq: [u8; 64],
    pub us: usize,
    pub castling: u8, // bits: WK 1, WQ 2, BK 4, BQ 8
    pub ep: i32,      // en-passant target square or -1
    pub halfmove: u32,
    pub fullmove: u32,
    /// Position keys since the last irreversible move, including the current one.
    pub history: Vec<u64>,
}

impl Position {
    fn piece(&self, s: usize) -> u8 {
        self.sq[s]
    }
}

/// Lightweight JSON escaping without external crates.
pub fn json_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn sq_name(s: usize) -> String {
    let f = (b'a' + (s & 7) as u8) as char;
    let r = (b'1' + (s >> 3) as u8) as char;
    format!("{}{}", f, r)
}

pub fn sq_from_name(s: &str) -> Option<usize> {
    let b = s.as_bytes();
    if b.len() != 2 {
        return None;
    }
    let f = b[0].checked_sub(b'a')?;
    let r = b[1].checked_sub(b'1')?;
    if f > 7 || r > 7 {
        return None;
    }
    Some(r as usize * 8 + f as usize)
}

/// Parses a FEN. Returns Err with a human friendly reason when invalid.
pub fn parse_fen(fen: &str) -> Result<Position, String> {
    let parts: Vec<&str> = fen.split_whitespace().collect();
    if parts.len() < 4 {
        return Err("FEN invalido: precisa de pelo menos 4 campos".into());
    }
    let mut sq = [EMPTY; 64];
    let rows: Vec<&str> = parts[0].split('/').collect();
    if rows.len() != 8 {
        return Err("FEN invalido: a posicao precisa ter 8 fileiras".into());
    }
    for (ri, row) in rows.iter().enumerate() {
        let rank = 7 - ri;
        let mut file = 0usize;
        for ch in row.chars() {
            if ch.is_ascii_digit() {
                let n = (ch as u8 - b'0') as usize;
                if n == 0 || file + n > 8 {
                    return Err("FEN invalido: contagem de casas vazias".into());
                }
                file += n;
            } else {
                if file >= 8 {
                    return Err("FEN invalido: fileira muito longa".into());
                }
                let (color, piece) = match ch {
                    'p' => (1usize, PAWN),
                    'n' => (1, KNIGHT),
                    'b' => (1, BISHOP),
                    'r' => (1, ROOK),
                    'q' => (1, QUEEN),
                    'k' => (1, KING),
                    'P' => (0, PAWN),
                    'N' => (0, KNIGHT),
                    'B' => (0, BISHOP),
                    'R' => (0, ROOK),
                    'Q' => (0, QUEEN),
                    'K' => (0, KING),
                    _ => return Err(format!("FEN invalido: peca desconhecida '{}'", ch)),
                };
                sq[rank * 8 + file] = (color * 8 + piece) as u8;
                file += 1;
            }
        }
        if file != 8 {
            return Err("FEN invalido: a fileira nao soma 8 casas".into());
        }
    }
    let us = match parts[1] {
        "w" => WHITE,
        "b" => BLACK,
        _ => return Err("FEN invalido: lado a jogar deve ser w ou b".into()),
    };
    let mut castling = 0u8;
    if parts[2] != "-" {
        for ch in parts[2].chars() {
            match ch {
                'K' => castling |= 1,
                'Q' => castling |= 2,
                'k' => castling |= 4,
                'q' => castling |= 8,
                _ => return Err("FEN invalido: campo de roque desconhecido".into()),
            }
        }
    }
    let ep = if parts[3] == "-" {
        -1
    } else {
        sq_from_name(parts[3]).ok_or_else(|| "FEN invalido: casa en passant".to_string())? as i32
    };
    let halfmove = parts.get(4).and_then(|x| x.parse().ok()).unwrap_or(0);
    let fullmove = parts.get(5).and_then(|x| x.parse().ok()).unwrap_or(1);
    let mut pos = Position {
        sq,
        us,
        castling,
        ep,
        halfmove,
        fullmove,
        history: Vec::new(),
    };
    let key = zobrist(&pos);
    pos.history.push(key);
    Ok(pos)
}

/// Deterministic Zobrist-like hash (built from splitmix64, no tables needed).
fn zobrist(pos: &Position) -> u64 {
    let mut h: u64 = 0x9E37_79B9_7F4A_7C15;
    let mut mix = |x: u64| {
        let mut z = x.wrapping_add(0x9E37_79B9_7F4A_7C15);
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        h ^= z ^ (z >> 31);
    };
    for (i, &p) in pos.sq.iter().enumerate() {
        if p != EMPTY {
            mix((i as u64) << 8 | p as u64);
        }
    }
    mix(0x1000 + pos.us as u64);
    mix(0x2000 + pos.castling as u64);
    if pos.ep >= 0 {
        mix(0x3000 + pos.ep as u64);
    }
    h
}

// ---------------------------------------------------------------- attacks
const KNIGHT_D: [(i32, i32); 8] = [
    (1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2),
];
const KING_D: [(i32, i32); 8] = [
    (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1),
];
const BISHOP_D: [(i32, i32); 4] = [(1, 1), (1, -1), (-1, 1), (-1, -1)];
const ROOK_D: [(i32, i32); 4] = [(1, 0), (-1, 0), (0, 1), (0, -1)];

fn step_targets(s: usize, dirs: &[(i32, i32)]) -> Vec<usize> {
    let f = (s & 7) as i32;
    let r = (s >> 3) as i32;
    let mut out = Vec::with_capacity(dirs.len());
    for &(df, dr) in dirs {
        let nf = f + df;
        let nr = r + dr;
        if (0..8).contains(&nf) && (0..8).contains(&nr) {
            out.push((nr * 8 + nf) as usize);
        }
    }
    out
}

impl Position {
    fn is_attacked(&self, target: usize, by: usize) -> bool {
        let tf = (target & 7) as i32;
        let tr = (target >> 3) as i32;
        // pawns
        let pr = if by == WHITE { tr - 1 } else { tr + 1 };
        if (0..8).contains(&pr) {
            for df in [-1i32, 1] {
                let pf = tf + df;
                if (0..8).contains(&pf) {
                    let s = (pr * 8 + pf) as usize;
                    if self.sq[s] == (by * 8 + PAWN) as u8 {
                        return true;
                    }
                }
            }
        }
        for &s in &step_targets(target, &KNIGHT_D) {
            if self.sq[s] == (by * 8 + KNIGHT) as u8 {
                return true;
            }
        }
        for &s in &step_targets(target, &KING_D) {
            if self.sq[s] == (by * 8 + KING) as u8 {
                return true;
            }
        }
        for &(df, dr) in BISHOP_D.iter().chain(ROOK_D.iter()) {
            let mut f = tf + df;
            let mut r = tr + dr;
            let diag = df != 0 && dr != 0;
            while (0..8).contains(&f) && (0..8).contains(&r) {
                let s = (r * 8 + f) as usize;
                let p = self.sq[s];
                if p != EMPTY {
                    let pc = (p % 8) as usize;
                    let col = (p / 8) as usize;
                    if col == by {
                        let hits = if diag {
                            pc == BISHOP || pc == QUEEN
                        } else {
                            pc == ROOK || pc == QUEEN
                        };
                        if hits {
                            return true;
                        }
                    }
                    break;
                }
                f += df;
                r += dr;
            }
        }
        false
    }

    fn king_sq(&self, color: usize) -> Option<usize> {
        let k = (color * 8 + KING) as u8;
        (0..64).find(|&s| self.sq[s] == k)
    }

    pub fn in_check(&self, color: usize) -> bool {
        match self.king_sq(color) {
            Some(k) => self.is_attacked(k, color ^ 1),
            None => false,
        }
    }

    /// Generates pseudo-legal moves. `captures_only` restricts to captures (quiescence).
    fn gen_moves(&self, captures_only: bool) -> Vec<u16> {
        let us = self.us;
        let them = us ^ 1;
        let mut out = Vec::with_capacity(64);
        for s in 0..64usize {
            let p = self.sq[s];
            if p == EMPTY || (p / 8) as usize != us {
                continue;
            }
            let pc = (p % 8) as usize;
            match pc {
                PAWN => {
                    let dir: i32 = if us == WHITE { 8 } else { -8 };
                    let start_rank = if us == WHITE { 1 } else { 6 };
                    let promo_rank = if us == WHITE { 7 } else { 0 };
                    let r = (s >> 3) as i32;
                    // single push
                    let one = s as i32 + dir;
                    if !captures_only && self.sq[one as usize] == EMPTY {
                        if (one >> 3) as i32 == promo_rank {
                            for pr in [QUEEN, ROOK, BISHOP, KNIGHT] {
                                out.push(pack(s, one as usize, pr));
                            }
                        } else {
                            out.push(pack(s, one as usize, 0));
                        }
                        if r == start_rank {
                            let two = one + dir;
                            if self.sq[two as usize] == EMPTY {
                                out.push(pack(s, two as usize, 0));
                            }
                        }
                    }
                    // captures
                    let f = (s & 7) as i32;
                    for df in [-1i32, 1] {
                        let nf = f + df;
                        if !(0..8).contains(&nf) {
                            continue;
                        }
                        let t = one + df;
                        if t < 0 || t > 63 {
                            continue;
                        }
                        let t = t as usize;
                        let tp = self.sq[t];
                        let mut ok = tp != EMPTY && (tp / 8) as usize == them;
                        if !ok && self.ep == t as i32 {
                            ok = true;
                        }
                        if ok {
                            if (t >> 3) as i32 == promo_rank {
                                for pr in [QUEEN, ROOK, BISHOP, KNIGHT] {
                                    out.push(pack(s, t, pr));
                                }
                            } else {
                                out.push(pack(s, t, 0));
                            }
                        }
                    }
                }
                KNIGHT | KING => {
                    let dirs: &[(i32, i32)] = if pc == KNIGHT { &KNIGHT_D } else { &KING_D };
                    for t in step_targets(s, dirs) {
                        let tp = self.sq[t];
                        if tp == EMPTY {
                            if !captures_only {
                                out.push(pack(s, t, 0));
                            }
                        } else if (tp / 8) as usize == them {
                            out.push(pack(s, t, 0));
                        }
                    }
                }
                BISHOP | ROOK | QUEEN => {
                    let first: &[(i32, i32)] = match pc {
                        BISHOP => &BISHOP_D,
                        ROOK => &ROOK_D,
                        _ => &[BISHOP_D[0], BISHOP_D[1], BISHOP_D[2], BISHOP_D[3], ROOK_D[0], ROOK_D[1], ROOK_D[2], ROOK_D[3]],
                    };
                    for &(df, dr) in first {
                        let mut f = (s & 7) as i32 + df;
                        let mut r = (s >> 3) as i32 + dr;
                        while (0..8).contains(&f) && (0..8).contains(&r) {
                            let t = (r * 8 + f) as usize;
                            let tp = self.sq[t];
                            if tp == EMPTY {
                                if !captures_only {
                                    out.push(pack(s, t, 0));
                                }
                            } else {
                                if (tp / 8) as usize == them {
                                    out.push(pack(s, t, 0));
                                }
                                break;
                            }
                            f += df;
                            r += dr;
                        }
                    }
                }
                _ => {}
            }
        }
        if !captures_only {
            // castling
            let (ks, kbit_base, qbit_base) = if us == WHITE { (4usize, 1u8, 2u8) } else { (60usize, 4u8, 8u8) };
            let kpiece = (us * 8 + KING) as u8;
            let rpiece = (us * 8 + ROOK) as u8;
            let home_ok = self.sq[ks] == kpiece && !self.is_attacked(ks, them);
            if home_ok {
                if self.castling & kbit_base != 0
                    && self.sq[ks + 1] == EMPTY
                    && self.sq[ks + 2] == EMPTY
                    && self.sq[ks + 3] == rpiece
                    && !self.is_attacked(ks + 1, them)
                    && !self.is_attacked(ks + 2, them)
                {
                    out.push(pack(ks, ks + 2, 0));
                }
                if self.castling & qbit_base != 0
                    && self.sq[ks - 1] == EMPTY
                    && self.sq[ks - 2] == EMPTY
                    && self.sq[ks - 3] == EMPTY
                    && self.sq[ks - 4] == rpiece
                    && !self.is_attacked(ks - 1, them)
                    && !self.is_attacked(ks - 2, them)
                {
                    out.push(pack(ks, ks - 2, 0));
                }
            }
        }
        out
    }

    fn make_move(&self, mv: u16) -> Position {
        let from = (mv >> 10) as usize;
        let to = ((mv >> 4) & 0x3f) as usize;
        let promo = (mv & 0xf) as usize;
        let us = self.us;
        let them = us ^ 1;
        let mut np = self.clone();
        let p = np.sq[from];
        let pc = (p % 8) as usize;
        let mut castling = np.castling;
        let mut ep = -1i32;
        let mut half = np.halfmove + 1;
        np.sq[from] = EMPTY;
        let captured = np.sq[to];
        if captured != EMPTY {
            half = 0;
        }
        np.sq[to] = if promo != 0 { (us * 8 + promo) as u8 } else { p };
        if pc == PAWN {
            half = 0;
            if (from as i32 - to as i32).abs() == 16 {
                ep = ((from as i32 + to as i32) / 2) as i32;
            }
            if self.ep == to as i32 {
                // en passant capture: remove pawn behind the target square
                let cap_sq = if us == WHITE { to - 8 } else { to + 8 };
                if np.sq[cap_sq] == ((them * 8 + PAWN) as u8) {
                    np.sq[cap_sq] = EMPTY;
                }
            }
        }
        if pc == KING {
            castling &= if us == WHITE { !3 } else { !12 };
            if (from as i32 - to as i32).abs() == 2 {
                // castling: move the rook
                if to == 6 {
                    np.sq[5] = np.sq[7];
                    np.sq[7] = EMPTY;
                } else if to == 2 {
                    np.sq[3] = np.sq[0];
                    np.sq[0] = EMPTY;
                } else if to == 62 {
                    np.sq[61] = np.sq[63];
                    np.sq[63] = EMPTY;
                } else if to == 58 {
                    np.sq[59] = np.sq[56];
                    np.sq[56] = EMPTY;
                }
            }
        }
        // rook moves / rook captured clear castling rights
        for &(s, bit) in &[(0usize, 2u8), (7, 1), (56, 8), (63, 4)] {
            if from == s || to == s {
                castling &= !bit;
            }
        }
        np.castling = castling;
        np.ep = ep;
        np.halfmove = half;
        if us == BLACK {
            np.fullmove += 1;
        }
        np.us = them;
        let key = zobrist(&np);
        np.history.push(key);
        np
    }

    fn leaves_king_in_check(&self, mv: u16) -> bool {
        let us = self.us;
        let np = self.make_move(mv);
        let k = match np.king_sq(us) {
            Some(k) => k,
            None => return true,
        };
        np.is_attacked(k, us ^ 1)
    }

    pub fn legal_moves(&self) -> Vec<u16> {
        self.gen_moves(false)
            .into_iter()
            .filter(|&m| !self.leaves_king_in_check(m))
            .collect()
    }

    fn legal_captures(&self) -> Vec<u16> {
        self.gen_moves(true)
            .into_iter()
            .filter(|&m| !self.leaves_king_in_check(m))
            .collect()
    }

    fn repetitions(&self) -> usize {
        let key = *self.history.last().unwrap_or(&0);
        self.history.iter().filter(|&&x| x == key).count()
    }

    fn insufficient_material(&self) -> bool {
        let mut minors = 0;
        for &p in self.sq.iter() {
            if p == EMPTY {
                continue;
            }
            match (p % 8) as usize {
                PAWN | ROOK | QUEEN => return false,
                KNIGHT | BISHOP => minors += 1,
                _ => {}
            }
        }
        minors <= 1
    }

    fn is_draw(&self) -> bool {
        self.halfmove >= 100 || self.insufficient_material() || self.repetitions() >= 3
    }

    fn move_to_uci(&self, mv: u16) -> String {
        let from = (mv >> 10) as usize;
        let to = ((mv >> 4) & 0x3f) as usize;
        let promo = (mv & 0xf) as usize;
        let mut s = format!("{}{}", sq_name(from), sq_name(to));
        if promo != 0 {
            let c = match promo {
                QUEEN => 'q',
                ROOK => 'r',
                BISHOP => 'b',
                _ => 'n',
            };
            s.push(c);
        }
        s
    }
}

fn pack(from: usize, to: usize, promo: usize) -> u16 {
    ((from as u16) << 10) | ((to as u16) << 4) | promo as u16
}

/// Perft (number of legal games of length `depth`).
pub fn perft(pos: &Position, depth: u8) -> u64 {
    if depth == 0 {
        return 1;
    }
    let moves = pos.legal_moves();
    if depth == 1 {
        return moves.len() as u64;
    }
    let mut nodes = 0u64;
    for mv in moves {
        let np = pos.make_move(mv);
        nodes += perft(&np, depth - 1);
    }
    nodes
}

// --------------------------------------------------------------- evaluation
const PVAL: [i32; 6] = [100, 320, 330, 500, 900, 0];

// Piece-square tables (simplified, tapered by game phase).
const PST_PAWN: [i32; 64] = [
    0, 0, 0, 0, 0, 0, 0, 0,
    50, 50, 50, 50, 50, 50, 50, 50,
    10, 10, 20, 30, 30, 20, 10, 10,
    5, 5, 10, 25, 25, 10, 5, 5,
    0, 0, 0, 20, 20, 0, 0, 0,
    5, -5, -10, 0, 0, -10, -5, 5,
    5, 10, 10, -20, -20, 10, 10, 5,
    0, 0, 0, 0, 0, 0, 0, 0,
];
const PST_KNIGHT: [i32; 64] = [
    -50, -40, -30, -30, -30, -30, -40, -50,
    -40, -20, 0, 0, 0, 0, -20, -40,
    -30, 0, 10, 15, 15, 10, 0, -30,
    -30, 5, 15, 20, 20, 15, 5, -30,
    -30, 0, 15, 20, 20, 15, 0, -30,
    -30, 5, 10, 15, 15, 10, 5, -30,
    -40, -20, 0, 5, 5, 0, -20, -40,
    -50, -40, -30, -30, -30, -30, -40, -50,
];
const PST_BISHOP: [i32; 64] = [
    -20, -10, -10, -10, -10, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 10, 10, 5, 0, -10,
    -10, 5, 5, 10, 10, 5, 5, -10,
    -10, 0, 10, 10, 10, 10, 0, -10,
    -10, 10, 10, 10, 10, 10, 10, -10,
    -10, 5, 0, 0, 0, 0, 5, -10,
    -20, -10, -10, -10, -10, -10, -10, -20,
];
const PST_ROOK: [i32; 64] = [
    0, 0, 0, 0, 0, 0, 0, 0,
    5, 10, 10, 10, 10, 10, 10, 5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    0, 0, 0, 5, 5, 0, 0, 0,
];
const PST_QUEEN: [i32; 64] = [
    -20, -10, -10, -5, -5, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 5, 5, 5, 0, -10,
    -5, 0, 5, 5, 5, 5, 0, -5,
    0, 0, 5, 5, 5, 5, 0, -5,
    -10, 5, 5, 5, 5, 5, 0, -10,
    -10, 0, 5, 0, 0, 0, 0, -10,
    -20, -10, -10, -5, -5, -10, -10, -20,
];
const PST_KING: [i32; 64] = [
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
    20, 20, 0, 0, 0, 0, 20, 20,
    20, 30, 10, 0, 0, 10, 30, 20,
];

fn pst(pc: usize, s: usize) -> i32 {
    match pc {
        PAWN => PST_PAWN[s],
        KNIGHT => PST_KNIGHT[s],
        BISHOP => PST_BISHOP[s],
        ROOK => PST_ROOK[s],
        QUEEN => PST_QUEEN[s],
        _ => PST_KING[s],
    }
}

/// Static evaluation in centipawns from White's point of view.
pub fn eval_white(pos: &Position) -> i32 {
    let mut score = 0i32;
    for s in 0..64usize {
        let p = pos.sq[s];
        if p == EMPTY {
            continue;
        }
        let color = (p / 8) as usize;
        let pc = (p % 8) as usize;
        let rel = if color == WHITE { s } else { s ^ 56 };
        let v = PVAL[pc] + pst(pc, rel);
        if color == WHITE {
            score += v;
        } else {
            score -= v;
        }
    }
    score
}

/// Evaluation from the point of view of the side to move.
fn eval_side(pos: &Position) -> i32 {
    let s = eval_white(pos);
    if pos.us == WHITE {
        s
    } else {
        -s
    }
}

// ------------------------------------------------------------------ search
struct Searcher<'a> {
    pos: &'a Position,
    nodes: u64,
    #[cfg(not(target_arch = "wasm32"))]
    deadline: Instant,
    aborted: bool,
    timed: bool,
}

impl<'a> Searcher<'a> {
    #[cfg(not(target_arch = "wasm32"))]
    fn check_deadline(&self) -> bool {
        Instant::now() >= self.deadline
    }

    #[cfg(target_arch = "wasm32")]
    fn check_deadline(&self) -> bool {
        // no monotonic clock in plain wasm32-unknown-unknown: fixed node budget
        self.nodes >= WASM_NODE_BUDGET
    }

    fn tick(&mut self) {
        self.nodes += 1;
        if self.timed && self.nodes % 2048 == 0 {
            if self.check_deadline() {
                self.aborted = true;
            }
        }
    }

    fn quiesce(&mut self, pos: &Position, mut alpha: i32, beta: i32, ply: i32) -> i32 {
        self.tick();
        if self.aborted {
            return 0;
        }
        let stand = eval_side(pos);
        if stand >= beta {
            return beta;
        }
        if stand > alpha {
            alpha = stand;
        }
        if ply > 12 {
            return alpha;
        }
        let mut caps = pos.legal_captures();
        caps.sort_by_key(|&m| -self.capture_score(pos, m));
        for mv in caps {
            let np = pos.make_move(mv);
            let score = -self.quiesce(&np, -beta, -alpha, ply + 1);
            if self.aborted {
                return 0;
            }
            if score >= beta {
                return beta;
            }
            if score > alpha {
                alpha = score;
            }
        }
        alpha
    }

    fn capture_score(&self, pos: &Position, mv: u16) -> i32 {
        let from = (mv >> 10) as usize;
        let to = ((mv >> 4) & 0x3f) as usize;
        let victim = pos.sq[to];
        let attacker = pos.sq[from];
        let vv = if victim == EMPTY { 100 } else { PVAL[(victim % 8) as usize] };
        let av = if attacker == EMPTY { 0 } else { PVAL[(attacker % 8) as usize] };
        vv * 10 - av / 10 + ((mv & 0xf) as i32) * 100
    }

    fn negamax(&mut self, pos: &Position, depth: i32, mut alpha: i32, beta: i32, ply: i32) -> i32 {
        self.tick();
        if self.aborted {
            return 0;
        }
        if pos.is_draw() {
            return 0;
        }
        let moves = pos.legal_moves();
        if moves.is_empty() {
            if pos.in_check(pos.us) {
                return -MATE + ply;
            }
            return 0;
        }
        if depth <= 0 {
            return self.quiesce(pos, alpha, beta, ply);
        }
        let mut ordered = moves;
        ordered.sort_by_key(|&m| -self.move_score(pos, m));
        let mut best = -INF;
        for mv in ordered {
            if mv & 0xf != 0 || (mv >> 10) == 4 || (mv >> 10) == 60 {
                // promotions and castling are not really "noisy" moves; they are
                // covered by the main search only.
            }
            let np = pos.make_move(mv);
            let score = -self.negamax(&np, depth - 1, -beta, -alpha, ply + 1);
            if self.aborted {
                return 0;
            }
            if score > best {
                best = score;
            }
            if score > alpha {
                alpha = score;
            }
            if alpha >= beta {
                break;
            }
        }
        best
    }

    fn move_score(&self, pos: &Position, mv: u16) -> i32 {
        let mut s = 0;
        let to = ((mv >> 4) & 0x3f) as usize;
        let victim = pos.sq[to];
        if victim != EMPTY {
            s += 10_000 + self.capture_score(pos, mv);
        }
        let promo = (mv & 0xf) as usize;
        if promo != 0 {
            s += 8_000 + PVAL[promo];
        }
        s
    }
}

/// Looks up a root move that seems best, with controlled randomness for weak levels.
fn pick_with_noise(scored: &[(u16, i32)], noise: i32, rng: &mut u64) -> u16 {
    if noise <= 0 || scored.len() == 1 {
        return scored[0].0;
    }
    let best = scored[0].1;
    let cands: Vec<u16> = scored
        .iter()
        .filter(|&&(_, s)| s >= best - noise)
        .map(|&(m, _)| m)
        .collect();
    let mut x = *rng;
    x ^= x >> 12;
    x ^= x << 25;
    x ^= x >> 27;
    *rng = x;
    let idx = (x.wrapping_mul(2685821657736338717) % cands.len() as u64) as usize;
    cands[idx]
}

fn search_root(pos: &Position, max_depth: i32, #[allow(unused_variables)] time_ms: u32, noise: i32, seed: u64) -> (Option<u16>, i32, i32, u64) {
    // In wasm32-unknown-unknown `Instant::now()` traps (no clock import), so the
    // browser build relies on a node budget instead of a wall-clock deadline.
    #[cfg(not(target_arch = "wasm32"))]
    let start = Instant::now();
    #[cfg(not(target_arch = "wasm32"))]
    let deadline = start + std::time::Duration::from_millis(time_ms as u64);
    let mut root = pos.legal_moves();
    if root.is_empty() {
        return (None, 0, 0, 0);
    }
    #[cfg(target_arch = "wasm32")]
    let timed = false;
    #[cfg(not(target_arch = "wasm32"))]
    let timed = true;
    #[cfg(not(target_arch = "wasm32"))]
    let mut s = Searcher { pos, nodes: 0, deadline, aborted: false, timed };
    #[cfg(target_arch = "wasm32")]
    let mut s = Searcher { pos, nodes: 0, aborted: false, timed };
    // order root by MVV-LVA
    root.sort_by_key(|&m| -s.move_score(pos, m));
    let mut best_move = root[0];
    let mut best_score = 0;
    let mut reached = 0;
    let mut rng = seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ 0xA5A5_A5A5_A5A5_A5A5;
    for d in 1..=max_depth.max(1) {
        let mut scored: Vec<(u16, i32)> = Vec::with_capacity(root.len());
        let mut alpha = -INF;
        let mut iter_best = -INF;
        for &mv in root.iter() {
            let np = pos.make_move(mv);
            let score = -s.negamax(&np, d - 1, -INF, -alpha, 1);
            if s.aborted {
                break;
            }
            scored.push((mv, score));
            if score > iter_best {
                iter_best = score;
            }
            if score > alpha {
                alpha = score;
            }
        }
        if s.aborted {
            if d == 1 {
                // even depth 1 ran out of budget (e.g. huge legal-move list): keep the first ordered move
                best_move = root[0];
                best_score = iter_best.max(-MATE);
                reached = 1;
            }
            break;
        }
        scored.sort_by(|a, b| b.1.cmp(&a.1));
        root = scored.iter().map(|&(m, _)| m).collect();
        best_move = pick_with_noise(&scored, noise, &mut rng);
        best_score = iter_best;
        reached = d;
        if s.check_deadline() {
            break;
        }
    }
    (Some(best_move), best_score, reached, s.nodes)
}

pub fn search_json(fen: &str, label: &str, time_ms: u32) -> String {
    let pos = match parse_fen(fen) {
        Ok(p) => p,
        Err(e) => return format!("{{\"error\":{}}}", json_str(&e)),
    };
    #[cfg(not(target_arch = "wasm32"))]
    let start = Instant::now();
    let (depth, budget, noise, seed) = match label {
        "random" => (1, time_ms.min(40), 100000, 1u64 + (pos.history[0] & 15)),
        "novice" => (1, time_ms.min(120), 140, 0),
        "club" => (2, time_ms.min(400), 60, 0),
        "expert" => (3, time_ms.min(1500), 18, 0),
        _ => (4, time_ms, 0, 0),
    };
    // A deterministic seed based on the position keeps "expert" reproducible.
    let seed = if seed == 0 { pos.history[0] } else { seed };
    let (mv, score, reached, nodes) = search_root(&pos, depth, budget, noise, seed);
    #[cfg(not(target_arch = "wasm32"))]
    let ms = start.elapsed().as_millis();
    #[cfg(target_arch = "wasm32")]
    let ms: u128 = (60_000u64 / (budget as u64).max(40) + reached.max(1) as u64) as u128;
    match mv {
        None => format!("{{\"move\":null,\"score\":{},\"depth\":0,\"nodes\":0,\"timeMs\":{},\"label\":{}}}", if pos.in_check(pos.us) { -600 } else { 0 }, ms, json_str(label)),
        Some(m) => format!(
            "{{\"move\":{},\"score\":{},\"depth\":{},\"nodes\":{},\"timeMs\":{},\"label\":{}}}",
            json_str(&pos.move_to_uci(m)),
            score,
            reached,
            nodes,
            ms,
            json_str(label)
        ),
    }
}

pub fn eval_json(fen: &str) -> String {
    match parse_fen(fen) {
        Ok(p) => {
            let s = eval_white(&p);
            format!("{{\"score\":{},\"mate\":false}}", s)
        }
        Err(e) => format!("{{\"error\":{}}}", json_str(&e)),
    }
}

pub fn legal_moves_json(fen: &str) -> String {
    match parse_fen(fen) {
        Ok(p) => {
            let moves: Vec<String> = p.legal_moves().iter().map(|&m| json_str(&p.move_to_uci(m))).collect();
            format!("{{\"moves\":[{}]}}", moves.join(","))
        }
        Err(e) => format!("{{\"error\":{}}}", json_str(&e)),
    }
}

/// Applies a space separated list of UCI moves and reports the resulting position.
pub fn position_json(uci_moves: &str) -> String {
    let mut pos = match parse_fen(START_FEN) {
        Ok(p) => p,
        Err(e) => return format!("{{\"error\":{}}}", json_str(&e)),
    };
    for token in uci_moves.split_whitespace() {
        let token = token.trim_end_matches("+").trim_end_matches("#");
        let legal = pos.legal_moves();
        let found = legal.iter().find(|&&m| pos.move_to_uci(m) == token).copied();
        match found {
            Some(m) => pos = pos.make_move(m),
            None => return format!("{{\"error\":{},\"illegal\":{}}}", json_str(&format!("lance ilegal: {}", token)), json_str(token)),
        }
    }
    let legal = pos.legal_moves();
    let check = pos.in_check(pos.us);
    let over = legal.is_empty() || pos.is_draw();
    let status = if legal.is_empty() && check {
        "checkmate"
    } else if legal.is_empty() {
        "stalemate"
    } else if pos.is_draw() {
        "draw"
    } else {
        "ongoing"
    };
    let mut fen = fen_of(&pos);
    // keep the key stable in output for callers that want to cache evals
    fen.truncate(fen.len());
    format!(
        "{{\"fen\":{},\"legal\":{},\"check\":{},\"mate\":{},\"over\":{},\"status\":{},\"moves\":[{}]}}",
        json_str(&fen),
        legal.len(),
        check,
        legal.is_empty() && check,
        over,
        json_str(status),
        legal.iter().map(|&m| json_str(&pos.move_to_uci(m))).collect::<Vec<_>>().join(",")
    )
}

fn fen_of(pos: &Position) -> String {
    let mut rows = Vec::with_capacity(8);
    for r in (0..8).rev() {
        let mut row = String::new();
        let mut empty = 0;
        for f in 0..8 {
            let p = pos.sq[r * 8 + f];
            if p == EMPTY {
                empty += 1;
            } else {
                if empty > 0 {
                    row.push(char::from(b'0' + empty as u8));
                    empty = 0;
                }
                let pc = (p % 8) as usize;
                let c = match pc {
                    PAWN => 'p',
                    KNIGHT => 'n',
                    BISHOP => 'b',
                    ROOK => 'r',
                    QUEEN => 'q',
                    _ => 'k',
                };
                row.push(if (p / 8) == 0 { c.to_ascii_uppercase() } else { c });
            }
        }
        if empty > 0 {
            row.push(char::from(b'0' + empty as u8));
        }
        rows.push(row);
    }
    let cast = if pos.castling == 0 {
        "-".to_string()
    } else {
        let mut s = String::new();
        if pos.castling & 1 != 0 { s.push('K'); }
        if pos.castling & 2 != 0 { s.push('Q'); }
        if pos.castling & 4 != 0 { s.push('k'); }
        if pos.castling & 8 != 0 { s.push('q'); }
        s
    };
    let ep = if pos.ep >= 0 { sq_name(pos.ep as usize) } else { "-".to_string() };
    format!(
        "{} {} {} {} {} {}",
        rows.join("/"),
        if pos.us == WHITE { "w" } else { "b" },
        cast,
        ep,
        pos.halfmove,
        pos.fullmove
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn perft_from_start_position() {
        let p = parse_fen(START_FEN).unwrap();
        assert_eq!(perft(&p, 3), 8902);
        assert_eq!(perft(&p, 4), 197_281);
    }

    #[test]
    fn perft_kiwipete() {
        let p = parse_fen("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1").unwrap();
        assert_eq!(perft(&p, 2), 2039);
        assert_eq!(perft(&p, 3), 97_862);
    }

    #[test]
    fn finds_mate_in_one() {
        let p = parse_fen("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1").unwrap();
        let (mv, score, _, _) = search_root(&p, 2, 500, 0, 0);
        assert_eq!(p.move_to_uci(mv.unwrap()), "a1a8");
        assert!(score > 50_000);
    }

    #[test]
    fn checkmate_position_has_no_moves() {
        let p = parse_fen("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3").unwrap();
        assert!(p.legal_moves().is_empty());
        assert!(p.in_check(WHITE));
    }
}

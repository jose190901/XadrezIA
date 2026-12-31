//! Xadrez IA core engine (Rust).
//!
//! Compiles both to `wasm32-unknown-unknown` (used by the browser UI through a
//! tiny hand-written ABI, no wasm-bindgen needed) and to a native Windows DLL
//! (used by the C++ engine / C# trainer through `xadrezia_core.h` in cpp/).
//!
//! ABI: all functions are `extern "C"` and use only i32 / pointers to
//! NUL-terminated UTF-8 strings (or buffers + len). Strings returned to the
//! caller live in a thread-local buffer and stay valid until the next call.
#![allow(clippy::missing_safety_doc)]

mod engine;

use std::cell::RefCell;

thread_local! {
    static OUT: RefCell<String> = const { RefCell::new(String::new()) };
}

/// Shared with the caller: copy the last returned string into `dst` (max `cap` bytes, no NUL).
#[no_mangle]
pub extern "C" fn xa_out_copy(dst: *mut u8, cap: usize) -> usize {
    OUT.with(|o| {
        let s = o.borrow();
        let b = s.as_bytes();
        let n = b.len().min(cap);
        unsafe {
            std::ptr::copy_nonoverlapping(b.as_ptr(), dst, n);
        }
        b.len()
    })
}

/// Length in bytes of the last returned string.
#[no_mangle]
pub extern "C" fn xa_out_len() -> usize {
    OUT.with(|o| o.borrow().len())
}

fn ret(s: String) -> i32 {
    let n = s.len() as i32;
    OUT.with(|o| *o.borrow_mut() = s);
    n
}

unsafe fn cstr<'a>(p: *const u8) -> &'a str {
    if p.is_null() {
        return "";
    }
    std::ffi::CStr::from_ptr(p as *const std::ffi::c_char)
        .to_str()
        .unwrap_or("")
}

#[no_mangle]
pub extern "C" fn xa_version() -> i32 {
    ret(format!("xadrezia-core {}", env!("CARGO_PKG_VERSION")))
}

/// Perft: counts leaf nodes at `depth` from a FEN (default start position).
/// Returns -1 on invalid FEN (see xa_perft_name for the reason).
#[no_mangle]
pub extern "C" fn xa_perft(fen: *const u8, depth: i32) -> i32 {
    let f = unsafe { cstr(fen) };
    let f = if f.is_empty() { engine::START_FEN } else { f };
    match engine::parse_fen(f) {
        Ok(pos) => engine::perft(&pos, depth.max(0) as u8) as i32,
        Err(e) => {
            ret(e);
            -1
        }
    }
}

fn out_copy(dst: *mut u8, cap: usize) {
    OUT.with(|o| {
        let s = o.borrow();
        let b = s.as_bytes();
        let n = b.len().min(cap);
        unsafe { std::ptr::copy_nonoverlapping(b.as_ptr(), dst, n) }
    });
}

fn out_put(s: String, dst: *mut u8, cap: usize) -> i32 {
    if dst.is_null() || cap == 0 {
        return -1;
    }
    let n = s.len() as i32;
    OUT.with(|o| *o.borrow_mut() = s);
    out_copy(dst, cap);
    if (cap as i32) < n {
        n
    } else {
        n
    }
}

/// Best move search. Writes JSON into `dst` (at most `cap` bytes) and returns its length.
/// {"move":"e2e4","score":12,"depth":3,"nodes":123,"timeMs":45,"label":"expert"}
/// `label` is one of: random, novice, club, expert, master, native.
#[no_mangle]
pub extern "C" fn xa_search(fen: *const u8, label: *const u8, time_ms: i32, dst: *mut u8, cap: usize) -> i32 {
    let f = unsafe { cstr(fen) };
    let l = unsafe { cstr(label) };
    let f = if f.is_empty() { engine::START_FEN } else { f };
    out_put(engine::search_json(f, l, time_ms.max(1) as u32), dst, cap)
}

/// Evaluates a FEN (white point of view, centipawns) -> JSON {"score":..,"mate":bool}.
#[no_mangle]
pub extern "C" fn xa_eval(fen: *const u8, dst: *mut u8, cap: usize) -> i32 {
    let f = unsafe { cstr(fen) };
    let f = if f.is_empty() { engine::START_FEN } else { f };
    out_put(engine::eval_json(f), dst, cap)
}

/// Legal moves for a FEN -> JSON {"moves":["e2e4",...]}.
#[no_mangle]
pub extern "C" fn xa_legal_moves(fen: *const u8, dst: *mut u8, cap: usize) -> i32 {
    let f = unsafe { cstr(fen) };
    let f = if f.is_empty() { engine::START_FEN } else { f };
    out_put(engine::legal_moves_json(f), dst, cap)
}

/// UCI move list -> JSON {"fen":"..","legal":n,"check":bool,"mate":bool,"over":bool,"status":".."}.
#[no_mangle]
pub extern "C" fn xa_position(uci_moves: *const u8, dst: *mut u8, cap: usize) -> i32 {
    let m = unsafe { cstr(uci_moves) };
    out_put(engine::position_json(m), dst, cap)
}

/// Returns the last error/description string written by xa_perft or others.
#[no_mangle]
pub extern "C" fn xa_last_message(dst: *mut u8, cap: usize) -> i32 {
    if dst.is_null() || cap == 0 {
        return -1;
    }
    out_copy(dst, cap);
    OUT.with(|o| o.borrow().len() as i32)
}

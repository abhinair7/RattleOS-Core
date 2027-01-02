//! The part of the engine that reads questions, built for a browser. It is the same source as in `engine/`, and nothing is copied.
//!
//! The page asks for `room`, writes the question and the records there as JSON, and calls `answer`. What `said` points at is the answer.

#![allow(dead_code)] // The rest of these files is for the engine on a computer.

#[path = "../../../engine/src/access.rs"]
mod access;
#[path = "../../../engine/src/ask.rs"]
mod ask;
#[path = "../../../engine/src/called.rs"]
mod called;
#[path = "../../../engine/src/day.rs"]
mod day;
#[path = "../../../engine/src/words.rs"]
mod words;

mod base {
    pub use crate::day::days;
}
mod supply {
    pub use crate::day::date;
}

use serde_json::{Value, json};
use std::cell::RefCell;

thread_local! {
    static ASKED: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
    static SAID: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
}

#[unsafe(no_mangle)]
pub extern "C" fn room(bytes: usize) -> *mut u8 {
    ASKED.with_borrow_mut(|v| {
        v.clear();
        v.resize(bytes, 0);
        v.as_mut_ptr()
    })
}

/// Answers what was written into the room, and returns how long the answer is.
#[unsafe(no_mangle)]
pub extern "C" fn answer() -> usize {
    let said = ASKED.with_borrow(|v| serde_json::from_slice::<Value>(v).map_err(|e| e.to_string()).and_then(|given| match given["job"].as_str() {
        Some("access") => access::run(&given),
        Some("called") => called::run(&given),
        _ => ask::run(&given),
    }));
    let text = said.unwrap_or_else(|error| json!({ "error": error })).to_string().into_bytes();
    SAID.with_borrow_mut(|v| {
        *v = text;
        v.len()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn said() -> *const u8 {
    SAID.with_borrow(|v| v.as_ptr())
}

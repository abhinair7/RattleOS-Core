//! The part of SQLite's C interface that the engine needs. The library is the system's own.

use std::ffi::{CStr, CString, c_char, c_int, c_void};
use std::path::Path;
use std::ptr::{null, null_mut};

#[link(name = "sqlite3")]
unsafe extern "C" {
    fn sqlite3_open_v2(name: *const c_char, db: *mut *mut c_void, flags: c_int, vfs: *const c_char) -> c_int;
    fn sqlite3_close_v2(db: *mut c_void) -> c_int;
    fn sqlite3_errmsg(db: *mut c_void) -> *const c_char;
    fn sqlite3_busy_timeout(db: *mut c_void, ms: c_int) -> c_int;
    fn sqlite3_prepare_v2(db: *mut c_void, sql: *const c_char, len: c_int, out: *mut *mut c_void, tail: *mut *const c_char) -> c_int;
    fn sqlite3_finalize(s: *mut c_void) -> c_int;
    fn sqlite3_step(s: *mut c_void) -> c_int;
    fn sqlite3_reset(s: *mut c_void) -> c_int;
    fn sqlite3_bind_null(s: *mut c_void, at: c_int) -> c_int;
    fn sqlite3_bind_int64(s: *mut c_void, at: c_int, v: i64) -> c_int;
    fn sqlite3_bind_double(s: *mut c_void, at: c_int, v: f64) -> c_int;
    fn sqlite3_bind_text(s: *mut c_void, at: c_int, v: *const c_char, len: c_int, free: isize) -> c_int;
    fn sqlite3_column_count(s: *mut c_void) -> c_int;
    fn sqlite3_column_type(s: *mut c_void, at: c_int) -> c_int;
    fn sqlite3_column_int64(s: *mut c_void, at: c_int) -> i64;
    fn sqlite3_column_double(s: *mut c_void, at: c_int) -> f64;
    fn sqlite3_column_text(s: *mut c_void, at: c_int) -> *const u8;
    fn sqlite3_column_bytes(s: *mut c_void, at: c_int) -> c_int;
    fn sqlite3_last_insert_rowid(db: *mut c_void) -> i64;
}

const ROW: c_int = 100;
const DONE: c_int = 101;
const COPY: isize = -1; // SQLite makes its own copy of a text at once.

#[derive(Clone, Debug, PartialEq)]
pub enum Cell {
    Null,
    Int(i64),
    Real(f64),
    Text(String),
}

pub struct Db(*mut c_void);

pub struct Statement<'a> {
    db: &'a Db,
    raw: *mut c_void,
}

impl Db {
    pub fn open(path: &Path, create: bool) -> Result<Db, String> {
        let name = CString::new(path.to_string_lossy().as_bytes()).map_err(|_| "That isn't a file name.")?;
        let mut raw = null_mut();
        // SAFETY: `name` outlives the call, and SQLite fills `raw` even when it fails, so it is always closed.
        let code = unsafe { sqlite3_open_v2(name.as_ptr(), &mut raw, if create { 6 } else { 2 }, null()) };
        let db = Db(raw);
        if code != 0 {
            return Err(db.why());
        }
        // SAFETY: the handle is open.
        unsafe { sqlite3_busy_timeout(db.0, 10_000) };
        // EXTRA and fullfsync make a commit reach the disk itself, as apps/store.py does for the company's records.
        for setting in ["synchronous=EXTRA", "fullfsync=ON", "trusted_schema=OFF"] {
            db.run(&format!("PRAGMA {setting}"), &[])?;
        }
        Ok(db)
    }

    fn why(&self) -> String {
        if self.0.is_null() {
            return "The file can't be opened.".into();
        }
        // SAFETY: the handle isn't null, and the text is copied before anything else can change it.
        unsafe { CStr::from_ptr(sqlite3_errmsg(self.0)).to_string_lossy().into_owned() }
    }

    pub fn prepare(&self, sql: &str) -> Result<Statement<'_>, String> {
        let text = CString::new(sql).map_err(|_| "The text holds a zero byte.")?;
        let mut raw = null_mut();
        // SAFETY: `text` ends in a zero byte and outlives the call.
        if unsafe { sqlite3_prepare_v2(self.0, text.as_ptr(), -1, &mut raw, null_mut()) } != 0 {
            return Err(self.why());
        }
        Ok(Statement { db: self, raw })
    }

    pub fn run(&self, sql: &str, values: &[Cell]) -> Result<(), String> {
        let mut s = self.prepare(sql)?;
        s.bind(values)?;
        while s.next()?.is_some() {}
        Ok(())
    }

    pub fn all(&self, sql: &str, values: &[Cell]) -> Result<Vec<Vec<Cell>>, String> {
        let mut s = self.prepare(sql)?;
        s.bind(values)?;
        let mut out = Vec::new();
        while let Some(row) = s.next()? {
            out.push(row);
        }
        Ok(out)
    }

    pub fn count(&self, sql: &str, values: &[Cell]) -> Result<i64, String> {
        match self.all(sql, values)?.first().and_then(|r| r.first()) {
            Some(Cell::Int(n)) => Ok(*n),
            _ => Ok(0),
        }
    }

    pub fn last(&self) -> i64 {
        // SAFETY: the handle is open.
        unsafe { sqlite3_last_insert_rowid(self.0) }
    }

    /// Everything that `work` does happens, or none of it.
    pub fn whole<T>(&self, work: impl FnOnce() -> Result<T, String>) -> Result<T, String> {
        self.run("BEGIN IMMEDIATE", &[])?;
        match work().and_then(|done| self.run("COMMIT", &[]).map(|()| done)) {
            Ok(done) => Ok(done),
            Err(why) => {
                let _ = self.run("ROLLBACK", &[]);
                Err(why)
            }
        }
    }
}

impl Drop for Db {
    fn drop(&mut self) {
        // SAFETY: every statement borrows the handle, so none is left. Closing null does nothing.
        unsafe { sqlite3_close_v2(self.0) };
    }
}

impl Statement<'_> {
    pub fn bind(&mut self, values: &[Cell]) -> Result<(), String> {
        // SAFETY: the statement is live, texts are given with their length, and SQLite copies them.
        unsafe {
            sqlite3_reset(self.raw);
            for (i, value) in values.iter().enumerate() {
                let at = c_int::try_from(i + 1).map_err(|_| "Too many values.")?;
                let code = match value {
                    Cell::Null => sqlite3_bind_null(self.raw, at),
                    Cell::Int(v) => sqlite3_bind_int64(self.raw, at, *v),
                    Cell::Real(v) => sqlite3_bind_double(self.raw, at, *v),
                    Cell::Text(v) => {
                        let len = c_int::try_from(v.len()).map_err(|_| "That text is too long.")?;
                        sqlite3_bind_text(self.raw, at, v.as_ptr().cast(), len, COPY)
                    }
                };
                if code != 0 {
                    return Err(self.db.why());
                }
            }
        }
        Ok(())
    }

    pub fn next(&mut self) -> Result<Option<Vec<Cell>>, String> {
        // SAFETY: columns are read only after a step that gave a row, and each text is copied before the next step.
        unsafe {
            match sqlite3_step(self.raw) {
                DONE => Ok(None),
                ROW => Ok(Some(
                    (0..sqlite3_column_count(self.raw))
                        .map(|at| match sqlite3_column_type(self.raw, at) {
                            1 => Cell::Int(sqlite3_column_int64(self.raw, at)),
                            2 => Cell::Real(sqlite3_column_double(self.raw, at)),
                            5 => Cell::Null,
                            _ => {
                                let start = sqlite3_column_text(self.raw, at);
                                let len = sqlite3_column_bytes(self.raw, at) as usize;
                                let bytes = if start.is_null() { &[][..] } else { std::slice::from_raw_parts(start, len) };
                                Cell::Text(String::from_utf8_lossy(bytes).into_owned())
                            }
                        })
                        .collect(),
                )),
                _ => Err(self.db.why()),
            }
        }
    }
}

impl Drop for Statement<'_> {
    fn drop(&mut self) {
        // SAFETY: the statement was prepared, and is finalized once.
        unsafe { sqlite3_finalize(self.raw) };
    }
}

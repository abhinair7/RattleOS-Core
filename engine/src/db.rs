//! Where the rows of a database are: in a file on this computer, or on a PostgreSQL server. The statements are the same for both.

use crate::postgres::{Place, Postgres};
use crate::sqlite::{self, Cell};
use std::cell::RefCell;
use std::path::Path;

const TOGETHER: usize = 500; // Rows that are on their way at once.

pub enum Db {
    File(sqlite::Db),
    Server(Place, RefCell<Option<Postgres>>),
}

impl Db {
    pub fn file(path: &Path, create: bool) -> Result<Db, String> {
        sqlite::Db::open(path, create).map(Db::File)
    }

    /// A file of somebody else's. SQLite itself refuses to write to it.
    pub fn reading(path: &Path) -> Result<Db, String> {
        sqlite::Db::reading(path).map(Db::File)
    }

    pub fn server(place: &Place) -> Result<Db, String> {
        Ok(Db::Server(place.clone(), RefCell::new(Some(Postgres::open(place)?))))
    }

    pub fn place(&self) -> Option<&Place> {
        match self { Db::Server(place, _) => Some(place), Db::File(_) => None }
    }

    /// The word for one thing in a file, and on a server.
    pub fn says<'a>(&self, file: &'a str, server: &'a str) -> &'a str {
        if self.place().is_some() { server } else { file }
    }

    /// Something about the open connection to the server.
    pub fn about(&self, key: &str) -> String {
        match self {
            Db::Server(_, held) => held.borrow().as_ref().and_then(|p| if key == "asked" { p.asked.then(|| "yes".into()) } else { p.about.get(key).cloned() }).unwrap_or_default(),
            Db::File(_) => String::new(),
        }
    }

    pub fn all(&self, sql: &str, values: &[Cell]) -> Result<Vec<Vec<Cell>>, String> {
        match self {
            Db::File(db) => db.all(sql, values),
            Db::Server(_, held) => held.borrow_mut().as_mut().ok_or("The connection is closed.")?.ask(sql, &[values]).map(|(rows, _)| rows),
        }
    }

    pub fn run(&self, sql: &str, values: &[Cell]) -> Result<(), String> {
        self.all(sql, values).map(|_| ())
    }

    pub fn count(&self, sql: &str, values: &[Cell]) -> Result<i64, String> {
        Ok(match self.all(sql, values)?.first().and_then(|r| r.first()) { Some(Cell::Int(n)) => *n, _ => 0 })
    }

    /// One statement for many rows, without waiting for each.
    pub fn many(&self, sql: &str, rows: impl Iterator<Item = Result<Vec<Cell>, String>>) -> Result<(), String> {
        match self {
            Db::File(db) => {
                let mut s = db.prepare(sql)?;
                for row in rows {
                    s.bind(&row?)?;
                    s.next()?;
                }
                Ok(())
            }
            Db::Server(_, held) => {
                let mut held = held.borrow_mut();
                let to = held.as_mut().ok_or("The connection is closed.")?;
                let mut wait: Vec<Vec<Cell>> = Vec::new();
                for row in rows {
                    wait.push(row?);
                    if wait.len() == TOGETHER {
                        to.ask(sql, &wait.iter().map(Vec::as_slice).collect::<Vec<_>>())?;
                        wait.clear();
                    }
                }
                if wait.is_empty() { Ok(()) } else { to.ask(sql, &wait.iter().map(Vec::as_slice).collect::<Vec<_>>()).map(|_| ()) }
            }
        }
    }

    fn within<T>(&self, begin: &[&str], work: impl FnOnce() -> Result<T, String>) -> Result<T, String> {
        let end = |keep: bool| match self {
            Db::File(db) => db.run(if keep { "COMMIT" } else { "ROLLBACK" }, &[]),
            Db::Server(_, held) => held.borrow_mut().as_mut().ok_or("The connection is closed.")?.end(keep),
        };
        self.run(begin[0], &[])?;
        match begin[1..].iter().try_for_each(|sql| self.run(sql, &[])).and_then(|()| work()).and_then(|done| end(true).map(|()| done)) {
            Ok(done) => Ok(done),
            Err(why) => {
                let _ = end(false);
                Err(why)
            }
        }
    }

    /// Everything that `work` does happens, or none of it. One at a time, wherever the others are: the change log is a chain.
    pub fn whole<T>(&self, work: impl FnOnce() -> Result<T, String>) -> Result<T, String> {
        self.within(if self.place().is_some() { &["BEGIN", "LOCK TABLE changes IN EXCLUSIVE MODE"] } else { &["BEGIN IMMEDIATE"] }, work)
    }

    /// The same, for a database that is only just being made.
    pub fn first<T>(&self, work: impl FnOnce() -> Result<T, String>) -> Result<T, String> {
        self.within(&[self.says("BEGIN IMMEDIATE", "BEGIN")], work)
    }

    /// Everything that `work` reads is from one moment, while others go on writing.
    pub fn still<T>(&self, work: impl FnOnce() -> Result<T, String>) -> Result<T, String> {
        self.within(&[self.says("BEGIN", "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")], work)
    }
}

impl Drop for Db {
    fn drop(&mut self) {
        if let Db::Server(place, held) = self {
            if let Some(open) = held.get_mut().take() {
                open.rest(place);
            }
        }
    }
}

//! Moving a database between a file on this computer and a PostgreSQL server.
//!
//! 1. Copy: everything is copied in one transaction, read back over a new connection, and compared cell by cell. Nothing else changes.
//! 2. The yes: nobody can write for a moment, what came in since is copied too, all of it is compared again, and the file then says
//!    where the database lives. That one line is the whole switch, so there is no moment at which two places take changes.
//!
//! The old rows stay in the file, untouched, until a person removes them. Moving back works the same way.

use crate::base::{Base, Table, quote, word};
use crate::db::Db;
use crate::postgres::Place;
use crate::sqlite::Cell;
use serde_json::{Value, json};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

const PART: usize = 2000; // Rows that are read at once.
const SHOWN: usize = 5; // Differences that are named for each table.

/// The mark of the copy that was last made from this file. Only a copy that carries it is ours to remove or to use.
fn mark(path: &Path) -> String {
    std::fs::read_to_string(path.with_extension("copy")).unwrap_or_default()
}

fn draft(path: &Path) -> PathBuf {
    path.with_extension("back.sqlite")
}

/// Open the database of this file where it lives now.
pub fn follow(path: &Path) -> Result<Base, String> {
    let open = || Db::file(path, false).map_err(|_| "That database isn't there any more.".to_string()).and_then(Base::at);
    let here = || open().or_else(|_| open()); // Another program may put a new file in its place while this one is read.
    let mut base = here()?;
    let mut again = true;
    for _ in 0..8 {
        let moved = base.held["moved"].clone();
        if moved["server"].is_object() {
            let to = Place::read(&moved["server"])?;
            // Putting a backup in place leads from one schema to the next. Nothing on a server may send us anywhere else.
            if base.db.place().is_some_and(|p| *p != Place { schema: p.schema.clone(), user: p.user.clone(), ..to.clone() }) {
                return Err(format!("The server says that this database is now on {}, port {}. Rattle OS doesn't follow that by itself. If it is right, open it from there.", to.host, to.port));
            }
            let to = base.db.place().map_or(to.clone(), |p| Place { schema: to.schema.clone(), ..p.clone() });
            base = Base::at(Db::server(&to)?).map_err(|why| if why.contains("about") { "The database isn't on the server any more.".into() } else { why })?;
            if base.held["draft"].is_string() {
                // The file says that the database lives there, so the yes was given. Only the last step is missing.
                let held = without(&base.held, &["draft"]);
                match base.whole(|| base.keep(&held)) {
                    Ok(()) => base.held = held,
                    // Another program may have done it at the same moment.
                    Err(why) => { base = Base::at(Db::server(&to)?)?; if base.held["draft"].is_string() { return Err(why) } }
                }
            }
        } else if moved["file"].is_string() {
            // It moved back into a file. If that is ours, it gets its place now.
            let ours = Db::file(&draft(path), false).and_then(Base::at).is_ok_and(|b| b.held["token"] == moved["file"]);
            if ours {
                if let Err(why) = settle(&draft(path), path) { if draft(path).exists() { return Err(why) } } // Gone: another program did it at the same moment.
            } else if !again {
                return Err("This database moved back to a file on another computer.".into());
            }
            again = ours; // Someone else may have done it in the meantime, so look once more.
            base = here()?;
        } else {
            return Ok(base);
        }
    }
    Err("This database points from one place to the next without an end.".into())
}

/// Give a finished file its name, so that it is there after a power cut too.
fn settle(from: &Path, to: &Path) -> Result<(), String> {
    let folder = to.parent().ok_or("That isn't a file.")?;
    std::fs::rename(from, to).and_then(|()| std::fs::File::open(folder)).and_then(|f| f.sync_all()).map_err(|e| e.to_string())
}

fn without(held: &Value, keys: &[&str]) -> Value {
    let mut held = held.clone();
    if let Some(held) = held.as_object_mut() {
        held.retain(|k, _| !keys.contains(&k.as_str()));
    }
    held
}

/// The newest entry of the change log. It covers all entries before it, so two places with the same one had the same changes.
fn tail(base: &Base) -> Result<String, String> {
    match base.db.all("SELECT hash FROM changes ORDER BY id DESC LIMIT 1", &[])?.into_iter().next().and_then(|r| r.into_iter().next()) {
        Some(Cell::Text(hash)) => Ok(hash),
        _ => Err("Damaged: the change log is empty.".into()),
    }
}

fn columns(t: &Table) -> String {
    std::iter::once("id".to_string()).chain(t.columns.iter().map(|c| quote(&c.name))).collect::<Vec<_>>().join(", ")
}

const LOG: &str = "id, at, who, operation, arguments, result, hash";

/// The rows of one table in the order of their numbers, a part at a time.
struct Rows<'a> {
    base: &'a Base,
    sql: String,
    held: std::vec::IntoIter<Vec<Cell>>,
    from: i64,
    more: bool,
}

impl<'a> Rows<'a> {
    fn new(base: &'a Base, table: &str, columns: &str) -> Rows<'a> {
        Rows { base, sql: format!("SELECT {columns} FROM {table} WHERE id>? ORDER BY id LIMIT {PART}"), held: Vec::new().into_iter(), from: i64::MIN, more: true }
    }
}

impl Iterator for Rows<'_> {
    type Item = Result<Vec<Cell>, String>;

    fn next(&mut self) -> Option<Self::Item> {
        if self.held.len() == 0 && self.more {
            match self.base.db.all(&self.sql, &[Cell::Int(self.from)]) {
                Ok(rows) => {
                    self.more = rows.len() == PART;
                    if let Some(Cell::Int(id)) = rows.last().and_then(|r| r.first()) { self.from = *id }
                    self.held = rows.into_iter();
                }
                Err(why) => {
                    self.more = false;
                    return Some(Err(why));
                }
            }
        }
        self.held.next().map(Ok)
    }
}

/// Copy a whole database into an empty place. `from` has to stand still, which the caller sees to.
fn copy(from: &Base, to: Db, extra: &[(&str, &str)]) -> Result<Base, String> {
    let mut to = Base::build(to, from.name.clone(), from.tables.clone());
    for (key, value) in extra {
        to.held[*key] = json!(value);
    }
    if let Some(place) = to.db.place() {
        let long = |n: &str| n.len() > 63;
        if let Some(name) = to.tables.iter().flat_map(|t| std::iter::once(&t.name).chain(t.columns.iter().map(|c| &c.name))).find(|n| long(n)) {
            return Err(format!("PostgreSQL cuts names after 63 bytes, and “{name}” is longer. Give it a shorter one first."));
        }
        let make = format!("CREATE SCHEMA {}", quote(&place.schema));
        to.db.first(|| to.db.run(&make, &[]).and_then(|()| fill(from, &to)))?;
    } else {
        to.db.first(|| fill(from, &to))?;
    }
    Ok(to)
}

fn fill(from: &Base, to: &Base) -> Result<(), String> {
    to.lay()?;
    for t in &from.tables {
        to.db.many(&t.insert(), Rows::new(from, &quote(&t.name), &columns(t))).map_err(|why| format!("{}: {why}", t.name))?;
    }
    to.db.many(&format!("INSERT INTO changes({LOG}) VALUES(?, ?, ?, ?, ?, ?, ?)"), Rows::new(from, "changes", LOG))
}

fn number(row: &[Cell]) -> i64 {
    if let Some(Cell::Int(n)) = row.first() { *n } else { 0 }
}

/// Compare two tables row by row and cell by cell. Both come in the order of their numbers, so one pass finds all that differs.
fn table(one: &mut Rows, two: &mut Rows, t: Option<&Table>) -> Result<Value, String> {
    let (mut a, mut b) = (one.next().transpose()?, two.next().transpose()?);
    let (mut rows, mut there, mut same, mut odd) = (0u64, 0u64, 0u64, Vec::new());
    let give = |i: usize, cell: &Cell| match t {
        Some(t) if i > 0 => t.columns[i - 1].give(cell),
        _ => json!(format!("{cell:?}")),
    };
    while a.is_some() || b.is_some() {
        let (x, y) = (a.as_ref().map_or(i64::MAX, |r| number(r)), b.as_ref().map_or(i64::MAX, |r| number(r)));
        if x == y && a.is_some() && b.is_some() {
            let (p, q) = (a.take().unwrap_or_default(), b.take().unwrap_or_default());
            if p == q {
                same += 1;
            } else if odd.len() < SHOWN {
                let i = p.iter().zip(&q).position(|(x, y)| x != y).unwrap_or(0);
                let name = t.map_or("", |t| if i == 0 { "id" } else { t.columns[i - 1].name.as_str() });
                odd.push(json!({"id": x, "column": name, "was": give(i, p.get(i).unwrap_or(&Cell::Null)), "is": give(i, q.get(i).unwrap_or(&Cell::Null))}));
            }
            (rows, there) = (rows + 1, there + 1);
            (a, b) = (one.next().transpose()?, two.next().transpose()?);
        } else if b.is_none() || a.is_some() && x < y {
            if odd.len() < SHOWN { odd.push(json!({"id": x, "missing": true})) }
            rows += 1;
            a = one.next().transpose()?;
        } else {
            if odd.len() < SHOWN { odd.push(json!({"id": y, "extra": true})) }
            there += 1;
            b = two.next().transpose()?;
        }
    }
    Ok(json!({"rows": rows, "there": there, "same": same, "odd": odd, "fine": rows == there && same == rows}))
}

/// Every record of both places, side by side. `one` has to stand still, which the caller sees to.
fn compare(one: &Base, two: &Base) -> Result<Value, String> {
    two.db.still(|| {
        let mut tables = Vec::new();
        for t in &one.tables {
            let mut said = table(&mut Rows::new(one, &quote(&t.name), &columns(t)), &mut Rows::new(two, &quote(&t.name), &columns(t)), Some(t))?;
            said["name"] = json!(t.name);
            tables.push(said);
        }
        let log = table(&mut Rows::new(one, "changes", LOG), &mut Rows::new(two, "changes", LOG), None)?;
        let shape = one.held["tables"] == two.held["tables"] && one.name == two.name;
        let fine = shape && log["fine"] == json!(true) && tables.iter().all(|t| t["fine"] == json!(true));
        Ok(json!({"tables": tables, "log": log, "fine": fine, "last": tail(one)?}))
    })
}

fn unlike(said: &Value) -> Result<(), String> {
    if said["fine"] == json!(true) { Ok(()) } else { Err("The copy isn't the same as the original, so nothing was changed. Copy it again.".into()) }
}

/// A place on the server that nothing uses yet, and the mark for a new copy. Our last copy makes room if nobody said yes to it.
fn free(place: &Place, path: &Path) -> Result<(Place, String), String> {
    let (db, old, new) = (Db::server(&Place { schema: String::new(), ..place.clone() })?, mark(path), token()?);
    let ours = |place: Place| std::fs::write(path.with_extension("copy"), &new).map(|()| (place, new.clone())).map_err(|e| e.to_string());
    for n in 1..100 {
        let schema = if n == 1 { place.schema.clone() } else { format!("{}_{n}", &place.schema[..place.schema.len().min(59)]) };
        if db.count("SELECT count(*) FROM pg_catalog.pg_namespace WHERE nspname=?", &[Cell::Text(schema.clone())])? == 0 {
            return ours(Place { schema, ..place.clone() });
        }
        let here = Place { schema: schema.clone(), ..place.clone() };
        if !old.is_empty() && Db::server(&here).and_then(Base::at).is_ok_and(|b| b.held["draft"] == json!(old)) {
            db.run(&format!("DROP SCHEMA {} CASCADE", quote(&schema)), &[])?;
            return ours(here);
        }
    }
    Err("There are too many databases of this name on the server.".into())
}

fn token() -> Result<String, String> {
    let mut bytes = [0u8; 16];
    std::fs::File::open("/dev/urandom").and_then(|mut f| std::io::Read::read_exact(&mut f, &mut bytes)).map_err(|e| e.to_string())?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

/// Everything as one new SQLite file, from a database that stands on a server.
pub fn file(base: &Base, to: &Path) -> Result<(), String> {
    if to.exists() {
        return Err("There is a file here already.".into());
    }
    base.db.still(|| {
        copy(base, Db::file(to, true)?, &[])?;
        unlike(&compare(base, &Base::at(Db::file(to, false)?)?)?)
    })
}

/// How the server is set up, and what stands in the way.
fn look(place: &Place) -> Result<Value, String> {
    let db = Db::server(&Place { schema: String::new(), ..place.clone() })?;
    let word = |sql: &str| db.all(sql, &[]).map(|r| match r.into_iter().next().and_then(|r| r.into_iter().next()) { Some(Cell::Text(t)) => t, Some(Cell::Int(n)) => n.to_string(), _ => String::new() });
    let version = db.about("server_version");
    if version.split('.').next().and_then(|v| v.split_whitespace().next()).and_then(|v| v.parse::<u32>().ok()).is_none_or(|v| v < 12) {
        return Err(format!("This is PostgreSQL {version}. Rattle OS needs version 12 or newer, because older ones round numbers when they send them."));
    }
    let mut notes = Vec::new();
    if word("SELECT CAST(has_database_privilege(current_database(), 'CREATE') AS INTEGER)")? != "1" {
        return Err(format!("{} may not make anything in the database {}. Whoever runs the server has to allow it: GRANT CREATE ON DATABASE {} TO {};", place.user, place.database, quote(&place.database), quote(&place.user)));
    }
    if word("SHOW fsync")? != "on" || word("SHOW full_page_writes")? != "on" {
        notes.push("This server is set to answer before a change is safe on its disk. After a power cut, saved changes can be gone.");
    }
    if word("SHOW is_superuser")? == "on" {
        notes.push("This user may do everything on the server. One that owns only this database is safer.");
    }
    if db.about("asked").is_empty() {
        notes.push("This server lets people in without a password.");
    }
    let (mut held, mut others) = (Vec::new(), 0);
    for row in db.all("SELECT n.nspname, CAST(n.nspowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = current_user) AS INTEGER) FROM pg_catalog.pg_namespace n \
        WHERE 2 = (SELECT count(*) FROM pg_catalog.pg_class c WHERE c.relnamespace = n.oid AND c.relkind = 'r' AND c.relname IN ('about', 'changes')) ORDER BY 1 LIMIT 200", &[])? {
        let [Cell::Text(schema), Cell::Int(mine)] = &row[..] else { continue };
        if *mine == 0 { others += 1; continue }
        let Ok(there) = Place::read(&{ let mut p = place.show(); p["schema"] = json!(schema); p }) else { continue };
        if let Ok(b) = Db::server(&there).and_then(Base::at) {
            if b.held["draft"].is_null() && b.held["moved"].is_null() {
                held.push(json!({"schema": schema, "name": b.name, "tables": b.tables.iter().map(|t| &t.name).collect::<Vec<_>>()}));
            }
        }
    }
    Ok(json!({"version": version, "notes": notes, "held": held, "others": others}))
}

/// How many changes a second this disk takes, one after the other, each safe before the next. In a file of its own beside the database.
fn speed(path: &Path) -> Result<f64, String> {
    let to = path.with_extension("speed.sqlite");
    let _ = std::fs::remove_file(&to);
    let db = Db::file(&to, true)?;
    db.run("CREATE TABLE t(id INTEGER PRIMARY KEY, held TEXT)", &[])?;
    let (began, mut n) = (Instant::now(), 0u32);
    while began.elapsed() < Duration::from_millis(400) || n < 5 {
        db.whole(|| db.run("INSERT INTO t(held) VALUES(?)", &[Cell::Text("x".repeat(200))]))?;
        n += 1;
    }
    let took = began.elapsed().as_secs_f64();
    drop(db);
    let _ = std::fs::remove_file(&to);
    Ok(f64::from(n) / took)
}

// The file itself can be replaced during the move. Keep a stable lock beside it
// across transactions, including the final rename. The OS releases it on exit.
fn moving_lock(path: &Path) -> Result<std::fs::File, String> {
    let lock = std::fs::File::options().create(true).truncate(false).read(true).write(true)
        .open(path.with_extension("moving")).map_err(|e| e.to_string())?;
    lock.try_lock().map_err(|e| match e {
        std::fs::TryLockError::WouldBlock => "Another copy or move is in progress. Try again when it finishes.".to_string(),
        std::fs::TryLockError::Error(e) => e.to_string(),
    })?;
    Ok(lock)
}

pub fn run(path: &Path, what: &str, given: &Value) -> Option<Result<Value, String>> {
    let _lock = match what {
        "attach" | "copy" | "move" | "copy back" | "move back" | "forget" | "refill" => match moving_lock(path) {
            Ok(lock) => Some(lock),
            Err(why) => return Some(Err(why)),
        },
        _ => None,
    };
    if what == "move" && Db::file(path, false).and_then(Base::at).is_ok_and(|b| b.held["kept"] == json!(true)) {
        return Some(Err("Rattle OS writes this database itself, so it stays on this computer. A copy can go to a server.".into()));
    }
    Some(match what {
        "where" => home(path),
        "last" => Base::open(path).and_then(|b| tail(&b)).map(|last| json!({"last": last})),
        "speed" => speed(path).map(|n| json!({"each_second": n})),
        "try" => Place::read(&given["server"]).and_then(|p| look(&p)),
        "attach" => attach(path, given),
        "copy" => send(path, given),
        "move" => settled(path, given),
        "copy back" => bring(path),
        "move back" => brought(path, given),
        "forget" => forget(path),
        "snapshot" => word(given, "to").and_then(|to| file(&Base::open(path)?, Path::new(to))).map(|()| json!({})),
        "refill" => refill(path, given),
        _ => return None,
    })
}

/// Where the database lives, how busy it was, and whether old rows are still in the file.
fn home(path: &Path) -> Result<Value, String> {
    let old = Base::at(Db::file(path, false)?)?;
    let base = Base::open(path)?;
    let busiest = base.db.all("SELECT substr(at, 1, 16) m, count(*) n FROM changes GROUP BY substr(at, 1, 16) ORDER BY n DESC, m DESC LIMIT 1", &[])?;
    let busiest = match busiest.first().map(Vec::as_slice) { Some([Cell::Text(at), Cell::Int(n)]) => json!({"at": at, "changes": n}), _ => Value::Null };
    let rows = |b: &Base| b.tables.iter().map(|t| b.db.count(&format!("SELECT count(*) FROM {}", quote(&t.name)), &[])).sum::<Result<i64, String>>();
    let moved = base.db.place().is_some();
    Ok(json!({"server": base.db.place().map(Place::show), "old": if moved { rows(&old).ok() } else { None }, "rows": rows(&base)?, "busiest": busiest, "last": tail(&base)?}))
}

/// Copy to a server and compare. The database stays where it is.
fn send(path: &Path, given: &Value) -> Result<Value, String> {
    let from = Base::at(Db::file(path, false)?)?;
    if !from.held["moved"].is_null() {
        return Err("This database lives on a server already.".into());
    }
    let began = Instant::now();
    let (place, mark) = free(&Place::read(&given["server"])?, path)?;
    let mut said = from.db.still(|| {
        copy(&from, Db::server(&place)?, &[("draft", &mark)])?;
        compare(&from, &Base::at(Db::server(&place)?)?)
    })?;
    (said["server"], said["seconds"]) = (place.show(), json!(began.elapsed().as_secs_f64()));
    Ok(said)
}

/// The yes. From here on the server is the only place that takes changes.
fn settled(path: &Path, given: &Value) -> Result<Value, String> {
    let from = Base::at(Db::file(path, false)?)?;
    if !from.held["moved"].is_null() {
        return Err("This database lives on a server already.".into());
    }
    let mut place = Place::read(&given["server"])?;
    from.whole(|| {
        let to = Base::at(Db::server(&place)?).map_err(|_| "The copy isn't on the server any more. Copy it again.")?;
        if !to.held["draft"].is_string() || to.held["draft"] != json!(mark(path)) {
            return Err("What is there on the server isn't the copy of this database. Copy it again.".into());
        }
        if tail(&from)? != tail(&to)? {
            drop(to);
            let (here, mark) = free(&place, path)?;
            place = here;
            copy(&from, Db::server(&place)?, &[("draft", &mark)])?;
        }
        unlike(&compare(&from, &Base::at(Db::server(&place)?)?)?)?;
        let mut held = from.held.clone();
        held["moved"] = json!({"server": place.show()});
        from.keep(&held)
    })?;
    home(path)
}

fn there(path: &Path) -> Result<Base, String> {
    let base = Base::open(path)?;
    if base.db.place().is_none() {
        return Err("This database lives on this computer already.".into());
    }
    Ok(base)
}

/// Copy from the server into a new file beside the old one, and compare. The server stays the place.
fn bring(path: &Path) -> Result<Value, String> {
    let from = there(path)?;
    let (began, to) = (Instant::now(), draft(path));
    let _ = std::fs::remove_file(&to);
    let mut said = from.db.still(|| {
        copy(&from, Db::file(&to, true)?, &[("token", &token()?)])?;
        compare(&from, &Base::at(Db::file(&to, false)?)?)
    })?;
    said["seconds"] = json!(began.elapsed().as_secs_f64());
    Ok(said)
}

/// The yes to that. The server is closed first, so that nobody can go on writing there.
fn brought(path: &Path, _: &Value) -> Result<Value, String> {
    let (from, to) = (there(path)?, draft(path));
    from.whole(|| {
        let mut held = Base::at(Db::file(&to, false).map_err(|_| "Copy it to this computer first.")?)?;
        if tail(&from)? != tail(&held)? {
            drop(held);
            std::fs::remove_file(&to).map_err(|e| e.to_string())?;
            copy(&from, Db::file(&to, true)?, &[("token", &token()?)])?;
            held = Base::at(Db::file(&to, false)?)?;
        }
        unlike(&compare(&from, &held)?)?;
        let mut closed = from.held.clone();
        closed["moved"] = json!({"file": held.held["token"]});
        from.keep(&closed)
    })?;
    home(path) // Opening it puts the file in its place.
}

/// Use a database that is on a server already, such as one that a colleague moved there.
fn attach(path: &Path, given: &Value) -> Result<Value, String> {
    if path.exists() {
        return Err("There is a database here already.".into());
    }
    let place = Place::read(&given["server"])?;
    let there = Base::at(Db::server(&place)?).map_err(|why| if why.contains("about") { "There is no database of Rattle OS under this name.".into() } else { why })?;
    if !there.held["draft"].is_null() || !there.held["moved"].is_null() {
        return Err("That one isn't in use.".into());
    }
    point(path, &there, &place)?;
    Base::open(path)?.view()
}

/// A file that only says where the database lives.
fn point(path: &Path, base: &Base, place: &Place) -> Result<(), String> {
    let db = Db::file(path, true)?;
    let mut held = without(&base.held, &["draft", "token"]);
    held["moved"] = json!({"server": place.show()});
    let only = Base { db, name: base.name.clone(), tables: Vec::new(), held };
    only.db.first(|| only.db.run("CREATE TABLE about(id INTEGER PRIMARY KEY CHECK(id=1), held TEXT NOT NULL)", &[]).and_then(|()| only.keep(&only.held)))
}

/// Remove the old rows from the file, once the database lives on a server.
fn forget(path: &Path) -> Result<Value, String> {
    let base = there(path)?;
    let place = base.db.place().cloned().ok_or("This database lives on this computer.")?;
    let to = path.with_extension("points.sqlite");
    let _ = std::fs::remove_file(&to);
    point(&to, &base, &place)?;
    settle(&to, path)?;
    home(path)
}

/// Put an earlier copy in place of a database on a server. The rows from before stay on the server, closed.
fn refill(path: &Path, given: &Value) -> Result<Value, String> {
    let (now, from) = (there(path)?, Base::at(Db::file(Path::new(word(given, "from")?), false)?)?);
    if !from.held["moved"].is_null() {
        return Err("That copy holds no rows.".into());
    }
    let (place, mark) = free(now.db.place().ok_or("This database lives on this computer.")?, path)?;
    from.db.still(|| {
        copy(&from, Db::server(&place)?, &[("draft", &mark)])?;
        unlike(&compare(&from, &Base::at(Db::server(&place)?)?)?)
    })?;
    // Everyone who uses the old place is led to the new one.
    let mut closed = now.held.clone();
    closed["moved"] = json!({"server": place.show()});
    now.whole(|| now.keep(&closed))?;
    drop(now);
    let file = Base::at(Db::file(path, false)?)?;
    let mut held = file.held.clone();
    held["moved"] = json!({"server": place.show()});
    file.whole(|| file.keep(&held))?;
    drop(file);
    home(path)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn made(folder: &Path, name: &str) -> Base {
        let mut b = Base::create(&folder.join(name), &json!({"name": "Parts", "at": "2026-12-23T00:00:00", "tables": [{"name": "Items", "columns": [{"name": "Name", "kind": "text"}, {"name": "Weight", "kind": "number"}]}]})).unwrap();
        for i in 0..5 {
            b.change(&json!({"do": "add", "at": "2026-12-23T00:00:01", "table": "Items", "values": {"Name": format!("Bolt {i}"), "Weight": 0.1 * f64::from(i)}})).unwrap();
        }
        b
    }

    #[test]
    fn another_move_cannot_replace_a_pending_copy() {
        let folder = std::env::temp_dir().join(format!("rattleos-lock-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let path = folder.join("a.sqlite");
        let lock = moving_lock(&path).unwrap();
        for action in ["attach", "copy", "move", "copy back", "move back", "forget", "refill"] {
            assert!(run(&path, action, &json!({})).unwrap().unwrap_err().contains("in progress"));
        }
        assert!(moving_lock(&folder.join("b.sqlite")).is_ok());
        drop(lock);
        assert!(moving_lock(&path).is_ok());
        std::fs::remove_dir_all(folder).unwrap();
    }

    #[test]
    fn programs_that_open_it_together_all_find_what_moved_back() {
        let folder = std::env::temp_dir().join(format!("rattleos-together-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        for round in 0..20 {
            let path = folder.join(format!("{round}.sqlite"));
            for (name, key, value) in [(format!("{round}.sqlite"), "moved", json!({"file": "here"})), (format!("{round}.back.sqlite"), "token", json!("here"))] {
                let one = made(&folder, &name);
                let mut held = one.held.clone();
                held[key] = value;
                one.whole(|| one.keep(&held)).unwrap();
            }
            let at_once: Vec<_> = (0..6).map(|_| { let path = path.clone(); std::thread::spawn(move || follow(&path).map(|b| b.held["moved"].is_null())) }).collect();
            for one in at_once { assert_eq!(one.join().unwrap(), Ok(true)); }
        }
        std::fs::remove_dir_all(folder).unwrap();
    }

    #[test]
    fn delayed_switch_cannot_reopen_a_closed_database() {
        let folder = std::env::temp_dir().join(format!("rattleos-switch-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let first = made(&folder, "a.sqlite");
        let open = || Base::at(Db::file(&folder.join("a.sqlite"), false).unwrap()).unwrap();
        let delayed = open();
        let mut closed = first.held.clone();
        closed["moved"] = json!({"file": "destination"});
        first.whole(|| first.keep(&closed)).unwrap();
        assert!(delayed.whole(|| delayed.keep(&delayed.held)).is_err());
        assert_eq!(open().held, closed);
        std::fs::remove_dir_all(folder).unwrap();
    }

    #[test]
    fn whatever_differs_is_found_and_named() {
        let folder = std::env::temp_dir().join(format!("rattleos-moving-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let from = made(&folder, "a.sqlite");
        let fresh = |n: usize| {
            let to = folder.join(format!("b{n}.sqlite"));
            file(&from, &to).unwrap();
            Base::at(Db::file(&to, false).unwrap()).unwrap()
        };
        let good = compare(&from, &fresh(0)).unwrap();
        assert_eq!((&good["fine"], &good["tables"][0]["same"], &good["log"]["rows"]), (&json!(true), &json!(5), &json!(6)));
        // One change of each kind: a value, the least step of a number, a value that is gone, a row gone, one too many, and one with another number.
        for (n, (sql, id)) in [("UPDATE Items SET Name='Bolt 3 ' WHERE id=4", 4), ("UPDATE Items SET Weight=0.30000000000000010 WHERE id=4", 4), ("UPDATE Items SET Weight=NULL WHERE id=1", 1),
            ("DELETE FROM Items WHERE id=5", 5), ("INSERT INTO Items VALUES(9, 'Nut', 1)", 9), ("UPDATE Items SET id=7 WHERE id=5", 5)].iter().enumerate() {
            let to = fresh(n + 1);
            to.db.run(sql, &[]).unwrap();
            let said = compare(&from, &to).unwrap();
            assert_eq!((&said["fine"], &said["tables"][0]["odd"][0]["id"]), (&json!(false), &json!(id)), "{sql}: {said}");
            assert!(unlike(&said).is_err());
        }
        let to = fresh(20);
        to.db.run("DROP TRIGGER changes_stay", &[]).unwrap();
        to.db.run("UPDATE changes SET result='x' WHERE id=2", &[]).unwrap();
        assert_eq!(compare(&from, &to).unwrap()["fine"], json!(false));
        std::fs::remove_dir_all(&folder).unwrap();
    }
}

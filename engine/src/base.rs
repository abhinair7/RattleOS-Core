//! A database that a person made: typed tables, a log of every change, and undo.
//!
//! It is an ordinary SQLite file, or a schema on a PostgreSQL server that the file points to (see moving.rs). The log has the format
//! of apps/store.py, which checks, backs up and restores it.

use crate::db::Db;
use crate::intake;
use crate::moving;
use crate::own;
use crate::sqlite::Cell;
use crate::tied;
use serde_json::{Map, Value, json};
use sha2::{Digest, Sha256};
use std::collections::{BTreeSet, HashMap};
use std::path::Path;

pub const WHOLE: u64 = 20_000; // Rows that a workflow may read from one table
pub const KINDS: [&str; 6] = ["text", "number", "whole", "date", "yes", "choice"];
const MOST: usize = 200_000; // Rows in one import.
const LOG: &str = "CREATE TABLE changes(id INTEGER PRIMARY KEY, at TEXT NOT NULL, who TEXT NOT NULL CHECK(who IN ('person','assistant')),
    operation TEXT NOT NULL, arguments TEXT NOT NULL, result TEXT NOT NULL, hash TEXT NOT NULL)";
/// The log can only grow, by rules that the database itself keeps.
const GROWS: [&str; 2] = ["CREATE TRIGGER changes_stay BEFORE UPDATE ON changes BEGIN SELECT RAISE(ABORT, 'The change log can only grow.'); END",
    "CREATE TRIGGER changes_last BEFORE DELETE ON changes BEGIN SELECT RAISE(ABORT, 'The change log can only grow.'); END"];
const GROWS_THERE: [&str; 2] = ["CREATE FUNCTION changes_stay() RETURNS trigger LANGUAGE plpgsql AS 'BEGIN RAISE EXCEPTION ''The change log can only grow.''; END'",
    "CREATE TRIGGER changes_stay BEFORE UPDATE OR DELETE OR TRUNCATE ON changes FOR EACH STATEMENT EXECUTE FUNCTION changes_stay()"];

#[derive(Clone)]
pub struct Column {
    pub name: String,
    pub kind: String,
    pub choices: Vec<String>,
    /// No AI and no workflow gets to see it, nor that it is there.
    pub apart: bool,
    /// In a question that reaches other tables: which of them holds it, and what it is called there.
    pub tied: Option<(String, String)>,
}

#[derive(Clone)]
pub struct Table {
    pub name: String,
    pub columns: Vec<Column>,
    /// The tables that its rows lead to, for one question.
    pub joins: Vec<tied::Join>,
}

pub struct Base {
    pub db: Db,
    pub name: String,
    pub tables: Vec<Table>,
    /// The description as it is kept: the name and tables, and where the database went if it moved.
    pub held: Value,
}

pub fn quote(name: &str) -> String {
    format!("\"{}\"", name.replace('"', "\"\""))
}

pub fn word<'a>(from: &'a Value, key: &str) -> Result<&'a str, String> {
    from[key].as_str().ok_or_else(|| format!("{key} is missing."))
}

fn name(value: &Value, what: &str) -> Result<String, String> {
    let text = value.as_str().unwrap_or("").trim();
    let fits = |c: char| c.is_alphanumeric() || " _-.,/%()#°&'+$€£@*:?!".contains(c);
    if text.is_empty() || text.chars().count() > 40 || !text.chars().all(fits) {
        return Err(format!("{what} needs a name of at most 40 letters, digits and simple signs."));
    }
    Ok(text.into())
}

impl Column {
    fn read(value: &Value) -> Result<Column, String> {
        let name = name(&value["name"], "Each column")?;
        let kind = value["kind"].as_str().unwrap_or("text").to_string();
        if !KINDS.contains(&kind.as_str()) {
            return Err(format!("{kind} isn't a kind of column."));
        }
        let mut choices: Vec<String> = Vec::new();
        for c in value["choices"].as_array().into_iter().flatten().filter_map(Value::as_str) {
            let c = c.trim();
            if !c.is_empty() && c.len() <= 200 && !choices.iter().any(|x| x == c) {
                choices.push(c.into());
            }
        }
        if kind == "choice" && (choices.is_empty() || choices.len() > 200) {
            return Err(format!("{name} needs between 1 and 200 choices."));
        }
        Ok(Column { name, choices: if kind == "choice" { choices } else { Vec::new() }, kind, apart: value["apart"] == json!(true), tied: None })
    }

    fn show(&self) -> Value {
        let mut out = json!({"name": self.name, "kind": self.kind});
        if self.kind == "choice" {
            out["choices"] = json!(self.choices);
        }
        if self.apart {
            out["apart"] = json!(true);
        }
        out
    }

    fn sql(&self, server: bool) -> &'static str {
        match (self.kind.as_str(), server) {
            ("number", false) => "REAL",
            ("number", true) => "DOUBLE PRECISION",
            ("whole" | "yes", false) => "INTEGER",
            ("whole", true) => "BIGINT",
            ("yes", true) => "BOOLEAN",
            ("date", true) => "DATE",
            _ => "TEXT",
        }
    }

    /// What someone typed, or a file held, as this column keeps it.
    pub fn take(&self, value: &Value) -> Result<Cell, String> {
        let no = |what: &str| Err(format!("{} has to be {what}.", self.name));
        let text = match value {
            Value::Null => return Ok(Cell::Null),
            Value::String(s) => s.trim().to_string(),
            Value::Bool(b) => if *b { "yes".into() } else { "no".into() },
            Value::Number(n) => n.to_string(),
            _ => return no("a single value"),
        };
        if text.is_empty() {
            return Ok(Cell::Null);
        }
        // Written another way, but only in one meaning: "Jul 1 2027" and "$1,200" are clear, 3/4/2027 isn't.
        let text = match intake::as_kind(&self.kind, &[&text], "") { Some(r) if !r.open && r.odd.is_empty() => r.cells[0].clone().unwrap_or(text), _ => text };
        Ok(match self.kind.as_str() {
            "number" => match text.replace(',', "").parse::<f64>() {
                Ok(n) if n.is_finite() => Cell::Real(n),
                _ => return no("a number"),
            },
            "whole" => match text.replace(',', "").parse::<i64>() {
                Ok(n) if n.unsigned_abs() < 1 << 53 => Cell::Int(n), // A page can't hold larger ones exactly.
                _ => return no("a whole number"),
            },
            "yes" => match truth(&text) {
                Some(b) => Cell::Int(b.into()),
                None => return no("yes or no"),
            },
            "date" => match days(&text) {
                Some(_) => Cell::Text(text),
                None => return no("a date such as 2026-12-31"),
            },
            "choice" => match self.choices.iter().find(|c| c.to_lowercase() == text.to_lowercase()) {
                Some(c) => Cell::Text(c.clone()),
                None => return no(&format!("one of: {}", self.choices.join(", "))),
            },
            _ if text.len() > 20_000 => return no("at most 20,000 characters"),
            _ => Cell::Text(text),
        })
    }

    /// How a query names it.
    pub fn at(&self) -> String { match &self.tied { Some((table, name)) => format!("{}.{}", quote(table), quote(name)), None => quote(&self.name) } }

    pub fn give(&self, cell: &Cell) -> Value {
        match cell {
            Cell::Null => Value::Null,
            Cell::Int(n) if self.kind == "yes" => json!(*n != 0),
            Cell::Int(n) => json!(n),
            Cell::Real(n) => json!(n),
            Cell::Text(s) => json!(s),
        }
    }
}

pub fn truth(text: &str) -> Option<bool> {
    match text.to_lowercase().as_str() {
        "yes" | "true" | "1" | "y" | "x" | "✓" | "✔" => Some(true), // An x or a tick in a sheet.
        "no" | "false" | "0" | "n" => Some(false),
        _ => None,
    }
}

/// The day that "today" means.
pub fn day(given: &Value) -> Option<i64> { given["day"].as_str().or(given["at"].as_str()?.get(..10)).and_then(days) }

/// Days since 1970 for a real date written as YYYY-MM-DD.
pub fn days(text: &str) -> Option<i64> {
    let b = text.as_bytes();
    if b.len() != 10 || b[4] != b'-' || b[7] != b'-' || !b.iter().enumerate().all(|(i, c)| i == 4 || i == 7 || c.is_ascii_digit()) {
        return None;
    }
    let (y, m, d): (i64, i64, i64) = (text[..4].parse().ok()?, text[5..7].parse().ok()?, text[8..].parse().ok()?);
    let leap = y % 4 == 0 && (y % 100 != 0 || y % 400 == 0);
    let long = [31, if leap { 29 } else { 28 }, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    if y == 0 || !(1..=12).contains(&m) || d < 1 || d > long[m as usize - 1] {
        return None;
    }
    let (y, m) = if m <= 2 { (y - 1, m + 9) } else { (y, m - 3) };
    let era = y.div_euclid(400);
    let of = y - era * 400;
    Some(era * 146_097 + of * 365 + of / 4 - of / 100 + (153 * m + 2) / 5 + d - 1 - 719_468)
}

impl Table {
    pub fn read(value: &Value) -> Result<Table, String> {
        let name = name(&value["name"], "Each table")?;
        if ["changes", "about"].contains(&name.to_lowercase().as_str()) || name.to_lowercase().starts_with("sqlite_") {
            return Err(format!("Pick another name than {name}."));
        }
        let columns: Vec<Column> = value["columns"].as_array().into_iter().flatten().map(Column::read).collect::<Result<_, _>>()?;
        if columns.is_empty() || columns.len() > 500 {
            return Err(format!("{name} needs between 1 and 60 columns."));
        }
        let mut seen = BTreeSet::from(["id".to_string()]);
        if let Some(twice) = columns.iter().find(|c| !seen.insert(c.name.to_lowercase())) {
            return Err(format!("{name} can't have two columns named {}.", twice.name));
        }
        Ok(Table { name, columns, joins: vec![] })
    }

    /// The row's number and these columns, by name, since a table can hold more than whoever asks may see.
    fn every(&self) -> String {
        std::iter::once("id".to_string()).chain(self.columns.iter().map(|c| quote(&c.name))).collect::<Vec<_>>().join(", ")
    }

    pub fn show(&self) -> Value {
        json!({"name": self.name, "columns": self.columns.iter().map(Column::show).collect::<Vec<_>>()})
    }

    fn make(&self, server: bool) -> String {
        let columns: Vec<String> = self.columns.iter().map(|c| format!("{} {}", quote(&c.name), c.sql(server))).collect();
        format!("CREATE TABLE {}(id {} PRIMARY KEY, {})", quote(&self.name), if server { "BIGINT" } else { "INTEGER" }, columns.join(", "))
    }

    /// The number of the next row. Only while nobody else can write.
    fn next(&self, db: &Db) -> Result<i64, String> {
        db.count(&format!("SELECT coalesce(max(id), 0) + 1 FROM {}", quote(&self.name)), &[])
    }

    pub fn insert(&self) -> String {
        let names: Vec<String> = self.columns.iter().map(|c| quote(&c.name)).collect();
        format!("INSERT INTO {}(id, {}) VALUES(?{})", quote(&self.name), names.join(", "), ", ?".repeat(names.len()))
    }

    fn object(&self, row: &[Cell]) -> Value {
        Value::Object(self.columns.iter().zip(row).map(|(c, v)| (c.name.clone(), c.give(v))).collect())
    }
}

/// Text as Python's json.dumps writes it, since apps/store.py recomputes the hashes.
fn escaped(text: &str) -> String {
    let mut out = String::from("\"");
    for c in text.chars() {
        match c {
            '"' => out += "\\\"",
            '\\' => out += "\\\\",
            '\n' => out += "\\n",
            '\r' => out += "\\r",
            '\t' => out += "\\t",
            '\u{8}' => out += "\\b",
            '\u{c}' => out += "\\f",
            ' '..='~' => out.push(c),
            _ => c.encode_utf16(&mut [0; 2]).iter().for_each(|u| out += &format!("\\u{u:04x}")),
        }
    }
    out + "\""
}

impl Base {
    pub fn create(path: &Path, given: &Value) -> Result<Base, String> {
        let title = name(&given["name"], "The database")?;
        let tables: Vec<Table> = given["tables"].as_array().into_iter().flatten().map(Table::read).collect::<Result<_, _>>()?;
        if tables.is_empty() {
            return Err("A database needs at least one table.".into());
        }
        let mut seen = BTreeSet::new();
        if let Some(twice) = tables.iter().find(|t| !seen.insert(t.name.to_lowercase())) {
            return Err(format!("There are two tables named {}.", twice.name));
        }
        if path.exists() {
            return Err("There is a database here already.".into());
        }
        let mut base = Base::build(Db::file(path, true)?, title, tables);
        if given["kept"] == json!(true) { base.held["kept"] = json!(true) } // RattleOS writes this one itself, so nobody else does.
        base.db.first(|| {
            base.lay()?;
            base.note(given, "create", &json!({"name": base.name}), "Created")
        })?;
        Ok(base)
    }

    pub fn build(db: Db, name: String, tables: Vec<Table>) -> Base {
        let held = json!({"name": name, "tables": tables.iter().map(Table::show).collect::<Vec<_>>()});
        Base { db, name, tables, held }
    }

    /// The empty tables, the log and the description. Inside a transaction.
    pub fn lay(&self) -> Result<(), String> {
        let server = self.db.place().is_some();
        self.db.run(&if server { LOG.replacen("INTEGER", "BIGINT", 1) } else { LOG.into() }, &[])?;
        for rule in if server { GROWS_THERE } else { GROWS } {
            self.db.run(rule, &[])?;
        }
        self.db.run("CREATE TABLE about(id INTEGER PRIMARY KEY CHECK(id=1), held TEXT NOT NULL)", &[])?;
        for t in &self.tables {
            self.db.run(&t.make(server), &[])?;
        }
        self.keep(&self.held)
    }

    /// The database that belongs to this file, wherever it lives now.
    pub fn open(path: &Path) -> Result<Base, String> {
        moving::follow(path)
    }

    /// As an AI or a workflow gets it: without the columns that a person keeps from them.
    pub fn veiled(mut self) -> Base {
        for t in &mut self.tables { t.columns.retain(|c| !c.apart) }
        self
    }

    /// Whether an answer uses or shows a column that is kept from AI.
    fn kept_from_ai(&self, t: &Table, said: &Value) -> bool {
        let mut names = tied::named(said);
        names.extend(said["day"].as_str().map(String::from));
        for also in said["also"].as_array().into_iter().flatten() { for k in ["a", "b"] { names.extend(also[k].as_str().map(String::from)) } }
        let inside = said["where"].as_array().into_iter().flatten().filter(|c| c["table"].is_string()).any(|c| {
            let wanted = tied::named(&json!({"where": c["where"]}));
            // By its name alone, whichever of the tables on the way it stands in.
            self.tables.iter().flat_map(|x| &x.columns).any(|x| x.apart && wanted.iter().any(|w| w == &x.name || w.ends_with(&format!(" {}", x.name))))
        });
        inside || t.columns.iter().any(|c| c.apart && (names.contains(&c.name) || said["what"] == json!("rows") && said["by"].is_null()))
    }

    /// What is in this place itself, even if the database moved on.
    pub fn at(db: Db) -> Result<Base, String> {
        let held = Base::kept(&db)?;
        let tables = held["tables"].as_array().into_iter().flatten().map(Table::read).collect::<Result<_, _>>()?;
        Ok(Base { db, name: name(&held["name"], "The database")?, tables, held }) // Whoever can write to the server wrote this.
    }

    fn kept(db: &Db) -> Result<Value, String> {
        match db.all("SELECT held FROM about", &[])?.into_iter().next().and_then(|r| r.into_iter().next()) {
            Some(Cell::Text(t)) => serde_json::from_str(&t).map_err(|e| format!("Damaged: {e}")),
            _ => Err("Damaged: the description of the tables is gone.".into()),
        }
    }

    pub fn keep(&self, held: &Value) -> Result<(), String> {
        self.db.run("INSERT INTO about VALUES(1, ?) ON CONFLICT(id) DO UPDATE SET held=excluded.held", &[Cell::Text(held.to_string())])
    }

    /// A change to the rows. Between opening and now, someone else may have moved the database or changed its tables.
    pub(crate) fn whole<T>(&self, work: impl FnOnce() -> Result<T, String>) -> Result<T, String> {
        self.db.whole(|| {
            if Base::kept(&self.db)? != self.held {
                return Err("The database was changed or moved a moment ago. Nothing was saved. Try again.".into());
            }
            work()
        })
    }

    pub fn table(&self, given: &Value) -> Result<&Table, String> {
        let wanted = given["table"].as_str().unwrap_or("");
        self.tables.iter().find(|t| t.name == wanted).ok_or_else(|| format!("There is no table {wanted}."))
    }

    fn note(&self, given: &Value, operation: &str, arguments: &Value, result: &str) -> Result<(), String> {
        let before = match self.db.all("SELECT hash FROM changes ORDER BY id DESC LIMIT 1", &[])?.first() {
            Some(row) => match &row[0] { Cell::Text(t) => t.clone(), _ => String::new() },
            None => String::new(),
        };
        let who = if given["who"] == "assistant" { "assistant" } else { "person" };
        let mut arguments = arguments.clone();
        if let Some(key) = given["by"].as_str() {
            arguments["key"] = json!(key); // The API key that made the change.
        }
        let entry = [word(given, "at")?.to_string(), who.into(), operation.into(), arguments.to_string(), result.into()];
        let parts: Vec<String> = std::iter::once(&before).chain(&entry).map(|t| escaped(t)).collect();
        let hash: String = Sha256::digest(format!("[{}]", parts.join(", "))).iter().map(|b| format!("{b:02x}")).collect();
        let cells: Vec<Cell> = entry.into_iter().chain([hash]).map(Cell::Text).collect();
        self.db.run("INSERT INTO changes(id, at, who, operation, arguments, result, hash) SELECT coalesce(max(id), 0) + 1, ?, ?, ?, ?, ?, ? FROM changes", &cells)
    }

    /// The newest change that can be taken back: (its number, what it was, its details).
    fn last(&self) -> Result<Option<(i64, String, Value, String)>, String> {
        let mut gone = BTreeSet::new();
        for row in self.db.all("SELECT id, operation, arguments, result FROM changes ORDER BY id DESC LIMIT 2000", &[])? {
            let [Cell::Int(id), Cell::Text(op), Cell::Text(held), Cell::Text(said)] = &row[..] else { return Err("Damaged: the change log can't be read.".into()) };
            let held: Value = serde_json::from_str(held).map_err(|e| format!("Damaged: {e}"))?;
            if op == "undo" {
                gone.insert(held["change"].as_i64().unwrap_or(0));
            } else if !gone.contains(id) {
                return Ok(["add", "edit", "remove", "import"].contains(&op.as_str()).then(|| (*id, op.clone(), held, said.clone())));
            }
        }
        Ok(None)
    }

    pub fn view(&self) -> Result<Value, String> {
        let mut tables = Vec::new();
        for t in &self.tables {
            let mut shown = t.show();
            shown["rows"] = json!(self.db.count(&format!("SELECT count(*) FROM {}", quote(&t.name)), &[])?);
            tables.push(shown);
        }
        Ok(json!({"name": self.name, "tables": tables, "undo": self.last()?.map(|l| l.3), "kept": self.held["kept"] == json!(true)}))
    }

    pub fn rows(&self, given: &Value) -> Result<Value, String> {
        let t = &self.meant(given)?;
        let (filter, values) = self.filter(t, given)?;
        // Texts are put in order by their letters' numbers in both places, or a page would change when the database moves.
        let sort = t.columns.iter().find(|c| given["sort"] == json!(c.name)).map_or(t.id(), |c| c.at() + if c.sql(true) == "TEXT" { self.db.says("", " COLLATE \"C\"") } else { "" });
        let (id, mine) = (t.id(), self.held["kept"] == json!(true)); // In a list that RattleOS writes itself, the newest is what somebody looks for.
        let way = if given["down"] == json!(true) || mine && sort == id { "DESC" } else { "ASC" };
        let last = if mine { format!("{id} DESC") } else { id.clone() };
        // Nothing is as good as "no" to whoever sorts by a yes or no, so the empty ones stand next to it.
        let yes = t.columns.iter().any(|c| given["sort"] == json!(c.name) && c.kind == "yes");
        let empty = if yes { format!("{sort} IS NOT NULL {way}") } else { format!("{sort} IS NULL") };
        let (limit, from) = (given["limit"].as_u64().unwrap_or(200).min(if given["whole"] == json!(true) { WHOLE } else { 1000 }), given["from"].as_u64().unwrap_or(0));
        let total = self.db.count(&format!("SELECT count(*) FROM {}{filter}", t.from()), &values)?;
        let found = self.db.all(&format!("SELECT {} FROM {}{filter} ORDER BY {empty}, {sort} {way}, {last} LIMIT {limit} OFFSET {from}", t.list(), t.from()), &values)?;
        let rows: Vec<Value> = found.iter().map(|r| {
            let mut row = match &r[0] { Cell::Int(id) => vec![json!(id)], _ => vec![Value::Null] };
            row.extend(t.columns.iter().zip(&r[1..]).map(|(c, v)| c.give(v)));
            Value::Array(row)
        }).collect();
        Ok(json!({"rows": rows, "total": total, "columns": t.columns.iter().map(Column::show).collect::<Vec<_>>()}))
    }

    /// The rows that are meant: by conditions on columns, and by words of a search, all of which have to be somewhere in the row.
    pub fn filter(&self, t: &Table, given: &Value) -> Result<(String, Vec<Cell>), String> {
        let (mut all, mut values): (Vec<String>, Vec<Cell>) = (vec![], vec![]);
        if !given["where"].is_null() && !given["where"].as_array().is_some_and(|a| a.len() <= 50) { return Err("The conditions can't be read.".into()) } // Never all rows because a condition was lost.
        for cond in given["where"].as_array().into_iter().flatten() {
            if cond["table"].is_string() {
                let (said, more) = self.beside(t, cond)?;
                all.push(said);
                values.extend(more);
                continue;
            }
            let c = t.columns.iter().find(|c| cond["column"] == json!(c.name)).ok_or("That column isn't there any more.")?;
            let name = c.at();
            if cond["other"].is_string() {
                let o = t.columns.iter().find(|c| cond["other"] == json!(c.name)).ok_or("That column isn't there any more.")?;
                let sign = match cond["is"].as_str() { Some("over") => ">", Some("under") => "<", Some("least") => ">=", Some("most") => "<=", Some("same") => "=", Some("different") => "<>", _ => return Err("Two columns can't be compared that way.".into()) };
                let number = |c: &Column| ["number", "whole", "yes"].contains(&c.kind.as_str());
                let plain = |c: &Column| if number(c) { c.at() } else { format!("lower(CAST({} AS TEXT))", c.at()) };
                if number(c) != number(o) { return Err("Those two columns can't be compared.".into()) }
                let known = if cond["blank"] == json!(true) { format!("({name} IS NULL OR {} {sign} {})", plain(c), plain(o)) } else { format!("{name} IS NOT NULL AND {} {sign} {}", plain(c), plain(o)) };
                all.push(format!("({} IS NOT NULL AND {known})", o.at()));
                continue;
            }
            let empty = if ["text", "choice"].contains(&c.kind.as_str()) { format!("({name} IS NULL OR {name} = '')") } else { format!("{name} IS NULL") };
            let truth = |yes: bool| format!("({name} IS NOT NULL AND {name} = {})", if yes { self.db.says("1", "TRUE") } else { self.db.says("0", "FALSE") });
            let texts: Vec<Cell> = cond["values"].as_array().into_iter().flatten().filter_map(Value::as_str).map(|s| Cell::Text(s.into())).collect();
            let each = || format!("({})", vec![format!("lower(CAST({name} AS TEXT)) = lower(?)"); texts.len()].join(" OR "));
            all.push(match cond["is"].as_str().unwrap_or("") {
                "empty" => empty,
                "filled" => format!("NOT {empty}"),
                "yes" if c.kind == "yes" => truth(true),
                "not yes" if c.kind == "yes" => format!("NOT {}", truth(true)),
                "equals" if !texts.is_empty() => { let said = each(); values.extend(texts); said }
                "not" if !texts.is_empty() => { let said = each(); values.extend(texts); format!("({empty} OR NOT {said})") }
                "has" => { values.push(Cell::Text(word(cond, "value")?.into())); format!("{}(lower(CAST({name} AS TEXT)), lower(?)) > 0", self.db.says("instr", "strpos")) }
                "between" if c.kind == "date" => {
                    let mut parts = vec![format!("{name} IS NOT NULL")];
                    for (key, sign) in [("from", ">="), ("to", "<=")] { if let Some(day) = cond[key].as_str() { days(day).ok_or("That isn't a date.")?; parts.push(format!("CAST({name} AS TEXT) {sign} ?")); values.push(Cell::Text(day.into())) } }
                    format!("({})", parts.join(" AND "))
                }
                is @ ("over" | "under" | "least" | "most") if ["number", "whole"].contains(&c.kind.as_str()) => {
                    values.push(Cell::Real(cond["value"].as_f64().filter(|n| n.is_finite()).ok_or("That isn't a number.")?));
                    format!("CAST({name} AS DOUBLE PRECISION) {} ?", match is { "over" => ">", "under" => "<", "least" => ">=", _ => "<=" })
                }
                _ => return Err(format!("{} can't be tested that way.", c.name)),
            });
        }
        let search = given["search"].as_str().unwrap_or("").trim();
        let today = day(given).unwrap_or(0);
        let words: Vec<&str> = search.split_whitespace().take(12).collect();
        let mut i = 0;
        while i < words.len() {
            // A day is found as it is shown, "Dec 24", and not only as it is kept.
            let day = (1..=3.min(words.len() - i)).rev().find_map(|n| {
                let said = words[i..i + n].join(" ");
                let cells = |hint| intake::as_kind("date", &[&said], hint).and_then(|r| r.cells[0].clone().map(|d| (d, r.open)));
                match cells("month") { Some((d, open)) => Some((n, vec![d, if open { cells("day").map_or(String::new(), |d| d.0) } else { String::new() }])), None if n == 2 => { let one = |y: i64| intake::as_kind("date", &[&format!("{said} {y}")], "").and_then(|r| r.cells[0].clone()).unwrap_or_default(); let year = crate::supply::date(today)[..4].parse::<i64>().unwrap_or(2026); let near = vec![one(year - 1), one(year), one(year + 1)]; near.iter().any(|d| !d.is_empty()).then_some((n, near)) } None => None }
            });
            let (n, near) = day.unwrap_or((1, vec![]));
            let said = words[i..i + n].join(" ");
            let mut any = vec![];
            for c in &t.columns {
                let name = c.at();
                if c.kind == "yes" { if let Some(b) = truth(&said).filter(|_| said.len() > 1) { any.push(format!("({name} IS NOT NULL AND {name} = {})", if b { self.db.says("1", "TRUE") } else { self.db.says("0", "FALSE") })) } continue }
                // "Feb" finds every day of February, of any year.
                if c.kind == "date" && n == 1 { if let Some(m) = intake::month(&said.to_lowercase()) { any.push(format!("substr(CAST({name} AS TEXT), 6, 2) = ?")); values.push(Cell::Text(format!("{m:02}"))) } }
                if c.kind == "date" { for d in near.iter().filter(|d| !d.is_empty()) { any.push(format!("CAST({name} AS TEXT) = ?")); values.push(Cell::Text(d.clone())) } }
                any.push(format!("{}(lower(CAST({name} AS TEXT)), lower(?)) > 0", self.db.says("instr", "strpos")));
                values.push(Cell::Text(said.clone()));
            }
            any.push(format!("CAST({} AS TEXT) = ?", t.id()));
            values.push(Cell::Text(said));
            all.push(format!("({})", any.join(" OR ")));
            i += n;
        }
        Ok((if all.is_empty() { String::new() } else { format!(" WHERE {}", all.join(" AND ")) }, values))
    }

    /// The columns of a table as own.rs wants them: what they hold, and whether their days lie ahead. Those of another table keep its values.
    fn known(&self, t: &Table, today: i64, held: &mut HashMap<(String, String), (Vec<String>, bool)>) -> Result<Vec<own::Col>, String> {
        t.columns.iter().map(|c| {
            let (of, called) = c.tied.clone().unwrap_or((t.name.clone(), c.name.clone()));
            let mine = of == t.name;
            let table = if mine { of } else { t.joins.iter().find(|j| j.alias == of).map(|j| j.to.clone()).unwrap_or(of) };
            let key = (table, called);
            if !held.contains_key(&key) {
                let (from, name) = (quote(&key.0), quote(&key.1));
                let values = if ["text", "choice"].contains(&c.kind.as_str()) { self.db.all(&format!("SELECT DISTINCT {name} FROM {from} WHERE {name} IS NOT NULL LIMIT 3000"), &[])?.into_iter().filter_map(|r| match r.into_iter().next() { Some(Cell::Text(s)) if s.len() <= 120 => Some(s), _ => None }).collect() } else { vec![] };
                let ahead = c.kind == "date" && self.db.count(&format!("SELECT count(*) FROM {from} WHERE CAST({name} AS TEXT) >= ?"), &[Cell::Text(crate::supply::date(today))])? * 2 >= self.db.count(&format!("SELECT count({name}) FROM {from}"), &[])?;
                held.insert(key.clone(), (values, ahead));
            }
            let (values, ahead) = held[&key].clone();
            Ok(own::Col { name: c.name.clone(), kind: c.kind.clone(), values, ahead, core: if mine { None } else { c.tied.as_ref().map(|t| t.1.clone()) }, also: vec![] })
        }).collect()
    }

    /// How much a question has to do with these tables: its words that name a table, a column or a value here, of all that say something.
    pub fn near(&self, given: &Value) -> Result<Value, String> {
        let mut held = HashMap::new();
        let mut known: BTreeSet<String> = BTreeSet::new();
        for t in &self.tables {
            known.extend(own::roots(&t.name));
            for c in self.known(t, 0, &mut held)? { known.extend(own::full(&c.name)); known.extend(c.values.iter().flat_map(|v| own::roots(v))) }
        }
        let small: BTreeSet<String> = [crate::ask::FILLER, crate::ask::SOFT, tied::LINKS, crate::clue::COMMON].iter().flat_map(|t| own::roots(t)).collect();
        let (mut hits, mut unknown): (BTreeSet<String>, Vec<String>) = (BTreeSet::new(), vec![]);
        for w in crate::ask::split(given["question"].as_str().unwrap_or("")) {
            let long = own::full(&w.raw);
            let stem = match &long[..] { [one] if known.iter().any(|k| own::same(k, one)) => one, _ => own::root(&w.stem) };
            if stem.len() < 2 || small.contains(stem) || small.contains(&w.raw) || w.raw.parse::<f64>().is_ok() || crate::intake::month(&w.raw).is_some() { continue }
            if known.iter().any(|k| own::same(k, stem)) { hits.insert(stem.into()); } else if !unknown.contains(&w.raw) { unknown.push(w.raw) }
        }
        Ok(json!({"known": hits.len(), "of": hits.len() + unknown.len(), "unknown": unknown}))
    }

    /// The answer to a question about the tables, with what was understood. Nothing is answered while a word means nothing here.
    pub fn asked(&self, given: &Value) -> Result<Value, String> {
        let clear = |said: &Value| said["answers"].as_array().is_some_and(|a| a.iter().any(|a| a["unknown"].as_array().is_some_and(Vec::is_empty)));
        let said = self.asked_as(given)?;
        if clear(&said) { return Ok(said) }
        // Whoever has a column "Med Card Exp" asks for the med card, too.
        let question = given["question"].as_str().unwrap_or("");
        let long = own::written_out(question, self.tables.iter().flat_map(|t| t.columns.iter().map(|c| c.name.as_str())));
        if long != question { let mut given = given.clone(); given["question"] = json!(long); let more = self.asked_as(&given)?; if clear(&more) { return Ok(more) } }
        Ok(said)
    }
    fn asked_as(&self, given: &Value) -> Result<Value, String> {
        let today = day(given).ok_or("The day is missing.")?;
        let question = given["question"].as_str().filter(|q| q.chars().count() <= 1000 && !q.trim().is_empty()).ok_or("Ask a question of at most 1,000 characters.")?;
        let one = given["table"].as_str();
        let mut held = HashMap::new();
        // "Fewer in November than in October" is one question asked of two times.
        let ways = match tied::versus(question, today) { Some((asked, times)) => vec![(asked.clone(), times.clone()), (asked.replacen("most ", "", 1), times)], None => vec![(question.to_string(), Value::Null)] };
        let ties = self.ties()?;
        let mut last = vec![];
        for (question, times) in &ways {
            // Where tables belong together, one of them is asked, with what it leads to. In a table that a person has open, that one first.
            for only in if one.is_some() { vec![one, None] } else { vec![None] } {
                if let Some(read) = self.across(question, today, only, &ties, &mut |t| self.known(t, today, &mut held))? {
                    if let Some(said) = self.told(&read.table, read.said, times, given, today)? { return Ok(json!({"answers": [said]})) }
                }
            }
            if one.is_none() && !ties.is_empty() { continue } // All of them have been asked.
            let mut out = vec![];
            for t in self.tables.iter().filter(|t| one.is_none_or(|name| t.name == name)) {
                let mut said = own::read(question, &t.name, &self.known(t, today, &mut held)?, today);
                // Among several tables, the question has to call this one by its name, or be about two of its columns.
                if said["seen"].as_array().is_some_and(|s| s.len() > 1) { said["named"] = json!(true) }
                let clear = said["unknown"].as_array().is_some_and(Vec::is_empty);
                if one.is_none() && (said["named"] != json!(true) || !said["rows"].is_null() || !clear) { continue }
                out.extend(self.told(t, said, if clear { times } else { &Value::Null }, given, today)?);
            }
            if out.iter().any(|a| a["unknown"].as_array().is_some_and(Vec::is_empty)) { return Ok(json!({"answers": out})) }
            if last.is_empty() { last = out }
        }
        Ok(json!({"answers": last}))
    }

    /// What an understood question comes to, and the query that says so.
    pub fn told(&self, whole: &Table, mut said: Value, times: &Value, given: &Value, today: i64) -> Result<Option<Value>, String> {
        let t = &whole.only(&tied::named(&said), None);
        let from = t.from();
        let find = |name: &str| t.columns.iter().find(|c| c.name == name).ok_or("That column isn't there any more.");
        said["table"] = json!(t.name);
        said["columns"] = json!(t.columns.iter().map(Column::show).collect::<Vec<_>>());
        said["path"] = json!(self.path(t, &said["where"])?);
        said["apart"] = json!(self.kept_from_ai(t, &said)); // Then no AI is told of this answer either.
        let query = json!({"where": said["where"], "at": given["at"], "day": given["day"]});
        let (filter, values) = self.filter(t, &query)?;
        let count = self.db.count(&format!("SELECT count(*) FROM {from}{filter}"), &values)?;
        said["count"] = json!(count);
        said["of"] = json!(self.db.count(&format!("SELECT count(*) FROM {}", quote(&t.name)), &[])?);
        let number = |c: Option<&Cell>| match c { Some(Cell::Int(n)) => json!(n), Some(Cell::Real(n)) => json!((n * 1e6).round() / 1e6), _ => Value::Null };
        let summed = if said["amount"].is_object() { Some(said["amount"].clone()) } else { said["amount"].as_str().or(said["money"].as_str()).map(|s| json!(s)) };
        let of = match said["what"].as_str() { Some("average") => "avg", Some("highest") => "max", Some("lowest") => "min", _ => "sum" };
        let mut shown: Option<(String, Vec<Cell>)> = None;
        // What stands in one row, how that is called, and what all rows come to, or only those of a certain time.
        let each = |v: &Value| -> Result<(String, String), String> {
            let Some(op) = v["op"].as_str() else { let c = v.as_str().unwrap_or(""); return Ok((find(c)?.at(), c.into())) };
            let (a, b) = (v["a"].as_str().unwrap_or(""), v["b"].as_str().unwrap_or(""));
            let (x, y) = (find(a)?.at(), find(b)?.at());
            Ok((match op {
                "times" => format!("({x} * {y})"), "minus" => format!("({x} - coalesce({y}, 0))"), "plus" => format!("({x} + coalesce({y}, 0))"),
                "days since" => self.db.says("(julianday(#) - julianday(@))", "(CAST(# AS date) - CAST(@ AS date))").replace('#', &x).replace('@', &y),
                _ => x,
            }, if op == "days since" { format!("Days from {b} to {a}") } else { format!("{a} {op} {b}") }))
        };
        let whole = |v: &Value, when: Option<&str>| -> Result<String, String> {
            let only = |x: &str| when.map_or(x.to_string(), |w| format!("CASE WHEN {w} THEN {x} END"));
            // "Dollars per mile" is all the dollars by all the miles, and not the average of each row's.
            if v["op"] == json!("divided by") { let c = |k: &str| find(v[k].as_str().unwrap_or("")).map(Column::at); return Ok(format!("CAST(sum({}) AS DOUBLE PRECISION) / nullif(sum({}), 0)", only(&c("a")?), only(&c("b")?))) }
            Ok(format!("CAST({of}({}) AS DOUBLE PRECISION)", only(&each(v)?.0)))
        };
        let sum = |v: &Value| -> Result<Value, String> {
            let (one, called) = each(v)?;
            let row = self.db.all(&format!("SELECT {}, count({one}) FROM {from}{filter}", whole(v, None)?), &values)?;
            Ok(json!({"column": called, "is": if v["op"] == json!("divided by") { "ratio" } else { of }, "value": number(row.first().and_then(|r| r.first())), "rows": number(row.first().and_then(|r| r.get(1)))}))
        };
        if let Some(c) = &summed { said["sum"] = sum(c)? }
        said["also"] = json!(said["also"].as_array().into_iter().flatten().map(sum).collect::<Result<Vec<_>, _>>()?);
        // "How many customers" in a list of visits asks for customers, and each of them counts once.
        if let Some(c) = said["distinct"].as_str() {
            let one = format!("SELECT count(DISTINCT lower(CAST({} AS TEXT))) FROM {from}{filter}", find(c)?.at());
            said["different"] = json!(self.db.count(&one, &values)?);
            shown = Some((one, values.clone()));
        }
        let by = said["by"].as_str().map(String::from);
        let step = said["step"].as_str().unwrap_or("").to_string();
        let mut key = String::new();
        let mut kind = None;
        if let Some(by) = &by {
            let c = find(by)?;
            kind = Some(c);
            key = match step.as_str() {
                "year" => format!("substr(CAST({} AS TEXT), 1, 4)", c.at()),
                "month" => format!("substr(CAST({} AS TEXT), 1, 7)", c.at()),
                "week" => self.db.says("date(#, 'weekday 0', '-6 days')", "CAST(CAST(date_trunc('week', CAST(# AS date)) AS date) AS TEXT)").replace('#', &c.at()),
                _ => c.at(),
            };
        }
        let name = |cell: &Cell| match (cell, step.as_str()) {
            (Cell::Text(m), "month") => json!(days(&format!("{m}-01")).map_or(m.clone(), |d| format!("{} {}", &crate::ask::say(d, d)[..3], &m[..4]))),
            (Cell::Text(d), "week") => json!(format!("Week of {}", days(d).map_or(d.clone(), |d| crate::ask::say(d, today)))),
            (Cell::Text(y), "year") => json!(y),
            _ => kind.map_or(Value::Null, |k| k.give(cell)),
        };
        if times.is_object() {
            // The same rows, once in the first time and once in the second.
            let Some(day) = said["day"].as_str().map(&find).transpose()?.map(Column::at).filter(|_| step.is_empty()) else { return Ok(None) };
            let when = format!("{day} IS NOT NULL AND CAST({day} AS TEXT) >= ? AND CAST({day} AS TEXT) <= ?");
            let add = match (said["what"].as_str(), &summed) {
                (Some("rows" | "count"), _) => format!("count(CASE WHEN {when} THEN 1 END)"),
                (Some("sum"), Some(v)) if v["op"] != json!("divided by") => format!("coalesce({}, 0)", whole(v, Some(&when))?),
                (Some(_), Some(v)) if v["op"] != json!("divided by") => whole(v, Some(&when))?,
                _ => return Ok(None),
            };
            let range = |k: &str| [0, 1].map(|i| Cell::Text(times[k][i].as_str().unwrap_or("").into()));
            let both: Vec<Cell> = range("first").into_iter().chain(range("then")).collect();
            let all: Vec<Cell> = both.iter().chain(&values).chain(if by.is_some() && !times["more"].is_null() { &both[..] } else { &[] }).cloned().collect();
            let only = match times["more"].as_bool() { Some(more) => format!(" HAVING {add} {} {add}", if more { ">" } else { "<" }), None => String::new() };
            let one = if by.is_some() { format!("SELECT {key}, {add}, {add} FROM {from}{filter} GROUP BY {key}{only} ORDER BY {key}") } else { format!("SELECT NULL, {add}, {add} FROM {from}{filter}") };
            let rows = self.db.all(&one, &all)?;
            said["versus"] = json!({"said": times["said"], "more": times["more"], "first": times["first"], "then": times["then"], "groups": rows.iter().map(|r| json!([name(&r[0]), number(r.get(1)), number(r.get(2))])).collect::<Vec<_>>()});
            said["rank"] = Value::Null;
            said["sort"] = Value::Null;
            said["few"] = Value::Null;
            shown = Some((one, all));
        } else if by.is_some() {
            let add = match &summed { Some(v) => whole(v, None)?, None => "0".into() };
            // Times stand in their own order, the newest first. Everything else by what was asked for, and what isn't known last.
            let first = match said["rank"].as_str() {
                Some("fewest") => "count(*)".into(),
                Some("highest") => format!("{add} IS NULL, {add} DESC"),
                Some("lowest") => format!("{add} IS NULL, {add}"),
                None if kind.is_some_and(|k| k.kind == "date") => format!("{key} IS NULL, {key} DESC"),
                None if said["what"] != json!("rows") && said["what"] != json!("count") => format!("{add} IS NULL, {add} DESC"),
                _ => "count(*) DESC".to_string(),
            };
            let count = match said["distinct"].as_str() { Some(c) => format!("count(DISTINCT lower(CAST({} AS TEXT)))", find(c)?.at()), None => "count(*)".into() };
            let (mut only, mut with) = (String::new(), values.clone());
            if let (Some(is), Some(n)) = (said["only"]["is"].as_str(), said["only"]["value"].as_f64()) {
                let sign = match is { "over" => ">", "under" => "<", "least" => ">=", "most" => "<=", "same" => "=", _ => "<>" };
                only = format!(" HAVING {} {sign} ?", if ["rows", "count"].contains(&said["what"].as_str().unwrap_or("")) { &count } else { &add });
                with.push(Cell::Real(n));
            }
            let one = format!("SELECT {key}, {count}, {add} FROM {from}{filter} GROUP BY {key}{only} ORDER BY {}, {key} LIMIT 200", first.replace("count(*)", &count));
            let rows = self.db.all(&one, &with)?;
            // "Which customer brought in the most?" isn't answered by a list of customers, in which each stands once.
            let names = |name: &str| own::roots(name).iter().any(|r| own::roots("name").contains(r) || own::roots(&t.name).iter().any(|s| own::same(s, r)));
            if said["rank"].as_str().is_some_and(|r| r == "most" || r == "fewest") && summed.is_none() && said["distinct"].is_null() && kind.is_some_and(|k| k.tied.as_ref().is_none_or(|x| x.0 == t.name) && names(&k.name))
                && rows.len() > 1 && rows.iter().all(|r| matches!(r.get(1), Some(Cell::Int(1)))) { return Ok(None) }
            said["groups"] = json!(rows.iter().map(|r| json!([name(&r[0]), number(r.get(1)), number(r.get(2))])).collect::<Vec<_>>());
            shown = Some((one, with));
        }
        // Rows that no condition could test, because the place is empty.
        let mut blind = vec![];
        for (k, cond) in query["where"].as_array().into_iter().flatten().enumerate() {
            if !cond["table"].is_null() || !["between", "over", "under", "least", "most"].contains(&cond["is"].as_str().unwrap_or("")) { continue }
            let mut rest = query.clone();
            rest["where"][k] = json!({"column": cond["column"], "is": "empty"});
            let (filter, values) = self.filter(t, &rest)?;
            let n = self.db.count(&format!("SELECT count(*) FROM {from}{filter}"), &values)?;
            if n > 0 { blind.push(json!({"column": cond["column"], "count": n, "where": rest["where"]})) }
        }
        said["blind"] = json!(blind);
        // Rows that name something which the other table doesn't have can't meet a condition about it.
        for j in t.joins.iter().filter(|j| j.lost > 0) {
            if let Some(notes) = said["notes"].as_array_mut() { notes.push(json!(format!("{} {} a {} that {} doesn't have.", j.lost, if j.lost == 1 { "row names" } else { "rows name" }, j.alias, j.to))) }
        }
        // Rows that were asked for by a day come in the order of those days.
        if said["sort"].is_null() && said["what"] == json!("rows") {
            let mut days = query["where"].as_array().into_iter().flatten().filter(|c| c["table"].is_null()).filter_map(|c| t.columns.iter().find(|x| x.kind == "date" && c["column"] == json!(x.name)));
            if let (Some(day), None) = (days.next(), days.next()) { said["sort"] = json!(day.name); }
        }
        let (one, with) = shown.unwrap_or_else(|| match (said["what"].as_str(), &summed) {
            (Some("sum" | "average" | "highest" | "lowest"), Some(v)) => (format!("SELECT {} FROM {from}{filter}", whole(v, None).unwrap_or_default()), values.clone()),
            (Some("count"), _) => (format!("SELECT count(*) FROM {from}{filter}"), values.clone()),
            _ => {
                let order = said["sort"].as_str().and_then(|c| find(c).ok()).map_or(String::new(), |c| format!(" ORDER BY {0} IS NULL, {0}{1}{2}", c.at(), if said["down"] == json!(true) { " DESC" } else { "" }, said["few"].as_u64().map_or(String::new(), |n| format!(" LIMIT {n}"))));
                (format!("SELECT {} FROM {from}{filter}{order}", t.list()), values.clone())
            }
        });
        said["sql"] = json!(tied::spoken(&one, &with));
        Ok(Some(said))
    }

    /// For each day, how many rows there are and what a number in them sums to.
    pub fn daily(&self, given: &Value) -> Result<Value, String> {
        let t = self.table(given)?;
        let named = |key: &str, kinds: &[&str], what: &str| t.columns.iter().find(|c| given[key] == json!(c.name) && kinds.contains(&c.kind.as_str())).map(|c| quote(&c.name)).ok_or_else(|| format!("{} has no {what} column {}.", t.name, given[key].as_str().unwrap_or("with that name")));
        let day = named("day", &["date"], "date")?;
        let sum = if given["number"].is_null() { "0".into() } else { format!("CAST(sum({}) AS DOUBLE PRECISION)", named("number", &["whole", "number"], "number")?) };
        let found = self.db.all(&format!("SELECT {day}, count(*), {sum} FROM {} WHERE {day} IS NOT NULL{} GROUP BY {day} ORDER BY {day} DESC LIMIT 2000", quote(&t.name),
            if given["number"].is_null() { String::new() } else { format!(" AND {} IS NOT NULL", named("number", &["whole", "number"], "number")?) }), &[])?;
        Ok(json!({"days": found.iter().map(|r| {
            let number = |c: &Cell| match c { Cell::Int(n) => *n as f64, Cell::Real(n) => *n, _ => 0.0 };
            let day = match &r[0] { Cell::Text(d) => d.clone(), _ => String::new() };
            json!([day, number(&r[1]), number(&r[2])])
        }).collect::<Vec<_>>()}))
    }

    /// The row as a person gets to see it before they decide.
    pub fn seen(&self, table: &str, id: i64) -> Result<Value, String> {
        let t = self.table(&json!({"table": table}))?;
        Ok(t.object(&self.row(t, id)?))
    }

    fn row(&self, t: &Table, id: i64) -> Result<Vec<Cell>, String> {
        let found = self.db.all(&format!("SELECT {} FROM {} WHERE id=?", t.every(), quote(&t.name)), &[Cell::Int(id)])?;
        Ok(found.into_iter().next().ok_or("That row isn't there any more.")?.split_off(1))
    }

    fn write(&self, t: &Table, id: i64, values: &Map<String, Value>) -> Result<(), String> {
        for (key, value) in values {
            let c = t.columns.iter().find(|c| &c.name == key).ok_or_else(|| format!("{} has no column {key}.", t.name))?;
            self.db.run(&format!("UPDATE {} SET {}=? WHERE id=?", quote(&t.name), quote(key)), &[c.take(value)?, Cell::Int(id)])?;
        }
        Ok(())
    }

    /// Read only the approved fields back through a newly opened database.
    pub fn matches_write(&self, given: &Value, id: i64) -> Result<bool, String> {
        let table = self.table(given)?;
        let row = self.row(table, id)?;
        for (name, value) in given["values"].as_object().ok_or("Missing values.")? {
            let i = table.columns.iter().position(|c| c.name == *name).ok_or("Column no longer exists.")?;
            if row.get(i) != Some(&table.columns[i].take(value)?) {
                return Ok(false);
            }
        }
        Ok(true)
    }

    /// Whether these values can stand in this table at all, before a person is asked to agree to them.
    pub fn fits(&self, given: &Value) -> Result<(), String> {
        let t = self.table(given)?;
        for (name, value) in given["values"].as_object().ok_or("Say which values.")? {
            t.columns.iter().find(|c| &c.name == name).ok_or_else(|| format!("{} has no column {name}.", t.name))?.take(value)?;
        }
        Ok(())
    }

    pub fn change(&mut self, given: &Value) -> Result<Value, String> {
        if self.held["kept"] == json!(true) { return Err(format!("RattleOS writes {} itself, so nothing in it can be changed by hand.", self.name)) }
        let base = &*self;
        match word(given, "do")? {
            "add" => {
                let t = base.table(given)?;
                let values = given["values"].as_object().ok_or("There is nothing to add.")?;
                if let Some(odd) = values.keys().find(|k| !t.columns.iter().any(|c| &c.name == *k)) {
                    return Err(format!("{} has no column {odd}.", t.name));
                }
                let mut cells = Vec::new();
                for c in &t.columns {
                    cells.push(c.take(values.get(&c.name).unwrap_or(&Value::Null))?);
                }
                if cells.iter().all(|c| *c == Cell::Null) {
                    return Err("Fill in at least one field.".into());
                }
                let after = t.object(&cells);
                let id = base.whole(|| {
                    let id = t.next(&base.db)?;
                    cells.insert(0, Cell::Int(id));
                    base.db.run(&t.insert(), &cells)?;
                    base.note(given, "add", &json!({"table": t.name, "ids": [id], "after": after}), &format!("Added row {id} to {}", t.name))?;
                    Ok(id)
                })?;
                Ok(json!({"id": id}))
            }
            "edit" => {
                let t = base.table(given)?;
                let (id, values) = (given["id"].as_i64().ok_or("Pick a row.")?, given["values"].as_object().ok_or("There is nothing to change.")?);
                let changed = base.whole(|| {
                    let was = t.object(&base.row(t, id)?);
                    if given["was"].is_object() && given["was"] != was {
                        return Err("The row changed after it was shown, so nothing was done. Ask again.".into());
                    }
                    base.write(t, id, values)?;
                    let now = t.object(&base.row(t, id)?);
                    let before: Map<String, Value> = values.keys().filter(|k| was[*k] != now[*k]).map(|k| (k.clone(), was[k].clone())).collect();
                    let after: Map<String, Value> = before.keys().map(|k| (k.clone(), now[k].clone())).collect();
                    if before.is_empty() {
                        return Ok(false);
                    }
                    let what = before.keys().cloned().collect::<Vec<_>>().join(", ");
                    base.note(given, "edit", &json!({"table": t.name, "id": id, "before": before, "after": after}), &format!("Changed {what} of row {id} in {}", t.name))?;
                    Ok(true)
                })?;
                Ok(if !changed && given["by"].is_string() { json!({"unchanged": true}) } else { json!({}) })
            }
            "remove" => {
                let t = base.table(given)?;
                let ids: BTreeSet<i64> = given["ids"].as_array().into_iter().flatten().filter_map(Value::as_i64).collect();
                if ids.is_empty() || ids.len() > 1000 {
                    return Err("Pick between 1 and 1,000 rows.".into());
                }
                base.whole(|| {
                    let mut gone = Vec::new();
                    for id in &ids {
                        gone.push(json!([id, t.object(&base.row(t, *id)?)]));
                        base.db.run(&format!("DELETE FROM {} WHERE id=?", quote(&t.name)), &[Cell::Int(*id)])?;
                    }
                    let what = if ids.len() == 1 { format!("row {}", ids.first().unwrap_or(&0)) } else { format!("{} rows", ids.len()) };
                    base.note(given, "remove", &json!({"table": t.name, "rows": gone}), &format!("Removed {what} from {}", t.name))
                })?;
                Ok(json!({}))
            }
            "import" => base.import(given),
            "undo" => base.undo(given),
            "table" => {
                let t = Table::read(&given["table"])?;
                if self.tables.iter().any(|x| x.name.to_lowercase() == t.name.to_lowercase()) {
                    return Err(format!("There is a table {} already.", t.name));
                }
                let mut tables = self.tables.clone();
                tables.push(t.clone());
                self.rebuild(given, tables, &t.make(self.db.place().is_some()), "table", &t.show(), &format!("Added the table {}", t.name))
            }
            "column" => {
                let (c, wanted) = (Column::read(&given["column"])?, self.table(given)?.name.clone());
                let mut tables = self.tables.clone();
                let t = tables.iter_mut().find(|t| t.name == wanted).ok_or("There is no such table.")?;
                if c.name.to_lowercase() == "id" || t.columns.iter().any(|x| x.name.to_lowercase() == c.name.to_lowercase()) {
                    return Err(format!("{wanted} has a column {} already.", c.name));
                }
                if t.columns.len() >= 500 {
                    return Err("A table holds at most 500 columns.".into());
                }
                t.columns.push(c.clone());
                let sql = format!("ALTER TABLE {} ADD COLUMN {} {}", quote(&wanted), quote(&c.name), c.sql(self.db.place().is_some()));
                self.rebuild(given, tables, &sql, "column", &json!({"table": wanted, "column": c.show()}), &format!("Added the column {} to {wanted}", c.name))
            }
            // Whether AI may see a column. The rows stay as they are.
            "apart" => {
                let (wanted, name, yes) = (self.table(given)?.name.clone(), word(given, "column")?.to_string(), given["yes"] == json!(true));
                let mut tables = self.tables.clone();
                let c = tables.iter_mut().find(|t| t.name == wanted).and_then(|t| t.columns.iter_mut().find(|c| c.name == name)).ok_or("There is no such column.")?;
                if c.apart == yes { return Ok(json!({})) }
                c.apart = yes;
                self.rebuild(given, tables, "", "apart", &json!({"table": wanted, "column": name, "yes": yes}), &if yes { format!("Kept {name} of {wanted} from AI") } else { format!("Let AI see {name} of {wanted}") })
            }
            other => Err(format!("{other} isn't something a database does.")),
        }
    }

    /// A change to the tables themselves.
    fn rebuild(&mut self, given: &Value, tables: Vec<Table>, sql: &str, operation: &str, arguments: &Value, said: &str) -> Result<Value, String> {
        let mut held = self.held.clone();
        held["tables"] = json!(tables.iter().map(Table::show).collect::<Vec<_>>());
        self.whole(|| {
            if !sql.is_empty() { self.db.run(sql, &[])? }
            self.keep(&held)?;
            self.note(given, operation, arguments, said)
        })?;
        (self.tables, self.held) = (tables, held);
        Ok(json!({}))
    }

    fn import(&self, given: &Value) -> Result<Value, String> {
        let t = self.table(given)?;
        let lines = csv(word(given, "csv")?)?;
        let (heads, rows) = lines.split_first().ok_or("The file is empty.")?;
        let places: Vec<Option<usize>> = t.columns.iter().map(|c| heads.iter().position(|h| h.trim().to_lowercase() == c.name.to_lowercase())).collect();
        if places.iter().all(Option::is_none) {
            return Err(format!("The first line has to name the columns, such as {}.", t.columns[0].name));
        }
        let unused: Vec<&String> = heads.iter().enumerate().filter(|(i, h)| !places.contains(&Some(*i)) && h.trim().to_lowercase() != "id").map(|(_, h)| h).collect();
        // Every column that holds dates or numbers is read as a whole, since one hand wrote it.
        let (mut read, mut odd): (Vec<Option<Vec<Option<String>>>>, Vec<String>) = (vec![], vec![]);
        let (mut beside, mut notes): (Vec<Vec<(usize, String)>>, Vec<Value>) = (t.columns.iter().map(|_| vec![]).collect(), vec![]);
        for (c, at) in t.columns.iter().zip(&places) {
            let values: Vec<&str> = rows.iter().map(|r| at.and_then(|i| r.get(i)).map_or("", |f| f.trim())).collect();
            let said = at.and_then(|_| intake::as_kind(&c.kind, &values, given["dates"].as_str().unwrap_or("month")));
            if let Some(said) = &said {
                let kept = t.columns.iter().position(|o| o.name == intake::beside(&c.name));
                notes.extend(intake::told(&c.name, &values, said));
                for (n, why) in &said.odd { match kept { Some(k) => beside[k].push((*n, values[*n].to_string())), None => odd.push(format!("Row {}, {}: “{}”. {why}", n + 2, c.name, values[*n].chars().take(40).collect::<String>())) } }
            }
            read.push(said.map(|s| s.cells));
        }
        let mut made = vec![];
        for (n, row) in rows.iter().enumerate() {
            let mut cells = vec![];
            for (k, (c, at)) in t.columns.iter().zip(&places).enumerate() {
                let value = match &read[k] { Some(cells) => cells[n].clone().map_or(Value::Null, |v| json!(v)), None => beside[k].iter().find(|b| b.0 == n).map(|b| json!(b.1)).or_else(|| at.and_then(|i| row.get(i)).map(|v| json!(v))).unwrap_or(Value::Null) };
                match c.take(&value) { Ok(cell) => cells.push(cell), Err(why) => { odd.push(format!("Row {}: {why}", n + 2)); cells.push(Cell::Null) } }
            }
            made.push(cells);
        }
        if !odd.is_empty() {
            let more = odd.len().saturating_sub(8);
            return Err(format!("{}{} Nothing was added.", odd[..odd.len() - more].join(" "), if more > 0 { format!(" And {more} more.") } else { String::new() }));
        }
        self.whole(|| {
            let first = t.next(&self.db)?;
            self.db.many(&t.insert(), made.iter().enumerate().map(|(n, cells)| Ok(std::iter::once(Cell::Int(first + n as i64)).chain(cells.iter().cloned()).collect())))?;
            self.note(given, "import", &json!({"table": t.name, "first": first, "count": rows.len()}), &format!("Added {} rows to {}", rows.len(), t.name))
        })?;
        Ok(json!({"added": rows.len(), "unused": unused, "notes": notes}))
    }

    fn undo(&self, given: &Value) -> Result<Value, String> {
        let (change, op, held, said) = self.last()?.ok_or("There is nothing to undo.")?;
        let t = self.table(&held)?;
        self.whole(|| {
            if self.last()?.map(|l| l.0) != Some(change) {
                return Err("Someone changed something a moment ago. Look first, then undo again.".into());
            }
            match op.as_str() {
                "add" | "import" => {
                    let first = held["first"].as_i64().or(held["ids"][0].as_i64()).unwrap_or(0);
                    let end = first + held["count"].as_i64().unwrap_or(1);
                    self.db.run(&format!("DELETE FROM {} WHERE id>=? AND id<?", quote(&t.name)), &[Cell::Int(first), Cell::Int(end)])?;
                }
                "edit" => self.write(t, held["id"].as_i64().unwrap_or(0), held["before"].as_object().ok_or("Damaged: the change log can't be read.")?)?,
                _ => {
                    for row in held["rows"].as_array().into_iter().flatten() {
                        let mut cells = vec![Cell::Int(row[0].as_i64().unwrap_or(0))];
                        for c in &t.columns {
                            cells.push(c.take(&row[1][&c.name])?);
                        }
                        self.db.run(&t.insert(), &cells)?;
                    }
                }
            }
            self.note(given, "undo", &json!({"change": change}), &format!("Undid: {said}"))
        })?;
        Ok(json!({"undid": said}))
    }
}

/// Lines and fields of a CSV file. The separator is the comma, semicolon or tab that the first line uses most.
pub fn csv(text: &str) -> Result<Vec<Vec<String>>, String> {
    let text = text.trim_start_matches('\u{feff}');
    let first = text.lines().next().unwrap_or("");
    let mark = *[',', ';', '\t'].iter().rev().max_by_key(|m| first.matches(**m).count()).unwrap_or(&',');
    let (mut rows, mut row, mut field, mut quoted) = (Vec::new(), Vec::new(), String::new(), false);
    let mut chars = text.chars().peekable();
    while let Some(c) = chars.next() {
        match c {
            '"' if quoted && chars.peek() == Some(&'"') => {
                chars.next();
                field.push('"');
            }
            '"' if quoted => quoted = false,
            '"' if field.is_empty() => quoted = true,
            '\r' if !quoted && chars.peek() == Some(&'\n') => {}
            '\n' if !quoted => {
                row.push(std::mem::take(&mut field));
                rows.push(std::mem::take(&mut row));
            }
            c if c == mark && !quoted => row.push(std::mem::take(&mut field)),
            c => field.push(c),
        }
    }
    if quoted {
        return Err("The file ends inside a quoted field.".into());
    }
    if !field.is_empty() || !row.is_empty() {
        row.push(field);
        rows.push(row);
    }
    rows.retain(|r| r.iter().any(|f| !f.trim().is_empty()));
    if rows.len() > MOST + 1 {
        return Err("That is more than 200,000 rows. Split the file.".into());
    }
    Ok(rows)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dates_are_real_ones() {
        assert_eq!(days("1970-01-01"), Some(0));
        assert_eq!(days("2000-02-29"), Some(11_016));
        assert_eq!(days("2026-12-22"), Some(20_809));
        for bad in ["2026-02-29", "1900-02-29", "2026-13-01", "26-1-1", "0000-01-01", "2026-1-011", "２０２６-1-1"] {
            assert_eq!(days(bad), None, "{bad}");
        }
    }

    #[test]
    fn a_csv_file_is_read_as_spreadsheets_write_it() {
        assert_eq!(csv("\u{feff}a;b\r\n\"x;\"\"1\"\"\n2\";3\r\n\r\n").unwrap(), [["a", "b"], ["x;\"1\"\n2", "3"]]);
        assert!(csv("a\n\"b").is_err());
        let guess = |csv| intake::look(csv, "month");
        let found = guess("part,count,on,when,ok\n007,3,1.5,2026-01-02,yes\n008,4,2,2026-01-03,no\n").unwrap();
        let kinds: Vec<&str> = found["columns"].as_array().unwrap().iter().map(|c| c["kind"].as_str().unwrap()).collect();
        assert_eq!(kinds, ["text", "whole", "number", "date", "yes"]);
        assert_eq!(guess("a,b\n1,\n2,\n").unwrap()["columns"][1], json!({"name": "b", "kind": "text", "empty": true}));
    }

    #[test]
    fn the_log_hashes_text_as_python_does() {
        assert_eq!(escaped("é\"\n😀\u{7f}"), r#""\u00e9\"\n\ud83d\ude00\u007f""#);
    }
}

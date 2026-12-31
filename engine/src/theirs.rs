//! A company's own database, asked where it is. The rows stay there, and what comes back is counts, sums and the few rows that a person looks at.
//!
//! Nothing can be written: a server is told so when the connection opens and again for each question, and a file is opened only for reading.
//! Nobody hands SQL to this. A question comes in parts, each column in it has to be one that the table has, and every value travels apart from the
//! statement. What would run somebody else's code with the rights of the person who signed in is left out: views, and what `CODE` and `COLUMNS` name.

use crate::base::{quote, word};
use crate::db::Db;
use crate::postgres::Place;
use crate::sqlite::Cell;
use serde_json::{Value, json};
use std::path::Path;

const MOST: i64 = 500; // Groups or rows in one answer.
/// Tables, and what was worked out and stored. Never a view, never the server's own.
const HELD: &str = "c.relkind IN ('r', 'p', 'm') AND NOT c.relispartition AND n.nspname <> 'information_schema' AND n.nspname NOT LIKE 'pg#_%' ESCAPE '#'";
/// Whose code could run when a table is read. The rules for its rows and what its indexes work out are code of its owner, and run with the rights of
/// whoever reads. 1: that person runs the server, and the owner of the table or of a part of it doesn't. 2: rules decide which rows this sign-in sees. 0: neither.
const CODE: &str = "CASE WHEN row_security_active(c.oid) THEN 2 WHEN (SELECT s.rolsuper OR EXISTS(SELECT 1 FROM pg_catalog.pg_roles p WHERE p.rolname IN ('pg_execute_server_program', 'pg_read_server_files', \
    'pg_write_server_files') AND pg_has_role(p.oid, 'MEMBER')) FROM pg_catalog.pg_roles s WHERE s.rolname = current_user) \
    AND EXISTS(WITH RECURSIVE part(oid) AS (SELECT c.oid UNION SELECT i.inhrelid FROM pg_catalog.pg_inherits i JOIN part ON i.inhparent = part.oid) SELECT 1 FROM part JOIN pg_catalog.pg_class k ON k.oid = part.oid \
    JOIN pg_catalog.pg_roles o ON o.oid = k.relowner WHERE NOT o.rolsuper AND o.rolname <> current_user) THEN 1 ELSE 0 END";
const PART: &str = "SELECT n.nspname, c.relname, CAST(CASE WHEN c.relkind = 'p' THEN (SELECT COALESCE(sum(greatest(k.reltuples, 0)), 0) FROM pg_catalog.pg_inherits i JOIN pg_catalog.pg_class k ON k.oid = i.inhrelid \
    WHERE i.inhparent = c.oid) ELSE greatest(c.reltuples, 0) END AS BIGINT), CAST(has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE') AS INTEGER), {CODE} FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n \
    ON n.oid = c.relnamespace WHERE {HELD} AND has_schema_privilege(n.oid, 'USAGE') AND has_table_privilege(c.oid, 'SELECT') ORDER BY 3 DESC, 1, 2 LIMIT 200";
/// Only types that came with the server or that its administrator added, lists of words, and names for one of the first. None may be turned into text
/// by a function that somebody wrote, because that would run here.
const COLUMNS: &str = "SELECT a.attname, CASE t.typtype WHEN 'e' THEN 'text' WHEN 'd' THEN b.typname ELSE t.typname END, \
    CAST(EXISTS(SELECT 1 FROM pg_catalog.pg_index x WHERE x.indrelid = c.oid AND x.indkey[0] = a.attnum) AS INTEGER), {CODE} \
    FROM pg_catalog.pg_attribute a JOIN pg_catalog.pg_class c ON c.oid = a.attrelid JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace JOIN pg_catalog.pg_type t ON t.oid = a.atttypid \
    LEFT JOIN pg_catalog.pg_type b ON b.oid = t.typbasetype AND b.typtype = 'b' AND b.typnamespace = 'pg_catalog'::regnamespace \
    WHERE n.nspname = ? AND c.relname = ? AND a.attnum > 0 AND NOT a.attisdropped AND {HELD} AND (t.typtype IN ('b', 'e') OR t.typtype = 'd' AND b.oid IS NOT NULL) \
    AND NOT EXISTS(SELECT 1 FROM pg_catalog.pg_cast k WHERE k.castsource = t.oid AND k.castmethod = 'f' AND t.typnamespace <> 'pg_catalog'::regnamespace) ORDER BY a.attnum";

fn whole(sql: &str) -> String {
    sql.replace("{CODE}", CODE).replace("{HELD}", HELD)
}

struct Table {
    name: String,
    columns: Vec<(String, &'static str, bool)>,
}

/// What a column holds, by the name of its type. The others, such as pictures and documents, are never read.
fn kind(held: &str) -> Option<&'static str> {
    let held = held.to_lowercase();
    let has = |words: &[&str]| words.iter().any(|w| held.contains(w));
    Some(if has(&["[]", "json", "blob", "bytea", "interval", "vector", "point"]) || held.starts_with('_') { return None }
    else if has(&["timestamp", "datetime"]) { "time" }
    else if held == "date" { "day" }
    else if has(&["bool"]) { "yes" }
    else if has(&["int", "numeric", "decimal", "float", "real", "double"]) { "number" }
    else if has(&["char", "text", "clob", "uuid", "name"]) || held.is_empty() { "text" }
    else { return None })
}

fn text(cell: &Cell) -> String {
    match cell { Cell::Null => String::new(), Cell::Int(n) => n.to_string(), Cell::Real(n) => n.to_string(), Cell::Text(t) => t.clone() }
}

impl Table {
    fn find(db: &Db, given: &Value) -> Result<Table, String> {
        let name = word(given, "table")?;
        let (name, rows) = if db.place().is_some() {
            let schema = word(given, "schema")?;
            (format!("{}.{}", quote(schema), quote(name)), db.all(&whole(COLUMNS), &[Cell::Text(schema.into()), Cell::Text(name.into())])?)
        } else {
            (quote(name), db.all("SELECT t.name, t.type, EXISTS(SELECT 1 FROM pragma_index_list(?1) l JOIN pragma_index_info(l.name) i ON i.seqno = 0 WHERE i.name = t.name), 0 FROM pragma_table_info(?1) t \
                WHERE EXISTS(SELECT 1 FROM sqlite_schema s WHERE s.type = 'table' AND s.name = ?1 AND s.sql NOT LIKE 'CREATE VIRTUAL%') ORDER BY t.cid", &[Cell::Text(name.into())])?)
        };
        match rows.first().map(|r| &r[3]) {
            Some(Cell::Int(1)) => return Err(format!("“{}” or a part of it belongs to somebody else, and you signed in as the administrator. Its owner’s code could run with your rights. Sign in as a user who may only read.", word(given, "table")?)),
            Some(Cell::Int(2)) => return Err(format!("Rules on the server decide which rows of “{}” this sign-in sees, and they are somebody’s code. Sign in as the owner of the table.", word(given, "table")?)),
            _ => {}
        }
        let columns: Vec<_> = rows.iter().filter_map(|r| Some((text(&r[0]), kind(&text(&r[1]))?, matches!(r[2], Cell::Int(1))))).collect();
        if columns.is_empty() { Err("There is no such table, or this sign-in may not read it.".into()) } else { Ok(Table { name, columns }) }
    }

    fn column(&self, name: &Value) -> Result<String, String> {
        self.columns.iter().find(|c| name.as_str() == Some(&c.0)).map(|c| quote(&c.0)).ok_or_else(|| format!("The table has no column {name}."))
    }

    /// [[column, how, value or values]], all of which have to hold.
    fn tests(&self, given: &Value, values: &mut Vec<Cell>) -> Result<String, String> {
        let mut out = Vec::new();
        for test in given.as_array().into_iter().flatten() {
            let (c, all) = (self.column(&test[0])?, test[2].as_array().cloned().unwrap_or_else(|| vec![test[2].clone()]));
            let how = test[1].as_str().unwrap_or("");
            out.push(match how {
                "blank" => format!("({c} IS NULL OR CAST({c} AS TEXT) = '')"),
                "filled" => format!("({c} IS NOT NULL AND CAST({c} AS TEXT) <> '')"),
                "under" => format!("{c} <= {}", self.column(&test[2])?),
                "is" | "not" | "from" | "before" if !all.is_empty() && all.len() <= 100 && all.iter().all(Value::is_string) => {
                    values.extend(all.iter().map(|v| Cell::Text(v.as_str().unwrap_or("").into())));
                    let marks = vec!["?"; all.len()].join(", ");
                    match how { "is" => format!("{c} IN ({marks})"), "not" => format!("({c} IS NULL OR {c} NOT IN ({marks}))"), "from" => format!("{c} >= ?"), _ => format!("{c} < ?") }
                }
                _ => return Err("That isn't a test.".into()),
            });
        }
        Ok(if out.is_empty() { "1 = 1".into() } else { out.join(" AND ") })
    }

    fn ask(&self, db: &Db, given: &Value) -> Result<Value, String> {
        let (mut values, top) = (Vec::new(), given["top"].as_i64().unwrap_or(MOST).clamp(1, MOST));
        let sql = if given["most"].is_string() {
            let c = self.column(&given["most"])?;
            format!("SELECT CAST(max({c}) AS TEXT) FROM {} WHERE {}", self.name, self.tests(&given["where"], &mut values)?)
        } else if let Some(cells) = given["cells"].as_array() {
            let cells = cells.iter().map(|c| self.column(c).map(|c| format!("substr(CAST({c} AS TEXT), 1, 200)"))).collect::<Result<Vec<_>, _>>()?;
            let kept = self.tests(&given["where"], &mut values)?;
            let order = if given["order"].is_null() { String::new() } else { format!(" ORDER BY {}{}", self.column(&given["order"])?, if given["down"] == json!(true) { " DESC" } else { "" }) };
            format!("SELECT {} FROM {} WHERE {kept}{order} LIMIT {top}", cells.join(", "), self.name)
        } else {
            let bad = self.tests(&given["bad"], &mut values)?;
            let mut held = values.clone();
            let sum = if given["sum"].is_null() { "0".into() } else {
                values.append(&mut held);
                format!("CASE WHEN {bad} THEN {} ELSE 0 END", self.column(&given["sum"])?)
            };
            let by = if given["by"].is_null() { "''".into() } else {
                let long = match given["cut"].as_i64() { None => 200, Some(n @ (10 | 13 | 16)) => n, _ => return Err("A time is cut to a day, an hour or a minute.".into()) };
                format!("substr(CAST({} AS TEXT), 1, {long})", self.column(&given["by"])?)
            };
            let kept = self.tests(&given["where"], &mut values)?;
            format!("SELECT {by}, count(*), CAST(sum(CASE WHEN {bad} THEN 1 ELSE 0 END) AS BIGINT), CAST(sum({sum}) AS DOUBLE PRECISION) FROM {} WHERE {kept} GROUP BY 1 ORDER BY 3 DESC, 2 DESC LIMIT {top}", self.name)
        };
        Ok(db.all(&sql, &values)?.iter().map(|r| r.iter().map(|c| match c { Cell::Null => Value::Null, Cell::Int(n) => json!(n), Cell::Real(n) => json!(n), Cell::Text(t) => json!(t) }).collect::<Value>()).collect())
    }
}

fn tables(db: &Db) -> Result<Value, String> {
    if db.place().is_some() {
        let all = db.all(&whole(PART), &[])?;
        let writes = all.iter().any(|r| matches!(r[3], Cell::Int(1)));
        let left = |why| all.iter().filter(|r| matches!(r[4], Cell::Int(n) if n == why)).count();
        return Ok(json!({"writes": writes, "others": left(1), "ruled": left(2), "tables": all.iter().filter(|r| matches!(r[4], Cell::Int(0))).map(|r| json!({"schema": text(&r[0]), "table": text(&r[1]), "rows": match r[2] { Cell::Int(n) => n, _ => 0 }})).collect::<Vec<_>>()}));
    }
    let mut out = Vec::new();
    for row in db.all("SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite#_%' ESCAPE '#' AND sql NOT LIKE 'CREATE VIRTUAL%' ORDER BY name LIMIT 200", &[])? {
        let name = text(&row[0]);
        let rows = db.count(&format!("SELECT max(rowid) FROM {}", quote(&name)), &[]).or_else(|_| db.count(&format!("SELECT count(*) FROM {}", quote(&name)), &[]))?;
        out.push(json!({"schema": "", "table": name, "rows": rows}));
    }
    out.sort_by_key(|t| -t["rows"].as_i64().unwrap_or(0));
    Ok(json!({"writes": false, "others": 0, "ruled": 0, "tables": out}))
}

/// {"tables": true}, or {"table", "schema", "asks": [...]}. All of one request is from one moment.
pub fn run(path: &Path, given: &Value) -> Result<Value, String> {
    let db = if given["server"].is_null() { Db::reading(path)? } else {
        let mut server = given["server"].clone();
        server["schema"] = json!("public");
        Db::server(&Place { schema: String::new(), reads: true, ..Place::read(&server)? })?
    };
    db.still(|| {
        if let (true, Some(m)) = (db.place().is_some(), given["minutes"].as_i64().filter(|m| m.abs() <= 1080)) {
            db.run(&format!("SET LOCAL TIME ZONE INTERVAL '{}{:02}:{:02}' HOUR TO MINUTE", if m < 0 { '-' } else { '+' }, m.abs() / 60, m.abs() % 60), &[])?; // Times come as the clock on this computer shows them.
        }
        if given["tables"] == json!(true) {
            return tables(&db);
        }
        let table = Table::find(&db, given)?;
        let said = given["asks"].as_array().into_iter().flatten().map(|a| table.ask(&db, a)).collect::<Result<Vec<_>, _>>()?;
        Ok(json!({"columns": table.columns.iter().map(|(n, k, i)| json!({"name": n, "kind": k, "indexed": i})).collect::<Vec<_>>(), "said": said}))
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_column_is_what_its_type_says() {
        for (held, what) in [("timestamptz", Some("time")), ("DATETIME", Some("time")), ("date", Some("day")), ("bool", Some("yes")), ("int8", Some("number")), ("NUMERIC(10,2)", Some("number")),
            ("VARCHAR(40)", Some("text")), ("", Some("text")), ("interval", None), ("point", None), ("_text", None), ("jsonb", None), ("bytea", None)] {
            assert_eq!(kind(held), what, "{held}");
        }
    }
}

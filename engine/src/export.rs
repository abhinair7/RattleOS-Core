//! A database in the forms that other programs read, and code that backends and frontends start from.

use crate::base::{Base, Column, Table, quote};
use crate::parquet;
use crate::db::Db;
use crate::iceberg;
use crate::moving;
use crate::sqlite::Cell;
use serde_json::{Value, json};
use std::fs;
use std::path::{Path, PathBuf};

fn all(base: &Base, t: &Table) -> Result<Vec<Vec<Cell>>, String> {
    base.db.all(&format!("SELECT * FROM {} ORDER BY id", quote(&t.name)), &[])
}

/// A name that is safe in every language and file system.
fn plain(name: &str) -> String {
    let mut out: String = name.to_lowercase().chars().map(|c| if c.is_ascii_alphanumeric() { c } else { '_' }).collect();
    while out.contains("__") {
        out = out.replace("__", "_");
    }
    let out = out.trim_matches('_');
    if out.is_empty() || out.starts_with(|c: char| c.is_ascii_digit()) { format!("t_{out}") } else { out.into() }
}

/// Plain names for a list, each used once.
fn plains<'a>(names: impl Iterator<Item = &'a str>, taken: &[&str]) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for name in names {
        let base = plain(name);
        let free = |n: &String| !out.contains(n) && !taken.contains(&n.as_str());
        let name = std::iter::once(base.clone()).chain((2..).map(|i| format!("{base}_{i}"))).find(free).unwrap_or_default();
        out.push(name);
    }
    out
}

fn upper(name: &str) -> String {
    name.split('_').map(|w| w[..1].to_uppercase() + &w[1..]).collect()
}

fn field(cell: &Value) -> String {
    let text = match cell {
        Value::Null => String::new(),
        Value::Bool(b) => if *b { "yes".into() } else { "no".into() },
        Value::String(s) => {
            // A spreadsheet would run a text that starts like a formula.
            if s.starts_with(['=', '+', '-', '@', '\t', '\r']) { format!("'{s}") } else { s.clone() }
        }
        other => other.to_string(),
    };
    if text.contains([',', '"', '\n', '\r']) { format!("\"{}\"", text.replace('"', "\"\"")) } else { text }
}

fn literal(c: &Column, cell: &Cell, mysql: bool) -> String {
    match cell {
        Cell::Null => "NULL".into(),
        Cell::Int(n) if c.kind == "yes" => if *n != 0 { "TRUE".into() } else { "FALSE".into() },
        Cell::Int(n) => n.to_string(),
        Cell::Real(n) => format!("{n:?}"),
        Cell::Text(t) if mysql => format!("'{}'", t.replace('\\', "\\\\").replace('\'', "''")),
        Cell::Text(t) => format!("'{}'", t.replace('\'', "''")),
    }
}

fn sql(base: &Base, mysql: bool) -> Result<String, String> {
    let name = |n: &str| if mysql { format!("`{n}`") } else { quote(n) };
    let mut out = format!("-- {} for {}\n", base.name, if mysql { "MySQL" } else { "PostgreSQL. SQLite reads it too" });
    if !mysql {
        out += "BEGIN;\n"; // MySQL ends a transaction at each CREATE TABLE.
    }
    for t in &base.tables {
        let columns: Vec<String> = t.columns.iter().map(|c| {
            let kind = match (c.kind.as_str(), mysql) {
                ("number", false) => "DOUBLE PRECISION",
                ("number", true) => "DOUBLE",
                ("whole", _) => "BIGINT",
                ("yes", _) => "BOOLEAN",
                ("date", _) => "DATE",
                _ => "TEXT",
            };
            let only = if c.kind == "choice" {
                let held: Vec<String> = c.choices.iter().map(|x| literal(c, &Cell::Text(x.clone()), mysql)).collect();
                format!(" CHECK ({} IN ({}))", name(&c.name), held.join(", "))
            } else {
                String::new()
            };
            format!("  {} {kind}{only}", name(&c.name))
        }).collect();
        out += &format!("CREATE TABLE {} (\n  {} BIGINT PRIMARY KEY,\n{}\n);\n", name(&t.name), name("id"), columns.join(",\n"));
        let heads: Vec<String> = std::iter::once("id").chain(t.columns.iter().map(|c| c.name.as_str())).map(name).collect();
        for rows in all(base, t)?.chunks(500) {
            let lines: Vec<String> = rows.iter().map(|r| {
                let id = if let Cell::Int(n) = r[0] { n } else { 0 };
                let cells: Vec<String> = t.columns.iter().zip(&r[1..]).map(|(c, v)| literal(c, v, mysql)).collect();
                format!("  ({id}, {})", cells.join(", "))
            }).collect();
            out += &format!("INSERT INTO {} ({}) VALUES\n{};\n", name(&t.name), heads.join(", "), lines.join(",\n"));
        }
    }
    Ok(if mysql { out } else { out + "COMMIT;\n" })
}

fn fields(t: &Table) -> Vec<parquet::Field> {
    std::iter::once(("id", "whole")).chain(t.columns.iter().map(|c| (c.name.as_str(), c.kind.as_str()))).map(|(n, k)| parquet::Field { name: n.into(), kind: k.into() }).collect()
}

/// Write the database into a folder and return the files. One that is there already is never replaced.
pub fn export(base: &Base, format: &str, folder: &Path, location: Option<&str>) -> Result<Value, String> {
    let mut files: Vec<(String, Vec<u8>)> = Vec::new();
    let names = plains(base.tables.iter().map(|t| t.name.as_str()), &[]);
    let whole = plain(&base.name);
    match format {
        "postgres" | "mysql" => files.push((format!("{whole}.sql"), sql(base, format == "mysql")?.into_bytes())),
        "json" => {
            let mut held = serde_json::Map::new();
            for t in &base.tables {
                let rows: Vec<Value> = all(base, t)?.iter().map(|r| {
                    let mut row = serde_json::Map::from_iter([("id".to_string(), if let Cell::Int(n) = r[0] { json!(n) } else { Value::Null })]);
                    row.extend(t.columns.iter().zip(&r[1..]).map(|(c, v)| (c.name.clone(), c.give(v))));
                    Value::Object(row)
                }).collect();
                held.insert(t.name.clone(), json!(rows));
            }
            files.push((format!("{whole}.json"), serde_json::to_vec_pretty(&held).map_err(|e| e.to_string())?));
        }
        "csv" | "parquet" => {
            for (t, file) in base.tables.iter().zip(&names) {
                let rows = all(base, t)?;
                files.push((format!("{file}.{format}"), if format == "csv" {
                    let heads: Vec<String> = std::iter::once("id").chain(t.columns.iter().map(|c| c.name.as_str())).map(|n| field(&json!(n))).collect();
                    let mut out = heads.join(",") + "\n";
                    for r in &rows {
                        let id = if let Cell::Int(n) = r[0] { n } else { 0 };
                        out += &format!("{id},{}\n", t.columns.iter().zip(&r[1..]).map(|(c, v)| field(&c.give(v))).collect::<Vec<_>>().join(","));
                    }
                    out.into_bytes()
                } else {
                    parquet::write(&fields(t), &rows)
                }));
            }
        }
        "sqlite" | "iceberg" => {}
        _ => return Err(format!("{format} isn't a format that Rattle OS writes.")),
    }
    let place = |name: &str| -> PathBuf {
        let (stem, end) = name.rsplit_once('.').unwrap_or((name, ""));
        std::iter::once(folder.join(name)).chain((2..).map(|n| folder.join(format!("{stem}-{n}.{end}")))).find(|p| !p.exists()).unwrap_or_default()
    };
    if format == "iceberg" {
        // They name each other by their full address, so it is settled now.
        let to = std::iter::once(whole.clone()).chain((2..).map(|n| format!("{whole}-{n}"))).map(|n| folder.join(format!("{n}-iceberg"))).find(|p| !p.exists()).unwrap_or_default();
        let at = match location.map(|l| l.trim().trim_end_matches('/')).filter(|l| !l.is_empty()) {
            Some(l) if l.len() < 1000 && !l.contains(char::is_control) && l.split_once("://").is_some_and(|(kind, rest)| !kind.is_empty() && kind.bytes().all(|b| b.is_ascii_alphanumeric()) && !rest.is_empty()) => l.to_string(),
            Some(_) => return Err("Write the address as s3://bucket/folder, or leave it empty.".into()),
            None => format!("file://{}", to.display()),
        };
        let mut made = Vec::new();
        for (t, name) in base.tables.iter().zip(&names) {
            iceberg::write(&to.join(name), &format!("{at}/{name}"), &fields(t), &all(base, t)?)?;
            made.push(to.join(name));
        }
        return Ok(json!({"files": made}));
    }
    if format == "sqlite" {
        let to = place(&format!("{whole}.sqlite"));
        if base.db.place().is_some() {
            moving::file(base, &to)?;
        } else {
            base.db.run("VACUUM INTO ?", &[Cell::Text(to.to_string_lossy().into())])?;
        }
        let copy = Db::file(&to, false)?;
        // The copy is for other programs, so it holds the tables and not our own log.
        for own in ["changes", "about"] {
            copy.run(&format!("DROP TABLE {own}"), &[])?;
        }
        copy.run("VACUUM", &[])?;
        return Ok(json!({"files": [to]}));
    }
    let mut written = Vec::new();
    for (name, bytes) in files {
        let to = place(&name);
        fs::write(&to, bytes).map_err(|e| format!("{}: {e}", to.display()))?;
        written.push(to);
    }
    Ok(json!({"files": written}))
}

/// Code that talks to this database's own API, typed from its tables.
pub fn code(base: &Base, language: &str) -> Result<Value, String> {
    let names = plains(base.tables.iter().map(|t| t.name.as_str()), &[]);
    let tables: Vec<(&Table, String)> = base.tables.iter().zip(names).collect();
    let text = |s: &str| json!(s).to_string();
    let out = match language {
        "typescript" => {
            let mut out = format!("// {}: types and a client. It works in a browser, Node, Next.js and React, and needs no package.\n\n", base.name.replace(['\n', '*'], " "));
            for (t, name) in &tables {
                let columns: String = t.columns.iter().map(|c| {
                    let kind = match c.kind.as_str() {
                        "number" | "whole" => "number".into(),
                        "yes" => "boolean".into(),
                        "choice" => c.choices.iter().map(|x| text(x)).collect::<Vec<_>>().join(" | "),
                        _ => "string".to_string(),
                    };
                    format!("  {}: {kind} | null;\n", text(&c.name))
                }).collect();
                out += &format!("export type {} = {{\n  id: number;\n{columns}}};\n\n", upper(name));
            }
            out += "export type Tables = {\n";
            for (t, name) in &tables {
                out += &format!("  {}: {};\n", text(&t.name), upper(name));
            }
            out += r#"};

export type Find = { search?: string; sort?: string; down?: boolean; limit?: number; from?: number };

export function connect(address: string, key: string) {
  async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
    const answer = await fetch(address + path, {
      method,
      headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const said = await answer.json();
    if (!answer.ok) throw new Error(said.error);
    return said as T;
  }
  return <Name extends keyof Tables>(name: Name) => {
    type Row = Tables[Name];
    const path = `/tables/${encodeURIComponent(name)}`;
    return {
      find: (how: Find = {}) => {
        const asked = Object.entries(how).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)]);
        return send<{ rows: Row[]; total: number }>('GET', `${path}?${new URLSearchParams(asked)}`);
      },
      get: (id: number) => send<Row>('GET', `${path}/${id}`),
      add: (values: Partial<Omit<Row, 'id'>>) => send<{ id: number }>('POST', path, values),
      edit: (id: number, values: Partial<Omit<Row, 'id'>>) => send<object>('PATCH', `${path}/${id}`, values),
      remove: (id: number) => send<object>('DELETE', `${path}/${id}`),
    };
  };
}
"#;
            out
        }
        "python" => {
            let mut out = format!("\"\"\"{}: types and a client for its API. It needs Python 3.9 and no package.\"\"\"\n\n", base.name);
            out += "from __future__ import annotations\n\nimport json\nfrom typing import Literal, Optional, TypedDict\nimport urllib.error\nimport urllib.parse\nimport urllib.request\n\n";
            for (t, name) in &tables {
                let columns: Vec<String> = t.columns.iter().map(|c| {
                    let kind = match c.kind.as_str() {
                        "number" => "float".into(),
                        "whole" => "int".into(),
                        "yes" => "bool".into(),
                        "choice" => format!("Literal[{}]", c.choices.iter().map(|x| text(x)).collect::<Vec<_>>().join(", ")),
                        _ => "str".to_string(),
                    };
                    format!("    {}: Optional[{kind}],\n", text(&c.name))
                }).collect();
                out += &format!("{} = TypedDict({}, {{\n    \"id\": int,\n{}}}, total=False)\n", upper(name), text(&upper(name)), columns.concat());
            }
            out += r#"

class Database:
    def __init__(self, address: str, key: str):
        self.address, self.key = address, key

    def send(self, method, path, body=None):
        request = urllib.request.Request(self.address + path, None if body is None else json.dumps(body).encode(), method=method,
                                         headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as error:
            raise RuntimeError(json.load(error)["error"]) from None

    def path(self, table, row=None):
        return f"/tables/{urllib.parse.quote(table, safe='')}" + ("" if row is None else f"/{int(row)}")

    def find(self, table, **how):
        """search, sort, down, limit and from_ narrow what comes back."""
        asked = {k.rstrip("_"): str(v).lower() if isinstance(v, bool) else v for k, v in how.items()}
        return self.send("GET", f"{self.path(table)}?{urllib.parse.urlencode(asked)}")

    def get(self, table, row):
        return self.send("GET", self.path(table, row))

    def add(self, table, values):
        return self.send("POST", self.path(table), values)["id"]

    def edit(self, table, row, values):
        self.send("PATCH", self.path(table, row), values)

    def remove(self, table, row):
        self.send("DELETE", self.path(table, row))
"#;
            out
        }
        "openapi" => serde_json::to_string_pretty(&openapi(base, &tables)).map_err(|e| e.to_string())?,
        _ => return Err(format!("There is no {language} code.")),
    };
    Ok(json!({"name": match language { "typescript" => "database.ts", "python" => "database.py", _ => "openapi.json" }, "text": out}))
}

fn openapi(base: &Base, tables: &[(&Table, String)]) -> Value {
    let mut paths = serde_json::Map::new();
    for (t, name) in tables {
        let columns: serde_json::Map<String, Value> = t.columns.iter().map(|c| (c.name.clone(), match c.kind.as_str() {
            "number" => json!({"type": "number"}),
            "whole" => json!({"type": "integer"}),
            "yes" => json!({"type": "boolean"}),
            "date" => json!({"type": "string", "format": "date"}),
            "choice" => json!({"type": "string", "enum": c.choices}),
            _ => json!({"type": "string"}),
        })).collect();
        let body = json!({"required": true, "content": {"application/json": {"schema": {"type": "object", "properties": columns}}}});
        let done = json!({"200": {"description": "Done"}});
        let id = json!({"name": "id", "in": "path", "required": true, "schema": {"type": "integer"}});
        let ask = |n: &str, k: &str| json!({"name": n, "in": "query", "schema": {"type": k}});
        let path: String = t.name.bytes().map(|b| if b.is_ascii_alphanumeric() || b"-_.".contains(&b) { char::from(b).to_string() } else { format!("%{b:02X}") }).collect();
        paths.insert(format!("/tables/{path}"), json!({
            "get": {"operationId": format!("find_{name}"), "summary": format!("Find rows of {}", t.name), "responses": done,
                    "parameters": [ask("search", "string"), ask("sort", "string"), ask("down", "boolean"), ask("limit", "integer"), ask("from", "integer")]},
            "post": {"operationId": format!("add_{name}"), "summary": format!("Add a row to {}", t.name), "requestBody": body, "responses": done}}));
        paths.insert(format!("/tables/{path}/{{id}}"), json!({
            "get": {"operationId": format!("get_{name}"), "summary": format!("One row of {}", t.name), "parameters": [id], "responses": done},
            "patch": {"operationId": format!("edit_{name}"), "summary": format!("Change a row of {}", t.name), "parameters": [id], "requestBody": body, "responses": done},
            "delete": {"operationId": format!("remove_{name}"), "summary": format!("Remove a row of {}", t.name), "parameters": [id], "responses": done}}));
    }
    json!({"openapi": "3.1.0", "info": {"title": base.name, "version": "1"}, "servers": [{"url": "http://127.0.0.1:4180"}],
           "security": [{"key": []}], "components": {"securitySchemes": {"key": {"type": "http", "scheme": "bearer"}}}, "paths": paths})
}

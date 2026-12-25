//! The API that every database has: find, add, edit and remove rows, and hear about changes as they happen.
//!
//! It listens only on this computer. Each key says what it may do with which table, and the Rattle kernel decides every request.

use crate::base::{Base, quote};
use crate::kernel::Kernel;
use crate::sqlite::{Cell, Db};
use serde_json::{Map, Value, json};
use sha2::{Digest, Sha256};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

pub const ACTIONS: [&str; 4] = ["find", "add", "edit", "remove"];
const LIMIT: u64 = 1 << 20;
const AT_ONCE: usize = 64;

pub fn hash(text: &str) -> String {
    Sha256::digest(text).iter().map(|b| format!("{b:02x}")).collect()
}

fn keys(path: &Path) -> Result<Vec<Value>, String> {
    match std::fs::read(path.with_file_name("keys.json")) {
        Ok(held) => serde_json::from_slice(&held).map_err(|_| "keys.json can't be read, so every key is refused.".into()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Vec::new()),
        Err(e) => Err(e.to_string()),
    }
}

/// List the keys, make one, or take one away. A key is shown once and only its hash is kept.
pub fn change_keys(base: &Base, path: &Path, given: &Value) -> Result<Value, String> {
    let mut held = keys(path)?;
    let mut made = Value::Null;
    if given["make"].is_object() {
        let name = given["make"]["name"].as_str().unwrap_or("").trim();
        if name.is_empty() || name.chars().count() > 40 {
            return Err("Say what the key is for, in at most 40 characters.".into());
        }
        let mut allow = Map::new();
        for (table, list) in given["make"]["allow"].as_object().into_iter().flatten() {
            let list: Vec<&str> = ACTIONS.into_iter().filter(|a| list.as_array().is_some_and(|l| l.contains(&json!(a)))).collect();
            if base.tables.iter().any(|t| &t.name == table) && !list.is_empty() {
                allow.insert(table.clone(), json!(list));
            }
        }
        if allow.is_empty() {
            return Err("Tick at least one thing that the key may do.".into());
        }
        let mut seed = [0; 32];
        std::fs::File::open("/dev/urandom").and_then(|mut f| f.read_exact(&mut seed)).map_err(|e| e.to_string())?;
        let key = seed.iter().fold(String::from("ros_"), |s, b| s + &format!("{b:02x}"));
        let id = held.iter().filter_map(|k| k["id"].as_u64()).max().unwrap_or(0).max(given["last"].as_u64().unwrap_or(0)) + 1;
        held.push(json!({"id": id, "name": name, "hash": hash(&key), "allow": allow}));
        made = json!(key);
    } else if let Some(id) = given["remove"].as_u64() {
        held.retain(|k| k["id"] != json!(id));
    }
    if given["make"].is_object() || given["remove"].is_u64() {
        let (file, draft) = (path.with_file_name("keys.json"), path.with_file_name("keys.part"));
        std::fs::write(&draft, json!(held).to_string()).and_then(|()| std::fs::rename(&draft, &file)).map_err(|e| e.to_string())?;
    }
    let shown: Vec<Value> = held.iter().map(|k| json!({"id": k["id"], "name": k["name"], "allow": k["allow"]})).collect();
    Ok(json!({"keys": shown, "made": made}))
}

pub struct Asked {
    pub method: String,
    pub path: Vec<String>,
    query: Map<String, Value>,
    pub key: String,
    host: String,
    pub origin: Option<String>,
    pub body: Vec<u8>,
    size: u64,
    pub more: Vec<(String, String)>, // Headers that mean something to a model's server and nothing here.
}

fn unescape(text: &str) -> Option<String> {
    let (mut out, mut bytes) = (Vec::new(), text.bytes());
    while let Some(b) = bytes.next() {
        out.push(match b {
            b'%' => {
                let pair = [bytes.next()?, bytes.next()?];
                u8::from_str_radix(std::str::from_utf8(&pair).ok()?, 16).ok()?
            }
            b'+' => b' ',
            b => b,
        });
    }
    String::from_utf8(out).ok()
}

fn here(host: &str) -> bool {
    let name = host.rsplit_once(':').filter(|(_, p)| p.bytes().all(|b| b.is_ascii_digit())).map_or(host, |(n, _)| n);
    ["127.0.0.1", "localhost", "[::1]"].contains(&name) || own(host).is_some()
}

/// The database whose app a host name such as `parts.localhost` belongs to. Each app has a name of its own, so that a browser
/// keeps its key apart from every other app's.
fn own(host: &str) -> Option<&str> {
    let name = host.split_once(':').map_or(host, |(n, _)| n).strip_suffix(".localhost")?;
    (!name.is_empty() && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')).then_some(name)
}

/// Read one request, or say why it can't be answered.
pub fn read(stream: &TcpStream, most: u64) -> Result<Option<Asked>, (u16, String)> {
    let bad = |why: &str| (400, why.to_string());
    let mut lines = BufReader::new(stream).take(most + 16_384);
    let mut line = String::new();
    lines.read_line(&mut line).map_err(|_| bad("The request can't be read."))?;
    if line.is_empty() {
        return Ok(None);
    }
    let mut size = line.len() as u64;
    let parts: Vec<&str> = line.split_whitespace().collect();
    let [method, target, _] = parts[..] else { return Err(bad("The request can't be read.")) };
    let (path, query) = target.split_once('?').unwrap_or((target, ""));
    let mut asked = Asked {
        method: method.into(),
        path: path.split('/').filter(|p| !p.is_empty()).map(|p| unescape(&p.replace('+', "%2B"))).collect::<Option<_>>().ok_or_else(|| bad("The address can't be read."))?,
        query: query.split('&').filter(|p| !p.is_empty()).map(|p| {
            let (k, v) = p.split_once('=').unwrap_or((p, ""));
            Some((unescape(k)?, json!(unescape(v)?)))
        }).collect::<Option<_>>().ok_or_else(|| bad("The address can't be read."))?,
        key: String::new(), host: String::new(), origin: None, body: Vec::new(), size: 0, more: Vec::new(),
    };
    let (mut length, mut host) = (0, String::new());
    loop {
        let mut line = String::new();
        lines.read_line(&mut line).map_err(|_| bad("The request can't be read."))?;
        size += line.len() as u64;
        if size > 16_384 {
            return Err((431, "The headers are too long.".into()));
        }
        let Some((name, value)) = line.trim_end().split_once(':') else {
            if line.trim_end().is_empty() && !line.is_empty() { break }
            return Err(bad("The request can't be read."));
        };
        match name.to_ascii_lowercase().as_str() {
            "content-length" => length = value.trim().parse::<u64>().map_err(|_| bad("The length can't be read."))?,
            "transfer-encoding" => return Err((411, "Send a Content-Length.".into())),
            "authorization" => asked.key = value.trim().strip_prefix("Bearer ").unwrap_or("").into(),
            "x-api-key" if asked.key.is_empty() => asked.key = value.trim().into(), // Where Anthropic's own library puts it.
            name @ ("anthropic-version" | "anthropic-beta") => asked.more.push((name.into(), value.trim().into())),
            "origin" => asked.origin = Some(value.trim().into()),
            "host" => host = value.trim().into(),
            _ => {}
        }
    }
    // Another site could give its own name this computer's address. Its pages still send that name.
    if !here(&host) {
        return Err((403, "This API answers only on this computer.".into()));
    }
    if length > most {
        return Err((413, format!("That is more than {} MB.", most >> 20)));
    }
    asked.body.resize(length as usize, 0);
    lines.read_exact(&mut asked.body).map_err(|_| bad("The request ended early."))?;
    asked.size = size + length;
    asked.host = host;
    Ok(Some(asked))
}

pub fn local(origin: &str) -> bool {
    origin.split_once("://").is_some_and(|(scheme, host)| ["http", "https"].contains(&scheme) && here(host))
}

pub fn head(status: u16, kind: &str, origin: Option<&String>) -> String {
    let word = match status { 200 => "OK", 201 => "Created", 204 => "No Content", 401 => "Unauthorized", 403 => "Forbidden", 404 => "Not Found", 429 => "Too Many Requests", _ => "Error" };
    let mut out = format!("HTTP/1.1 {status} {word}\r\nContent-Type: {kind}\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n");
    if let Some(origin) = origin.filter(|o| local(o)) {
        out += &format!("Access-Control-Allow-Origin: {origin}\r\nVary: Origin\r\nAccess-Control-Allow-Headers: authorization, content-type\r\nAccess-Control-Allow-Methods: GET, POST, PATCH, DELETE\r\n");
    }
    out
}

fn answer(path: &Path, kernel: &Mutex<Kernel>, asked: &Asked) -> Result<(u16, Value), (u16, String)> {
    let wrong = |why: String| (400, why);
    let held = keys(path).map_err(|why| (503, why))?;
    let sent = hash(&asked.key);
    let key = held.iter().find(|k| k["hash"] == json!(sent)).ok_or((401, "That key isn't known. Send it as Authorization: Bearer KEY.".to_string()))?;
    let id = key["id"].as_u64().unwrap_or(0);
    let base = Base::open(path).map_err(|why| (503, why))?;
    let parts: Vec<&str> = asked.path.iter().map(String::as_str).collect();
    let (table, row, action) = match (asked.method.as_str(), &parts[..]) {
        ("GET", ["tables"]) => {
            let tables: Vec<Value> = base.tables.iter().filter(|t| key["allow"][&t.name].is_array()).map(|t| {
                let mut shown = t.show();
                shown["may"] = key["allow"][&t.name].clone();
                shown
            }).collect();
            return Ok((200, json!({"name": base.name, "tables": tables})));
        }
        ("GET", ["tables", t]) => (t, None, "find"),
        ("POST", ["tables", t]) => (t, None, "add"),
        (m @ ("GET" | "PATCH" | "DELETE"), ["tables", t, id]) => {
            let id = id.parse::<i64>().map_err(|_| (404, "A row has a number.".to_string()))?;
            (t, Some(id), match m { "GET" => "find", "PATCH" => "edit", _ => "remove" })
        }
        _ => return Err((404, "There is nothing at that address. Try /tables".into())),
    };
    let allowed = key["allow"][*table].as_array().is_some_and(|l| l.contains(&json!(action)));
    let yes = kernel.lock().map(|mut k| k.may(id, id, allowed, asked.size, LIMIT + 16_384)).unwrap_or(false);
    if !yes {
        return Err((403, format!("This key may not {action} rows of {table}.")));
    }
    let mut given = json!({"do": action, "table": table, "by": key["name"], "at": now(), "day": today()});
    match (action, row) {
        ("find", None) => {
            for (name, value) in &asked.query {
                let text = value.as_str().unwrap_or("");
                given[name.as_str()] = match name.as_str() {
                    "search" | "sort" => value.clone(),
                    "down" => json!(text == "true"),
                    "limit" | "from" => json!(text.parse::<u64>().map_err(|_| (400, format!("{name} has to be a whole number.")))?),
                    _ => return Err((400, format!("{name} isn't something to search by. Use search, sort, down, limit or from."))),
                };
            }
            let t = base.table(&given).map_err(|why| (404, why))?;
            let found = base.rows(&given).map_err(wrong)?;
            let rows: Vec<Value> = found["rows"].as_array().into_iter().flatten().map(|r| named(t, r)).collect();
            Ok((200, json!({"rows": rows, "total": found["total"]})))
        }
        ("find", Some(id)) => {
            let t = base.table(&given).map_err(|why| (404, why))?;
            let found = base.db.all(&format!("SELECT * FROM {} WHERE id=?", quote(&t.name)), &[Cell::Int(id)]).map_err(wrong)?;
            let row = found.first().ok_or((404, "There is no such row.".to_string()))?;
            let mut out = Map::from_iter([("id".to_string(), json!(id))]);
            out.extend(t.columns.iter().zip(&row[1..]).map(|(c, v)| (c.name.clone(), c.give(v))));
            Ok((200, Value::Object(out)))
        }
        _ => {
            if action != "remove" {
                given["values"] = serde_json::from_slice(&asked.body).map_err(|_| (400, "Send the values as a JSON object.".to_string()))?;
            }
            given["id"] = json!(row);
            given["ids"] = json!([row]);
            let mut base = base;
            let done = base.change(&given).map_err(|why| if why.contains("isn't there") { (404, why) } else { (400, why) })?;
            Ok((if action == "add" { 201 } else { 200 }, done))
        }
    }
}

fn named(t: &crate::base::Table, row: &Value) -> Value {
    let names = std::iter::once("id").chain(t.columns.iter().map(|c| c.name.as_str()));
    Value::Object(names.enumerate().map(|(i, n)| (n.to_string(), row[i].clone())).collect())
}

/// Today where the person is. The clock alone would say what day it is in Greenwich, which in the evening in America is the next one.
pub fn today() -> String {
    let asked = Db::open(Path::new(":memory:"), true).and_then(|db| db.all("SELECT date('now', 'localtime')", &[]));
    if let Ok([row]) = asked.as_deref() && let [Cell::Text(day)] = &row[..] { day.clone() } else { now()[..10].into() }
}

/// The time in the form that the change log uses, in UTC.
pub fn now() -> String {
    let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default();
    let (days, left) = ((t.as_secs() / 86_400) as i64 + 719_468, t.as_secs() % 86_400);
    let era = days.div_euclid(146_097);
    let of = days - era * 146_097;
    let y = (of - of / 1460 + of / 36_524 - of / 146_096) / 365;
    let day = of - (365 * y + y / 4 - y / 100);
    let m = (5 * day + 2) / 153;
    let (d, m) = (day - (153 * m + 2) / 5 + 1, if m < 10 { m + 3 } else { m - 9 });
    format!("{:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}.{:03}+00:00", y + era * 400 + i64::from(m <= 2), left / 3600, left / 60 % 60, left % 60, t.subsec_millis())
}

/// A file of the app that was made for a database. It holds code and no records: those need a key.
fn page(folder: &Path, asked: &[String], stream: &mut TcpStream) -> Result<(), (u16, String)> {
    let none = || (404, "There is no such page.".to_string());
    let plain = |p: &String| !p.starts_with('.') && p.bytes().all(|b| b.is_ascii_alphanumeric() || b"-_. ".contains(&b));
    if !asked.iter().all(plain) {
        return Err(none());
    }
    let root = folder.canonicalize().map_err(|_| none())?;
    let file = asked.iter().fold(root.clone(), |at, p| at.join(p));
    let file = if asked.is_empty() { root.join("index.html") } else { file };
    // A link must not lead out of the folder.
    let file = file.canonicalize().ok().filter(|f| f.starts_with(&root) && f.is_file()).ok_or_else(none)?;
    let kind = match file.extension().and_then(|e| e.to_str()).unwrap_or("") {
        "html" => "text/html; charset=utf-8", "js" | "mjs" => "text/javascript; charset=utf-8", "css" => "text/css; charset=utf-8", "json" | "map" => "application/json",
        "svg" => "image/svg+xml", "png" => "image/png", "jpg" | "jpeg" => "image/jpeg", "webp" => "image/webp", "ico" => "image/x-icon", "woff2" => "font/woff2", "wasm" => "application/wasm",
        _ => return Err(none()),
    };
    let held = std::fs::read(&file).map_err(|_| none())?;
    let policy = "Content-Security-Policy: default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'\r\nReferrer-Policy: no-referrer\r\n";
    let _ = stream.write_all(format!("{}{policy}Content-Length: {}\r\n\r\n", head(200, kind, None), held.len()).as_bytes()).and_then(|()| stream.write_all(&held));
    Ok(())
}

/// Tell a program about each change to the tables that its key may find, for as long as it listens.
fn live(path: &Path, asked: &Asked, stream: &mut TcpStream) -> Result<(), (u16, String)> {
    let sent = json!(hash(&asked.key));
    let mut started = false;
    let mut at = -1;
    loop {
        let held = keys(path).map_err(|why| (503, why))?;
        let Some(key) = held.iter().find(|k| k["hash"] == sent) else { return Err((401, "That key isn't known.".into())) };
        let base = Base::open(path).map_err(|why| (503, why))?;
        if !started {
            at = base.db.count("SELECT coalesce(max(id), 0) FROM changes", &[]).map_err(|why| (503, why))?;
            let start = head(200, "text/event-stream", asked.origin.as_ref()) + "\r\n: listening\n\n";
            if stream.write_all(start.as_bytes()).is_err() { return Ok(()) }
            started = true;
        }
        let news = base.db.all("SELECT id, operation, arguments FROM changes WHERE id>? ORDER BY id LIMIT 500", &[Cell::Int(at)]).unwrap_or_default();
        let mut said = String::from(": \n\n"); // Shows whether anyone is still there.
        for row in news {
            let [Cell::Int(id), Cell::Text(op), Cell::Text(held)] = &row[..] else { continue };
            at = *id;
            let held: Value = serde_json::from_str(held).unwrap_or_default();
            // An undo names no table, so everyone looks again.
            let table = held["table"].as_str();
            if table.is_none_or(|t| key["allow"][t].as_array().is_some_and(|l| l.contains(&json!("find")))) {
                said += &format!("data: {}\n\n", json!({"change": id, "did": op, "table": table, "id": held["id"].as_i64().or(held["ids"][0].as_i64())}));
            }
        }
        if stream.write_all(said.as_bytes()).is_err() { return Ok(()) }
        std::thread::sleep(Duration::from_millis(400));
    }
}

/// One address for all databases in a folder: /NAME/tables/...
pub fn serve(folder: &Path, port: u16, program: &Path) -> Result<(), String> {
    let kernel = Arc::new(Mutex::new(Kernel::start(program)?));
    let listener = TcpListener::bind(("127.0.0.1", port)).map_err(|e| crate::door::taken(port, &e))?;
    println!("{}", json!({"port": listener.local_addr().map_err(|e| e.to_string())?.port()}));
    // Whoever started this holds the other end. When they are gone, so is the API.
    // Until then, a line that they send holds the passwords of the servers that databases live on.
    std::thread::spawn(|| {
        for line in std::io::stdin().lines().map_while(Result::ok) {
            if let Ok(said) = serde_json::from_str::<Value>(&line) {
                crate::postgres::know(&said["homes"]);
            }
        }
        std::process::exit(0);
    });
    let busy = Arc::new(AtomicUsize::new(0));
    for stream in listener.incoming() {
        let Ok(mut stream) = stream else { continue };
        let (kernel, folder, busy) = (kernel.clone(), folder.to_path_buf(), busy.clone());
        std::thread::spawn(move || {
            let place = Place(busy);
            one(&mut stream, &folder, &kernel, place.0.fetch_add(1, Ordering::SeqCst));
        });
    }
    Ok(())
}

/// A place among the requests that are answered at once. It is given back whatever happens to the request.
pub struct Place(pub Arc<AtomicUsize>);

impl Drop for Place {
    fn drop(&mut self) {
        self.0.fetch_sub(1, Ordering::SeqCst);
    }
}

fn one(stream: &mut TcpStream, folder: &Path, kernel: &Mutex<Kernel>, many: usize) {
    let _ = stream.set_read_timeout(Some(Duration::from_secs(15)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(15)));
    let mut origin = None;
    let said = if many >= AT_ONCE { Err((429, "Too many programs ask at once.".to_string())) } else {
        read(stream, LIMIT).and_then(|asked| {
            let Some(mut asked) = asked else { return Ok(None) };
            origin.clone_from(&asked.origin);
            if asked.origin.as_ref().is_some_and(|o| !local(o)) {
                return Err((403, "Only a page on this computer may use this API.".into()));
            }
            if asked.method == "OPTIONS" {
                return Ok(Some((204, Value::Null)));
            }
            let id = if asked.path.is_empty() { String::new() } else { asked.path.remove(0) };
            let path: PathBuf = folder.join(&id).join("data.sqlite");
            if id.is_empty() || !id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-') || !path.is_file() {
                return Err((404, "There is no such database.".into()));
            }
            if own(&asked.host).is_some_and(|name| name != id) {
                return Err((403, "This address belongs to another app.".into()));
            }
            if asked.method == "GET" && asked.path.first().is_some_and(|p| p == "app") {
                if own(&asked.host).is_none() {
                    let port = stream.local_addr().map(|a| a.port()).unwrap_or(0);
                    let to = format!("HTTP/1.1 302 Found\r\nLocation: http://{id}.localhost:{port}/{id}/app/\r\nCache-Control: no-store\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                    let _ = stream.write_all(to.as_bytes());
                    return Ok(None);
                }
                return page(&folder.join(&id).join("app"), &asked.path[1..], stream).map(|()| None);
            }
            if asked.method == "GET" && asked.path == ["live"] {
                return live(&path, &asked, stream).map(|()| None);
            }
            answer(&path, kernel, &asked).map(Some)
        })
    };
    let (status, body) = match said {
        Ok(None) => return,
        Ok(Some((204, _))) => (204, String::new()),
        Ok(Some((status, body))) => (status, body.to_string()),
        Err((status, why)) => (status, json!({"error": why}).to_string()),
    };
    let _ = stream.write_all(format!("{}Content-Length: {}\r\n\r\n{body}", head(status, "application/json", origin.as_ref()), body.len()).as_bytes());
}

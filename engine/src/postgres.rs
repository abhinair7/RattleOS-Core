//! A client for PostgreSQL, written from its protocol: https://www.postgresql.org/docs/current/protocol.html
//!
//! It speaks in the clear only on this computer. A server elsewhere is reached through the encrypted tunnel that launcher/servers.py
//! opens. With a password, the server has to prove that it knows it too (SCRAM, RFC 5802 and 7677), or nothing is sent.

use crate::sqlite::Cell;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::io::{BufReader, Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::os::unix::net::UnixStream;
use std::sync::Mutex;
use std::time::Duration;

const LONGEST: usize = 256 << 20; // Bytes in one message.
const WAIT: Duration = Duration::from_secs(120);
const IDLE: usize = 8; // Open connections that are kept for the next request, for each place.

/// Where a database lives on a server. The password isn't part of it, and is never in a file of ours.
#[derive(Clone, Debug, PartialEq)]
pub struct Place {
    pub host: String,
    pub port: u16,
    pub database: String,
    pub user: String,
    pub schema: String,
    /// Only ever read, such as a company's own database.
    pub reads: bool,
}

impl Place {
    pub fn read(given: &Value) -> Result<Place, String> {
        let word = |key: &str| given[key].as_str().map(str::trim).filter(|t| !t.is_empty() && t.len() <= 200 && !t.contains(char::is_control)).map(String::from);
        let place = Place {
            host: word("host").ok_or("Say on which computer the server runs.")?,
            port: given["port"].as_u64().and_then(|p| u16::try_from(p).ok()).filter(|p| *p > 0).unwrap_or(5432),
            database: word("database").ok_or("Say which database on the server to use.")?,
            user: word("user").ok_or("Say as whom to sign in.")?,
            schema: word("schema").ok_or("Say what the place on the server is called.")?,
            reads: false,
        };
        if place.schema.len() > 63 || !place.schema.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_') {
            return Err("The place on the server has a name of small letters, digits and _.".into());
        }
        Ok(place)
    }

    pub fn show(&self) -> Value {
        json!({"host": self.host, "port": self.port, "database": self.database, "user": self.user, "schema": self.schema})
    }

    /// The name under which the password for this server is known.
    pub fn server(&self) -> String {
        format!("{}@{}:{}/{}", self.user, self.host, self.port, self.database)
    }
}

/// What the launcher said about each server: the password, and the tunnel to it.
static KNOWN: Mutex<BTreeMap<String, (Option<String>, Option<String>)>> = Mutex::new(BTreeMap::new());
static OPEN: Mutex<Vec<(Place, Postgres)>> = Mutex::new(Vec::new());

/// Take in passwords and tunnels: {"user@host:port/database": {"password": ..., "tunnel": ...}}.
pub fn know(homes: &Value) {
    let mut known = KNOWN.lock().unwrap_or_else(|e| e.into_inner());
    for (name, held) in homes.as_object().into_iter().flatten() {
        known.insert(name.clone(), (held["password"].as_str().map(String::from), held["tunnel"].as_str().map(String::from)));
    }
}

// The way there

enum Wire {
    Net(TcpStream),
    Here(UnixStream),
}

impl Read for Wire {
    fn read(&mut self, into: &mut [u8]) -> std::io::Result<usize> {
        match self { Wire::Net(s) => s.read(into), Wire::Here(s) => s.read(into) }
    }
}

impl Write for Wire {
    fn write(&mut self, from: &[u8]) -> std::io::Result<usize> {
        match self { Wire::Net(s) => s.write(from), Wire::Here(s) => s.write(from) }
    }

    fn flush(&mut self) -> std::io::Result<()> {
        match self { Wire::Net(s) => s.flush(), Wire::Here(s) => s.flush() }
    }
}

impl Wire {
    fn to(place: &Place, tunnel: Option<&str>) -> Result<Wire, String> {
        let gone = |e: std::io::Error| format!("No PostgreSQL answers on {}, port {}. {}.", place.host, place.port, e.to_string().split(" (os").next().unwrap_or(""));
        let wire = if let Some(path) = tunnel {
            Wire::Here(UnixStream::connect(path).map_err(|_| "The encrypted way to the server is closed. Open Rattle OS and try again.")?)
        } else if place.host.starts_with('/') {
            Wire::Here(UnixStream::connect(format!("{}/.s.PGSQL.{}", place.host, place.port)).map_err(gone)?)
        } else if ["localhost", "127.0.0.1", "::1"].contains(&place.host.as_str()) {
            let mut last = None;
            let mut found = None;
            for at in (place.host.as_str(), place.port).to_socket_addrs().map_err(gone)?.filter(|a| a.ip().is_loopback()) {
                match TcpStream::connect_timeout(&at, Duration::from_secs(5)) {
                    Ok(s) => { found = Some(s); break }
                    Err(e) => last = Some(e),
                }
            }
            Wire::Net(found.ok_or_else(|| last.map_or_else(|| format!("{} isn't this computer.", place.host), gone))?)
        } else {
            return Err("A server on another computer is reached only through the encrypted way that Rattle OS opens.".into());
        };
        let set = match &wire {
            Wire::Net(s) => s.set_nodelay(true).and_then(|()| s.set_read_timeout(Some(WAIT))).and_then(|()| s.set_write_timeout(Some(WAIT))),
            Wire::Here(s) => s.set_read_timeout(Some(WAIT)).and_then(|()| s.set_write_timeout(Some(WAIT))),
        };
        set.map_err(|e| e.to_string())?;
        Ok(wire)
    }

    /// Nothing waits to be read, and the other end hasn't gone.
    fn quiet(&mut self) -> bool {
        let still = |on: bool, w: &Wire| match w { Wire::Net(s) => s.set_nonblocking(on), Wire::Here(s) => s.set_nonblocking(on) }.is_ok();
        let mut one = [0];
        still(true, self) && matches!(self.read(&mut one), Err(e) if e.kind() == std::io::ErrorKind::WouldBlock) && still(false, self)
    }
}

// SCRAM

fn hmac(key: &[u8], text: &[u8]) -> [u8; 32] {
    let mut block = [0u8; 64];
    if key.len() > 64 { block[..32].copy_from_slice(&Sha256::digest(key)) } else { block[..key.len()].copy_from_slice(key) }
    let inner = Sha256::new().chain_update(block.map(|b| b ^ 0x36)).chain_update(text).finalize();
    Sha256::new().chain_update(block.map(|b| b ^ 0x5c)).chain_update(inner).finalize().into()
}

/// PBKDF2 for one block, which is all that SCRAM-SHA-256 needs.
fn stretch(password: &[u8], salt: &[u8], times: u32) -> [u8; 32] {
    let mut last = hmac(password, &[salt, &[0, 0, 0, 1]].concat());
    let mut out = last;
    for _ in 1..times {
        last = hmac(password, &last);
        out.iter_mut().zip(last).for_each(|(o, l)| *o ^= l);
    }
    out
}

const LETTERS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

fn encode(bytes: &[u8]) -> String {
    let mut out = String::new();
    for three in bytes.chunks(3) {
        let n = u32::from(three[0]) << 16 | u32::from(*three.get(1).unwrap_or(&0)) << 8 | u32::from(*three.get(2).unwrap_or(&0));
        for i in 0..4 {
            out.push(if i <= three.len() { char::from(LETTERS[(n >> (18 - 6 * i) & 63) as usize]) } else { '=' });
        }
    }
    out
}

fn decode(text: &str) -> Option<Vec<u8>> {
    let held = text.trim_end_matches('=');
    if text.len() % 4 != 0 || text.len() - held.len() > 2 {
        return None;
    }
    let (mut out, mut n, mut bits) = (Vec::new(), 0u32, 0);
    for c in held.bytes() {
        n = n << 6 | u32::try_from(LETTERS.iter().position(|l| *l == c)?).ok()?;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((n >> bits & 255) as u8);
        }
    }
    (encode(&out) == text).then_some(out) // Bits that no byte uses have to be zero, so each value has one spelling.
}

/// Our side of the talk in which both ends show that they know the password, and neither says it.
struct Proof {
    password: String,
    bare: String,
    ours: String,
    expected: Vec<u8>,
}

impl Proof {
    fn new(password: &str, nonce: &str) -> Proof {
        Proof { password: password.into(), bare: format!("n=,r={nonce}"), ours: nonce.into(), expected: Vec::new() }
    }

    fn first(&self) -> String {
        format!("n,,{}", self.bare)
    }

    fn last(&mut self, said: &str) -> Result<String, String> {
        let part = |key: &str| said.split(',').find_map(|p| p.strip_prefix(key)).unwrap_or("");
        let (nonce, salt, times) = (part("r="), decode(part("s=")).unwrap_or_default(), part("i=").parse::<u32>().unwrap_or(0));
        // Few rounds would let whoever plays the server guess the password from our answer.
        if nonce.len() <= self.ours.len() || !nonce.starts_with(&self.ours) || salt.is_empty() || !(4096..=2_000_000).contains(&times) {
            return Err("The server's side of signing in isn't as it should be. Nothing was sent.".into());
        }
        let salted = stretch(self.password.as_bytes(), &salt, times);
        let plain = format!("c=biws,r={nonce}");
        let all = format!("{},{said},{plain}", self.bare);
        let key = hmac(&salted, b"Client Key");
        let signed = hmac(&Sha256::digest(key), all.as_bytes());
        self.expected = hmac(&hmac(&salted, b"Server Key"), all.as_bytes()).to_vec();
        let proof: Vec<u8> = key.iter().zip(signed).map(|(k, s)| k ^ s).collect();
        Ok(format!("{plain},p={}", encode(&proof)))
    }

    fn proven(&self, said: &str) -> bool {
        !self.expected.is_empty() && said.strip_prefix("v=").and_then(|v| decode(v.split(',').next().unwrap_or(""))).as_ref() == Some(&self.expected)
    }
}

fn nonce() -> Result<String, String> {
    let mut bytes = [0u8; 24];
    std::fs::File::open("/dev/urandom").and_then(|mut f| f.read_exact(&mut bytes)).map_err(|e| e.to_string())?;
    Ok(encode(&bytes))
}

// Messages

/// Reads a message part by part. A message that ends too early gives an error and never a panic.
struct Parts<'a>(&'a [u8]);

impl<'a> Parts<'a> {
    fn bytes(&mut self, n: usize) -> Result<&'a [u8], String> {
        let (now, rest) = self.0.split_at_checked(n).ok_or("The server's answer can't be read.")?;
        self.0 = rest;
        Ok(now)
    }

    fn short(&mut self) -> Result<u16, String> {
        self.bytes(2).map(|b| u16::from_be_bytes([b[0], b[1]]))
    }

    fn long(&mut self) -> Result<i32, String> {
        self.bytes(4).map(|b| i32::from_be_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn text(&mut self) -> Result<String, String> {
        let end = self.0.iter().position(|b| *b == 0).ok_or("The server's answer can't be read.")?;
        let said = String::from_utf8_lossy(self.bytes(end)?).into_owned();
        self.bytes(1)?;
        Ok(said)
    }
}

/// What went wrong, in words for a person.
fn trouble(body: &[u8]) -> String {
    let (mut parts, mut code, mut said) = (Parts(body), String::new(), String::new());
    while let Ok(&[kind]) = parts.bytes(1) {
        match (kind, parts.text()) {
            (b'C', Ok(t)) => code = t,
            (b'M', Ok(t)) => said = t,
            (0, _) | (_, Err(_)) => break,
            _ => {}
        }
    }
    let end = if said.ends_with('.') { "" } else { "." };
    match code.as_str() {
        "28P01" | "28000" => "The server refuses this user or password.".into(),
        "3D000" => "There is no such database on the server.".into(),
        "42501" => format!("The server doesn't allow this user to do that: {said}{end}"),
        "57014" => "That took the server longer than 30 seconds, so I stopped it.".into(),
        "55P03" => "Someone else is changing it at this moment. Try again.".into(),
        "22021" => "PostgreSQL can't keep a text that holds a zero byte.".into(),
        "P0001" => said, // Raised by our own rules.
        _ => format!("PostgreSQL says: {said}{end}"),
    }
}

/// A value as PostgreSQL gave it, by the number of its type.
fn cell(kind: i32, text: &str) -> Cell {
    match kind {
        16 => Cell::Int((text == "t").into()),
        20 | 21 | 23 | 26 => text.parse().map_or_else(|_| Cell::Text(text.into()), Cell::Int),
        700 | 701 => text.parse().map_or_else(|_| Cell::Text(text.into()), Cell::Real),
        _ => Cell::Text(text.into()),
    }
}

/// Our statements mark values with ? or ?1, as SQLite does. PostgreSQL wants $1.
fn dollars(sql: &str) -> String {
    let (mut out, mut n, mut inside) = (String::with_capacity(sql.len() + 8), 0, None);
    let mut chars = sql.chars().peekable();
    while let Some(c) = chars.next() {
        match (inside, c) {
            (None, '?') => {
                if chars.peek().is_none_or(|c| !c.is_ascii_digit()) {
                    n += 1;
                    out += &format!("${n}");
                } else {
                    out.push('$');
                }
                continue;
            }
            (None, '"' | '\'') => inside = Some(c),
            (Some(q), _) if q == c => inside = None,
            _ => {}
        }
        out.push(c);
    }
    out
}

/// How many things about a schema speak against opening it. On a server that others use too, a view, function or trigger that someone else
/// put there would run with our rights. So the schema and all that is in it has to belong to the user who signs in, and nobody else may
/// add to it. This is asked before the schema is on the path, so nothing in it can take the place of what is used here.
const STRANGE: &str = "WITH me AS (SELECT oid AS o FROM pg_catalog.pg_roles WHERE rolname = current_user), it AS (SELECT oid AS o, nspowner FROM pg_catalog.pg_namespace WHERE nspname = ?) \
    SELECT CAST(count(*) AS INTEGER) FROM (\
    SELECT 1 FROM it WHERE nspowner <> (SELECT o FROM me) OR pg_catalog.has_schema_privilege(CAST('public' AS name), it.o, 'CREATE') \
    UNION ALL SELECT 1 FROM pg_catalog.pg_class c JOIN it ON it.o = c.relnamespace WHERE c.relowner <> (SELECT o FROM me) OR c.relkind NOT IN ('r', 'i') \
    UNION ALL SELECT 1 FROM pg_catalog.pg_proc p JOIN it ON it.o = p.pronamespace WHERE p.proowner <> (SELECT o FROM me) \
    UNION ALL SELECT 1 FROM pg_catalog.pg_operator p JOIN it ON it.o = p.oprnamespace WHERE p.oprowner <> (SELECT o FROM me) \
    UNION ALL SELECT 1 FROM pg_catalog.pg_type t JOIN it ON it.o = t.typnamespace WHERE t.typowner <> (SELECT o FROM me) \
    UNION ALL SELECT 1 FROM pg_catalog.pg_trigger t JOIN pg_catalog.pg_class c ON c.oid = t.tgrelid JOIN it ON it.o = c.relnamespace JOIN pg_catalog.pg_proc p ON p.oid = t.tgfoid WHERE p.proowner <> (SELECT o FROM me)\
    ) strange";

pub struct Postgres {
    wire: BufReader<Wire>,
    out: Vec<u8>,
    state: u8,
    broken: bool,
    /// What the server said about itself, such as its version.
    pub about: BTreeMap<String, String>,
    /// Whether it asked for the password.
    pub asked: bool,
}

impl Postgres {
    /// A connection that is open already, or a new one.
    pub fn open(place: &Place) -> Result<Postgres, String> {
        let held = {
            let mut open = OPEN.lock().unwrap_or_else(|e| e.into_inner());
            open.iter().position(|(p, _)| p == place).map(|i| open.swap_remove(i).1)
        };
        if let Some(mut held) = held {
            if held.wire.buffer().is_empty() && held.wire.get_mut().quiet() {
                return Ok(held);
            }
        }
        let known = KNOWN.lock().unwrap_or_else(|e| e.into_inner()).get(&place.server()).cloned();
        let (password, tunnel) = known.ok_or_else(|| format!("Rattle OS isn't signed in to {}. Enter the password again under Where it lives.", place.host))?;
        Postgres::start(Wire::to(place, tunnel.as_deref())?, place, password.as_deref(), &nonce()?)
    }

    /// Keep an unused connection for the next request.
    pub fn rest(self, place: &Place) {
        if !self.broken && self.state == b'I' {
            let mut open = OPEN.lock().unwrap_or_else(|e| e.into_inner());
            if open.iter().filter(|(p, _)| p == place).count() < IDLE {
                open.push((place.clone(), self));
            }
        }
    }

    fn start(wire: Wire, place: &Place, password: Option<&str>, nonce: &str) -> Result<Postgres, String> {
        let mut me = Postgres { wire: BufReader::with_capacity(1 << 16, wire), out: Vec::new(), state: 0, broken: false, about: BTreeMap::new(), asked: false };
        let mut body = 196_608i32.to_be_bytes().to_vec();
        let reads: &[(&str, &str)] = if place.reads { &[("default_transaction_read_only", "on"), ("statement_timeout", "30000")] } else { &[] };
        for (key, value) in [("user", place.user.as_str()), ("database", &place.database), ("client_encoding", "UTF8"), ("DateStyle", "ISO, YMD"), ("application_name", if place.reads { "Mello" } else { "RattleOS" }),
            ("search_path", "pg_catalog"), ("synchronous_commit", "on"), ("lock_timeout", "10000"), ("idle_in_transaction_session_timeout", "60000")].iter().chain(reads).copied() {
            for part in [key, value] {
                body.extend_from_slice(part.as_bytes());
                body.push(0);
            }
        }
        body.push(0);
        let long = i32::try_from(body.len() + 4).map_err(|_| "That name is too long.")?;
        me.out.extend_from_slice(&long.to_be_bytes());
        me.out.extend_from_slice(&body);
        me.push()?;
        let mut proof: Option<Proof> = None;
        let mut proven = false;
        loop {
            let (kind, body) = me.next()?;
            let mut parts = Parts(&body);
            match kind {
                b'E' => return Err(trouble(&body)),
                b'R' => match (parts.long()?, password) {
                    (0, None) => {}
                    (0, Some(_)) if proven => {}
                    (0, Some(_)) => return Err("The server let us in without looking at the password, so nothing shows that it is the right one. Leave the password empty if that is how it is set up.".into()),
                    (_, None) => return Err("The server asks for a password.".into()),
                    (10, Some(word)) => {
                        me.asked = true;
                        if !body[4..].split(|b| *b == 0).any(|m| m == b"SCRAM-SHA-256") {
                            return Err("The server doesn't offer SCRAM-SHA-256, the only way to sign in that Rattle OS uses.".into());
                        }
                        let p = Proof::new(word, nonce);
                        let first = p.first();
                        let mut said = b"SCRAM-SHA-256\0".to_vec();
                        said.extend_from_slice(&i32::try_from(first.len()).unwrap_or(0).to_be_bytes());
                        said.extend_from_slice(first.as_bytes());
                        proof = Some(p);
                        me.put(b'p', &said);
                        me.push()?;
                    }
                    (11, Some(_)) => {
                        let last = proof.as_mut().ok_or("The server's answer can't be read.")?.last(&String::from_utf8_lossy(parts.0))?;
                        me.put(b'p', last.as_bytes());
                        me.push()?;
                    }
                    (12, Some(_)) => {
                        proven = proof.as_ref().is_some_and(|p| p.proven(&String::from_utf8_lossy(parts.0)));
                        if !proven {
                            return Err("The server couldn't show that it knows the password. It may not be the one that you think it is.".into());
                        }
                    }
                    _ => return Err("The server wants the password in a way that others could read or replay. Set password_encryption to scram-sha-256 there, and the password again.".into()),
                },
                b'Z' => break,
                _ => {}
            }
        }
        if !place.reads && me.about.get("server_encoding").is_some_and(|e| e != "UTF8") {
            return Err(format!("This database keeps text as {}, which can't hold every letter. Make one with UTF8.", me.about["server_encoding"]));
        }
        if !place.reads && me.about.get("in_hot_standby").is_some_and(|s| s == "on") {
            return Err("This server is a copy that can only be read. Use the main one.".into());
        }
        if !place.schema.is_empty() {
            let (found, _) = me.ask(STRANGE, &[&[Cell::Text(place.schema.clone())]])?;
            if found != [[Cell::Int(0)]] {
                return Err(format!("{} on {} belongs to another user of the server, or someone else can change what is in it. Rattle OS doesn't open it, because it could do things with your rights. Sign in as the user that it belongs to.", place.schema, place.host));
            }
            me.ask(&format!("SET search_path TO \"{}\", pg_catalog", place.schema), &[&[]])?;
        }
        Ok(me)
    }

    fn put(&mut self, kind: u8, body: &[u8]) {
        self.out.push(kind);
        self.out.extend_from_slice(&(body.len() as u32 + 4).to_be_bytes());
        self.out.extend_from_slice(body);
    }

    fn push(&mut self) -> Result<(), String> {
        let sent = self.wire.get_mut().write_all(&self.out);
        self.out.clear();
        sent.map_err(|e| self.lost(&e))
    }

    fn lost(&mut self, why: &std::io::Error) -> String {
        self.broken = true;
        format!("The connection to PostgreSQL broke off. {why}")
    }

    /// The next message that says something to us.
    fn next(&mut self) -> Result<(u8, Vec<u8>), String> {
        loop {
            let mut head = [0u8; 5];
            self.wire.read_exact(&mut head).map_err(|e| self.lost(&e))?;
            let long = u32::from_be_bytes([head[1], head[2], head[3], head[4]]) as usize;
            if !(4..=LONGEST).contains(&long) {
                self.broken = true;
                return Err("The server's answer can't be read.".into());
            }
            let mut body = vec![0u8; long - 4];
            self.wire.read_exact(&mut body).map_err(|e| self.lost(&e))?;
            match head[0] {
                b'S' => {
                    let mut parts = Parts(&body);
                    let (key, value) = (parts.text()?, parts.text()?);
                    self.about.insert(key, value);
                }
                b'N' | b'A' | b'K' => {} // Notices, news for listeners, and the key for cancelling.
                b'Z' => {
                    self.state = *body.first().unwrap_or(&0);
                    return Ok((b'Z', body));
                }
                kind => return Ok((kind, body)),
            }
        }
    }

    /// One statement, once for each row of values. Gives the rows of the first, and what the last one did.
    pub fn ask(&mut self, sql: &str, rows: &[&[Cell]]) -> Result<(Vec<Vec<Cell>>, String), String> {
        if self.broken {
            return Err("The connection to PostgreSQL broke off.".into());
        }
        let zero = |c: &Cell| matches!(c, Cell::Text(t) if t.contains('\0'));
        if sql.contains('\0') || rows.iter().any(|r| r.iter().any(zero)) {
            return Err("PostgreSQL can't keep a text that holds a zero byte.".into());
        }
        let mut body = vec![0];
        body.extend_from_slice(dollars(sql).as_bytes());
        body.extend_from_slice(&[0, 0, 0]);
        self.put(b'P', &body);
        for values in rows {
            let mut body = vec![0, 0, 0, 0];
            body.extend_from_slice(&u16::try_from(values.len()).map_err(|_| "Too many values.")?.to_be_bytes());
            for value in *values {
                let text = match value {
                    Cell::Null => {
                        body.extend_from_slice(&(-1i32).to_be_bytes());
                        continue;
                    }
                    Cell::Int(n) => n.to_string(),
                    Cell::Real(n) => format!("{n:?}"),
                    Cell::Text(t) => t.clone(),
                };
                body.extend_from_slice(&i32::try_from(text.len()).map_err(|_| "That text is too long.")?.to_be_bytes());
                body.extend_from_slice(text.as_bytes());
            }
            body.extend_from_slice(&[0, 0]);
            self.put(b'B', &body);
            if rows.len() == 1 {
                self.put(b'D', b"P\0");
            }
            self.put(b'E', &[0, 0, 0, 0, 0]);
        }
        self.put(b'S', &[]);
        self.push()?;
        let (mut kinds, mut found, mut done, mut wrong): (Vec<i32>, _, _, Option<String>) = (Vec::new(), Vec::new(), String::new(), None);
        loop {
            let (kind, body) = self.next()?;
            let mut parts = Parts(&body);
            match kind {
                b'E' => wrong = wrong.or_else(|| Some(trouble(&body))),
                b'T' => {
                    kinds = (0..parts.short()?).map(|_| {
                        parts.text()?;
                        parts.bytes(6)?;
                        let kind = parts.long()?;
                        parts.bytes(8)?;
                        Ok(kind)
                    }).collect::<Result<_, String>>()?;
                }
                b'D' => {
                    let count = usize::from(parts.short()?);
                    let row: Vec<Cell> = (0..count).map(|i| {
                        let long = parts.long()?;
                        let Ok(long) = usize::try_from(long) else { return Ok(Cell::Null) };
                        let text = std::str::from_utf8(parts.bytes(long)?).map_err(|_| "The server sent a text that isn't UTF-8.")?;
                        Ok(cell(*kinds.get(i).unwrap_or(&25), text))
                    }).collect::<Result<_, String>>()?;
                    found.push(row);
                }
                b'C' => done = parts.text()?,
                b'Z' => return wrong.map_or(Ok((found, done)), Err),
                _ => {}
            }
        }
    }

    /// Everything that `work` does happens, or none of it.
    pub fn end(&mut self, keep: bool) -> Result<(), String> {
        if !keep {
            return self.ask("ROLLBACK", &[&[]]).map(|_| ());
        }
        match self.ask("COMMIT", &[&[]]) {
            // A transaction that failed on the way answers COMMIT with ROLLBACK, and with no error.
            Ok((_, did)) if did == "COMMIT" => Ok(()),
            Ok(_) => Err("PostgreSQL took the change back.".into()),
            Err(_) if self.broken => Err("The connection broke off while this was being saved. Look whether the change is there before you repeat it.".into()),
            Err(why) => Err(why),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn hex(bytes: &[u8]) -> String {
        bytes.iter().map(|b| format!("{b:02x}")).collect()
    }

    #[test]
    fn signing_in_follows_the_published_example() {
        // RFC 4231, cases 1 and 6.
        assert_eq!(hex(&hmac(&[0x0b; 20], b"Hi There")), "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7");
        assert_eq!(hex(&hmac(&[0xaa; 131], b"Test Using Larger Than Block-Size Key - Hash Key First")), "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54");
        // RFC 7677, section 3. PostgreSQL ignores the name in it, so the name is put in by hand.
        let mut p = Proof::new("pencil", "rOprNGfwEbeRWgbNEkqO");
        p.bare = "n=user,r=rOprNGfwEbeRWgbNEkqO".into();
        let said = p.last("r=rOprNGfwEbeRWgbNEkqO%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0,s=W22ZaJ0SNY7soEsUEjb6gQ==,i=4096").unwrap();
        assert_eq!(said, "c=biws,r=rOprNGfwEbeRWgbNEkqO%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0,p=dHzbZapWIk4jUhN+Ute9ytag9zjfMHgsqmmiz7AndVQ=");
        assert!(p.proven("v=6rriTRBi23WpRR/wtup+mMhUZUn/dB5nLTJRsjl95G4="));
        assert!(!p.proven("v=6rriTRBi23WpRR/wtup+mMhUZUn/dB5nLTJRsjl95G5=")); // The same bytes, spelled in a way that nobody writes.
        assert!(!p.proven("v=7rriTRBi23WpRR/wtup+mMhUZUn/dB5nLTJRsjl95G4="));
    }

    #[test]
    fn a_false_server_gets_nothing() {
        let good = "r=abcXYZ,s=W22ZaJ0SNY7soEsUEjb6gQ==,i=4096";
        assert!(Proof::new("p", "abc").last(good).is_ok());
        for bad in ["r=abc,s=W22ZaJ0SNY7soEsUEjb6gQ==,i=4096", "r=zzzXYZ,s=W22ZaJ0SNY7soEsUEjb6gQ==,i=4096", "r=abcXYZ,s=,i=4096", "r=abcXYZ,s=W22ZaJ0SNY7soEsUEjb6gQ==,i=1", "r=abcXYZ,s=W22ZaJ0SNY7soEsUEjb6gQ==,i=4000000000", ""] {
            assert!(Proof::new("p", "abc").last(bad).is_err(), "{bad}");
        }
        assert!(!Proof::new("p", "abc").proven("v="));
    }

    #[test]
    fn base64_goes_there_and_back() {
        for (bytes, text) in [(&b""[..], ""), (b"f", "Zg=="), (b"fo", "Zm8="), (b"foo", "Zm9v"), (b"foobar", "Zm9vYmFy")] {
            assert_eq!(encode(bytes), text);
            assert_eq!(decode(text).as_deref(), Some(bytes));
        }
        for bad in ["Zg", "Z===", "Zm9%", "Zh==", "Zm9="] {
            assert_eq!(decode(bad), None, "{bad}");
        }
    }

    #[test]
    fn marks_become_numbers_outside_of_names_and_texts() {
        assert_eq!(dollars("INSERT INTO \"a?\" VALUES(?, '?''?', ?)"), "INSERT INTO \"a?\" VALUES($1, '?''?', $2)");
        assert_eq!(dollars("SELECT ?1 || ?1"), "SELECT $1 || $1");
    }

    #[test]
    fn a_broken_message_is_an_error_and_not_a_crash() {
        assert!(Parts(&[0]).short().is_err() && Parts(&[1, 2, 3]).long().is_err() && Parts(b"abc").text().is_err());
        assert_eq!(trouble(b"SERROR\0C28P01\0Mno\0\0"), "The server refuses this user or password.");
        assert_eq!(trouble(b"C42"), "PostgreSQL says: .");
    }

    #[test]
    fn a_server_elsewhere_is_never_reached_in_the_clear() {
        let place = Place::read(&json!({"host": "db.example.com", "database": "d", "user": "u", "schema": "s"})).unwrap();
        assert!(Wire::to(&place, None).is_err_and(|e| e.contains("encrypted")));
        assert!(Place::read(&json!({"host": "h", "database": "d", "user": "u", "schema": "a\"b"})).is_err());
    }
}

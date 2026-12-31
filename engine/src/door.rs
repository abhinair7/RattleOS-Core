//! One address for every model. Other programs on this computer ask here the way they would ask OpenAI, Anthropic or Ollama. The desktop
//! says for each call whether it may go and where to. This passes it on, measures it, and tells the desktop what it took.
//!
//! What is said goes through, and is neither kept nor told. The bytes stay as they came, except for the name of the model and one
//! setting that makes a stream end with its token counts. A program that didn't ask for that count doesn't see it.
//!
//! Each line on standard output is an event, and each line on standard input answers one:
//!   {"port": 4199}
//!   {"id": 7, "asks": {"key": "SHA-256 of the key", "path": "v1/chat/completions", "model": "qwen3.5:4b", "size": 912, "most": 400}}
//!   {"id": 7, "to": {"url": "http://127.0.0.1:11434", "model": "qwen3.5:4b", "key": "", "seconds": 900}}
//!      or {"id": 7, "says": {…}}, or {"id": 7, "no": [403, "Why"]}
//!   {"id": 7, "did": {"state": "done", "status": 200, "first": 312, "total": 2210, "load": 0, "read": 812, "cached": 0, "wrote": 96, "counted": true}}
//!   {"id": 7, "gone": true}     the program hung up before there was an answer
//!   {"id": 7, "stop": true}     from the desktop: this call isn't allowed any more, so end it now

use crate::serve::{self, Asked, Place, hash, head};
use crate::web;
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{Shutdown, TcpListener, TcpStream};
use std::ops::Range;
use std::process::Child;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender, SyncSender, channel, sync_channel};
use std::sync::{Arc, LazyLock, Mutex};
use std::time::{Duration, Instant};

const MOST: u64 = 64 << 20;
const AT_ONCE: usize = 64;
const LOOK: Duration = Duration::from_millis(200); // How often it looks whether the program is still there.
const WAYS: [&str; 8] = ["v1/chat/completions", "v1/completions", "v1/responses", "v1/embeddings", "v1/messages", "api/chat", "api/generate", "api/embed"];

type Wrong = (u16, String);
static WAITING: LazyLock<Mutex<HashMap<u64, Sender<Value>>>> = LazyLock::new(Default::default);
static CUT: LazyLock<Mutex<HashSet<u64>>> = LazyLock::new(Default::default);
static NUMBER: AtomicU64 = AtomicU64::new(1);

fn tell(event: Value) { let mut out = std::io::stdout().lock(); let _ = writeln!(out, "{event}").and_then(|()| out.flush()); }

/// The program at the other end has hung up.
fn gone(line: &TcpStream) -> bool {
    if line.set_nonblocking(true).is_err() { return true }
    let said = line.peek(&mut [0]);
    line.set_nonblocking(false).is_err() || match said { Ok(n) => n == 0, Err(e) => e.kind() != std::io::ErrorKind::WouldBlock }
}

/// Where each value of the outermost object stands, so that one can be replaced while everything else stays byte for byte as it came.
/// Only for text that is known to be JSON.
fn places(text: &str) -> Vec<(String, Range<usize>)> {
    let b = text.as_bytes();
    let (mut out, mut i, mut deep, mut key, mut from) = (vec![], 0, 0, None::<String>, None::<usize>);
    while i < b.len() {
        match b[i] {
            b'"' => {
                let start = i;
                i += 1;
                while i < b.len() && b[i] != b'"' { i += if b[i] == b'\\' { 2 } else { 1 } }
                if deep == 1 && key.is_none() { key = text.get(start..=i).and_then(|t| serde_json::from_str(t).ok()) }
            }
            b'{' | b'[' => deep += 1,
            b':' if deep == 1 && from.is_none() => from = Some(i + 1),
            c @ (b'}' | b']' | b',') => {
                if deep == 1 && let (Some(k), Some(f)) = (key.take(), from.take()) { out.push((k, f..i)) }
                if c != b',' { deep -= 1 }
            }
            _ => {}
        }
        i += 1;
    }
    out
}

/// What a program asks for, once it can be understood in one way only. A server that takes the first of two equal names, or doesn't mind
/// capital letters, would otherwise use another model than the one that was decided about.
struct Asks { text: String, at: Vec<(String, Range<usize>)>, model: String, stream: bool, most: Option<u64> }

fn understood(path: &str, body: &[u8]) -> Result<Asks, Wrong> {
    let bad = |why: &str| (400, why.to_string());
    let text = std::str::from_utf8(body).map_err(|_| bad("The request isn't text."))?.to_string();
    let held: Value = serde_json::from_str(&text).map_err(|e| bad(&format!("The request isn't JSON: {e}")))?;
    let at = places(&text);
    let mut seen = HashSet::new();
    if held.as_object().is_none_or(|o| o.len() != at.len()) || !at.iter().all(|(k, _)| k.is_ascii() && seen.insert(k.to_ascii_lowercase())) { return Err(bad("A name stands in the request twice, or can't be read.")) }
    if ["model", "stream", "stream_options"].iter().any(|k| seen.contains(*k) && held.get(*k).is_none()) { return Err(bad("Write model, stream and stream_options in small letters.")) }
    if seen.contains("models") { return Err(bad("Name one model.")) } // Some servers would pick from such a list themselves.
    let model = held["model"].as_str().filter(|m| !m.is_empty() && m.len() <= 200).ok_or_else(|| bad("Name the model."))?.to_string();
    let stream = match &held["stream"] { Value::Bool(b) => *b, Value::Null => path.starts_with("api/") && path != "api/embed", _ => return Err(bad("stream is true or false.")) };
    let most = ["max_tokens", "max_completion_tokens", "max_output_tokens"].iter().find_map(|k| held[*k].as_u64()).or(held["options"]["num_predict"].as_u64());
    Ok(Asks { text, at, model, stream, most })
}

impl Asks {
    /// The same text with another model's name, and with the count asked for if that is missing. Says whether it was missing.
    fn text(&self, model: &str, count: bool) -> (String, bool) {
        let place = |k: &str| self.at.iter().find(|p| p.0 == k).map(|p| p.1.clone());
        let mut changes: Vec<(Range<usize>, String)> = vec![];
        if model != self.model && let Some(p) = place("model") { changes.push((p, json!(model).to_string())) }
        let mut hide = false;
        if count && self.stream {
            match place("stream_options") {
                Some(p) => {
                    let mut set: Value = serde_json::from_str(&self.text[p.clone()]).unwrap_or_default();
                    if set["include_usage"] != json!(true) { if !set.is_object() { set = json!({}) } set["include_usage"] = json!(true); hide = true; changes.push((p, set.to_string())) }
                }
                None => { hide = true; let open = self.text.find('{').unwrap_or(0) + 1; changes.push((open..open, "\"stream_options\":{\"include_usage\":true},".into())) }
            }
        }
        changes.sort_by_key(|c| std::cmp::Reverse(c.0.start));
        let mut out = self.text.clone();
        for (p, new) in changes { out.replace_range(p, &new) }
        (out, hide)
    }
}

/// What the answers say about themselves. Every maker has another form for it.
#[derive(Default, Debug)]
struct Count { first: Option<u64>, load: Option<u64>, read: Option<u64>, cached: Option<u64>, wrote: Option<u64>, pieces: u64, over: bool, cut: bool }

impl Count {
    fn see(&mut self, v: &Value, now: u64, streams: bool) {
        for u in [&v["usage"], &v["message"]["usage"], &v["response"]["usage"]] {
            let n = |k: &str| u[k].as_u64();
            self.cached = self.cached.max(u["prompt_tokens_details"]["cached_tokens"].as_u64()).max(u["input_tokens_details"]["cached_tokens"].as_u64()).max(n("cache_read_input_tokens"));
            // Anthropic counts what comes from a cache or goes into one beside the rest, and the others within it.
            self.read = self.read.max(n("prompt_tokens")).max(n("input_tokens").map(|i| i + n("cache_read_input_tokens").unwrap_or(0) + n("cache_creation_input_tokens").unwrap_or(0)));
            self.wrote = self.wrote.max(n("completion_tokens")).max(n("output_tokens"));
        }
        self.read = self.read.max(v["prompt_eval_count"].as_u64());
        self.wrote = self.wrote.max(v["eval_count"].as_u64());
        let ms = |k: &str| v[k].as_u64().map(|n| n / 1_000_000);
        self.load = self.load.max(ms("load_duration"));
        if !streams && let Some(reading) = ms("prompt_eval_duration") { self.first = Some(reading + self.load.unwrap_or(0)) }
        let full = |x: &Value| x.as_str().is_some_and(|s| !s.is_empty()) || x.as_array().is_some_and(|a| !a.is_empty());
        let (kind, choice) = (v["type"].as_str().unwrap_or(""), &v["choices"][0]);
        if streams && (kind == "content_block_delta" || kind.ends_with(".delta") || full(&v["response"]) || full(&v["thinking"]) || full(&choice["text"])
            || [&v["message"], &choice["delta"]].iter().any(|m| ["content", "thinking", "reasoning", "reasoning_content", "tool_calls", "refusal"].iter().any(|k| full(&m[*k])))) {
            self.pieces += 1;
            if self.first.is_none() { self.first = Some(now) }
        }
        self.over |= v["done"] == json!(true) || ["message_stop", "response.completed", "response.incomplete"].contains(&kind) || choice["finish_reason"].is_string();
        self.cut |= [&v["done_reason"], &choice["finish_reason"], &v["delta"]["stop_reason"], &v["stop_reason"]].iter().any(|r| **r == json!("length") || **r == json!("max_tokens")) || kind == "response.incomplete";
    }
}

enum Bit { Head(u16, String), Some(Vec<u8>), End(bool) }
enum Line { Near(TcpStream), Far(Child) }
/// Hanging up is what makes a model stop, so that happens whatever the reason.
impl Drop for Line { fn drop(&mut self) { match self { Line::Near(s) => { let _ = s.shutdown(Shutdown::Both); } Line::Far(c) => { let _ = c.kill(); let _ = c.wait(); } } } }

/// The first lines of an answer: its number, and what is said about the rest.
fn top(from: &mut impl BufRead) -> Option<(u16, HashMap<String, String>)> {
    loop {
        let mut line = String::new();
        from.by_ref().take(8192).read_line(&mut line).ok()?;
        let status: u16 = line.split_whitespace().nth(1)?.parse().ok()?;
        let (mut heads, mut size) = (HashMap::new(), 0);
        loop {
            let mut line = String::new();
            size += from.by_ref().take(16_384).read_line(&mut line).ok()?;
            if size > 65_536 || line.is_empty() { return None }
            match line.trim_end().split_once(':') { Some((k, v)) => { heads.insert(k.to_ascii_lowercase(), v.trim().to_string()); } None => break }
        }
        if status >= 200 { return Some((status, heads)) } // Before that comes only "go on".
    }
}

/// Hand on the bytes of an answer as they come. True if it came to its end.
fn drain(from: &mut impl BufRead, mut left: Option<u64>, to: &SyncSender<Bit>) -> bool {
    loop {
        if left == Some(0) { return true }
        let Ok(some) = from.fill_buf() else { return false };
        if some.is_empty() { return left.is_none() }
        let n = left.map_or(some.len(), |l| some.len().min(l as usize));
        if to.send(Bit::Some(some[..n].to_vec())).is_err() { return false }
        from.consume(n);
        left = left.map(|l| l - n as u64);
    }
}

fn listen(from: impl Read, near: bool, to: &SyncSender<Bit>) -> bool {
    let mut from = BufReader::with_capacity(65_536, from);
    let Some((status, heads)) = top(&mut from) else { return false };
    if to.send(Bit::Head(status, heads.get("content-type").cloned().unwrap_or_default())).is_err() { return false }
    // curl has already undone what follows.
    if !near || !heads.get("transfer-encoding").is_some_and(|t| t.eq_ignore_ascii_case("chunked")) { return drain(&mut from, if near { heads.get("content-length").and_then(|n| n.parse().ok()) } else { None }, to) }
    loop {
        let mut line = String::new();
        if from.by_ref().take(1024).read_line(&mut line).is_err() { return false }
        let Ok(n) = u64::from_str_radix(line.trim().split(';').next().unwrap_or(""), 16) else { return false };
        if n == 0 { return true }
        if !drain(&mut from, Some(n), to) || from.read_exact(&mut [0; 2]).is_err() { return false }
    }
}

/// Send a request on. What comes back arrives bit by bit, so that a program that hangs up is noticed while the model still thinks.
fn send(to: &Value, path: &str, more: &[(String, String)], body: &str) -> Result<(Line, Receiver<Bit>), Wrong> {
    let wrong = |why: String| (502, why);
    let (base, key) = (to["url"].as_str().unwrap_or("").trim_end_matches('/'), to["key"].as_str().unwrap_or(""));
    let path = if base.ends_with("/openai") { path.strip_prefix("v1/").unwrap_or(path) } else { path };  // Google writes it without.
    let url = format!("{}/{path}", if path.starts_with("v1/") { base.strip_suffix("/v1").unwrap_or(base) } else { base });
    let mut heads: Vec<(&str, String)> = more.iter().map(|(k, v)| (k.as_str(), v.clone())).collect();
    if !key.is_empty() { if path == "v1/messages" { heads.push(("x-api-key", key.into())) } heads.push(("Authorization", format!("Bearer {key}"))) }
    let (give, take) = sync_channel(64);
    if url.starts_with("http://") {
        if !web::here(&url) { return Err(wrong("An address on another computer has to start with https://.".into())) }
        let rest = &url[7..];
        let (place, path) = rest.split_once('/').map_or((rest, String::new()), |(p, r)| (p, r.to_string()));
        let near = if place.contains(':') { place.to_string() } else { format!("{place}:80") };
        let mut line = TcpStream::connect(&near).map_err(|_| wrong(format!("Nothing answers at {place}. Is the model's program running?")))?;
        let _ = line.set_nodelay(true);
        let mut start = format!("POST /{path} HTTP/1.1\r\nHost: {place}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n", body.len());
        for (k, v) in &heads { if v.contains(['\r', '\n']) { return Err(wrong("A header can't hold a line break.".into())) } start += &format!("{k}: {v}\r\n") }
        line.write_all((start + "\r\n").as_bytes()).and_then(|()| line.write_all(body.as_bytes())).map_err(|e| wrong(e.to_string()))?;
        let own = line.try_clone().map_err(|e| wrong(e.to_string()))?;
        std::thread::spawn(move || { let good = listen(own, true, &give); let _ = give.send(Bit::End(good)); });
        return Ok((Line::Near(line), take));
    }
    let mut child = web::start(&url, &heads, body, to["seconds"].as_u64().unwrap_or(900)).map_err(wrong)?;
    let own = child.stdout.take().expect("piped");
    std::thread::spawn(move || { let good = listen(own, false, &give); let _ = give.send(Bit::End(good)); });
    Ok((Line::Far(child), take))
}

/// One message of a stream, as the program that asked sees it. `None` while there is only a part of it.
fn message(held: &mut Vec<u8>, events: bool) -> Option<(Vec<u8>, String)> {
    let mut at = 0;
    let mut said = String::new();
    loop {
        let end = held[at..].iter().position(|b| *b == b'\n')? + at + 1;
        let line = String::from_utf8_lossy(&held[at..end]);
        let line = line.trim_end_matches(['\r', '\n']);
        at = end;
        if !events { said = line.into(); break }
        if line.is_empty() { break }
        if let Some(d) = line.strip_prefix("data:") { if !said.is_empty() { said.push('\n') } said += d.strip_prefix(' ').unwrap_or(d) }
    }
    Some((held.drain(..at).collect(), said))
}

/// Pass one answer on. Returns what it took, and how it ended.
fn relay(id: u64, line: &mut TcpStream, asked: &Asked, path: &str, asks: &Asks, to: &Value) -> Result<Value, Wrong> {
    let cut = || CUT.lock().is_ok_and(|c| c.contains(&id));
    let begin = Instant::now();
    let now = || begin.elapsed().as_millis() as u64;
    let end = Duration::from_secs(to["seconds"].as_u64().unwrap_or(900));
    let model = to["model"].as_str().unwrap_or(&asks.model);
    let counts = asks.stream && ["v1/chat/completions", "v1/completions"].contains(&path);
    let (mut count, mut state, mut status) = (Count::default(), "failed", 0);
    for ask in [counts, false] {
        let (body, hide) = asks.text(model, ask);
        let (_open, bits) = send(to, path, &asked.more, &body)?;
        let (mut kind, mut held, mut streams, mut sent) = (String::new(), Vec::new(), false, false);
        let whole = loop {
            let bit = bits.recv_timeout(LOOK);
            if cut() {
                state = "stopped";
                if !sent { let _ = line.write_all(refusal(503, "Rattle OS stopped this call, because what AI may do has changed.", path, asked.origin.as_ref()).as_bytes()); }
                break false;
            }
            match bit {
                Err(RecvTimeoutError::Timeout) => {
                    if gone(line) { state = "stopped"; break false }
                    if begin.elapsed() > end { if !sent { return Err((504, "The model took too long.".into())) } break false }
                }
                Err(RecvTimeoutError::Disconnected) => break false,
                Ok(Bit::Head(n, k)) => { status = n; streams = n == 200 && (k.starts_with("text/event-stream") || k.starts_with("application/x-ndjson")); kind = k.chars().filter(|c| !c.is_control()).collect(); }
                Ok(Bit::End(good)) => break good,
                Ok(Bit::Some(more)) => {
                    held.extend(more);
                    if held.len() as u64 > MOST { return Err((502, "The answer is too long.".into())) }
                    if !streams { continue }
                    let mut out = vec![];
                    while let Some((raw, said)) = message(&mut held, kind.starts_with("text/")) {
                        if said == "[DONE]" { count.over = true }
                        let v: Value = serde_json::from_str(&said).unwrap_or_default();
                        count.see(&v, now(), true);
                        if !(hide && v["usage"].is_object() && v["choices"].as_array().is_some_and(Vec::is_empty)) { out.extend(raw) }
                    }
                    if out.is_empty() { continue }
                    let mut packet = if sent { vec![] } else { (head(200, &kind, asked.origin.as_ref()) + "Transfer-Encoding: chunked\r\n\r\n").into_bytes() };
                    packet.extend(format!("{:x}\r\n", out.len()).as_bytes());
                    packet.extend(out);
                    packet.extend(b"\r\n");
                    sent = true;
                    if line.write_all(&packet).is_err() { state = "stopped"; break false }
                }
            }
        };
        if state == "stopped" { break }
        if streams {
            if !sent { let _ = line.write_all((head(200, &kind, asked.origin.as_ref()) + "Transfer-Encoding: chunked\r\n\r\n").as_bytes()); }
            // A stream that broke off isn't closed properly, so that the program notices it too.
            if whole && count.over { state = if count.cut { "cut" } else { "done" }; let _ = line.write_all(b"0\r\n\r\n"); }
            break;
        }
        if !whole || status == 0 { return Err((502, "The model broke off its answer.".into())) }
        let said = String::from_utf8_lossy(&held);
        if ask && hide && (status == 400 || status == 422) && ["stream_options", "include_usage"].iter().any(|w| said.contains(w)) { continue } // An older server that doesn't know the setting.
        if status == 200 { count.see(&serde_json::from_str(&said).unwrap_or_default(), now(), false); state = if count.cut { "cut" } else { "done" } }
        let _ = line.write_all(format!("{}Content-Length: {}\r\n\r\n", head(status, if kind.is_empty() { "application/json" } else { &kind }, asked.origin.as_ref()), held.len()).as_bytes()).and_then(|()| line.write_all(&held));
        break;
    }
    // Without the maker's own count of what was written, each message of the stream counts as one token, which is how they are sent.
    let counted = count.over && count.wrote.is_some() || !asks.stream && count.read.is_some();
    if !counted && count.pieces > 0 { count.wrote = count.wrote.max(Some(count.pieces)) }
    Ok(json!({"state": state, "status": status, "first": count.first, "total": now(), "load": count.load, "read": count.read, "cached": count.cached, "wrote": count.wrote, "counted": counted}))
}

/// What a session of Claude Code tells about each of its calls, in OpenTelemetry's form. Only times, counts and the cost are taken from it.
fn heard(body: &[u8]) -> Vec<Value> {
    let v: Value = serde_json::from_slice(body).unwrap_or_default();
    let list = |v: &Value| v.as_array().cloned().unwrap_or_default();
    let mut out = vec![];
    for r in list(&v["resourceLogs"]).iter().flat_map(|r| list(&r["scopeLogs"])).flat_map(|s| list(&s["logRecords"])) {
        let of: HashMap<String, Value> = list(&r["attributes"]).into_iter().filter_map(|a| Some((a["key"].as_str()?.to_string(), a["value"].as_object()?.values().next()?.clone()))).collect();
        let text = |k: &str| of.get(k).and_then(Value::as_str).map(|s| s.chars().take(120).collect::<String>());
        let number = |k: &str| of.get(k).and_then(|v| v.as_f64().or_else(|| v.as_str()?.parse().ok())).filter(|n| n.is_finite() && *n >= 0.0);
        let whole = |k: &str| number(k).map(|n| n as u64);
        let name = text("event.name").unwrap_or_default();
        let failed = name.ends_with("api_error");
        if !failed && !name.ends_with("api_request") || out.len() >= 5000 { continue }
        let parts = ["input_tokens", "cache_read_tokens", "cache_creation_tokens"].map(whole);
        let time = r["timeUnixNano"].as_u64().or_else(|| r["timeUnixNano"].as_str()?.parse().ok()).map(|n| n / 1_000_000);
        out.push(json!({"at": time, "model": text("model"), "run": text("session.id"), "total": whole("duration_ms"), "first": whole("ttft_ms"), "read": parts.iter().any(Option::is_some).then(|| parts.iter().map(|p| p.unwrap_or(0)).sum::<u64>()),
            "cached": parts[1], "wrote": whole("output_tokens"), "cost": whole("cost_usd_micros").or(number("cost_usd").map(|c| (c * 1e6).round() as u64)), "state": if failed || text("request_status").as_deref() == Some("failed") { "failed" } else if text("request_status").is_some() { "stopped" } else { "done" }}));
    }
    out
}

/// Ask the desktop, and wait for its word as long as the program does.
fn decided(id: u64, asks: Value, line: &TcpStream) -> Option<Value> {
    let (give, take) = channel();
    WAITING.lock().ok()?.insert(id, give);
    tell(json!({"id": id, "asks": asks}));
    let said = loop { match take.recv_timeout(LOOK) { Ok(v) => break Some(v), Err(RecvTimeoutError::Disconnected) => break None, Err(RecvTimeoutError::Timeout) => if gone(line) { tell(json!({"id": id, "gone": true})); break None } } };
    WAITING.lock().ok()?.remove(&id);
    said
}

/// Why not, as the program at the other end reads it: Ollama's take a plain sentence, all others an object.
fn refusal(status: u16, why: &str, path: &str, origin: Option<&String>) -> String {
    let body = if path.starts_with("api/") { json!({"error": why}) } else { json!({"error": {"message": why, "type": "rattleos", "code": status}}) }.to_string();
    format!("{}Content-Length: {}\r\n\r\n{body}", head(status, "application/json", origin), body.len())
}

fn one(line: &mut TcpStream, many: usize) {
    let _ = line.set_nodelay(true);
    let _ = line.set_read_timeout(Some(Duration::from_secs(15)));
    let _ = line.set_write_timeout(Some(Duration::from_secs(30)));
    let (mut origin, mut path) = (None, String::new());
    let said = if many >= AT_ONCE { Err((429, "Too many programs ask at once.".to_string())) } else {
        serve::read(line, MOST).and_then(|asked| {
            let Some(asked) = asked else { return Ok(None) };
            origin.clone_from(&asked.origin);
            path = asked.path.join("/");
            if asked.origin.as_ref().is_some_and(|o| !serve::local(o)) { return Err((403, "Only a page on this computer may use this address.".into())) }
            if asked.method == "OPTIONS" { return Ok(Some(Value::Null)) }
            let id = NUMBER.fetch_add(1, Ordering::Relaxed);
            let mut asks = json!({"key": hash(&asked.key), "path": path, "size": asked.body.len()});
            let model = match (asked.method.as_str(), path.as_str()) {
                ("GET", "v1/models" | "api/tags") => None,
                ("POST", "v1/logs") => { asks["calls"] = json!(heard(&asked.body)); None }
                ("POST", p) if WAYS.contains(&p) => Some(understood(p, &asked.body)?),
                _ => return Err((404, format!("This address has no {} {path}. It takes {} and v1/models.", asked.method, WAYS.join(", ")))),
            };
            if let Some(m) = &model { (asks["model"], asks["most"]) = (json!(m.model), json!(m.most)) }
            let Some(word) = decided(id, asks, line) else { return Ok(None) };
            if let Some(no) = word["no"].as_array() { return Err((no[0].as_u64().unwrap_or(403) as u16, no[1].as_str().unwrap_or("Not allowed.").into())) }
            let Some(model) = model else { return Ok(Some(word["says"].clone())) };
            let said = relay(id, line, &asked, &path, &model, &word["to"]);
            if let Ok(mut c) = CUT.lock() { c.remove(&id); }
            tell(json!({"id": id, "did": match &said { Ok(did) => did.clone(), Err((n, _)) => json!({"state": "failed", "status": n, "total": 0, "counted": false}) }}));
            said.map(|_| None)
        })
    };
    let (status, body) = match said {
        Ok(None) => return,
        Ok(Some(Value::Null)) => (204, String::new()),
        Ok(Some(v)) => (200, v.to_string()),
        Err((status, why)) => { let _ = line.write_all(refusal(status, &why, &path, origin.as_ref()).as_bytes()); return }
    };
    let _ = line.write_all(format!("{}Content-Length: {}\r\n\r\n{body}", head(status, "application/json", origin.as_ref()), body.len()).as_bytes());
}

/// Why this port can't be opened, in words for the person who has to do something about it.
pub fn taken(port: u16, e: &std::io::Error) -> String {
    if e.kind() == std::io::ErrorKind::AddrInUse { format!("Another program on this computer already uses port {port}. Close it, then try again.") } else { format!("Port {port} can't be used: {e}") }
}

pub fn run(port: u16) -> Result<Value, String> {
    let door = TcpListener::bind(("127.0.0.1", port)).map_err(|e| taken(port, &e))?;
    tell(json!({"port": door.local_addr().map_err(|e| e.to_string())?.port()}));
    // Whoever started this holds the other end. When they are gone, so is the door.
    std::thread::spawn(|| {
        for said in std::io::stdin().lines().map_while(Result::ok).filter_map(|l| serde_json::from_str::<Value>(&l).ok()) {
            let Some(id) = said["id"].as_u64() else { continue };
            if said["stop"] == json!(true) { if let Ok(mut c) = CUT.lock() { c.insert(id); } }
            else if let Ok(held) = WAITING.lock() && let Some(to) = held.get(&id) { let _ = to.send(said); }
        }
        std::process::exit(0);
    });
    let busy = Arc::new(AtomicUsize::new(0));
    for line in door.incoming() {
        let Ok(mut line) = line else { continue };
        let place = Place(busy.clone());
        std::thread::spawn(move || { let many = place.0.fetch_add(1, Ordering::SeqCst); one(&mut line, many) });
    }
    Ok(Value::Null)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn asks(text: &str) -> Result<Asks, Wrong> { understood("v1/chat/completions", text.as_bytes()) }
    fn count(all: &[Value], streams: bool) -> Count { let mut c = Count::default(); for (n, v) in all.iter().enumerate() { c.see(v, 100 + n as u64, streams) } c }

    #[test]
    fn a_request_that_two_readers_could_read_in_two_ways_is_refused() {
        for (text, why) in [
            (r#"{"model":"a","model":"b"}"#, "twice"), (r#"{"model":"a","MODEL":"b"}"#, "twice"), (r#"{"model":"a","mod\u0065l":"b"}"#, "twice"), (r#"{"Model":"b"}"#, "small letters"),
            (r#"{"model":"a","Stream":true}"#, "small letters"), (r#"{"model":"a","models":["b"]}"#, "one model"), (r#"{"model":"a","mödel":"b"}"#, "read"), (r#"{"model":""}"#, "Name the model"), (r#"{"model":7}"#, "Name the model"),
            (r#"{"model":"a","stream":"yes"}"#, "true or false"), (r#"["model"]"#, "read"), (r#"{"model":"a""#, "JSON"),
        ] {
            let said = asks(text).err().unwrap_or_else(|| panic!("{text} went through"));
            assert!(said.0 == 400 && said.1.contains(why), "{text}: {}", said.1);
        }
    }

    #[test]
    fn only_the_name_of_the_model_changes_in_a_request() {
        // Braces, commas and quotes in what is said, and a model that is only spoken of, stay as they are. So do the odd spaces.
        let text = "{ \"messages\" : [{\"content\":\"{\\\"model\\\": \\\"x\\\"}, \\\\\"}],\n\"tools\":{\"model\":\"y\"}, \"model\"  : \"small\" ,\"temperature\":1e-1}";
        let a = asks(text).unwrap();
        assert_eq!(a.model, "small");
        assert_eq!(a.text("small", false), (text.into(), false));
        assert_eq!(a.text("a \"big\" one", true).0, text.replace(" \"small\" ", "\"a \\\"big\\\" one\""));
        // A stream is asked to end with its count, and whether the program asked for that itself is known.
        let a = asks(r#"{"stream":true,"model":"m","stream_options":{"other":1}}"#).unwrap();
        let (new, hide) = a.text("m", true);
        assert_eq!((serde_json::from_str::<Value>(&new).unwrap()["stream_options"].clone(), hide), (json!({"other": 1, "include_usage": true}), true));
        assert_eq!(asks(r#"{"model":"m","stream":true}"#).unwrap().text("m", true), (r#"{"stream_options":{"include_usage":true},"model":"m","stream":true}"#.into(), true));
        let same = r#"{"model":"m","stream":true,"stream_options":{"include_usage":true}}"#;
        assert_eq!(asks(same).unwrap().text("m", true), (same.into(), false));
        assert_eq!(understood("api/chat", br#"{"model":"m","options":{"num_predict":9}}"#).map(|a| (a.stream, a.most)).unwrap(), (true, Some(9))); // Ollama streams unless it is told not to.
    }

    #[test]
    fn each_makers_form_is_counted() {
        let c = count(&[json!({"choices": [{"message": {"content": "hi"}, "finish_reason": "length"}], "usage": {"prompt_tokens": 90, "completion_tokens": 7, "prompt_tokens_details": {"cached_tokens": 60}}})], false);
        assert_eq!((c.read, c.cached, c.wrote, c.cut, c.pieces), (Some(90), Some(60), Some(7), true, 0));
        // Anthropic counts the cache beside the rest, and what was written so far with each message.
        let c = count(&[json!({"type": "message_start", "message": {"usage": {"input_tokens": 20, "cache_read_input_tokens": 60, "cache_creation_input_tokens": 10, "output_tokens": 1}}}), json!({"type": "content_block_start"}),
            json!({"type": "content_block_delta", "delta": {"text": "hi"}}), json!({"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 7}}), json!({"type": "message_stop"})], true);
        assert_eq!((c.read, c.cached, c.wrote, c.first, c.over, c.cut), (Some(90), Some(60), Some(7), Some(102), true, false));
        let c = count(&[json!({"message": {"content": "", "thinking": "hm"}, "done": false}), json!({"message": {"content": ""}, "done": true, "done_reason": "stop", "prompt_eval_count": 90, "eval_count": 7, "load_duration": 2_500_000_000_u64})], true);
        assert_eq!((c.read, c.wrote, c.first, c.load, c.over), (Some(90), Some(7), Some(100), Some(2500), true));
        let c = count(&[json!({"type": "response.output_text.delta", "delta": "hi"}), json!({"type": "response.incomplete", "response": {"usage": {"input_tokens": 90, "output_tokens": 7, "input_tokens_details": {"cached_tokens": 60}}}})], true);
        assert_eq!((c.read, c.cached, c.wrote, c.over, c.cut), (Some(90), Some(60), Some(7), true, true));
        // Not streamed, the time to the first word is what Ollama says that it read for.
        assert_eq!(count(&[json!({"done": true, "load_duration": 1_000_000_000_u64, "prompt_eval_duration": 250_000_000})], false).first, Some(1250));
    }

    #[test]
    fn a_message_is_handed_on_once_it_is_whole() {
        let mut held = b"event: x\ndata: {\"a\":\ndata: 1}\r\n\ndata: [DO".to_vec();
        assert_eq!(message(&mut held, true).map(|m| m.1), Some("{\"a\":\n1}".into()));
        assert_eq!((message(&mut held, true).is_none(), held.as_slice()), (true, b"data: [DO".as_slice()));
        let mut held = b"{\"done\":false}\n{\"do".to_vec();
        assert_eq!(message(&mut held, false).map(|m| (m.0.len(), m.1)), Some((15, "{\"done\":false}".into())));
        assert!(message(&mut held, false).is_none());
    }

    #[test]
    fn a_session_tells_times_counts_and_cost_and_nothing_else_is_taken() {
        let row = |name: &str, more: &[(&str, Value)]| { let mut a = vec![json!({"key": "event.name", "value": {"stringValue": name}})]; a.extend(more.iter().map(|(k, v)| json!({"key": k, "value": v}))); json!({"timeUnixNano": "1766534400000000000", "body": {"stringValue": "a secret"}, "attributes": a}) };
        let n = |v: u64| json!({"intValue": v.to_string()});
        let said = heard(json!({"resourceLogs": [{"scopeLogs": [{"logRecords": [
            row("user_prompt", &[("prompt", json!({"stringValue": "a secret"}))]),
            row("api_request", &[("model", json!({"stringValue": "claude-x"})), ("duration_ms", n(2100)), ("ttft_ms", n(300)), ("input_tokens", n(20)), ("cache_read_tokens", n(60)), ("cache_creation_tokens", n(10)), ("output_tokens", n(7)), ("cost_usd", json!({"doubleValue": 0.0125})), ("prompt", json!({"stringValue": "a secret"}))]),
            row("api_error", &[("model", json!({"stringValue": "claude-x"})), ("duration_ms", json!({"stringValue": "40"}))]),
        ]}]}]}).to_string().as_bytes());
        assert_eq!(said, vec![json!({"at": 1_766_534_400_000_u64, "model": "claude-x", "run": null, "total": 2100, "first": 300, "read": 90, "cached": 60, "wrote": 7, "cost": 12500, "state": "done"}),
            json!({"at": 1_766_534_400_000_u64, "model": "claude-x", "run": null, "total": 40, "first": null, "read": null, "cached": null, "wrote": null, "cost": null, "state": "failed"})]);
        for wrong in ["", "[]", "{\"resourceLogs\":7}", "{\"resourceLogs\":[{\"scopeLogs\":[{\"logRecords\":[{\"attributes\":[{\"value\":{}}]}]}]}]}"] { assert!(heard(wrong.as_bytes()).is_empty()) }
    }
}

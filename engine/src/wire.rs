//! Reads building and factory equipment over the network, and can't do anything else with it.
//!
//! BACnet/IP, Modbus TCP and MQTT all know commands that open a valve or stop a fan. This file has none of them: the numbers of the
//! services that write don't occur here, and a test looks at every kind of request that can be built. So whoever controls Rattle OS, a
//! model included, can't move equipment through it. What a device answers is untrusted. Every length is checked, and an answer that doesn't
//! fit its question is an error and never a value.
//!
//! Only addresses inside a company's own network are asked. Nothing is stored.
//!
//!   {"do": "read", "kind": "modbus", "host": "10.0.0.5", "points": [{"id": "1", "unit": 1, "table": "holding", "at": 100, "form": "u16", "times": 0.1}]}
//!   {"do": "read", "kind": "bacnet", "host": "10.0.0.6", "points": [{"id": "2", "object": "analog-input,3"}]}
//!   {"do": "read", "kind": "mqtt", "host": "10.0.0.7", "points": [{"id": "3", "topic": "plant/chiller/kw", "part": "value"}], "seconds": 3}
//!   {"do": "find", "kind": "bacnet", "host": "10.0.0.255", "seconds": 2}        which devices answer
//!   {"do": "list", "kind": "bacnet", "host": "10.0.0.6", "device": 1201}        what one device can tell

use serde_json::{Map, Value, json};
use std::collections::BTreeMap;
use std::io::{Read, Write};
use std::net::{IpAddr, Ipv4Addr, SocketAddr, TcpStream, UdpSocket};
use std::time::{Duration, Instant};

const WAIT: Duration = Duration::from_millis(1500);
const MOST: usize = 2000; // Points in one request.

/// An address in a company's own network. A name would have to be looked up elsewhere, so there are none.
fn address(host: &str, port: u16) -> Result<SocketAddr, String> {
    let ip: Ipv4Addr = host.trim().parse().map_err(|_| "Enter the address of the device in numbers, such as 10.0.0.5.".to_string())?;
    let shared = ip.octets()[0] == 100 && (64..128).contains(&ip.octets()[1]);
    if !(ip.is_private() || ip.is_loopback() || ip.is_link_local() || shared) { return Err("Only devices in your own network can be read. That address is outside it.".into()) }
    Ok(SocketAddr::new(IpAddr::V4(ip), port))
}

fn round(v: f64) -> Value {
    if !v.is_finite() { return Value::Null }
    json!((v * 1e6).round() / 1e6)
}

/* Modbus TCP: the tables are read with functions 1 to 4. */

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Table { Coil = 1, Switch = 2, Holding = 3, Input = 4 }

struct Register { id: String, unit: u8, table: Table, at: u16, form: &'static str, words: u16, times: f64, plus: f64, swap: bool }

fn register(p: &Value) -> Result<Register, String> {
    let table = match p["table"].as_str() { Some("coil") => Table::Coil, Some("switch") => Table::Switch, Some("holding") => Table::Holding, Some("input") => Table::Input, _ => return Err("The table is coil, switch, holding or input.".into()) };
    let form = match (table, p["form"].as_str().unwrap_or("u16")) { (Table::Coil | Table::Switch, _) => "bit", (_, "u16") => "u16", (_, "i16") => "i16", (_, "u32") => "u32", (_, "i32") => "i32", (_, "f32") => "f32", _ => return Err("The form is u16, i16, u32, i32 or f32.".into()) };
    let words = if form.ends_with("32") { 2 } else { 1 };
    let at = p["at"].as_u64().filter(|a| a + words as u64 <= 65_536).ok_or("The register is a number from 0 to 65535.")? as u16;
    Ok(Register { id: p["id"].as_str().ok_or("Every point needs an id.")?.into(), unit: p["unit"].as_u64().filter(|u| *u <= 255).unwrap_or(1) as u8, table, at, form, words, times: p["times"].as_f64().unwrap_or(1.0), plus: p["plus"].as_f64().unwrap_or(0.0), swap: p["swap"] == true })
}

fn modbus_ask(number: u16, unit: u8, table: Table, at: u16, count: u16) -> [u8; 12] {
    let ([a, b], [c, d], [e, f]) = (number.to_be_bytes(), at.to_be_bytes(), count.to_be_bytes());
    [a, b, 0, 0, 0, 6, unit, table as u8, c, d, e, f]
}

/// The bytes of the registers, once the answer is known to belong to the question.
fn modbus_answer(head: &[u8; 7], body: &[u8], number: u16, unit: u8, table: Table, count: u16) -> Result<Vec<u8>, String> {
    if head[..2] != number.to_be_bytes() || head[2..4] != [0, 0] || head[6] != unit { return Err("The device answered something that nobody asked.".into()) }
    match body {
        [f, code] if *f == table as u8 | 0x80 => Err(match code { 1 => "The device doesn't know this table.".into(), 2 => "The device has no such register.".into(), 3 => "The device refuses this many registers.".into(), 4 => "The device failed while reading.".into(), 6 => "The device is busy.".into(), 10 | 11 => "The device behind the gateway doesn't answer.".into(), c => format!("The device refused with code {c}.") }),
        [f, n, data @ ..] if *f == table as u8 && *n as usize == data.len() && data.len() == if table <= Table::Switch { count.div_ceil(8) as usize } else { count as usize * 2 } => Ok(data.to_vec()),
        _ => Err("The device's answer can't be read.".into()),
    }
}

fn modbus_value(r: &Register, data: &[u8], first: u16) -> f64 {
    let k = (r.at - first) as usize;
    let raw = if r.form == "bit" { (data[k / 8] >> (k % 8) & 1) as f64 } else {
        let word = |i: usize| u16::from_be_bytes([data[2 * (k + i)], data[2 * (k + i) + 1]]) as u32;
        let long = || if r.swap { word(1) << 16 | word(0) } else { word(0) << 16 | word(1) };
        match r.form { "u16" => word(0) as f64, "i16" => word(0) as u16 as i16 as f64, "u32" => long() as f64, "i32" => long() as i32 as f64, _ => f32::from_bits(long()) as f64 }
    };
    raw * r.times + r.plus
}

/// Neighbours are read together, since most devices answer about twenty questions a second.
fn runs(points: &mut [Register]) -> Vec<(usize, usize, u16)> {
    points.sort_by_key(|p| (p.unit, p.table, p.at));
    let (mut out, mut from): (Vec<(usize, usize, u16)>, usize) = (vec![], 0);
    for i in 0..points.len() {
        let end = points[from..=i].iter().map(|p| p.at as u32 + p.words as u32).max().unwrap_or(0);
        let next = points.get(i + 1);
        let most = if points[i].table <= Table::Switch { 2000 } else { 125 };
        let on = next.is_some_and(|n| n.unit == points[i].unit && n.table == points[i].table && n.at as u32 <= end + 8 && (n.at as u32 + n.words as u32).max(end) - points[from].at as u32 <= most);
        if !on { out.push((from, i + 1, (end - points[from].at as u32) as u16)); from = i + 1 }
    }
    out
}

fn modbus(host: &str, port: u16, points: &[Value]) -> Result<Map<String, Value>, String> {
    let mut all = points.iter().map(register).collect::<Result<Vec<_>, _>>()?;
    let mut line = TcpStream::connect_timeout(&address(host, port)?, WAIT).map_err(|_| format!("Nothing answers at {host}."))?;
    line.set_read_timeout(Some(WAIT)).and(line.set_write_timeout(Some(WAIT))).map_err(|e| e.to_string())?;
    let (mut out, mut number) = (Map::new(), 0u16);
    let mut ask = |unit, table, at, count| -> Result<Vec<u8>, (bool, String)> {
        number = number.wrapping_add(1);
        let gone = |_| (true, "The device stopped answering.".to_string());
        line.write_all(&modbus_ask(number, unit, table, at, count)).map_err(gone)?;
        let mut head = [0; 7];
        line.read_exact(&mut head).map_err(gone)?;
        let long = u16::from_be_bytes([head[4], head[5]]) as usize;
        if !(2..=254).contains(&long) { return Err((true, "The device's answer can't be read.".into())) }
        let mut body = vec![0; long - 1];
        line.read_exact(&mut body).map_err(gone)?;
        modbus_answer(&head, &body, number, unit, table, count).map_err(|e| (false, e))
    };
    for (from, to, count) in runs(&mut all) {
        let (first, group) = (all[from].at, &all[from..to]);
        match ask(all[from].unit, all[from].table, first, count) {
            Ok(data) => for r in group { out.insert(r.id.clone(), json!({"value": round(modbus_value(r, &data, first))})); },
            Err((true, e)) => return Err(e),
            // One register that doesn't exist spoils the whole question, so each is asked alone then.
            Err((false, e)) if group.len() == 1 => { out.insert(group[0].id.clone(), json!({"error": e})); }
            Err((false, _)) => for r in group {
                match ask(r.unit, r.table, r.at, r.words) { Ok(data) => { out.insert(r.id.clone(), json!({"value": round(modbus_value(r, &data, r.at))})); } Err((true, e)) => return Err(e), Err((false, e)) => { out.insert(r.id.clone(), json!({"error": e})); } }
            },
        }
    }
    Ok(out)
}

/* BACnet/IP: Who-Is, ReadProperty and ReadPropertyMultiple, after ASHRAE 135. */

const KINDS: [(&str, u32); 12] = [("analog-input", 0), ("analog-output", 1), ("analog-value", 2), ("binary-input", 3), ("binary-output", 4), ("binary-value", 5), ("device", 8), ("multi-state-input", 13), ("multi-state-output", 14), ("multi-state-value", 19), ("loop", 12), ("trend-log", 20)];
const VALUE: u32 = 85;
const NAME: u32 = 77;
const UNITS: u32 = 117;
const FLAGS: u32 = 111;
const LIST: u32 = 76;
/// The units that buildings use most, by their number in the standard.
const MEASURES: [(u32, &str); 24] = [(62, "°C"), (64, "°F"), (63, "K"), (29, "%RH"), (98, "%"), (96, "ppm"), (53, "Pa"), (54, "kPa"), (55, "bar"), (56, "psi"), (58, "inH₂O"), (84, "ft³/min"), (87, "L/s"), (135, "m³/h"), (89, "gal/min"), (47, "W"), (48, "kW"), (19, "kWh"), (18, "Wh"), (3, "A"), (5, "V"), (27, "Hz"), (71, "h"), (95, "")];

fn object(word: &str) -> Result<u32, String> {
    let (kind, number) = word.split_once(',').ok_or("Name the object like analog-input,3.")?;
    let kind = KINDS.iter().find(|k| k.0 == kind.trim()).map(|k| k.1).ok_or("That kind of object can't be read.")?;
    let number: u32 = number.trim().parse().ok().filter(|n| *n < 1 << 22).ok_or("The number of the object is too large.")?;
    Ok(kind << 22 | number)
}
fn called(id: u32) -> Option<String> { KINDS.iter().find(|k| k.1 == id >> 22).map(|k| format!("{},{}", k.0, id & 0x3f_ffff)) }

fn wrap(function: u8, control: u8, apdu: &[u8]) -> Vec<u8> {
    let long = (6 + apdu.len()) as u16;
    [&[0x81, function][..], &long.to_be_bytes(), &[1, control], apdu].concat()
}
fn property(out: &mut Vec<u8>, tag: u8, number: u32) {
    if number < 256 { out.extend([tag << 4 | 9, number as u8]) } else { out.push(tag << 4 | 10); out.extend((number as u16).to_be_bytes()) }
}
fn who_is() -> Vec<u8> { wrap(0x0b, 0, &[0x10, 0x08]) }
fn read_one(number: u8, id: u32, what: u32, index: Option<u32>) -> Vec<u8> {
    let mut a = vec![0x00, 0x05, number, 12, 0x0c];
    a.extend(id.to_be_bytes());
    property(&mut a, 1, what);
    if let Some(i) = index { property(&mut a, 2, i) }
    wrap(0x0a, 4, &a)
}
fn read_many(number: u8, ids: &[u32], what: &[u32]) -> Vec<u8> {
    let mut a = vec![0x00, 0x05, number, 14];
    for id in ids {
        a.push(0x0c);
        a.extend(id.to_be_bytes());
        a.push(0x1e);
        for w in what { property(&mut a, 0, *w) }
        a.push(0x1f);
    }
    wrap(0x0a, 4, &a)
}

/// The part of a packet that an application wrote, without the envelope and the route it took.
fn unwrap(p: &[u8]) -> Option<&[u8]> {
    if p.len() < 6 || p[0] != 0x81 || u16::from_be_bytes([p[2], p[3]]) as usize != p.len() { return None }
    let n = match p[1] { 0x0a | 0x0b => &p[4..], 0x04 => p.get(10..)?, _ => return None };
    if *n.first()? != 1 { return None }
    let (control, mut at) = (*n.get(1)?, 2);
    if control & 0x80 != 0 { return None } // A message between routers.
    if control & 0x20 != 0 { at += 3 + *n.get(at + 2)? as usize }
    if control & 0x08 != 0 { at += 3 + *n.get(at + 2)? as usize }
    if control & 0x20 != 0 { at += 1 }
    n.get(at..)
}

/// One tag: its number, whether it belongs to the question's own list, and its bytes. An opening bracket has `None`.
struct Tag<'a> { number: u8, own: bool, opens: bool, closes: bool, data: &'a [u8] }
fn tag<'a>(b: &'a [u8], at: &mut usize) -> Option<Tag<'a>> {
    let first = *b.get(*at)?;
    *at += 1;
    let mut number = first >> 4;
    if number == 15 { number = *b.get(*at)?; *at += 1 }
    let own = first & 8 != 0;
    if own && first & 7 >= 6 { return Some(Tag { number, own, opens: first & 7 == 6, closes: first & 7 == 7, data: &[] }) }
    let mut long = (first & 7) as usize;
    if !own && number == 1 { return Some(Tag { number, own, opens: false, closes: false, data: if long == 1 { &[1] } else { &[0] } }) } // Yes or no needs no bytes of its own.
    if long == 5 {
        long = *b.get(*at)? as usize;
        *at += 1;
        if long == 254 { long = u16::from_be_bytes([*b.get(*at)?, *b.get(*at + 1)?]) as usize; *at += 2 } else if long == 255 { return None }
    }
    let data = b.get(*at..*at + long)?;
    *at += long;
    Some(Tag { number, own, opens: false, closes: false, data })
}
fn whole(b: &[u8]) -> Option<u64> { (1..=8).contains(&b.len()).then(|| b.iter().fold(0, |n, x| n << 8 | *x as u64)) }
fn plain(t: &Tag) -> Option<Value> {
    Some(match t.number {
        0 => Value::Null,
        1 => json!(t.data.first()? & 1),
        2 | 9 => json!(whole(t.data)?),
        3 => { let n = whole(t.data)?; let bits = 64 - t.data.len() * 8; json!((n as i64) << bits >> bits) }
        4 => round(f32::from_be_bytes(t.data.try_into().ok()?) as f64),
        5 => round(f64::from_be_bytes(t.data.try_into().ok()?)),
        7 => { let (set, text) = t.data.split_first()?; if *set != 0 { return Some(Value::Null) } json!(String::from_utf8_lossy(text).chars().filter(|c| !c.is_control()).take(120).collect::<String>()) }
        8 => { let (spare, bits) = t.data.split_first()?; if *spare > 7 { return None } json!((0..(bits.len() * 8).checked_sub(*spare as usize)?).map(|i| bits[i / 8] >> (7 - i % 8) & 1).collect::<Vec<_>>()) }
        12 => json!(whole(t.data).filter(|_| t.data.len() == 4)?),
        _ => return None,
    })
}
/// The values between an opening and a closing bracket.
fn inside(b: &[u8], at: &mut usize, bracket: u8) -> Option<Vec<Value>> {
    let mut out = vec![];
    loop { let t = tag(b, at)?; if t.closes { return (t.number == bracket).then_some(out) } if t.own || t.opens { return None } out.push(plain(&t)?) }
}

type Answers = BTreeMap<(u32, u32), Result<Vec<Value>, String>>;
fn refused(kind: u64, code: u64) -> String {
    match (kind, code) { (1, 31) => "The device has no such object.".into(), (2, 32) => "The object has no such value.".into(), (_, 27) => "The device doesn't let anybody read it.".into(), _ => format!("The device refused with error {kind}, {code}.") }
}
/// `None`: this packet isn't the answer to the question with this number.
fn bacnet_answer(apdu: &[u8], number: u8, service: u8, id: u32, what: u32) -> Option<Result<Answers, String>> {
    let odd = || Some(Err("The device's answer can't be read.".to_string()));
    match apdu {
        [k, n, s, rest @ ..] if k >> 4 == 3 && k & 8 == 0 && *n == number && *s == service => (|| {
            let (mut at, mut out) = (0, Answers::new());
            if service == 12 {
                let (o, p) = (tag(rest, &mut at)?, tag(rest, &mut at)?);
                if whole(o.data)? != id as u64 || whole(p.data)? != what as u64 { return None }
                let mut t = tag(rest, &mut at)?;
                if t.number == 2 && !t.opens { t = tag(rest, &mut at)? }
                if !t.opens || t.number != 3 { return None }
                out.insert((id, what), Ok(inside(rest, &mut at, 3)?));
                return Some(Ok(out));
            }
            while at < rest.len() {
                let o = tag(rest, &mut at)?;
                let object = whole(o.data).filter(|_| o.own && o.number == 0 && o.data.len() == 4)? as u32;
                if !tag(rest, &mut at)?.opens { return None }
                loop {
                    let p = tag(rest, &mut at)?;
                    if p.closes { break }
                    if !p.own || p.number != 2 { return None }
                    let prop = whole(p.data)? as u32;
                    let mut t = tag(rest, &mut at)?;
                    if t.number == 3 && !t.opens { t = tag(rest, &mut at)? }
                    if !t.opens { return None }
                    let bracket = t.number;
                    let values = inside(rest, &mut at, bracket)?;
                    out.insert((object, prop), if bracket == 4 { Ok(values) } else { Err(refused(values.first()?.as_u64()?, values.get(1)?.as_u64()?)) });
                }
            }
            Some(Ok(out))
        })().or_else(odd),
        [k, n, s, rest @ ..] if k >> 4 == 5 && *n == number && *s == service => (|| { let mut at = 0; let (a, b) = (tag(rest, &mut at)?, tag(rest, &mut at)?); Some(Err(refused(whole(a.data)?, whole(b.data)?))) })().or_else(odd),
        [k, n, why, ..] if k >> 4 == 6 && *n == number => Some(Err(if *why == 9 { "unknown service".into() } else { format!("The device rejected the question, reason {why}.") })),
        [k, n, why, ..] if k >> 4 == 7 && *n == number => Some(Err(if *why == 4 { "too long".into() } else { format!("The device gave up, reason {why}.") })),
        _ => None,
    }
}

struct Bacnet { line: UdpSocket, to: SocketAddr, number: u8, single: bool }
impl Bacnet {
    fn new(host: &str, port: u16) -> Result<Self, String> {
        let to = address(host, port)?;
        let line = UdpSocket::bind(("0.0.0.0", 0)).map_err(|e| e.to_string())?;
        Ok(Self { line, to, number: 0, single: false })
    }
    /// UDP loses packets, so each question is asked up to three times.
    fn ask(&mut self, service: u8, id: u32, what: u32, question: impl Fn(u8) -> Vec<u8>) -> Result<Answers, String> {
        self.number = self.number.wrapping_add(1);
        let packet = question(self.number);
        let mut room = [0; 1600];
        for _ in 0..3 {
            self.line.send_to(&packet, self.to).map_err(|e| e.to_string())?;
            let end = Instant::now() + WAIT / 2;
            while let Some(left) = end.checked_duration_since(Instant::now()).filter(|d| !d.is_zero()) {
                self.line.set_read_timeout(Some(left)).map_err(|e| e.to_string())?;
                let Ok((n, from)) = self.line.recv_from(&mut room) else { break };
                if from.ip() != self.to.ip() { continue }
                if let Some(said) = unwrap(&room[..n]).and_then(|a| bacnet_answer(a, self.number, service, id, what)) { return said }
            }
        }
        Err(format!("Nothing answers at {}.", self.to.ip()))
    }
    fn one(&mut self, id: u32, what: u32, index: Option<u32>) -> Result<Vec<Value>, String> {
        self.ask(12, id, what, |n| read_one(n, id, what, index)).map(|mut a| a.remove(&(id, what)).unwrap_or(Err("The device's answer can't be read.".into())))?
    }
    /// Several values of several objects. Small controllers can't answer that, and are asked one by one.
    fn many(&mut self, ids: &[u32], what: &[u32]) -> Result<Answers, String> {
        let mut out = Answers::new();
        for group in ids.chunks(16) {
            if !self.single {
                match self.ask(14, 0, 0, |n| read_many(n, group, what)) { Ok(said) => { out.extend(said); continue } Err(e) if e == "unknown service" => self.single = true, Err(e) if e.starts_with("Nothing answers") => return Err(e), Err(_) => {} }
            }
            for id in group { for w in what { let said = self.one(*id, *w, None); if let Err(e) = &said { if e.starts_with("Nothing answers") { return Err(e.clone()) } } out.insert((*id, *w), said); } }
        }
        Ok(out)
    }
}

/// A device says itself when a value can't be trusted: in alarm is fine, but a fault, an override or out of service isn't.
fn flagged(a: Option<&Result<Vec<Value>, String>>) -> Option<&'static str> {
    let bits = a?.as_ref().ok()?.first()?.as_array()?;
    let on = |i: usize| bits.get(i).is_some_and(|b| *b == 1);
    if on(1) { Some("fault") } else if on(3) { Some("out of service") } else if on(2) { Some("set by hand") } else { None }
}

fn bacnet(host: &str, port: u16, points: &[Value]) -> Result<Map<String, Value>, String> {
    let mut wanted = vec![];
    for p in points { wanted.push((p["id"].as_str().ok_or("Every point needs an id.")?, object(p["object"].as_str().unwrap_or(""))?, p["times"].as_f64().unwrap_or(1.0), p["plus"].as_f64().unwrap_or(0.0))) }
    let mut ids: Vec<u32> = wanted.iter().map(|w| w.1).collect();
    ids.sort_unstable();
    ids.dedup();
    let said = Bacnet::new(host, port)?.many(&ids, &[VALUE, FLAGS])?;
    Ok(wanted.into_iter().map(|(name, id, times, plus)| (name.to_string(), match said.get(&(id, VALUE)) {
        Some(Ok(v)) => match v.first().and_then(Value::as_f64) { Some(x) => { let mut o = json!({"value": round(x * times + plus)}); if let Some(f) = flagged(said.get(&(id, FLAGS))) { o["says"] = json!(f) } o } None => json!({"error": "The value isn't a number."}) },
        Some(Err(e)) => json!({"error": e}),
        None => json!({"error": "The device left this one out."}),
    })).collect())
}

/// Every device that answers a call into the network.
fn find(host: &str, port: u16, seconds: f64) -> Result<Value, String> {
    let to = address(host, port)?;
    let line = UdpSocket::bind(("0.0.0.0", 0)).map_err(|e| e.to_string())?;
    line.set_broadcast(true).and_then(|()| line.send_to(&who_is(), to)).map_err(|_| "The call into the network didn't go out. Check the address.".to_string())?;
    let (end, mut room, mut out) = (Instant::now() + Duration::from_secs_f64(seconds), [0; 1600], BTreeMap::new());
    while let Some(left) = end.checked_duration_since(Instant::now()).filter(|d| !d.is_zero()) {
        line.set_read_timeout(Some(left)).map_err(|e| e.to_string())?;
        let Ok((n, from)) = line.recv_from(&mut room) else { break };
        let Some([0x10, 0x00, rest @ ..]) = unwrap(&room[..n]) else { continue };
        let mut at = 0;
        let Some(id) = tag(rest, &mut at).filter(|t| t.number == 12 && !t.own).and_then(|t| whole(t.data)).filter(|i| i >> 22 == 8) else { continue };
        if address(&from.ip().to_string(), from.port()).is_ok() && out.len() < 1000 { out.insert(id & 0x3f_ffff, json!({"device": id & 0x3f_ffff, "host": from.ip().to_string(), "port": from.port()})); }
    }
    Ok(json!({"devices": out.into_values().collect::<Vec<_>>()}))
}

/// What one device can tell: the name, the unit and the present value of each object that is a point.
fn list(host: &str, port: u16, device: u32) -> Result<Value, String> {
    let (mut line, own) = (Bacnet::new(host, port)?, 8 << 22 | device);
    let count = line.one(own, LIST, Some(0))?.first().and_then(Value::as_u64).ok_or("The device's answer can't be read.")?.min(MOST as u64) as u32;
    let mut ids = vec![];
    for i in 1..=count { if let Some(id) = line.one(own, LIST, Some(i))?.first().and_then(Value::as_u64) { let id = id as u32; if id >> 22 != 8 && id >> 22 != 20 && called(id).is_some() { ids.push(id) } } }
    let said = line.many(&ids, &[NAME, VALUE, UNITS])?;
    let first = |id: u32, what: u32| said.get(&(id, what)).and_then(|a| a.as_ref().ok()).and_then(|v| v.first()).cloned().unwrap_or(Value::Null);
    let name = line.one(own, NAME, None).ok().and_then(|v| v.into_iter().next()).unwrap_or(Value::Null);
    Ok(json!({"name": name, "points": ids.iter().map(|id| { let unit = first(*id, UNITS).as_u64(); json!({"object": called(*id), "name": first(*id, NAME), "value": first(*id, VALUE), "unit": unit.and_then(|u| MEASURES.iter().find(|m| m.0 as u64 == u)).map(|m| m.1)}) }).collect::<Vec<_>>()}))
}

/* MQTT 3.1.1: connect, subscribe, listen. */

fn text(out: &mut Vec<u8>, s: &str) { out.extend((s.len() as u16).to_be_bytes()); out.extend(s.as_bytes()) }
fn packet(kind: u8, body: &[u8]) -> Vec<u8> {
    let (mut out, mut left) = (vec![kind], body.len());
    loop { let b = (left % 128) as u8; left /= 128; out.push(if left > 0 { b | 128 } else { b }); if left == 0 { break } }
    out.extend(body);
    out
}
fn next(line: &mut TcpStream) -> Result<Option<(u8, Vec<u8>)>, String> {
    let mut b = [0];
    match line.read(&mut b) { Ok(0) => return Err("The broker hung up.".into()), Ok(_) => {} Err(e) if matches!(e.kind(), std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut) => return Ok(None), Err(e) => return Err(e.to_string()) }
    let (kind, mut long, mut shift) = (b[0], 0usize, 0);
    loop { line.read_exact(&mut b).map_err(|_| "The broker stopped answering.")?; long |= ((b[0] & 127) as usize) << shift; if b[0] & 128 == 0 { break } shift += 7; if shift > 21 { return Err("The broker's answer can't be read.".into()) } }
    if long > 1 << 20 { return Err("The broker sent more than fits.".into()) }
    let mut body = vec![0; long];
    line.read_exact(&mut body).map_err(|_| "The broker stopped answering.")?;
    Ok(Some((kind, body)))
}
/// A plain number, or one part of a JSON message: `part` is a path such as `data.kw`.
fn number(message: &[u8], part: &str) -> Option<f64> {
    let said = std::str::from_utf8(message).ok()?.trim();
    if part.is_empty() { return said.parse().ok().filter(|v: &f64| v.is_finite()) }
    let v: Value = serde_json::from_str(said).ok()?;
    let v = part.split('.').fold(&v, |v, k| match k.parse::<usize>() { Ok(i) if v.is_array() => &v[i], _ => &v[k] });
    v.as_f64().or_else(|| v.as_bool().map(|b| b as u8 as f64)).or_else(|| v.as_str().and_then(|s| s.trim().parse().ok())).filter(|v| v.is_finite())
}
fn mqtt(host: &str, port: u16, points: &[Value], seconds: f64, given: &Value) -> Result<Map<String, Value>, String> {
    let mut wanted: Vec<(&str, &str, &str, f64, f64)> = vec![];
    for p in points {
        let topic = p["topic"].as_str().filter(|t| !t.is_empty() && t.len() < 1000 && !t.contains(['#', '+', '\0'])).ok_or("Name one topic, without # or +.")?;
        wanted.push((p["id"].as_str().ok_or("Every point needs an id.")?, topic, p["part"].as_str().unwrap_or(""), p["times"].as_f64().unwrap_or(1.0), p["plus"].as_f64().unwrap_or(0.0)));
    }
    let mut line = TcpStream::connect_timeout(&address(host, port)?, WAIT).map_err(|_| format!("Nothing answers at {host}."))?;
    line.set_read_timeout(Some(WAIT)).and(line.set_write_timeout(Some(WAIT))).map_err(|e| e.to_string())?;
    let (user, key) = (given["user"].as_str(), given["key"].as_str());
    let mut hello = vec![];
    text(&mut hello, "MQTT");
    hello.extend([4, 2 | (user.is_some() as u8) << 7 | (key.is_some() as u8) << 6, 0, 60]);
    text(&mut hello, &format!("rattleos-{}", std::process::id()));
    for s in [user, key].into_iter().flatten() { text(&mut hello, s) }
    line.write_all(&packet(0x10, &hello)).map_err(|e| e.to_string())?;
    match next(&mut line)? { Some((0x20, b)) if b.len() == 2 && b[1] == 0 => {} Some((0x20, b)) if b.len() == 2 => return Err(if b[1] == 4 || b[1] == 5 { "The broker wants a name and a password, or these are wrong.".into() } else { format!("The broker refused, reason {}.", b[1]) }), _ => return Err("That isn't an MQTT broker.".into()) }
    let mut ask = vec![0, 1];
    let mut topics: Vec<&str> = wanted.iter().map(|w| w.1).collect();
    topics.sort_unstable();
    topics.dedup();
    for t in &topics { text(&mut ask, t); ask.push(0) }
    line.write_all(&packet(0x82, &ask)).map_err(|e| e.to_string())?;
    let (end, mut heard) = (Instant::now() + Duration::from_secs_f64(seconds), BTreeMap::<String, Vec<u8>>::new());
    while heard.len() < topics.len() {
        let Some(left) = end.checked_duration_since(Instant::now()).filter(|d| !d.is_zero()) else { break };
        line.set_read_timeout(Some(left)).map_err(|e| e.to_string())?;
        let Some((kind, body)) = next(&mut line)? else { break };
        if kind >> 4 != 3 || body.len() < 2 { continue }
        let long = u16::from_be_bytes([body[0], body[1]]) as usize;
        let from = 2 + long + if kind & 6 != 0 { 2 } else { 0 };
        let (Some(topic), Some(message)) = (body.get(2..2 + long), body.get(from..)) else { return Err("The broker's answer can't be read.".into()) };
        let topic = String::from_utf8_lossy(topic).into_owned();
        if topics.contains(&topic.as_str()) { heard.insert(topic, message.to_vec()); }
    }
    let _ = line.write_all(&packet(0xe0, &[]));
    Ok(wanted.into_iter().map(|(id, topic, part, times, plus)| (id.to_string(), match heard.get(topic) {
        None => json!({"error": "Nothing came on this topic."}),
        Some(m) => number(m, part).map_or(json!({"error": "The message has no number there."}), |v| json!({"value": round(v * times + plus)})),
    })).collect())
}

pub fn run(given: &Value) -> Result<Value, String> {
    let (kind, host) = (given["kind"].as_str().unwrap_or(""), given["host"].as_str().ok_or("Enter the address of the device.")?);
    let port = match (&given["port"], kind) { (Value::Null, "modbus") => 502, (Value::Null, "bacnet") => 47808, (Value::Null, "mqtt") => 1883, (p, _) => p.as_u64().filter(|p| (1..65_536).contains(p)).ok_or("The port is a number from 1 to 65535.")? as u16 };
    let seconds = given["seconds"].as_f64().unwrap_or(3.0).clamp(0.2, 20.0);
    match given["do"].as_str() {
        Some("read") => {
            let points = given["points"].as_array().filter(|p| (1..=MOST).contains(&p.len())).ok_or(format!("Name between 1 and {MOST} points."))?;
            let values = match kind { "modbus" => modbus(host, port, points), "bacnet" => bacnet(host, port, points), "mqtt" => mqtt(host, port, points, seconds, given), _ => Err("It can be read over BACnet, Modbus or MQTT.".into()) }?;
            Ok(json!({"values": values}))
        }
        Some("find") if kind == "bacnet" => find(host, port, seconds),
        Some("list") if kind == "bacnet" => list(host, port, given["device"].as_u64().filter(|d| *d < 1 << 22).ok_or("Every BACnet device has a number.")? as u32),
        _ => Err("It can read, find and list. Nothing else.".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;
    use std::thread;

    /// Numbers that look random and are the same in each run.
    struct Dice(u64);
    impl Dice {
        fn roll(&mut self) -> u64 { self.0 ^= self.0 << 13; self.0 ^= self.0 >> 7; self.0 ^= self.0 << 17; self.0 }
        fn bytes(&mut self, most: u64) -> Vec<u8> { let n = self.roll() % most; (0..n).map(|_| self.roll() as u8).collect() }
    }
    fn read(kind: &str, port: u16, points: Value, more: Value) -> Result<Value, String> {
        let mut ask = json!({"do": "read", "kind": kind, "host": "127.0.0.1", "port": port, "points": points});
        for (k, v) in more.as_object().into_iter().flatten() { ask[k] = v.clone() }
        run(&ask).map(|v| v["values"].clone())
    }

    #[test]
    fn nothing_that_can_be_asked_moves_equipment() {
        // Modbus writes with functions 5, 6, 15, 16, 22 and 23. The four tables are all that a question can name.
        for t in [Table::Coil, Table::Switch, Table::Holding, Table::Input] { for (at, count) in [(0, 1), (65_535, 1), (40_000, 125)] {
            let q = modbus_ask(7, 255, t, at, count);
            assert!((1..=4).contains(&q[7]) && q.len() == 12, "function {}", q[7]);
        } }
        // BACnet writes with the services 15 and 16, and switches a device off with 17 and 20. These three read.
        let mut dice = Dice(5);
        for _ in 0..20_000 {
            let (id, what, index) = (dice.roll() as u32, dice.roll() as u32 % 5000, (dice.roll() % 2 == 0).then(|| dice.roll() as u32 % 5000));
            let (one, many) = (read_one(3, id, what, index), read_many(3, &[id, !id], &[what, VALUE]));
            assert_eq!((one[6], one[9], many[6], many[9]), (0, 12, 0, 14));
        }
        assert_eq!(who_is()[6..], [0x10, 0x08]);
        // And nobody adds another request without passing here: this is every place in the file that starts one.
        let own = include_str!("wire.rs").split("#[cfg(test)]").next().unwrap();
        let kinds: Vec<&str> = own.match_indices("packet(0x").map(|(i, _)| &own[i + 7..i + 11]).collect();
        assert_eq!(kinds, ["0x10", "0x82", "0xe0"]); // MQTT publishes with 0x30.
        assert_eq!((own.matches("write_all(").count(), own.matches("send_to(").count(), own.matches("vec![0x00, 0x05,").count()), (4, 2, 2));
    }

    #[test]
    fn only_the_companys_own_network_is_asked() {
        for good in ["10.0.0.5", "192.168.1.255", "172.16.3.4", "127.0.0.1", "169.254.1.1", "100.64.0.9"] { assert!(address(good, 1).is_ok(), "{good}") }
        for bad in ["8.8.8.8", "172.32.0.1", "100.128.0.1", "1.1.1.1", "255.255.255.255", "0.0.0.0", "example.com", "10.0.0.5:80", "10.0.0", "::1", ""] { assert!(address(bad, 1).is_err(), "{bad}") }
        for bad in ["write", "set", "", "publish"] { assert!(run(&json!({"do": bad, "kind": "modbus", "host": "10.0.0.5"})).is_err()) }
    }

    /// A Modbus device: registers 100 to 140 of the unit 1 hold values, and 120 doesn't exist.
    fn controller(spoil: fn(usize, Vec<u8>) -> Vec<u8>) -> u16 {
        let door = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = door.local_addr().unwrap().port();
        thread::spawn(move || for line in door.incoming() {
            let Ok(mut line) = line else { return };
            let mut count = 0;
            let mut q = [0; 12];
            while line.read_exact(&mut q).is_ok() {
                let (f, at, n) = (q[7], u16::from_be_bytes([q[8], q[9]]), u16::from_be_bytes([q[10], q[11]]));
                let held = |r: u16| -> u16 { match r { 100 => 215, 101 => 65_486, 102 => 0x0001, 103 => 0x86a0, 104 => 0x41b4, 105 => 0xcccd, 106 => 0x86a0, 107 => 0x0001, r => r } };
                let body = if q[6] != 1 { vec![f | 0x80, 11] } else if (at..at + n).contains(&120) || at < 100 || at + n > 141 { vec![f | 0x80, 2] }
                    else if f <= 2 { let mut b = vec![f, n.div_ceil(8) as u8]; for k in 0..n.div_ceil(8) { b.push((0..8).fold(0, |x, i| x | (((at + k * 8 + i) % 3 == 0) as u8) << i)) } b }
                    else { let mut b = vec![f, (n * 2) as u8]; for r in at..at + n { b.extend(held(r).to_be_bytes()) } b };
                let mut out = vec![q[0], q[1], 0, 0];
                out.extend((body.len() as u16 + 1).to_be_bytes());
                out.push(q[6]);
                out.extend(body);
                count += 1;
                if line.write_all(&spoil(count, out)).is_err() { break }
            }
        });
        port
    }

    #[test]
    fn modbus_values_come_out_as_the_device_means_them() {
        let port = controller(|_, out| out);
        let p = |id: &str, table: &str, at: u32, form: &str, more: Value| { let mut o = json!({"id": id, "table": table, "at": at, "form": form}); for (k, v) in more.as_object().into_iter().flatten() { o[k] = v.clone() } o };
        let said = read("modbus", port, json!([p("room", "holding", 100, "u16", json!({"times": 0.1})), p("outside", "input", 101, "i16", json!({"times": 0.1, "plus": 1})), p("energy", "holding", 102, "u32", json!({})), p("supply", "holding", 104, "f32", json!({})),
            p("turned", "holding", 106, "u32", json!({"swap": true})), p("gone", "holding", 120, "u16", json!({})), p("after", "holding", 121, "u16", json!({})), p("fan", "coil", 102, "u16", json!({})), p("pump", "switch", 103, "u16", json!({})), p("other", "holding", 100, "u16", json!({"unit": 9}))]), json!({})).unwrap();
        assert_eq!(said, json!({"room": {"value": 21.5}, "outside": {"value": -4.0}, "energy": {"value": 100_000.0}, "supply": {"value": 22.6}, "turned": {"value": 100_000.0}, "gone": {"error": "The device has no such register."}, "after": {"value": 121.0},
            "fan": {"value": 1.0}, "pump": {"value": 0.0}, "other": {"error": "The device behind the gateway doesn't answer."}}));
        for bad in [json!([{"id": "x", "table": "holding", "at": 65_536}]), json!([{"id": "x", "table": "holding", "at": 65_535, "form": "f32"}]), json!([{"id": "x", "table": "all", "at": 1}]), json!([{"id": "x", "table": "holding", "at": 1, "form": "u8"}]), json!([]), json!([{"table": "coil", "at": 1}])] { assert!(read("modbus", port, bad, json!({})).is_err()) }
    }

    #[test]
    fn a_modbus_answer_that_does_not_fit_is_never_a_value() {
        let ask = |port| read("modbus", port, json!([{"id": "x", "table": "holding", "at": 100}]), json!({}));
        let spoils: [fn(usize, Vec<u8>) -> Vec<u8>; 7] = [|_, mut o| { o[1] ^= 1; o }, |_, mut o| { o[6] = 2; o }, |_, mut o| { o[7] = 4; o }, |_, mut o| { o[8] = 4; o }, |_, mut o| { o[2] = 1; o }, |_, mut o| { o[4] = 255; o }, |_, o| o[..9].to_vec()];
        for (k, spoil) in spoils.into_iter().enumerate() { let said = ask(controller(spoil)); assert!(said.as_ref().map_or(true, |v| v["x"]["value"].is_null()), "{k}: {said:?}") }
        assert_eq!(ask(controller(|_, o| o)).unwrap()["x"]["value"], 215.0);
        let quiet = TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap().port();
        assert!(ask(quiet).unwrap_err().starts_with("Nothing answers"));
    }

    /// A BACnet device with three objects. `small` ones don't know the service that reads many values at once.
    fn thermostat(small: bool, broken: bool) -> u16 {
        let line = UdpSocket::bind("127.0.0.1:0").unwrap();
        let port = line.local_addr().unwrap().port();
        const DEVICE: u32 = 8 << 22 | 1201;
        fn text(s: &str) -> Vec<u8> { let mut o = vec![0x75, s.len() as u8 + 1, 0]; o.extend(s.as_bytes()); o }
        fn id(n: u32) -> Vec<u8> { let mut o = vec![0xc4]; o.extend(n.to_be_bytes()); o }
        fn held(object: u32, what: u32, index: Option<u32>) -> Result<Vec<u8>, [u8; 2]> {
            let list = [DEVICE, 3, 3 << 22 | 7, 2 << 22 | 40];
            let name = ["", "Supply air", "Fan", "Set point"][list.iter().position(|o| *o == object).ok_or([1, 31])?];
            Ok(match (object, what, index) {
                (DEVICE, LIST, Some(0)) => vec![0x21, 4],
                (DEVICE, LIST, Some(i)) => id(*list.get(i as usize - 1).ok_or([2, 42])?),
                (DEVICE, NAME, _) => text("Roof unit 3"),
                (_, NAME, _) => text(name),
                (3, VALUE, _) => { let mut o = vec![0x44]; o.extend(18.4f32.to_be_bytes()); o }
                (_, VALUE, _) if object >> 22 == 3 => vec![0x91, 1],
                (_, VALUE, _) if object != DEVICE => { let mut o = vec![0x44]; o.extend(21.0f32.to_be_bytes()); o }
                (_, FLAGS, _) if object != DEVICE => vec![0x82, 4, if object == 3 { 0b0100_0000 } else { 0 }],
                (_, UNITS, _) if object >> 22 != 3 && object != DEVICE => vec![0x91, 62],
                _ => return Err([2, 32]),
            })
        }
        thread::spawn(move || {
            let (mut room, mut seen) = ([0; 1600], 0);
            while let Ok((n, from)) = line.recv_from(&mut room) {
                let Some(a) = unwrap(&room[..n]).map(<[u8]>::to_vec) else { continue };
                seen += 1;
                if a[..2] == [0x10, 0x08] { let mut o = vec![0x10, 0x00]; o.extend(id(DEVICE)); o.extend([0x22, 5, 0xc4, 0x91, 0, 0x21, 99]); let _ = line.send_to(&wrap(0x0a, 0, &o), from); continue }
                if !broken && seen % 4 == 1 { continue } // The network loses every fourth packet.
                let (number, service, rest) = (a[2], a[3], &a[4..]);
                if small && service == 14 { let _ = line.send_to(&wrap(0x0a, 0, &[0x60, number, 9]), from); continue }
                let mut at = 0;
                let mut o = vec![0x30, number, service];
                if service == 12 {
                    let object = whole(tag(rest, &mut at).unwrap().data).unwrap() as u32;
                    let what = whole(tag(rest, &mut at).unwrap().data).unwrap() as u32;
                    let index = tag(rest, &mut at).and_then(|t| whole(t.data)).map(|i| i as u32);
                    match held(object, what, index) {
                        Ok(v) => { o.push(0x0c); o.extend(object.to_be_bytes()); property(&mut o, 1, what); if let Some(i) = index { property(&mut o, 2, i) } o.push(0x3e); o.extend(v); o.push(0x3f) }
                        Err([a, b]) => o = vec![0x50, number, service, 0x91, a, 0x91, b],
                    }
                } else {
                    while at < rest.len() {
                        let object = whole(tag(rest, &mut at).unwrap().data).unwrap() as u32;
                        o.push(0x0c); o.extend(object.to_be_bytes()); o.push(0x1e);
                        assert!(tag(rest, &mut at).unwrap().opens);
                        loop {
                            let t = tag(rest, &mut at).unwrap();
                            if t.closes { break }
                            let what = whole(t.data).unwrap() as u32;
                            property(&mut o, 2, what);
                            match held(object, what, None) { Ok(v) => { o.push(0x4e); o.extend(v); o.push(0x4f) } Err([a, b]) => o.extend([0x5e, 0x91, a, 0x91, b, 0x5f]) }
                        }
                        o.push(0x1f);
                    }
                }
                if broken { o.truncate(o.len() - 1) }
                let _ = line.send_to(&wrap(0x0a, 0, &[0x30, number.wrapping_add(1), service]), from); // An old answer, which nobody waits for any more.
                let _ = line.send_to(&wrap(0x0a, 0, &o), from);
            }
        });
        port
    }

    #[test]
    fn bacnet_is_read_from_large_and_small_controllers() {
        let points = json!([{"id": "a", "object": "analog-input,3", "times": 2}, {"id": "b", "object": "binary-input,7"}, {"id": "c", "object": "analog-value,40"}, {"id": "d", "object": "analog-value,41"}]);
        for small in [false, true] {
            let port = thermostat(small, false);
            let said = read("bacnet", port, points.clone(), json!({})).unwrap();
            assert_eq!(said, json!({"a": {"value": 36.8, "says": "fault"}, "b": {"value": 1.0}, "c": {"value": 21.0}, "d": {"error": "The device has no such object."}}), "small: {small}");
            let told = run(&json!({"do": "list", "kind": "bacnet", "host": "127.0.0.1", "port": port, "device": 1201})).unwrap();
            assert_eq!(told, json!({"name": "Roof unit 3", "points": [{"object": "analog-input,3", "name": "Supply air", "value": 18.4, "unit": "°C"}, {"object": "binary-input,7", "name": "Fan", "value": 1, "unit": null}, {"object": "analog-value,40", "name": "Set point", "value": 21.0, "unit": "°C"}]}));
        }
        let found = run(&json!({"do": "find", "kind": "bacnet", "host": "127.0.0.1", "port": thermostat(false, false), "seconds": 0.3})).unwrap();
        assert_eq!(found["devices"][0]["device"], 1201);
        let said = read("bacnet", thermostat(true, true), json!([{"id": "a", "object": "analog-input,3"}]), json!({})).unwrap();
        assert_eq!(said["a"]["value"], Value::Null);
        for bad in ["analog-input", "file,3", "analog-input,4194304", "analog-input,-1"] { assert!(read("bacnet", 1, json!([{"id": "a", "object": bad}]), json!({})).is_err()) }
    }

    #[test]
    fn mqtt_listens_and_says_nothing() {
        let door = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = door.local_addr().unwrap().port();
        let broker = thread::spawn(move || {
            let (mut line, _) = door.accept().unwrap();
            line.set_read_timeout(Some(Duration::from_secs(3))).unwrap();
            let mut kinds = vec![];
            while let Ok(Some((kind, body))) = next(&mut line) {
                kinds.push(kind);
                match kind {
                    0x10 => { assert!(String::from_utf8_lossy(&body).ends_with("\0\x04line\0\x03key")); line.write_all(&[0x20, 2, 0, 0]).unwrap() }
                    0x82 => {
                        line.write_all(&[0x90, 5, body[0], body[1], 0, 0, 0]).unwrap();
                        for (topic, said) in [("hall/kw", r#"{"data": {"kw": "12.5", "list": [1, 2]}}"#), ("hall/on", "true"), ("nobody/asked", "1"), ("hall/plain", " 7.25 ")] { let mut b = vec![]; text(&mut b, topic); b.extend(said.as_bytes()); line.write_all(&packet(0x31, &b)).unwrap() }
                    }
                    _ => {}
                }
            }
            kinds
        });
        let said = read("mqtt", port, json!([{"id": "1", "topic": "hall/kw", "part": "data.kw", "times": 1000}, {"id": "2", "topic": "hall/kw", "part": "data.list.1"}, {"id": "3", "topic": "hall/plain"}, {"id": "4", "topic": "hall/quiet"}, {"id": "5", "topic": "hall/kw", "part": "data.none"}]), json!({"seconds": 0.4, "user": "line", "key": "key"})).unwrap();
        assert_eq!(said, json!({"1": {"value": 12500.0}, "2": {"value": 2.0}, "3": {"value": 7.25}, "4": {"error": "Nothing came on this topic."}, "5": {"error": "The message has no number there."}}));
        assert_eq!(broker.join().unwrap(), [0x10, 0x82, 0xe0]);
        assert!(read("mqtt", port, json!([{"id": "1", "topic": "hall/#"}]), json!({})).is_err());
    }

    #[test]
    fn random_and_damaged_answers_never_stop_it() {
        let mut dice = Dice(11);
        let good = { let mut o = vec![0x30, 3, 14, 0x0c, 0, 0, 0, 3, 0x1e, 0x29, 85, 0x4e, 0x44]; o.extend(18.4f32.to_be_bytes()); o.extend([0x4f, 0x29, 111, 0x4e, 0x82, 4, 0, 0x4f, 0x1f]); wrap(0x0a, 0, &o) };
        assert!(unwrap(&good).and_then(|a| bacnet_answer(a, 3, 14, 0, 0)).unwrap().is_ok());
        for k in 0..200_000 {
            let mut p = if k % 2 == 0 { good.clone() } else { dice.bytes(80) };
            for _ in 0..1 + dice.roll() % 3 { let n = p.len() as u64; if n > 0 { let i = (dice.roll() % n) as usize; p[i] = dice.roll() as u8 } }
            if k % 5 == 0 { let n = p.len() as u64 + 1; p.truncate((dice.roll() % n) as usize) }
            if let Some(a) = unwrap(&p) { for service in [12, 14] { let _ = bacnet_answer(a, 3, service, 3, 85); } }
            let _ = bacnet_answer(&p, 3, 14, 0, 0);
            let mut at = 0;
            while tag(&p, &mut at).is_some_and(|t| { let _ = plain(&t); true }) && at < p.len() {}
            if p.len() >= 7 { let head: [u8; 7] = p[..7].try_into().unwrap(); for t in [Table::Coil, Table::Holding] { let _ = modbus_answer(&head, &p[7..], u16::from_be_bytes([p[0], p[1]]), p[6], t, 1 + (k % 125) as u16); } }
            let _ = number(&p, "a.0.b");
        }
    }
}

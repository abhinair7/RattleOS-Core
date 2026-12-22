//! The small language of a workflow: sums, comparisons and text on what earlier steps gave.
//!
//! Numbers are exact decimals. Adding, subtracting and multiplying never round, so 0.1 + 0.2 is 0.3 and an invoice of a
//! million lines adds up to the cent. Only division rounds, at 12 places, to the nearest even digit. A sum that doesn't fit
//! stops the workflow instead of giving a wrong number.

use serde_json::{Map, Value, json};
use std::cmp::Ordering;

#[derive(Clone, Copy, Debug)]
pub struct Dec { digits: i128, places: u32 }

const BIG: &str = "A number is too large to work with exactly.";

impl Dec {
    pub fn read(text: &str) -> Option<Dec> {
        let text = text.trim();
        let (body, power) = match text.find(['e', 'E']) { Some(i) => (&text[..i], text[i + 1..].parse::<i32>().ok()?), None => (text, 0) };
        let (minus, body) = match body.strip_prefix('-') { Some(b) => (true, b), None => (false, body) };
        let (whole, part) = body.split_once('.').unwrap_or((body, ""));
        if whole.is_empty() && part.is_empty() || !whole.bytes().chain(part.bytes()).all(|b| b.is_ascii_digit()) { return None }
        let digits: i128 = format!("0{whole}{part}").parse().ok()?;
        let places = part.len() as i32 - power;
        let mut out = Dec { digits: if minus { -digits } else { digits }, places: places.max(0) as u32 };
        if places < 0 { out.digits = out.digits.checked_mul(10i128.checked_pow(places.unsigned_abs())?)? }
        (out.places <= 30).then(|| out.tidy())
    }
    fn tidy(mut self) -> Dec { while self.places > 0 && self.digits % 10 == 0 { self.digits /= 10; self.places -= 1 } self }
    fn level(a: Dec, b: Dec) -> Result<(i128, i128, u32), String> {
        let places = a.places.max(b.places);
        let up = |d: Dec| 10i128.checked_pow(places - d.places).and_then(|k| d.digits.checked_mul(k)).ok_or(BIG);
        Ok((up(a)?, up(b)?, places))
    }
    fn add(a: Dec, b: Dec) -> Result<Dec, String> { let (x, y, places) = Dec::level(a, b)?; Ok(Dec { digits: x.checked_add(y).ok_or(BIG)?, places }.tidy()) }
    fn minus(self) -> Dec { Dec { digits: -self.digits, ..self } }
    fn times(a: Dec, b: Dec) -> Result<Dec, String> { let out = Dec { digits: a.digits.checked_mul(b.digits).ok_or(BIG)?, places: a.places + b.places }.tidy(); if out.places > 30 { out.round(30) } else { Ok(out) } }
    fn over(a: Dec, b: Dec) -> Result<Dec, String> {
        if b.digits == 0 { return Err("This divides by zero.".into()) }
        let (x, y, _) = Dec::level(a, b)?;
        let top = x.checked_mul(10i128.pow(12)).ok_or(BIG)?;
        Ok(Dec { digits: near(top, y), places: 12 }.tidy())
    }
    fn round(self, places: u32) -> Result<Dec, String> { if self.places <= places { return Ok(self) } Ok(Dec { digits: near(self.digits, 10i128.checked_pow(self.places - places).ok_or(BIG)?), places }.tidy()) }
    fn cmp(a: Dec, b: Dec) -> Result<Ordering, String> { let (x, y, _) = Dec::level(a, b)?; Ok(x.cmp(&y)) }
    pub fn show(self) -> String {
        let all = format!("{:0>1$}", self.digits.unsigned_abs(), self.places as usize + 1);
        let (whole, part) = all.split_at(all.len() - self.places as usize);
        format!("{}{whole}{}{part}", if self.digits < 0 { "-" } else { "" }, if part.is_empty() { "" } else { "." })
    }
    /// As JSON. A number that a double can't hold goes as text, so that nothing is lost on the way.
    fn json(self) -> Value {
        let text = self.show();
        match serde_json::from_str::<Value>(&text) { Ok(v) if Dec::read(&v.to_string()).is_some_and(|d| d.digits == self.digits && d.places == self.places) => v, _ => json!(text) }
    }
}

/// Divide to the nearest whole, and to the even one when both are as near.
fn near(a: i128, b: i128) -> i128 {
    let (q, r) = (a / b, a % b);
    let twice = r.unsigned_abs().saturating_mul(2).cmp(&b.unsigned_abs());
    if twice == Ordering::Greater || twice == Ordering::Equal && q % 2 != 0 { q + if (a < 0) == (b < 0) { 1 } else { -1 } } else { q }
}

#[derive(Clone, Debug, PartialEq)]
enum Mark { Num(String), Text(String), Name(Vec<String>), Sign(&'static str) }

fn marks(text: &str) -> Result<Vec<Mark>, String> {
    let c: Vec<char> = text.chars().collect();
    let (mut out, mut i) = (Vec::new(), 0);
    'next: while i < c.len() {
        if c[i].is_whitespace() { i += 1; continue }
        if c[i].is_ascii_digit() {
            let from = i;
            while i < c.len() && (c[i].is_ascii_digit() || c[i] == '.' && c.get(i + 1).is_some_and(char::is_ascii_digit)) { i += 1 }
            out.push(Mark::Num(c[from..i].iter().collect()));
            continue;
        }
        if c[i] == '"' || c[i] == '\'' {
            let end = (i + 1..c.len()).find(|j| c[*j] == c[i]).ok_or("A text has no closing quote.")?;
            out.push(Mark::Text(c[i + 1..end].iter().collect()));
            i = end + 1;
            continue;
        }
        if c[i].is_alphabetic() || c[i] == '_' {
            let mut path = vec![String::new()];
            while i < c.len() && (c[i].is_alphanumeric() || c[i] == '_' || c[i] == '.' && c.get(i + 1).is_some_and(|x| x.is_alphanumeric() || *x == '_')) {
                if c[i] == '.' { path.push(String::new()) } else { path.last_mut().expect("one").push(c[i]) }
                i += 1;
            }
            out.push(Mark::Name(path));
            continue;
        }
        let rest: String = c[i..c.len().min(i + 2)].iter().collect();
        for s in ["<=", ">=", "!=", "+", "-", "*", "/", "(", ")", ",", "=", "<", ">"] {
            if rest.starts_with(s) { out.push(Mark::Sign(s)); i += s.len(); continue 'next }
        }
        return Err(format!("“{}” has no meaning here.", c[i]));
    }
    Ok(out)
}

#[derive(Clone, Debug)]
pub enum Sum { Fixed(Value), Path(Vec<String>), Call(String, Vec<Sum>), Two(&'static str, Box<Sum>, Box<Sum>), Not(Box<Sum>), Minus(Box<Sum>) }

/// What each function takes, at least and at most.
const CALLS: [(&str, usize, usize); 19] = [("where", 2, 2), ("tally", 1, 1), ("sum", 1, 1), ("count", 1, 1), ("average", 1, 1), ("min", 1, 9), ("max", 1, 9), ("round", 1, 2), ("abs", 1, 1), ("if", 3, 3), ("either", 2, 9), ("has", 1, 1), ("contains", 2, 2), ("lower", 1, 1), ("join", 2, 2), ("days", 2, 2), ("today", 0, 0), ("number", 1, 1), ("first", 1, 1)];

struct Reader { all: Vec<Mark>, at: usize, deep: usize }

impl Reader {
    fn sign(&mut self, any: &[&'static str]) -> Option<&'static str> { match self.all.get(self.at) { Some(Mark::Sign(s)) if any.contains(s) => { self.at += 1; Some(s) } _ => None } }
    fn word(&mut self, w: &str) -> bool { let yes = matches!(self.all.get(self.at), Some(Mark::Name(p)) if p.len() == 1 && p[0] == w); self.at += usize::from(yes); yes }
    fn either(&mut self) -> Result<Sum, String> { let mut a = self.both()?; while self.word("or") { a = Sum::Two("or", a.into(), self.both()?.into()) } Ok(a) }
    fn both(&mut self) -> Result<Sum, String> { let mut a = self.same()?; while self.word("and") { a = Sum::Two("and", a.into(), self.same()?.into()) } Ok(a) }
    fn same(&mut self) -> Result<Sum, String> { let a = self.more()?; match self.sign(&["=", "!=", "<", "<=", ">", ">="]) { Some(s) => Ok(Sum::Two(s, a.into(), self.more()?.into())), None => Ok(a) } }
    fn more(&mut self) -> Result<Sum, String> { let mut a = self.times()?; while let Some(s) = self.sign(&["+", "-"]) { a = Sum::Two(s, a.into(), self.times()?.into()) } Ok(a) }
    fn times(&mut self) -> Result<Sum, String> { let mut a = self.one()?; while let Some(s) = self.sign(&["*", "/"]) { a = Sum::Two(s, a.into(), self.one()?.into()) } Ok(a) }
    fn one(&mut self) -> Result<Sum, String> {
        self.deep += 1;
        if self.deep > 60 { return Err("This is nested too deeply.".into()) }
        let out = self.inner();
        self.deep -= 1;
        out
    }
    fn inner(&mut self) -> Result<Sum, String> {
        if self.sign(&["-"]).is_some() { return Ok(Sum::Minus(self.one()?.into())) }
        if self.sign(&["("]).is_some() { let a = self.either()?; return self.sign(&[")"]).map(|_| a).ok_or("A bracket isn't closed.".into()) }
        if self.word("not") { return Ok(Sum::Not(self.one()?.into())) }
        let mark = self.all.get(self.at).cloned().ok_or("Something is missing at the end.")?;
        self.at += 1;
        match mark {
            Mark::Num(n) => Ok(Sum::Fixed(Dec::read(&n).ok_or(BIG)?.json())),
            Mark::Text(t) => Ok(Sum::Fixed(json!(t))),
            Mark::Name(p) if p.len() == 1 && self.sign(&["("]).is_some() => {
                let (_, least, most) = CALLS.iter().find(|(n, ..)| *n == p[0]).ok_or_else(|| format!("There is no “{}”.", p[0]))?;
                let mut given = Vec::new();
                if self.sign(&[")"]).is_none() { loop { given.push(self.either()?); if self.sign(&[","]).is_none() { break } } self.sign(&[")"]).ok_or("A bracket isn't closed.")?; }
                if given.len() < *least || given.len() > *most { return Err(format!("“{}” takes {}.", p[0], if least == most { least.to_string() } else { format!("{least} to {most}") })) }
                Ok(Sum::Call(p[0].clone(), given))
            }
            Mark::Name(p) if p.len() == 1 && ["yes", "no"].contains(&p[0].as_str()) => Ok(Sum::Fixed(json!(p[0] == "yes"))),
            Mark::Name(p) => Ok(Sum::Path(p)),
            Mark::Sign(s) => Err(format!("“{s}” stands in the wrong place.")),
        }
    }
}

pub fn read(text: &str) -> Result<Sum, String> {
    if text.len() > 2000 { return Err("Keep it under 2,000 characters.".into()) }
    let mut r = Reader { all: marks(text)?, at: 0, deep: 0 };
    let out = r.either()?;
    if r.at < r.all.len() { return Err("Something is left over at the end.".into()) }
    Ok(out)
}

/// A path from what is known. A path into a list goes into each of its items.
fn walk(from: &Value, path: &[String]) -> Value {
    let Some((first, rest)) = path.split_first() else { return from.clone() };
    match from {
        Value::Object(o) => o.get(first).or_else(|| o.iter().find(|(k, _)| k.to_lowercase().replace(|c: char| !c.is_alphanumeric(), "_") == first.to_lowercase()).map(|(_, v)| v)).map_or(Value::Null, |v| walk(v, rest)),
        Value::Array(all) => match first.parse::<usize>() { Ok(n) if n > 0 => all.get(n - 1).map_or(Value::Null, |v| walk(v, rest)), _ => all.iter().map(|v| walk(v, path)).collect() },
        _ => Value::Null,
    }
}

fn number(v: &Value) -> Result<Dec, String> {
    let bad = || format!("“{}” isn't a number.", words(v).chars().take(60).collect::<String>());
    match v {
        Value::Number(n) => Dec::read(&n.to_string()).ok_or_else(bad),
        Value::String(s) => Dec::read(s).ok_or_else(bad),
        Value::Null => Err("A number is missing.".into()),
        _ => Err(bad()),
    }
}
fn truth(v: &Value) -> Result<bool, String> { v.as_bool().ok_or_else(|| if v.is_null() { "A yes or no is missing.".into() } else { format!("“{}” isn't a yes or no.", words(v).chars().take(60).collect::<String>()) }) }
fn list(v: Value) -> Vec<Value> { match v { Value::Array(a) => a, Value::Null => Vec::new(), v => vec![v] } }

/// A value as a person would write it.
pub fn words(v: &Value) -> String {
    match v {
        Value::Null => String::new(),
        Value::String(s) => s.clone(),
        Value::Bool(b) => if *b { "yes" } else { "no" }.into(),
        Value::Number(n) => Dec::read(&n.to_string()).map_or_else(|| n.to_string(), Dec::show),
        Value::Array(a) => a.iter().map(|x| match x { Value::Object(_) => format!("- {}", words(x)), x => words(x) }).collect::<Vec<_>>().join(if a.iter().any(Value::is_object) { "\n" } else { ", " }),
        Value::Object(o) => o.iter().filter(|(_, v)| !v.is_null()).map(|(k, v)| format!("{k}: {}", words(v))).collect::<Vec<_>>().join(", "),
    }
}

/// Days since 1970 of a date such as 2026-12-22.
fn day(v: &Value) -> Result<i64, String> {
    let text = words(v);
    let p: Vec<i64> = text.get(..10).unwrap_or("").split('-').filter_map(|x| x.parse().ok()).collect();
    let [y, m, d] = p[..] else { return Err(format!("“{}” isn't a date like 2026-12-22.", text.chars().take(40).collect::<String>())) };
    let leap = y % 4 == 0 && (y % 100 != 0 || y % 400 == 0);
    let most = [31, if leap { 29 } else { 28 }, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    if !(1..=12).contains(&m) || d < 1 || d > most[m as usize - 1] { return Err(format!("There is no such day as {text}.")) }
    let (y, m) = if m <= 2 { (y - 1, m + 9) } else { (y, m - 3) };
    Ok(365 * y + y.div_euclid(4) - y.div_euclid(100) + y.div_euclid(400) + (153 * m + 2) / 5 + d - 1 - 719_468)
}

fn compare(a: &Value, b: &Value) -> Result<Ordering, String> {
    if a.is_null() || b.is_null() { return Err("One side of the comparison is empty. Use has(…) to ask if something is there.".into()) }
    match (number(a), number(b)) { (Ok(x), Ok(y)) => Dec::cmp(x, y), _ => Ok(words(a).trim().to_lowercase().cmp(&words(b).trim().to_lowercase())) }
}

/// A sum on two values. With lists it goes item by item.
fn pairs(a: Value, b: Value, f: &dyn Fn(&Value, &Value) -> Result<Value, String>) -> Result<Value, String> {
    match (&a, &b) {
        (Value::Array(x), Value::Array(y)) => { if x.len() != y.len() { return Err(format!("One list has {} items and the other {}.", x.len(), y.len())) } x.iter().zip(y).map(|(p, q)| f(p, q)).collect() }
        (Value::Array(x), _) => x.iter().map(|p| f(p, &b)).collect(),
        (_, Value::Array(y)) => y.iter().map(|q| f(&a, q)).collect(),
        _ => f(&a, &b),
    }
}

impl Sum {
    pub fn work(&self, known: &Map<String, Value>, today: &str) -> Result<Value, String> {
        let go = |s: &Sum| s.work(known, today);
        Ok(match self {
            Sum::Fixed(v) => v.clone(),
            Sum::Path(p) => known.get(&p[0]).map_or(Value::Null, |v| walk(v, &p[1..])),
            Sum::Not(a) => json!(!truth(&go(a)?)?),
            Sum::Minus(a) => match go(a)? { Value::Array(x) => x.iter().map(|v| Ok(number(v)?.minus().json())).collect::<Result<_, String>>()?, v => number(&v)?.minus().json() },
            Sum::Two("and", a, b) => json!(truth(&go(a)?)? && truth(&go(b)?)?),
            Sum::Two("or", a, b) => json!(truth(&go(a)?)? || truth(&go(b)?)?),
            Sum::Two(s @ ("+" | "-" | "*" | "/"), a, b) => pairs(go(a)?, go(b)?, &|x, y| {
                if *s == "+" && (x.is_string() && number(x).is_err() || y.is_string() && number(y).is_err()) { return Ok(json!(words(x) + &words(y))) }
                let (x, y) = (number(x)?, number(y)?);
                Ok(match *s { "+" => Dec::add(x, y), "-" => Dec::add(x, y.minus()), "*" => Dec::times(x, y), _ => Dec::over(x, y) }?.json())
            })?,
            Sum::Two(s, a, b) => pairs(go(a)?, go(b)?, &|x, y| { let o = compare(x, y)?; Ok(json!(match *s { "=" => o.is_eq(), "!=" => o.is_ne(), "<" => o.is_lt(), "<=" => o.is_le(), ">" => o.is_gt(), _ => o.is_ge() })) })?,
            Sum::Call(name, given) => match name.as_str() {
                // The rows for which something holds. In the condition, `item` is the row.
                "where" => {
                    let mut reads = Vec::new();
                    given[1].reads(true, &mut reads);
                    let mut near: Map<String, Value> = reads.iter().filter_map(|(p, _)| known.get(&p[0]).map(|v| (p[0].clone(), v.clone()))).collect();
                    let mut kept = Vec::new();
                    for one in list(go(&given[0])?) { near.insert("item".into(), one); if truth(&given[1].work(&near, today)?)? { kept.extend(near.remove("item")) } }
                    Value::Array(kept)
                }
                // How often each value is there, the most frequent first.
                "tally" => {
                    let mut all: Vec<(String, usize)> = Vec::new();
                    for v in list(go(&given[0])?) { let w = if empty(&v) { "not given".into() } else { words(&v) }; match all.iter_mut().find(|(k, _)| *k == w) { Some(a) => a.1 += 1, None => all.push((w, 1)) } }
                    all.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
                    json!(all.iter().map(|(k, n)| format!("{k} {n}")).collect::<Vec<_>>().join(", "))
                }
                "if" => return go(if truth(&go(&given[0])?)? { &given[1] } else { &given[2] }),
                "either" => { for g in given { let v = go(g)?; if !empty(&v) { return Ok(v) } } Value::Null }
                "has" => json!(!empty(&go(&given[0])?)),
                "count" => json!(list(go(&given[0])?).len()),
                "first" => list(go(&given[0])?).into_iter().next().unwrap_or(Value::Null),
                "sum" => { let mut all = Dec { digits: 0, places: 0 }; for v in list(go(&given[0])?) { all = Dec::add(all, number(&v)?)? } all.json() }
                "average" => { let v = list(go(&given[0])?); let mut all = Dec { digits: 0, places: 0 }; for x in &v { all = Dec::add(all, number(x)?)? } Dec::over(all, Dec { digits: v.len() as i128, places: 0 })?.json() }
                "min" | "max" => { let mut best: Option<Dec> = None; for g in given { for v in list(go(g)?) { let n = number(&v)?; best = Some(match best { Some(b) if (Dec::cmp(n, b)? == Ordering::Less) != (name == "min") => b, _ => n }) } } best.ok_or("The list is empty.")?.json() }
                "round" => { let p = match given.get(1) { Some(g) => { let n = number(&go(g)?)?; if n.places > 0 || !(0..=12).contains(&n.digits) { return Err("Round to between 0 and 12 places.".into()) } n.digits as u32 } None => 0 }; number(&go(&given[0])?)?.round(p)?.json() }
                "abs" => { let n = number(&go(&given[0])?)?; if n.digits < 0 { n.minus() } else { n }.json() }
                "number" => number(&json!(words(&go(&given[0])?).chars().filter(|c| c.is_ascii_digit() || ".-".contains(*c)).collect::<String>()))?.json(),
                "contains" => { let b = words(&go(&given[1])?).to_lowercase(); match go(&given[0])? { Value::Array(a) if !a.iter().any(Value::is_object) => json!(a.iter().any(|x| words(x).to_lowercase() == b)), a => json!(words(&a).to_lowercase().contains(&b)) } }
                "lower" => json!(words(&go(&given[0])?).to_lowercase()),
                "join" => json!(list(go(&given[0])?).iter().map(words).collect::<Vec<_>>().join(&words(&go(&given[1])?))),
                "days" => json!(day(&go(&given[1])?)? - day(&go(&given[0])?)?),
                _ => json!(today),
            },
        })
    }
    /// Each place that it reads from, and if it can do without it.
    pub fn reads(&self, spare: bool, out: &mut Vec<(Vec<String>, bool)>) {
        match self {
            Sum::Fixed(_) => {}
            Sum::Path(p) => out.push((p.clone(), spare)),
            Sum::Not(a) | Sum::Minus(a) => a.reads(spare, out),
            Sum::Two(_, a, b) => { a.reads(spare, out); b.reads(spare, out) }
            Sum::Call(name, all) if name == "where" => { all[0].reads(spare, out); let mut own = Vec::new(); all[1].reads(spare, &mut own); out.extend(own.into_iter().filter(|(p, _)| p[0] != "item")) }
            Sum::Call(name, all) => for a in all { a.reads(spare || ["either", "has"].contains(&name.as_str()), out) },
        }
    }
}

pub fn empty(v: &Value) -> bool { match v { Value::Null => true, Value::String(s) => s.trim().is_empty(), Value::Array(a) => a.is_empty(), _ => false } }

/// Text with {{sums}} in it, in parts.
pub fn parts(text: &str) -> Result<Vec<Result<String, Sum>>, String> {
    let (mut out, mut rest) = (Vec::new(), text);
    while let Some(i) = rest.find("{{") {
        let end = rest[i..].find("}}").ok_or("A {{ has no }}.")? + i;
        if i > 0 { out.push(Ok(rest[..i].into())) }
        out.push(Err(read(&rest[i + 2..end]).map_err(|e| format!("In {}: {e}", &rest[i..end + 2]))?));
        rest = &rest[end + 2..];
    }
    if !rest.is_empty() { out.push(Ok(rest.into())) }
    Ok(out)
}

/// Fill a text in. One sum alone keeps its kind, so a number stays a number.
pub fn fill(v: &Value, known: &Map<String, Value>, today: &str) -> Result<Value, String> {
    Ok(match v {
        Value::String(s) => { let all = parts(s)?; if let [Err(one)] = &all[..] { return one.work(known, today) } let mut out = String::new(); for p in &all { match p { Ok(t) => out += t, Err(s) => out += &words(&s.work(known, today)?) } } json!(out) }
        Value::Array(a) => a.iter().map(|x| fill(x, known, today)).collect::<Result<_, _>>()?,
        Value::Object(o) => o.iter().map(|(k, x)| Ok((k.clone(), fill(x, known, today)?))).collect::<Result<Map<_, _>, String>>()?.into(),
        v => v.clone(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn work(text: &str) -> Result<Value, String> {
        let known = json!({"order": {"total": 0.3, "lines": [{"price": 0.1, "Unit Count": 3}, {"price": 19.99, "Unit Count": 2}], "date": "2024-02-28", "who": "Kestrel"}, "gone": null});
        read(text)?.work(known.as_object().unwrap(), "2026-12-22")
    }

    #[test]
    fn sums_are_exact() {
        for (text, want) in [("0.1 + 0.2 = order.total", json!(true)), ("sum(order.lines.price * order.lines.unit_count)", json!(40.28)), ("1 - 0.9 - 0.1", json!(0)), ("2 + 3 * 4 - -1", json!(15)), ("(2 + 3) * 4", json!(20)), ("10 / 4", json!(2.5)), ("2 / 3", json!(0.666666666667)), ("round(2.5)", json!(2)), ("round(3.5)", json!(4)), ("round(-2.675, 2)", json!(-2.68)), ("123456789012345678.01 + 0", json!("123456789012345678.01")), ("max(1, order.lines.price)", json!(19.99)), ("min(3, 2)", json!(2)), ("average(order.lines.unit_count)", json!(2.5)), ("order.lines.2.price", json!(19.99)), ("number(\"€ 1,250.50\")", json!(1250.5))] {
            assert_eq!(work(text), Ok(want), "{text}");
        }
        // Three tenths, a million times, is 300,000 and not 299,999.99999434.
        let many = json!({"x": vec![0.3; 1_000_000]});
        assert_eq!(read("sum(x)").unwrap().work(many.as_object().unwrap(), ""), Ok(json!(300_000)));
        assert!(work("99999999999999999999 * 99999999999999999999").is_err() && work("1 / 0").is_err());
    }

    #[test]
    fn rows_are_picked_by_a_rule_and_counted() {
        let known = json!({"all": {"rows": [{"Order #": "A", "Due": "2026-12-01", "Came": null, "Who": "Kestrel"}, {"Order #": "B", "Due": "2026-12-30", "Came": null, "Who": "Kestrel"}, {"Order #": "C", "Due": "2026-12-01", "Came": "2026-12-02", "Who": "Nord"}, {"Order #": "D", "Due": "2026-12-02", "Came": null, "Who": "Nord"}, {"Order #": "E", "Due": "2026-11-02", "Came": null, "Who": "Kestrel"}]}, "limit": {"days": 21}});
        let work = |t: &str| read(t).unwrap().work(known.as_object().unwrap(), "2026-12-22");
        let late = "where(all.rows, not has(item.came) and item.due < today())";
        assert_eq!(work(&format!("count({late})")), Ok(json!(3)));
        assert_eq!(work("tally(all.rows.who)"), Ok(json!("Kestrel 3, Nord 2")));
        assert_eq!(work("join(all.rows.order__, \"\")"), Ok(json!("ABCDE"))); // Any sign in a column's name is written as _.
        assert_eq!(work("count(where(all.rows, days(item.due, today()) = limit.days))"), Ok(json!(2)));
        assert!(work("where(all.rows, item.who)").is_err());
        // Only the list and what the rule needs from outside count as read. The row itself doesn't.
        let mut reads = vec![]; read("where(all.rows, item.due < limit.days)").unwrap().reads(false, &mut reads);
        assert_eq!(reads.iter().map(|r| r.0.join(".")).collect::<Vec<_>>(), ["all.rows", "limit.days"]);
    }

    #[test]
    fn words_and_dates() {
        for (text, want) in [("lower(order.who) = \"kestrel\" and not no", json!(true)), ("contains(order.who, \"est\")", json!(true)), ("days(order.date, \"2024-03-01\")", json!(2)), ("days(\"1970-01-01\", today())", json!(20809)), ("has(gone.x)", json!(false)), ("either(gone, order.who)", json!("Kestrel")), ("count(order.lines)", json!(2)), ("\"No. \" + 5", json!("No. 5")), ("if(order.total > 1, \"a\", \"b\")", json!("b"))] {
            assert_eq!(work(text), Ok(want), "{text}");
        }
        for bad in ["gone > 1", "order.who * 2", "days(\"2023-02-29\", today())", "1 +", "(1", "1 2", "foo(1)", "sum()", "\"a", "1 & 2", "order.lines.price + 1 > 2 and yes"] { assert!(work(bad).is_err(), "{bad}") }
        assert!(read(&"(".repeat(1000)).is_err());
        let known = json!({"a": {"n": 2, "t": "x"}});
        let f = |v: Value| fill(&v, known.as_object().unwrap(), "").unwrap();
        assert_eq!(f(json!({"q": "{{a.n}}", "s": "{{a.n}} of {{a.t}}", "l": ["{{a.t}}"]})), json!({"q": 2, "s": "2 of x", "l": ["x"]}));
    }
}

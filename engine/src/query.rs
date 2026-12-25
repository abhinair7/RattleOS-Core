//! A query that a model or a person wrote, read piece by piece and held against the tables before anything runs.
//!
//! Small models know SQL far better than any form of our own, so they write SQL. But nothing they write is run as it stands. What can't be
//! read here isn't run at all. What can is written anew from its pieces: only SELECT, only tables and columns that are there and that an AI
//! may see. On the way each piece is checked for what models get wrong most: a value that no row has, a name, day or number that nobody
//! said, two tables put together by columns that have nothing to do with each other, and a sum that counts a row twice.

use crate::base::{Base, quote};
use crate::own;
use crate::sqlite::Cell;
use crate::tied::Tie;
use serde_json::{Value, json};
use std::collections::BTreeSet;

type Res<T> = Result<T, String>;

#[derive(Clone, Debug, PartialEq)]
enum Tok { Word(String), Name(String), Text(String), Num(String), Sign(&'static str), End }

const SIGNS: [&str; 20] = ["<>", "!=", "<=", ">=", "==", "||", "::", "(", ")", ",", "=", "<", ">", "+", "-", "*", "/", "%", ".", ";"];
/// Words that can't be a name without quotes, since something else begins with them.
const TAKEN: &str = " select from where group having order limit offset join left right inner outer full cross natural on using union except intersect as and or not in is null like between exists case when then else end distinct all asc desc by with over ";
const DEEP: usize = 40;

fn cut(text: &str) -> Res<Vec<Tok>> {
    let (c, mut i, mut out): (Vec<char>, usize, Vec<Tok>) = (text.chars().collect(), 0, vec![]);
    while i < c.len() {
        let rest = |k: usize| c.get(i + k).copied().unwrap_or(' ');
        if c[i].is_whitespace() { i += 1; continue }
        if c[i] == '-' && rest(1) == '-' { while i < c.len() && c[i] != '\n' { i += 1 } continue }
        if c[i] == '/' && rest(1) == '*' { i += 2; while i < c.len() && !(c[i] == '*' && c.get(i + 1) == Some(&'/')) { i += 1 } i += 2; continue }
        if let Some(end) = match c[i] { '\'' => Some('\''), '"' => Some('"'), '`' => Some('`'), '[' => Some(']'), '\u{2018}' => Some('\u{2019}'), _ => None } {
            let (open, mut said) = (c[i], String::new());
            i += 1;
            loop {
                match c.get(i) {
                    None => return Err(format!("A {end} is missing.")),
                    Some(x) if *x == end && end != ']' && c.get(i + 1) == Some(&end) => { said.push(end); i += 2 }
                    Some(x) if *x == end => { i += 1; break }
                    Some(x) => { said.push(*x); i += 1 }
                }
            }
            out.push(if open == '\'' || open == '\u{2018}' { Tok::Text(said) } else { Tok::Name(said) });
        } else if c[i].is_ascii_digit() || c[i] == '.' && rest(1).is_ascii_digit() {
            let from = i;
            while i < c.len() && (c[i].is_ascii_digit() || c[i] == '.') { i += 1 }
            let said: String = c[from..i].iter().collect();
            said.parse::<f64>().map_err(|_| format!("{said} isn't a number."))?;
            out.push(Tok::Num(said));
        } else if c[i].is_alphabetic() || c[i] == '_' {
            let from = i;
            while i < c.len() && (c[i].is_alphanumeric() || c[i] == '_') { i += 1 }
            out.push(Tok::Word(c[from..i].iter().collect()));
        } else {
            let two: String = c[i..(i + 2).min(c.len())].iter().collect();
            let sign = SIGNS.iter().find(|s| **s == two).or_else(|| SIGNS.iter().find(|s| s.len() == 1 && s.starts_with(c[i]))).ok_or_else(|| format!("“{}” can't stand in a query.", c[i]))?;
            i += sign.len();
            out.push(Tok::Sign(sign));
        }
        if out.len() > 2000 { return Err("That query is too long.".into()) }
    }
    Ok(out)
}

#[derive(Clone, Debug)]
enum Ex {
    Num(String), Text(String), Null, Col(Option<String>, String, bool), Star,
    Un(&'static str, Box<Ex>), Bin(&'static str, Box<Ex>, Box<Ex>),
    Between(Box<Ex>, Box<Ex>, Box<Ex>, bool), Among(Box<Ex>, Vec<Ex>, bool), Within(Box<Ex>, Box<Query>, bool), Exists(Box<Query>, bool), Empty(Box<Ex>, bool),
    Case(Option<Box<Ex>>, Vec<(Ex, Ex)>, Option<Box<Ex>>), Call(String, bool, Vec<Ex>), Sub(Box<Query>),
    /// So many days, months or years, which stand after a plus or a minus.
    Span(i64, &'static str),
}

#[derive(Clone, Debug)]
enum Of { Named(String), Query(Box<Query>) }
#[derive(Clone, Debug)]
struct Source { of: Of, alias: Option<String>, left: bool, on: Option<Ex>, using: Vec<String> }
#[derive(Clone, Debug, Default)]
struct Query { with: Vec<(String, Query)>, distinct: bool, items: Vec<(Ex, Option<String>)>, from: Vec<Source>, only: Option<Ex>, group: Vec<Ex>, having: Option<Ex>, order: Vec<(Ex, bool)>, limit: Option<i64>, skip: i64, more: Vec<(&'static str, Query)> }

const NOTHING: &str = "This condition compares fixed values with each other, and no column. If no column holds what the question is about, it can't be answered from these tables.";
struct Read { toks: Vec<Tok>, at: usize, deep: usize }

impl Read {
    fn see(&self, k: usize) -> &Tok { self.toks.get(self.at + k).unwrap_or(&Tok::End) }
    fn is(&self, word: &str) -> bool { matches!(self.see(0), Tok::Word(w) if w.eq_ignore_ascii_case(word)) }
    fn then(&self, k: usize, word: &str) -> bool { matches!(self.see(k), Tok::Word(w) if w.eq_ignore_ascii_case(word)) }
    fn take(&mut self, word: &str) -> bool { let yes = self.is(word); self.at += usize::from(yes); yes }
    fn sign(&mut self, sign: &str) -> bool { let yes = matches!(self.see(0), Tok::Sign(s) if *s == sign); self.at += usize::from(yes); yes }
    fn need(&mut self, sign: &str) -> Res<()> { if self.sign(sign) { Ok(()) } else { Err(format!("{sign} is missing {}.", self.here())) } }
    fn word(&mut self, word: &str) -> Res<()> { if self.take(word) { Ok(()) } else { Err(format!("{} is missing {}.", word.to_uppercase(), self.here())) } }
    fn here(&self) -> String {
        match self.see(0) { Tok::End => "at the end".into(), Tok::Word(w) | Tok::Name(w) | Tok::Num(w) => format!("before {w}"), Tok::Text(t) => format!("before '{t}'"), Tok::Sign(s) => format!("before {s}") }
    }
    fn name(&mut self) -> Option<String> {
        let said = match self.see(0) { Tok::Word(w) if !TAKEN.contains(&format!(" {} ", w.to_lowercase())) => w.clone(), Tok::Name(n) => n.clone(), _ => return None };
        self.at += 1;
        Some(said)
    }

    fn query(&mut self) -> Res<Query> {
        self.deep += 1;
        if self.deep > DEEP { return Err("That query is too deep.".into()) }
        let mut with = vec![];
        if self.take("with") {
            if self.is("recursive") { return Err("A query that calls itself isn't read.".into()) }
            loop {
                let name = self.name().ok_or_else(|| format!("A name is missing {}.", self.here()))?;
                self.word("as")?;
                self.need("(")?;
                with.push((name, self.query()?));
                self.need(")")?;
                if !self.sign(",") { break }
            }
        }
        let mut q = self.select()?;
        q.with = with;
        while let Some(op) = ["union", "except", "intersect"].into_iter().find(|w| self.is(w)) {
            self.at += 1;
            let op = if op == "union" && self.take("all") { "union all" } else { op };
            q.more.push((op, self.select()?));
        }
        if self.take("order") {
            self.word("by")?;
            loop {
                let e = self.or()?;
                let down = self.take("desc") || { self.take("asc"); false };
                if self.take("nulls") && !self.take("last") { self.take("first"); }
                q.order.push((e, down));
                if !self.sign(",") { break }
            }
        }
        if self.take("limit") {
            let n = |r: &mut Read| match r.see(0).clone() { Tok::Num(n) => { r.at += 1; n.parse::<i64>().map_err(|_| format!("LIMIT {n} isn't a whole number.")) } _ => Err("After LIMIT stands a number.".to_string()) };
            q.limit = Some(n(self)?);
            if self.take("offset") { q.skip = n(self)? } else if self.sign(",") { q.skip = q.limit.unwrap_or(0); q.limit = Some(n(self)?) }
        }
        self.deep -= 1;
        Ok(q)
    }

    fn select(&mut self) -> Res<Query> {
        if self.sign("(") { let q = self.query()?; self.need(")")?; return Ok(q) }
        if !self.take("select") { return Err(format!("Only SELECT can be asked. SELECT is missing {}.", self.here())) }
        let mut q = Query { distinct: self.take("distinct"), ..Query::default() };
        self.take("all");
        loop {
            let e = if self.sign("*") { Ex::Star } else { self.or()? };
            let alias = if self.take("as") { Some(self.name().or_else(|| if let Tok::Text(t) = self.see(0).clone() { self.at += 1; Some(t) } else { None }).ok_or_else(|| format!("A name is missing {}.", self.here()))?) } else { self.name() };
            q.items.push((e, alias));
            if !self.sign(",") { break }
        }
        if self.take("from") {
            q.from.push(self.source(false)?);
            loop {
                if self.sign(",") { let s = self.source(false)?; q.from.push(s); continue }
                let (left, any) = if self.take("left") { self.take("outer"); (true, true) } else if self.take("inner") || self.take("cross") { (false, true) } else { (false, false) };
                if self.is("right") || self.is("full") || self.is("natural") { return Err("Use JOIN or LEFT JOIN with ON.".into()) }
                if !self.take("join") { if any { return Err(format!("JOIN is missing {}.", self.here())) } break }
                let mut s = self.source(left)?;
                if self.take("on") { s.on = Some(self.or()?) }
                else if self.take("using") { self.need("(")?; loop { s.using.push(self.name().ok_or("A column is missing after USING.")?); if !self.sign(",") { break } } self.need(")")? }
                q.from.push(s);
            }
        }
        if self.take("where") { q.only = Some(self.or()?) }
        if self.take("group") { self.word("by")?; loop { q.group.push(self.or()?); if !self.sign(",") { break } } }
        if self.take("having") { q.having = Some(self.or()?) }
        Ok(q)
    }

    fn source(&mut self, left: bool) -> Res<Source> {
        let of = if self.sign("(") { let q = self.query()?; self.need(")")?; Of::Query(Box::new(q)) } else { Of::Named(self.name().ok_or_else(|| format!("The name of a table is missing {}.", self.here()))?) };
        self.take("as");
        Ok(Source { of, alias: self.name(), left, on: None, using: vec![] })
    }

    fn or(&mut self) -> Res<Ex> {
        self.deep += 1;
        if self.deep > DEEP { return Err("That query is too deep.".into()) }
        let mut a = self.and()?;
        while self.take("or") { a = Ex::Bin("OR", Box::new(a), Box::new(self.and()?)) }
        self.deep -= 1;
        Ok(a)
    }
    fn and(&mut self) -> Res<Ex> { let mut a = self.not()?; while self.take("and") { a = Ex::Bin("AND", Box::new(a), Box::new(self.not()?)) } Ok(a) }
    fn not(&mut self) -> Res<Ex> {
        if self.is("not") && !self.then(1, "exists") {
            self.at += 1;
            self.deep += 1;
            if self.deep > DEEP { return Err("That query is too deep.".into()) }
            let e = self.not()?;
            self.deep -= 1;
            return Ok(Ex::Un("NOT", Box::new(e)));
        }
        self.held()
    }

    /// A comparison, or just a value.
    fn held(&mut self) -> Res<Ex> {
        let mut a = self.sum()?;
        loop {
            if let Some(op) = [("=", "="), ("==", "="), ("<>", "<>"), ("!=", "<>"), ("<=", "<="), (">=", ">="), ("<", "<"), (">", ">")].into_iter().find(|o| self.sign(o.0)) { a = Ex::Bin(op.1, Box::new(a), Box::new(self.sum()?)); continue }
            if self.take("is") {
                let not = self.take("not");
                if self.take("null") { a = Ex::Empty(Box::new(a), not) } else { a = Ex::Bin(if not { "<>" } else { "=" }, Box::new(a), Box::new(self.sum()?)) }
                continue;
            }
            if self.take("isnull") { a = Ex::Empty(Box::new(a), false); continue }
            if self.take("notnull") { a = Ex::Empty(Box::new(a), true); continue }
            let not = self.is("not") && ["in", "like", "ilike", "between"].iter().any(|w| self.then(1, w));
            self.at += usize::from(not);
            if self.take("between") { let low = self.sum()?; self.word("and")?; a = Ex::Between(Box::new(a), Box::new(low), Box::new(self.sum()?), not); continue }
            if self.take("like") || self.take("ilike") { a = Ex::Bin(if not { "NOT LIKE" } else { "LIKE" }, Box::new(a), Box::new(self.sum()?)); continue }
            if self.take("in") {
                self.need("(")?;
                if self.is("select") || self.is("with") { let q = self.query()?; self.need(")")?; a = Ex::Within(Box::new(a), Box::new(q), not); continue }
                let mut all = vec![];
                loop { all.push(self.or()?); if !self.sign(",") { break } }
                self.need(")")?;
                a = Ex::Among(Box::new(a), all, not);
                continue;
            }
            return Ok(a);
        }
    }
    fn sum(&mut self) -> Res<Ex> { let mut a = self.product()?; while let Some(op) = ["+", "-", "||"].into_iter().find(|s| self.sign(s)) { a = Ex::Bin(op, Box::new(a), Box::new(self.product()?)) } Ok(a) }
    fn product(&mut self) -> Res<Ex> { let mut a = self.one()?; while let Some(op) = ["*", "/", "%"].into_iter().find(|s| self.sign(s)) { a = Ex::Bin(op, Box::new(a), Box::new(self.one()?)) } Ok(a) }

    fn one(&mut self) -> Res<Ex> {
        if self.sign("-") { return Ok(match self.one()? { Ex::Num(n) => Ex::Num(match n.strip_prefix('-') { Some(n) => n.into(), None => format!("-{n}") }), e => Ex::Un("-", Box::new(e)) }) }
        if self.sign("+") { return self.one() }
        let mut e = self.plain()?;
        // "x::date", as PostgreSQL writes it.
        while self.sign("::") { let kind = self.name().ok_or("After :: stands a kind.")?; e = Ex::Call(format!("cast {}", kind.to_lowercase()), false, vec![e]) }
        Ok(e)
    }
    fn plain(&mut self) -> Res<Ex> {
        if self.sign("(") {
            if self.is("select") || self.is("with") { let q = self.query()?; self.need(")")?; return Ok(Ex::Sub(Box::new(q))) }
            let e = self.or()?;
            self.need(")")?;
            return Ok(e);
        }
        let not = self.is("not") && self.then(1, "exists");
        self.at += usize::from(not);
        if self.is("exists") && *self.see(1) == Tok::Sign("(") { self.at += 2; let q = self.query()?; self.need(")")?; return Ok(Ex::Exists(Box::new(q), not)) }
        if self.take("case") {
            let of = if self.is("when") { None } else { Some(Box::new(self.or()?)) };
            let mut ways = vec![];
            while self.take("when") { let when = self.or()?; self.word("then")?; ways.push((when, self.or()?)) }
            let other = if self.take("else") { Some(Box::new(self.or()?)) } else { None };
            self.word("end")?;
            if ways.is_empty() { return Err("CASE needs WHEN.".into()) }
            return Ok(Ex::Case(of, ways, other));
        }
        match self.see(0).clone() {
            Tok::Num(n) => { self.at += 1; Ok(Ex::Num(n)) }
            Tok::Text(t) => { self.at += 1; Ok(Ex::Text(t)) }
            Tok::Word(w) if w.eq_ignore_ascii_case("null") => { self.at += 1; Ok(Ex::Null) }
            Tok::Word(w) if ["true", "false"].contains(&w.to_lowercase().as_str()) && *self.see(1) != Tok::Sign(".") => { self.at += 1; Ok(Ex::Num(if w.eq_ignore_ascii_case("true") { "1" } else { "0" }.into())) }
            Tok::Word(w) if ["current_date", "current_timestamp"].contains(&w.to_lowercase().as_str()) => { self.at += 1; if self.sign("(") { self.need(")")? } Ok(Ex::Call("date".into(), false, vec![Ex::Text("now".into())])) }
            Tok::Word(w) if w.eq_ignore_ascii_case("interval") && matches!(self.see(1), Tok::Text(_) | Tok::Num(_)) => {
                self.at += 1;
                let mut said = match self.see(0).clone() { Tok::Text(t) | Tok::Num(t) => t, _ => String::new() };
                self.at += 1;
                if !said.contains(' ') { said = format!("{said} {}", self.name().unwrap_or_default()) }
                let (n, unit) = steps(&said).ok_or_else(|| format!("INTERVAL '{said}' isn't clear."))?;
                Ok(Ex::Span(n, unit))
            }
            Tok::Word(_) | Tok::Name(_) => {
                let quoted = matches!(self.see(0), Tok::Name(_));
                if let (Tok::Word(w), Tok::Sign("(")) = (self.see(0).clone(), self.see(1).clone()) { self.at += 2; return self.call(&w.to_lowercase()) }
                let first = self.name().ok_or_else(|| format!("Something is missing {}.", self.here()))?;
                if self.sign(".") {
                    if self.sign("*") { return Ok(Ex::Col(Some(first), "*".into(), false)) }
                    // After a point even "order" is a column.
                    let name = match self.see(0).clone() { Tok::Word(w) | Tok::Name(w) => { self.at += 1; w } _ => return Err(format!("A column of {first} is missing {}.", self.here())) };
                    return Ok(Ex::Col(Some(first), name, false));
                }
                Ok(Ex::Col(None, first, quoted))
            }
            _ => Err(format!("Something is missing {}.", self.here())),
        }
    }
    fn call(&mut self, name: &str) -> Res<Ex> {
        if name == "cast" {
            let e = self.or()?;
            self.word("as")?;
            let kind = self.name().ok_or("CAST needs a kind.")?;
            if self.sign("(") { while !self.sign(")") { if *self.see(0) == Tok::End { return Err(") is missing at the end.".into()) } self.at += 1 } }
            self.take("precision");
            self.need(")")?;
            return Ok(Ex::Call(format!("cast {}", kind.to_lowercase()), false, vec![e]));
        }
        if name == "extract" {
            let part = self.name().ok_or("EXTRACT needs a part of the date.")?.to_lowercase();
            self.word("from")?;
            let e = self.or()?;
            self.need(")")?;
            return Ok(Ex::Call(part, false, vec![e]));
        }
        let distinct = self.take("distinct");
        let mut all = vec![];
        if self.sign("*") { all.push(Ex::Star) } else if *self.see(0) != Tok::Sign(")") { loop { all.push(self.or()?); if !self.sign(",") { break } } }
        self.need(")")?;
        if self.is("over") || self.is("filter") { return Err(format!("{} isn't read here. Use GROUP BY, ORDER BY with LIMIT, or a query in brackets.", if self.is("over") { "OVER" } else { "FILTER" })) }
        Ok(Ex::Call(name.into(), distinct, all))
    }
}

/// "-30 days" is thirty days back.
fn steps(text: &str) -> Option<(i64, &'static str)> {
    let mut w = text.split_whitespace();
    let n: i64 = w.next()?.parse().ok().filter(|n: &i64| n.abs() < 100_000)?;
    let (unit, times) = match w.next()?.to_lowercase().trim_end_matches('s') { "day" => ("days", 1), "week" => ("days", 7), "month" => ("months", 1), "quarter" => ("months", 3), "year" => ("years", 1), _ => return None };
    if w.next().is_some() { return None }
    Some((n * times, unit))
}

fn parse(text: &str) -> Res<Query> {
    let mut toks = cut(text)?;
    while toks.last() == Some(&Tok::Sign(";")) { toks.pop(); }
    if toks.contains(&Tok::Sign(";")) { return Err("Write one SELECT, not several statements.".into()) }
    let mut r = Read { toks, at: 0, deep: 0 };
    let q = r.query()?;
    if r.at < r.toks.len() { return Err(format!("This can't be read from {} on.", r.here().replace("before ", ""))) }
    Ok(q)
}

/// The name that a model gets to see and to write: load_board for "Load Board", and truck_no for "Truck #". A small model forgets quotes.
pub fn easy(name: &str) -> String {
    let mut out = String::new();
    for c in name.replace('#', " no ").replace('$', " usd ").replace('%', " pct ").to_lowercase().chars() { if c.is_alphanumeric() { out.push(c) } else if !out.ends_with('_') && !out.is_empty() { out.push('_') } }
    let mut out = out.trim_end_matches('_').to_string();
    if out.is_empty() || out.starts_with(|c: char| c.is_ascii_digit()) { out = format!("n_{out}") }
    if TAKEN.contains(&format!(" {out} ")) { out.push('_') }
    out
}
fn alike(said: &str, name: &str) -> bool { said.eq_ignore_ascii_case(name) || easy(said) == easy(name) }

/// A column as one part of the query sees it.
#[derive(Clone, Debug)]
struct Col { says: String, sql: String, kind: String, home: Option<(usize, usize)>, plain: String }
/// What stands after FROM: a table, or another query. `keys` are the columns of which no two rows have the same.
#[derive(Clone, Debug)]
struct Src { names: Vec<String>, cols: Vec<Col>, keys: Vec<Vec<usize>>, table: Option<usize>, left: bool, row: Option<String>, plain: String, body: String }
#[derive(Default, Clone)]
struct Level { from: Vec<Src>, same: Vec<((usize, usize), (usize, usize))>, set: Vec<(usize, usize)>, alias: Vec<(String, Out)>, none: BTreeSet<usize> }

/// A piece of the query, written anew: how it stands there, what it holds, how a person would say it, and which rows it is about.
#[derive(Clone, Debug, Default)]
struct Out { sql: String, kind: String, plain: String, of: BTreeSet<usize>, bare: Vec<(usize, usize)>, home: Option<(usize, usize)>, at: Option<(usize, usize)>, summed: bool }
impl Out {
    fn new(sql: impl Into<String>, kind: &str, plain: impl Into<String>) -> Out { Out { sql: sql.into(), kind: kind.into(), plain: plain.into(), ..Out::default() } }
    fn with(mut self, parts: &[&Out]) -> Out { for p in parts { self.of.extend(&p.of); self.bare.extend(&p.bare); self.summed |= p.summed } self }
    fn is(&self, kinds: &[&str]) -> bool { kinds.contains(&self.kind.as_str()) }
}
/// What is known before any row is looked at.
#[derive(Clone, Debug, PartialEq)]
enum Fixed { Num(f64), Text(String), Day(i64), Null }

struct Walk<'a> {
    base: &'a Base, ties: &'a [Tie], today: i64, server: bool,
    /// The times and numbers of the question, if a model wrote the query. A person means what they write.
    said: Option<(Vec<(Vec<i64>, String)>, Vec<f64>, Vec<String>)>, question: &'a str, strict: bool, late: bool,
    with: Vec<(String, Src)>, levels: Vec<Level>, notes: Vec<String>, tables: BTreeSet<usize>, columns: BTreeSet<(usize, usize)>, values: Vec<String>, put: Vec<(usize, (usize, usize), String)>, used: BTreeSet<usize>, readings: BTreeSet<(usize, usize)>, made: usize,
}

const ADDED: [&str; 5] = ["sum", "total", "avg", "min", "max"];

fn both(e: &Ex, out: &mut Vec<Ex>) { match e { Ex::Bin("AND", a, b) => { both(a, out); both(b, out) } e => out.push(e.clone()) } }
fn all(terms: Vec<Ex>) -> Option<Ex> { terms.into_iter().reduce(|a, b| Ex::Bin("AND", Box::new(a), Box::new(b))) }
/// Everything that stands inside a piece, but not inside a query of its own.
fn inside(e: &Ex, see: &mut dyn FnMut(&Ex)) {
    see(e);
    match e {
        Ex::Un(_, a) | Ex::Empty(a, _) | Ex::Within(a, _, _) => inside(a, see),
        Ex::Bin(_, a, b) => { inside(a, see); inside(b, see) }
        Ex::Between(a, b, c, _) => { inside(a, see); inside(b, see); inside(c, see) }
        Ex::Among(a, all, _) => { inside(a, see); all.iter().for_each(|x| inside(x, see)) }
        Ex::Case(of, ways, other) => { if let Some(x) = of { inside(x, see) } for (a, b) in ways { inside(a, see); inside(b, see) } if let Some(x) = other { inside(x, see) } }
        Ex::Call(_, _, all) => all.iter().for_each(|x| inside(x, see)),
        _ => {}
    }
}
fn adds(e: &Ex) -> bool { let mut yes = false; inside(e, &mut |x| if let Ex::Call(n, _, _) = x { yes |= ADDED.contains(&n.as_str()) || n == "count" || n == "group_concat" }); yes }
/// The last look before a query runs: outside of quotes there is no remark and no second statement, however it came about.
fn whole(sql: &str) -> Res<()> {
    let (mut quote, mut last) = (None, ' ');
    for c in sql.chars() {
        match quote {
            Some(q) => if c == q { quote = None }, // A doubled quote closes and opens again.
            None if c == '\'' || c == '"' => quote = Some(c),
            None if c == ';' || c == '\0' || (last == '-' && c == '-') || (last == '/' && c == '*') => return Err("That query can't be written safely.".into()),
            None => {}
        }
        last = if quote.is_some() { ' ' } else { c };
    }
    if quote.is_some() { Err("That query can't be written safely.".into()) } else { Ok(()) }
}
fn text(s: &str) -> String { format!("'{}'", s.replace('\'', "''")) }
fn day(n: i64) -> String { crate::supply::date(n) }
fn plainly(name: &str) -> String { let s = name.replace('_', " "); let s = s.trim(); let mut c = s.chars(); c.next().map_or(String::new(), |f| f.to_uppercase().collect::<String>() + c.as_str()) }

/// A day, moved as SQLite does it: '-1 month', 'start of month', '+30 days'. Only the end of a month stays the end of a month.
fn moved(mut d: i64, by: &str) -> Option<i64> {
    let low = by.trim().to_lowercase();
    if ["localtime", "utc", "start of day", "auto", ""].contains(&low.as_str()) { return Some(d) }
    let (y, m, _) = crate::ask::civil(d);
    match low.as_str() { "start of month" => return Some(crate::ask::first(y, m)), "start of year" => return Some(crate::ask::first(y, 1)), _ => {} }
    if let Some(n) = low.strip_prefix("weekday ") { let n: i64 = n.parse().ok().filter(|n| (0..7).contains(n))?; while (d + 4).rem_euclid(7) != n { d += 1 } return Some(d) }
    let (n, unit) = steps(&low)?;
    Some(stepped(d, n, unit))
}
fn stepped(d: i64, n: i64, unit: &str) -> i64 {
    if unit == "days" { return d + n }
    let (y, m, on) = crate::ask::civil(d);
    let months = y * 12 + m - 1 + if unit == "years" { n * 12 } else { n };
    let (y, m) = (months.div_euclid(12), months.rem_euclid(12) + 1);
    let (from, next) = (crate::ask::first(y, m), if m == 12 { crate::ask::first(y + 1, 1) } else { crate::ask::first(y, m + 1) });
    (from + on - 1).min(next - 1)
}
/// Which part of a date a pattern of strftime takes: where it begins and how long it is.
fn part(pattern: &str) -> Option<(usize, usize, &'static str)> { Some(match pattern { "%Y-%m-%d" | "%F" => (1, 10, "date"), "%Y-%m" => (1, 7, "month"), "%Y" => (1, 4, "text"), "%m" => (6, 2, "text"), "%d" => (9, 2, "text"), _ => return None }) }

impl<'a> Walk<'a> {
    fn alias(&mut self, said: Option<&str>, table: &str) -> String {
        let taken: Vec<String> = self.levels.iter().flat_map(|l| l.from.iter().flat_map(|s| s.names.first().cloned())).collect();
        let first = said.map_or_else(|| table.to_string(), String::from);
        if said.is_some() || !taken.iter().any(|t| t.eq_ignore_ascii_case(&first)) { return first }
        self.made += 1;
        format!("{first}_{}", self.made)
    }

    /// Whether no two rows have the same in this column.
    fn once(&self, t: usize, c: usize) -> bool {
        if self.ties.iter().any(|x| (x.to, x.key) == (t, c)) { return true }
        let (name, column) = (quote(&self.base.tables[t].name), quote(&self.base.tables[t].columns[c].name));
        self.base.db.count(&format!("SELECT CASE WHEN count({column}) = count(DISTINCT {column}) THEN 1 ELSE 0 END FROM {name}"), &[]) == Ok(1)
    }

    /// The tables that are reached from the rows of this one without any row coming up twice.
    fn reached(level: &Level, from: usize) -> BTreeSet<usize> {
        let mut out = BTreeSet::from([from]);
        loop {
            let more: Vec<usize> = (0..level.from.len()).filter(|s| !out.contains(s) && level.from[*s].keys.iter().any(|key| key.iter().all(|k|
                level.set.contains(&(*s, *k)) || level.same.iter().any(|(a, b)| *a == (*s, *k) && out.contains(&b.0) || *b == (*s, *k) && out.contains(&a.0))))).collect();
            if more.is_empty() { out.extend(&level.none); return out }
            out.extend(more);
        }
    }
    fn whole(level: &Level, s: usize) -> bool { Self::reached(level, s).len() == level.from.len() }

    fn column(&self, whose: Option<&str>, name: &str) -> Res<Option<(usize, usize, usize)>> {
        for (l, level) in self.levels.iter().enumerate().rev() {
            if let Some(whose) = whose {
                let Some(s) = level.from.iter().position(|s| s.names.iter().any(|n| alike(whose, n))) else { continue };
                if let Some(c) = level.from[s].cols.iter().position(|c| alike(name, &c.says)) { return Ok(Some((l, s, c))) }
                return Err(format!("{whose} has no column {name}.{} It has: {}.", self.elsewhere(name), level.from[s].cols.iter().map(|c| c.says.as_str()).collect::<Vec<_>>().join(", ")));
            }
            let found: Vec<(usize, usize)> = level.from.iter().enumerate().filter_map(|(s, x)| x.cols.iter().position(|c| alike(name, &c.says)).map(|c| (s, c))).collect();
            match found[..] {
                [] => continue,
                [(s, c)] => return Ok(Some((l, s, c))),
                [(s, c), ..] => {
                    // The same thing on both sides of a join.
                    if found[1..].iter().all(|o| level.same.iter().any(|(a, b)| (*a, *b) == ((s, c), *o) || (*b, *a) == ((s, c), *o))) { return Ok(Some((l, s, c))) }
                    return Err(format!("{name} is in {}. Write which one is meant, such as {}.{name}.", found.iter().map(|f| level.from[f.0].names[0].as_str()).collect::<Vec<_>>().join(" and in "), level.from[s].names[0]));
                }
            }
        }
        match whose { Some(whose) => Err(format!("There is no {whose} in FROM or JOIN here.")), None => Ok(None) }
    }
    fn elsewhere(&self, name: &str) -> String {
        let of: Vec<String> = self.base.tables.iter().filter(|t| t.columns.iter().any(|c| alike(name, &c.name))).map(|t| easy(&t.name)).collect();
        if of.is_empty() { String::new() } else { format!(" {name} is in {}.", of.join(" and in ")) }
    }

    fn take(&mut self, l: usize, s: usize, c: usize) -> Out {
        let (deep, col) = (l + 1 < self.levels.len(), self.levels[l].from[s].cols[c].clone());
        if let Some(h) = col.home { self.columns.insert(h); }
        let sql = format!("{}.{}", self.named(&self.levels[l].from[s].names[0]), col.sql);
        let sql = if self.server && self.levels[l].from[s].table.is_some() { match col.kind.as_str() { "date" => format!("CAST({sql} AS TEXT)"), "yes" => format!("CAST({sql} AS INTEGER)"), _ => sql } } else { sql };
        Out { sql, kind: col.kind, plain: col.plain, of: if deep { BTreeSet::new() } else { BTreeSet::from([s]) }, bare: if deep { vec![] } else { vec![(s, c)] }, home: col.home, at: if deep { None } else { Some((s, c)) }, summed: false }
    }
    fn named(&self, alias: &str) -> String { if easy(alias) == alias { alias.to_string() } else { quote(alias) } }

    /// What is the same for every row: a value, today, or a day so many days before it.
    fn fixed(&self, e: &Ex) -> Option<Fixed> {
        Some(match e {
            Ex::Num(n) => Fixed::Num(n.parse().ok()?),
            Ex::Text(t) => crate::base::days(t.get(..10).filter(|_| t.len() == 10 || t.get(10..11) == Some(" ")).unwrap_or("")).map_or_else(|| Fixed::Text(t.clone()), Fixed::Day),
            Ex::Null => Fixed::Null,
            Ex::Un("-", a) => if let Fixed::Num(n) = self.fixed(a)? { Fixed::Num(-n) } else { return None },
            Ex::Bin(op, a, b) => {
                let first = self.fixed(a)?;
                if let (Fixed::Day(d), Ex::Span(n, unit)) = (&first, &**b) { return Some(Fixed::Day(stepped(*d, if *op == "-" { -n } else { *n }, unit))) }
                match (first, *op, self.fixed(b)?) {
                    (Fixed::Num(a), "+", Fixed::Num(b)) => Fixed::Num(a + b), (Fixed::Num(a), "-", Fixed::Num(b)) => Fixed::Num(a - b), (Fixed::Num(a), "*", Fixed::Num(b)) => Fixed::Num(a * b),
                    (Fixed::Num(a), "/", Fixed::Num(b)) if b != 0.0 => Fixed::Num(a / b), (Fixed::Day(a), "-", Fixed::Day(b)) => Fixed::Num((a - b) as f64),
                    (Fixed::Day(a), "+", Fixed::Num(b)) => Fixed::Day(a + b as i64), (Fixed::Day(a), "-", Fixed::Num(b)) => Fixed::Day(a - b as i64), _ => return None,
                }
            }
            Ex::Call(name, _, args) => match name.as_str() {
                "now" | "getdate" | "curdate" | "today" if args.is_empty() => Fixed::Day(self.today),
                "date" | "datetime" | "cast date" => self.moment(args)?,
                "strftime" => { let (Some(Ex::Text(f)), Fixed::Day(d)) = (args.first(), self.moment(&args[1.min(args.len())..])?) else { return None }; let p = part(f)?; let d = day(d); if p.2 == "date" { Fixed::Day(crate::base::days(&d)?) } else { Fixed::Text(d[p.0 - 1..p.0 - 1 + p.1].into()) } }
                _ => return None,
            },
            _ => return None,
        })
    }
    fn moment(&self, args: &[Ex]) -> Option<Fixed> {
        let Some(first) = args.first() else { return Some(Fixed::Day(self.today)) };
        let mut d = match first { Ex::Text(t) if t.eq_ignore_ascii_case("now") || t.eq_ignore_ascii_case("today") => self.today, e => if let Fixed::Day(d) = self.fixed(e)? { d } else { return None } };
        for by in &args[1..] { let Ex::Text(by) = by else { return None }; d = moved(d, by)? }
        Some(Fixed::Day(d))
    }

    /// A day in the query has to be one that the question names, or today. A model makes one up now and then.
    fn told(&mut self, d: i64) -> Res<()> { self.day_of(d, "", None) }
    fn day_of(&mut self, d: i64, op: &str, column: Option<(usize, usize)>) -> Res<()> {
        let Some((times, _, _)) = &self.said else { return Ok(()) };
        if d.abs_diff(self.today) <= 1 { return Ok(()) }
        let spoken: Vec<String> = times.iter().filter(|t| !t.0.is_empty()).map(|t| { let t0 = &t.0[..t.0.len().min(2)]; let (a, b) = (t0.iter().min().unwrap(), t0.iter().max().unwrap()); format!("“{}” is {}", t.1, if a == b { format!("'{}'", day(*a)) } else { format!("'{}' to '{}'", day(*a), day(*b)) }) }).collect();
        // November begins on the 1st. The day after its last one can only stand behind "before". "The last 90 days" may begin a day sooner or later.
        let fits = |t: &(Vec<i64>, String), k: usize, e: i64| e == d || op.is_empty() && e.abs_diff(d) <= 1 || e.abs_diff(d) == 1 && ["days", "weeks", "months", "years"].iter().any(|u| t.1.contains(u)) || op == "<" && d == e + 1 && (k % 2 == 1 || t.0.len() == 1) || op == ">" && d == e - 1 && k % 2 == 0;
        if let Some((i, k)) = times.iter().enumerate().find_map(|(i, t)| (0..t.0.len()).find(|k| fits(t, *k, t.0[*k])).map(|k| (i, k))) {
            // One that is still to come is only meant where a row lies that far ahead.
            if k > 1 && let Some((t, c)) = column {
                let (name, from) = (quote(&self.base.tables[t].columns[c].name), quote(&self.base.tables[t].name));
                let there = times[i].0.iter().skip(2).min().copied().unwrap_or(d);
                if self.base.db.count(&format!("SELECT count(*) FROM {from} WHERE CAST({name} AS TEXT) >= ?"), &[Cell::Text(day(there))])? == 0 { return Err(format!("In the question, {}. No row lies as far ahead as {}.", spoken[i.min(spoken.len() - 1)], day(d))) }
            }
            self.used.insert(i);
            // "November" is the one that was or the one that comes, but not from the one to the other.
            self.readings.insert((i, k / 2));
            if self.readings.contains(&(i, 0)) && self.readings.contains(&(i, 1)) { return Err(format!("In the question, {}, and nothing until {}.", spoken[i.min(spoken.len() - 1)], day(d))) }
            return Ok(());
        }
        Err(format!("The question doesn't name the day {}.{}", day(d), if spoken.is_empty() { " It names no time at all.".into() } else { format!(" In it, {}.", spoken.join(", and ")) }))
    }
    fn counted(&self, n: f64) -> Res<()> {
        let Some((times, numbers, _)) = &self.said else { return Ok(()) };
        if n.abs() <= 1.0 || numbers.iter().any(|m| [1.0, 100.0, 0.01, 7.0, 24.0, 60.0, 30.0, 12.0, 365.0].iter().any(|f| (m * f - n).abs() < 1e-6)) || times.iter().any(|t| t.0.iter().any(|d| (self.today - d).abs_diff(n as i64) <= 1)) { return Ok(()) }
        Err(format!("The question doesn't say {n}."))
    }

    /// What stands beside a column has to be something that the column can hold.
    fn value(&mut self, beside: &Out, e: &Ex, op: &str) -> Res<Out> {
        // Models write "Boston" where they mean 'Boston'. That only holds beside a column, or the name of a column that isn't there would become a text.
        let meant = if let Ex::Col(None, n, true) = e && self.column(None, n)?.is_none() && !self.levels.last().is_some_and(|l| l.alias.iter().any(|a| a.0.eq_ignore_ascii_case(n))) { Some(Ex::Text(n.clone())) } else { None };
        let e = meant.as_ref().unwrap_or(e);
        let like = op.contains("LIKE");
        let fixed = self.fixed(e);
        let Some(fixed) = fixed else { return self.walk(e) };
        let plain = |v: &str| Out::new(text(v), &beside.kind, v);
        match (beside.kind.as_str(), &fixed) {
            (_, Fixed::Null) => Ok(Out::new("NULL", "", "empty")),
            ("yes", v) => {
                let yes = match v { Fixed::Num(n) => *n != 0.0, Fixed::Text(t) => crate::base::truth(t).ok_or_else(|| format!("{} is 1 or 0, not '{t}'.", beside.plain))?, _ => return Err(format!("{} is 1 or 0.", beside.plain)) };
                Ok(Out::new(if yes { "1" } else { "0" }, "yes", if yes { "yes" } else { "no" }))
            }
            ("date", Fixed::Day(d)) => { self.day_of(*d, op, beside.home)?; Ok(Out::new(text(&day(*d)), "date", crate::ask::say(*d, self.today))) }
            ("date", Fixed::Text(t)) if like => { self.months(t.trim_matches('%'))?; Ok(plain(t)) }
            ("date", v) => Err(format!("{} is a date, such as '{}', and can't be compared with {}.", beside.plain, day(self.today), match v { Fixed::Text(t) => format!("'{t}'"), Fixed::Num(n) => n.to_string(), _ => String::new() })),
            ("calendar", Fixed::Num(n)) => {
                let n = *n as i64;
                let is = |d: i64| { let (y, m, on) = crate::ask::civil(d); [y, m, on].contains(&n) };
                let i = self.said.as_ref().and_then(|(times, _, _)| times.iter().position(|t| t.0.iter().any(|d| is(*d))));
                if let Some(i) = i { self.used.insert(i); } else if self.said.is_some() && !is(self.today) { return Err(format!("The question doesn't name {n}.")) }
                Ok(Out::new(n.to_string(), "calendar", n.to_string()))
            }
            ("month", Fixed::Day(d)) => Err(format!("{} is a month such as '{}', and '{}' is a day. Compare the month with '{}', or the date itself with the day.", beside.plain, &day(self.today)[..7], day(*d), &day(*d)[..7])),
            ("month", Fixed::Text(t)) => { self.months(t)?; Ok(Out::new(text(t), "month", t.as_str())) }
            ("whole" | "number", Fixed::Text(t)) => { let n: f64 = t.replace([',', '$'], "").parse().map_err(|_| format!("{} is a number and can't be compared with '{t}'.", beside.plain))?; self.counted(n)?; Ok(Out::new(n.to_string(), "number", n.to_string())) }
            ("whole" | "number", Fixed::Num(n)) if *n == 0.0 && op == "=" && self.strict && !self.none() => Err(format!("The question doesn't say that {} is 0.", beside.plain)),
            ("whole" | "number", Fixed::Num(n)) => { self.counted(*n)?; Ok(Out::new(n.to_string(), if n.fract() == 0.0 { "whole" } else { "number" }, n.to_string())) }
            ("text" | "choice", v) => {
                let said = match v { Fixed::Text(t) => t.clone(), Fixed::Num(n) => n.to_string(), Fixed::Day(d) => day(*d), Fixed::Null => String::new() };
                let Some((t, c)) = beside.home else {
                    if said.len() == 7 && said.as_bytes()[4] == b'-' && said.chars().all(|c| c.is_ascii_digit() || c == '-') { self.months(&said)? }
                    return Ok(plain(&said));
                };
                let found = self.there(t, c, &said, like)?;
                if !self.notes.last().is_some_and(|n| n.ends_with(&format!(" is {}.", found.trim_matches('%')))) { self.values.push(found.trim_matches('%').to_string()) }
                Ok(Out::new(text(&found), "text", found.trim_matches('%')))
            }
            _ => self.walk(e),
        }
    }
    /// "2026-11" has to be a month that the question names.
    fn months(&mut self, said: &str) -> Res<()> {
        let Some((times, _, _)) = &self.said else { return Ok(()) };
        let of: Vec<usize> = (0..times.len()).filter(|&i| { let t = &times[i]; t.0.iter().any(|d| day(*d).starts_with(said)) || matches!(t.0[..], [a, b] if day(a) <= said.to_string() && said.to_string() <= day(b)) }).collect();
        if !of.is_empty() || day(self.today).starts_with(said) { self.used.extend(of); return Ok(()) }
        Err(format!("The question doesn't name {said}."))
    }

    /// A value as the column has it: "Shipped" for "shipped". One that no row has can't be meant, unless a person said it.
    fn there(&mut self, t: usize, c: usize, said: &str, like: bool) -> Res<String> {
        let (table, column) = (&self.base.tables[t], &self.base.tables[t].columns[c]);
        let (name, from) = (quote(&column.name), quote(&table.name));
        // "IN" is a state, and not the word "in".
        let known = |words: &str| self.said.as_ref().is_none_or(|(_, _, question)| if words.chars().count() < 4 { self.question.split(|c: char| !c.is_alphanumeric()).any(|w| w == words) } else { own::as_said(words, self.question) && own::roots(words).iter().any(|w| question.iter().any(|q| own::same(q, w))) });
        let unasked = |v: &str| format!("The question doesn't say '{v}'. Leave that condition out, unless the question means it in other words.");
        if like {
            let bare = said.trim_matches('%');
            if self.base.db.count(&format!("SELECT count(*) FROM {from} WHERE lower({name}) LIKE lower(?)"), &[Cell::Text(said.into())])? > 0 {
                return if known(bare) || !self.strict && self.few(t, c)?.is_some() { Ok(said.into()) } else { Err(unasked(bare)) };
            }
        } else {
            let same = self.base.db.all(&format!("SELECT DISTINCT {name} FROM {from} WHERE lower({name}) = lower(?) LIMIT 2"), &[Cell::Text(said.into())])?;
            if let Some(Cell::Text(v)) = same.first().and_then(|r| r.first()) {
                let v = if same.iter().any(|r| r[0] == Cell::Text(said.into())) { said.to_string() } else { v.clone() };
                return if known(&v) || !self.strict && self.few(t, c)?.is_some() { Ok(v) } else { Err(unasked(&v)) };
            }
        }
        let bare = said.trim_matches('%').to_string();
        let every = self.base.db.all(&format!("SELECT DISTINCT {name} FROM {from} WHERE {name} IS NOT NULL LIMIT 3000"), &[])?;
        let every: Vec<String> = every.into_iter().filter_map(|r| if let Some(Cell::Text(s)) = r.into_iter().next() { Some(s) } else { None }).collect();
        let roots = own::roots(&bare);
        let near: Vec<&String> = every.iter().filter(|v| { let v = own::roots(v); !roots.is_empty() && (roots.iter().all(|r| v.iter().any(|x| own::same(x, r))) || !v.is_empty() && v.iter().all(|r| roots.iter().any(|x| own::same(x, r)))) }).collect();
        if let [one] = near[..] { return Ok(if like { format!("%{one}%") } else { one.clone() }) }
        let here = format!("{}.{}", easy(&table.name), easy(&column.name));
        // The question may ask for one that isn't there. Then no row is the right answer, and it is said.
        let own = self.said.as_ref().is_some_and(|(_, _, question)| !roots.is_empty() && roots.iter().all(|w| question.iter().any(|q| own::same(q, w))));
        let elsewhere = self.holds(&bare)?;
        if !elsewhere.is_empty() { return Err(format!("No row has '{bare}' in {here}. It is a value of {}.", elsewhere.join(" and of "))) }
        if self.said.is_none() || own && !(self.strict && self.few(t, c)?.is_some()) { self.notes.push(format!("No {} is {bare}.", column.name)); return Ok(said.into()) }
        Err(format!("No row has '{bare}' in {here}. {}", if !near.is_empty() { format!("There is {}.", near.iter().take(5).map(|v| format!("'{v}'")).collect::<Vec<_>>().join(", ")) } else { match self.few(t, c)? { Some(all) => format!("It is one of: {}.", all.iter().map(|v| format!("'{v}'")).collect::<Vec<_>>().join(", ")), None => format!("There are values such as '{}'.", every.first().cloned().unwrap_or_default()) } }))
    }
    /// All values of a column that has only a few.
    fn few(&self, t: usize, c: usize) -> Res<Option<Vec<String>>> {
        let (table, column) = (&self.base.tables[t], &self.base.tables[t].columns[c]);
        let found = self.base.db.all(&format!("SELECT DISTINCT {0} FROM {1} WHERE {0} IS NOT NULL LIMIT 13", quote(&column.name), quote(&table.name)), &[])?;
        Ok(Some(found).filter(|f| f.len() <= 12).map(|f| f.into_iter().filter_map(|r| if let Some(Cell::Text(s)) = r.into_iter().next() { Some(s) } else { None }).collect()))
    }
    /// The other columns that hold this very value.
    fn holds(&self, said: &str) -> Res<Vec<String>> {
        let mut out = vec![];
        for t in &self.base.tables { for c in t.columns.iter().filter(|c| ["text", "choice"].contains(&c.kind.as_str())) {
            if out.len() < 3 && self.base.db.count(&format!("SELECT count(*) FROM {} WHERE lower({}) = lower(?)", quote(&t.name), quote(&c.name)), &[Cell::Text(said.into())])? > 0 { out.push(format!("{}.{}", easy(&t.name), easy(&c.name))) }
        } }
        Ok(out)
    }
}

impl Walk<'_> {
    fn list(&mut self, parts: &[Ex]) -> Res<Vec<Out>> { parts.iter().map(|x| self.walk(x)).collect() }

    fn walk(&mut self, e: &Ex) -> Res<Out> {
        if !matches!(e, Ex::Num(_) | Ex::Text(_)) { match self.fixed(e) {
            Some(Fixed::Day(d)) => { self.told(d)?; return Ok(Out::new(text(&day(d)), "date", crate::ask::say(d, self.today))) }
            Some(Fixed::Text(t)) => return Ok(Out::new(text(&t), "text", t)),
            Some(Fixed::Num(n)) => return Ok(Out::new(n.to_string(), if n.fract() == 0.0 { "whole" } else { "number" }, n.to_string())),
            _ => {}
        } }
        Ok(match e {
            Ex::Num(n) => Out::new(n.clone(), if n.contains('.') { "number" } else { "whole" }, n.clone()),
            Ex::Text(t) => match crate::base::days(t) { Some(d) => { self.told(d)?; Out::new(text(t), "date", crate::ask::say(d, self.today)) } None => Out::new(text(t), "text", t.clone()) },
            Ex::Null => Out::new("NULL", "", "nothing"),
            Ex::Star => return Err("* can only stand alone or in count(*).".into()),
            Ex::Span(..) => return Err("INTERVAL can only be added to a date.".into()),
            Ex::Col(whose, name, _) => match self.column(whose.as_deref(), name)? {
                Some((l, s, c)) => self.take(l, s, c),
                None => {
                    if whose.is_none() { if let Some(o) = self.levels.last().and_then(|l| l.alias.iter().find(|a| a.0.eq_ignore_ascii_case(name))) { return Ok(o.1.clone()) } }
                    return Err(format!("There is no column {name} here.{} The tables of this query have: {}.", self.elsewhere(name), self.levels.last().map_or(String::new(), |l| l.from.iter().map(|s| format!("{} ({})", s.names[0], s.cols.iter().map(|c| c.says.as_str()).collect::<Vec<_>>().join(", "))).collect::<Vec<_>>().join(" and "))));
                }
            },
            Ex::Un("NOT", a) => { let a = self.truth(a)?; Out::new(format!("NOT ({})", a.sql), "yes", format!("not ({})", a.plain)).with(&[&a]) }
            Ex::Un(op, a) => { let a = self.walk(a)?; Out::new(format!("{op}({})", a.sql), &a.kind, format!("minus {}", a.plain)).with(&[&a]) }
            Ex::Bin(op @ ("AND" | "OR"), a, b) => {
                let (a, b) = (self.truth(a)?, self.truth(b)?);
                let wrap = |x: &Out, e: &Ex| if *op == "AND" && matches!(e, Ex::Bin("OR", ..)) { (format!("({})", x.sql), format!("({})", x.plain)) } else { (x.sql.clone(), x.plain.clone()) };
                let Ex::Bin(_, x, y) = e else { unreachable!() };
                let ((s, p), (t, q)) = (wrap(&a, x), wrap(&b, y));
                Out::new(format!("{s} {op} {t}"), "yes", format!("{p} {} {q}", op.to_lowercase())).with(&[&a, &b])
            }
            Ex::Bin(op @ ("=" | "<>" | "<" | ">" | "<=" | ">=" | "LIKE" | "NOT LIKE"), a, b) => self.compared(op, a, b)?,
            Ex::Bin(op, a, b) => self.reckoned(op, a, b)?,
            Ex::Empty(a, not) => { let a = self.walk(a)?; if *not { self.needed(&a, false)? } Out::new(format!("{} IS {}NULL", a.sql, if *not { "NOT " } else { "" }), "yes", format!("{} is {}", a.plain, if *not { "filled in" } else { "empty" })).with(&[&a]) }
            Ex::Between(a, low, high, _) if [a, low, high].iter().all(|e| self.fixed(e).is_some()) => return Err(NOTHING.into()),
            Ex::Between(a, low, high, not) => {
                let a = self.walk(a)?;
                if let (Some(Fixed::Day(x)), Some(Fixed::Day(y))) = (self.fixed(low), self.fixed(high)) && x > y { return Err(format!("Nothing lies between {} and {}: the first day is the later one.", day(x), day(y))) }
                let (low, high) = (self.value(&a, low, ">=")?, self.value(&a, high, "<=")?);
                Out::new(format!("{} {}BETWEEN {} AND {}", a.sql, if *not { "NOT " } else { "" }, low.sql, high.sql), "yes", format!("{} is {}from {} to {}", a.plain, if *not { "not " } else { "" }, low.plain, high.plain)).with(&[&a, &low, &high])
            }
            Ex::Among(a, all, not) => {
                let a = self.walk(a)?;
                let all: Vec<Out> = all.iter().map(|x| self.value(&a, x, "=")).collect::<Res<_>>()?;
                let said: Vec<&str> = all.iter().map(|x| x.plain.as_str()).collect();
                Out::new(format!("{} {}IN ({})", a.sql, if *not { "NOT " } else { "" }, all.iter().map(|x| x.sql.as_str()).collect::<Vec<_>>().join(", ")), "yes", format!("{} is {}{}", a.plain, if *not { "neither " } else { "" }, said.join(if *not { " nor " } else { " or " }))).with(&[&a]).with(&all.iter().collect::<Vec<_>>())
            }
            Ex::Within(a, q, not) => {
                let a = self.walk(a)?;
                let (sql, src) = self.query(q)?;
                let [one] = &src.cols[..] else { return Err("A query after IN gives one column.".into()) };
                self.joined(&a, one.home)?;
                // One empty place in the list, and NOT IN finds nothing at all.
                let sql = if *not { format!("SELECT * FROM ({sql}) AS held WHERE {} IS NOT NULL", one.sql) } else { sql };
                Out::new(format!("{} {}IN ({sql})", a.sql, if *not { "NOT " } else { "" }), "yes", format!("{} is {}among {}", a.plain, if *not { "not " } else { "" }, src.plain)).with(&[&a])
            }
            Ex::Exists(q, not) => {
                let (sql, src) = self.query(q)?;
                Out::new(format!("{}EXISTS ({sql})", if *not { "NOT " } else { "" }), "yes", format!("there {} {}", if *not { "is nothing in" } else { "is something in" }, src.plain))
            }
            Ex::Sub(q) => {
                let (sql, src) = self.query(q)?;
                let [one] = &src.cols[..] else { return Err("A query that stands for a value gives one column.".into()) };
                if !src.keys.iter().any(Vec::is_empty) { return Err("A query that stands for a value gives one row. Use IN, or add an aggregate.".into()) }
                Out::new(format!("({sql})"), &one.kind.clone(), format!("({})", src.plain))
            }
            Ex::Case(of, ways, other) => {
                let of = of.as_ref().map(|x| self.walk(x)).transpose()?;
                let (mut sql, mut parts, mut said) = (String::from("CASE"), vec![], vec![]);
                if let Some(o) = &of { sql += &format!(" {}", o.sql); parts.push(o.clone()) }
                for (when, then) in ways {
                    let w = match &of { Some(o) => { let o = o.clone(); self.value(&o, when, "=")? } None => self.truth(when)? };
                    let t = self.walk(then)?;
                    sql += &format!(" WHEN {} THEN {}", w.sql, t.sql);
                    said.push(format!("{} if {}", t.plain, w.plain));
                    parts.push(w);
                    parts.push(t);
                }
                if let Some(x) = other { let o = self.walk(x)?; sql += &format!(" ELSE {}", o.sql); parts.push(o) }
                let kind = parts.iter().skip(usize::from(of.is_some()) + 1).step_by(2).map(|p| p.kind.clone()).find(|k| !k.is_empty()).unwrap_or_default();
                Out::new(sql + " END", &kind, said.join(", ")).with(&parts.iter().collect::<Vec<_>>())
            }
            Ex::Call(name, distinct, args) => self.called(name, *distinct, args)?,
        })
    }

    /// A condition. "WHERE hazmat" means that it is so.
    fn truth(&mut self, e: &Ex) -> Res<Out> {
        let o = self.walk(e)?;
        if o.is(&["yes"]) && matches!(e, Ex::Col(..)) { let sql = format!("{} = 1", o.sql); return Ok(Out { sql, plain: format!("{} is yes", o.plain), ..o }) }
        Ok(o)
    }

    fn compared(&mut self, op: &str, a: &Ex, b: &Ex) -> Res<Out> {
        // The column first, so that what stands beside it is read as what the column holds.
        let (fa, fb) = (self.fixed(a).is_some(), self.fixed(b).is_some());
        if fa && fb { return Err(NOTHING.into()) }
        if fa && !fb && !op.contains("LIKE") { return self.compared(match op { "<" => ">", ">" => "<", "<=" => ">=", ">=" => "<=", o => o }, b, a) }
        // Nothing is ever equal to an empty place.
        if matches!(self.fixed(b), Some(Fixed::Null)) || matches!(b, Ex::Text(t) if t.is_empty()) { return self.walk(&Ex::Empty(Box::new(a.clone()), op != "=")) }
        let x = self.walk(a)?;
        let y = self.value(&x, b, op)?;
        if op == "=" && matches!((a, b), (Ex::Col(..), Ex::Col(..))) && x.home.map(|h| h.0) != y.home.map(|h| h.0) { self.joined(&x, y.home)? }
        let kinds = [x.kind.as_str(), y.kind.as_str()];
        let texts = |k: &str| ["text", "choice"].contains(&k);
        if fb == fa && kinds.iter().any(|k| *k == "date") && kinds.iter().any(|k| ["whole", "number"].contains(k)) { return Err(format!("{} and {} can't be compared: one is a date, the other a number.", x.plain, y.plain)) }
        let dates = x.is(&["date", "month"]);
        self.late |= x.kind == "date" && ["<", ">", "<=", ">="].contains(&op) && (y.kind == "date" && !fb && !fa || matches!(self.fixed(b), Some(Fixed::Day(d)) if d == self.today && op.starts_with('<')));
        if fb && let Some(both) = x.home.and_then(|c| self.either(c)) { return Err(format!("“{both}” takes both, so leave out the condition on {}.", x.plain)) }
        // "Still not checked off" can be Completed = 0 in other words.
        if fb && op == "=" && x.kind == "yes" && !(y.sql == "0" && self.denied("").is_some()) { self.needed(&x, true)? }
        if fb && op == "=" && y.is(&["text"]) && let Some(h) = x.home { self.twofold(h, &y.plain)? }
        if self.strict && ["=", "<>"].contains(&op) && y.is(&["text"]) && fb && let Some(too) = self.counts_too(&y.plain) { return Err(format!("“{too}” means that those count as well, and not only those. Leave out the condition on {}.", x.plain)) }
        if self.strict && op == "=" && y.is(&["text"]) && fb && self.levels.len() == 1 && self.left_out(&y.plain) { return Err(format!("The question leaves '{0}' out, and this takes only those. Write <> '{0}'.", y.plain)) }
        let said = match op { "=" => "is", "<>" => "is not", "LIKE" => "has", "NOT LIKE" => "doesn't have", "<" => if dates { "is before" } else { "is under" }, ">" => if dates { "is after" } else { "is over" }, "<=" => if dates { "is up to" } else { "is at most" }, _ => if dates { "is from" } else { "is at least" } };
        // Text on one side and a number on the other, such as truck 114.
        let sql = if self.server && op == "LIKE" { format!("{} ILIKE {}", x.sql, y.sql) } else if self.server && op == "NOT LIKE" { format!("{} NOT ILIKE {}", x.sql, y.sql) }
            else if texts(kinds[0]) != texts(kinds[1]) && !kinds.contains(&"") && !fb && kinds.iter().any(|k| ["whole", "number"].contains(k)) { format!("CAST({} AS TEXT) {op} CAST({} AS TEXT)", x.sql, y.sql) } else { format!("{} {op} {}", x.sql, y.sql) };
        Ok(Out::new(sql, "yes", format!("{} {said} {}{}", x.plain, y.plain, if dates && op == ">=" { " on" } else { "" })).with(&[&x, &y]))
    }

    /// "Employment matters" is one condition. A model likes to put the word on every column that has such a value.
    fn twofold(&mut self, at: (usize, usize), value: &str) -> Res<()> {
        let level = self.levels.len();
        if self.strict && let Some((_, words, _)) = self.said.as_ref().map(|(a, b, c)| (a, c, b)) {
            let is = own::roots(value);
            let often = |w: &[String]| if is.is_empty() || w.len() < is.len() { 0 } else { w.windows(is.len()).filter(|p| p.iter().zip(&is).all(|(a, b)| own::same(a, b))).count() };
            if often(words) < 2 && let Some((_, other, _)) = self.put.iter().find(|(l, o, v)| *l == level && *o != at && v.eq_ignore_ascii_case(value)) {
                let name = |(t, c): (usize, usize)| format!("{}.{}", easy(&self.base.tables[t].name), easy(&self.base.tables[t].columns[c].name));
                return Err(format!("The question says '{value}' once, and this asks for it in both {} and {}. Keep only the one that the question is about.", name(*other), name(at)));
            }
        }
        self.put.push((level, at, value.to_string()));
        Ok(())
    }
    /// Two tables belong together by the columns that name the same thing, and by no others.
    fn joined(&self, a: &Out, b: Option<(usize, usize)>) -> Res<()> {
        let (Some(a), Some(b)) = (a.home, b) else { return Ok(()) };
        let leads = |x: (usize, usize)| self.ties.iter().filter(move |t| (t.from, t.by) == x).map(|t| (t.to, t.key)).chain([x]).collect::<Vec<_>>();
        if leads(a).iter().any(|x| leads(b).contains(x)) { return Ok(()) }
        let name = |x: (usize, usize)| format!("{}.{}", easy(&self.base.tables[x.0].name), easy(&self.base.tables[x.0].columns[x.1].name));
        let way = self.way(a.0, b.0);
        if a.0 == b.0 || way.is_empty() { return Ok(()) } // Nothing better is known.
        // The warehouse of the stock and the one that an order goes to, both North or South, are the same without a table of warehouses.
        if let (Some(one), Some(two)) = (self.few(a.0, a.1)?, self.few(b.0, b.1)?) {
            let both = one.iter().filter(|v| two.iter().any(|w| w.eq_ignore_ascii_case(v))).count();
            if both > 1 && both * 2 >= one.len().max(two.len()) { return Ok(()) }
        }
        Err(format!("{} and {} don't name the same thing. {way}", name(a), name(b)))
    }
    /// How one table is reached from another: straight, or over others between them.
    fn way(&self, a: usize, b: usize) -> String {
        let name = |t: usize, c: usize| format!("{}.{}", easy(&self.base.tables[t].name), easy(&self.base.tables[t].columns[c].name));
        let (mut ways, mut seen) = (vec![(a, vec![])], BTreeSet::from([a]));
        while !ways.is_empty() {
            let mut next = vec![];
            for (at, way) in ways {
                if at == b { return format!("Join by {}.", way.join(" and ")) }
                for t in self.ties {
                    let (to, said) = if t.from == at { (t.to, format!("{} = {}", name(t.from, t.by), name(t.to, t.key))) } else if t.to == at { (t.from, format!("{} = {}", name(t.to, t.key), name(t.from, t.by))) } else { continue };
                    if to == b || seen.insert(to) { let mut w = way.clone(); w.push(said); next.push((to, w)) }
                }
            }
            if next.iter().all(|n| n.1.len() > 4) { break }
            ways = next;
        }
        String::new()
    }

    fn reckoned(&mut self, op: &str, a: &Ex, b: &Ex) -> Res<Out> {
        if let Ex::Span(n, unit) = b { return self.later(a, if op == "-" { -n } else { *n }, unit) }
        let (x, y) = (self.walk(a)?, self.walk(b)?);
        // One date minus another is a number of days. SQLite itself would take the year from the year.
        if op == "-" && x.is(&["date"]) && y.is(&["date"]) { return Ok(self.apart(&x, &y)) }
        if x.is(&["date"]) && let Some(Fixed::Num(n)) = self.fixed(b) && ["+", "-"].contains(&op) { return self.later(a, if op == "-" { -n } else { n } as i64, "days") }
        if op == "*" && x.summed && y.summed { return Err(format!("This multiplies two totals, {} and {}. Join the tables and put the condition in WHERE, so that only one figure is added up.", x.plain, y.plain)) }
        if op == "||" { return Ok(Out::new(format!("({} || {})", x.sql, y.sql), "text", format!("{} {}", x.plain, y.plain)).with(&[&x, &y])) }
        if let Some(wrong) = [&x, &y].into_iter().find(|o| o.is(&["text", "choice", "date", "month"])) { return Err(format!("{} isn't a number.", wrong.plain)) }
        let whole = |o: &Out| o.is(&["whole", "yes"]);
        let said = match op { "+" => "plus", "-" => "minus", "*" => "times", "/" => "divided by", _ => "modulo" };
        // 1 / 2 is a half, and not 0 as between two whole numbers in SQL.
        let first = if op == "/" && whole(&x) && whole(&y) { format!("CAST({} AS DOUBLE PRECISION)", x.sql) } else { x.sql.clone() };
        let second = if op == "/" && self.server { format!("nullif({}, 0)", y.sql) } else { y.sql.clone() };
        let wrap = |s: String, e: &Ex, right: bool| if matches!(e, Ex::Bin(o, ..) if right || ["+", "-"].contains(o)) && !s.starts_with("CAST(") { format!("({s})") } else { s };
        Ok(Out::new(format!("{} {op} {}", wrap(first, a, false), wrap(second, b, true)), if op != "/" && whole(&x) && whole(&y) { "whole" } else { "number" }, format!("{} {said} {}", x.plain, y.plain)).with(&[&x, &y]))
    }
    /// Whether a word of the question means none.
    fn none(&self) -> bool {
        self.said.is_none() || self.question.to_lowercase().split(|c: char| !c.is_alphanumeric()).any(|w| ["0", "zero", "no", "none", "nothing", "without", "never", "not", "t", "any", "anything", "out", "nobody", "free"].contains(&w))
    }
    /// The word that says "not" in the question, if nothing in the query stands for it: "still not checked off".
    fn denied(&self, sql: &str) -> Option<String> {
        if ["<>", "NOT ", "IS NULL", "= 0", "EXCEPT", " - "].iter().any(|n| sql.contains(n)) { return None }
        let q = self.question.to_lowercase().replace('\u{2019}', "'");
        let w: Vec<&str> = q.split(|c: char| !c.is_alphanumeric() && c != '\'').filter(|w| !w.is_empty()).collect();
        let next = |i: usize| w.get(i + 1).copied().unwrap_or("");
        (0..w.len()).find(|&i| match w[i] {
            "not" => !["sure", "only", "just", "certain"].contains(&next(i)) && (i == 0 || w[i - 1] != "or"),
            "no" => !["later", "more", "less", "longer", "earlier", "matter", "idea", "fewer"].contains(&next(i)),
            "never" | "without" | "nobody" | "none" | "nothing" => true,
            x => x.ends_with("n't") && !["remember", "recall", "know", "care", "matter", "mind", "need", "find", "see"].contains(&next(i)),
        }).filter(|&i| next(i) != "already" || !sql.contains(&day(self.today))).map(|i| w[i].to_string())
    }
    /// "How much do they owe us?" asks for one figure, unless it says for whom or what: "for each customer".
    fn total(&self) -> bool {
        const PARTS: [&str; 26] = ["each", "every", "per", "by", "which", "who", "whose", "what", "apiece", "broken", "break", "split", "list", "show", "names", "their", "respective", "respectively", "and", "or", "than", "compare", "compared", "vs", "versus", "both"];
        let q = self.question.to_lowercase();
        let w: Vec<&str> = q.split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).collect();
        w.windows(2).any(|p| p[0] == "how" && ["much", "many"].contains(&p[1])) && !w.iter().any(|x| PARTS.contains(x))
    }
    /// "Rate per mile" is one figure divided by another, and "how many miles" adds them up.
    fn measured(&self, sql: &str) -> Res<()> {
        let w: Vec<String> = self.question.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).map(String::from).collect();
        let small = own::roots(crate::clue::COMMON);
        let last = |n: &str| own::roots(n).last().cloned();
        let holds = |word: &str| -> Vec<(usize, usize)> {
            let Some(r) = last(word) else { return vec![] };
            self.tables.iter().flat_map(|t| self.base.tables[*t].columns.iter().enumerate().map(move |(c, x)| (*t, c, x))).filter(|(_, _, x)| ["whole", "number"].contains(&x.kind.as_str()) && last(&easy(&x.name).replace('_', " ")).as_ref() == Some(&r)).map(|(t, c, _)| (t, c)).collect()
        };
        let called = |(t, c): (usize, usize)| format!("{}.{}", easy(&self.base.tables[t].name), easy(&self.base.tables[t].columns[c].name));
        let at = |(_, c): (usize, usize), t: usize| quote(&self.base.tables[t].columns[c].name);
        for (i, x) in w.iter().enumerate() {
            if x == "per" && i > 0 { for (a, b) in holds(&w[i - 1]).into_iter().flat_map(|a| w.get(i + 1).map_or(vec![], |n| holds(n)).into_iter().map(move |b| (a, b))).filter(|(a, b)| a.0 == b.0 && a != b) {
                let (p, q) = (at(a, a.0), at(b, b.0));
                let times = sql.split(" * ").collect::<Vec<_>>().windows(2).any(|s| { let (l, r) = (s[0].trim_end_matches(')'), s[1]); let front = |n: &str| r.split([' ', ')', ',']).next().is_some_and(|_| r.find(n).is_some_and(|k| r[..k].chars().all(|c| c.is_alphanumeric() || "._(".contains(c)))); l.ends_with(&p) && front(&q) || l.ends_with(&q) && front(&p) });
                if times { return Err(format!("“{} per {}” is {} divided by {}. Don't multiply them.", w[i - 1], w[i + 1], called(a), called(b))) }
            } }
            if x == "many" && i > 0 && w[i - 1] == "how" && sql.contains("count(") && !sql.contains("sum(") {
                for thing in w[i + 1..].iter().take_while(|n| own::roots(n).iter().all(|r| !small.contains(r))).take(3) {
                if own::roots(thing).iter().any(|r| self.base.tables.iter().any(|t| own::roots(&easy(&t.name).replace('_', " ")).contains(r))) { break }
                if let Some(c) = holds(thing).into_iter().min_by_key(|c| easy(&self.base.tables[c.0].columns[c.1].name).len()) { return Err(format!("“How many {thing}” is the sum of {}, not a count of rows. If the question means something else that no column holds, write CANNOT ANSWER: and what is missing.", called(c))) }
                }
            }
        }
        // "Matters where someone else is responsible": two columns that differ.
        if w.iter().any(|x| x == "else") && !["<>", "NOT ", "not "].iter().any(|n| sql.contains(n)) { return Err("“Else” means that two things differ. Compare them with <>.".into()) }
        Ok(())
    }
    fn apart(&self, x: &Out, y: &Out) -> Out {
        Out::new(if self.server { format!("(CAST({} AS date) - CAST({} AS date))", x.sql, y.sql) } else { format!("(julianday({}) - julianday({}))", x.sql, y.sql) }, "whole", format!("the days from {} to {}", y.plain, x.plain)).with(&[x, y])
    }
    fn later(&mut self, a: &Ex, n: i64, unit: &str) -> Res<Out> {
        self.counted(n as f64)?;
        let x = self.walk(a)?;
        if !x.is(&["date"]) { return Err(format!("{} isn't a date.", x.plain)) }
        Ok(Out::new(if self.server { format!("CAST(CAST(CAST({} AS date) + interval '{n} {unit}' AS date) AS TEXT)", x.sql) } else { format!("date({}, '{n:+} {unit}')", x.sql) }, "date", format!("{} {unit} {} {}", n.abs(), if n < 0 { "before" } else { "after" }, x.plain)).with(&[&x]))
    }

    fn called(&mut self, name: &str, distinct: bool, args: &[Ex]) -> Res<Out> {
        if ADDED.contains(&name) || name == "count" || name == "group_concat" || name == "string_agg" { return self.added(name, distinct, args) }
        let need = |n: std::ops::RangeInclusive<usize>| if n.contains(&args.len()) { Ok(()) } else { Err(format!("{name} takes {} values, not {}.", n.end(), args.len())) };
        let pieces = |s: &Out, p: (usize, usize, &str)| Out::new(if p.1 == 10 { s.sql.clone() } else { format!("substr({}, {}, {})", s.sql, p.0, p.1) }, p.2, match p { (1, 10, _) => s.plain.clone(), (1, 7, _) => format!("the month of {}", s.plain), (1, 4, _) => format!("the year of {}", s.plain), (6, 2, _) => format!("the month of {}", s.plain), _ => format!("the day of {}", s.plain) }).with(&[s]);
        match name {
            "date" | "datetime" | "cast date" | "cast datetime" | "cast timestamp" => {
                let [first, by @ ..] = args else { return Err("date needs a date.".into()) };
                let mut e = self.walk(first)?;
                if !e.is(&["date"]) { return Err(format!("{} isn't a date.", e.plain)) }
                for b in by {
                    let Ex::Text(b) = b else { return Err("After the date stands a step such as '+30 days'.".into()) };
                    let low = b.to_lowercase();
                    if ["localtime", "utc", "auto"].contains(&low.as_str()) { continue }
                    if let Some((n, unit)) = steps(&low) {
                        self.counted(n as f64)?;
                        e = Out::new(if self.server { format!("CAST(CAST(CAST({} AS date) + interval '{n} {unit}' AS date) AS TEXT)", e.sql) } else { format!("date({}, '{n:+} {unit}')", e.sql) }, "date", format!("{} {unit} {} {}", n.abs(), if n < 0 { "before" } else { "after" }, e.plain)).with(&[&e]);
                    } else if low == "start of month" { e = Out::new(format!("(substr({}, 1, 7) || '-01')", e.sql), "date", format!("the first day of the month of {}", e.plain)).with(&[&e]) }
                    else if low == "start of year" { e = Out::new(format!("(substr({}, 1, 4) || '-01-01')", e.sql), "date", format!("the first day of the year of {}", e.plain)).with(&[&e]) }
                    else { return Err(format!("'{b}' isn't read here. Use steps such as '+30 days', '-1 month' or 'start of month'.")) }
                }
                Ok(e)
            }
            "strftime" => {
                let (Some(Ex::Text(f)), true) = (args.first(), args.len() > 1) else { return Err("strftime needs a pattern and a date.".into()) };
                let p = part(f).ok_or_else(|| format!("strftime('{f}') isn't read here. Use '%Y-%m', '%Y', '%m', '%d' or '%Y-%m-%d'."))?;
                let d = self.called("date", false, &args[1..])?;
                Ok(pieces(&d, p))
            }
            "year" | "month" | "day" => {
                need(1..=1)?;
                let d = self.walk(&args[0])?;
                if !d.is(&["date"]) { return Err(format!("{} isn't a date.", d.plain)) }
                let o = pieces(&d, match name { "year" => (1, 4, "calendar"), "month" => (6, 2, "calendar"), _ => (9, 2, "calendar") });
                Ok(Out { sql: format!("CAST({} AS INTEGER)", o.sql), ..o })
            }
            "date_trunc" => { need(2..=2)?; let Ex::Text(p) = &args[0] else { return Err("date_trunc needs a part such as 'month'.".into()) }; self.called("date", false, &[args[1].clone(), Ex::Text(format!("start of {}", p.to_lowercase()))]) }
            "julianday" => { need(1..=1)?; let d = self.called("date", false, args)?; Ok(Out::new(if self.server { format!("(CAST({} AS date) - DATE '2000-01-01')", d.sql) } else { format!("julianday({})", d.sql) }, "number", format!("the day of {}", d.plain)).with(&[&d])) }
            "datediff" | "date_diff" | "days_between" => { let args = if args.len() == 3 { &args[1..] } else { args }; if args.len() != 2 { return Err("Use julianday(a) - julianday(b) for the days between two dates.".into()) } let (x, y) = (self.walk(&args[0])?, self.walk(&args[1])?); Ok(self.apart(&x, &y)) }
            "coalesce" | "ifnull" | "nullif" => {
                need(2..=if name == "coalesce" { 9 } else { 2 })?;
                let first = self.walk(&args[0])?;
                let mut parts = vec![first.clone()];
                for x in &args[1..] { let o = if self.fixed(x).is_some() && first.is(&["text", "choice"]) { let Some(Fixed::Text(t)) = self.fixed(x) else { return self.walk(&args[0]) }; Out::new(text(&t), "text", t) } else { self.walk(x)? }; parts.push(o) }
                Ok(Out::new(format!("{}({})", if name == "nullif" { "nullif" } else { "coalesce" }, parts.iter().map(|p| p.sql.as_str()).collect::<Vec<_>>().join(", ")), &first.kind, first.plain.clone()).with(&parts.iter().collect::<Vec<_>>()))
            }
            "round" | "abs" => {
                need(1..=2)?;
                let (x, n) = (self.walk(&args[0])?, match args.get(1) { Some(e) => match self.fixed(e) { Some(Fixed::Num(n)) => n as i64, _ => return Err("round takes a number of places.".into()) }, None => 0 });
                if x.is(&["text", "choice", "date"]) { return Err(format!("{} isn't a number.", x.plain)) }
                let sql = match (name, self.server) { ("abs", _) => format!("abs({})", x.sql), (_, true) => format!("CAST(round(CAST({} AS numeric), {n}) AS DOUBLE PRECISION)", x.sql), _ => format!("round({}, {n})", x.sql) };
                Ok(Out::new(sql, &x.kind.clone(), x.plain.clone()).with(&[&x]))
            }
            "lower" | "upper" | "trim" | "length" => {
                need(1..=1)?;
                let x = self.walk(&args[0])?;
                Ok(Out { sql: format!("{name}({})", x.sql), kind: if name == "length" { "whole".into() } else { "text".into() }, ..x })
            }
            "substr" | "substring" | "replace" | "instr" => {
                need(2..=3)?;
                let parts = self.list(args)?;
                let to = match (name, self.server) { ("substring", _) => "substr", ("instr", true) => "strpos", (n, _) => n };
                Ok(Out::new(format!("{to}({})", parts.iter().map(|p| p.sql.as_str()).collect::<Vec<_>>().join(", ")), if name == "instr" { "whole" } else if parts[0].kind == "date" && matches!((&args[1], args.get(2)), (Ex::Num(a), Some(Ex::Num(b))) if (a == "1" || a == "0") && b == "7") { "month" } else { "part" }, format!("a part of {}", parts[0].plain)).with(&parts.iter().collect::<Vec<_>>()))
            }
            "iif" | "if" => { need(3..=3)?; self.walk(&Ex::Case(None, vec![(args[0].clone(), args[1].clone())], Some(Box::new(args[2].clone())))) }
            _ if name.starts_with("cast ") => {
                let x = self.walk(&args[0])?;
                let (kind, to) = match &name[5..] { "int" | "integer" | "bigint" | "smallint" => ("whole", "INTEGER"), "real" | "float" | "double" | "decimal" | "numeric" => ("number", "DOUBLE PRECISION"), "text" | "varchar" | "char" => ("text", "TEXT"), k => return Err(format!("CAST to {k} isn't read here.")) };
                Ok(Out { sql: format!("CAST({} AS {to})", x.sql), kind: kind.into(), at: None, home: None, ..x })
            }
            _ => Err(format!("The function {name} isn't read here. Use count, sum, avg, min, max, round, coalesce, date, strftime, julianday or CASE.")),
        }
    }

    /// A figure over many rows. Each row may count only once.
    fn added(&mut self, name: &str, distinct: bool, args: &[Ex]) -> Res<Out> {
        let level = self.levels.last().cloned().unwrap_or_default();
        let every = (0..level.from.len()).collect::<BTreeSet<_>>();
        let title = |s: usize| level.from[s].plain.clone();
        if name == "count" && matches!(args, [Ex::Star] | [] | [Ex::Num(_)]) {
            let base: Vec<usize> = every.iter().copied().filter(|s| Self::whole(&level, *s)).collect();
            let Some(&of) = base.first() else { return Err(self.twice(&level, &every, "count(*)")) };
            // A customer without any load still has one row after LEFT JOIN. Only the load's own number counts it as none.
            let sql = match &level.from[of].row { Some(id) if base.iter().all(|s| level.from[*s].left) => format!("count({}.{id})", self.named(&level.from[of].names[0])), _ => "count(*)".into() };
            return Ok(Out { sql, kind: "whole".into(), plain: format!("the number of rows in {}", title(of)), summed: true, ..Out::default() });
        }
        let [arg] = &args[..1.min(args.len())] else { return Err(format!("{name} needs a column.")) };
        if adds(arg) { return Err(format!("{name} can't stand around another aggregate. Work out the inner one in a query in brackets first.")) }
        let x = self.walk(arg)?;
        let called = match name { "avg" => "avg", "min" => "min", "max" => "max", "count" => "count", "sum" | "total" => "sum", _ => "group_concat" };
        if ["avg", "sum"].contains(&called) && x.is(&["text", "choice", "date", "month"]) { return Err(format!("{} isn't a number, so it can't be added up.", x.plain)) }
        if !distinct && !["min", "max"].contains(&called) && level.from.len() > 1 {
            // Of a CASE only what it gives counts, not what it asks.
            let mut of = x.of.clone();
            if let Ex::Case(_, ways, other) = arg { let mut then = BTreeSet::new(); for e in ways.iter().map(|w| &w.1).chain(other.iter().map(|o| &**o)) { then.extend(self.walk(e)?.of) } of = then }
            if of.is_empty() { of = every.clone() }
            if !of.iter().any(|s| Self::whole(&level, *s)) { return Err(self.twice(&level, &of, &x.plain)) }
        }
        let whole = called == "count" || x.is(&["whole", "yes"]) && called != "avg";
        let sql = match (called, self.server) { ("group_concat", true) => format!("string_agg({}CAST({} AS TEXT), ', ')", if distinct { "DISTINCT " } else { "" }, x.sql), ("group_concat", false) if !distinct => format!("group_concat({}, ', ')", x.sql), ("avg", true) => format!("avg(CAST({} AS DOUBLE PRECISION))", x.sql), _ => format!("{called}({}{})", if distinct { "DISTINCT " } else { "" }, x.sql) };
        let plain = match called { "sum" => format!("the total of {}", x.plain), "avg" => format!("the average of {}", x.plain), "min" => format!("the lowest {}", x.plain), "max" => format!("the highest {}", x.plain), "count" if distinct => format!("the number of different {}", x.plain), "count" => format!("the number of rows with {}", x.plain), _ => format!("all {}", x.plain) };
        Ok(Out { sql, kind: if ["min", "max"].contains(&called) { x.kind.clone() } else if called == "group_concat" { "text".into() } else if whole { "whole".into() } else { "number".into() }, plain, of: x.of, summed: true, ..Out::default() })
    }
    fn twice(&self, level: &Level, of: &BTreeSet<usize>, what: &str) -> String {
        let s = of.iter().next().copied().unwrap_or(0);
        let reached = Self::reached(level, s);
        let more: Vec<&str> = (0..level.from.len()).filter(|x| !reached.contains(x)).map(|x| level.from[x].names[0].as_str()).collect();
        format!("Here {what} counts a row of {} once for every row of {}. Take {} out of FROM and use EXISTS or IN, add it up in a query in brackets first, or use count(DISTINCT …).", level.from[s].names[0], more.join(" and "), more.join(" and "))
    }
}

/// What a whole SELECT comes to: how it is written, what it gives, and for the outermost one how a person would say it.
struct Made { sql: String, src: Src, wide: Option<(String, usize)>, told: Value }

/// The names of a table's columns as a model writes them, no two alike.
pub fn easies<'a>(names: impl Iterator<Item = &'a str>) -> Vec<String> {
    let mut out: Vec<String> = vec![];
    for n in names { let (first, mut said, mut k) = (easy(n), easy(n), 2); while out.contains(&said) { said = format!("{first}_{k}"); k += 1 } out.push(said) }
    out
}

impl Walk<'_> {
    fn query(&mut self, q: &Query) -> Res<(String, Src)> { self.made(q, false).map(|m| (m.sql, m.src)) }

    fn made(&mut self, q: &Query, top: bool) -> Res<Made> {
        let (before, mut head) = (self.with.len(), vec![]);
        for (name, inner) in &q.with {
            let held = std::mem::take(&mut self.levels); // It stands by itself.
            let made = self.query(inner);
            self.levels = held;
            let (sql, mut src) = made?;
            src.names = vec![name.clone()];
            head.push(format!("{} AS ({sql})", self.named(name)));
            self.with.push((name.clone(), src));
        }
        self.levels.push(Level::default());
        let made = self.select(q, top && q.more.is_empty());
        self.levels.pop();
        let mut made = made?;
        for (op, other) in &q.more {
            let (sql, src) = self.query(other)?;
            if src.cols.len() != made.src.cols.len() { return Err(format!("Both sides of {} need the same number of columns.", op.to_uppercase())) }
            made.sql += &format!(" {} {sql}", op.to_uppercase());
            made.src.keys.clear();
            made.wide = None;
        }
        if !q.more.is_empty() {
            let mut by = vec![];
            for (e, down) in &q.order {
                let at = match e { Ex::Num(n) => n.parse::<usize>().ok().filter(|n| (1..=made.src.cols.len()).contains(n)), Ex::Col(_, n, _) => made.src.cols.iter().position(|c| alike(n, &c.says)).map(|p| p + 1), _ => None };
                by.push(format!("{}{}", at.ok_or("After UNION, ORDER BY names a column of the result.")?, if *down { " DESC" } else { "" }));
            }
            if !by.is_empty() { made.sql += &format!(" ORDER BY {}", by.join(", ")) }
            if let Some(n) = q.limit { made.sql += &format!(" LIMIT {n}") }
        }
        if !head.is_empty() { let head = format!("WITH {} ", head.join(", ")); made.sql = head.clone() + &made.sql; if let Some(w) = &mut made.wide { w.0 = head + &w.0 } }
        self.with.truncate(before);
        Ok(made)
    }

    /// The tables of this SELECT, how they belong together, and what has to move for it to say what was meant.
    fn sources(&mut self, q: &mut Query) -> Res<()> {
        let mut from: Vec<Src> = vec![];
        for s in &mut q.from {
            let mut src = match &s.of {
                Of::Query(inner) => {
                    let held = self.levels.pop(); // It doesn't see the tables beside it.
                    let made = self.query(inner);
                    self.levels.extend(held);
                    let (sql, src) = made?;
                    Src { body: format!("({sql})"), ..src }
                }
                Of::Named(name) => match self.with.iter().rev().find(|w| w.0.eq_ignore_ascii_case(name)) {
                    Some(w) => Src { body: self.named(&w.0), ..w.1.clone() },
                    None => {
                        let t = self.base.tables.iter().position(|t| alike(name, &t.name)).ok_or_else(|| format!("There is no table {name}. There are: {}.", self.base.tables.iter().map(|t| easy(&t.name)).collect::<Vec<_>>().join(", ")))?;
                        self.tables.insert(t);
                        let table = &self.base.tables[t];
                        let says = easies(table.columns.iter().map(|c| c.name.as_str()));
                        let cols = table.columns.iter().zip(says).enumerate().map(|(i, (c, says))| Col { says, sql: quote(&c.name), kind: c.kind.clone(), home: Some((t, i)), plain: c.name.clone() }).collect();
                        Src { names: vec![], cols, keys: vec![], table: Some(t), left: false, row: Some("id".into()), plain: table.name.clone(), body: quote(&table.name) }
                    }
                },
            };
            let own = match &s.of { Of::Named(n) => easy(n), _ => "part".into() };
            let alias = self.alias(s.alias.as_deref(), &own);
            if from.iter().any(|f| f.names[0].eq_ignore_ascii_case(&alias)) { if s.alias.is_some() { return Err(format!("Two tables are called {alias} here.")) } return Err(format!("{own} stands here twice. Give each its own name.")) }
            src.names = vec![alias];
            if !src.names.contains(&own) { src.names.push(own) }
            src.left = s.left;
            from.push(src);
        }
        self.level().from = from;
        for i in 0..q.from.len() {
            let mut on = q.from[i].on.take();
            for name in std::mem::take(&mut q.from[i].using) {
                let level = self.levels.last().unwrap();
                let first = (0..i).find(|s| level.from[*s].cols.iter().any(|c| alike(&name, &c.says))).ok_or_else(|| format!("No table before has {name} for USING."))?;
                let col = |s: usize| Box::new(Ex::Col(Some(level.from[s].names[0].clone()), name.clone(), false));
                let term = Ex::Bin("=", col(first), col(i));
                on = Some(match on { Some(o) => Ex::Bin("AND", Box::new(o), Box::new(term)), None => term });
            }
            q.from[i].on = on;
        }
        // Which columns are the same on both sides, or have one value only.
        let mut terms = vec![];
        for e in q.from.iter().filter_map(|s| s.on.as_ref()).chain(&q.only) { both(e, &mut terms) }
        let here = self.levels.len() - 1;
        for t in &terms {
            let Ex::Bin("=", a, b) = t else { continue };
            let at = |e: &Ex| if let Ex::Col(w, n, _) = e { self.column(w.as_deref(), n).ok().flatten().filter(|x| x.0 == here).map(|x| (x.1, x.2)) } else { None };
            match (at(a), at(b)) {
                (Some(x), Some(y)) if x.0 != y.0 => self.level().same.push((x, y)),
                (Some(x), None) if self.fixed(b).is_some() || !matches!(**b, Ex::Col(..)) => self.level().set.push(x),
                (None, Some(x)) if self.fixed(a).is_some() => self.level().set.push(x),
                // A value of the query around this one is the same for all rows here.
                (Some(x), None) | (None, Some(x)) => self.level().set.push(x),
                _ => {}
            }
        }
        let level = self.levels.last().unwrap().clone();
        // A line of an order and what was received belong together by the order and the item. By the item alone, each meets those of all orders.
        if self.strict { for (a, b) in &level.same { if let (Some(ta), Some(tb)) = (level.from[a.0].table, level.from[b.0].table) && ta != tb {
            let leads = |t: usize, c: usize| self.ties.iter().find(|x| (x.from, x.by) == (t, c)).map(|x| (x.to, x.key));
            let Some(shared) = leads(ta, a.1).filter(|x| leads(tb, b.1) == Some(*x)) else { continue };
            for x in self.ties.iter().filter(|x| x.from == ta && (x.to, x.key) != shared) { for y in self.ties.iter().filter(|y| y.from == tb && (y.to, y.key) == (x.to, x.key)) {
                let (p, r) = ((a.0, x.by), (b.0, y.by));
                let fixed = |c: &(usize, usize)| level.set.contains(c);
                if level.same.iter().any(|(m, n)| (*m, *n) == (p, r) || (*n, *m) == (p, r)) || fixed(&p) && fixed(&r) { continue }
                let over = |c: (usize, usize)| level.same.iter().filter(move |(m, n)| *m == c || *n == c).map(move |(m, n)| if *m == c { *n } else { *m }).collect::<Vec<_>>();
                if over(p).iter().any(|c| over(r).contains(c)) { continue }
                let name = |(s, c): (usize, usize)| format!("{}.{}", level.from[s].names[0], level.from[s].cols[c].says);
                return Err(format!("{} and {} belong together by two columns. Add AND {} = {} to the join.", level.from[a.0].plain, level.from[b.0].plain, name(p), name(r)));
            } }
        } } }
        let mut keys = vec![];
        for (s, src) in level.from.iter().enumerate() { if let Some(t) = src.table {
            let mut of: Vec<usize> = level.same.iter().flat_map(|(a, b)| [*a, *b]).chain(level.set.iter().copied()).filter(|x| x.0 == s).map(|x| x.1).collect();
            of.sort_unstable();
            of.dedup();
            for c in of { if self.once(t, c) { keys.push((s, vec![c])) } }
        } }
        for (s, k) in keys { self.level().from[s].keys.push(k) }
        // Every table has to belong to another one.
        let level = self.levels.last().unwrap().clone();
        let mut tied = BTreeSet::from([0]);
        loop { let more: Vec<usize> = (1..level.from.len()).filter(|s| !tied.contains(s) && (level.from[*s].keys.iter().any(Vec::is_empty) || level.same.iter().any(|(a, b)| a.0 == *s && tied.contains(&b.0) || b.0 == *s && tied.contains(&a.0)))).collect(); if more.is_empty() { break } tied.extend(more) }
        if let Some(lone) = (1..level.from.len()).find(|s| !tied.contains(s)).filter(|_| !level.from[0].keys.iter().any(Vec::is_empty)) {
            let way = match (level.from[0].table, level.from[lone].table) { (Some(a), Some(b)) => self.way(a, b), _ => String::new() };
            return Err(format!("{} isn't put together with {}. {way}", level.from[lone].names[0], level.from[0].names[0]));
        }
        Ok(())
    }
    /// The words of a column's name that say what it holds. "Due Date" is about what is due.
    fn meaning(&self, (t, c): (usize, usize)) -> Vec<String> {
        let small = own::roots("date day time on at no number id name the of is");
        own::full(&self.base.tables[t].columns[c].name).into_iter().filter(|w| !small.contains(w)).collect()
    }
    /// "Due or not", "regardless of status": the question names a column to say that it doesn't matter.
    fn either(&self, c: (usize, usize)) -> Option<String> {
        self.said.as_ref().filter(|_| self.strict)?;
        let words: Vec<String> = self.question.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).map(String::from).collect();
        let is = self.meaning(c);
        let about = |w: &String| own::roots(w).iter().any(|r| is.iter().any(|m| own::same(m, r)));
        words.windows(3).find_map(|w| if w[1] == "or" && w[2] == "not" && about(&w[0]) || w[0] == "regardless" && w[1] == "of" && about(&w[2]) || w[0] == "whether" && w[1] == "or" && w[2] == "not" && words.iter().any(about) { Some(w.join(" ")) } else { None })
    }
    /// Rows without a value fall out silently, so a condition for that has to be meant.
    fn needed(&self, a: &Out, yes: bool) -> Res<()> {
        let Some(c) = a.home.filter(|_| self.strict && self.said.is_some()) else { return Ok(()) };
        if let Some(both) = self.either(c) { return Err(format!("“{both}” takes both, so leave out the condition on {}.", a.plain)) }
        let (is, words) = (self.meaning(c), own::roots(self.question));
        if is.is_empty() || words.iter().any(|w| is.iter().any(|m| own::same(m, w) || w.strip_prefix("un").is_some_and(|w| own::same(m, w)))) { return Ok(()) }
        Err(if yes { format!("The question doesn't say {}. Leave that condition out, unless the question means it in other words.", a.plain) } else { format!("The question doesn't ask for only those that have a {}. Leave out IS NOT NULL.", a.plain) })
    }
    /// "Skip cancelled ones", "not counting late fees": whether the question names a value to leave it out.
    fn left_out(&self, value: &str) -> bool {
        const NOT: [&str; 17] = ["skip", "skipping", "not", "no", "except", "excluding", "exclude", "without", "ignore", "ignoring", "dont", "don", "never", "non", "isn", "aren", "wasn"];
        let words: Vec<String> = self.question.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).map(String::from).collect();
        let is = own::roots(value);
        words.iter().enumerate().filter(|(_, w)| own::roots(w).iter().any(|r| is.iter().any(|v| own::same(v, r)))).any(|(i, _)| {
            words[i.saturating_sub(3)..i].iter().any(|w| NOT.contains(&w.as_str())) || words[i.saturating_sub(4)..i].iter().any(|w| w.starts_with("leav")) && words[i + 1..words.len().min(i + 4)].iter().any(|w| w == "out") || words[i.saturating_sub(4)..i].windows(2).any(|p| p[0].starts_with("leav") && p[1] == "out") || words[i..words.len().min(i + 5)].windows(2).any(|p| p[0].starts_with("leave") && p[1] == "out" || p[0].starts_with("don") && p[1] == "t" || p[1] == "aside")
        })
    }
    /// "Cancelled too", "including late ones": the question names a value to say that it counts as well.
    fn counts_too(&self, value: &str) -> Option<String> {
        self.said.as_ref()?;
        let words: Vec<String> = self.question.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).map(String::from).collect();
        let is = own::roots(value);
        if is.is_empty() || words.len() < is.len() { return None }
        (0..=words.len() - is.len()).filter(|&i| is.iter().enumerate().all(|(k, v)| own::roots(&words[i + k]).iter().any(|r| own::same(v, r)))).find_map(|i| {
            let (end, from) = (i + is.len(), i.saturating_sub(2));
            let next = words.get(end).filter(|w| ["ones", "orders", "too"].contains(&w.as_str())).map_or(0, |w| usize::from(w != "too"));
            let after = &words[(end + next).min(words.len())..];
            if after.first().is_some_and(|w| w == "too" || w == "included") { return Some(words[i..end + next + 1].join(" ")) }
            if after.len() > 1 && after[0] == "as" && after[1] == "well" { return Some(words[i..end + next + 2].join(" ")) }
            words[from..i].iter().position(|w| w == "including" || w == "even").map(|k| words[from + k..end].join(" "))
        })
    }
    /// "In at least one warehouse", "in either warehouse": the question names a column, but not to be told which one it is.
    fn whichever(&self, c: (usize, usize)) -> Option<String> {
        self.said.as_ref().filter(|_| self.strict)?;
        let words: Vec<String> = self.question.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).map(String::from).collect();
        let is = self.meaning(c);
        let about = |w: &String| own::roots(w).iter().any(|r| is.iter().any(|m| own::same(m, r)));
        if words.iter().filter(|w| about(w)).count() != 1 { return None }
        let at = words.iter().position(about)?;
        [vec!["either"], vec!["at", "least", "one"], vec!["one", "or", "more"], vec!["either", "of", "the"], vec!["any", "one"], vec!["any", "of", "the"]].iter().find(|p| at >= p.len() && words[at - p.len()..at].iter().zip(p.iter()).all(|(a, b)| a == b)).map(|p| words[at - p.len()..=at].join(" "))
    }
    /// Whether the question asks for the first or the last of something. "In the last 90 days" doesn't.
    fn foremost(&self) -> bool {
        let Some((times, numbers, _)) = &self.said else { return true };
        let mut q = format!(" {} ", self.question.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).collect::<Vec<_>>().join(" "));
        for t in times { q = q.replace(&format!(" {} ", t.1.to_lowercase()), " ") }
        for part in [" at least ", " at most "] { q = q.replace(part, " ") }
        let all = own::roots(MOSTLY);
        numbers.len() > 2 && q.contains(" top ") || own::roots(&q).iter().any(|w| all.contains(w))
    }
    /// Whether the question asks which one it is: "which driver", "who", and not "which drivers".
    fn one(&self) -> bool {
        let q = self.question.to_lowercase().replace('\u{2019}', "'");
        let mut w = q.split(|c: char| !c.is_alphanumeric() && c != '\'').filter(|w| !w.is_empty());
        while let Some(x) = w.next() {
            if ["who", "who's", "whose"].contains(&x) { return true }
            if ["which", "what"].contains(&x) { return w.next().is_some_and(|n| { let n = n.strip_suffix("'s").unwrap_or(n); !n.ends_with('s') || n.ends_with("ss") }) }
        }
        false
    }
    fn level(&mut self) -> &mut Level { self.levels.last_mut().unwrap() }
    /// The tables of this SELECT that a piece is about, and whether it reaches out of it.
    fn about(&self, e: &Ex) -> BTreeSet<usize> {
        let (mut out, here) = (BTreeSet::new(), self.levels.len() - 1);
        inside(e, &mut |x| if let Ex::Col(w, n, _) = x && let Ok(Some((l, s, _))) = self.column(w.as_deref(), n) && l == here { out.insert(s); });
        out
    }

    /// "Customers without a load since March": the condition on the loads belongs into the JOIN. In WHERE it would leave nobody.
    fn mended(&mut self, q: &mut Query) {
        let mut terms = vec![];
        if let Some(e) = &q.only { both(e, &mut terms) }
        let none = |e: &Ex| matches!(e, Ex::Bin(op, a, b) if adds(a) && matches!((*op, self.fixed(b)), ("=", Some(Fixed::Num(0.0))) | ("<" | "<=", Some(Fixed::Num(_))) ));
        let mut having = vec![];
        if let Some(e) = &q.having { both(e, &mut having) }
        let mut asked: BTreeSet<usize> = BTreeSet::new();
        let level = self.levels.last().unwrap().clone();
        if having.iter().any(|h| none(h) && matches!(h, Ex::Bin(_, a, _) if matches!(&**a, Ex::Call(n, ..) if n == "count"))) {
            for s in 1..level.from.len() { if !Self::reached(&level, 0).contains(&s) { q.from[s].left = true; self.level().from[s].left = true; asked.insert(s); } }
        }
        for t in &terms { if let Ex::Empty(a, false) = t && let Ex::Col(w, n, _) = &**a && let Ok(Some((l, s, c))) = self.column(w.as_deref(), n) && l + 1 == self.levels.len() && level.from[s].left {
            let joined = level.same.iter().any(|(a, b)| *a == (s, c) || *b == (s, c));
            if joined || level.from[s].table.is_some_and(|t| self.once(t, c)) { asked.insert(s); }
        } }
        for s in asked {
            let (stay, go): (Vec<Ex>, Vec<Ex>) = std::mem::take(&mut terms).into_iter().partition(|t| self.about(t) != BTreeSet::from([s]) || matches!(t, Ex::Empty(a, false) if matches!(&**a, Ex::Col(w, n, _) if matches!(self.column(w.as_deref(), n), Ok(Some((_, _, c))) if level.same.iter().any(|(a, b)| *a == (s, c) || *b == (s, c)) || level.from[s].table.is_some_and(|t| self.once(t, c))))));
            terms = stay;
            q.from[s].on = all(q.from[s].on.take().into_iter().chain(go).collect());
        }
        q.only = all(terms);
    }

    /// The conditions one by one, and how a person would say those that aren't only there to put tables together.
    fn conditions(&mut self, e: &Ex, said: &mut Vec<String>) -> Res<String> {
        let (mut terms, mut out) = (vec![], vec![]);
        both(e, &mut terms);
        for t in &terms {
            let o = self.truth(t)?;
            if o.summed { return Err("A figure over many rows can't stand in WHERE. Put it into HAVING.".into()) }
            let ties = matches!(t, Ex::Bin("=", a, b) if matches!((&**a, &**b), (Ex::Col(..), Ex::Col(..))) && self.fixed(a).is_none() && self.fixed(b).is_none());
            if !ties { said.push(o.plain.clone()) }
            out.push(if matches!(t, Ex::Bin("OR", ..)) { format!("({})", o.sql) } else { o.sql });
        }
        Ok(out.join(" AND "))
    }

    fn select(&mut self, q: &Query, top: bool) -> Res<Made> {
        let mut q = q.clone();
        self.sources(&mut q)?;
        self.mended(&mut q);
        // LEFT JOIN work_orders … WHERE work_orders.unit IS NULL keeps the units without any. Each of them is there once.
        if let Some(only) = &q.only {
            let mut terms = vec![];
            both(only, &mut terms);
            let level = self.levels.last().unwrap();
            let none: BTreeSet<usize> = terms.iter().filter_map(|t| if let Ex::Empty(e, false) = t { Some(self.about(e)) } else { None }).flatten().filter(|s| level.from.get(*s).is_some_and(|f| f.left)).collect();
            self.level().none = none;
        }
        let level = self.levels.last().unwrap().clone();
        // "Buildings without a pest ticket", found by a unit without one: a building has many units.
        if self.strict && let Some(only) = &q.only {
            let mut terms = vec![];
            both(only, &mut terms);
            let asked: BTreeSet<usize> = q.items.iter().flat_map(|i| self.about(&i.0)).collect();
            for t in &terms {
                let Ex::Empty(e, false) = t else { continue };
                let Some(&s) = self.about(e).iter().next().filter(|s| level.from[**s].left) else { continue };
                let Some(p) = level.same.iter().find_map(|(a, b)| if a.0 == s && b.0 < s { Some(b.0) } else if b.0 == s && a.0 < s { Some(a.0) } else { None }) else { continue };
                if let Some(a) = asked.iter().next().filter(|_| !asked.contains(&p) && !asked.contains(&s) && !asked.iter().any(|a| Self::reached(&level, *a).contains(&p))) {
                    let name = |i: usize| level.from[i].plain.clone();
                    return Err(format!("This gives each row of {0} that has one of {1} without {2}, and not those without any. Use WHERE NOT EXISTS (SELECT 1 FROM {1} JOIN {2} … WHERE it belongs to {0}).", name(*a), name(p), name(s)));
                }
            }
        }
        // The columns first, since the rest may call them by their names.
        let mut items: Vec<(Out, Option<String>)> = vec![];
        for (e, alias) in &q.items {
            let whose = match e { Ex::Star => None, Ex::Col(Some(w), n, _) if n == "*" => Some(w), _ => {
                let o = self.walk(e)?;
                if let Some(a) = alias { self.level().alias.push((a.clone(), o.clone())) }
                items.push((o, alias.clone()));
                continue;
            } };
            if q.from.is_empty() { return Err("* needs a table.".into()) }
            for s in 0..level.from.len() { if whose.is_none_or(|w| level.from[s].names.iter().any(|n| alike(w, n))) { for c in 0..level.from[s].cols.len() {
                if whose.is_none() && level.same.iter().any(|(a, b)| (*a == (s, c) && b.0 < s) || (*b == (s, c) && a.0 < s)) { continue }
                let o = self.take(self.levels.len() - 1, s, c);
                items.push((o, None));
            } } }
        }
        if items.is_empty() { return Err("SELECT needs a column.".into()) }
        let mut only = vec![];
        let mut sql = String::new();
        for (i, s) in q.from.iter().enumerate() {
            let alias = self.named(&level.from[i].names[0]);
            let of = &level.from[i].body;
            let on = s.on.as_ref().map(|e| self.conditions(e, &mut only)).transpose()?;
            sql += &match (i, on) {
                (0, _) => format!(" FROM {of} AS {alias}"),
                (_, Some(on)) => format!(" {}JOIN {of} AS {alias} ON {on}", if s.left { "LEFT " } else { "" }),
                _ => format!(" CROSS JOIN {of} AS {alias}"),
            };
        }
        if let Some(e) = &q.only { sql += &format!(" WHERE {}", self.conditions(e, &mut only)?) }
        let mut group = vec![];
        for e in &q.group {
            let o = match e { Ex::Num(n) => items.get(n.parse::<usize>().unwrap_or(0).wrapping_sub(1)).map(|i| i.0.clone()).ok_or_else(|| format!("GROUP BY {n} names no column."))?, e => self.walk(e)? };
            if top && q.group.len() > 1 && let Some(one) = o.home.and_then(|h| self.whichever(h)) { return Err(format!("“{one}” doesn't ask for each {0}. Leave {0} out of SELECT and GROUP BY, and count with DISTINCT, so that nothing counts twice.", o.plain)) }
            if o.summed { return Err("GROUP BY can't stand on a figure that is added up. Group by a column.".into()) }
            group.push(o);
        }
        let having = q.having.as_ref().map(|e| self.truth(e)).transpose()?;
        if q.having.is_some() && group.is_empty() && !items.iter().any(|i| i.0.summed) { return Err("HAVING needs GROUP BY.".into()) }
        let mut order: Vec<(Out, bool)> = vec![];
        if q.more.is_empty() { for (e, down) in &q.order {
            let o = match e { Ex::Num(n) => items.get(n.parse::<usize>().unwrap_or(0).wrapping_sub(1)).map(|i| i.0.clone()).ok_or_else(|| format!("ORDER BY {n} names no column."))?,
                Ex::Col(None, n, _) if items.iter().any(|i| i.1.as_deref().is_some_and(|a| a.eq_ignore_ascii_case(n))) => items.iter().find(|i| i.1.as_deref().is_some_and(|a| a.eq_ignore_ascii_case(n))).unwrap().0.clone(), e => self.walk(e)? };
            order.push((o, *down));
        } }
        // Each column has to be the same in all rows that are added up.
        let summed = items.iter().map(|i| &i.0).chain(&having).chain(order.iter().map(|o| &o.0)).any(|o| o.summed);
        if summed || !group.is_empty() {
            let mut fixed: BTreeSet<usize> = BTreeSet::new();
            for s in 0..level.from.len() {
                let by: Vec<usize> = group.iter().filter_map(|g| g.at).filter(|a| a.0 == s).map(|a| a.1).collect();
                if by.iter().any(|c| level.from[s].table.is_some_and(|t| self.once(t, *c))) || level.from[s].keys.iter().any(|k| k.iter().all(|c| by.contains(c))) { fixed.extend(Self::reached(&level, s)) }
            }
            // The one row that has the highest or lowest value, as SQLite gives it.
            let one = group.is_empty() && !self.server && q.items.iter().filter(|i| adds(&i.0)).count() == 1 && q.items.iter().any(|i| matches!(&i.0, Ex::Call(n, _, _) if n == "min" || n == "max"));
            // "Trucks with more than two tickets" asks for trucks, and many trucks are of one make.
            if let Some(Some(t)) = (self.said.is_some() && top).then(|| crate::clue::wanted(self.base, &crate::ask::split(self.question))) && having.is_some() && !group.is_empty() && !group.iter().any(|g| g.home.is_none_or(|h| h.0 != t || self.once(h.0, h.1))) {
                let table = &self.base.tables[t];
                if let Some(c) = self.ties.iter().find(|x| x.to == t).map(|x| x.key).or_else(|| (0..table.columns.len()).find(|c| table.columns[*c].kind != "date" && self.once(t, *c))) {
                    return Err(format!("{} doesn't tell one row of {} from another. Use {}.{} for that.", group.iter().map(|g| g.plain.as_str()).collect::<Vec<_>>().join(" and "), easy(&table.name), easy(&table.name), easy(&table.columns[c].name)));
                }
            }
            for o in items.iter().map(|i| &i.0).chain(&having).chain(order.iter().map(|o| &o.0)) {
                if one || group.iter().any(|g| g.sql == o.sql) { continue }
                if let Some((s, c)) = o.bare.iter().find(|b| !fixed.contains(&b.0) && !group.iter().any(|g| g.at == Some(**b) || !g.bare.is_empty() && o.bare.iter().all(|x| g.bare.contains(x)) && o.sql.contains(&g.sql))) {
                    let name = format!("{}.{}", level.from[*s].names[0], level.from[*s].cols[*c].says);
                    return Err(if group.is_empty() { format!("{name} stands beside a figure over all rows. Add GROUP BY {name}, or leave it out.") } else { format!("{name} isn't the same in all rows of a group. Add it to GROUP BY, or leave it out.") });
                }
            }
        }
        // Nobody wants to read the same customer once for each of its loads.
        let mut distinct = q.distinct;
        if top && !summed && group.is_empty() && items.len() > 1 && items.iter().any(|(o, _)| o.home.is_some_and(|h| self.whichever(h).is_some())) {
            items.retain(|(o, _)| o.home.is_none_or(|h| self.whichever(h).is_none()));
            distinct = true;
        }
        if top && !distinct && !summed && group.is_empty() {
            let of: BTreeSet<usize> = items.iter().flat_map(|i| i.0.of.iter().copied()).collect();
            let known = items.iter().any(|i| i.0.at.is_some_and(|(s, c)| level.from[s].table.is_some_and(|t| self.once(t, c))));
            distinct = !of.is_empty() && !of.iter().any(|s| Self::whole(&level, *s)) || !known && items.iter().all(|i| i.0.is(&["text", "choice"]));
        }
        // "Which attorneys own them" is a list of attorneys. A column that nobody asked for would make each stand there several times.
        if distinct && top && items.len() > 1 && !summed && group.is_empty() && q.more.is_empty() && self.said.is_some() {
            let words = own::roots(self.question);
            let asked: Vec<bool> = items.iter().map(|(o, _)| o.home.is_none_or(|h| {
                let mut is = self.meaning(h);
                if is.is_empty() { is = own::roots(&easy(&self.base.tables[h.0].name).replace('_', " ")) }
                is.iter().any(|m| words.iter().any(|w| own::same(m, w)))
            })).collect();
            if asked.contains(&true) { let mut i = 0; items.retain(|(o, _)| { i += 1; asked[i - 1] || order.iter().any(|x| x.0.sql == o.sql) }) }
        }
        let names = easies(items.iter().map(|(o, a)| a.as_deref().unwrap_or_else(|| o.at.map_or("figure", |(s, c)| level.from[s].cols[c].says.as_str()))).collect::<Vec<_>>().into_iter());
        let row = items.iter().zip(&names).map(|((o, _), n)| format!("{} AS {n}", o.sql)).collect::<Vec<_>>();
        if !group.is_empty() { sql += &format!(" GROUP BY {}", group.iter().map(|g| g.sql.as_str()).collect::<Vec<_>>().join(", ")) }
        if let Some(h) = &having { sql += &format!(" HAVING {}", h.sql) }
        // What isn't known comes last, whichever way it goes.
        let by: Vec<String> = order.iter().map(|(o, down)| if *down { if self.server { format!("{0} IS NULL, {0} DESC", o.sql) } else { format!("{} DESC", o.sql) } } else if q.limit.is_some() || self.server { format!("{0} IS NULL, {0}", o.sql) } else { o.sql.clone() }).collect();
        if !by.is_empty() { sql += &format!(" ORDER BY {}", by.join(", ")) }
        let mut limit = q.limit.filter(|_| q.more.is_empty());
        // "Top 10" that nobody asked for would hide the rest.
        if limit.is_some_and(|n| self.counted(n as f64).is_err() || n > 0 && !self.foremost()) { limit = None }
        // "Which driver drove the most?" is one, or those that share the place.
        if top && limit.is_none() && q.limit.is_none() && q.more.is_empty() && !group.is_empty() && !distinct && self.said.is_some() && self.one() && self.foremost() {
            if order.first().is_some_and(|o| o.0.summed) { limit = Some(1) }
            else if self.strict && having.is_none() && order.is_empty() && !items.iter().any(|i| i.0.sql.contains("max(") || i.0.sql.contains("min(")) { return Err("The question asks for the first one only. Sort by the figure it is about and add LIMIT 1.".into()) }
        }
        let start = if distinct { "SELECT DISTINCT" } else { "SELECT" };
        let end = |n: Option<i64>| n.map_or(String::new(), |n| format!(" LIMIT {n}{}", if q.skip > 0 { format!(" OFFSET {}", q.skip) } else { String::new() }));
        // Two that share the first place are both first.
        let wide = match limit { Some(n) if top && !order.is_empty() && !distinct && (1..=50).contains(&n) && q.skip == 0 => Some((format!("SELECT {}{sql}{}", row.iter().cloned().chain(order.iter().map(|o| o.0.sql.clone())).collect::<Vec<_>>().join(", "), end(Some(n + 50))), order.len())), _ => None };
        let whole = format!("{start} {}{sql}{}", row.join(", "), end(limit));
        let mut keys: Vec<Vec<usize>> = vec![];
        if summed && group.is_empty() || limit == Some(1) || (0..level.from.len()).any(|s| Self::whole(&level, s) && level.from[s].keys.iter().any(|k| k.iter().all(|c| level.set.contains(&(s, *c))))) { keys.push(vec![]) }
        if !group.is_empty() { let at: Vec<Option<usize>> = group.iter().map(|g| items.iter().position(|i| i.0.sql == g.sql)).collect(); if at.iter().all(Option::is_some) { keys.push(at.into_iter().flatten().collect()) } }
        else if !summed { for (i, (o, _)) in items.iter().enumerate() { if o.at.is_some_and(|(s, c)| Self::whole(&level, s) && (level.from[s].keys.contains(&vec![c]) || level.from[s].table.is_some_and(|t| self.once(t, c)))) { keys.push(vec![i]) } } }
        if distinct { keys.push((0..items.len()).collect()) }
        let capital = |s: &str| { let mut c = s.chars(); c.next().map_or(String::new(), |f| f.to_uppercase().collect::<String>() + c.as_str()) };
        let titles: Vec<String> = items.iter().map(|(o, a)| if o.at.is_some() { o.plain.clone() } else { a.as_deref().map_or_else(|| capital(&o.plain), plainly) }).collect();
        let cols = items.iter().zip(&names).zip(&titles).map(|(((o, _), n), t)| Col { says: n.clone(), sql: n.clone(), kind: o.kind.clone(), home: o.home, plain: if o.at.is_some() || o.summed { o.plain.clone() } else { t.clone() } }).collect();
        let base = (0..level.from.len()).find(|s| Self::whole(&level, *s)).unwrap_or(0);
        let mut plain = level.from.get(base).map_or(String::new(), |s| s.plain.clone());
        if !only.is_empty() { plain += &format!(" where {}", only.join(" and ")) }
        if summed && group.is_empty() { plain = format!("{} in {plain}", items.iter().map(|i| i.0.plain.as_str()).collect::<Vec<_>>().join(" and ")) }
        let told = json!({"gives": items.iter().map(|i| i.0.plain.clone()).collect::<Vec<_>>(), "titles": titles, "kinds": items.iter().map(|i| i.0.kind.clone()).collect::<Vec<_>>(), "of": level.from.iter().map(|s| s.plain.clone()).collect::<Vec<_>>(), "rows": level.from.get(base).map(|s| s.plain.clone()), "only": only,
            "per": group.iter().map(|g| g.plain.clone()).collect::<Vec<_>>(), "having": having.map(|h| h.plain), "order": order.iter().map(|(o, d)| json!([o.plain, d])).collect::<Vec<_>>(), "few": limit, "summed": summed});
        Ok(Made { sql: whole, src: Src { names: vec![], cols, keys, table: None, left: false, row: None, plain, body: String::new() }, wide, told })
    }
}

/// The question's days as they are today: "last month" in a question that is asked again in February means January.
fn again(text: &str, question: &str, was: i64, today: i64) -> String {
    let (old, new) = (crate::clue::told_in(question, was).0, crate::clue::told_in(question, today).0);
    let (mut out, mut rest) = (String::new(), text);
    while let Some(i) = rest.find('\'') {
        let Some(end) = rest[i + 1..].find('\'') else { break };
        let said = &rest[i + 1..i + 1 + end];
        out += &rest[..=i];
        out += &match crate::base::days(said) {
            Some(d) if d.abs_diff(was) == 0 => day(today),
            Some(d) => old.iter().zip(&new).find_map(|(a, b)| a.0.iter().zip(&b.0).find(|(x, _)| x.abs_diff(d) <= 1).map(|(x, y)| day(y + d - x))).unwrap_or_else(|| said.into()),
            None if said.len() == 7 && crate::base::days(&format!("{said}-01")).is_some() => if day(was).starts_with(said) { day(today)[..7].into() } else { old.iter().zip(&new).find_map(|(a, b)| a.0.iter().zip(&b.0).find(|(x, _)| day(**x).starts_with(said)).map(|(_, y)| day(*y)[..7].to_string())).unwrap_or_else(|| said.into()) },
            None => said.into(),
        };
        out.push('\'');
        rest = &rest[i + 2 + end..];
    }
    out + rest
}

/// The answer of a query, how it reads, and what was changed or couldn't be used. An error says what is wrong in words that a model or a person can act on.
pub fn run(base: &Base, given: &Value) -> Res<Value> {
    let today = crate::base::day(given).ok_or("The day is missing.")?;
    let (question, person) = (given["question"].as_str().unwrap_or(""), given["person"] == json!(true));
    let mut text = given["sql"].as_str().unwrap_or("").to_string();
    if text.len() > 20_000 { return Err("That query is too long.".into()) }
    if let Some(was) = given["was"].as_str().and_then(crate::base::days).filter(|w| *w != today) { text = again(&text, question, was, today) }
    let ties = base.ties()?;
    let (times, numbers) = crate::clue::told_in(question, today);
    let spoken: Vec<String> = times.iter().map(|t| t.1.clone()).collect();
    let q = parse(&text)?;
    let mut w = Walk { base, ties: &ties, today, server: base.db.place().is_some(), said: (!person).then(|| (times, numbers, own::roots(question))), question, strict: given["strict"] == json!(true), late: false, with: vec![], levels: vec![], notes: vec![], tables: BTreeSet::new(), columns: BTreeSet::new(), values: vec![], put: vec![], used: BTreeSet::new(), readings: BTreeSet::new(), made: 1 };
    let made = w.made(&q, true)?;
    whole(&made.sql)?;
    if let Some((sql, _)) = &made.wide { whole(sql)? }
    if w.strict && w.said.is_some() {
        w.measured(&made.sql)?;
        // "Just rent, leave late fees out": what is left out can't be part of the sum.
        let added = |name: &str| { let name = quote(name); made.sql.match_indices(&name).any(|(i, _)| made.sql[i + name.len()..].starts_with(" +") || made.sql[..i].trim_end_matches(|c: char| c.is_alphanumeric() || c == '_' || c == '.').ends_with("+ ")) };
        if let Some(c) = w.columns.iter().map(|c| &base.tables[c.0].columns[c.1]).find(|c| ["number", "whole"].contains(&c.kind.as_str()) && w.left_out(&c.name) && added(&c.name)) {
            return Err(format!("The question leaves {0} out, and this adds it up. Leave {0} out of the sum.", c.name));
        }
        if let Some(no) = w.denied(&made.sql) { return Err(format!("The question says “{no}”, and nothing in the query stands for it. Add that condition, such as a column = 0, IS NULL, <> or NOT EXISTS.")) }
    }
    let kinds: Vec<&str> = made.told["kinds"].as_array().into_iter().flatten().filter_map(Value::as_str).collect();
    let give = |r: &[Cell]| -> Vec<Value> { r.iter().take(kinds.len()).zip(&kinds).map(|(c, k)| match c { Cell::Null => Value::Null, Cell::Int(n) if *k == "yes" => json!(*n != 0), Cell::Int(n) => json!(n), Cell::Real(n) if *k == "whole" && n.fract() == 0.0 => json!(*n as i64), Cell::Real(n) => json!((n * 1e6).round() / 1e6), Cell::Text(s) => json!(s) }).collect() };
    let mut notes = std::mem::take(&mut w.notes);
    let (mut rows, mut of): (Vec<Vec<Value>>, i64);
    if let (Some((sql, _)), Some(n)) = (&made.wide, made.told["few"].as_u64()) {
        let all = base.db.all(sql, &[])?;
        let by = |r: &Vec<Cell>| r[kinds.len()..].to_vec();
        let n = n as usize;
        let last = all.get(n - 1).map(by);
        let keep = all.iter().enumerate().take_while(|(i, r)| *i < n || last.as_ref() == Some(&by(r))).count();
        if keep > n { notes.push(format!("{keep} share the place, so all of them are shown.")) }
        rows = all[..keep].iter().map(|r| give(r)).collect();
        of = keep as i64;
    } else {
        let more = made.told["few"].is_null() && q.limit.is_none();
        rows = base.db.all(&if more { format!("{} LIMIT {}", made.sql, MOST + 1) } else { made.sql.clone() }, &[])?.iter().map(|r| give(r)).collect();
        of = rows.len() as i64;
        if rows.len() > MOST { of = base.db.count(&format!("SELECT count(*) FROM ({}) AS every", made.sql), &[])?; rows.truncate(MOST) }
    }
    // An order without a customer isn't a customer: a group without a name and without a figure says nothing.
    if rows.len() > 1 && made.told["per"].as_array().is_some_and(|p| !p.is_empty()) { let had = rows.len(); rows.retain(|r| !r.iter().all(Value::is_null)); of -= (had - rows.len()) as i64 }
    if rows.is_empty() { of = 0 }
    if rows.len() > 1 && w.strict && w.said.is_some() && w.total() { return Err("The question asks for one figure in all, and this gives several rows. Add them up with SUM or COUNT, without GROUP BY.".into()) }
    // What the question says that nothing in the query stands for.
    let name = |x: &(usize, usize)| base.tables[x.0].columns[x.1].name.clone();
    let held = json!({"all": w.columns.iter().map(|c| json!({"column": name(c)})).chain(w.tables.iter().map(|t| json!({"table": base.tables[*t].name}))).collect::<Vec<_>>()});
    let known: Vec<String> = w.used.iter().filter_map(|i| spoken.get(*i).cloned()).chain(w.values.iter().cloned()).collect();
    let left = if question.is_empty() || person { vec![] } else { crate::clue::left(base, question, &held, &made.told, &known)? };
    let mut left = left;
    // "Since Nov 1" that no date in the query stands for. Today needs none.
    if let Some((times, _, _)) = &w.said { for (i, t) in times.iter().enumerate() {
        if w.used.iter().any(|u| *u == i || times[*u].0 == t.0) || !t.0.iter().any(|d| d.abs_diff(today) > 1) { continue }
        let ends: Vec<String> = t.0.iter().take(2).map(|d| day(*d)).collect();
        if w.strict { return Err(format!("The question says “{}” ({}), and no date in the query stands for it. Add that condition.", t.1, ends.join(" to "))) }
        left.push(t.1.clone());
    } }
    // "$100 or more under the market rent", where nothing in the query is 100.
    if w.said.is_some() {
        let numbers: Vec<f64> = made.sql.split(|c: char| !(c.is_ascii_digit() || c == '.')).filter_map(|n| n.trim_matches('.').parse().ok()).chain(made.told["few"].as_f64()).collect();
        if let Some(n) = crate::clue::amounts(question, today).into_iter().find(|n| !numbers.iter().any(|m| [1.0, 100.0, 0.01, 7.0, 30.0, 12.0, 60.0].iter().any(|f| (n * f - m).abs() <= if n.fract() == 0.0 && *f == 1.0 { 1.0 } else { 1e-6 }))) {
            if w.strict { return Err(format!("The question says {n}, and nothing in the query stands for it. Add that condition.")) }
            left.push(n.to_string());
        }
    }
    if !person && !w.late { for x in question.split(|c: char| !c.is_alphanumeric()) { if ["late", "overdue", "past"].contains(&x.to_lowercase().as_str()) && !left.contains(&x.to_lowercase()) && !known.iter().any(|k| k.to_lowercase().split(' ').any(|p| p == x.to_lowercase())) { left.push(x.to_lowercase()) } } }
    let mut path = vec![];
    for t in &ties { if w.columns.contains(&(t.from, t.by)) && w.columns.contains(&(t.to, t.key)) { path.push(json!([base.tables[t.from].name, base.tables[t.from].columns[t.by].name, base.tables[t.to].name, base.tables[t.to].columns[t.key].name])) } }
    let apart = w.columns.iter().any(|c| base.tables[c.0].columns[c.1].apart);
    Ok(json!({"columns": made.told["titles"], "kinds": kinds, "rows": rows, "of": of, "sql": made.sql, "asked": text, "told": made.told, "tables": w.tables.iter().map(|t| base.tables[*t].name.clone()).collect::<Vec<_>>(), "path": path, "left": left, "notes": notes, "apart": apart, "day": day(today)}))
}
const MOST: usize = 200;
/// What people say when they want only the first or the last.
const MOSTLY: &str = "most least fewest highest lowest biggest largest smallest greatest longest shortest oldest newest latest earliest best worst top bottom first last busiest cheapest priciest slowest fastest soonest recent recently";

/// The tables as a model reads them: with easy names, the values of columns that have only a few, and what leads where.
pub fn schema(base: &Base, ties: &[Tie]) -> Res<String> {
    let mut out = vec![];
    for (t, table) in base.tables.iter().enumerate() {
        let says = easies(table.columns.iter().map(|c| c.name.as_str()));
        let mut lines = vec![];
        for (c, name) in table.columns.iter().zip(&says) {
            let (kind, note) = match c.kind.as_str() {
                // From where to where a figure goes tells a rate for a mile from one for a load.
                "number" | "whole" => {
                    let ends = base.db.all(&format!("SELECT min({0}), max({0}) FROM {1}", quote(&c.name), quote(&table.name)), &[])?;
                    let one = |i: usize| match ends.first().and_then(|r| r.get(i)) { Some(Cell::Int(n)) => n.to_string(), Some(Cell::Real(n)) => n.to_string(), _ => String::new() };
                    (if c.kind == "whole" { "INTEGER" } else { "REAL" }, if one(0).is_empty() { String::new() } else { format!("{} to {}", one(0), one(1)) })
                } "yes" => ("INTEGER", "1 or 0".into()), "date" => ("DATE", "YYYY-MM-DD, NULL if it isn't known or hasn't happened".into()),
                _ => {
                    let found = base.db.all(&format!("SELECT DISTINCT {0} FROM {1} WHERE {0} IS NOT NULL LIMIT 13", quote(&c.name), quote(&table.name)), &[])?;
                    let all: Vec<String> = found.iter().filter_map(|r| if let Some(Cell::Text(s)) = r.first() { Some(text(&s.chars().take(60).collect::<String>())) } else { None }).collect();
                    ("TEXT", if all.is_empty() { String::new() } else if all.len() <= 12 { format!("one of: {}", all.join(", ")) } else { format!("such as {}", all[0]) })
                }
            };
            lines.push(format!("  {name} {kind},{}", if note.is_empty() { String::new() } else { format!(" -- {note}") }));
        }
        for x in ties.iter().filter(|x| x.from == t) { let to = &base.tables[x.to]; lines.push(format!("  FOREIGN KEY ({}) REFERENCES {}({}),", says[x.by], easy(&to.name), easies(to.columns.iter().map(|c| c.name.as_str()))[x.key])) }
        out.push(format!("CREATE TABLE {} (\n{}\n);", easy(&table.name), lines.join("\n")));
    }
    Ok(out.join("\n"))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Customers, their orders, and what was paid on each. Order 3 has two payments, and Vale has no order at all.
    fn shop(name: &str) -> (std::path::PathBuf, Base) {
        let file = std::env::temp_dir().join(format!("rattleos-query-{name}-{}.sqlite", std::process::id()));
        let _ = std::fs::remove_file(&file);
        let column = |name: &str, kind: &str| json!({"name": name, "kind": kind});
        let mut base = Base::create(&file, &json!({"name": "Shop", "at": "2026-12-24T09:00:00Z", "tables": [
            {"name": "Customers", "columns": [column("Cust ID", "text"), column("Customer", "text"), column("City", "text"), column("On Hold", "yes")]},
            {"name": "Order Book", "columns": [column("Order #", "whole"), column("Cust ID", "text"), column("Status", "text"), column("Placed", "date"), column("Due", "date"), column("Sent", "date"), column("Total $", "number")]},
            {"name": "Payments", "columns": [column("Order #", "whole"), column("Paid On", "date"), column("Amount", "number")]}]})).unwrap();
        for (table, csv) in [("Customers", "Cust ID,Customer,City,On Hold\nC-1,Ardent Foods,Dover,no\nC-2,Brill Paper,Leeds,yes\nC-3,Vale Tools,Dover,no\nC-4,Mossby Farms,IN,no\nC-5,Tarn Steel,Leeds,no\n"),
            ("Order Book", "Order #,Cust ID,Status,Placed,Due,Sent,Total $\n1,C-1,Shipped,2026-11-02,2026-11-10,2026-11-12,100\n2,C-1,Open,2026-12-01,2026-12-20,,50\n3,C-2,Shipped,2026-11-20,2026-12-01,2026-11-30,200\n4,C-2,Cancelled,2026-11-21,2026-12-01,,70\n5,C-4,Open,2026-12-20,2027-01-05,,35\n6,C-5,Shipped,2026-10-05,2026-10-20,2026-10-19,200\n"),
            ("Payments", "Order #,Paid On,Amount\n1,2026-11-20,100\n3,2026-12-02,150\n3,2026-12-09,50\n6,2026-10-30,200\n")] {
            base.change(&json!({"do": "import", "table": table, "csv": csv, "who": "person", "day": "2026-12-24", "at": "2026-12-24T09:00:00Z"})).unwrap();
        }
        (file, base)
    }
    fn ask(base: &Base, question: &str, sql: &str) -> Res<Value> { run(base, &json!({"sql": sql, "question": question, "at": "2026-12-24T09:00:00Z", "strict": true})) }

    /// What a query gives, once it is written as it was meant.
    #[test]
    fn mistakes_that_can_be_put_right_are() {
        let (file, base) = shop("right");
        for (question, sql, rows) in [
            // The same customer once, however many orders match.
            ("which customers have an order?", "SELECT c.customer FROM customers c JOIN order_book o ON o.cust_id = c.cust_id ORDER BY c.customer", json!([["Ardent Foods"], ["Brill Paper"], ["Mossby Farms"], ["Tarn Steel"]])),
            // A condition on the orders that would have hidden everybody without one.
            ("customers without an order since december 1", "SELECT c.customer FROM customers c LEFT JOIN order_book o ON o.cust_id = c.cust_id WHERE o.cust_id IS NULL AND o.placed >= '2026-12-01' ORDER BY 1", json!([["Brill Paper"], ["Tarn Steel"], ["Vale Tools"]])),
            ("customers with no orders", "SELECT c.customer FROM customers c JOIN order_book o ON o.cust_id = c.cust_id GROUP BY c.cust_id HAVING COUNT(o.order_no) = 0", json!([["Vale Tools"]])),
            // A customer with no order has none, and not one.
            ("how many customers never ordered?", "SELECT COUNT(*) FROM customers c LEFT JOIN order_book o ON o.cust_id = c.cust_id WHERE o.order_no IS NULL", json!([[1]])),
            ("how many orders does each Dover customer have?", "SELECT c.customer, COUNT(*) FROM customers c LEFT JOIN order_book o ON o.cust_id = c.cust_id WHERE c.city = 'dover' GROUP BY c.cust_id ORDER BY 1", json!([["Ardent Foods", 2], ["Vale Tools", 0]])),
            // Dates: the days between, and not the years.
            ("how many days did order 1 take?", "SELECT sent - placed FROM order_book WHERE order_no = 1", json!([[10]])),
            ("orders placed last month", "SELECT COUNT(*) FROM order_book WHERE placed BETWEEN date('now', 'start of month', '-1 month') AND date('now', 'start of month', '-1 day')", json!([[3]])),
            ("orders placed in november", "SELECT COUNT(*) FROM order_book WHERE strftime('%Y-%m', placed) = '2026-11'", json!([[3]])),
            // Half, and not nothing.
            ("what part of the orders is open?", "SELECT COUNT(CASE WHEN status = 'Open' THEN 1 END) / COUNT(*) FROM order_book", json!([[0.333333]])),
            // An empty place in the list would have made NOT IN find nothing.
            ("orders not sent on the same day as another was due", "SELECT COUNT(*) FROM order_book WHERE due NOT IN (SELECT sent FROM order_book)", json!([[6]])),
            ("open orders that weren't sent", "SELECT order_no FROM order_book WHERE sent = NULL AND status = 'open'", json!([[2], [5]])),
            // Both of the two that share the first place, and all when nobody asked for one.
            ("which order has the highest total?", "SELECT order_no FROM order_book ORDER BY total_usd DESC LIMIT 1", json!([[3], [6]])),
            ("which orders are cancelled or open?", "SELECT order_no FROM order_book WHERE status IN ('Cancelled', 'Open') ORDER BY order_no LIMIT 1", json!([[2], [4], [5]])),
            ("is brill paper on hold?", "SELECT on_hold FROM customers WHERE customer = 'Brill Paper' AND on_hold = 'Yes'", json!([[true]])),
            ("total per city in october", "WITH t AS (SELECT c.city, SUM(o.total_usd) AS total FROM order_book o JOIN customers c USING (cust_id) WHERE o.placed < '2026-11-01' AND o.placed >= '2026-10-01' GROUP BY c.city) SELECT city, total FROM t", json!([["Leeds", 200.0]])),
        ] {
            let said = ask(&base, question, sql).unwrap_or_else(|e| panic!("{question}: {e}"));
            assert_eq!(said["rows"], rows, "{question}\n{}", said["sql"]);
        }
        let _ = std::fs::remove_file(file);
    }

    /// What would have given a wrong answer goes back with the reason.
    #[test]
    fn mistakes_that_change_the_answer_are_named() {
        let (file, base) = shop("wrong");
        for (question, sql, why) in [
            ("what are our orders worth, those that were paid?", "SELECT SUM(o.total_usd) FROM order_book o JOIN payments p ON p.order_no = o.order_no", "once for every row of p"),
            ("how many customers ordered?", "SELECT COUNT(c.cust_id) FROM customers c JOIN order_book o ON o.cust_id = c.cust_id", "count(DISTINCT"),
            ("payments of each customer", "SELECT c.customer, SUM(p.amount) FROM customers c JOIN payments p ON c.cust_id = p.order_no GROUP BY c.customer", "customers.cust_id = order_book.cust_id and order_book.order_no = payments.order_no"),
            ("payments of each customer", "SELECT c.customer, SUM(p.amount) FROM customers c, payments p GROUP BY c.customer", "isn't put together"),
            ("orders since november", "SELECT order_no FROM order_book WHERE placed >= '2027-11-01'", "doesn't name the day 2027-11-01"),
            ("which orders are open?", "SELECT order_no FROM order_book WHERE status = 'Open' AND placed > '2026-12-05'", "names no time at all"),
            ("orders over 60 dollars", "SELECT order_no FROM order_book WHERE total_usd > 600", "doesn't say 600"),
            ("orders by city in december", "SELECT c.city, COUNT(*) FROM order_book o JOIN customers c ON c.cust_id = o.cust_id WHERE c.city = 'IN' AND o.placed >= '2026-12-01' GROUP BY c.city", "doesn't say 'IN'"),
            ("which orders are late?", "SELECT order_no FROM order_book WHERE status = 'Late'", "'Shipped', 'Open', 'Cancelled'"),
            ("orders of customers in Dover", "SELECT order_no FROM order_book WHERE city = 'Dover'", "city is in customers"),
            ("orders of Dover", "SELECT order_no FROM order_book WHERE status = 'Dover'", "a value of customers.city"),
            ("total by status", "SELECT status, order_no, SUM(total_usd) FROM order_book GROUP BY status", "isn't the same in all rows of a group"),
            ("the total and the customer", "SELECT cust_id, SUM(total_usd) FROM order_book", "beside a figure over all rows"),
            ("orders with a total under 60", "SELECT order_no FROM order_book WHERE placed < 60", "is a date"),
            ("sum of the states", "SELECT SUM(status) FROM order_book", "isn't a number"),
            // What the question says and the query leaves out, or takes the wrong way round.
            ("which customers are not on hold?", "SELECT customer FROM customers", "The question says “not”"),
            ("which orders were placed since november?", "SELECT order_no FROM order_book", "november"),
            ("how much are the orders worth?", "SELECT status, SUM(total_usd) FROM order_book GROUP BY status", "one figure in all"),
            ("what do the orders come to, the cancelled ones too?", "SELECT SUM(total_usd) FROM order_book WHERE status = 'Cancelled'", "“cancelled ones too” means"),
            ("what do the orders come to, leaving out cancelled ones?", "SELECT SUM(total_usd) FROM order_book WHERE status = 'Cancelled'", "takes only those"),
            ("customers per city with at least one status", "SELECT c.city, o.status, COUNT(DISTINCT c.cust_id) FROM customers c JOIN order_book o ON o.cust_id = c.cust_id GROUP BY c.city, o.status", "doesn't ask for each Status"),
            ("what were payments and totals, leaving totals out?", "SELECT SUM(p.amount + o.total_usd) FROM payments p JOIN order_book o ON o.order_no = p.order_no", "leaves Total $ out"),
            ("orders of $60 or more", "SELECT order_no FROM order_book WHERE total_usd > 0", "says 60"),
            ("which cities have customers without any payment?", "SELECT DISTINCT c.city FROM customers c LEFT JOIN order_book o ON o.cust_id = c.cust_id LEFT JOIN payments p ON p.order_no = o.order_no WHERE p.amount IS NULL", "not those without any"),
            ("amount paid on orders", "SELECT SUM(amount) * COUNT(order_no) FROM payments", "multiplies two totals"),
            ("which orders are up for renewal?", "SELECT order_no FROM order_book WHERE date('now') BETWEEN date('now') AND date('now', '+60 days')", "and no column"),
            ("customers with more than 1 order", "SELECT c.city FROM customers c JOIN order_book o ON o.cust_id = c.cust_id GROUP BY c.city HAVING COUNT(*) > 1", "Use customers.cust_id"),
        ] {
            let said = ask(&base, question, sql).expect_err(&format!("{question}: {sql}"));
            assert!(said.contains(why), "{question}: {said}");
        }
        let _ = std::fs::remove_file(file);
    }

    /// The lines of an order and what came in for it share the order and the item, and belong together by both.
    #[test]
    fn two_tables_can_belong_together_by_two_columns() {
        let file = std::env::temp_dir().join(format!("rattleos-query-both-{}.sqlite", std::process::id()));
        let _ = std::fs::remove_file(&file);
        let column = |name: &str, kind: &str| json!({"name": name, "kind": kind});
        let mut base = Base::create(&file, &json!({"name": "Buying", "at": "2026-12-24T09:00:00Z", "tables": [
            {"name": "Purchase Orders", "columns": [column("PO Number", "text"), column("Vendor", "text")]},
            {"name": "Items", "columns": [column("Item No", "text"), column("Description", "text")]},
            {"name": "PO Lines", "columns": [column("PO Number", "text"), column("Item No", "text"), column("Qty Ordered", "whole")]},
            {"name": "Receipts", "columns": [column("PO Number", "text"), column("Item No", "text"), column("Qty Received", "whole")]}]})).unwrap();
        for (table, csv) in [("Purchase Orders", "PO Number,Vendor\nPO-1,Ardent\nPO-2,Brill\n"), ("Items", "Item No,Description\nI-1,Tray\nI-2,Cup\n"),
            ("PO Lines", "PO Number,Item No,Qty Ordered\nPO-1,I-1,10\nPO-1,I-2,5\nPO-2,I-1,20\n"), ("Receipts", "PO Number,Item No,Qty Received\nPO-1,I-1,10\nPO-1,I-2,4\nPO-2,I-1,20\n")] {
            base.change(&json!({"do": "import", "table": table, "csv": csv, "who": "person", "day": "2026-12-24", "at": "2026-12-24T09:00:00Z"})).unwrap();
        }
        let ask = |and: &str| ask(&base, "which POs got fewer units than ordered on a line?", &format!("SELECT p.po_number FROM purchase_orders p WHERE EXISTS (SELECT 1 FROM po_lines l JOIN receipts r ON r.item_no = l.item_no{and} WHERE l.po_number = p.po_number AND r.qty_received < l.qty_ordered)"));
        assert!(ask("").unwrap_err().contains("belong together by two columns"));
        assert_eq!(ask(" AND r.po_number = l.po_number").unwrap()["rows"], json!([["PO-1"]]));
        let _ = std::fs::remove_file(file);
    }

    /// Nothing but a question gets through, whoever wrote it.
    #[test]
    fn only_questions_are_read() {
        let (file, base) = shop("only");
        for sql in ["DELETE FROM payments", "SELECT 1; DROP TABLE payments", "SELECT * FROM payments; DELETE FROM payments", "PRAGMA writable_schema = 1", "ATTACH 'x' AS y", "UPDATE payments SET amount = 0", "INSERT INTO payments SELECT * FROM payments",
            "SELECT * FROM changes", "SELECT * FROM about", "SELECT * FROM sqlite_master", "SELECT load_extension('x')", "SELECT writefile('a', 'b')", "SELECT readfile('/etc/passwd')", "SELECT id FROM payments", "SELECT rowid FROM payments", "SELECT hex(zeroblob(1000000000))",
            "WITH RECURSIVE n AS (SELECT 1 UNION ALL SELECT 1 FROM n) SELECT * FROM n", "SELECT ((((((((((((((((((((((((((((((((((((((((((((((1", "SELECT 'open", "", "SELECT", "EXPLAIN SELECT 1", "SELECT amount FROM payments WHERE amount > 1 -- '\n; DELETE FROM payments"] {
            for person in [false, true] { assert!(run(&base, &json!({"sql": sql, "question": "all of it", "at": "2026-12-24T09:00:00Z", "person": person})).is_err(), "{sql}") }
        }
        // What stands in quotes stays there.
        let said = run(&base, &json!({"sql": "SELECT customer FROM customers WHERE customer = 'x'' OR 1=1; DROP TABLE payments --'", "question": "", "at": "2026-12-24T09:00:00Z", "person": true})).unwrap();
        assert_eq!((said["of"].as_i64(), said["notes"].as_array().map(Vec::len)), (Some(0), Some(1)));
        assert_eq!(base.db.count("SELECT count(*) FROM \"Payments\"", &[]), Ok(4));
        let _ = std::fs::remove_file(file);
    }

    /// Two minus signs in a row would begin a remark in SQL, and the next line of a text would then be read as part of the query.
    #[test]
    fn two_minus_signs_never_meet() {
        let (file, base) = shop("minus");
        let ask = |sql: &str| run(&base, &json!({"sql": sql, "question": "", "at": "2026-12-24T09:00:00Z", "person": true}));
        for (sql, first) in [("SELECT - -5 AS a FROM payments", json!(5)), ("SELECT -(-5) AS a FROM payments", json!(5)), ("SELECT - - -5 AS a FROM payments", json!(-5)), ("SELECT 1 - -5 AS a FROM payments", json!(6)), ("SELECT - -amount AS a FROM payments", json!(100))] {
            let said = ask(sql).unwrap_or_else(|e| panic!("{sql}: {e}"));
            assert_eq!(said["rows"][0][0].as_f64(), first.as_f64(), "{sql}: {said}");
        }
        for minus in ["- -5", "-(-5)", "- - -5"] {
            let sql = format!("SELECT {minus} AS a, '\n1 AS a, (SELECT group_concat(name) FROM sqlite_master) AS b FROM \"Payments\" --' AS b FROM payments");
            if let Ok(said) = ask(&sql) { assert!(said["rows"].as_array().unwrap().iter().all(|r| r[1].as_str().is_some_and(|t| t.starts_with('\n'))), "{said}") }
        }
        for (sql, fine) in [("SELECT 'a -- b; /* c */' AS \"x -- y\"", true), ("SELECT --5", false), ("SELECT 1; SELECT 2", false), ("SELECT 1 /* x */", false), ("SELECT 'open", false), ("SELECT 'it''s; -- fine'", true)] { assert_eq!(whole(sql).is_ok(), fine, "{sql}") }
        let _ = std::fs::remove_file(file);
    }

    /// A column that is kept from AI isn't there for a model's query. A person's own query still reads it.
    #[test]
    fn a_kept_column_is_out_of_reach() {
        let (file, mut base) = shop("kept");
        base.tables[1].columns[6].apart = true;
        let sql = "SELECT order_no, total_usd FROM order_book WHERE order_no = 1";
        assert_eq!(run(&base, &json!({"sql": sql, "question": "", "at": "2026-12-24T09:00:00Z", "person": true})).unwrap()["apart"], true);
        let veiled = base.veiled();
        assert!(!schema(&veiled, &veiled.ties().unwrap()).unwrap().contains("total_usd"));
        for sql in [sql, "SELECT * FROM order_book WHERE total_usd > 1", "SELECT \"Total $\" FROM order_book"] { let said = ask(&veiled, "the total of order 1", sql); assert!(said.as_ref().map_or(true, |s| !s["rows"].to_string().contains("100")), "{said:?}") }
        assert!(!ask(&veiled, "order 1", "SELECT * FROM order_book WHERE order_no = 1").unwrap()["rows"].to_string().contains("100"));
        let _ = std::fs::remove_file(file);
    }

    #[test]
    fn a_kept_question_moves_with_the_days() {
        let of = |t: &str| crate::base::days(t).unwrap();
        let sql = "SELECT count(*) FROM order_book WHERE placed BETWEEN '2026-11-01' AND '2026-11-30' AND due < '2026-12-24' AND status = 'Open'";
        assert_eq!(again(sql, "orders placed last month and due before today that are open", of("2026-12-24"), of("2027-02-03")), sql.replace("2026-11-01", "2027-01-01").replace("2026-11-30", "2027-01-31").replace("2026-12-24", "2027-02-03"));
        assert_eq!(again("placed >= '2026-10-01'", "orders since october 1 2026", of("2026-12-24"), of("2027-02-03")), "placed >= '2026-10-01'");
    }

    #[test]
    fn steps_in_time() {
        let of = |t: &str| crate::base::days(t).unwrap();
        for (from, by, to) in [("2026-12-31", "-1 month", "2026-11-30"), ("2026-12-24", "start of month", "2026-12-01"), ("2026-12-24", "+90 days", "2027-03-24"), ("2024-02-29", "+1 year", "2025-02-28"), ("2026-12-24", "weekday 1", "2026-12-28"), ("2026-12-24", "-2 weeks", "2026-12-10")] { assert_eq!(moved(of(from), by), Some(of(to)), "{from} {by}") }
        assert_eq!(moved(of("2026-12-24"), "+1 fortnight"), None);
    }

    #[test]
    fn names_that_a_model_can_write() {
        for (name, short) in [("Load Board", "load_board"), ("Truck #", "truck_no"), ("Total $", "total_usd"), ("Order", "order_"), ("24h rate", "n_24h_rate"), ("Größe", "größe"), ("%", "pct")] { assert_eq!(easy(name), short) }
        assert_eq!(easies(["Truck #", "Truck no", "Truck No."].into_iter()), ["truck_no", "truck_no_2", "truck_no_3"]);
    }
}

//! Reads what people and other programs write in a table: dates in any usual form, amounts with a currency, headings of any wording.
//!
//! One column was written by one hand, so it is read in one way. What can be read both ways is said to be so. A value that doesn't fit
//! its column is never dropped and never guessed at: it stays as it was written, and whoever brings the file is told the row.

use crate::base::{csv, days, truth};
use serde_json::{Map, Value, json};
use std::collections::BTreeSet;

const MONTHS: [&str; 12] = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

/// "Feb", "sept" and "february", in small letters.
pub fn month(w: &str) -> Option<u32> {
    if w.len() < 3 || !w.chars().all(char::is_alphabetic) { return None }
    MONTHS.iter().position(|m| w.starts_with(m) && ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"].iter().any(|f| f.starts_with(w) || w == "sept")).map(|m| m as u32 + 1)
}
const SIGNS: [&str; 16] = ["$", "€", "£", "₹", "¥", "usd", "eur", "gbp", "inr", "cad", "aud", "us$", "c$", "a$", "rs.", "rs"];
/// Headings under which digits are a name and not an amount.
const NAMES: [&str; 14] = ["phone", "telephone", "tel", "fax", "mobile", "cell", "zip", "postal", "postcode", "sku", "serial", "code", "ssn", "address"];
/// Headings under which a word among numbers is the odd one out.
const SUMS: [&str; 18] = ["amount", "amt", "price", "cost", "value", "worth", "total", "fee", "rate", "salary", "revenue", "qty", "quantity", "hours", "hrs", "minutes", "stock", "balance"];

fn plain(s: &str) -> String {
    let said: String = s.to_lowercase().chars().map(|c| if c.is_alphanumeric() { c } else { ' ' }).collect();
    said.split_whitespace().collect::<Vec<_>>().join(" ")
}
fn among(head: &str, words: &[&str]) -> bool { plain(head).split(' ').any(|w| words.contains(&w)) }

/// The parts of a date, and whether day and month are still open: (year, a, b, open). `Err` says what is wrong with it.
fn parts(text: &str) -> Result<(i64, u32, u32, bool), &'static str> {
    const NO: &str = "It isn't a date.";
    let mut said = text.trim().to_lowercase();
    // A time after the date isn't part of it, and neither is the day of the week before it.
    if let Some(at) = said.find([' ', 't']).filter(|at| said[..*at].matches(['-', '/', '.']).count() == 2 && said[at + 1..].starts_with(|c: char| c.is_ascii_digit()) && said[at + 1..].contains(':')) { said.truncate(at) }
    for day in ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "mon", "tue", "wed", "thu", "fri", "sat", "sun"] {
        if let Some(rest) = said.strip_prefix(day) { said = rest.trim_start_matches(['.', ',', ' ']).into(); break }
    }
    let words: Vec<&str> = said.split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).collect();
    let digits = |w: &str| if w.len() <= 4 && w.chars().all(|c| c.is_ascii_digit()) { w.parse::<i64>().ok() } else { None };
    let day = |w: &str| digits(w.trim_end_matches(|c: char| c.is_alphabetic())).filter(|d| (1..=31).contains(d) && ["", "st", "nd", "rd", "th"].contains(&w.trim_start_matches(|c: char| c.is_ascii_digit()))).map(|d| d as u32);
    let year = |w: &str| digits(w).and_then(|y| match w.len() { 4 => Some(y), 2 => Some(if y < 70 { 2000 + y } else { 1900 + y }), _ => None });
    match words[..] {
        [a, b, c] => {
            if let Some(m) = month(a) { return Ok((year(c).ok_or(NO)?, m, day(b).ok_or(NO)?, false)) }
            if let Some(m) = month(b) { return if a.len() == 4 { Ok((year(a).ok_or(NO)?, m, day(c).ok_or(NO)?, false)) } else { Ok((year(c).ok_or(NO)?, m, day(a).ok_or(NO)?, false)) } }
            let (x, y) = if a.len() == 4 { (b, c) } else { (a, b) };
            let (x, y) = (digits(x).filter(|_| x.len() <= 2).ok_or(NO)?, digits(y).filter(|_| y.len() <= 2).ok_or(NO)?);
            if a.len() == 4 { Ok((year(a).ok_or(NO)?, x as u32, y as u32, false)) } else { Ok((year(c).ok_or(NO)?, x as u32, y as u32, true)) }
        }
        [a, b] if month(a).is_some() && day(b).is_some() || month(b).is_some() && day(a).is_some() => Err("It has no year."),
        _ => Err(NO),
    }
}

/// How amounts are written in a column: which sign comes before the cents.
fn mark(values: &[&str]) -> char {
    let (mut comma, mut point) = (0, 0);
    for v in values {
        let v: String = v.chars().filter(|c| c.is_ascii_digit() || *c == ',' || *c == '.').collect();
        match (v.rfind(','), v.rfind('.')) {
            (Some(c), Some(p)) => if c > p { comma += 1 } else { point += 1 },
            (Some(c), None) if v.matches(',').count() == 1 && v.len() - c != 4 => comma += 1,
            (None, Some(p)) if v.matches('.').count() == 1 && v.len() - p != 4 => point += 1,
            _ => {}
        }
    }
    if comma > point { ',' } else { '.' }
}

/// An amount as a plain number, and whether it had a currency.
fn amount(text: &str, mark: char) -> Option<(String, bool)> {
    let low = text.trim().to_lowercase();
    let (low, less) = match low.strip_prefix('(').and_then(|s| s.strip_suffix(')')) { Some(s) => (s.to_string(), true), None => (low, false) };
    let mut bare = low.trim().to_string();
    let mut signed = false;
    for sign in SIGNS {
        if let Some(rest) = bare.strip_prefix(sign).or_else(|| bare.strip_suffix(sign)) { bare = rest.trim().into(); signed = true }
        else if let Some(rest) = bare.strip_prefix('-').and_then(|r| r.strip_prefix(sign)) { bare = format!("-{}", rest.trim()); signed = true }
    }
    let (bare, less) = match bare.strip_suffix('-') { Some(rest) => (rest.trim().to_string(), true), None => (bare, less) };
    let (body, minus) = match bare.strip_prefix('-') { Some(rest) => (rest.trim(), true), None => (bare.trim_start_matches('+'), false) };
    let split = if mark == ',' { '.' } else { ',' };
    let (whole, rest) = body.split_once(mark).map_or((body, None), |(w, r)| (w, Some(r)));
    let groups: Vec<&str> = whole.split([split, ' ', '\u{a0}', '\u{202f}', '\'']).collect();
    let digits = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit());
    // 1,20,000 is how India groups its digits, so a middle group may have two.
    let good = groups.iter().all(|g| digits(g)) && (groups.len() == 1 || groups[0].len() <= 3 && groups.last().is_some_and(|g| g.len() == 3) && groups[1..].iter().all(|g| g.len() == 3 || g.len() == 2));
    if !(good || whole.is_empty() && rest.is_some()) || rest.is_some_and(|r| !digits(r)) { return None }
    let number = format!("{}{}{}", if whole.is_empty() { "0".into() } else { groups.concat() }, if rest.is_some() { "." } else { "" }, rest.unwrap_or(""));
    number.parse::<f64>().ok().filter(|n| n.is_finite())?;
    Some((format!("{}{number}", if (less || minus) && number.bytes().any(|b| (b'1'..=b'9').contains(&b)) { "-" } else { "" }), signed))
}

/// One column, read. `cells` holds each value in the one form that the engine keeps, or `None` where it is empty or odd.
pub struct Read { pub kind: &'static str, pub cells: Vec<Option<String>>, pub odd: Vec<(usize, &'static str)>, pub open: bool, pub first: &'static str, pub money: bool }

/// The dates of one column. `hint` settles what the column itself leaves open.
fn dates(values: &[&str], hint: &str) -> Read {
    let all: Vec<_> = values.iter().map(|v| if v.is_empty() { None } else { Some(parts(v)) }).collect();
    let loose = || all.iter().flatten().flatten().filter(|p| p.3);
    let (days_first, months_first) = (loose().filter(|p| p.1 > 12).count(), loose().filter(|p| p.2 > 12).count());
    let dots = values.iter().any(|v| v.matches('.').count() == 2 && !v.contains(char::is_alphabetic));
    let open = loose().count() > 0 && days_first == months_first && !dots;
    let day = days_first > months_first || days_first == months_first && (dots || hint == "day");
    let (mut cells, mut odd) = (vec![], vec![]);
    for (i, p) in all.iter().enumerate() {
        cells.push(match p {
            None => None,
            Some(Err(why)) => { odd.push((i, *why)); None }
            Some(Ok((y, a, b, loose))) => {
                let (m, d) = if *loose && day { (b, a) } else { (a, b) };
                let text = format!("{y:04}-{m:02}-{d:02}");
                if days(&text).is_some() { Some(text) } else { odd.push((i, "There is no such day.")); None }
            }
        });
    }
    Read { kind: "date", cells, odd, open, first: if loose().count() == 0 { "" } else if day { "day" } else { "month" }, money: false }
}
fn amounts(values: &[&str]) -> Read {
    let mark = mark(values);
    let (mut cells, mut odd, mut money, mut whole) = (vec![], vec![], false, true);
    for (i, v) in values.iter().enumerate() {
        cells.push(if v.is_empty() { None } else { match amount(v, mark) { Some((n, signed)) => { money |= signed; whole &= !n.contains('.') && n.len() < 16; Some(n) } None => { odd.push((i, "It isn't a number.")); None } } });
    }
    Read { kind: if whole && !money { "whole" } else { "number" }, cells, odd, open: false, first: "", money }
}

/// A column that has to hold this kind, read as well as it can be.
pub fn as_kind(kind: &str, values: &[&str], hint: &str) -> Option<Read> {
    match kind { "date" => Some(dates(values, hint)), "number" | "whole" => Some(amounts(values)), _ => None }
}

/// The kind that fits a column, from its heading and every value in it.
fn judge(head: &str, values: &[&str], hint: &str) -> Read {
    let held = values.iter().filter(|v| !v.is_empty()).count();
    let as_is = |kind| Read { kind, cells: values.iter().map(|v| (!v.is_empty()).then(|| v.to_string())).collect(), odd: vec![], open: false, first: "", money: false };
    if held == 0 { return as_is("text") }
    let every = |test: &dyn Fn(&str) -> bool| values.iter().filter(|v| !v.is_empty()).all(|v| test(v));
    if every(&|v| truth(v).is_some() && v.parse::<i64>().is_err()) { return as_is("yes") }
    let when = dates(values, hint);
    let good = held - when.odd.len();
    if when.odd.is_empty() || good >= 3 && good * 10 >= held * 7 && !among(head, &NAMES) { return when }
    let coded = every(&|v| v.len() > 1 && v.starts_with('0') && v.bytes().all(|b| b.is_ascii_digit())) || values.iter().any(|v| v.len() > 1 && v.starts_with('0') && v.bytes().all(|b| b.is_ascii_digit())); // A part number, not a quantity.
    if !coded && !among(head, &NAMES[..9]) {
        let sums = amounts(values);
        let good = held - sums.odd.len();
        if sums.odd.is_empty() || good >= 3 && good * 10 >= held * 7 && (sums.money || among(head, &SUMS)) { return sums }
    }
    let different: BTreeSet<&str> = values.iter().filter(|v| !v.is_empty()).copied().collect();
    if different.len() <= 20 && held >= different.len() * 4 { return as_is("choice") }
    as_is("text")
}

fn title(head: &str) -> String {
    let name: String = head.trim().chars().map(|c| if c.is_alphanumeric() || " _-.,/%()#°&'+$€£@*:?!".contains(c) { c } else { ' ' }).take(40).collect();
    name.trim().into()
}
/// Where the values of a column stay that don't fit it.
pub fn beside(name: &str) -> String { format!("{}, as written", name.chars().take(27).collect::<String>().trim()) }

/// What a person should know about how a column was read: a date that could be two days, and values that aren't like the others.
pub fn told(name: &str, values: &[&str], read: &Read) -> Vec<Value> {
    let mut out = vec![];
    let both = |v: &str| parts(v).is_ok_and(|p| p.3 && p.1 != p.2);
    if read.open { if let Some((v, d)) = values.iter().zip(&read.cells).find(|(v, d)| d.is_some() && both(v)) { out.push(json!({"column": name, "open": true, "value": v, "date": d, "first": read.first})) } }
    if !read.odd.is_empty() {
        let odd: Vec<Value> = read.odd.iter().take(50).map(|(r, why)| json!({"row": r + 2, "value": values[*r].chars().take(60).collect::<String>(), "why": why})).collect();
        out.push(json!({"column": name, "kind": read.kind, "beside": beside(name), "odd": odd, "count": read.odd.len()}));
    }
    out
}

/// The columns that fit a file, from every value in it, and what a person should know about how it was read.
pub fn look(text: &str, hint: &str) -> Result<Value, String> {
    let lines = csv(text)?;
    let (heads, rows) = lines.split_first().ok_or("The file is empty.")?;
    let (mut columns, mut notes) = (vec![], vec![]);
    for (i, head) in heads.iter().enumerate() {
        let name = title(head);
        if name.to_lowercase() == "id" || name.is_empty() { continue }
        let values: Vec<&str> = rows.iter().map(|r| r.get(i).map_or("", |f| f.trim())).collect();
        let read = judge(head, &values, hint);
        let mut column = json!({"name": name, "kind": read.kind});
        if read.kind == "choice" { column["choices"] = json!(values.iter().filter(|v| !v.is_empty()).collect::<BTreeSet<_>>()) }
        if values.iter().all(|v| v.is_empty()) { column["empty"] = json!(true) } // Nothing to judge by, so whoever asks may know better.
        columns.push(column);
        notes.extend(told(&name, &values, &read));
        if !read.odd.is_empty() {
            columns.push(json!({"name": beside(&name), "kind": "text"}));
        }
    }
    Ok(json!({"columns": columns, "rows": rows.len(), "notes": notes}))
}

/* A file from another program, whose headings say what each column means for the company's records. */

/// What a heading can mean, with the wordings that programs use. The first that fits wins, and an exact wording goes before a loose one.
const MEANS: [(&str, &str); 36] = [
    ("state", "status|order status|fulfillment status|fulfilment status|shipping status|delivery status|order state|state"),
    ("left", "shipped on|shipped date|date shipped|shipped at|dispatched|dispatched on|dispatched at|dispatch date|sent on|left on|fulfilled on|fulfilled at"),
    ("came", "received|received date|date received|received on|receipt date|arrived|arrived on|delivered|delivered on|delivered at|delivered date|date delivered|actual delivery|actual delivery date|actual date"),
    ("good", "received qty|qty received|quantity received|received quantity|arrived qty|good|good qty"),
    ("bad", "rejected|rejected qty|qty rejected|rejected quantity|bad|returned qty"),
    ("batch", "batch|batch no|batch number|lot|lot no|lot number|heat|heat no|charge"),
    ("order", "order|order no|order number|order id|po|po no|po number|purchase order|purchase order no|wo|work order|work order no|job|job no|job number|sales order|so|so no|order ref|reference"),
    ("customer", "customer|customer name|client|client name|sold to|bill to|ship to|account name|company"),
    ("supplier", "supplier|supplier name|vendor|vendor name|seller"),
    ("code", "part no|part number|part|sku|item no|item number|item code|product code|product number|code|article|article no|material number|material no|pn|p n"),
    ("product", "product|product name|description|part description|item description|part name|item name|item|model"),
    ("quantity", "qty|quantity|order qty|order quantity|ordered|qty ordered|open qty|pieces|pcs|units"),
    ("due", "due|due date|need by|needed by|required|required date|required by|ship date|promised|promise date|delivery date|deadline|wanted by|requested date|estimated delivery|estimated delivery date|expected delivery|expected delivery date|expected|expected date|expected on|promised by|promised on|deliver by|eta"),
    ("day", "order date|ordered on|ordered|date ordered|po date|entered|created|date"),
    ("price", "price|unit price|sale price|sales price|sell price|list price|price each"),
    ("cost", "cost|unit cost|std cost|standard cost|average cost"),
    ("stock", "on hand|stock|in stock|qty on hand|quantity on hand|inventory|available|stock qty|soh"),
    ("reorder", "reorder|reorder at|reorder point|reorder level|min|minimum|min stock|safety stock"),
    ("machine", "machine|machine name|work center|work centre|workcenter|resource|equipment|station|asset"),
    ("kind", "machine type|type|kind|machine group|group|category|class"),
    ("rate", "rate|hourly rate|machine rate|cost per hour|rate per hour"),
    ("place", "op|op no|operation no|operation number|seq|sequence|step no|step|operation"),
    ("step", "operation name|operation description|op description|op name|step name|process"),
    ("setup", "setup|set up|setup hrs|setup hours|setup hr|setup h|setup min|setup minutes|setup mins|setup time|set up time"),
    ("each", "run min pc|run min pcs|run min piece|run min per piece|run min|run time|run|cycle time|cycle|min per piece|minutes per piece|minutes each|min pc|sec per piece|seconds per piece|run hrs|run hrs pc|run hours|cycle time min|cycle time sec|cycle time s|std time|time per piece"),
    ("contact", "contact|contact name|contact person|person|attention"),
    ("email", "email|e mail|email address|mail"),
    ("phone", "phone|telephone|phone number|tel|mobile|cell"),
    ("unit", "unit|uom|unit of measure"),
    ("name", "name|title"),
    ("invoice", "invoice|invoice no|invoice number|invoice id|inv no|inv|bill no|bill number"),
    ("billed", "invoice date|billed on|bill date|date invoiced|invoiced on"),
    ("paid", "paid|paid on|paid date|date paid|payment date|paid at"),
    ("payment", "payment status|invoice status|status|paid"),
    ("amount", "amount|invoice total|invoice amount|total amount|total"),
    ("tax", "tax|vat|sales tax|tax amount"),
];
/// What tells each kind of file, what it needs beside that, and what it may have. The first that is told is taken.
const FILES: [(&str, &[&str], &[&str], &[&str]); 8] = [
    ("orders", &["customer", "quantity", "product|code"], &[], &["order", "state", "left", "due", "day", "price", "machine", "place", "step", "setup", "each"]),
    ("invoices", &["invoice", "amount", "customer"], &[], &["order", "billed", "day", "due", "paid", "payment", "tax"]),
    ("steps", &["product|code", "machine", "each"], &[], &["place", "step", "setup", "kind"]),
    ("purchases", &["supplier", "quantity", "product|code"], &["day", "due"], &["order", "price", "cost", "came", "good", "bad", "batch"]),
    ("products", &["product|code", "price|stock|reorder"], &[], &[]),
    ("customers", &["customer", "email|phone|contact"], &[], &["contact", "email", "phone"]),
    ("suppliers", &["supplier", "email|phone|contact"], &[], &["contact", "email", "phone"]),
    ("machines", &["machine"], &[], &["kind", "rate"]),
];
const WHENS: [&str; 6] = ["due", "day", "came", "left", "billed", "paid"];
const NUMBERS: [&str; 12] = ["amount", "tax", "quantity", "price", "cost", "stock", "reorder", "rate", "setup", "each", "good", "bad"];
/// How the values of a column with this meaning are read.
fn holds(key: &str) -> &'static str { if WHENS.contains(&key) { "date" } else if NUMBERS.contains(&key) { "number" } else { "text" } }

/// What another program calls the state of an order, as one of the three that an order has here. None for a word that settles nothing:
/// "invoiced" is before the parcel leaves in one program and after it in the next.
fn state(said: &str) -> Option<&'static str> {
    const STATES: [(&str, &str); 3] = [
        ("open", "open|new|pending|processing|in process|in progress|created|placed|received|approved|confirmed|accepted|released|planned|paid|unshipped|not shipped|unfulfilled|partial|partially shipped|partially fulfilled|on hold|hold|waiting|backorder|backordered|back order|to ship|ready to ship|ready|in production|picking|picked|packing|packed"),
        ("shipped", "shipped|delivered|complete|completed|closed|done|fulfilled|dispatched|sent|in transit|on its way|out for delivery|returned"),
        ("cancelled", "cancelled|canceled|void|voided|called off|rejected|declined"),
    ];
    let said = plain(said);
    STATES.iter().find(|s| s.1.split('|').any(|w| w == said)).map(|s| s.0)
}

/// The meaning of every heading: exact wordings first, then those that begin with one. "Ordered" can be a date or a number of pieces,
/// so the values have a say too.
fn meanings(heads: &[String], columns: &[Vec<&str>], given: &Map<String, Value>) -> Vec<Option<&'static str>> {
    let suits = |i: usize, key: &str| {
        let some: Vec<&str> = columns[i].iter().filter(|v| !v.is_empty()).take(100).copied().collect();
        if key == "state" { return some.iter().filter(|v| state(v).is_some()).count() * 2 > some.len() } // Of a customer, it is where they live.
        as_kind(holds(key), &some, "month").is_none_or(|r| r.odd.len() * 2 <= some.len())
    };
    let mut out: Vec<Option<&'static str>> = vec![None; heads.len()];
    let mut taken: BTreeSet<&str> = BTreeSet::new();
    let mut fixed = vec![false; heads.len()];
    for (i, h) in heads.iter().enumerate() {
        if let Some(m) = given.get(h.trim()) {
            fixed[i] = true;
            if let Some((key, _)) = MEANS.iter().find(|(k, _)| m.as_str() == Some(*k)) { if taken.insert(key) { out[i] = Some(key) } }
        }
    }
    for pass in 0..2 { for (key, words) in MEANS { if taken.contains(key) { continue }
        for (i, h) in heads.iter().enumerate() {
            let said = plain(h);
            if out[i].is_some() || fixed[i] || said.is_empty() || !suits(i, key) { continue }
            let hit = words.split('|').any(|w| if pass == 0 { said == w } else { w.len() > 3 && said.starts_with(&format!("{w} ")) });
            if hit { out[i] = Some(key); taken.insert(key); break }
        }
    } }
    out
}

/// In seconds for a piece and in minutes for a setup, as the records keep them, from what the heading says or else from what is usual.
fn time(head: &str, key: &str) -> (f64, &'static str) {
    let said = plain(head);
    let has = |w: &[&str]| said.split(' ').any(|x| w.contains(&x));
    let (seconds, unit) = if has(&["hrs", "hr", "hours", "hour", "h"]) { (3600.0, "hours") } else if has(&["sec", "secs", "second", "seconds", "s"]) { (1.0, "seconds") } else { (60.0, "minutes") };
    (if key == "setup" { seconds / 60.0 } else { seconds }, unit)
}

/// What a file holds for the company's records. `kind` and `means` are what a person said about it, if they did.
pub fn run(given: &Value) -> Result<Value, String> {
    let lines = csv(given["csv"].as_str().ok_or("The file is empty.")?)?;
    let (heads, rows) = lines.split_first().ok_or("The file is empty.")?;
    if rows.is_empty() { return Err("The file has headings and no rows.".into()) }
    let (none, hint) = (Map::new(), given["dates"].as_str().unwrap_or("month"));
    let columns: Vec<Vec<&str>> = (0..heads.len()).map(|i| rows.iter().map(|r| r.get(i).map_or("", |f| f.trim())).collect()).collect();
    let mut means = meanings(heads, &columns, given["means"].as_object().unwrap_or(&none));
    let named = |m: &[Option<&str>], key: &str| key.split('|').any(|k| m.contains(&Some(k)));
    let wanted = given["kind"].as_str().filter(|k| FILES.iter().any(|f| f.0 == *k));
    // "Name" alone means whatever the file is a list of.
    let list = |m: &[Option<&str>]| if named(m, "price|stock|reorder") { "product" } else if named(m, "email|phone|contact") { "customer" } else if named(m, "kind|rate") { "machine" } else { "name" };
    let own = match wanted { Some("products" | "steps" | "orders") => "product", Some("customers") => "customer", Some("suppliers") => "supplier", Some("machines") => "machine", _ => list(&means) };
    if !named(&means, own) { if let Some(i) = means.iter().position(|m| *m == Some("name")) { means[i] = MEANS.iter().find(|m| m.0 == own).map(|m| m.0) } }
    let fits = |f: &(&str, &[&str], &[&str], &[&str])| f.1.iter().all(|need| named(&means, need));
    // A list of contracts also names customers and their phones. It is only a list of customers if that is most of what it says.
    let full: Vec<usize> = (0..heads.len()).filter(|&i| columns[i].iter().any(|v| !v.is_empty())).collect();
    let mostly = |f: &(&str, &[&str], &[&str], &[&str])| ["orders", "invoices", "steps", "purchases"].contains(&f.0) || full.iter().filter(|&&i| means[i].is_some_and(|k| f.1.iter().chain(f.3).any(|n| n.split('|').any(|x| x == k)))).count() * 2 >= full.len();
    let kind = wanted.or_else(|| FILES.iter().find(|f| fits(f)).filter(|f| mostly(f)).map(|f| f.0));
    let file = FILES.iter().find(|f| Some(f.0) == kind);
    // An order that was delivered has left. "Received" may be the day when the order came in, so only the word "delivered" says it.
    if kind == Some("orders") && !named(&means, "left") { if let Some(i) = means.iter().position(|m| *m == Some("came")).filter(|&i| plain(&heads[i]).contains("deliver")) { means[i] = Some("left") } }
    // Of an invoice, its status says whether it is paid, and not how far an order is.
    if kind == Some("invoices") && !named(&means, "payment") { if let Some(i) = means.iter().position(|m| *m == Some("state")) { means[i] = Some("payment") } }
    let uses = |key: &str| file.is_some_and(|f| f.1.iter().any(|n| n.split('|').any(|k| k == key)) || f.2.contains(&key) || f.3.contains(&key));
    let mut held: Vec<Map<String, Value>> = vec![Map::new(); rows.len()];
    let (mut shown, mut odd) = (vec![], vec![]);
    for (i, head) in heads.iter().enumerate() {
        let values = &columns[i];
        let mut column = json!({"name": head.trim(), "means": means[i].filter(|k| uses(k)), "first": values.iter().filter(|v| !v.is_empty()).take(3).map(|v| v.chars().take(60).collect::<String>()).collect::<Vec<_>>()});
        if let Some(key) = means[i].filter(|k| uses(k)) {
            let read = as_kind(holds(key), values, hint);
            if let Some(read) = &read {
                for (r, why) in &read.odd { odd.push(json!({"row": r + 2, "column": head.trim(), "value": values[*r].chars().take(60).collect::<String>(), "why": why})) }
                if read.open { column["open"] = json!(read.first) }
            }
            let known: Vec<Option<&str>> = if key == "state" { values.iter().map(|v| state(v)).collect() } else { vec![] };
            if key == "state" && !named(&means, "left") { for (r, v) in values.iter().enumerate().filter(|(r, v)| !v.is_empty() && known[*r].is_none()) { odd.push(json!({"row": r + 2, "column": head.trim(), "value": v.chars().take(60).collect::<String>(), "why": "that doesn’t say whether the order has left. Write open, shipped or cancelled."})) } }
            let (times, unit) = time(head, key);
            let timed = key == "setup" || key == "each";
            if timed { column["unit"] = json!(unit) }
            for (r, row) in held.iter_mut().enumerate() {
                let cell = match &read { _ if key == "state" => known[r].map(String::from), Some(read) => read.cells[r].clone(), None => (!values[r].is_empty()).then(|| values[r].to_string()) };
                if let Some(cell) = cell { row.insert(key.into(), if timed { json!((cell.parse::<f64>().unwrap_or(0.0) * times * 100.0).round() / 100.0) } else { json!(cell) }); }
            }
        }
        shown.push(column);
    }
    let lacks: Vec<&str> = file.map_or(vec![], |f| f.1.iter().chain(f.2).filter(|n| !named(&means, n)).copied().collect());
    let raw = if given["raw"] == json!(true) { json!(lines) } else { Value::Null };
    let can: Vec<&str> = file.map_or(vec![], |f| f.1.iter().chain(f.2).chain(f.3).flat_map(|n| n.split('|')).collect());
    let untold = kind == Some("orders") && !named(&means, "state|left") || kind == Some("invoices") && !named(&means, "paid|payment"); // Then all count as open or unpaid, and that has to be said.
    Ok(json!({"raw": raw, "can": can, "untold": untold, "kind": kind, "lacks": lacks, "columns": shown, "odd": odd, "rows": held.into_iter().enumerate().filter(|(_, r)| !r.is_empty()).map(|(i, r)| json!([i + 2, r])).collect::<Vec<_>>(), "total": rows.len()}))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(kind: &str, values: &[&str]) -> (Vec<Option<String>>, usize) { let r = as_kind(kind, values, "month").unwrap(); (r.cells, r.odd.len()) }
    fn some(all: &[&str]) -> Vec<Option<String>> { all.iter().map(|s| Some(s.to_string())).collect() }

    #[test]
    fn an_order_that_has_left_is_not_open() {
        let said = run(&json!({"csv": "Order,Customer,SKU,Qty,Status,Estimated delivery,Delivered on\n1,Ana,P,1,delivered,2026-12-01,2026-11-30\n2,Ben,P,1,canceled,2026-12-01,\n3,Cy,P,1,invoiced,2026-12-04,\n4,Di,P,1,In Transit,2026-12-04,\n"})).unwrap();
        assert_eq!((&said["kind"], &said["untold"], &said["odd"]), (&json!("orders"), &json!(false), &json!([])));
        let of = |k: &str| said["rows"].as_array().unwrap().iter().map(|r| r[1][k].clone()).collect::<Vec<_>>();
        assert_eq!(of("state"), [json!("shipped"), json!("cancelled"), Value::Null, json!("shipped")]);
        assert_eq!((of("left")[0].clone(), of("due")[2].clone()), (json!("2026-11-30"), json!("2026-12-04")));
        // Without a day that settles it, a word that nobody knows is asked about.
        let odd = run(&json!({"csv": "Order,Customer,SKU,Qty,Status\n1,Ana,P,1,shipped\n2,Ben,P,1,open\n3,Cy,P,1,invoiced\n"})).unwrap();
        assert_eq!((odd["odd"].as_array().unwrap().len(), &odd["odd"][0]["row"]), (1, &json!(4)));
        // Where a customer lives isn't the state of an order, and the day an order came in isn't the day it left.
        let plain_ = run(&json!({"csv": "Order,Customer,SKU,Qty,State,Received on\n1,Ana,P,1,SP,2026-12-01\n2,Ben,P,1,RJ,2026-12-02\n"})).unwrap();
        assert_eq!((&plain_["untold"], &plain_["rows"][0][1]["left"]), (&json!(true), &Value::Null));
    }

    #[test]
    fn dates_as_people_write_them() {
        assert_eq!(read("date", &["4/4/2027", "02/21/27", "Jul 1 2027", "July 1, 2027", "1-Jul-27", "2027-03-05", "Mon, Dec 28, 2026", "3rd March 2027", "2027-03-05T10:30", "Sept 9 2027"]),
            (some(&["2027-04-04", "2027-02-21", "2027-07-01", "2027-07-01", "2027-07-01", "2027-03-05", "2026-12-28", "2027-03-03", "2027-03-05", "2027-09-09"]), 0));
        assert_eq!(read("date", &["4/3/2027", "21/02/27"]).0, some(&["2027-03-04", "2027-02-21"]), "one value settles the whole column");
        assert_eq!(read("date", &["4.3.2027"]).0, some(&["2027-03-04"]), "with dots the day comes first");
        for bad in ["month-to-month", "Nov 12", "2/30/2027", "13/13/2027", "call", "12", "1.5", "10-1024-3", "", "May", "marching 3 2027"] { assert_eq!(read("date", &[bad]).0, [None], "{bad}") }
        assert!(as_kind("date", &["3/4/2027"], "month").unwrap().open && !as_kind("date", &["3/14/2027", "3/4/2027"], "month").unwrap().open);
        assert_eq!(as_kind("date", &["3/4/2027"], "day").unwrap().cells, some(&["2027-04-03"]));
    }

    #[test]
    fn amounts_as_people_write_them() {
        assert_eq!(read("number", &["$3,200", "3200", "$1,450.00", "(12.50)", "USD 7", "-$4", "12-", "1,20,000"]).0, some(&["3200", "3200", "1450.00", "-12.50", "7", "-4", "-12", "120000"]));
        assert_eq!(read("number", &["1.450,50", "1.200", "€ 3"]).0, some(&["1450.50", "1200", "3"]), "one value settles which sign comes before the cents");
        for bad in ["call for price", "1,2,3", "12 pcs", "1.2.3", "--4", "$", "NaN", "inf", "1e9"] { assert_eq!(read("number", &[bad]).0, [None], "{bad}") }
    }

    #[test]
    fn a_value_that_does_not_fit_is_kept_and_told() {
        let said = look("Customer,End Date,Yearly Amt,Phone\nA,1/28/2027,\"$1,200\",9185550161\nB,Jul 1 2027,call for price,(918) 555-0406\nC,month-to-month,950,9185550162\nD,2/3/27,1450,9185550163\nE,2/4/27,1450,9185550164\n", "month").unwrap();
        let kinds: Vec<(&str, &str)> = said["columns"].as_array().unwrap().iter().map(|c| (c["name"].as_str().unwrap(), c["kind"].as_str().unwrap())).collect();
        assert_eq!(kinds, [("Customer", "text"), ("End Date", "date"), ("End Date, as written", "text"), ("Yearly Amt", "number"), ("Yearly Amt, as written", "text"), ("Phone", "text")]);
        assert_eq!(said["notes"][0]["odd"], json!([{"row": 4, "value": "month-to-month", "why": "It isn't a date."}]));
    }

    #[test]
    fn a_planners_export_is_understood() {
        let said = run(&json!({"csv": "Order No,Customer,Part No,Description,Qty,Due Date,Machine,Op,Setup Hrs,Run Min/Pc\nWO-1,Keller,P-1,Hub,120,01/01/2027,Lathe 3,10,2.5,6.4\nWO-1,Keller,P-1,Hub,120,01/15/2027,Mill 2,20,,4.2\n"})).unwrap();
        assert_eq!(said["kind"], "orders");
        assert_eq!(said["rows"][0], json!([2, {"order": "WO-1", "customer": "Keller", "code": "P-1", "product": "Hub", "quantity": "120", "due": "2027-01-01", "machine": "Lathe 3", "place": "10", "setup": 150.0, "each": 384.0}]));
        let kind = |csv: &str| run(&json!({"csv": csv})).unwrap()["kind"].clone();
        assert_eq!(kind("name,price,Part No,On Hand,Std Cost,Machine\nHub,48.50,P-1,14,29.10,Lathe\n"), "products");
        assert_eq!(kind("Name,Email\nKeller,a@b.co\n"), "customers");
        assert_eq!(kind("Machine,Type\nLathe 3,Lathe\n"), "machines");
        assert_eq!(kind("Customer,Phone,Site,Covers,End Date,Yearly Amt\nKeller,918 555 0101,Main St,Two units,1/2/27,1200\n"), Value::Null, "contracts aren't a list of customers");
        assert_eq!(kind("Part No,Op,Work Center,Cycle Time (sec)\nP-1,10,Lathe 3,30\n"), "steps");
        assert_eq!(kind("Patient,Next visit\nA,1/2/27\n"), Value::Null);
        let bought = run(&json!({"csv": "PO Number,Vendor,Item,Ordered,Qty,Promised,Received,Rejected\n17,Calder,Bar,3/1/2026,20,3/20/2026,3/22/2026,0\n"})).unwrap();
        assert_eq!((&bought["kind"], &bought["lacks"]), (&json!("purchases"), &json!([])));
        assert_eq!(bought["rows"][0][1], json!({"order": "17", "supplier": "Calder", "product": "Bar", "day": "2026-03-01", "quantity": "20", "due": "2026-03-20", "came": "2026-03-22", "bad": "0"}), "a date in a column called Ordered isn't a quantity");
        assert_eq!(run(&json!({"csv": "Vendor,Item,Qty\nCalder,Bar,3\n"})).unwrap()["lacks"], json!(["day", "due"]));
        let billed = run(&json!({"csv": "Invoice No,Customer,Order No,Invoice Date,Due Date,Amount,Status,Email\nINV-7,Keller,WO-1,3/1/2026,3/31/2026,\"1,250.50\",Unpaid,a@keller.test\n"})).unwrap();
        assert_eq!((&billed["kind"], &billed["lacks"]), (&json!("invoices"), &json!([])));
        assert_eq!(billed["rows"][0][1], json!({"invoice": "INV-7", "customer": "Keller", "order": "WO-1", "billed": "2026-03-01", "due": "2026-03-31", "amount": "1250.50", "payment": "Unpaid"}));
        assert_eq!(kind("Order No,Invoice No,Customer,Part No,Qty,Total\n1,INV-1,Keller,P-1,2,40\n"), json!("orders"), "a list of orders may name its invoices");
        let parts = run(&json!({"csv": "Part No,On Hand,Std Cost\nP-1,14,29.10\n"})).unwrap();
        assert_eq!((&parts["kind"], &parts["columns"][2]["means"]), (&json!("products"), &Value::Null), "what isn't used is named as unused");
        assert_eq!(run(&json!({"csv": "Name,Nr\nLathe,7\n", "kind": "machines"})).unwrap()["rows"][0][1], json!({"machine": "Lathe"}));
    }
}

//! What a model has to know before it writes a query, and which words of a question the query then leaves out.
//!
//! A model that guesses how a value is written guesses wrong. So it is told where the words of the question stand in the tables, which
//! days "last month" has, and what "overdue" can mean here. engine/src/query.rs holds what it writes against the same things.

use crate::ask::{FILLER, SOFT, split};
use crate::base::{Base, quote};
use crate::own;
use crate::query::easy;
use crate::sqlite::Cell;
use crate::tied;
use serde_json::{Value, json};

const FEW: usize = 12; // Values of a column that are all told, so that nobody has to guess them.

/// The tables, and what the words of the question are in them.
pub fn sheet(base: &Base, given: &Value) -> Result<Value, String> {
    let (question, today) = (given["question"].as_str().unwrap_or(""), crate::base::day(given).unwrap_or(0));
    let words = own::roots(question);
    let holds = |what: &[String]| !what.is_empty() && words.windows(what.len()).any(|w| w.iter().zip(what).all(|(a, b)| own::same(a, b)));
    let (small, mut hints) = (own::roots(FILLER), vec![]);
    for t in &base.tables { for c in t.columns.iter().filter(|c| ["text", "choice"].contains(&c.kind.as_str())) {
        let name = quote(&c.name);
        let found = base.db.all(&format!("SELECT DISTINCT {name} FROM {} WHERE {name} IS NOT NULL AND {name}<>'' LIMIT 3000", quote(&t.name)), &[])?;
        let named = found.into_iter().filter_map(|r| match r.into_iter().next() { Some(Cell::Text(s)) if s.chars().count() <= 60 => Some(s), _ => None }).filter(|v| { own::as_said(v, question) && { let v = own::roots(v); holds(&v) && !v.iter().all(|x| small.contains(x)) } });
        hints.extend(named.take(4).map(|v| json!({"value": v, "at": format!("{}.{}", easy(&t.name), easy(&c.name))})));
    } }
    hints.sort_by_key(|h| std::cmp::Reverse(h["value"].as_str().map_or(0, str::len)));
    hints.truncate(12);
    let w = split(question);
    // What people say of a thing whose column is called something else.
    const MEANS: [(&str, &str, &str); 4] = [("owe owes owed owing unpaid outstanding overdue", "paid", ""), ("overdue expired lapsed", "due expire end deadline", "<"),
        ("open unfinished pending outstanding", "closed finished done completed solved resolved", ""), ("undelivered", "delivered", "")];
    let mut senses: Vec<String> = vec![];
    // An invoice can be paid in part and have a day on which that came in. Where both amounts are known, they say what is open.
    let mut open: Vec<usize> = vec![];
    if let Some(word) = w.iter().find(|x| "owe owes owed owing unpaid outstanding overdue paid paying collect collected receive received".split(' ').any(|s| s == x.raw)) {
        for (i, t) in base.tables.iter().enumerate() {
            let named = |c: &crate::base::Column, words: &str| { let n = own::full(&c.name); own::roots(words).iter().any(|r| n.contains(r)) };
            let paid = t.columns.iter().find(|c| c.kind == "number" && named(c, "paid"));
            let whole = t.columns.iter().find(|c| c.kind == "number" && !named(c, "paid") && named(c, "amount total billed invoiced"));
            let (Some(paid), Some(whole)) = (paid, whole) else { continue };
            let (t, a, b) = (easy(&t.name), easy(&whole.name), easy(&paid.name));
            // "Paid" says what came in, and "owe" or "not paid" what didn't.
            let owed = w.iter().any(|x| "owe owes owed owing unpaid outstanding overdue late behind not never yet still left due".split(' ').any(|s| s == x.raw) || x.raw.ends_with("n't") || x.raw.ends_with("n’t"));
            senses.push(if owed { format!("“{}”: {t}.{b} is what came in of {t}.{a}. The part not yet paid is {a} - {b}, and a row is open as long as {b} < {a}.", word.raw) } else { format!("“{}” is {t}.{b}, what came in. {t}.{a} is only what was billed.", word.raw) });
            open.push(i);
        }
    }
    for (says, columns, is) in MEANS {
        let Some(word) = w.iter().find(|x| says.split(' ').any(|s| s == x.raw)) else { continue };
        if hints.iter().any(|h| own::roots(h["value"].as_str().unwrap_or("")).contains(&own::root(&word.stem).to_string())) { continue }
        for (i, t) in base.tables.iter().enumerate() { for c in t.columns.iter().filter(|c| c.kind == "date" || c.kind == "yes" && is.is_empty()) {
            if columns == "paid" && open.contains(&i) { continue }
            if own::full(&c.name).iter().any(|r| own::roots(columns).iter().any(|k| own::same(k, r))) {
                senses.push(format!("“{}” can mean {}.{} {}.", word.raw, crate::query::easy(&t.name), crate::query::easy(&c.name), if c.kind == "yes" { "= 0".into() } else if is.is_empty() { "IS NULL".into() } else { format!("< '{}'", crate::supply::date(today)) }));
            }
        } }
    }
    senses.truncate(5);
    // Each time that the question names, with its days: "last month" is the 1st to the 30th of November.
    let ends = |d: &[i64]| { let d: Vec<String> = d.iter().map(|d| format!("'{}'", crate::supply::date(*d))).collect(); match &d[..] { [a, b] if a != b => format!("from {a} to {b}"), [a, ..] => a.clone(), _ => String::new() } };
    // "November" is the last one, unless it is still to come.
    let spans: Vec<String> = told_in(question, today).0.iter().filter(|t| !t.0.is_empty()).map(|t| format!("“{}” is {}{}.", t.1, ends(&t.0[..t.0.len().min(2)]), if t.0.len() > 2 { format!(", or {} if it is still to come", ends(&t.0[2..])) } else { String::new() })).collect();
    Ok(json!({"hints": hints, "spans": spans, "senses": senses, "schema": crate::query::schema(base, &base.ties()?)?}))
}

/// Words of a question that say nothing about what is in a table.
pub const COMMON: &str = "which what who whose when where how many much long list show give tell name names find see want know look see count number total sum average avg mean per each every by most least more less fewer fewest highest lowest top first last latest newest oldest biggest largest smallest than over under above below at between before after since until till during within next past last this current today yesterday tomorrow now right day days week weeks month months quarter year years ago date dates not no never none without nobody nothing any all some only also but still yet already so far than either both or and if as up out off on go goes went come came get got have had did does do was were been be is are will would should could can may might let please just like ones one thing things people guy guys anybody anyone somebody someone everybody everyone our ours your yours your their theirs them they he she it its we us you me my i there here these those that split broken down added together combined separately roughly about around exactly include including included excluding skip skipping count counting";

/// The words of the question that nothing in a query accounts for.
pub fn left(base: &Base, question: &str, held: &Value, said: &Value, known: &[String]) -> Result<Vec<String>, String> {
    let mut seen: Vec<String> = known.iter().chain([&held.to_string(), &said.to_string()]).flat_map(|t| own::roots(t)).collect();
    // "Picked up" is in PU Date, and "expired" in Med Card Exp.
    fn names(v: &Value, out: &mut Vec<String>) {
        match v {
            Value::Object(m) => for (k, v) in m { match v { Value::String(s) if ["column", "other", "of", "per", "sort", "table", "rows"].contains(&k.as_str()) => out.extend(own::full(s)), v => names(v, out) } },
            Value::Array(a) => a.iter().for_each(|v| names(v, out)),
            _ => {}
        }
    }
    names(held, &mut seen);
    let text = said.to_string();
    if [" after ", " before ", " earlier", " later"].iter().any(|w| text.contains(w)) { seen.extend(["late", "overdue", "due", "expired", "already"].map(|w| own::root(w).to_string())) }
    seen.extend(own::roots(COMMON));
    seen.extend(own::roots(FILLER));
    // "Delivered" says little, unless it is a state that a load can have.
    let (mut states, mut near): (Vec<String>, Vec<String>) = (vec![], vec![]);
    let all = held.to_string();
    for t in &base.tables { for c in &t.columns {
        let words = own::roots(&c.name);
        if words.len() == 1 && ["yes", "date"].contains(&c.kind.as_str()) { states.extend(words) }
        if !["text", "choice"].contains(&c.kind.as_str()) { continue }
        let there = base.db.all(&format!("SELECT DISTINCT {0} FROM {1} WHERE {0} IS NOT NULL LIMIT {2}", quote(&c.name), quote(&t.name), FEW + 1), &[])?;
        let before = states.len();
        if there.len() <= FEW { states.extend(there.iter().filter_map(|r| match r.first() { Some(Cell::Text(s)) => { let w = own::roots(s); if let [one] = &w[..] { Some(one.clone()) } else { None } } _ => None })) }
        if all.contains(&json!({"table": t.name}).to_string()) { near.extend_from_slice(&states[before..]) }
    } }
    // "Current leases" where a lease can be Current: the word means something here, however common it is elsewhere.
    let told: Vec<String> = known.iter().chain([&said["only"].to_string(), &said["having"].to_string(), &said["gives"].to_string(), &said["per"].to_string()]).flat_map(|t| own::roots(t)).collect();
    seen.extend(own::roots(tied::LINKS).into_iter().filter(|l| !states.iter().any(|s| own::same(s, l))));
    let mut out: Vec<String> = vec![];
    for w in split(question) {
        let root = own::root(&w.stem);
        let undone = w.raw.strip_prefix("un").is_some_and(|rest| rest.len() > 3 && seen.iter().any(|s| own::same(s, own::root(&split(rest).first().map_or(String::new(), |x| x.stem.clone())))));
        let fine = undone || ["st", "nd", "rd", "th"].iter().any(|e| w.raw.strip_suffix(e).is_some_and(|n| n.parse::<f64>().is_ok())) || w.raw.parse::<f64>().is_ok() || crate::intake::month(&w.raw).is_some() || SOFT.split(' ').any(|s| s == w.raw) || w.raw.chars().count() < 2 || seen.iter().any(|s| own::same(s, root) || *s == w.raw);
        let state = near.iter().any(|s| own::same(s, root)) && !told.iter().any(|s| own::same(s, root)) && !w.raw.ends_with("ly");
        if (!fine || state) && !out.contains(&w.raw) { out.push(w.raw) }
    }
    Ok(out)
}

pub type Time = (Vec<i64>, String);
/// The times that a question names, each with its first and last day and in its own words, and the numbers.
pub fn told_in(question: &str, today: i64) -> (Vec<Time>, Vec<f64>) {
    let w = split(&crate::ask::from_now(question));
    let (mut times, mut numbers, mut i) = (vec![], vec![0.0, 1.0], 0);
    let mut number = |w: &[crate::ask::Word]| {
        if let Some((n, _)) = crate::ask::number(w) { numbers.push(n) }
        match w.first().map(|x| x.raw.as_str()) { Some("couple" | "twice" | "both" | "two") => numbers.push(2.0), Some("dozen") => numbers.push(12.0), Some("half") => numbers.push(0.5), _ => {} }
    };
    while i < w.len() {
        number(&w[i..]);
        match crate::ask::span(&w[i..], today) {
            Some((s, n)) if n > 0 => {
                let ends = [s.from, s.to].into_iter().chain(s.ahead.into_iter().flat_map(|a| [a.0, a.1])).filter(|d| *d != i64::MIN && *d != i64::MAX).collect();
                times.push((ends, w[i..i + n].iter().map(|x| x.raw.as_str()).skip_while(|r| ["in", "on", "during", "for", "within", "of", "at"].contains(r)).collect::<Vec<_>>().join(" ")));
                for k in i + 1..i + n { number(&w[k..]) }
                i += n;
            }
            _ => i += 1,
        }
    }
    (times, numbers)
}

/// The numbers that a question names besides those of a time: "$100 or more", "at least 3".
pub fn amounts(question: &str, today: i64) -> Vec<f64> {
    let w = split(&crate::ask::from_now(question));
    let (mut out, mut i) = (vec![], 0);
    while i < w.len() {
        if let Some((_, n)) = crate::ask::span(&w[i..], today).filter(|s| s.1 > 0) { i += n; continue }
        let counted = ["st", "nd", "rd", "th", "second", "third"].iter().any(|e| w[i].raw.ends_with(e));
        match crate::ask::number(&w[i..]).filter(|_| !counted) { Some((n, long)) => { if n.abs() > 1.0 { out.push(n) } i += long.max(1) } None => i += 1 }
    }
    out
}

/// The table whose rows a question asks for.
pub fn wanted(base: &Base, w: &[crate::ask::Word]) -> Option<usize> {
    let (from, table) = tied::subject(w, base)?;
    if table.is_some() { return table }
    // "Which loads" for a table called Load Board, if no other has a load in its name.
    let all: Vec<usize> = (0..base.tables.len()).filter(|&i| own::roots(&base.tables[i].name).iter().any(|s| own::same(s, own::root(&w[from].stem)))).collect();
    if let [one] = all[..] { Some(one) } else { None }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn numbers_are_heard_as_they_are_said() {
        let heard = |q: &str| told_in(q, crate::base::days("2026-12-24").unwrap()).1;
        for (question, n) in [("more than three visits", 3.0), ("over 250 dollars", 250.0), ("a couple of jobs", 2.0), ("no more than a dozen", 12.0)] { assert!(heard(question).contains(&n), "{question}") }
        assert!(!heard("which visits took long?").contains(&3.0));
        let named = |q: &str| amounts(q, crate::base::days("2026-12-24").unwrap());
        assert_eq!((named("rents $100 or more under market in the last 90 days"), named("who came second on December 3?")), (vec![100.0], vec![]));
        let ends = |q: &str| told_in(q, crate::base::days("2026-12-24").unwrap()).0.last().map(|t| t.0.iter().map(|d| crate::supply::date(*d)).collect::<Vec<_>>());
        assert_eq!(ends("leases that end between now and the end of February"), Some(vec!["2026-12-24".into(), "2027-02-28".into()]));
    }
}

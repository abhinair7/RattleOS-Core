//! Does a sentence rest on a text, and on which place in it? A model that sums up a meeting writes well, and now and then it adds a number,
//! a name or a day that nobody said. So every number, name and day of a sentence is looked for near the words that it belongs to. A sentence
//! gets the places that it rests on, and one that has none says what is missing. No model is asked.
//!
//! What it can't see is a wrong relation between things that were said close together: "the supplier pays" for "we pay the supplier".

use crate::ask::civil;
use crate::base::days;
use crate::gist::{Line, cut, lines, place, plain, words};
use crate::words::{stem, terms};
use crate::{dated, heard, room};
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};

/// How many words apart a number and its subject may stand: in the sentence, and in the text before and behind the number. "The double wall
/// box goes from 110 to 126. We take about 40,000 of those": what a number is about mostly comes first.
const NEAR: (usize, usize, usize) = (6, 14, 8);
/// A word that is common in any text still counts a little.
const COMMON: f64 = 0.35;
/// These carry nothing by themselves.
const EMPTY: [&str; 24] = ["say", "said", "get", "got", "make", "made", "take", "go", "will", "can", "need", "must", "should", "speaker", "also", "about", "around", "each", "per", "summary", "follow", "mention", "point", "key"];
const NOT: [&str; 13] = ["not", "no", "never", "nobody", "nothing", "none", "without", "neither", "nor", "cannot", "n't", "hardly", "won't"];
/// Up and down: how these words begin that say so in a sentence, and what else counts for it in the text.
const WAYS: [(&[&str], &[&str], &str); 2] = [
    (&["rais", "rise", "rising", "rose", "increas", "grow", "grew", "climb", "jump", "higher", "hike", "soar"], &["up", "more", "extra", "add", "plus", "gain", "doubl", "above", "over", "longer", "expens", "better"], "up"),
    (&["reduc", "decreas", "lower", "drop", "fall", "fell", "declin", "shrink", "shrank", "cheaper"], &["down", "less", "fewer", "cut", "sav", "off", "below", "under", "half", "halv", "shorter", "lost", "los", "worse"], "down"),
];
/// Where words say that something went up (0) or down (1). `loose` also takes the weaker ones.
fn ways(small: &[&str], loose: bool) -> Vec<(usize, usize)> {
    // "Down from 19", "11% more", "three fewer".
    let turn = |i: usize, w: &str| small[i] == w && small.get(i + 1).is_some_and(|n| matches!(*n, "from" | "by")) || (if w == "up" { small[i] == "more" } else { matches!(small[i], "fewer" | "less") }) && i > 0 && (small[i - 1].contains(|c: char| c.is_ascii_digit()) || small[i - 1] == "percent" || heard::spelled(small[i - 1]).is_some());
    (0..small.len()).filter_map(|i| (0..2).find(|k| { let w = &WAYS[*k]; w.0.iter().chain(if loose { w.1 } else { &[] }).any(|b| small[i].starts_with(b)) || turn(i, w.2) }).map(|k| (i, k))).collect()
}

/// What a number counts: "$" or "%", and the words that belong to it ("3 flight computers", "5 years").
fn unit(s: &Said, at: usize, raw: &str) -> (Option<char>, Vec<usize>) {
    let long = raw.split_whitespace().count().max(1);
    let last = at + long - 1;
    let next = |n: usize| s.stems.get(n).map_or("", String::as_str);
    let mut from = last + 1;
    while matches!(next(from), "thousand" | "million" | "billion") { from += 1 }
    let sign = raw.chars().find(|c| "$€£%".contains(*c)).map(|c| if c == '%' { c } else { '$' }).or_else(|| match next(from) { "percent" => Some('%'), "dollar" | "euro" | "buck" => Some('$'), _ => None });
    let mut of = vec![];
    if s.stop.get(from.max(1) - 1) != Some(&true) {
        while of.len() < 3 && from < s.stems.len() && telling(next(from)) { of.push(from); if s.stop[from] { break } from += 1 }
    }
    (sign, of)
}
/// Lines that are looked at together.
const WINDOW: usize = 3;

/// `stop` tells after which words a thought ends.
struct Said { small: Vec<String>, stems: Vec<String>, stop: Vec<bool>, names: Vec<(usize, bool)>, numbers: Vec<(usize, Vec<f64>, String)>, days: Vec<(i64, i64, String)> }

fn read(text: &str, today: i64) -> Said {
    let days = dated::find(text, today).into_iter().map(|d| (d.from, d.to, d.said)).collect();
    // "A 3-year contract" is about three years.
    let mut open = String::new();
    let c: Vec<char> = text.chars().collect();
    for (i, x) in c.iter().enumerate() { open.push(if "-–/".contains(*x) && i > 0 && c[i - 1].is_ascii_digit() && c.get(i + 1).is_some_and(|n| n.is_alphabetic()) { ' ' } else { *x }) }
    let raw: Vec<&str> = open.split_whitespace().filter(|w| w.chars().any(char::is_alphanumeric)).collect();
    let small = words(&open);
    let (mut names, mut numbers, mut i) = (vec![], vec![], 0);
    while i < small.len() {
        let next = |n: usize| small.get(n).map_or("", String::as_str);
        let times = |n: usize| match next(n) { "thousand" => 1e3, "million" => 1e6, "billion" => 1e9, _ => 1.0 };
        if let Some((_, Some((v, _)), _)) = room::figures(&small[i]).into_iter().next() {
            numbers.push((i, if times(i + 1) > 1.0 { vec![v * times(i + 1), v] } else { vec![v] }, raw[i].trim_matches(|c: char| ",.;:()\"“”".contains(c)).to_string()));
        } else if let Some((n, v)) = (1..=5.min(small.len() - i)).rev().find_map(|n| { let run = small[i..i + n].join(" "); heard::spelled(&run).filter(|v| *v != 1.0 && small[i] != "a" && small[i] != "and").map(|v| (n, v)) }) {
            numbers.push((i, vec![v], raw[i..i + n].join(" ").trim_end_matches([',', '.', ';', ':']).to_string()));
            i += n;
            continue;
        } else if raw[i].starts_with(|c: char| c.is_uppercase()) && !terms(&small[i]).is_empty() && !small[i].contains('\'') && !dated::names(&small[i]) && small[i].len() > 2 {
            names.push((i, i > 0 && !raw[i - 1].ends_with([':', '.', '!', '?'])));
        }
        i += 1;
    }
    let stop = raw.iter().map(|w| w.ends_with([',', '.', ';', ':', '?', '!', ')'])).collect();
    let stems = small.iter().map(|w| stem(w.trim_end_matches("'s"))).collect();
    Said { small, stop, stems, names, numbers, days }
}

fn telling(s: &str) -> bool { s.len() > 1 && !s.contains(|c: char| c.is_ascii_digit()) && !EMPTY.contains(&s) && !dated::names(s) && !terms(s).is_empty() && heard::spelled(s).is_none() }

pub fn run(given: &Value) -> Result<Value, String> {
    let parts = given["parts"].as_array().ok_or("There is no text.")?;
    let said = given["said"].as_str().ok_or("There is no sentence.")?;
    let today = given["day"].as_str().and_then(days).or_else(|| days(&crate::serve::today())).unwrap_or(0);
    let text = lines(parts);
    let known: Vec<Said> = text.iter().map(|l| read(&l.text, today)).collect();
    let words: Vec<HashSet<&str>> = known.iter().map(|s| s.stems.iter().map(String::as_str).collect()).collect();
    let mut often: HashMap<&str, f64> = HashMap::new();
    for t in words.iter().flatten() { *often.entry(t).or_default() += 1.0 }
    // The whole text as one row of words, to see what stands near a number.
    let row: Vec<(&str, usize)> = known.iter().enumerate().flat_map(|(i, s)| s.stems.iter().map(move |w| (w.as_str(), i))).collect();
    let first: Vec<usize> = known.iter().scan(0, |at, s| { let here = *at; *at += s.stems.len(); Some(here) }).collect();

    let mut out = vec![];
    for piece in said.lines() {
        let mut piece = piece.trim().trim_start_matches(['-', '*', '•', '#', ' ']).trim();
        if let Some((n, rest)) = piece.split_once(['.', ')']) && !n.is_empty() && n.len() < 3 && n.chars().all(|c| c.is_ascii_digit()) && rest.starts_with(' ') { piece = rest.trim() }
        let clean = piece.replace("**", "").replace("__", "");
        let c: Vec<char> = clean.chars().collect();
        for (a, b) in cut(&c) {
            let sentence: String = c[a..b].iter().collect();
            let s = read(&sentence, today);
            let mine: Vec<&str> = s.stems.iter().map(String::as_str).filter(|w| telling(w)).collect::<HashSet<_>>().into_iter().collect();
            if sentence.ends_with(':') || mine.iter().all(|w| plain(w)) && s.numbers.is_empty() && s.days.is_empty() { continue }
            out.push(hold(&sentence, &s, &mine, &text, &known, &words, &often, &row, &first));
        }
    }
    Ok(json!({"said": out}))
}

#[allow(clippy::too_many_arguments)]
fn hold(sentence: &str, s: &Said, mine: &[&str], text: &[Line], known: &[Said], words: &[HashSet<&str>], often: &HashMap<&str, f64>, row: &[(&str, usize)], first: &[usize]) -> Value {
    let n = text.len();
    let weight = |t: &str| often.get(t).map_or(1.0, |f| (1.0 + n as f64 / f).ln()) * if plain(t) { COMMON } else { 1.0 };
    let has = |i: usize, t: &str| words[i].contains(t) || t.len() > 4 && words[i].iter().any(|w| w.len() > 4 && alike(w, t));
    let equal = |a: &[f64], b: &[f64]| a.iter().any(|v| b.iter().any(|w| (v - w).abs() < 1e-9 * w.abs().max(1.0)));
    // "Closed from the 24th" names no month. A sentence may say less than the text ("in March" for "by March 9"), not more.
    let on = |i: usize, (from, to, day): &(i64, i64, String)| known[i].days.iter().any(|d| d.0 >= *from && d.1 <= *to || from == to && d.0 == d.1 && civil(d.0).2 == civil(*from).2 && !d.2.split(' ').any(dated::names)) || text[i].said.contains(&format!(" {day} "));
    // Its numbers and days show where a sentence belongs as well.
    let facts: Vec<f64> = (0..n).map(|i| s.numbers.iter().filter(|(_, v, _)| known[i].numbers.iter().any(|(_, w, _)| equal(v, w))).count() as f64 + s.days.iter().filter(|d| on(i, d)).count() as f64).collect();
    // The lines side by side that have most of what is still open.
    let best = |open: &[&str]| -> Option<(f64, usize, usize)> {
        (0..n).flat_map(|i| (i..n.min(i + WINDOW)).map(move |j| (i, j))).filter(|(i, j)| text[*i].part == text[*j].part || j - i == 1)
            .map(|(i, j)| { let words = open.iter().filter(|t| (i..=j).any(|k| has(k, t))).map(|t| weight(t)).sum::<f64>(); (if words > 0.0 { words + 0.8 * facts[i..=j].iter().sum::<f64>().min(3.0) - 0.35 * (j - i) as f64 } else { 0.0 }, i, j) }).max_by(|a, b| a.0.total_cmp(&b.0).then(b.1.cmp(&a.1)))
    };
    let (mut used, mut missing): (Vec<usize>, Vec<String>) = (vec![], vec![]);
    let mut open: Vec<&str> = mine.to_vec();
    // A short sentence has to be in one place.
    for turn in 0..(1 + mine.iter().filter(|t| !plain(t)).count() / 4).min(3) {
        let Some((v, i, j)) = best(&open) else { break };
        // A further place has to add more than a word that is everywhere.
        if v < if turn == 0 { 0.1 } else { 1.2 } { break }
        open.retain(|t| !(i..=j).any(|k| has(k, t)));
        for k in i..=j { if !used.contains(&k) && mine.iter().any(|t| has(k, t)) { used.push(k) } }
    }

    let same = |a: &str, b: &str| a == b || a.len() > 4 && b.len() > 4 && alike(a, b);
    // How many lines away from what the sentence is about.
    let off = |used: &[usize], i: usize| used.iter().map(|u| u.abs_diff(i)).min().unwrap_or(0);
    let about = used.clone();
    for (at, values, raw) in &s.numbers {
        // A day's own number is looked at with the day.
        if s.days.iter().any(|d| d.2.split([' ', ',']).any(|w| w.trim_matches(|c: char| !c.is_alphanumeric()).starts_with(&raw.to_lowercase()))) { continue }
        let near: Vec<&str> = (at.saturating_sub(NEAR.0)..(at + NEAR.0 + 1).min(s.stems.len())).map(|i| s.stems[i].as_str()).filter(|w| telling(w)).collect();
        let (sign, of) = unit(s, *at, raw);
        let of: Vec<&str> = of.iter().map(|i| s.stems[*i].as_str()).collect();
        let places: Vec<(usize, usize, &str)> = known.iter().enumerate().flat_map(|(i, k)| k.numbers.iter().filter(|(_, v, _)| equal(v, values)).map(move |(p, _, r)| (i, *p, r.as_str()))).collect();
        let fits = |(i, p, r): &(usize, usize, &str)| {
            let k = &known[*i];
            // "Merv 13", "room 312".
            if *at > 0 && *p > 0 && telling(&s.stems[at - 1]) && same(&s.stems[at - 1], &k.stems[p - 1]) { return true }
            let (its, own) = unit(k, *p, r);
            if sign.is_some() && its.is_some() && sign != its || its.is_some() && sign.is_none() && !of.is_empty() { return false }
            // An amount of money is seldom said twice about different things.
            if sign == Some('$') && its == sign && values[0] >= 100.0 { return true }
            if own.iter().any(|o| of.iter().any(|w| same(w, &k.stems[*o]))) { return true }
            if sign.is_some() && its.is_none() && !own.is_empty() { return false }
            // Its words belong to another number there: "a 5-year contract" for "I can do 5 if they sign for 3 years".
            let (from, to) = ((first[*i] + p).saturating_sub(NEAR.1), first[*i] + p + NEAR.2);
            let taken = |w: &str| known.iter().enumerate().any(|(j, k)| k.numbers.iter().any(|(q, v, r)| !equal(v, values) && (from..=from + 2 * NEAR.1).contains(&(first[j] + q)) && (from..=to + 6).contains(&(first[j] + q)) && unit(k, *q, r).1.iter().any(|o| same(w, &k.stems[*o]))));
            if of.iter().any(|w| taken(w)) { return false }
            near.iter().any(|t| row[from..(to + 1).min(row.len())].iter().any(|(w, _)| same(w, t)))
        };
        match places.iter().filter(|p| off(&about, p.0) <= 2 && (near.is_empty() || fits(p))).min_by_key(|p| off(&about, p.0)) {
            Some((i, ..)) => if !used.contains(i) { used.push(*i) },
            None => missing.push(if places.is_empty() { format!("Nobody said {raw}.") } else { format!("{raw} was said about something else.") }),
        }
    }
    for d in &s.days {
        let day = &d.2;
        let places: Vec<usize> = (0..n).filter(|i| on(*i, d)).collect();
        match places.iter().filter(|i| off(&about, **i) <= 2).min_by_key(|i| off(&about, **i)) {
            Some(i) => if !used.contains(i) { used.push(*i) },
            None => missing.push(if places.is_empty() { format!("Nobody said {}.", shown(day)) } else { format!("{} was said about something else.", shown(day)) }),
        }
    }
    for (i, inside) in &s.names {
        let t = s.stems[*i].as_str();
        if !inside && !known.iter().any(|k| k.names.iter().any(|(j, _)| k.stems[*j] == t)) { continue }
        // The lines that are about the rest of the sentence.
        let rest: Vec<usize> = about.iter().copied().filter(|k| mine.iter().any(|m| *m != t && !plain(m) && has(*k, m))).collect();
        let places: Vec<usize> = (0..n).filter(|k| has(*k, t)).collect();
        let name = sentence.split_whitespace().map(|w| w.trim_matches(|c: char| !c.is_alphanumeric())).find(|w| stem(w.to_lowercase().trim_end_matches("'s")) == t).unwrap_or(t);
        if places.is_empty() { missing.push(format!("Nobody said {name}.")) } else if !places.iter().any(|k| off(&rest, *k) <= 1) { missing.push(format!("{name} was said about something else.")) }
    }
    // A "not" has to stand near the same words, and "is not level" can't become "is level".
    let nots = |k: &Said| -> Vec<usize> { k.small.iter().enumerate().filter(|(_, w)| NOT.contains(&w.as_str()) || w.ends_with("n't")).map(|(i, _)| i).collect() };
    let turned: Vec<usize> = nots(s);
    if let Some(at) = turned.first() {
        let near: Vec<&str> = (at.saturating_sub(2)..(at + 5).min(s.stems.len())).map(|i| s.stems[i].as_str()).filter(|w| telling(w)).collect();
        if !used.iter().any(|i| nots(&known[*i]).iter().any(|q| { let at = first[*i] + q; row[at.saturating_sub(3)..(at + 8).min(row.len())].iter().any(|(w, _)| near.iter().any(|t| same(w, t))) })) { missing.push("Nobody said that it isn’t so.".into()) }
    } else {
        let is = |w: &str| ["is", "are", "was", "were", "be", "it's"].contains(&w);
        let flat = |k: &Said, i: usize| -> Option<usize> { (k.small[i].ends_with("n't") && is(k.small[i].trim_end_matches("n't")) || k.small[i] == "not" && i > 0 && is(&k.small[i - 1])).then_some(i + 1) };
        let lost = used.iter().any(|i| (0..known[*i].small.len()).filter_map(|w| flat(&known[*i], w)).filter_map(|w| known[*i].stems.get(w)).any(|w| telling(w) && s.stems.iter().enumerate().any(|(j, t)| t == w && j > 0 && is(&s.small[j - 1]))));
        if lost { missing.push("It was said that it isn’t so.".into()) }
    }
    // "Raised" can't become "reduced", and "only 19 last year" not "down from 19". What stands near the same number decides, or else the lines.
    let mut turns: Vec<usize> = vec![];
    for (at, k) in ways(&s.small.iter().map(String::as_str).collect::<Vec<_>>(), false) {
        if used.is_empty() || turns.contains(&k) { continue }
        turns.push(k);
        let near = |i: usize, from: usize, to: usize| { let small: Vec<&str> = known[i].small.iter().map(String::as_str).collect(); ways(&small, true).into_iter().filter(|(p, _)| (from..to).contains(p)).map(|(_, k)| k).collect::<Vec<_>>() };
        let number = s.numbers.iter().filter(|(p, ..)| p.abs_diff(at) <= 5).min_by_key(|(p, ..)| p.abs_diff(at));
        let by: Vec<usize> = number.iter().flat_map(|(_, v, _)| used.iter().flat_map(|i| known[*i].numbers.iter().filter(|(_, w, _)| equal(v, w)).flat_map(|(p, ..)| near(*i, p.saturating_sub(7), p + 8))).collect::<Vec<_>>()).collect();
        let lines: Vec<usize> = (0..n).filter(|i| off(&used, *i) <= 1).collect();
        // "It goes from 110 to 126" says it in figures.
        let figures = lines.iter().any(|i| known[*i].numbers.windows(2).any(|w| w[0].0 > 0 && known[*i].small[w[0].0 - 1] == "from" && known[*i].small[w[1].0 - 1] == "to" && if k == 0 { w[0].1[0] < w[1].1[0] } else { w[0].1[0] > w[1].1[0] }));
        let all: Vec<usize> = if by.is_empty() { lines.iter().flat_map(|i| near(*i, 0, usize::MAX)).collect() } else { by };
        if !all.contains(&k) && !figures { missing.push(if all.contains(&(1 - k)) { "It was said the other way round.".into() } else { format!("Nobody said that it went {}.", WAYS[k].2) }) }
    }
    let all: f64 = mine.iter().map(|t| weight(t)).sum();
    let held: f64 = mine.iter().filter(|t| used.iter().any(|k| has(*k, t))).map(|t| weight(t)).sum();
    let share = if all > 0.0 { held / all } else { 1.0 };
    if missing.is_empty() && share < 0.5 { missing.push("This wasn’t said in these words.".into()) }
    used.sort();
    json!({"text": sentence, "share": (share * 100.0).round() / 100.0, "missing": missing, "places": used.iter().map(|i| place(&text[*i])).collect::<Vec<_>>()})
}

/// "friday" as it is written.
fn shown(day: &str) -> String { day.split(' ').map(|w| if dated::names(w) && !matches!(w, "today" | "tomorrow" | "yesterday" | "tonight") { w[..1].to_uppercase() + &w[1..] } else { w.to_string() }).collect::<Vec<_>>().join(" ") }

/// "Connection" and "connector", "costing" and "cost": the same beginning, and little behind it.
fn alike(a: &str, b: &str) -> bool {
    let same = a.chars().zip(b.chars()).take_while(|(x, y)| x == y).count();
    same >= 5.max(a.chars().count().min(b.chars().count()).saturating_sub(1)) || same >= 6 && a.chars().count().max(b.chars().count()) - same <= 3
}

#[cfg(test)]
mod tests {
    use super::*;

    const MEETING: &str = "Next, the titanium. Calder raised the price by 6%. Norrholm is still at the old price, but they need 30 days instead of 12. Then we order 200 bars from Norrholm today, and keep Calder for the urgent ones. \
        Kestrel sent back three flight computers. The connector was loose on all of them. Daniel checks the torque by Wednesday. The shop is closed from the 24th until the 2nd of January.";

    fn held(said: &str) -> Vec<(String, Vec<String>)> {
        let got = run(&json!({"parts": [{"text": MEETING}], "said": said, "day": "2026-12-17"})).unwrap();
        got["said"].as_array().unwrap().iter().map(|s| (s["places"].as_array().unwrap().iter().map(|p| p["text"].as_str().unwrap().split(' ').next().unwrap()).collect::<Vec<_>>().join(" "),
            s["missing"].as_array().unwrap().iter().map(|m| m.as_str().unwrap().to_string()).collect())).collect()
    }

    #[test]
    fn a_sentence_finds_its_place() {
        assert_eq!(held("- 200 bars are ordered from Norrholm.\n- Three flight computers came back from Kestrel with a loose connector."), [("Then".into(), vec![]), ("Kestrel The".into(), vec![])]);
        // The same day in other words, and a number in figures.
        assert_eq!(held("Closed from December 24 to January 2. Kestrel returned 3 computers.").iter().flat_map(|h| h.1.clone()).collect::<Vec<_>>(), Vec::<String>::new());
    }

    #[test]
    fn what_nobody_said_is_named() {
        assert_eq!(held("Order 100 bars from Calder.")[0].1, ["Nobody said 100."]);
        assert_eq!(held("Daniel checks the torque by Friday.")[0].1, ["Nobody said Friday."]);
        assert_eq!(held("Price raised by Boeing by 6%.")[0].1, ["Nobody said Boeing."]);
        assert_eq!(held("The connector was loose on 200 computers.")[0].1, ["200 was said about something else."]);
        assert_eq!(held("Marketing plans a summer party for customers.")[0].1, ["This wasn’t said in these words."]);
        assert_eq!(held("Here is a summary:\n\nThank you.").len(), 0);
        assert_eq!(held("Calder reduced the price by 6%.")[0].1, ["It was said the other way round."]);
        assert_eq!(held("The price of Calder is up by 6%.")[0].1, Vec::<String>::new());
        assert_eq!(held("200 bars are ordered from Norrholm, down from 300.")[0].1.len(), 2);
    }
}

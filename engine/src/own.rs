//! Answers a question from a table that a person made or brought, without any AI model.
//!
//! Nobody told this program what the columns mean. It has their names, what they hold, and the values in them. The rule is the one of
//! ask.rs: every word has to mean something here, or the question isn't answered and the words that mean nothing are named. A "not"
//! that belongs to nothing is such a word, since leaving it out would turn the answer around.
//!
//! What was understood becomes conditions that a person sees and can take away. Rows where a condition can't be tested because the
//! place is empty are counted and told, since a list to work from has to say what is missing from it.

use crate::ask::{FILLER, LEADS, SOFT, Span, Word, apart, number, say, span, split, stems};
use serde_json::{Value, json};

pub struct Col { pub name: String, pub kind: String, pub values: Vec<String>, pub ahead: bool }

/// Names of dates that say something is over with. "Not renewed" is an empty "Renewed on".
const DONE: [&str; 22] = ["renew", "paid", "receiv", "back", "solv", "close", "finish", "done", "confirm", "arriv", "bill", "answer", "approv", "repair", "fix", "deliver", "complet", "return", "ship", "cancel", "sign", "invoic"];
/// Words that ask for a column without naming it. The first word of each line is what people say, the rest is what columns are called.
const KIN: [&str; 17] = [
    "end|expire|lapse|run out|terminate|valid until", "due|owed|deadline|need by|required", "start|begin", "amount|amt|worth|value|total|price|cost|spend|expense|revenue|fee|premium|balance|pay|bring|earn", "customer|client|patient|guest|tenant|member|account|company|person|name",
    "site|location|branch|office|place|address|city|store", "phone|telephone|mobile|call", "quantity|qty|pieces|units|count", "employee|technician|rep|agent|owner|assigned|who", "type|kind|category", "status|state|stage", "machine|equipment|asset|unit",
    "date|day|visit|appointment|scheduled|booked", "hours|time|duration", "note|comment|remark", "supplier|vendor", "asked|requested|app|program|software|who",
];
/// What a length of time is given in, in seconds, so that "longer than 2 minutes" can be asked of a column that holds seconds.
const UNITS: [(&str, f64); 9] = [("m", 0.001), ("second", 1.0), ("sec", 1.0), ("minut", 60.0), ("min", 60.0), ("hour", 3600.0), ("hr", 3600.0), ("day", 86400.0), ("week", 604800.0)];
const LONG: [&str; 6] = ["slow", "slower", "slowest", "long", "longer", "longest"];
const SHORT: [&str; 9] = ["fast", "faster", "fastest", "quick", "quicker", "quickest", "short", "shorter", "shortest"];
const NUMBERS: [&str; 2] = ["number", "whole"];
const TEXTS: [&str; 2] = ["text", "choice"];
const NOUNS: &str = "row record entry line item list table file database";
const MORE: &str = "together sum combined up come comes go goes get gets got show list give find see display belong left remaining already yet still currently both new they still each_ use make";

fn same(a: &str, b: &str) -> bool { a == b || a.len() >= 4 && b.len() >= 4 && (a.strip_prefix(b).or_else(|| b.strip_prefix(a))).is_some_and(|rest| ["s", "e", "d", "ed", "al", "ation", "ing", "er", "ment", "y", "ly", "r"].contains(&rest)) }

/// One form for verbs whose forms differ too much for a rule: "spent" and "spending" are both "spend".
fn root(stem: &str) -> &str {
    match stem { "spent" => "spend", "written" | "wrot" => "writ", "took" | "taken" => "tak", "sold" => "sell", "bought" => "buy", "sent" => "send", "mad" => "mak", "began" | "begun" => "begin", "brok" | "broken" => "break", "lost" => "los", _ => stem }
}
fn roots(text: &str) -> Vec<String> { stems(text).iter().map(|s| root(s).to_string()).collect() }
fn unit(stem: &str) -> Option<f64> { UNITS.iter().find(|u| u.0 == stem).map(|u| u.1) }

/// What compares with a number: which way, with how many words, and whether it is said of a length of time.
fn compares(a: &str, b: &str) -> Option<(&'static str, usize, bool)> {
    Some(match (a, b) {
        ("longer" | "slower", "than") => ("over", 2, true),
        ("shorter" | "faster" | "quicker", "than") => ("under", 2, true),
        ("more" | "greater" | "higher" | "bigger" | "larger", "than") => ("over", 2, false),
        ("less" | "lower" | "fewer" | "smaller" | "cheaper", "than") => ("under", 2, false),
        ("over" | "above", _) => ("over", 1, false),
        ("under" | "below", _) => ("under", 1, false),
        ("least", _) => ("least", 1, false),
        ("most", _) => ("most", 1, false),
        _ => return None,
    })
}

struct Reader<'a> { w: Vec<Word>, used: Vec<bool>, cols: &'a [Col], stems: Vec<Vec<String>>, conds: Vec<(usize, Value, String)>, notes: Vec<String>, seen: Vec<usize> }

impl Reader<'_> {
    fn stem(&self, i: usize) -> &str { self.w.get(i).map_or("", |w| w.stem.as_str()) }
    fn raw(&self, i: usize) -> &str { self.w.get(i).map_or("", |w| w.raw.as_str()) }
    fn free(&self, i: usize) -> bool { i < self.w.len() && !self.used[i] }
    fn take(&mut self, from: usize, n: usize) { for k in from..(from + n).min(self.used.len()) { self.used[k] = true } }
    fn at(&self, i: usize, phrase: &[String]) -> bool { !phrase.is_empty() && i + phrase.len() <= self.w.len() && phrase.iter().enumerate().all(|(k, p)| !self.used[i + k] && same(&self.w[i + k].stem, p)) }

    /// The column that is named at this word, and with how many words. A whole name goes before a part of one.
    fn named(&self, i: usize, kinds: &[&str]) -> Option<(usize, usize)> {
        if !self.free(i) { return None }
        let may = |c: &usize| kinds.is_empty() || kinds.contains(&self.cols[*c].kind.as_str());
        let mut best: Option<(usize, usize, usize)> = None;
        for c in (0..self.cols.len()).filter(may) {
            let name = &self.stems[c];
            for from in 0..name.len() { for to in (from + 1..=name.len()).rev() {
                if !self.at(i, &name[from..to]) { continue }
                let weight = (to - from) * 10 + if to - from == name.len() { 5 } else { 0 };
                if best.is_none_or(|b| weight > b.2) { best = Some((c, to - from, weight)) }
                break;
            } }
        }
        best.map(|b| (b.0, b.1))
    }
    /// The column that is meant by a word for its kind, when exactly one fits.
    fn kin(&self, i: usize, kinds: &[&str]) -> Option<(usize, usize)> {
        for line in KIN {
            let words: Vec<Vec<String>> = line.split('|').map(roots).collect();
            let Some(hit) = words.iter().filter(|p| self.at(i, p)).max_by_key(|p| p.len()) else { continue };
            let fits: Vec<usize> = (0..self.cols.len()).filter(|&c| (kinds.is_empty() || kinds.contains(&self.cols[c].kind.as_str())) && self.stems[c].iter().any(|s| words.iter().any(|p| p.len() == 1 && same(s, &p[0])))).collect();
            if let [one] = fits[..] { return Some((one, hit.len())) }
        }
        None
    }
    /// A "not" just before this word, with only small words between them.
    fn denied(&mut self, i: usize) -> bool {
        for k in (i.saturating_sub(4)..i).rev() {
            if ["not", "no", "without", "never", "nobody", "missing"].contains(&self.raw(k)) && !self.used[k] { self.used[k] = true; return true }
            if !self.used[k] && !["have", "be", "been", "get", "a", "an", "any", "has", "did", "do"].contains(&self.raw(k)) && !["have", "be", "do"].contains(&self.stem(k)) { return false }
        }
        false
    }
    fn add(&mut self, c: usize, cond: Value, said: String) { self.seen.push(c); self.conds.push((c, cond, said)) }
    /// A condition on a number, as "is over 60".
    fn compare(&mut self, c: usize, is: &str, v: f64) {
        let v = if v.fract() == 0.0 { json!(v as i64) } else { json!((v * 1e6).round() / 1e6) };
        let word = match is { "least" => "at least", "most" => "at most", way => way };
        self.add(c, json!({"column": self.cols[c].name, "is": is, "value": v}), format!("{} is {word} {v}", self.cols[c].name));
    }
    /// The columns that these words name as well as column `c`: "tokens" for Tokens read and Tokens written. Where the question has
    /// another word of one of the names, that one is meant.
    fn alike(&mut self, c: usize, i: usize, long: usize, kinds: &[&str]) -> Vec<usize> {
        let says: Vec<String> = self.w[i..i + long].iter().map(|w| w.stem.clone()).collect();
        let holds = |name: &Vec<String>| name.windows(long).any(|p| p.iter().zip(&says).all(|(a, b)| same(b, a)));
        if self.stems[c].len() == long || !holds(&self.stems[c]) { return vec![c] }
        let all: Vec<usize> = (0..self.cols.len()).filter(|&k| kinds.contains(&self.cols[k].kind.as_str()) && holds(&self.stems[k])).collect();
        let more: Vec<Vec<usize>> = all.iter().map(|&k| (0..self.w.len()).filter(|&j| self.free(j) && !(i..i + long).contains(&j) && self.stems[k].iter().any(|s| same(&self.w[j].stem, s))).collect()).collect();
        let most = more.iter().map(Vec::len).max().unwrap_or(0);
        if most == 0 { return all }
        for j in more.iter().filter(|m| m.len() == most).flatten() { self.used[*j] = true }
        all.iter().zip(&more).filter(|(_, m)| m.len() == most).map(|(k, _)| *k).collect()
    }
    /// The column whose values are put in order: "which model is the slowest", "the cheapest site", "top 3 customers".
    fn ranked(&self, i: usize, next: usize) -> Option<(usize, usize, usize)> {
        let asks = |k: usize| (0..=k).any(|j| ["which", "what", "who"].contains(&self.raw(j)));
        (0..self.w.len()).filter(|&k| k == next || k < i && asks(k)).find_map(|k| self.named(k, &TEXTS).or_else(|| self.kin(k, &TEXTS)).filter(|(c, _)| !self.conds.iter().any(|d| d.0 == *c)).map(|(c, long)| (c, k, long)))
    }
}

fn finished(name: &[String]) -> bool { name.iter().any(|s| DONE.iter().any(|d| s.starts_with(d))) }
/// A column that holds how long something took. "Miles/day" holds a speed.
fn timed(c: &Col, name: &[String]) -> bool { NUMBERS.contains(&c.kind.as_str()) && !moneyed(c, name) && !c.name.contains('/') && !name.iter().any(|s| s == "per") && name.iter().any(|s| unit(s).is_some() || ["duration", "tim", "elaps", "tak"].contains(&s.as_str())) }
fn moneyed(c: &Col, name: &[String]) -> bool { ["number", "whole"].contains(&c.kind.as_str()) && name.iter().any(|s| stems("amount worth value total price cost revenue fee premium balance pay salary income amt").iter().any(|m| same(s, m))) }

/// What a question asks of a table with these columns. `title` is how the table is called.
pub fn read(question: &str, title: &str, cols: &[Col], today: i64) -> Value {
    let mut asked = question.to_lowercase();
    for lead in LEADS.split('|') { if let Some(rest) = asked.strip_prefix(lead).filter(|r| r.starts_with([' ', ','])) { asked = rest.trim_start_matches([' ', ',']).to_string(); break } }
    let asked = asked.replace("within the next", "in the next").replace("within", "in the next").replace("in less than", "in the next").replace("in the next the next", "in the next").replace("over the next", "in the next").replace("n't", " not");
    let w: Vec<Word> = split(&asked).into_iter().map(|mut w| { if w.raw == "unconfirmed" || w.raw.starts_with("un") && w.raw.len() > 6 && !["under", "until", "unit", "units", "union", "unique", "university"].contains(&w.raw.as_str()) { w.sign = true } w }).collect();
    // "Unpaid" is "not paid", said in one word.
    let mut words: Vec<Word> = vec![];
    for one in w { if one.sign && one.raw.starts_with("un") { words.extend(split(&format!("not {}", &one.raw[2..]))) } else { words.push(one) } }
    for one in &mut words { one.stem = root(&one.stem).to_string() }
    let names: Vec<Vec<String>> = cols.iter().map(|c| roots(&c.name).into_iter().filter(|s| !["on", "at", "of", "the", "in", "a"].contains(&s.as_str())).collect()).collect();
    let mut r = Reader { used: vec![false; words.len()], w: words, cols, stems: names, conds: vec![], notes: vec![], seen: vec![] };
    let n = r.w.len();
    let titles = roots(title);

    // Values that stand in the table, the longest first: "Memorial Dr" in Site.
    let mut held: Vec<(usize, &String, Vec<String>)> = cols.iter().enumerate().filter(|(_, c)| c.kind == "text" || c.kind == "choice").flat_map(|(i, c)| c.values.iter().map(move |v| (i, v, roots(v)))).filter(|(_, v, s)| !s.is_empty() && s.len() <= 8 && crate::base::truth(v).is_none() && s.iter().any(|x| x.parse::<f64>().is_err() && !FILLER.split_whitespace().any(|f| f == x))).collect();
    held.sort_by_key(|h| std::cmp::Reverse((h.2.len(), h.1.len())));
    // A word that is a column's whole name means the column, also where a value is called the same: the column Model, and "The model".
    let alone: Vec<String> = r.stems.iter().filter(|name| name.len() == 1).map(|name| name[0].clone()).collect();
    let mut equal: Vec<(usize, Vec<String>, bool)> = vec![];
    for i in 0..n {
        if r.used[i] { continue }
        let asks = i > 0 && ["which", "what", "per", "by", "each", "every"].contains(&r.raw(i - 1)) && r.named(i, &TEXTS).or_else(|| r.kin(i, &TEXTS)).is_some();
        let Some((c, v, s)) = held.iter().find(|(c, _, s)| r.at(i, s) && !(s.len() == 1 && (asks || r.stems[*c].iter().chain(&alone).any(|x| same(x, &s[0]))))) else { continue };
        let (c, v, long) = (*c, (*v).clone(), s.len());
        let not = r.denied(i);
        r.take(i, long);
        match equal.iter_mut().find(|e| e.0 == c && e.2 == not) { Some(e) => { if !e.1.contains(&v) { e.1.push(v) } } None => equal.push((c, vec![v], not)) }
    }
    for i in 1..n.saturating_sub(1) { if !r.used[i] && ["or", "and"].contains(&r.raw(i)) && r.used[i - 1] && r.used[i + 1] { r.used[i] = true } }
    let pair = equal.iter().find(|e| e.1.len() > 1 && !e.2).map(|e| e.0);
    for (c, values, not) in equal {
        let said = format!("{} is{} {}", cols[c].name, if not { "n't" } else { "" }, values.join(" or "));
        r.add(c, json!({"column": cols[c].name, "is": if not { "not" } else { "equals" }, "values": values}), said);
    }

    // How it is grouped: "per location", "by type", "for each customer", and by a time: "per month", "weekly".
    let mut by = None;
    let mut step = None;
    for i in 0..n { if by.is_none() && r.free(i) && ["per", "by", "each", "every"].contains(&r.raw(i)) { if let Some((c, long)) = r.named(i + 1, &["text", "choice", "yes", "date"]).or_else(|| r.kin(i + 1, &["text", "choice"])) { if cols[c].kind != "date" || r.raw(i) != "by" { by = Some(c); r.seen.push(c); r.take(i, long + 1) } } } }
    if by.is_none() && cols.iter().any(|c| c.kind == "date") {
        for i in 0..n {
            let (at, long) = if ["per", "by", "each", "every"].contains(&r.raw(i)) { (i + 1, 2) } else if r.raw(i).ends_with("ly") && r.named(i, &[]).is_none() { (i, 1) } else { continue };
            // "By yearly amt" names a column of amounts.
            if step.is_none() && (i..i + long).all(|k| r.free(k)) && r.named(at, &NUMBERS).is_none() { if let Some(s) = ["day", "week", "month", "year"].into_iter().find(|s| *s == r.stem(at)) { step = Some(s); r.take(i, long) } }
        }
    }

    // Yes or no, and dates that say something is done: "not confirmed", "renewed".
    let mut done: Vec<usize> = vec![];
    for i in 0..n {
        let Some((c, long)) = r.named(i, &["yes"]).or_else(|| r.named(i, &["date"]).filter(|(c, _)| finished(&r.stems[*c]) && r.stem(i).len() > 3)) else { continue };
        let not = r.denied(i);
        // "Renewed last month" and "confirmed since Monday" are about the date itself.
        if cols[c].kind == "date" && !not && span(&r.w[i + long..], today).is_some() { continue }
        r.take(i, long);
        done.push(c);
        let name = &cols[c].name;
        if cols[c].kind == "yes" { r.add(c, json!({"column": name, "is": if not { "not yes" } else { "yes" }}), format!("{name} is{} Yes", if not { "n't" } else { "" })) }
        else { r.add(c, json!({"column": name, "is": if not { "empty" } else { "filled" }}), format!("{name} is {}", if not { "empty" } else { "filled in" })) }
    }

    // Dates. The column is the one that is named, or the one that the verb means, or the only one that isn't about being done.
    let days: Vec<usize> = (0..cols.len()).filter(|&c| cols[c].kind == "date").collect();
    let open: Vec<usize> = days.iter().copied().filter(|&c| !finished(&r.stems[c])).collect();
    let mut about = None;
    for i in 0..n { if about.is_none() { if let Some((c, long)) = r.named(i, &["date"]).or_else(|| r.kin(i, &["date"])) { about = Some((c, i, long)) } } }
    let which = about.map(|a| a.0).or(open.first().copied()).or(days.first().copied());
    if step.is_some() { by = which }
    // "Over 2000" is an amount wherever there is one to compare, and "ended in January" is the last January and not the next.
    let counts = cols.iter().any(|c| ["number", "whole"].contains(&c.kind.as_str()));
    let bare = |r: &Reader, i: usize, long: usize| counts && r.raw(i + long - 1).parse::<f64>().is_ok() && (long == 2 && r.raw(i) == "over" || long == 1 && i > 0 && ["over", "above", "under", "below", "than", "least", "most"].contains(&r.raw(i - 1)));
    let gone = about.is_some_and(|a| ["ended", "expired", "lapsed", "terminated", "started", "began"].contains(&r.raw(a.1)));
    if let Some(c) = which {
        let mut i = 0;
        let mut hit = false;
        while i < n {
            if r.used[i] { i += 1; continue }
            let past = match r.raw(i) { "overdue" | "late" | "expired" | "lapsed" => 1, "past" if r.stem(i + 1) == "due" => 2, _ => 0 };
            if past > 0 {
                r.take(i, past);
                r.add(c, json!({"column": cols[c].name, "is": "between", "to": crate::supply::date(today - 1)}), format!("{} was before today", cols[c].name));
                hit = true;
            } else if let Some((s, long)) = span(&r.w[i..], today).filter(|(_, long)| (i..i + long).all(|k| r.free(k)) && !bare(&r, i, *long)) {
                let Span { from, to, words, .. } = if s.ahead.is_some() && cols[c].ahead && !gone { let (a, b) = s.ahead.unwrap_or((s.from, s.to)); Span { from: a, to: b, ahead: None, words: String::new() } } else { s };
                let mut cond = json!({"column": cols[c].name, "is": "between"});
                if from > i64::MIN / 2 { cond["from"] = json!(crate::supply::date(from)) }
                if to < i64::MAX / 2 { cond["to"] = json!(crate::supply::date(to)) }
                let when = if from == to { format!("on {}", say(from, today)) } else if from > i64::MIN / 2 && to < i64::MAX / 2 { format!("from {} to {}", if from == today { "today".into() } else { say(from, today) }, say(to, today)) } else if words.is_empty() { "in that time".into() } else { words };
                r.take(i, long);
                r.add(c, cond, format!("{} is {when}", cols[c].name));
                hit = true;
                i += long;
                continue;
            }
            i += 1;
        }
        if let Some((_, i, long)) = about { if hit { r.take(i, long) } }
        if hit && about.is_none() && open.len() > 1 { r.notes.push(format!("There are several dates. This goes by {}.", cols[c].name)) }
    }

    // Empty and filled places: "without a phone", "missing an end date", "with no email".
    for i in 0..n {
        if !r.free(i) { continue }
        let empty = match r.raw(i) { "without" | "missing" | "lacking" | "blank" | "empty" => true, "no" => true, "with" => false, _ => continue };
        let mut k = i + 1;
        while ["a", "an", "any", "the", "no"].contains(&r.raw(k)) && r.free(k) { k += 1 }
        let no = (i + 1..k).any(|j| r.raw(j) == "no");
        if let Some((c, long)) = r.named(k, &[]).or_else(|| r.kin(k, &[])) {
            r.take(i, k - i + long);
            let empty = empty || no;
            r.add(c, json!({"column": cols[c].name, "is": if empty { "empty" } else { "filled" }}), format!("{} is {}", cols[c].name, if empty { "empty" } else { "filled in" }));
        }
    }

    // Lengths of time: "longer than 2 minutes", "over 3 hours". The one column for them, in whatever unit it is.
    let times: Vec<usize> = (0..cols.len()).filter(|&c| timed(&cols[c], &r.stems[c])).collect();
    let bare: Vec<usize> = times.iter().copied().filter(|&c| r.stems[c].len() == 1).collect();
    let time = if let [one] = times[..] { Some(one) } else if let [one] = bare[..] { Some(one) } else { None };
    let mut paced = false;
    if let Some(c) = time {
        let own = r.stems[c].iter().find_map(|s| unit(s));
        for i in 0..n {
            let Some((is, long, of)) = compares(r.raw(i), r.raw(i + 1)) else { continue };
            if !r.free(i) || i + long >= n { continue }
            let Some((v, m)) = number(&r.w[i + long..]) else { continue };
            let said = unit(r.stem(i + long + m)).filter(|_| r.free(i + long + m));
            let v = match (said, own) { (Some(a), Some(b)) => v * a / b, (None, _) if of => v, _ => continue };
            r.take(i, long + m + usize::from(said.is_some()));
            r.compare(c, is, v);
            paced = true;
        }
    }

    // Numbers: "over 5,000", "at least 3 hours". The column is named, or there is one for money, or there is only one.
    let amounts: Vec<usize> = (0..cols.len()).filter(|&c| NUMBERS.contains(&cols[c].kind.as_str())).collect();
    let money: Vec<usize> = amounts.iter().copied().filter(|&c| moneyed(&cols[c], &r.stems[c])).collect();
    let mut chosen = None;
    let mut also = vec![];
    let mut what = "rows";
    for i in 0..n { if chosen.is_none() { if let Some((c, long)) = r.named(i, &NUMBERS).or_else(|| r.kin(i, &NUMBERS)) {
        also = r.alike(c, i, long, &NUMBERS);
        let c = also.remove(0);
        chosen = Some(c);
        r.seen.push(c);
        // "How many tokens" asks what they come to, and not how many rows there are.
        if ["worth", "total", "value"].contains(&r.raw(i)) || i > 1 && r.raw(i - 2) == "how" && r.raw(i - 1) == "many" { what = "sum" }
        r.take(i, long)
    } } }
    let mut amount = chosen.or(money.first().copied()).or(if let [one] = amounts[..] { Some(one) } else { None });
    if let Some(c) = amount {
        for i in 0..n {
            let Some((is, long, false)) = compares(r.raw(i), r.raw(i + 1)) else { continue };
            if r.free(i) && i + long < n { if let Some((v, m)) = number(&r.w[i + long..]) { r.take(i, long + m); r.compare(c, is, v) } }
        }
    }

    // What is wanted: how many, how much, the highest, the next.
    let mut order: Option<(usize, bool)> = None;
    let mut few: Option<u64> = None;
    let mut rank = None;
    for i in 0..n {
        if !r.free(i) { continue }
        let (a, b) = (r.raw(i).to_string(), r.raw(i + 1).to_string());
        // "Which site has the most contracts": the rows are counted for each site, and the site with the most of them is meant.
        if ["most", "fewest", "least"].contains(&a.as_str()) && r.free(i + 1) && r.named(i + 1, &[]).is_none() && (titles.iter().any(|t| same(t, r.stem(i + 1))) || stems(NOUNS).iter().any(|x| x == r.stem(i + 1)) || i + 2 == n && b.ends_with('s')) {
            if by.is_none() { if let Some((c, k, long)) = (0..i).find_map(|k| r.named(k, &["text", "choice", "yes"]).or_else(|| r.kin(k, &["text", "choice"])).map(|(c, long)| (c, k, long))) { by = Some(c); r.take(k, long) } }
            // The title of the table stays, since it says which one is meant.
            if by.is_some() { what = "count"; rank = Some(if a == "most" { "most" } else { "fewest" }); r.take(i, if titles.iter().any(|t| same(t, r.stem(i + 1))) { 1 } else { 2 }) }
            continue;
        }
        match (a.as_str(), b.as_str()) {
            ("bring" | "brings" | "earn" | "earns", _) => { if !money.is_empty() { what = "sum"; r.take(i, 1) } }
            ("how", "many") => { if what != "sum" { what = "count" } r.take(i, 2) }
            ("how", "long") if time.is_some() => { what = "average"; amount = time; paced = true; r.take(i, 2) }
            (word, _) if time.is_some() && (LONG.contains(&word) || SHORT.contains(&word)) => {
                let down = LONG.contains(&word);
                r.take(i, 1);
                paced = true;
                if by.is_none() { if let Some((c, k, long)) = r.ranked(i, i + 1) { by = Some(c); r.seen.push(c); r.take(k, long) } else if word.ends_with("er") { by = pair } }
                if by.is_some() { what = "average"; amount = time; rank = Some(if down { "highest" } else { "lowest" }) }
                else { order = time.map(|c| (c, down)); few = number(&r.w[i + 1..]).filter(|_| r.free(i + 1)).map(|(n, m)| { r.take(i + 1, m); n as u64 }).or(few).or(Some(if word.ends_with("est") && !b.ends_with('s') { 1 } else { 5 })) }
            }
            ("how", "much") => { what = "sum"; r.take(i, 2) }
            ("number", _) if r.raw(i + 1) == "of" => { what = "count"; r.take(i, 2) }
            ("sum", _) | ("total", _) | ("altogether", _) | ("worth", _) => { if amount.is_some() { what = "sum"; r.take(i, 1) } }
            ("average", _) | ("mean", _) => { if amount.is_some() { what = "average"; r.take(i, 1) } }
            ("top" | "highest" | "biggest" | "largest" | "most" | "lowest" | "smallest" | "cheapest" | "least", _) => { if let Some(c) = amount {
                let (up, dear) = (["lowest", "smallest", "cheapest", "least"].contains(&a.as_str()), b == "expensive");
                r.take(i, 1 + usize::from(dear));
                let mut next = i + 1 + usize::from(dear);
                if let Some((v, m)) = number(&r.w[next.min(n)..]).filter(|_| r.free(next)) { few = Some(v as u64); r.take(next, m); next += m }
                // "Which model costs the most" and "top 3 customers" compare what the rows of each come to, "the cheapest model" what one costs.
                let each = dear || a == "cheapest";
                if each { r.seen.push(c) }
                let group = if by.is_some() || !(each || ["top", "most", "least"].contains(&a.as_str())) { None } else { r.ranked(i, next) };
                if let Some((g, k, long)) = group { by = Some(g); r.seen.push(g); r.take(k, long) }
                if by.is_none() { order = Some((c, !up)); few = few.or(Some(if r.raw(next).ends_with('s') { 5 } else { 1 })) }
                else if each { what = "average"; rank = Some(if up { "lowest" } else { "highest" }) }
                else if group.is_some() || what == "sum" || what == "average" { if what != "average" { what = "sum" } rank = Some(if up { "lowest" } else { "highest" }) }
                else { what = if up { "lowest" } else { "highest" } }
            } }
            ("latest" | "newest" | "last" | "earliest" | "oldest" | "first" | "next" | "soonest", _) => { if let Some(c) = which { let down = ["latest", "newest", "last"].contains(&a.as_str()); if a == "next" { r.add(c, json!({"column": cols[c].name, "is": "between", "from": crate::supply::date(today)}), format!("{} is today or later", cols[c].name)) } order = Some((c, down)); r.take(i, 1); few = number(&r.w[(i + 1).min(n)..]).filter(|_| r.free(i + 1)).map(|(n, m)| { r.take(i + 1, m); n as u64 }).or(few).or(Some(1)) } }
            _ => {}
        }
    }

    if paced { r.seen.extend(time); for i in 0..n { if r.free(i) && ["tak", "last", "need"].contains(&r.stem(i)) { r.take(i, 1) } } }
    // "What did it cost this week" and "cost per site" ask for the sum, without saying so.
    if let Some(c) = chosen { if what == "rows" && order.is_none_or(|o| o.0 != c) && !r.conds.iter().any(|k| k.0 == c) && (by.is_some() || ["what", "how"].contains(&r.raw(0)) && moneyed(&cols[c], &r.stems[c])) { what = "sum" } }
    if !also.is_empty() && (rank.is_some() || by.is_some() || order.is_some() || amount != chosen || r.conds.iter().any(|k| Some(k.0) == chosen)) {
        if let Some(c) = chosen.filter(|_| amount == chosen) { r.notes.push(format!("{} would fit as well. This goes by {}.", also.iter().map(|&c| cols[c].name.as_str()).collect::<Vec<_>>().join(" or "), cols[c].name)) }
        also.clear();
    }

    // Columns that are only named, the title of the table, and words that carry nothing.
    let mut shown = vec![];
    for i in 0..n { if let Some((c, long)) = r.named(i, &[]).or_else(|| r.kin(i, &[])) { shown.push(c); r.seen.push(c); r.take(i, long) } }
    let nouns = roots(NOUNS);
    let small: Vec<String> = roots(FILLER).into_iter().chain(roots(MORE)).chain(SOFT.split(' ').map(String::from)).collect();
    // A column that is called by its whole name of several words says which table is meant, as well as the table's own name does.
    let mut named = !shown.is_empty() || r.stems.iter().any(|name| name.len() > 1 && (0..n).any(|i| i + name.len() <= n && name.iter().enumerate().all(|(k, p)| same(&r.w[i + k].stem, p))));
    for i in 0..n {
        if r.used[i] { continue }
        let stem = r.stem(i).to_string();
        if titles.iter().any(|t| same(t, &stem) || stem.len() >= 5 && apart(t, &stem) <= 1) { named = true; r.used[i] = true }
        else if nouns.contains(&stem) || small.contains(&stem) || small.iter().any(|s| s == r.raw(i)) || ["list", "show", "find", "give", "be", "have", "do", "and"].contains(&stem.as_str()) { r.used[i] = true }
    }
    let mut unknown: Vec<(usize, String)> = (0..n).filter(|&i| !r.used[i]).map(|i| (i, r.raw(i).to_string())).collect();
    // What the rows are called: "how many appointments …", "which jobs …". Inside one table, that can only mean its rows.
    let mut rows_are = None;
    if let Some(k) = unknown.iter().position(|(i, word)| word.ends_with('s') && word.len() > 3 && (*i == 0 || (0..*i).all(|j| r.used[j]) && matches!(r.raw(i - 1), "many" | "which" | "what" | "all" | "show" | "list" | "of" | "worth"))) { rows_are = Some(unknown.remove(k).1) }
    let mut seen: Vec<String> = r.seen.iter().map(|&c| cols[c].name.clone()).collect();
    seen.sort();
    seen.dedup();
    json!({"where": r.conds.iter().map(|c| c.1.clone()).collect::<Vec<_>>(), "said": r.conds.iter().map(|c| c.2.clone()).collect::<Vec<_>>(), "what": what, "amount": if ["sum", "average", "highest", "lowest"].contains(&what) { amount.map(|c| cols[c].name.clone()) } else { None }, "also": also.iter().map(|&c| cols[c].name.clone()).collect::<Vec<_>>(), "step": step, "seen": seen, "money": money.first().map(|c| cols[*c].name.clone()),
        "by": by.map(|c| cols[c].name.clone()), "sort": order.map(|o| cols[o.0].name.clone()), "down": order.is_some_and(|o| o.1), "few": few, "rank": rank, "unknown": unknown.into_iter().map(|u| u.1).collect::<Vec<_>>(), "rows": rows_are, "named": named, "notes": r.notes})
}

#[cfg(test)]
mod tests {
    use super::*;
    fn col(name: &str, kind: &str, values: &[&str], ahead: bool) -> Col { Col { name: name.into(), kind: kind.into(), values: values.iter().map(|v| v.to_string()).collect(), ahead } }
    fn contracts(q: &str) -> Value {
        let cols = [col("Customer", "text", &["Rudy's Diner", "Keller Pump Co"], false), col("Site", "choice", &["Memorial Dr", "Main"], false), col("Yearly Amt", "number", &[], false), col("End Date", "date", &[], true), col("Renewed on", "date", &[], false), col("Phone", "text", &[], false)];
        read(q, "Contracts", &cols, crate::base::days("2026-12-23").unwrap())
    }
    fn visits(q: &str) -> Value {
        let cols = [col("Patient", "text", &["Ann Lee", "Omar Diaz"], false), col("Date", "date", &[], true), col("Location", "choice", &["Eastside", "Downtown"], false), col("Confirmed", "yes", &[], false), col("Type", "choice", &["Cleaning", "Root canal"], false)];
        read(q, "january list", &cols, crate::base::days("2026-12-23").unwrap())
    }

    fn calls(q: &str) -> Value {
        let cols = [col("Day", "date", &[], false), col("Asked by", "text", &["Assistant", "Invoice reader"], false), col("For", "text", &["Question", "Program"], false), col("Model", "text", &["Claude Sonnet 5.6", "qwen2.5:7b"], false), col("Counted by", "choice", &["The model", "RattleOS"], false),
            col("Seconds", "number", &[], false), col("First word", "number", &[], false), col("Tokens read", "whole", &[], false), col("Tokens written", "whole", &[], false), col("Cost", "number", &[], false)];
        read(q, "AI calls", &cols, crate::base::days("2026-12-24").unwrap())
    }

    #[test]
    fn what_something_cost_and_how_long_it_took() {
        let of = |q: &str| { let a = calls(q); assert_eq!(a["unknown"], json!([]), "{q}: {a}"); (a["what"].as_str().unwrap().to_string(), a["amount"].as_str().unwrap_or("").to_string(), a["by"].as_str().unwrap_or("").to_string(), a["rank"].as_str().unwrap_or("").to_string()) };
        let is = |a: &str, b: &str, c: &str, d: &str| (a.to_string(), b.to_string(), c.to_string(), d.to_string());
        for (q, said) in [
            ("What did AI cost this week?", is("sum", "Cost", "", "")), ("How much have we spent on AI?", is("sum", "Cost", "", "")), ("cost per model", is("sum", "Cost", "Model", "")),
            ("Which model costs the most?", is("sum", "Cost", "Model", "highest")), ("Which app costs the least?", is("sum", "Cost", "Asked by", "lowest")), ("What is the cheapest model?", is("average", "Cost", "Model", "lowest")),
            ("Which model is the slowest?", is("average", "Seconds", "Model", "highest")), ("Which is faster, Claude Sonnet 5.6 or qwen2.5:7b?", is("average", "Seconds", "Model", "lowest")), ("How long does the assistant take?", is("average", "Seconds", "", "")),
            ("Which model writes the most tokens?", is("sum", "Tokens written", "Model", "highest")), ("How many calls per day?", is("count", "", "Day", "")),
        ] { assert_eq!(of(q), said, "{q}") }
        // One answer to two questions: what it came to, and the slowest first.
        let both = calls("What did AI cost this week, and what was slow?");
        assert_eq!((&both["what"], &both["amount"], &both["sort"], &both["down"], &both["unknown"]), (&json!("sum"), &json!("Cost"), &json!("Seconds"), &json!(true), &json!([])), "{both}");
        // The unit that is said is turned into the one that the column has.
        for (q, n) in [("which calls took longer than 60 seconds", 60), ("calls over 2 minutes", 120), ("calls longer than 45", 45)] { assert_eq!(calls(q)["where"], json!([{"column": "Seconds", "is": "over", "value": n}]), "{q}") }
        assert_eq!((&calls("AI cost per month")["step"], &calls("weekly cost")["step"]), (&json!("month"), &json!("week")));
        // Two columns are called tokens. Both are told, and where one has to lead, it is said which.
        let both = calls("How many tokens did we use this month?");
        assert_eq!((&both["amount"], &both["also"], &both["notes"]), (&json!("Tokens read"), &json!(["Tokens written"]), &json!([])), "{both}");
        assert_eq!(calls("Which model uses the most tokens?")["notes"], json!(["Tokens written would fit as well. This goes by Tokens read."]));
        // Two groupings at once can't be shown, and a table without durations doesn't know what slow is.
        assert_eq!(calls("cost per model per month")["unknown"], json!(["per", "month"]));
        assert_eq!(contracts("which contract is the slowest")["unknown"], json!(["slowest"]));
        assert_eq!(contracts("top 3 customers")["by"], json!("Customer"));
        assert_eq!((&contracts("cheapest contract")["by"], &contracts("cheapest contract")["few"]), (&Value::Null, &json!(1)));
    }

    #[test]
    fn what_the_first_people_asked_is_understood() {
        for q in ["Which contracts end in the next 60 days?", "which contracts run out within 60 days", "contracts expiring in the next 60 days", "Show me contracts that expire within 60 days"] {
            let said = contracts(q);
            assert_eq!((&said["unknown"], &said["where"]), (&json!([]), &json!([{"column": "End Date", "is": "between", "from": "2026-12-23", "to": "2027-02-21"}])), "{q}: {said}");
        }
        let said = contracts("what are the contracts worth that end in the next 60 days and are not renewed");
        assert_eq!((&said["unknown"], &said["what"], &said["amount"], said["where"].as_array().unwrap().len()), (&json!([]), &json!("sum"), &json!("Yearly Amt"), 2), "{said}");
        for q in ["Who hasn't confirmed for the next two days?", "who is unconfirmed in the next two days", "patients not confirmed for the next two days", "Which appointments in the next 2 days are not confirmed yet?"] {
            let said = visits(q);
            assert_eq!(said["unknown"], json!([]), "{q}: {said}");
            let all = said["where"].as_array().unwrap();
            assert!(all.contains(&json!({"column": "Confirmed", "is": "not yes"})) && all.contains(&json!({"column": "Date", "is": "between", "from": "2026-12-23", "to": "2026-12-25"})), "{q}: {said}");
        }
        assert_eq!(visits("how many appointments per location")["unknown"], json!([]));
        let said = visits("how many jobs per location");
        assert_eq!((&said["what"], &said["by"], &said["unknown"], &said["rows"]), (&json!("count"), &json!("Location"), &json!([]), &json!("jobs")), "{said}");
        assert_eq!(visits("unconfirmed root canals at Eastside tomorrow")["where"].as_array().unwrap().len(), 4);
    }

    #[test]
    fn a_word_that_means_nothing_here_is_named() {
        for (q, word) in [("which contracts end in the next 60 days in Tulsa", "tulsa"), ("contracts that are not profitable", "not"), ("how many contracts does Nimbus have", "nimbus")] {
            assert!(contracts(q)["unknown"].as_array().unwrap().contains(&json!(word)), "{q}: {}", contracts(q));
        }
    }

    #[test]
    fn amounts_order_and_empty_places() {
        assert_eq!(contracts("contracts over $5,000")["where"], json!([{"column": "Yearly Amt", "is": "over", "value": 5000}]));
        assert_eq!(contracts("contracts without a phone")["where"], json!([{"column": "Phone", "is": "empty"}]));
        assert_eq!(contracts("contracts without an end date")["where"], json!([{"column": "End Date", "is": "empty"}]));
        let said = contracts("top 5 contracts");
        assert_eq!((&said["sort"], &said["down"], &said["few"], &said["unknown"]), (&json!("Yearly Amt"), &json!(true), &json!(5), &json!([])), "{said}");
        assert_eq!(contracts("contracts at Memorial Dr or Main")["where"], json!([{"column": "Site", "is": "equals", "values": ["Memorial Dr", "Main"]}]));
        assert_eq!(contracts("average yearly amt by site")["by"], json!("Site"));
        assert_eq!(contracts("What is the average yearly amt?")["named"], json!(true));
        for (q, rank) in [("which site has the most contracts", "most"), ("Which site has the fewest contracts?", "fewest")] {
            let said = contracts(q);
            assert_eq!((&said["by"], &said["what"], &said["rank"], &said["unknown"]), (&json!("Site"), &json!("count"), &json!(rank), &json!([])), "{said}");
        }
        assert_eq!(contracts("what do the contracts bring in a year")["what"], json!("sum"));
        assert_eq!(contracts("contracts that end in january")["where"][0]["from"], json!("2027-01-01"));
        assert_eq!(contracts("contracts that ended in january")["where"][0]["from"], json!("2026-01-01"));
        let said = contracts("total yearly amt per site over 2000");
        assert_eq!((&said["where"], &said["by"], &said["what"]), (&json!([{"column": "Yearly Amt", "is": "over", "value": 2000}]), &json!("Site"), &json!("sum")), "{said}");
        assert_eq!(contracts("contracts that end in 2028")["where"][0]["to"], json!("2028-12-31"));
    }
}

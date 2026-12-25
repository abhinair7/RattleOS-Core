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

/// `core` is what the column is called in its own table, if that is another one: the "City" in "Customer City". `also` are other names
/// for what it names.
pub struct Col { pub name: String, pub kind: String, pub values: Vec<String>, pub ahead: bool, pub core: Option<String>, pub also: Vec<String> }
impl Col { fn mine(&self) -> bool { self.core.is_none() } }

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
const MORE: &str = "guy guys folk anybody anyone everybody everyone together sum combined up come comes go goes get gets got show list give find see display belong left remaining already yet still currently both new they still each_ use make";

pub fn same(a: &str, b: &str) -> bool { a == b || a.len() >= 4 && b.len() >= 4 && (a.strip_prefix(b).or_else(|| b.strip_prefix(a))).is_some_and(|rest| ["s", "e", "d", "ed", "al", "ation", "ing", "er", "ment", "y", "ly", "r"].contains(&rest)) }

/// How people shorten the names of columns, and what they stand for.
const SHORTENED: [(&str, &str); 44] = [("amt", "amount"), ("qty", "quantity"), ("cust", "customer"), ("inv", "invoice"), ("acct", "account"), ("exp", "expire"), ("insp", "inspection"), ("med", "medical"), ("dept", "department"), ("mgr", "manager"), ("addr", "address"),
    ("emp", "employee"), ("desc", "description"), ("svc", "service"), ("maint", "maintenance"), ("equip", "equipment"), ("hrs", "hour"), ("hr", "hour"), ("avg", "average"), ("tot", "total"), ("bal", "balance"), ("pmt", "payment"), ("pymt", "payment"), ("rcvd", "received"), ("recd", "received"),
    ("appt", "appointment"), ("veh", "vehicle"), ("lic", "license"), ("cert", "certificate"), ("loc", "location"), ("mfr", "manufacturer"), ("mfg", "manufacturing"), ("wt", "weight"), ("wgt", "weight"), ("sched", "scheduled"), ("compl", "completed"), ("del", "delivery"), ("pu", "pickup"), ("tel", "telephone"),
    ("ref", "reference"), ("yr", "year"), ("mo", "month"), ("wk", "week"), ("whse", "warehouse")];

/// One form for verbs whose forms differ too much for a rule: "spent" and "spending" are both "spend".
pub fn root(stem: &str) -> &str {
    match stem { "spent" => "spend", "written" | "wrot" => "writ", "took" | "taken" => "tak", "sold" => "sell", "bought" => "buy", "sent" => "send", "mad" => "mak", "began" | "begun" => "begin", "brok" | "broken" => "break", "lost" => "los", _ => stem }
}
pub fn roots(text: &str) -> Vec<String> { stems(text).iter().map(|s| root(s).to_string()).collect() }
/// "Hourly" is a way to be paid, and not the word "hours". So a value that ends like this has to be said like this.
pub fn as_said(value: &str, question: &str) -> bool {
    let ly = |t: &str| t.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|w| w.len() > 4 && w.ends_with("ly")).map(String::from).collect::<Vec<_>>();
    let heard = ly(question);
    ly(value).iter().all(|w| heard.contains(w))
}
/// The words of a column's name, with short forms written out: "PU Date" is the date of the pickup.
pub fn full(name: &str) -> Vec<String> { name.split_whitespace().flat_map(|w| roots(SHORTENED.iter().find(|s| w.trim_end_matches('.').eq_ignore_ascii_case(s.0)).map_or(w, |s| s.1))).collect() }
/// A question with the short forms written out that stand in the names of these columns.
pub fn written_out<'a>(question: &str, names: impl Iterator<Item = &'a str>) -> String {
    let used: Vec<String> = names.flat_map(|n| n.split_whitespace().map(|w| w.trim_end_matches('.').to_lowercase()).collect::<Vec<_>>()).filter(|w| SHORTENED.iter().any(|s| s.0 == w)).collect();
    question.split(' ').map(|w| {
        let bare = w.trim_matches(|c: char| !c.is_alphanumeric()).to_lowercase();
        SHORTENED.iter().find(|s| s.0 == bare && used.contains(&bare)).map_or(w.to_string(), |s| w.to_lowercase().replacen(s.0, s.1, 1))
    }).collect::<Vec<_>>().join(" ")
}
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

struct Reader<'a> { w: Vec<Word>, used: Vec<bool>, cols: &'a [Col], stems: Vec<Vec<String>>, core: Vec<Vec<String>>, titles: Vec<String>, conds: Vec<(usize, Value, String)>, notes: Vec<String>, seen: Vec<usize> }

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
                // "Customer" alone doesn't mean the customer's city.
                if !self.at(i, &name[from..to]) || !self.core[c].is_empty() && !name[from..to].iter().any(|s| self.core[c].contains(s)) { continue }
                // The "fuel" of Fuel Log says which table is meant, and not its column Fuel Card.
                if to - from < name.len() && self.core[c].is_empty() && name[from..to].iter().all(|s| self.titles.iter().any(|t| same(t, s))) { continue }
                let weight = (to - from) * 10 + if to - from == name.len() { 5 } else if name[from..to] == self.core[c][..] { 4 } else { 0 };
                if best.is_none_or(|b| weight > b.2) { best = Some((c, to - from, weight)) }
                break;
            } }
            if self.cols[c].also.iter().any(|s| same(&self.w[i].stem, s)) && best.is_none_or(|b| b.2 < 12) { best = Some((c, 1, 12)) }
        }
        best.map(|b| (b.0, b.1))
    }
    /// The column that is meant by a word for its kind, when exactly one fits.
    fn kin(&self, i: usize, kinds: &[&str]) -> Option<(usize, usize)> {
        for line in KIN {
            let words: Vec<Vec<String>> = line.split('|').map(roots).collect();
            let Some(hit) = words.iter().filter(|p| self.at(i, p)).max_by_key(|p| p.len()) else { continue };
            let fits: Vec<usize> = (0..self.cols.len()).filter(|&c| (kinds.is_empty() || kinds.contains(&self.cols[c].kind.as_str())) && (if self.core[c].is_empty() { &self.stems[c] } else { &self.core[c] }).iter().any(|s| words.iter().any(|p| p.len() == 1 && same(s, &p[0])))).collect();
            if let [one] = fits[..] { return Some((one, hit.len())) }
        }
        None
    }
    /// A "not" just before this word, with only small words between them.
    fn denied(&mut self, i: usize) -> bool {
        for k in (i.saturating_sub(4)..i).rev() {
            if ["not", "no", "without", "never", "nobody", "missing"].contains(&self.raw(k)) && !self.used[k] { self.used[k] = true; return true }
            if !self.used[k] && !["have", "be", "been", "get", "a", "an", "any", "has", "did", "do", "in", "at", "from", "the", "for"].contains(&self.raw(k)) && !["have", "be", "do"].contains(&self.stem(k)) { return false }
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

/// A number that only names something, as "Customer ID" or "Truck #". Adding those up means nothing.
fn label(c: &Col) -> bool { c.kind == "whole" && c.name.to_lowercase().split([' ', '_']).next_back().is_some_and(|w| ["id", "no", "no.", "nr", "nr.", "number", "code", "#", "zip", "year", "key"].contains(&w) || w.len() > 1 && w.ends_with('#')) }
fn finished(name: &[String]) -> bool { name.iter().any(|s| DONE.iter().any(|d| s.starts_with(d))) }
/// A column that holds how long something took. "Miles/day" holds a speed.
fn timed(c: &Col, name: &[String]) -> bool { NUMBERS.contains(&c.kind.as_str()) && !moneyed(c, name) && !c.name.contains('/') && !name.iter().any(|s| s == "per") && name.iter().any(|s| unit(s).is_some() || ["duration", "tim", "elaps", "tak"].contains(&s.as_str())) }
fn moneyed(c: &Col, name: &[String]) -> bool { ["number", "whole"].contains(&c.kind.as_str()) && name.iter().any(|s| stems("amount worth value total price cost revenue fee premium balance pay salary income amt").iter().any(|m| same(s, m))) }

/// What a question asks of a table with these columns. `title` is how the table is called.
pub fn read(question: &str, title: &str, cols: &[Col], today: i64) -> Value {
    let mut said = understood(question, title, cols, today);
    // A word that is part of a longer value: "Keller" for "Keller Pump Co". It counts only if it stands in one column.
    let mut left = vec![];
    for unknown in said["unknown"].as_array().cloned().unwrap_or_default() {
        let w = unknown.as_str().unwrap_or("").to_string();
        let held: Vec<&Col> = if w.chars().count() < 3 || ["not", "out", "off", "for", "the", "and", "are"].contains(&w.as_str()) { vec![] } else { cols.iter().filter(|c| c.values.iter().any(|v| v.to_lowercase().split(|c: char| !c.is_alphanumeric()).any(|p| p == w))).collect() };
        let [c] = held[..] else { left.push(unknown); continue };
        for (key, one) in [("where", json!({"column": c.name, "is": "has", "value": w})), ("said", json!(format!("{} has “{w}”", c.name)))] { if let Some(a) = said[key].as_array_mut() { a.push(one) } }
        if let Some(a) = said["seen"].as_array_mut().filter(|a| !a.contains(&json!(c.name))) { a.push(json!(c.name)) }
    }
    said["unknown"] = json!(left);
    said
}

fn understood(question: &str, title: &str, cols: &[Col], today: i64) -> Value {
    let mut asked = crate::ask::from_now(question);
    for lead in LEADS.split('|') { if let Some(rest) = asked.strip_prefix(lead).filter(|r| r.starts_with([' ', ','])) { asked = rest.trim_start_matches([' ', ',']).to_string(); break } }
    let asked = asked.replace("other than", "not").replace("apart from", "not").replace("except for", "not").replace("except", "not").replace("excluding", "not").replace("within the next", "in the next").replace("within", "in the next").replace("in less than", "in the next").replace("in the next the next", "in the next").replace("over the next", "in the next").replace("n't", " not")
        .replace("broken out by", "by").replace("broken down by", "by").replace("split by", "by").replace("grouped by", "by").replace(" at all", "").replace("picked up", "pickup").replace("picking up", "pickup").replace("pick up", "pickup")
        .replace("owe us money", "have not paid").replace("owes us money", "has not paid").replace("owe us", "have not paid").replace("owes us", "has not paid");
    let w: Vec<Word> = split(&asked).into_iter().map(|mut w| { if w.raw.starts_with("un") && w.raw.len() > 5 && !["under", "until", "unit", "units", "union", "unions", "unique", "university", "unless", "uncles", "unisex", "united"].contains(&w.raw.as_str()) { w.sign = true } w }).collect();
    // "Unpaid" is "not paid", said in one word.
    let mut words: Vec<Word> = vec![];
    for one in w { if one.sign && one.raw.starts_with("un") { words.extend(split(&format!("not {}", &one.raw[2..]))) } else { words.push(one) } }
    for one in &mut words { one.stem = root(&one.stem).to_string() }
    let called = |name: &str| -> Vec<String> { full(name).into_iter().filter(|s| !["on", "at", "of", "the", "in", "a"].contains(&s.as_str())).collect() };
    let names: Vec<Vec<String>> = cols.iter().map(|c| called(&c.name)).collect();
    let core = cols.iter().map(|c| c.core.as_deref().map_or(vec![], called)).collect();
    let mut r = Reader { used: vec![false; words.len()], w: words, cols, stems: names, core, titles: roots(title), conds: vec![], notes: vec![], seen: vec![] };
    let n = r.w.len();
    let titles = roots(title);

    // Values that stand in the table, the longest first: "Memorial Dr" in Site.
    let mut held: Vec<(usize, &String, Vec<String>)> = cols.iter().enumerate().filter(|(_, c)| c.kind == "text" || c.kind == "choice").flat_map(|(i, c)| c.values.iter().map(move |v| (i, v, roots(v)))).filter(|(_, v, s)| !s.is_empty() && s.len() <= 8 && crate::base::truth(v).is_none() && s.iter().any(|x| x.parse::<f64>().is_err() && (!FILLER.split_whitespace().any(|f| f == x) || ["business", "company", "system"].contains(&x.as_str()))))
        // "Shop" alone isn't "Our Shop".
        .filter(|(_, v, s)| v.split(|c: char| !c.is_alphanumeric()).filter(|p| !p.is_empty()).count() <= s.len() || asked.contains(&v.to_lowercase())).collect();
    held.sort_by_key(|h| std::cmp::Reverse((h.2.len(), h.1.len())));
    // A word that is a column's whole name means the column, also where a value is called the same: the column Model, and "The model".
    let alone: Vec<String> = r.stems.iter().filter(|name| name.len() == 1).map(|name| name[0].clone()).collect();
    let mut equal: Vec<(usize, Vec<String>, bool)> = vec![];
    for i in 0..n {
        if r.used[i] { continue }
        // "Did we open" is what somebody did, and not the status Open.
        let deed = i > 1 && ["we", "they", "you", "i", "he", "she", "it"].contains(&r.raw(i - 1)) && ["did", "do", "does", "have", "has"].contains(&r.raw(i - 2));
        let vague = |c: usize, s: &[String]| s.len() == 1 && FILLER.split_whitespace().any(|f| f == s[0]) && !titles.iter().chain(&r.stems[c]).any(|t| same(t, r.stem(i + 1)));
        let asks = i > 0 && ["which", "what", "per", "by", "each", "every"].contains(&r.raw(i - 1)) && r.named(i, &TEXTS).or_else(|| r.kin(i, &TEXTS)).is_some();
        let Some((c, v, s)) = held.iter().find(|(c, _, s)| r.at(i, s) && !vague(*c, s) && !(s.len() == 1 && (asks || deed || r.stems[*c].iter().chain(&alone).any(|x| same(x, &s[0]))))) else { continue };
        let (c, v, long) = (*c, (*v).clone(), s.len());
        let not = r.denied(i);
        r.take(i, long);
        if i > 1 && r.raw(i - 1) == "of" && r.raw(i - 2) == "out" { r.take(i - 2, 2) } // "Out of Memphis"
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
    // "Done by technicians" says who, and "hours worked by technician" asks for each of them.
    let doer = |r: &Reader, i: usize| r.raw(i) == "by" && i > 0 && r.raw(i + 1).ends_with('s') && (r.raw(i - 1).ends_with("ed") && !["grouped", "sorted", "ordered", "divided", "summed"].contains(&r.raw(i - 1)) || ["done", "made", "sold", "run", "written", "sent", "given", "taken", "brought"].contains(&r.raw(i - 1)));
    // "Paid by card" is the name of a column.
    let within = |r: &Reader, i: usize| i > 0 && cols.iter().any(|c| { let name: Vec<String> = c.name.to_lowercase().split_whitespace().map(String::from).collect(); name.iter().position(|x| x == "by").is_some_and(|b| b <= i && b > 0 && i - b + name.len() <= n && name.iter().enumerate().all(|(k, x)| r.raw(i - b + k) == x)) });
    // "The average amount per visit" in a list of visits is one number.
    if (0..n).any(|i| ["average", "mean"].contains(&r.raw(i))) { for i in 0..n { if ["per", "each", "every"].contains(&r.raw(i)) && titles.iter().any(|t| same(t, r.stem(i + 1))) { r.take(i, 2) } } }
    for i in 0..n { if by.is_none() && r.free(i) && ["per", "by", "each", "every"].contains(&r.raw(i)) && !doer(&r, i) && !within(&r, i) { if let Some((c, long)) = r.named(i + 1, &["text", "choice", "yes", "date"]).or_else(|| r.kin(i + 1, &["text", "choice"])) { if cols[c].kind != "date" || r.raw(i) != "by" { by = Some(c); r.seen.push(c); r.take(i, long + 1) } } } }
    if by.is_none() && cols.iter().any(|c| c.kind == "date") {
        for i in 0..n {
            let (at, long) = if ["per", "by", "each", "every"].contains(&r.raw(i)) { (i + 1, 2) } else if r.raw(i).ends_with("ly") && r.named(i, &[]).is_none() { (i, 1) } else { continue };
            // "By yearly amt" names a column of amounts.
            if step.is_none() && (i..i + long).all(|k| r.free(k)) && r.named(at, &NUMBERS).is_none() { if let Some(s) = ["day", "week", "month", "year"].into_iter().find(|s| *s == r.stem(at)) { step = Some(s); r.take(i, long) } }
        }
    }

    let days: Vec<usize> = (0..cols.len()).filter(|&c| cols[c].kind == "date").collect();
    // "Go by invoice date": which of several dates is meant, said outright.
    let mut force = None;
    for i in 1..n {
        if force.is_some() || !["by", "on"].contains(&r.raw(i)) || !["go", "goes", "going", "went", "based", "count", "counting", "judge"].contains(&r.raw(i - 1)) { continue }
        let k = i + 1 + usize::from(r.raw(i + 1) == "the");
        if let Some((c, long)) = r.named(k, &["date"]) { force = Some(c); r.take(i - 1, k + long + 1 - i) }
    }
    // "Delivered after the due date": one date of a row against another.
    let mut later: Option<usize> = None;
    let against = |r: &mut Reader, a: usize, is: &str, b: usize| { let (x, y) = (cols[a].name.clone(), cols[b].name.clone()); r.seen.push(b); r.add(a, json!({"column": x, "is": is, "other": y}), format!("{x} is {} {y}", match is { "over" => "after", "under" => "before", _ => "not after" })) };
    for i in 0..n {
        let Some((a, long)) = r.named(i, &["date"]) else { continue };
        let mut k = i + long;
        let is = match (r.raw(k), r.raw(k + 1)) { ("later", "than") => { k += 1; "over" } ("after" | "past", _) => "over", ("before", _) => "under", ("by" | "within", _) => "most", _ => continue };
        k += 1;
        while ["the", "its", "their", "his", "her"].contains(&r.raw(k)) { k += 1 }
        let Some((b, more)) = r.named(k, &["date"]).filter(|(b, _)| *b != a) else { continue };
        r.take(i, k + more - i);
        against(&mut r, a, is, b);
        later = Some(a);
    }
    // What a deadline is held against: the date or the tick that says it is done.
    let deadline = |r: &Reader, c: usize| r.stems[c].iter().any(|s| ["due", "ow", "deadlin", "need", "promis", "requir"].iter().any(|d| s.starts_with(d)));
    let due: Vec<usize> = days.iter().copied().filter(|&c| cols[c].mine() && deadline(&r, c)).collect();
    let met: Vec<usize> = (0..cols.len()).filter(|&c| cols[c].mine() && ["date", "yes"].contains(&cols[c].kind.as_str()) && !due.contains(&c) && finished(&r.stems[c].iter().filter(|s| !titles.iter().any(|t| same(t, s))).cloned().collect::<Vec<_>>())).collect();
    let pair_of = if let ([d], [m]) = (&due[..], &met[..]) { Some((*d, *m)) } else { None };
    for i in 0..n {
        let deed = |r: &Reader, k: usize, m: usize| r.stems[m].iter().any(|s| same(s, r.stem(k)) || s.len() >= 5 && r.stem(k).starts_with(s.as_str()));
        if r.raw(i) != "late" || !r.free(i) { continue }
        if later.is_some() { r.take(i, 1); if let Some((_, m)) = pair_of { for k in 0..n { if r.free(k) && deed(&r, k, m) { r.take(k, 1) } } } continue }
        let Some((d, m)) = pair_of.filter(|p| cols[p.1].kind == "date") else { continue };
        let near = [i.wrapping_sub(1), i + 1].into_iter().find(|&k| deed(&r, k, m));
        if near.is_none() && !(i > 0 && ["was", "were", "came", "arrived", "went"].contains(&r.raw(i - 1))) { continue }
        r.take(i, 1);
        if let Some(k) = near { r.take(k, 1) }
        against(&mut r, m, "over", d);
        later = Some(m);
    }

    // What was paid stands beside what was asked for: "not paid" is then less than that, also where a part was paid.
    let money = |c: usize| moneyed(&cols[c], &r.stems[c]) && cols[c].mine();
    let paid: Vec<usize> = (0..cols.len()).filter(|&c| money(c) && r.stems[c].iter().any(|s| s == "paid")).collect();
    let billed: Vec<usize> = (0..cols.len()).filter(|&c| money(c) && !paid.contains(&c) && r.stems[c].iter().all(|s| ["amount", "total", "invoic", "bill", "charg", "due"].iter().any(|d| s.starts_with(d)))).collect();
    let mut rest = None;
    if let ([p], [b]) = (&paid[..], &billed[..]) {
        for i in 0..n {
            if !["paid", "outstanding", "owe", "owed"].contains(&r.raw(i)) || !r.free(i) || r.named(i, &[]).is_some_and(|x| x.1 > 1) { continue }
            let not = r.denied(i);
            if r.raw(i) == "paid" && !not { continue }
            let (p, b) = (*p, *b);
            r.take(i, 1);
            r.seen.extend([p, b]);
            r.add(p, json!({"column": cols[p].name, "is": "under", "other": cols[b].name, "blank": true}), format!("{} is less than {}", cols[p].name, cols[b].name));
            rest = Some((b, p));
            break;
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
    let open: Vec<usize> = days.iter().copied().filter(|&c| !finished(&r.stems[c])).collect();
    let mut about = None;
    for i in 0..n { if about.is_none() { if let Some((c, long)) = r.named(i, &["date"]).or_else(|| r.kin(i, &["date"])) { about = Some((c, i, long)) } } }
    let own = |all: &[usize]| all.iter().copied().find(|&c| cols[c].mine());
    let mut which = force.or(about.map(|a| a.0)).or(later).or(own(&open)).or(own(&days));
    // "Whose leases are up in the next 60 days" is about the end, and "leases in January" could be either.
    let is = |c: usize, words: &[&str]| r.stems[c].iter().any(|s| words.iter().any(|w| s.starts_with(w)));
    let mine: Vec<usize> = days.iter().copied().filter(|&c| cols[c].mine()).collect();
    let (starts, ends): (Vec<usize>, Vec<usize>) = (mine.iter().copied().filter(|&c| is(c, &["start", "begin", "from"])).collect(), mine.iter().copied().filter(|&c| is(c, &["end", "expir", "until", "through"])).collect());
    if force.is_none() && later.is_none() && let ([a], [b]) = (&starts[..], &ends[..]) && !about.is_some_and(|x| x.0 != *a && x.0 != *b || ["start", "begin", "from", "end", "expir", "until"].iter().any(|w| r.stem(x.1).starts_with(w))) {
        let says = |words: &[&str]| (0..n).any(|i| r.free(i) && words.contains(&r.raw(i)));
        which = if says(&["up", "out", "over", "expire", "expires", "expiring", "end", "ends", "ending", "ended", "expired", "lapse", "lapses", "lapsed"]) { Some(*b) } else if says(&["new", "start", "starts", "starting", "started", "begin", "begins", "began"]) { Some(*a) } else { None };
        about = None;
    }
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
            // A day that is over makes something late only where it was a deadline.
            let due = cols[c].ahead || r.stems[c].iter().any(|s| ["due", "ow", "deadlin", "need", "promis", "requir", "end", "expir", "valid", "until", "deliver", "ship"].iter().any(|d| s.starts_with(d)));
            let past = if !due { 0 } else { match r.raw(i) { "overdue" | "late" | "expired" | "lapsed" => 1, "past" if r.stem(i + 1) == "due" => 2, "run" | "ran" if r.raw(i + 1) == "out" && (r.raw(i) == "ran" || (0..i).any(|k| ["has", "have", "already"].contains(&r.raw(k)))) => 2, _ => 0 } };
            if past > 0 {
                r.take(i, past);
                r.add(c, json!({"column": cols[c].name, "is": "between", "to": crate::supply::date(today - 1)}), format!("{} was before today", cols[c].name));
                // What was delivered isn't late any more.
                if let Some((_, m)) = pair_of.filter(|p| p.0 == c && !r.conds.iter().any(|k| k.0 == p.1)) {
                    let name = &cols[m].name;
                    if cols[m].kind == "yes" { r.add(m, json!({"column": name, "is": "not yes"}), format!("{name} isn't Yes")) } else { r.add(m, json!({"column": name, "is": "empty"}), format!("{name} is empty")) }
                }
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
        if hit && about.is_none() && open.iter().filter(|&&c| cols[c].mine()).count() > 1 { r.notes.push(format!("There are several dates. This goes by {}.", cols[c].name)) }
    }

    // Empty and filled places: "without a phone", "missing an end date", "with no email".
    for i in 0..n {
        if !r.free(i) { continue }
        let empty = match r.raw(i) { "without" | "missing" | "lacking" | "blank" => true, "need" | "needs" => true, "empty" if i == 0 || !["many", "much"].contains(&r.raw(i - 1)) => true, "no" => true, "with" => false, _ => continue };
        let mut k = i + 1;
        while ["a", "an", "any", "the", "no"].contains(&r.raw(k)) && r.free(k) { k += 1 }
        let no = (i + 1..k).any(|j| r.raw(j) == "no");
        if let Some((c, long)) = r.named(k, &[]).or_else(|| r.kin(k, &[])) {
            // "With a rate over 50" is about the amount, and that there is one goes without saying.
            if !empty && !no && NUMBERS.contains(&cols[c].kind.as_str()) && (k + long..n.min(k + long + 3)).any(|j| compares(r.raw(j), r.raw(j + 1)).is_some()) { r.take(i, 1); continue }
            r.take(i, k - i + long);
            let empty = empty || no;
            r.add(c, json!({"column": cols[c].name, "is": if empty { "empty" } else { "filled" }}), format!("{} is {}", cols[c].name, if empty { "empty" } else { "filled in" }));
        }
    }

    // Lengths of time: "longer than 2 minutes", "over 3 hours". The one column for them, in whatever unit it is.
    let times: Vec<usize> = (0..cols.len()).filter(|&c| cols[c].mine() && timed(&cols[c], &r.stems[c])).collect();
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
    let amounts: Vec<usize> = (0..cols.len()).filter(|&c| NUMBERS.contains(&cols[c].kind.as_str()) && !label(&cols[c])).collect();
    let money: Vec<usize> = amounts.iter().copied().filter(|&c| moneyed(&cols[c], &r.stems[c])).collect();
    // "A price over 20 and a cost under 5": each belongs to the column that is named right before it, or right after its number.
    for i in 0..n {
        let Some((is, long, false)) = compares(r.raw(i), r.raw(i + 1)) else { continue };
        if !r.free(i) || i + long >= n { continue }
        let Some((v, m)) = number(&r.w[i + long..]) else { continue };
        let mut k = i;
        while k > 0 && ["is", "are", "of", "was", "be"].contains(&r.raw(k - 1)) { k -= 1 }
        let before = (0..k).rev().take(5).filter_map(|j| r.named(j, &NUMBERS).filter(|(_, l)| j + l == k).map(|(c, l)| (c, j, l))).last();
        let Some((c, j, l)) = before.or_else(|| r.named(i + long + m, &NUMBERS).map(|(c, l)| (c, i + long + m, l))) else { continue };
        r.take(j, l);
        r.take(k, i - k + long + m);
        r.compare(c, is, v);
        if j > 0 && ["a", "an", "the"].contains(&r.raw(j - 1)) { r.take(j - 1, 1) }
    }
    let mut chosen = None;
    let mut also = vec![];
    let mut what = "rows";
    for i in 0..n { if chosen.is_none() { if let Some((c, long)) = r.named(i, &NUMBERS).or_else(|| r.kin(i, &NUMBERS).filter(|_| r.raw(i) != "total" || !(i + 1..n).any(|j| r.named(j, &NUMBERS).is_some()))).filter(|(c, _)| !label(&cols[*c])) {
        also = r.alike(c, i, long, &NUMBERS);
        let c = also.remove(0);
        chosen = Some(c);
        r.seen.push(c);
        // "How many tokens" asks what they come to, and not how many rows there are.
        if ["worth", "total", "value"].contains(&r.raw(i)) || i > 1 && r.raw(i - 2) == "how" && r.raw(i - 1) == "many" { what = "sum" }
        r.take(i, long)
    } } }
    let mine: Vec<usize> = amounts.iter().copied().filter(|&c| cols[c].mine()).collect();
    let mut amount = chosen.or(own(&money)).or(if let [one] = mine[..] { Some(one) } else { None });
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
    let mut distinct = None;
    for i in 0..n {
        if !r.free(i) { continue }
        let (a, b) = (r.raw(i).to_string(), r.raw(i + 1).to_string());
        // "The most open matters": what is said of the matters was read before.
        let after = (i + 1..n).find(|&k| !r.used[k]).unwrap_or(i + 1);
        // "Which site has the most contracts": the rows are counted for each site, and the site with the most of them is meant.
        // "Worked on the most units": each unit counts once, however many rows it has.
        let each = if ["most", "fewest", "least"].contains(&a.as_str()) && !titles.iter().any(|t| same(t, r.stem(i + 1))) { r.named(i + 1, &TEXTS).filter(|(c, long)| *long == r.stems[*c].len()) } else { None };
        if let Some((c, long)) = each {
            if by.is_none() { if let Some((g, k, long)) = (0..i).find_map(|k| r.named(k, &TEXTS).or_else(|| r.kin(k, &TEXTS)).filter(|(g, _)| *g != c).map(|(g, long)| (g, k, long))) { by = Some(g); r.seen.push(g); r.take(k, long) } }
            if by.is_some() { what = "count"; distinct = Some(c); rank = Some(if a == "most" { "most" } else { "fewest" }); r.take(i, 1 + long) }
            continue;
        }
        if ["most", "fewest", "least"].contains(&a.as_str()) && (r.free(i + 1) && r.named(i + 1, &NUMBERS).is_none() || r.free(after)) && (titles.iter().any(|t| same(t, r.stem(after))) || r.named(i + 1, &[]).is_none() && (stems(NOUNS).iter().any(|x| x == r.stem(i + 1)) || i + 2 == n && b.ends_with('s'))) || i + 1 == n && ["most", "fewest", "least"].contains(&a.as_str()) && amount.is_none() && r.free(i) {
            if by.is_none() { if let Some((c, k, long)) = (0..i).find_map(|k| r.named(k, &["text", "choice", "yes"]).or_else(|| r.kin(k, &["text", "choice"])).map(|(c, long)| (c, k, long))) { by = Some(c); r.take(k, long) } }
            // The title of the table stays, since it says which one is meant.
            if by.is_some() { what = "count"; rank = Some(if a == "most" { "most" } else { "fewest" }); r.take(i, if titles.iter().any(|t| same(t, r.stem(after))) { 1 } else { 2 }) }
            continue;
        }
        match (a.as_str(), b.as_str()) {
            ("bring" | "brings" | "earn" | "earns", _) => { if !money.is_empty() { what = "sum"; r.take(i, 1) } }
            ("how", "many") => {
                if what != "sum" { what = "count" }
                // "How many customers": each of them once, if that is what a column names and not what the rows are.
                let k = i + 2 + usize::from(["different", "distinct"].contains(&r.raw(i + 2)));
                if what == "count" && !titles.iter().any(|t| same(t, r.stem(k))) { distinct = r.named(k, &TEXTS).filter(|(c, long)| *long == r.stems[*c].len()).map(|f| f.0) }
                r.take(i, 2)
            }
            ("come" | "comes" | "came" | "add" | "adds" | "added", "to" | "up") if amount.is_some() => { what = "sum"; r.take(i, 2) }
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
            ("average" | "mean", "number") => {} // An average of counts would have to know what counts as none.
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
    for i in 0..n { if let Some((c, long)) = r.named(i, &[]).or_else(|| if titles.iter().any(|t| same(t, r.stem(i))) { None } else { r.kin(i, &[]) }) { shown.push(c); r.seen.push(c); r.take(i, long) } }
    let nouns = roots(NOUNS);
    let small: Vec<String> = roots(FILLER).into_iter().chain(roots(MORE)).chain(SOFT.split(' ').map(String::from)).collect();
    // A column that is called by its whole name of several words says which table is meant, as well as the table's own name does.
    let mut named = !shown.is_empty() || (0..n).any(|i| !nouns.iter().any(|x| x == r.stem(i)) && titles.iter().any(|t| same(t, r.stem(i)))) || r.stems.iter().any(|name| name.len() > 1 && (0..n).any(|i| i + name.len() <= n && name.iter().enumerate().all(|(k, p)| same(&r.w[i + k].stem, p))));
    // "Current leases", where a lease can be Current, isn't a filler. Better no answer than one about all leases.
    let state = |r: &Reader, i: usize| !titles.iter().any(|t| same(t, r.stem(i))) && titles.iter().any(|t| same(t, r.stem(i + 1))) && cols.iter().any(|c| c.mine() && ["text", "choice"].contains(&c.kind.as_str()) && c.values.len() <= 12 && c.values.iter().any(|v| roots(v)[..] == [r.stem(i).to_string()]));
    let states: Vec<bool> = (0..n).map(|i| i + 1 < n && state(&r, i)).collect();
    for i in 0..n {
        if r.used[i] || states[i] { continue }
        let stem = r.stem(i).to_string();
        if titles.iter().any(|t| same(t, &stem) || stem.len() >= 5 && apart(t, &stem) <= 1) { named = true; r.used[i] = true }
        else if ["or", "nothing", "none", "nobody", "never", "no", "not"].contains(&r.raw(i)) {} // Without them, the answer would be another one.
        else if nouns.contains(&stem) || small.contains(&stem) || small.iter().any(|s| s == r.raw(i)) || ["list", "show", "find", "give", "be", "have", "do", "and"].contains(&stem.as_str()) { r.used[i] = true }
    }
    let mut unknown: Vec<(usize, String)> = (0..n).filter(|&i| !r.used[i]).map(|i| (i, r.raw(i).to_string())).collect();
    // What the rows are called: "how many appointments …", "which jobs …". Inside one table, that can only mean its rows.
    let mut rows_are = None;
    if let Some(k) = unknown.iter().position(|(i, word)| word.ends_with('s') && word.len() > 3 && (*i == 0 || (0..*i).all(|j| r.used[j]) && matches!(r.raw(i - 1), "many" | "which" | "what" | "all" | "show" | "list" | "of" | "worth"))) { rows_are = Some(unknown.remove(k).1) }
    let mut seen: Vec<String> = r.seen.iter().map(|&c| cols[c].name.clone()).collect();
    seen.sort();
    seen.dedup();
    json!({"where": r.conds.iter().map(|c| c.1.clone()).collect::<Vec<_>>(), "said": r.conds.iter().map(|c| c.2.clone()).collect::<Vec<_>>(), "what": what, "amount": if ["sum", "average", "highest", "lowest"].contains(&what) { match rest { Some((b, p)) if amount.is_none_or(|a| a == b || a == p) => json!({"a": cols[b].name, "op": "minus", "b": cols[p].name}), _ => json!(amount.map(|c| cols[c].name.clone())) } } else { Value::Null }, "also": also.iter().map(|&c| cols[c].name.clone()).collect::<Vec<_>>(), "step": step, "seen": seen, "money": own(&money).map(|c| cols[c].name.clone()), "day": which.map(|c| cols[c].name.clone()), "distinct": distinct.map(|c| cols[c].name.clone()),
        "by": by.map(|c| cols[c].name.clone()), "sort": order.map(|o| cols[o.0].name.clone()), "down": order.is_some_and(|o| o.1), "few": few, "rank": rank, "unknown": unknown.into_iter().map(|u| u.1).collect::<Vec<_>>(), "rows": rows_are, "named": named, "notes": r.notes})
}

#[cfg(test)]
mod tests {
    use super::*;
    fn col(name: &str, kind: &str, values: &[&str], ahead: bool) -> Col { Col { name: name.into(), kind: kind.into(), values: values.iter().map(|v| v.to_string()).collect(), ahead, core: None, also: vec![] } }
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

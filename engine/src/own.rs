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
const KIN: [&str; 16] = [
    "end|expire|lapse|run out|terminate|valid until", "due|owed|deadline|need by|required", "start|begin", "amount|amt|worth|value|total|price|cost|revenue|fee|premium|balance|pay", "customer|client|patient|guest|tenant|member|account|company|person|name",
    "site|location|branch|office|place|address|city|store", "phone|telephone|mobile|call", "quantity|qty|pieces|units|count", "employee|technician|rep|agent|owner|assigned|who", "type|kind|category", "status|state|stage", "machine|equipment|asset|unit",
    "date|day|visit|appointment|scheduled|booked", "hours|time|duration", "note|comment|remark", "supplier|vendor",
];
const NOUNS: &str = "row record entry line item list table file database";
const MORE: &str = "together sum combined up come comes go goes get gets got show list give find see display belong left remaining already yet still currently both new they still each_";

fn same(a: &str, b: &str) -> bool { a == b || a.len() >= 4 && b.len() >= 4 && (a.strip_prefix(b).or_else(|| b.strip_prefix(a))).is_some_and(|rest| ["s", "e", "d", "ed", "al", "ation", "ing", "er", "ment", "y", "ly", "r"].contains(&rest)) }

struct Reader<'a> { w: Vec<Word>, used: Vec<bool>, cols: &'a [Col], stems: Vec<Vec<String>>, conds: Vec<(usize, Value, String)>, notes: Vec<String> }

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
            let words: Vec<Vec<String>> = line.split('|').map(stems).collect();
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
    fn add(&mut self, c: usize, cond: Value, said: String) { self.conds.push((c, cond, said)) }
}

fn finished(name: &[String]) -> bool { name.iter().any(|s| DONE.iter().any(|d| s.starts_with(d))) }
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
    let names: Vec<Vec<String>> = cols.iter().map(|c| stems(&c.name).into_iter().filter(|s| !["on", "at", "of", "the", "in", "a"].contains(&s.as_str())).collect()).collect();
    let mut r = Reader { used: vec![false; words.len()], w: words, cols, stems: names, conds: vec![], notes: vec![] };
    let n = r.w.len();
    let titles = stems(title);

    // Values that stand in the table, the longest first: "Memorial Dr" in Site.
    let mut held: Vec<(usize, &String, Vec<String>)> = cols.iter().enumerate().filter(|(_, c)| c.kind == "text" || c.kind == "choice").flat_map(|(i, c)| c.values.iter().map(move |v| (i, v, stems(v)))).filter(|(_, v, s)| !s.is_empty() && s.len() <= 8 && crate::base::truth(v).is_none() && s.iter().any(|x| x.parse::<f64>().is_err() && !FILLER.split_whitespace().any(|f| f == x))).collect();
    held.sort_by_key(|h| std::cmp::Reverse((h.2.len(), h.1.len())));
    let mut equal: Vec<(usize, Vec<String>, bool)> = vec![];
    for i in 0..n {
        if r.used[i] { continue }
        let Some((c, v, s)) = held.iter().find(|(c, _, s)| r.at(i, s) && !r.stems[*c].iter().any(|x| s.len() == 1 && same(x, &s[0]))) else { continue };
        let (c, v, long) = (*c, (*v).clone(), s.len());
        let not = r.denied(i);
        r.take(i, long);
        match equal.iter_mut().find(|e| e.0 == c && e.2 == not) { Some(e) => { if !e.1.contains(&v) { e.1.push(v) } } None => equal.push((c, vec![v], not)) }
    }
    for i in 1..n.saturating_sub(1) { if !r.used[i] && ["or", "and"].contains(&r.raw(i)) && r.used[i - 1] && r.used[i + 1] { r.used[i] = true } }
    for (c, values, not) in equal {
        let said = format!("{} is{} {}", cols[c].name, if not { "n't" } else { "" }, values.join(" or "));
        r.add(c, json!({"column": cols[c].name, "is": if not { "not" } else { "equals" }, "values": values}), said);
    }

    // How it is grouped: "per location", "by type", "for each customer".
    let mut by = None;
    for i in 0..n { if by.is_none() && r.free(i) && ["per", "by", "each", "every"].contains(&r.raw(i)) { if let Some((c, long)) = r.named(i + 1, &["text", "choice", "yes", "date"]).or_else(|| r.kin(i + 1, &["text", "choice"])) { if cols[c].kind != "date" || r.raw(i) != "by" { by = Some(c); r.take(i, long + 1) } } } }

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

    // Numbers: "over 5,000", "at least 3 hours". The column is named, or there is one for money, or there is only one.
    let amounts: Vec<usize> = (0..cols.len()).filter(|&c| ["number", "whole"].contains(&cols[c].kind.as_str())).collect();
    let money: Vec<usize> = amounts.iter().copied().filter(|&c| moneyed(&cols[c], &r.stems[c])).collect();
    let mut chosen = None;
    let mut what = "rows";
    for i in 0..n { if chosen.is_none() { if let Some((c, long)) = r.named(i, &["number", "whole"]).or_else(|| r.kin(i, &["number", "whole"])) { chosen = Some(c); if ["worth", "total", "value"].contains(&r.raw(i)) { what = "sum" } r.take(i, long) } } }
    let amount = chosen.or(money.first().copied()).or(if let [one] = amounts[..] { Some(one) } else { None });
    if let Some(c) = amount {
        let mut i = 0;
        while i < n {
            let (is, long) = match (r.raw(i), r.raw(i + 1)) { ("more", "than") | ("greater", "than") | ("higher", "than") => ("over", 2), ("less", "than") | ("lower", "than") | ("fewer", "than") => ("under", 2), ("over", _) | ("above", _) => ("over", 1), ("under", _) | ("below", _) => ("under", 1), ("least", _) => ("least", 1), ("most", _) => ("most", 1), _ => { i += 1; continue } };
            if r.free(i) && i + long < n { if let Some((v, m)) = number(&r.w[i + long..]) {
                let v = if v.fract() == 0.0 { json!(v as i64) } else { json!(v) };
                r.take(i, long + m);
                let word = match is { "over" => "over", "under" => "under", "least" => "at least", _ => "at most" };
                r.add(c, json!({"column": cols[c].name, "is": is, "value": v}), format!("{} is {word} {v}", cols[c].name));
            } }
            i += 1;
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
            ("how", "many") => { what = "count"; r.take(i, 2) }
            ("how", "much") => { what = "sum"; r.take(i, 2) }
            ("number", _) if r.raw(i + 1) == "of" => { what = "count"; r.take(i, 2) }
            ("sum", _) | ("total", _) | ("altogether", _) | ("worth", _) => { if amount.is_some() { what = "sum"; r.take(i, 1) } }
            ("average", _) | ("mean", _) => { if amount.is_some() { what = "average"; r.take(i, 1) } }
            ("top" | "highest" | "biggest" | "largest" | "most" | "lowest" | "smallest" | "cheapest", _) => { if let Some(c) = amount { let up = ["lowest", "smallest", "cheapest"].contains(&a.as_str()); order = Some((c, !up)); r.take(i, 1); few = number(&r.w[i + 1..]).filter(|_| r.free(i + 1)).map(|(n, m)| { r.take(i + 1, m); n as u64 }).or(few).or(Some(if b.ends_with('s') { 5 } else { 1 })); if b == "expensive" { r.take(i + 1, 1) } } }
            ("latest" | "newest" | "last" | "earliest" | "oldest" | "first" | "next" | "soonest", _) => { if let Some(c) = which { let down = ["latest", "newest", "last"].contains(&a.as_str()); if a == "next" { r.add(c, json!({"column": cols[c].name, "is": "between", "from": crate::supply::date(today)}), format!("{} is today or later", cols[c].name)) } order = Some((c, down)); r.take(i, 1); few = number(&r.w[(i + 1).min(n)..]).filter(|_| r.free(i + 1)).map(|(n, m)| { r.take(i + 1, m); n as u64 }).or(few).or(Some(1)) } }
            _ => {}
        }
    }

    // Columns that are only named, the title of the table, and words that carry nothing.
    let mut shown = vec![];
    for i in 0..n { if let Some((c, long)) = r.named(i, &[]).or_else(|| r.kin(i, &[])) { shown.push(c); r.take(i, long) } }
    let nouns = stems(NOUNS);
    let small: Vec<String> = stems(FILLER).into_iter().chain(stems(MORE)).chain(SOFT.split(' ').map(String::from)).collect();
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
    json!({"where": r.conds.iter().map(|c| c.1.clone()).collect::<Vec<_>>(), "said": r.conds.iter().map(|c| c.2.clone()).collect::<Vec<_>>(), "what": what, "amount": if what == "sum" || what == "average" { amount.map(|c| cols[c].name.clone()) } else { None }, "money": money.first().map(|c| cols[*c].name.clone()),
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

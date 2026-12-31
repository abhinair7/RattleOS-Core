//! The Builder's head: from a problem in plain words to what is worth building, without any AI model.
//!
//! It recognises common problems by their words, also with typing mistakes. Then it works out what each way of solving one
//! saves in a week, from thousands of draws over everything that isn't known yet. It asks a question only if the answer could
//! change its advice, and first the one that is worth most: the expected value of knowing it. It says what speaks against its
//! own advice, answers objections with numbers, and changes its mind when the numbers do. Same words, same answer, every time.

use serde_json::{Map, Value, json};

const DRAWS: usize = 6000;
const WEEKS: f64 = 26.0; // What it takes to set up is spread over half a year.
const CLEARLY: f64 = 0.75; // How often an agent has to come out ahead before it is recommended.
const WAYS: [(&str, &str); 4] = [("none", "Leave it as it is"), ("table", "One shared table"), ("flow", "A table and a workflow"), ("agent", "An agent")];
const KEYS: [&str; 3] = ["n", "m", "vary"];

fn recipes() -> Vec<Value> { serde_json::from_str(include_str!("plan.json")).expect("the recipes are checked by a test") }
fn text<'a>(v: &'a Value, k: &str) -> &'a str { v[k].as_str().unwrap_or("") }

/// Lower case, with one space between words and nothing else but letters and digits.
fn plain(s: &str) -> String { s.to_lowercase().replace(['’', '\''], "").split(|c: char| !c.is_alphanumeric()).filter(|w| !w.is_empty()).collect::<Vec<_>>().join(" ") }

/// One letter wrong, missing, too many, or two swapped.
pub fn near(a: &[char], b: &[char]) -> bool {
    let same = a.iter().zip(b).take_while(|(x, y)| x == y).count();
    let (x, y) = (&a[same..], &b[same..]);
    match a.len() as isize - b.len() as isize {
        0 => x.is_empty() || x[1..] == y[1..] || x.len() > 1 && x[0] == y[1] && x[1] == y[0] && x[2..] == y[2..],
        1 => x[1..] == *y,
        -1 => *x == y[1..],
        _ => false,
    }
}
fn has(said: &str, stem: &str) -> bool {
    if stem.contains(' ') { return format!(" {said}").contains(&format!(" {stem}")) }
    let s: Vec<char> = stem.chars().collect();
    said.split(' ').any(|w| w.starts_with(stem) && (s.len() > 3 || w.len() <= stem.len() + 1) || s.len() >= 6 && { let w: Vec<char> = w.chars().collect(); (s.len() - 1..=s.len() + 1).any(|n| w.len() >= n && near(&w[..n], &s)) })
}
fn any(said: &str, all: &[&str]) -> bool { all.iter().any(|w| has(said, w)) }

/// Which problems the words speak of, the clearest first.
fn heard(said: &str, all: &[Value]) -> Vec<usize> {
    let mut found: Vec<(i64, usize)> = all.iter().enumerate().map(|(i, r)| (r["words"].as_object().into_iter().flatten().filter(|(w, _)| has(said, w)).map(|(_, n)| n.as_i64().unwrap_or(0)).sum(), i)).filter(|(n, _)| *n >= 3).collect();
    found.sort_by_key(|(n, i)| (-n, *i));
    let top = found.first().map_or(0, |f| f.0);
    found.into_iter().filter(|(n, _)| *n * 3 >= top).take(4).map(|(_, i)| i).collect()
}

/// Numbers with what they count: how many a week, and how many minutes each takes.
fn figures(said: &str) -> Vec<(&'static str, f64)> {
    let small = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];
    let spoken = said.to_lowercase().replace(',', "");
    let words: Vec<&str> = spoken.split(|c: char| !(c.is_alphanumeric() || c == '.' || c == '%')).map(|w| w.trim_matches('.')).filter(|w| !w.is_empty()).collect();
    let mut out = vec![];
    for (i, w) in words.iter().enumerate() {
        let cut = w.find(|c: char| !(c.is_ascii_digit() || c == '.')).unwrap_or(w.len());
        let (head, tail) = w.split_at(cut);
        let Some(mut n) = head.parse::<f64>().ok().or_else(|| small.iter().position(|s| s == w).map(|n| n as f64)).or(match *w { "dozen" => Some(12.0), "hundred" => Some(100.0), "fifteen" => Some(15.0), "twenty" => Some(20.0), "thirty" => Some(30.0), "fifty" => Some(50.0), _ => None }) else { continue };
        let after: Vec<&str> = (!tail.is_empty() && head.parse::<f64>().is_ok()).then_some(tail).into_iter().chain(words[i + 1..].iter().take(6).copied()).collect();
        let first = after.first().copied().unwrap_or("");
        if first == "%" || first == "percent" { out.push(("vary", n / 100.0)); continue }
        if first.starts_with("min") { out.push(("m", n)); continue }
        if ["h", "hr", "hrs", "hour", "hours"].contains(&first) && !after.iter().take(4).any(|a| a.starts_with("week") || *a == "day") { out.push(("m", n * 60.0)); continue }
        if first.starts_with("day") && after.get(1).is_none_or(|a| *a != "a") || first.starts_with("year") || first.starts_with("people") { continue }
        for (k, a) in after.iter().enumerate() {
            let per = k > 0 && ["a", "per", "every", "each"].contains(&after[k - 1]) || ["daily", "weekly", "monthly"].contains(a);
            if !per { continue }
            if a.starts_with("day") || *a == "daily" || *a == "shift" { n *= 5.0 } else if a.starts_with("month") { n /= 52.0 / 12.0 } else if !a.starts_with("week") { continue }
            out.push(("n", n));
            break;
        }
    }
    out
}

struct Dice(u64);
impl Dice {
    fn roll(&mut self) -> f64 { self.0 ^= self.0 << 13; self.0 ^= self.0 >> 7; self.0 ^= self.0 << 17; (self.0 >> 11) as f64 / (1u64 << 53) as f64 }
    fn between(&mut self, a: f64, b: f64) -> f64 { a + (b - a) * self.roll() }
    /// Bell-shaped, after Box and Muller.
    fn bell(&mut self) -> f64 { (-2.0 * (1.0 - self.roll()).ln()).sqrt() * (std::f64::consts::TAU * self.roll()).cos() }
}

/// What isn't known: a middle and a spread for which nine in ten cases lie between the two numbers of the recipe.
fn draw(r: &Value, known: &Value, key: &str, dice: &mut Dice) -> f64 {
    let bell = dice.bell();
    if let Some(v) = known[key].as_f64() { return v * (0.1 * bell).exp() } // People round, so a given number is still a little uncertain.
    let (a, b) = (r[key][0].as_f64().unwrap_or(1.0), r[key][1].as_f64().unwrap_or(2.0));
    let v = ((a.ln() + b.ln()) / 2.0 + (b.ln() - a.ln()) / 3.29 * bell).exp();
    if key == "vary" { v.min(1.0) } else { v }
}

struct Worth { net: Vec<[f64; 4]>, facts: Vec<[f64; 3]>, may: [bool; 4] }

/// Minutes that each way saves in a week, in many draws. All ways see the same draw, so what they share cancels out.
fn worth(r: &Value, known: &Value, limits: &Value, models: bool) -> Worth {
    let mut dice = Dice(0x9E37_79B9_7F4A_7C15);
    let company = r["company"].is_object();
    let file = known["file"] == json!(true);
    // Without typing or a file there is nothing for a table to hold.
    let fed = company || file || limits["no_typing"] != json!(true);
    let may = [true, !company && fed, fed, fed && models && limits["no_ai"] != json!(true)];
    let (mut net, mut facts) = (Vec::with_capacity(DRAWS), Vec::with_capacity(DRAWS));
    for _ in 0..DRAWS {
        let f = KEYS.map(|k| draw(r, known, k, &mut dice));
        let [n, m, vary] = f;
        let vary = vary.min(1.0);
        let typing = if company { 0.0 } else { n * dice.between(0.3, 0.9) * if file { 0.25 } else { 1.0 } };
        let (a, b, c) = (dice.between(0.15, 0.35), dice.between(0.55, 0.85), dice.between(0.45, 0.8));
        let table = n * m * a - typing - dice.between(15.0, 40.0) / WEEKS;
        let flow = n * m * (b * (1.0 - vary) + a * vary) - typing - dice.between(3.0, 12.0) - dice.between(20.0, 60.0) / WEEKS;
        let agent = n * m * c - n * dice.between(0.5, 2.0) - typing - dice.between(15.0, 60.0) - dice.between(60.0, 240.0) / WEEKS;
        net.push([0.0, table, flow, agent]);
        facts.push(f);
    }
    Worth { net, facts, may }
}

impl Worth {
    fn mean(&self, way: usize) -> f64 { self.net.iter().map(|d| d[way]).sum::<f64>() / self.net.len() as f64 }
    /// The way that saves most. An agent is a choice and not the usual answer: it has to beat the best way without one in three of
    /// four draws, since what it gets wrong unnoticed isn't in these minutes.
    fn best(&self) -> usize {
        let plain = (0..3).filter(|&w| self.may[w]).fold(0, |a, b| if self.mean(b) > self.mean(a) + 1e-9 { b } else { a });
        let ahead = self.net.iter().filter(|d| d[3] > d[plain]).count() as f64 / self.net.len() as f64;
        if self.may[3] && self.mean(3) > self.mean(plain) && ahead >= CLEARLY { 3 } else { plain }
    }
    /// How often a way comes out ahead of all others.
    fn wins(&self, way: usize) -> f64 { self.net.iter().filter(|d| (0..4).all(|w| w == way || !self.may[w] || d[w] <= d[way])).count() as f64 / self.net.len() as f64 }
    fn span(&self, way: usize) -> (f64, f64) { let mut v: Vec<f64> = self.net.iter().map(|d| d[way]).collect(); v.sort_by(f64::total_cmp); (v[v.len() / 20], v[v.len() - 1 - v.len() / 20]) }
    /// What knowing one thing is worth, in minutes a week: how much better the choice gets on average if it can follow the answer.
    fn knowing(&self, key: usize) -> f64 {
        let mut order: Vec<usize> = (0..self.net.len()).collect();
        order.sort_by(|a, b| self.facts[*a][key].total_cmp(&self.facts[*b][key]));
        let best = |rows: &[usize]| (0..4).filter(|&w| self.may[w]).map(|w| rows.iter().map(|&i| self.net[i][w]).sum::<f64>()).fold(f64::MIN, f64::max);
        let parts: f64 = order.chunks(order.len() / 20).map(best).sum();
        ((parts - best(&order)) / order.len() as f64).max(0.0)
    }
}

fn minutes(v: f64) -> String { let v = v.abs(); if v < 90.0 { format!("{} minutes", (v / 5.0).round().max(1.0) * 5.0) } else { let h = (v / 30.0).round() / 2.0; format!("{h} hours") } }
fn slug(name: &str) -> String { name.to_lowercase().replace(|c: char| !c.is_alphanumeric(), "_") }
fn joined(all: &[String]) -> String { match all { [] => String::new(), [a] => a.clone(), [init @ .., last] => format!("{} and {last}", init.join(", ")) } }

/// The columns that a person lists, with the kind that each name points to.
fn columns(said: &str) -> Vec<Value> {
    let mut seen = std::collections::HashSet::new();
    said.replace(" and ", ",").split([',', ';', '\n', '/']).map(|c| c.trim().trim_end_matches('.').trim()).filter(|c| !c.is_empty() && c.chars().count() <= 40).filter(|c| seen.insert(c.to_lowercase())).take(12).map(|c| {
        let p = plain(c);
        let kind = if any(&p, &["date", "due", "day", "until", "when", "deadline", "expires"]) { "date" } else if any(&p, &["price", "cost", "amount", "value", "weight", "hours", "total"]) { "number" } else if any(&p, &["quantity", "count", "how many", "pieces", "number of"]) { "whole" } else if any(&p, &["done", "paid", "approved"]) { "yes" } else { "text" };
        let mut name = c.chars(); let name: String = name.next().into_iter().flat_map(char::to_uppercase).chain(name).collect();
        json!({"role": slug(&name), "name": name, "kind": kind})
    }).collect()
}

/// The workflow that answers the recipe's question. It uses no AI. Names of columns are those of the real table.
fn flow(r: &Value, names: &Map<String, Value>) -> Value {
    let f = &r["find"];
    let real = |role: &str| names.get(role).and_then(Value::as_str).unwrap_or(role).to_string();
    let mut rule = text(f, "rule").to_string();
    let mut roles: Vec<&String> = names.keys().collect();
    roles.sort_by_key(|k| std::cmp::Reverse(k.len()));
    // A date that is empty can't be compared. Such a row isn't in the list, and the answer says so.
    let dated: Vec<&Value> = r["table"]["columns"].as_array().into_iter().flatten().filter(|c| text(c, "kind") == "date" && rule.contains(&format!("item.@{}", text(c, "role"))) && !rule.contains(&format!("has(item.@{})", text(c, "role")))).collect();
    let mut blind = String::new();
    for c in dated.iter().rev() {
        let role = text(c, "role");
        rule = format!("has(item.@{role}) and ({rule})");
        let without = format!("count(where({}, not has(item.{})))", if r["company"].is_object() { "all.items" } else { "all.rows" }, slug(&real(role)));
        blind += &format!(" + if({without} > 0, \" \" + {without} + \" more without {}.\", \"\")", real(role).replace(['"', '\\'], ""));
    }
    for role in roles { rule = rule.replace(&format!("@{role}"), &slug(&real(role))) }
    let (one, many) = (f["words"][0].as_str().unwrap_or("found"), f["words"][1].as_str().unwrap_or("found"));
    let company = r["company"].is_object();
    let all = if company { "all.items" } else { "all.rows" };
    let first = if company { json!({"id": "all", "name": format!("Look in {}", text(&r["company"], "place")), "kind": "tool", "tool": r["company"]["tool"], "after": [], "with": r["company"]["with"]}) }
        else { json!({"id": "all", "name": format!("Read {}", text(&r["table"], "name")), "kind": "rows", "base": "$BASE", "after": [], "with": {"table": text(&r["table"], "name")}}) };
    let mut said = vec![json!({"name": "text", "kind": "text", "sum": format!("count(pick.found) + if(count(pick.found) = 1, \" {one}\", \" {many}\") + \", out of \" + count({all}) + \".\"{blind}")})];
    let there = |role: &str| company || names.contains_key(role);
    if let Some(total) = f["sum"][0].as_str().filter(|t| there(t)) { said.push(json!({"name": "worth", "kind": "number", "sum": format!("sum(pick.found.{})", slug(&real(total)))})) }
    if let Some(by) = f["by"].as_str().filter(|b| there(b)) { said.push(json!({"name": format!("by_{}", slug(&real(by))), "kind": "text", "sum": format!("tally(pick.found.{})", slug(&real(by)))})) }
    said.push(json!({"name": "rows", "kind": "list", "sum": "pick.found"}));
    json!({"name": text(f, "name"), "about": format!("Made by the Builder for: {}. Uses no AI", text(r, "issue")), "input": [], "steps": [
        first,
        {"id": "pick", "name": "Pick the ones that count", "kind": "sum", "after": [{"step": "all"}], "fields": [{"name": "found", "kind": "list", "sum": format!("where({all}, {rule})")}]},
        {"id": "any", "name": "Is there any?", "kind": "check", "after": [{"step": "pick"}], "sum": "count(pick.found) > 0"},
        {"id": "say", "name": "Say what was found", "kind": "sum", "after": [{"step": "any", "when": "yes"}], "fields": said},
        {"id": "fine", "name": "Nothing to do", "kind": "sum", "after": [{"step": "any", "when": "no"}], "fields": [{"name": "text", "kind": "text", "sum": format!("\"{}\"{blind}", text(f, "none"))}]}
    ], "result": "{{either(say, fine.text)}}"})
}

/// Which column of a person's file is which, and what the table gets on top of it: a column that says when something was done starts
/// out empty, so a file doesn't have to bring it. `Err` says in words everything that is missing.
fn fit(r: &Value, given: &[Value]) -> Result<(Map<String, Value>, Vec<Value>), String> {
    let dated = |c: &Value| text(c, "kind") == "date" || c["empty"] == json!(true); // An empty column can still become one of dates.
    let mut free: Vec<(&str, String, &str)> = given.iter().map(|c| (text(c, "name"), plain(text(c, "name")), if dated(c) { "date" } else { text(c, "kind") })).collect();
    let wanted: Vec<&Value> = r["table"]["columns"].as_array().into_iter().flatten().collect();
    let mut out = Map::new();
    // An exact name wins over one that only holds the word, for all columns, before anything looser is tried.
    for pass in 0..3 { for c in &wanted {
        let role = text(c, "role");
        if out.contains_key(role) { continue }
        let names: Vec<String> = std::iter::once(text(c, "name")).chain(c["also"].as_array().into_iter().flatten().filter_map(Value::as_str)).map(plain).collect();
        let hit = free.iter().position(|(_, p, kind)| {
            if text(c, "kind") == "date" && *kind != "date" && *kind != "text" { return false }
            match pass { 0 => names[0] == *p, 1 => names.iter().any(|n| n == p), _ => names.iter().any(|n| n.len() > 3 && format!(" {p} ").contains(&format!(" {n} "))) }
        });
        if let Some(i) = hit { out.insert(role.into(), json!(free.remove(i).0)); }
    } }
    // The one amount of a file is what the recipe adds up, however it is called.
    if let Some(c) = wanted.iter().find(|c| text(c, "kind") == "number" && !out.contains_key(text(c, "role")) && r["find"]["sum"][0] == c["role"]) {
        let sums: Vec<usize> = free.iter().enumerate().filter(|(_, (_, p, kind))| (*kind == "number" || *kind == "whole") && p.split(' ').any(|w| ["amount", "amt", "price", "value", "worth", "total", "cost", "fee", "sum", "revenue"].contains(&w))).map(|(i, _)| i).collect();
        if let [one] = sums[..] { out.insert(text(c, "role").into(), json!(free.remove(one).0)); }
    }
    let rule = text(&r["find"], "rule");
    let lacks: Vec<String> = wanted.iter().filter(|c| rule.contains(&format!("@{}", text(c, "role"))) && !out.contains_key(text(c, "role"))).map(|c| format!("“{}”", text(c, "name"))).collect();
    // "Renewed on" may be missing: a place that only says that something is done is empty at first. The day that the work goes by can't be.
    let mut adds = vec![];
    let later = |role: &str| { let open = format!("not has(item.@{role})"); rule.contains(&open) && !rule.replace(&open, "").contains(&format!("@{role}")) };
    for c in &wanted { let role = text(c, "role"); if !out.contains_key(role) && later(role) && text(c, "kind") == "date" { out.insert(role.into(), c["name"].clone()); adds.push(json!({"name": c["name"], "kind": "date"})) } }
    let lacks: Vec<String> = lacks.into_iter().filter(|l| !adds.iter().any(|a| *l == format!("“{}”", text(a, "name")))).collect();
    if !lacks.is_empty() { return Err(format!("Your file has no column that I recognise as {}. It has: {}. Rename one, or add it.", joined(&lacks), given.iter().map(|c| text(c, "name")).collect::<Vec<_>>().join(", "))) }
    if let Some(c) = wanted.iter().find(|c| text(c, "kind") == "date" && rule.contains(&format!("@{}", text(c, "role"))) && given.iter().any(|g| Some(text(g, "name")) == out[text(c, "role")].as_str() && !dated(g))) {
        return Err(format!("“{}” has to hold dates or be empty. Most of what your file has there isn't a date.", out[text(c, "role")].as_str().unwrap_or("")));
    }
    Ok((out, adds))
}

/// One turn of the conversation. The page keeps `talk` and gives it back.
pub fn run(given: &Value) -> Result<Value, String> {
    let all = recipes();
    let mut talk = if given["talk"].is_object() { given["talk"].clone() } else { json!({"issues": [], "at": 0, "known": {}, "limits": {}, "want": null, "last": null}) };
    if talk.to_string().len() > 60_000 { return Err("This conversation is too long. Start a new one.".into()) }
    let models = given["here"]["models"].as_u64().unwrap_or(0) > 0;
    let typed = text(given, "text").trim();
    if typed.len() > 4000 { return Err("Keep it under 4,000 characters.".into()) }
    let said = plain(typed);
    let mut say: Vec<String> = vec![];
    let (mut why, mut go, mut new, mut took, mut lost) = (false, false, false, false, false);
    let mut about: Option<&str> = None;
    let last = text(&talk, "last").to_string();

    let find = |talk: &Value| -> Option<Value> {
        let id = talk["issues"][talk["at"].as_u64().unwrap_or(0) as usize].as_str()?.to_string();
        if id == "own" { return talk["own"].is_object().then(|| talk["own"].clone()) }
        all.iter().find(|r| text(r, "id") == id).cloned()
    };
    let set = |talk: &mut Value, key: &str, v: Value| { let id = talk["issues"][talk["at"].as_u64().unwrap_or(0) as usize].as_str().unwrap_or("own").to_string(); if !talk["known"][&id].is_object() { talk["known"][&id] = json!({}) } talk["known"][&id][key] = v; };

    if let Some(pick) = given["pick"].as_object() {
        let (key, v) = (pick.get("key").and_then(Value::as_str).unwrap_or(""), pick.get("value").cloned().unwrap_or(Value::Null));
        match key {
            "n" | "m" | "vary" if v.as_f64().is_some_and(|x| x.is_finite() && x > 0.0 && x <= 100_000.0) => set(&mut talk, key, v),
            "file" if v.is_boolean() => set(&mut talk, key, v),
            "want" if WAYS.iter().any(|w| json!(w.0) == v) => talk["want"] = v,
            "at" if v.as_u64().is_some_and(|i| (i as usize) < talk["issues"].as_array().map_or(0, Vec::len)) => { talk["at"] = v; talk["want"] = Value::Null }
            _ => return Err("That answer can't be read.".into()),
        }
        took = true;
    } else if !typed.is_empty() {
        if last == "columns" && talk["own"].is_null() {
            let cols = columns(typed);
            if cols.len() < 2 { say.push("Name at least two things that you write down, with commas between them. Such as: supplier, item, due date, price.".into()); return Ok(json!({"say": say, "talk": talk, "ask": null})) }
            let day = cols.iter().find(|c| text(c, "kind") == "date").map(|c| text(c, "role").to_string());
            let name = text(&talk, "title").to_string();
            let rule = day.as_ref().map_or("yes = yes".to_string(), |d| format!("has(item.@{d}) and item.@{d} < today()"));
            let words = if day.is_some() { json!(["row has a date that has passed", "rows have a date that has passed"]) } else { json!(["row is in the table", "rows are in the table"]) };
            talk["own"] = json!({"id": "own", "name": name, "issue": "you want to keep track of something of your own", "case": ["case", "cases"], "n": [5, 80], "m": [2, 15], "vary": [0.05, 0.4], "source": "your list",
                "table": {"name": "Records", "columns": cols}, "find": {"name": if day.is_some() { "What is past its date" } else { "What is in the table" }, "rule": rule, "words": words, "none": if day.is_some() { "No date has passed." } else { "The table is empty." }, "show": cols.iter().map(|c| c["role"].clone()).collect::<Vec<_>>()}, "agent": typed});
            talk["issues"] = json!(["own"]); talk["at"] = json!(0);
            say.push(format!("I'd keep {} for each one.", joined(&cols.iter().map(|c| text(c, "name").to_string()).collect::<Vec<_>>())));
            took = true;
        } else {
            let open = find(&talk).is_some();
            let bare = said.split(' ').count() <= 4;
            // What people say about how it has to be.
            if any(&said, &["no ai", "without ai", "no model", "dont want ai", "dont trust ai"]) { talk["limits"]["no_ai"] = json!(true); say.push("No AI then. Neither the table nor the workflow uses any.".into()); took = true }
            if any(&said, &["no time to type", "nobody will type", "wont type", "wont fill", "nobody will enter", "no time to enter", "dont want to type", "no typing", "nobody fills"]) { talk["limits"]["no_typing"] = json!(true); took = true }
            let mut told = figures(typed);
            if told.is_empty() && bare && KEYS.contains(&last.as_str()) { if let Some(v) = said.split(' ').find_map(|w| w.parse::<f64>().ok()) { told.push((KEYS.iter().find(|k| **k == last).unwrap(), if last == "vary" { v / 100.0 } else { v })) } }
            if last == "file" && bare && !said.is_empty() { if any(&said, &["yes", "yeah", "yep", "sure"]) { set(&mut talk, "file", json!(true)); took = true } else if any(&said, &["no", "nope", "not"]) { set(&mut talk, "file", json!(false)); took = true } }
            if last == "vary" && told.is_empty() { if let Some(v) = [("always the same", 0.05), ("nearly always", 0.05), ("mostly", 0.2), ("half", 0.5), ("every one is different", 0.8), ("all different", 0.8), ("depends", 0.5)].iter().find(|(w, _)| has(&said, w)) { told.push(("vary", v.1)) } }
            if !took && any(&said, &["excel", "spreadsheet", "csv", "export", "erp", "sap"]) && !any(&said, &["no excel"]) { talk["limits"]["file_hint"] = json!(true) }
            why = any(&said, &["why", "how come", "explain", "prove", "are you sure"]);
            go = !took && (any(&said, &["build it", "go ahead", "do it", "lets go", "sounds good", "agreed"]) || bare && open && last != "file" && any(&said, &["yes", "ok", "okay", "build", "perfect"]));
            let want = if any(&said, &["agent"]) { Some("agent") } else if any(&said, &["workflow", "automat"]) { Some("flow") } else if any(&said, &["just a table", "only a table", "database", "simple table"]) { Some("table") } else if any(&said, &["leave it", "do nothing", "keep excel", "stay with excel"]) { Some("none") } else { None };
            let found = heard(&said, &all);
            if !open {
                if found.is_empty() {
                    talk["last"] = json!("columns"); talk["title"] = json!(typed.chars().take(60).collect::<String>());
                    say.push("I don't know that problem yet, but I can still build for it. When one comes up, what do you write down? Name the things with commas between them.".into());
                    return Ok(json!({"say": say, "talk": talk, "ask": {"key": "columns", "text": "Such as: supplier, item, due date, price", "choices": []}}));
                }
                talk["issues"] = found.iter().map(|&i| all[i]["id"].clone()).collect(); talk["at"] = json!(0); new = true;
            } else if !why && want.is_none() && !go && told.is_empty() && !took {
                let list: Vec<Value> = talk["issues"].as_array().cloned().unwrap_or_default();
                let more: Vec<Value> = found.iter().map(|&i| all[i]["id"].clone()).collect();
                if let Some(first) = more.first() {
                    let mut list = list; for m in &more { if !list.contains(m) { list.push(m.clone()) } }
                    talk["at"] = json!(list.iter().position(|x| x == first).unwrap_or(0)); talk["issues"] = json!(list); talk["want"] = Value::Null; new = true;
                } else { lost = true; say.push("I didn't follow that. You can tell me how many there are, how long one takes, what you'd rather have and why, or another problem.".into()) }
            }
            for (k, v) in told { if v > 0.0 && v <= 100_000.0 { set(&mut talk, k, json!(if k == "vary" { v.min(1.0) } else { v })); took = true } }
            // "Why not an agent?" is a question. It gets an answer, and what will be built stays the same.
            if why && !any(&said, &["i want", "id rather", "i prefer"]) { about = want } else if let Some(w) = want { talk["want"] = json!(w) }
        }
    }
    let Some(r) = find(&talk) else { return Ok(json!({"say": ["What goes wrong, or takes too long? Say it as you would to a colleague."], "talk": talk, "ask": null})) };
    let id = text(&r, "id").to_string();
    let known = talk["known"][&id].clone();
    let w = worth(&r, &known, &talk["limits"], models);
    let best = w.best();
    let (many, one) = (r["case"][1].as_str().unwrap_or("cases"), r["case"][0].as_str().unwrap_or("case"));
    let company = r["company"].is_object();
    let average = |k: usize| w.facts.iter().map(|f| f[k]).sum::<f64>() / w.facts.len() as f64;
    let (n, m) = (average(0), average(1));

    if new {
        let list: Vec<String> = talk["issues"].as_array().into_iter().flatten().filter_map(|i| all.iter().find(|r| r["id"] == *i)).map(|r| text(r, "issue").to_string()).collect();
        say.push(if list.len() > 1 { format!("I hear {} problems: {}. Let's take them one at a time, beginning with {}.", list.len(), list.join("; "), text(&r, "name").to_lowercase()) } else { format!("So {}.", text(&r, "issue")) });
        if company { say.push(format!("Rattle OS already keeps this in {}, so there is nothing to type in again.", text(&r["company"], "place"))) }
    }
    if took && talk["limits"]["no_typing"] == json!(true) && !company && known["file"] != json!(true) { say.push(format!("Then it has to come from a file or another system. Without {} nothing here can know what is going on, and I'd rather say so than build something that stays empty.", text(&r, "source"))) }

    // The question whose answer is worth most, unless none could change much.
    let scale = w.mean(best).abs().max(10.0);
    let mut open: Vec<(f64, usize)> = (0..3).filter(|&k| known[KEYS[k]].is_null()).map(|k| (w.knowing(k), k)).collect();
    open.sort_by(|a, b| b.0.total_cmp(&a.0));
    let ask = if !company && known["file"].is_null() && talk["limits"]["file_hint"] == json!(true) || !company && known["file"].is_null() && talk["limits"]["no_typing"] == json!(true) { Some(json!({"key": "file", "text": format!("Can you give me {} as a file, such as a CSV from Excel or your ERP?", text(&r, "source")), "choices": [["Yes", true], ["No", false]]})) }
        else { open.first().filter(|(v, _)| *v > 1.0 && *v > scale * 0.01).map(|(v, k)| {
            let (a, b) = (r[KEYS[*k]][0].as_f64().unwrap_or(1.0), r[KEYS[*k]][1].as_f64().unwrap_or(9.0));
            let steps = |f: &dyn Fn(f64) -> String| (0..4).map(|i| { let v = a * (b / a).powf(i as f64 / 3.0); let v = if v >= 20.0 { (v / 10.0).round() * 10.0 } else { v.round() }; json!([f(v), v]) }).collect::<Vec<_>>();
            json!({"key": KEYS[*k], "worth": v, "text": match k { 0 => format!("How many {many} are there in a normal week?"), 1 => format!("How long does one {one} take you now, with looking things up and asking around?"), _ => "Do they all go the same way?".into() },
                "choices": match k { 0 => json!(steps(&|v| format!("{v}"))), 1 => json!(steps(&|v| format!("{v} min"))), _ => json!([["Nearly always", 0.05], ["Mostly", 0.2], ["Half of them", 0.5], ["Each is different", 0.8]]) }})
        }) };
    // What there is already decides how much has to be typed, so it is asked once the advice stands.
    let ask = ask.or_else(|| (!company && best != 0 && known["file"].is_null()).then(|| json!({"key": "file", "text": format!("Do you have {} as a file, such as a CSV from Excel or your ERP?", text(&r, "source")), "choices": [["Yes", true], ["No", false]]})));

    let name = |i: usize| if company && WAYS[i].0 == "flow" { "A workflow" } else { WAYS[i].1 };
    let want = WAYS.iter().position(|x| json!(x.0) == talk["want"]);
    let named = WAYS.iter().position(|x| Some(x.0) == about).or(want);
    let ways: Vec<Value> = (0..4).filter(|&i| !(company && i == 1)).map(|i| { let (low, high) = w.span(i); json!({"id": WAYS[i].0, "name": name(i), "mean": w.mean(i), "low": low, "high": high, "wins": if w.may[i] { w.wins(i) } else { 0.0 }, "may": w.may[i], "lacks": if w.may[i] { Value::Null } else if i == 3 && !models { json!("Needs an AI model, and none is on this computer") } else if i == 3 && talk["limits"]["no_ai"] == json!(true) { json!("You want no AI") } else { json!("Has nothing to work with until there is a file") }}) }).collect();
    let chosen = want.filter(|&i| w.may[i]).unwrap_or(best);

    // The advice, what speaks against it, and an answer to what the person would rather have.
    let gain = |i: usize| w.mean(i);
    let starved = !company && !w.may[2];
    let fresh = new || why || took || !typed.is_empty() && want.is_some() && !lost || given["pick"]["key"] == json!("want");
    if starved { if new || why { say.push("Until there is a file, there is nothing worth building.".into()) } }
    else if best == 0 && fresh { say.push(format!("My advice: leave it. With about {:.0} {many} a week and {:.0} minutes each, anything I build costs more time than it saves.", n, m)) }
    else if fresh {
        let next = (0..4).filter(|&i| i != best && w.may[i]).max_by(|a, b| gain(*a).total_cmp(&gain(*b))).unwrap_or(0);
        say.push(format!("{} {}. It should save about {} a week, and comes out best in {:.0} of 100 cases that fit what I know.", if new { "I'd build" } else if took { "With that, I'd build" } else { "The numbers still speak for" }, name(best).to_lowercase(), minutes(gain(best)), 100.0 * w.wins(best)));
        if next == 3 && gain(3) > gain(best) { if new || why { say.push(format!("An agent could save about {} more a week. It was ahead in only {:.0} of 100 cases though, so I'd begin without one.", minutes(gain(3) - gain(best)), w.wins(3) * 100.0)) } }
        else if next != 0 && (new || why) { say.push(format!("Next is {}, {} a week behind.", name(next).to_lowercase(), minutes(gain(best) - gain(next)))) }
        if new || why { say.push(match WAYS[best].0 {
            "table" => format!("What speaks against it: somebody has to look at the table. It won't tell anyone about a late {one} by itself."),
            "flow" if company => format!("What speaks against it: it is only as good as what people write down in {}.", text(&r["company"], "place")),
            "flow" => format!("What speaks against it: each {one} has to be entered{}. If people stop doing that, it reports that all is well when it isn't.", if known["file"] == json!(true) { " or imported" } else { ", about half a minute each" }),
            _ => format!("What speaks against it: an agent can be wrong, so somebody has to check each {one}. I counted one minute for that."),
        }) }
    }
    if let Some(i) = named.filter(|&i| i != best && fresh) {
        if !w.may[i] { say.push(format!("{} isn't possible yet. {}.", name(i), ways.iter().find(|x| x["id"] == json!(WAYS[i].0)).map_or("", |x| text(x, "lacks")))) }
        else {
            // At which share of odd cases would the person be right?
            let flip = (1..=19).map(|k| k as f64 * 0.05).find(|v| { let mut k = if known.is_object() { known.clone() } else { json!({}) }; k["vary"] = json!(v); let t = worth(&r, &k, &talk["limits"], models); if i == 3 { t.best() == 3 } else { t.mean(i) > t.mean(best) } });
            say.push(match (i, flip) {
                (3, Some(v)) => format!("An agent wins clearly once more than about {:.0}% of the {many} need judgement, because fixed steps can't handle those. I count on {:.0}%. If yours are messier, tell me and I'll change my mind.", v * 100.0, average(2) * 100.0),
                (3, None) => format!("With these numbers an agent never wins clearly, however different the {many} are: checking its work takes much of the time that it saves."),
                (0, _) => format!("You can leave it. That costs about {} a week, if my numbers are right.", minutes(gain(best))),
                _ => format!("{} works too. It saves about {} a week less.", name(i), minutes(gain(best) - gain(i))),
            });
            if about.is_none() { say.push("It's your call. I'll build what you pick.".into()) }
        }
    } else if fresh && want.is_some() && want == Some(best) { say.push("Then we agree.".into()) }

    // What will be made.
    let (mut names, mut adds) = (Map::new(), vec![]);
    let empty = vec![];
    let cols = r["table"]["columns"].as_array().unwrap_or(&empty);
    for c in cols { names.insert(text(c, "role").into(), c["name"].clone()); }
    if let Some(file) = given["columns"].as_array() { if !company { (names, adds) = fit(&r, file)?; } }
    let make = WAYS[chosen].0;
    let mut table = json!({"name": r["table"]["name"], "columns": cols.iter().map(|c| { let mut c = c.clone(); if let Some(o) = c.as_object_mut() { for k in ["role", "also", "spare"] { o.remove(k); } } c }).collect::<Vec<_>>()});
    if company || make == "none" { table = Value::Null }
    let plan = json!({"way": make, "name": r["name"], "table": table, "kinds": cols.iter().filter_map(|c| Some((names.get(text(c, "role"))?.as_str()?.to_string(), c["kind"].clone()))).collect::<Map<_, _>>(), "columns": names, "adds": adds, "flow": if make == "flow" { flow(&r, &names) } else { Value::Null }, "agent": if make == "agent" { r["agent"].clone() } else { Value::Null }, "source": if company { Value::Null } else { r["source"].clone() }, "app": r["company"]["app"]});
    talk["last"] = ask.as_ref().map_or(Value::Null, |a| a["key"].clone());
    if go && make != "none" { say = vec![if company { "Good. Press Build and it's yours.".into() } else { format!("Good. Give me {} if you have it, or start with an empty table. Then press Build.", text(&r, "source")) }] }
    let count = |k: &str| known[k].is_number();
    Ok(json!({"say": say, "talk": talk, "ask": if go { Value::Null } else { json!(ask) }, "ways": ways, "best": WAYS[best].0, "file": known["file"], "assumed": ["a table alone saves 15 to 35% of that time, fixed steps 55 to 85% of what they can handle, an agent 45 to 80%", "typing one in takes 20 to 55 seconds, and checking an agent's work half a minute to two minutes", "setting it up takes 15 minutes to 4 hours, spread over half a year"], "plan": plan,
        "issues": talk["issues"].as_array().into_iter().flatten().map(|i| all.iter().find(|r| r["id"] == *i).map_or(json!({"id": "own", "name": "Your own"}), |r| json!({"id": i, "name": r["name"]}))).collect::<Vec<_>>(),
        "counts": [{"what": format!("{many} a week"), "value": n, "said": count("n")}, {"what": "minutes each now", "value": m, "said": count("m")}, {"what": "% that need judgement", "value": average(2) * 100.0, "said": count("vary")}]}))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn turn(talk: &Value, words: &str, models: u64) -> Value { run(&json!({"talk": talk, "text": words, "here": {"models": models}})).unwrap() }

    #[test]
    fn every_recipe_makes_a_workflow_that_passes_its_check() {
        for r in recipes() {
            let mut names = Map::new();
            for c in r["table"]["columns"].as_array().into_iter().flatten() { names.insert(text(c, "role").into(), c["name"].clone()); assert!(crate::base::KINDS.contains(&text(c, "kind")), "{r}") }
            let made = flow(&r, &names);
            assert!(!made.to_string().contains('@'), "{made}");
            let said = crate::flow::check(&made).unwrap();
            assert_eq!(said["ok"], json!(true), "{}: {said}", text(&r, "id"));
            assert!(r["company"].is_object() || !names.is_empty());
        }
    }
    #[test]
    fn problems_are_heard_also_with_typing_mistakes() {
        for (words, id) in [("our suplliers deliver late and production waits", "late"), ("we lose track of tickets", "tickets"), ("We wait for approvals of submittals and lose weeks", "submittals"), ("We flush cooling loops and check samples against limits", "flush"), ("Warranty claims come in and nobody sees which fault repeats", "warranty"), ("warranty and complaints get lost", "complaints"), ("the reps never update the crm", "sales"), ("machines keep breaking down, downtime is huge", "stops"), ("Machine service gets forgotten", "service"), ("paper checklists on every shift", "checks"), ("invoces are overdue, nobody pays", "invoices"), ("our ISO certifcates expire", "papers"), ("we run out of stock all the time", "stock"), ("custmers complain about defects", "complaints"), ("comparing quotations from suppliers takes for ever", "quotes"), ("maintenance gets forgotten", "service"), ("we keep copying purchase orders out of emails", "emails"), ("we retype orders from emails", "emails"), ("we keep losing tools between shifts", "tools"), ("Mill 2 keeps stopping. The reason given is \"tool change\"", "stops"), ("scrap counts are on paper", "checks"), ("our line keeps stalling", "stops"), ("after the meeting nobody follows up on the tasks", "tasks")] {
            assert_eq!(turn(&Value::Null, words, 1)["talk"]["issues"][0], json!(id), "{words}");
        }
        for words in ["we water the plants", "hello", "the replacement of the roof"] { assert_eq!(turn(&Value::Null, words, 1)["talk"]["last"], json!("columns"), "{words}") }
    }
    #[test]
    fn numbers_are_read_with_what_they_count() {
        for (words, want) in [("about 40 a week, 10 minutes each", vec![("n", 40.0), ("m", 10.0)]), ("20 per day", vec![("n", 100.0)]), ("26 deliveries every month", vec![("n", 6.0)]), ("half an hour? no, 2 hours", vec![("m", 120.0)]), ("30% are different", vec![("vary", 0.3)]), ("15min", vec![("m", 15.0)]), ("we are 3 people since 5 years", vec![]), ("ten a day", vec![("n", 50.0)])] {
            assert_eq!(figures(words), want, "{words}");
        }
    }
    #[test]
    fn it_asks_only_what_can_change_the_advice() {
        let mut said = turn(&Value::Null, "suppliers deliver late", 1);
        let mut asked = vec![];
        while let Some(key) = said["ask"]["key"].as_str() {
            assert!(!asked.contains(&key.to_string()), "asked {key} twice"); asked.push(key.to_string());
            let v = match key { "n" => json!(60), "m" => json!(10), "vary" => json!(0.05), _ => json!(true) };
            said = run(&json!({"talk": said["talk"], "pick": {"key": key, "value": v}, "here": {"models": 1}})).unwrap();
        }
        assert_eq!(said["best"], json!("flow"));
        assert!(asked.len() <= 3);
        // With everything known, one more answer is worth nothing.
        let r = &recipes()[0];
        let w = worth(r, &json!({"n": 60, "m": 10, "vary": 0.05}), &json!({}), true);
        assert!((0..3).all(|k| w.knowing(k) < 1.0));
    }
    #[test]
    fn it_changes_its_mind_when_the_numbers_do() {
        let tidy = run(&json!({"talk": {"issues": ["complaints"], "at": 0, "known": {"complaints": {"n": 60, "m": 30, "vary": 0.05}}, "limits": {}}, "text": "", "here": {"models": 1}})).unwrap();
        let messy = turn(&tidy["talk"], "no, 90% are different", 1);
        assert_eq!((&tidy["best"], &messy["best"]), (&json!("flow"), &json!("agent")));
        let few = run(&json!({"talk": {"issues": ["late"], "at": 0, "known": {"late": {"n": 1, "m": 2, "vary": 0.1}}, "limits": {}}, "text": "", "here": {"models": 1}})).unwrap();
        assert_eq!(few["best"], json!("none"), "not worth building for one a week");
    }
    #[test]
    fn an_agent_has_to_win_clearly() {
        let mut agents = 0;
        for r in recipes() {
            for vary in [0.05, 0.2, 0.35, 0.5, 0.65, 0.8, 0.95] {
                for (n, m) in [(5.0, 5.0), (30.0, 10.0), (80.0, 30.0)] {
                    let w = worth(&r, &json!({"n": n, "m": m, "vary": vary}), &json!({}), true);
                    if w.best() != 3 { continue }
                    agents += 1;
                    for plain in (0..3).filter(|&p| w.may[p]) {
                        assert!(w.net.iter().filter(|d| d[3] > d[plain]).count() as f64 >= CLEARLY * w.net.len() as f64, "{} {n} {m} {vary}", r["id"]);
                    }
                }
            }
        }
        assert!(agents > 0, "and where it does win clearly, it is recommended");
    }
    #[test]
    fn a_question_is_not_an_order() {
        let first = turn(&Value::Null, "suppliers deliver late", 1);
        let asked = turn(&first["talk"], "why not an agent?", 1);
        assert_eq!(asked["plan"]["way"], json!("flow"));
        assert!(asked["say"].to_string().contains("agent never wins clearly"), "{asked}");
        let tidy = run(&json!({"talk": {"issues": ["complaints"], "at": 0, "known": {"complaints": {"n": 60, "m": 30, "vary": 0.05}}, "limits": {}}, "text": "why not an agent?", "here": {"models": 1}})).unwrap();
        assert!(tidy["say"].to_string().contains("agent wins clearly once"), "{tidy}");
        assert_eq!(turn(&asked["talk"], "I'd rather have an agent", 1)["plan"]["way"], json!("agent"));
    }
    #[test]
    fn it_never_needs_a_model() {
        for r in recipes() {
            let said = run(&json!({"talk": {"issues": [r["id"]], "at": 0, "known": {}, "limits": {}}, "text": "", "here": {"models": 0}})).unwrap();
            assert_ne!(said["best"], json!("agent"));
            let asked = turn(&said["talk"], "I want an agent", 0);
            assert_ne!(asked["plan"]["way"], json!("agent"));
        }
    }
    #[test]
    fn a_file_is_fitted_by_its_column_names() {
        let r = &recipes()[0];
        let c = |n: &str, k: &str| json!({"name": n, "kind": k});
        let (names, adds) = fit(r, &[c("Vendor", "text"), c("PO", "text"), c("Promised", "date"), c("Arrived", "date"), c("Material", "text")]).unwrap();
        assert_eq!((names["supplier"].as_str(), names["due"].as_str(), names["came"].as_str()), (Some("Vendor"), Some("Promised"), Some("Arrived")));
        assert!(flow(r, &names).to_string().contains("item.promised < today()"));
        assert!(adds.is_empty());
        assert!(fit(r, &[c("Vendor", "text"), c("Promised", "text"), c("Arrived", "date")]).unwrap_err().contains("dates"));
        // What was received isn't in the file yet, so that column starts out empty.
        let (names, adds) = fit(r, &[c("Vendor", "text"), c("Promised", "date")]).unwrap();
        assert_eq!((names["came"].as_str(), adds), (Some("Received"), vec![json!({"name": "Received", "kind": "date"})]));
        // A contract without an end date isn't compared, and it is told.
        let all = recipes();
        let r = all.iter().find(|r| r["id"] == "contracts").unwrap();
        let (names, _) = fit(r, &[c("Customer", "text"), c("Yearly Amt", "number"), c("End Date", "date")]).unwrap();
        let made = flow(r, &names).to_string();
        assert!(made.contains("has(item.end_date) and (not has(item.renewed_on)") && made.contains("more without End Date.") && made.contains("sum(pick.found.yearly_amt)"), "{made}");
    }
    #[test]
    fn something_unknown_still_gets_a_table() {
        let first = turn(&Value::Null, "we water the plants in the lobby", 0);
        let then = turn(&first["talk"], "plant, room, next date, who", 0);
        assert_eq!(then["plan"]["table"]["columns"].as_array().unwrap().len(), 4);
        assert_eq!(crate::flow::check(&flow(&then["talk"]["own"], then["plan"]["columns"].as_object().unwrap())).unwrap()["ok"], json!(true));
    }
}

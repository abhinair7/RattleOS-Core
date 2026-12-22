//! Finds which mix of model, search and settings answers a person's own questions best, and says what holds the rest back.
//!
//! 1. The questions are split by chance. One part is for choosing. The other is kept for the end and used once.
//! 2. Every way of searching is tried without a model: is the passage that holds the answer among those found?
//! 3. The best ways of searching are joined with every model and setting. All start on a few questions. After each round the
//!    better half goes on to twice as many (successive halving, Jamieson and Talwalkar, 2016). The settings in use now always go on.
//! 4. The winner meets the settings in use now on the questions that were kept. Since they had no part in the choice, the exact
//!    test there (McNemar) needs no correction for how many were tried, and a lucky winner is found out.
//! 5. Each wrong answer gets its cause: the documents don't hold it, the search missed it, or the model had it and still failed.

use crate::agent::{listed, posed};
use crate::base::word;
use crate::find::{self, Index};
use crate::model::Model;
use crate::stats::{Units, mcnemar, wilson};
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashMap};
use std::io::Write;
use std::path::Path;
use std::time::Instant;

const FEWEST: usize = 12;
const ARMS: usize = 48;

fn tell(event: Value) {
    let mut out = std::io::stdout().lock();
    let _ = writeln!(out, "{event}").and_then(|()| out.flush());
}

/// Text as it is compared: small letters, single spaces, plain quotes and hyphens.
fn plain(text: &str) -> String {
    let text: String = text.to_lowercase().chars().map(|c| match c { '‘' | '’' => '\'', '“' | '”' => '"', '‐' | '‑' | '–' | '−' => '-', '\u{a0}' | '\u{202f}' => ' ', c => c }).collect();
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// Every number in a text. "1,250.5" is one number, and so is "-3".
fn numbers(text: &str) -> Vec<f64> {
    let c: Vec<char> = text.chars().collect();
    let digit = |i: usize| c.get(i).is_some_and(char::is_ascii_digit);
    let (mut out, mut i) = (Vec::new(), 0);
    while i < c.len() {
        if !digit(i) { i += 1; continue }
        let minus = i > 0 && matches!(c[i - 1], '-' | '−') && (i < 2 || !c[i - 2].is_alphanumeric());
        let mut held = String::new();
        while digit(i) || (matches!(c.get(i), Some('.')) && digit(i + 1) && !held.contains('.')) || (c.get(i) == Some(&',') && (1..=3).all(|k| digit(i + k)) && !digit(i + 4) && !held.contains('.')) {
            if c[i] != ',' { held.push(c[i]) }
            i += 1;
        }
        if let Ok(v) = held.parse::<f64>() { out.push(if minus { -v } else { v }) }
    }
    out
}

/// What an answer says when the documents don't hold it. The instructions ask for these words.
pub const SILENT: &str = "The documents don't say.";
fn silent(text: &str) -> bool {
    let text = plain(text);
    ["documents don't say", "documents do not say", "documents don't mention", "documents do not mention", "not in the documents", "documents don't contain", "documents do not contain", "documents don't provide", "documents do not provide", "passages don't", "passages do not"].iter().any(|w| text.contains(w))
}

/// Does an answer hold everything that it must, and nothing that it may not?
fn right(answer: &str, question: &Value) -> bool {
    if question["none"] == json!(true) { return silent(answer) }
    // "The documents don't say" next to a right word is still no answer.
    if plain(answer).starts_with(&plain(SILENT)) { return false }
    let held = plain(answer);
    question["expect"].as_array().is_some_and(|all| !all.is_empty() && all.iter().all(|e| {
        if let Some(any) = e["contains"].as_array() { return any.iter().filter_map(Value::as_str).any(|w| held.contains(&plain(w))) }
        if let Some(w) = e["contains"].as_str() { return held.contains(&plain(w)) }
        if let Some(w) = e["excludes"].as_str() { return !held.contains(&plain(w)) }
        if let Some(v) = e["number"]["value"].as_f64() {
            let off = e["number"]["tolerance"].as_f64().unwrap_or(0.0) + 1e-9 * v.abs().max(1.0);
            return numbers(answer).iter().any(|x| (x - v).abs() <= off);
        }
        false
    }))
}

/// SplitMix64, so that a run can be repeated exactly.
fn shuffled(count: usize, mut seed: u64) -> Vec<usize> {
    let mut next = || { seed = seed.wrapping_add(0x9e37_79b9_7f4a_7c15); let mut z = seed; z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9); z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb); z ^ (z >> 31) };
    let mut out: Vec<usize> = (0..count).collect();
    for i in (1..count).rev() { out.swap(i, (next() % (i as u64 + 1)) as usize) }
    out
}

/// Newcombe's interval for the difference of two shares on the same questions (his method 10, 1998).
fn difference(both: usize, first: usize, second: usize, neither: usize) -> (f64, f64, f64) {
    let (a, b, c, d) = (both as f64, first as f64, second as f64, neither as f64);
    let n = a + b + c + d;
    let (p, q) = ((a + b) / n, (a + c) / n);
    let ((l1, u1), (l2, u2)) = (wilson(a + b, n), wilson(a + c, n));
    let under = ((a + b) * (c + d) * (a + c) * (b + d)).sqrt();
    let top = a * d - b * c;
    let alike = if under == 0.0 { 0.0 } else { (if top > 0.0 { (top - n / 2.0).max(0.0) } else { top }) / under };
    let part = |x: f64, y: f64| (x * x - 2.0 * alike * x * y + y * y).max(0.0).sqrt();
    (p - q, p - q - part(p - l1, u2 - q), p - q + part(u1 - p, q - l2))
}

/// How many questions it takes to see a difference like this one in 4 of 5 tries (Connor, 1987).
fn needed(first: usize, second: usize, n: usize) -> Option<usize> {
    let (n, d) = (n as f64, first.abs_diff(second) as f64);
    if d == 0.0 { return None }
    let (gap, split) = (d / n, (first + second) as f64 / n);
    Some(((1.959964 * split.sqrt() + 0.841621 * (split - gap * gap).max(0.0).sqrt()).powi(2) / (gap * gap)).ceil() as usize)
}

#[derive(Clone, PartialEq, Debug)]
struct Arm { model: usize, size: u64, way: String, count: u64, rerank: bool, temperature: f64 }

impl Arm {
    fn read(v: &Value) -> Result<Arm, String> {
        Ok(Arm { model: v["model"].as_u64().unwrap_or(0) as usize, size: v["size"].as_u64().unwrap_or(1200), way: word(v, "way")?.into(), count: v["count"].as_u64().unwrap_or(6), rerank: v["rerank"] == json!(true), temperature: v["temperature"].as_f64().unwrap_or(0.0) })
    }
    fn show(&self) -> Value { json!({"model": self.model, "size": self.size, "way": self.way, "count": self.count, "rerank": self.rerank, "temperature": self.temperature}) }
}

#[derive(Clone)]
struct Tried { right: bool, had: bool, seconds: f64, tokens: u64, answer: String }

struct Bench<'a> {
    job: &'a Value,
    questions: Vec<&'a Value>,
    indexes: BTreeMap<u64, Index>,
    all: Vec<i64>,
    pages: Vec<String>, // Every page, to tell what the documents hold at all.
    done: HashMap<(String, usize), Tried>,
    began: Instant,
}

impl Bench<'_> {
    /// Is the text that holds the answer in these passages? Passages of one page are read together, since a cut may run through it.
    fn holds(&self, passages: &[Value], q: &Value) -> bool {
        let Some(source) = q["found"].as_str() else { return true };
        let source = plain(source);
        let mut pages: BTreeMap<(i64, i64), Vec<String>> = BTreeMap::new();
        for p in passages { pages.entry((p["document"].as_i64().unwrap_or(0), p["page"].as_i64().unwrap_or(0))).or_default().push(plain(p["text"].as_str().unwrap_or(""))) }
        pages.values().flatten().any(|t| t.contains(&source))
    }
    fn look(&self, arm: &Arm, q: &Value, model: Option<&mut Model>) -> Result<Vec<Value>, String> {
        let set = json!({"way": arm.way, "count": arm.count, "rerank": arm.rerank, "only": self.all, "embed": self.job["embed"]});
        self.indexes[&arm.size].find(word(q, "ask")?, &set, model)
    }
    /// One question, asked as an agent with these settings would.
    fn ask(&mut self, arm: &Arm, at: usize) -> Result<Tried, String> {
        let key = (arm.show().to_string(), at);
        if let Some(t) = self.done.get(&key) { return Ok(t.clone()) }
        let q = self.questions[at];
        let set = self.model(arm)?;
        let started = Instant::now();
        let mut model = Model { set: &set, plain: false };
        let found = self.look(arm, q, Some(&mut model))?;
        let had = self.holds(&found, q);
        let out = self.said(&mut model, &found, q, started, had)?;
        self.done.insert(key, out.clone());
        Ok(out)
    }
    fn said(&self, model: &mut Model, found: &[Value], q: &Value, started: Instant, had: bool) -> Result<Tried, String> {
        let said = model.ask(&posed(word(self.job, "rules")?), &[json!({"role": "user", "text": format!("Passages from the documents:\n\n{}\n\nQuestion: {}", listed(found, 0), word(q, "ask")?)})], &[], None)?;
        Ok(Tried { right: right(&said.text, q), had, seconds: started.elapsed().as_secs_f64(), tokens: said.read + said.wrote, answer: said.text })
    }
    /// The model's settings. The room for text is worked out and not tried: too little cuts the passages off without a word, and too much is slow.
    fn model(&self, arm: &Arm) -> Result<Value, String> {
        let mut set = self.job["models"].get(arm.model).cloned().ok_or("There is no such model.")?;
        set["temperature"] = json!(arm.temperature);
        let most = set["max_tokens"].as_u64().unwrap_or(600);
        let text = arm.size * arm.count * if arm.rerank { 3 } else { 1 };
        if set["place"] == json!("ollama") { set["context"] = json!(((text / 3 + most + 800).div_ceil(2048) * 2048).clamp(4096, 131_072)) }
        Ok(set)
    }
    fn left(&self) -> f64 { self.job["seconds"].as_f64().unwrap_or(600.0) - self.began.elapsed().as_secs_f64() }
}

fn middle(mut v: Vec<f64>) -> f64 {
    if v.is_empty() { return 0.0 }
    v.sort_by(f64::total_cmp);
    if v.len() % 2 == 1 { v[v.len() / 2] } else { (v[v.len() / 2 - 1] + v[v.len() / 2]) / 2.0 }
}

pub fn run() -> Result<Value, String> {
    let mut text = String::new();
    std::io::stdin().read_line(&mut text).map_err(|e| e.to_string())?;
    let job: Value = serde_json::from_str(&text).map_err(|_| "The job can't be read.")?;
    let questions: Vec<&Value> = job["questions"].as_array().into_iter().flatten().collect();
    if questions.len() < FEWEST { return Err(format!("Give at least {FEWEST} questions. With fewer, chance decides.")) }
    let documents = &job["documents"];
    let numbers_of = |k: &str| -> Vec<u64> { job["space"][k].as_array().into_iter().flatten().filter_map(Value::as_u64).collect() };
    let start = Arm::read(&job["start"])?;
    let mut sizes = numbers_of("size");
    sizes.push(start.size);
    sizes.sort_unstable();
    sizes.dedup();

    // Read the documents in, once for each length of passage.
    let mut indexes = BTreeMap::new();
    for size in sizes {
        tell(json!({"stage": "read", "size": size}));
        let place = Path::new(word(&job, "room")?).join(format!("size-{size}"));
        find::index(&place, &json!({"documents": documents, "size": size, "overlap": size / 8, "embed": job["embed"]}))?;
        indexes.insert(size, Index::open(&place)?);
    }
    let all = documents.as_array().into_iter().flatten().filter_map(|d| d["id"].as_i64()).collect();
    let pages = documents.as_array().into_iter().flatten().flat_map(|d| d["pages"].as_array().into_iter().flatten()).map(|p| plain(p["text"].as_str().unwrap_or(""))).collect();
    let mut bench = Bench { job: &job, questions, indexes, all, pages, done: HashMap::new(), began: Instant::now() };
    let absent: Vec<usize> = (0..bench.questions.len()).filter(|i| bench.questions[*i]["found"].as_str().is_some_and(|s| { let s = plain(s); !bench.pages.iter().any(|p| p.contains(&s)) })).collect();

    let order = shuffled(bench.questions.len(), job["seed"].as_u64().unwrap_or(1));
    let kept = (order.len() * 2 / 5).max(FEWEST / 2);
    let (last, choose) = order.split_at(kept);

    // Searching alone takes no model, so every way can be tried on every question for choosing.
    let mut ways: Vec<String> = job["space"]["way"].as_array().into_iter().flatten().filter_map(Value::as_str).map(String::from).collect();
    if job["embed"].is_null() { ways = vec!["words".into()] }
    let mut looks: Vec<(Arm, usize, u64)> = Vec::new();
    let sourced: Vec<usize> = choose.iter().copied().filter(|i| bench.questions[*i]["found"].is_string() && !absent.contains(i)).collect();
    for &size in bench.indexes.keys() {
        for way in &ways {
            for count in numbers_of("count") {
                let arm = Arm { model: 0, size, way: way.clone(), count, rerank: false, temperature: 0.0 };
                let mut hits = 0;
                for &i in &sourced { hits += usize::from(bench.holds(&bench.look(&arm, bench.questions[i], None)?, bench.questions[i])) }
                looks.push((arm, hits, size * count));
            }
        }
    }
    // Of ways that find as much, the one that gives the model the least to read is best.
    looks.sort_by(|a, b| b.1.cmp(&a.1).then(a.2.cmp(&b.2)));
    tell(json!({"stage": "search", "questions": sourced.len(), "tried": looks.iter().map(|(a, hits, text)| json!({"size": a.size, "way": a.way, "count": a.count, "found": hits, "text": text})).collect::<Vec<_>>()}));
    // Finding more takes more text, and more text confuses a small model. So the best one goes on, and the best of those with half as much text, twice.
    let mut good: Vec<Arm> = Vec::new();
    let mut room = u64::MAX;
    for _ in 0..3 {
        if let Some((arm, _, text)) = looks.iter().find(|(_, _, t)| *t <= room) { good.push(arm.clone()); room = text / 2 }
    }

    let heats: Vec<f64> = job["space"]["temperature"].as_array().into_iter().flatten().filter_map(Value::as_f64).collect();
    let reranks: &[bool] = if job["space"]["rerank"] == json!(true) { &[false, true] } else { &[false] };
    // The likeliest first, since there may be no time for all: other models before more temperatures.
    let mut arms = vec![start.clone()];
    for &temperature in &heats {
        for &rerank in reranks {
            for look in &good {
                for model in 0..job["models"].as_array().map_or(0, Vec::len) {
                    let arm = Arm { model, rerank, temperature, ..look.clone() };
                    if !arms.contains(&arm) && arms.len() < ARMS { arms.push(arm) }
                }
            }
        }
    }
    // One answer with the settings in use shows how fast this computer is. It is asked twice, since the first also loads the model.
    let (mut asked, possible) = (4.min(choose.len()), arms.len());
    bench.ask(&start, choose[0])?;
    let warm = Instant::now();
    bench.ask(&start, choose[1])?;
    let mut pace = warm.elapsed().as_secs_f64();
    // Better to say so now than to overrun, or to choose between two setups on four questions.
    let least = pace * (2.2 * kept as f64 + 2.0 * choose.len() as f64);
    if bench.left() < least {
        return Err(format!("One answer takes {pace:.0} seconds here, so this test needs at least {:.0} minutes. Give it more time, or pick a faster model.", ((least + bench.began.elapsed().as_secs_f64()) / 60.0).ceil()));
    }
    // Halving costs about as much each round. What is left over after the last part is shared out among the rounds.
    let rounds = (choose.len() as f64 / asked as f64).log2().ceil() + 1.0;
    let room = (bench.left() - pace * 2.2 * kept as f64) / (pace * asked as f64 * rounds);
    arms.truncate((room.max(2.0) as usize).max(2));
    let tried = arms.len();
    tell(json!({"stage": "plan", "arms": tried, "possible": possible, "pace": pace, "questions": choose.len(), "kept": kept}));

    // Rounds. A model is loaded once for each round, since loading takes longer than answering.
    let (mut round, mut early) = (0, false);
    let most = job["most"].as_f64().filter(|s| *s > 0.0).unwrap_or(f64::INFINITY);
    loop {
        round += 1;
        arms.sort_by_key(|a| a.model);
        let mut scores: Vec<(Arm, usize, f64)> = Vec::new();
        for (at, arm) in arms.clone().iter().enumerate() {
            let (mut got, mut took) = (0, Vec::new());
            for &i in &choose[..asked] {
                let t = bench.ask(arm, i)?;
                got += usize::from(t.right);
                took.push(t.seconds);
                pace = pace * 0.9 + t.seconds * 0.1;
            }
            scores.push((arm.clone(), got, middle(took)));
            tell(json!({"stage": "try", "round": round, "at": at + 1, "of": arms.len(), "questions": asked, "arm": arm.show(), "right": got, "seconds": scores.last().map(|s| s.2), "left": bench.left()}));
            // Time for the last part is set aside: it is the only part that tests anything.
            if bench.left() < pace * 2.2 * kept as f64 && at + 1 < arms.len() { early = true; break }
        }
        // Those that are slower than a person accepts only go on if nothing else does.
        scores.sort_by(|a, b| (a.2 > most).cmp(&(b.2 > most)).then(b.1.cmp(&a.1)).then(a.2.total_cmp(&b.2)));
        // A round that was cut short says nothing about those that didn't get their turn, so it only ends the search.
        let full = asked == choose.len();
        let go = if full || early { 1 } else { scores.len().div_ceil(2) };
        arms = scores.iter().take(go).map(|s| s.0.clone()).collect();
        if full || early || arms.len() == 1 && arms[0] == start { break }
        if !arms.contains(&start) { arms.push(start.clone()) }
        asked = (asked * 2).min(choose.len());
    }
    let best = arms[0].clone();

    // The questions that had no part in the choice.
    let mut table = [0usize; 4];
    let (mut ours, mut theirs) = (Vec::new(), Vec::new());
    let mut pair = vec![best.clone(), start.clone()];
    pair.dedup();
    pair.sort_by_key(|a| a.model);
    for arm in &pair {
        for (n, &i) in last.iter().enumerate() {
            bench.ask(arm, i)?;
            tell(json!({"stage": "confirm", "at": n + 1, "of": last.len(), "arm": arm.show()}));
        }
    }
    for &i in last {
        let (a, b) = (bench.ask(&best, i)?, bench.ask(&start, i)?);
        table[match (a.right, b.right) { (true, true) => 0, (true, false) => 1, (false, true) => 2, _ => 3 }] += 1;
        ours.push(a);
        theirs.push(b);
    }
    let share = |all: &[Tried]| { let n = all.len() as f64; let got = all.iter().filter(|t| t.right).count(); let (low, high) = wilson(got as f64, n); json!({"right": got, "of": all.len(), "low": low, "high": high, "seconds": middle(all.iter().map(|t| t.seconds).collect()), "tokens": middle(all.iter().map(|t| t.tokens as f64).collect())}) };
    let same = best == start;
    let p = mcnemar(table[1], table[2]);
    let (gap, low, high) = difference(table[0], table[1], table[2], table[3]);
    let logs: Vec<f64> = ours.iter().zip(&theirs).map(|(a, b)| (a.seconds.max(1e-3) / b.seconds.max(1e-3)).ln()).collect();
    let pace_of = Units::alone(logs.len()).mean(&logs);
    let verdict = if same { "same" } else if p < 0.05 && gap > 0.0 { "better" } else if p < 0.05 { "worse" } else { "unclear" };

    // Why the rest is wrong. Given the right page by hand, does the model answer then?
    let set = bench.model(&best)?;
    let mut causes = Vec::new();
    for (&i, t) in last.iter().zip(&ours).filter(|(_, t)| !t.right) {
        let q = bench.questions[i];
        let cause = if q["none"] == json!(true) { "invented" } else if absent.contains(&i) { "data" } else if q["found"].is_null() { "unknown" } else if t.had { "model" } else {
            let source = plain(q["found"].as_str().unwrap_or(""));
            let page: Vec<Value> = documents.as_array().into_iter().flatten().flat_map(|d| d["pages"].as_array().into_iter().flatten().map(move |p| (d, p))).filter(|(_, p)| plain(p["text"].as_str().unwrap_or("")).contains(&source)).take(1).map(|(d, p)| json!({"name": d["name"], "page": p["page"], "text": p["text"]})).collect();
            if bench.said(&mut Model { set: &set, plain: false }, &page, q, Instant::now(), true)?.right { "search" } else { "both" }
        };
        causes.push(json!({"question": q["ask"], "cause": cause, "answer": t.answer.chars().take(600).collect::<String>(), "found": q["found"], "expect": q["expect"]}));
    }
    Ok(json!({
        "best": best.show(), "start": start.show(), "same": same, "verdict": verdict, "p": p, "gap": gap, "low": low, "high": high, "won": table[1], "lost": table[2],
        "now": share(&theirs), "new": share(&ours), "context": set["context"], "causes": causes, "absent": absent.iter().map(|i| bench.questions[*i]["ask"].clone()).collect::<Vec<_>>(),
        // Time differs by a factor and not by an amount, so its logarithm is tested, question by question.
        "pace": json!({"times": pace_of.mean.exp(), "p": pace_of.p}), "needed": if verdict == "unclear" { needed(table[1], table[2], last.len()) } else { None }, "tried": tried, "possible": possible, "rounds": round, "early": early, "chose": choose.len(), "kept": last.len(), "answers": bench.done.len(), "seconds": bench.began.elapsed().as_secs_f64(), "seed": job["seed"],
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn answers_are_marked_by_what_they_say() {
        let q = json!({"expect": [{"number": {"value": 1250.5}}]});
        assert!(right("It costs $1,250.50 now.", &q) && !right("It costs 1250.", &q));
        assert_eq!(numbers("K218 at -3.5, then 1,250 and 2026-12"), vec![218.0, -3.5, 1250.0, 2026.0, 12.0]);
        let q = json!({"expect": [{"contains": ["locked cage", "cage"]}, {"excludes": "shelf"}]});
        assert!(right("In the Locked  Cage [1].", &q) && !right("In the cage, or on the shelf.", &q) && !right("The documents don't say. A cage?", &q));
        assert!(right("The documents don’t say.", &json!({"none": true})) && !right("9 Nm", &json!({"none": true})));
        assert!(!right("anything", &json!({"expect": []})));
    }

    #[test]
    fn the_interval_is_newcombes() {
        // Worked out apart from this code, in Python, from the formulas in his paper.
        for ((a, b, c, d), low, high) in [((36, 12, 2, 0), 0.0569296, 0.3404276), ((10, 3, 1, 6), -0.1066232, 0.2922645)] {
            let said = difference(a, b, c, d);
            assert!((said.1 - low).abs() < 1e-6 && (said.2 - high).abs() < 1e-6, "{said:?}");
        }
        // The same both ways, and always around the difference.
        for (a, b, c, d) in [(10, 3, 1, 6), (0, 5, 0, 5), (20, 0, 0, 0), (3, 0, 9, 1)] {
            let ((g, l, h), (g2, l2, h2)) = (difference(a, b, c, d), difference(a, c, b, d));
            assert!((g + g2).abs() < 1e-12 && (l + h2).abs() < 1e-9 && (h + l2).abs() < 1e-9 && l <= g && g <= h);
        }
    }

    #[test]
    fn a_shuffle_repeats_and_loses_nothing() {
        let mut a = shuffled(50, 7);
        assert_eq!(a, shuffled(50, 7));
        assert_ne!(a, shuffled(50, 8));
        a.sort_unstable();
        assert_eq!(a, (0..50).collect::<Vec<_>>());
    }

    #[test]
    fn small_gaps_need_many_questions() {
        assert_eq!(needed(3, 3, 20), None);
        assert!(needed(4, 2, 40).unwrap() > 400 && needed(10, 0, 20).unwrap() < 20);
    }
}

//! What an agent's model reads at once. A longer talk costs more and is answered worse, and a model server that runs out of
//! room drops the start of it without a word. So old results are set aside before that happens. They are kept in full here,
//! and the model can read them again. None of this asks a model anything.
//!
//! Where it comes from: https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents (clear old results),
//! https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus (only in ways that can be undone, and
//! rarely, since each change makes the server read everything anew), https://www.trychroma.com/research/context-rot.

use serde_json::{Value, json};
use std::collections::BTreeSet;

const FULL: f64 = 0.6; // Above this share of the room, results are set aside,
const EASY: f64 = 0.4; // until this share is left. The gap keeps it from happening at every step.
const FRESH: usize = 3; // The newest results stay as they are for as long as they fit.
const SHORT: usize = 400; // Characters. Setting aside less than this saves nothing.
const LONGEST: usize = 20_000; // Characters of one result.

pub struct Room {
    pub limit: f64, // Tokens
    rate: f64,      // Characters for each token, measured on what this model said it read.
    pub held: Vec<String>,
    pub aside: BTreeSet<usize>,
    cut: bool,
    whole: f64,
    pub saved: f64, // Tokens that didn't have to be read, over all steps.
}

fn size(rules: &str, tools: &[Value], talk: &[Value]) -> usize {
    let long = |v: &Value| if v.is_null() { 0 } else { v.to_string().len() };
    rules.len() + tools.iter().map(long).sum::<usize>() + talk.iter().map(|m| m["text"].as_str().unwrap_or("").len() + long(&m["calls"]) + 24).sum::<usize>()
}

fn first(text: &str, count: usize) -> String { text.chars().take(count).collect() }

impl Room {
    /// `context` is what the model reads and writes at once, in tokens, and `answer` the longest answer.
    pub fn new(context: u64, answer: u64) -> Room {
        Room { limit: (context.saturating_sub(answer) as f64 * 0.95).max(256.0), rate: 3.2, held: Vec::new(), aside: BTreeSet::new(), cut: false, whole: 0.0, saved: 0.0 }
    }

    /// True once there is something to read again, and from then on.
    pub fn reads(&self) -> bool { self.cut || !self.aside.is_empty() }

    pub fn tool() -> Value {
        json!({"name": "read_again", "about": "Read an earlier result that was set aside or cut off", "reads": true, "input": {"type": "object", "properties": {
            "result": {"type": "integer", "description": "Its number"}, "words": {"type": "string", "description": "Only the parts around these words"},
            "from": {"type": "integer", "description": "The character to start at, for a long one"}}, "required": ["result"]}})
    }

    fn most(&self) -> usize { LONGEST.min((self.limit * self.rate / 4.0) as usize).max(SHORT) }

    /// Keep a result in full. Gives the message as the model reads it.
    pub fn keep(&mut self, mut message: Value, text: String) -> Value {
        let (number, most) = (self.held.len(), self.most());
        message["text"] = json!(self.shown(&text, number, 0, most));
        message["held"] = json!(number);
        self.held.push(text);
        message
    }

    fn shown(&mut self, text: &str, number: usize, from: usize, most: usize) -> String {
        let all = text.chars().count();
        if from == 0 && all <= most { return text.into() }
        let mut part: String = text.chars().skip(from).take(most).collect();
        let end = from + part.chars().count();
        // A part from the middle of a table means little without the names of its fields.
        let at = text.char_indices().nth(from).map_or(text.len(), |c| c.0);
        if let Some(names) = crate::lean::head(text, at) { part = format!("{names}\n…{part}") }
        if end >= all { return part }
        self.cut = true;
        format!("{part}\n(Characters {from} to {end} of {all}. For the rest: read_again with result {}, from {end}.)", number + 1)
    }

    pub fn again(&mut self, input: &Value) -> Result<(usize, String), String> {
        let number = input["result"].as_u64().unwrap_or(0) as usize;
        let text = number.checked_sub(1).and_then(|n| self.held.get(n)).ok_or("There is no result with that number.")?.clone();
        let most = self.most();
        let words: Vec<String> = input["words"].as_str().unwrap_or("").to_lowercase().split_whitespace().map(String::from).collect();
        if words.is_empty() { return Ok((number - 1, self.shown(&text, number - 1, input["from"].as_u64().unwrap_or(0) as usize, most))) }
        if let Some(lines) = crate::lean::only(&text, &words) { return Ok((number - 1, first(&lines, most))) }
        // The parts around each place where one of the words stands.
        let (all, low): (Vec<char>, Vec<char>) = (text.chars().collect(), text.chars().map(|c| c.to_lowercase().next().unwrap_or(c)).collect());
        let mut parts: Vec<(usize, usize)> = Vec::new();
        for word in &words {
            let word: Vec<char> = word.chars().collect();
            for at in 0..(low.len() + 1).saturating_sub(word.len()) { if low[at..].starts_with(&word) { parts.push((at.saturating_sub(160), (at + word.len() + 160).min(all.len()))) } }
        }
        parts.sort_unstable();
        let mut joined: Vec<(usize, usize)> = Vec::new();
        for (a, b) in parts { match joined.last_mut() { Some(last) if a <= last.1 => last.1 = last.1.max(b), _ => joined.push((a, b)) } }
        if joined.is_empty() { return Ok((number - 1, "Those words aren't in it.".into())) }
        Ok((number - 1, first(&joined.iter().map(|(a, b)| all[*a..*b].iter().collect::<String>()).collect::<Vec<_>>().join("\n…\n"), most)))
    }

    fn drop(&mut self, message: &mut Value) {
        let number = message["held"].as_u64().unwrap_or(0) as usize;
        self.aside.insert(number);
        message["text"] = json!(format!("(Result {} was set aside to save room. It began: {}… Read it again with read_again if you need it.)", number + 1, first(&self.held[number], 160)));
        message["aside"] = json!(true);
    }

    /// Make the talk fit. Results go first, the oldest before the others, then what was said before this task.
    pub fn fit(&mut self, rules: &str, tools: &[Value], talk: &mut [Value], before: usize) -> Result<(), String> {
        let tokens = |talk: &[Value], rate: f64| size(rules, tools, talk) as f64 / rate;
        let results = |talk: &[Value]| talk.iter().enumerate().filter(|(_, m)| m["held"].is_number() && m["aside"].is_null()).map(|(i, m)| (i, m["text"].as_str().unwrap_or("").len())).collect::<Vec<_>>();
        if tokens(talk, self.rate) > FULL * self.limit {
            let last = talk.iter().rposition(|m| m["role"] == "assistant").unwrap_or(0);
            let there = results(talk);
            let old = there.len().saturating_sub(FRESH);
            for (at, &(i, long)) in there.iter().enumerate() {
                let share = tokens(talk, self.rate) / self.limit;
                if share <= EASY || at >= old && share <= 0.9 || i > last { break }
                if long > SHORT { self.drop(&mut talk[i]) }
            }
            if tokens(talk, self.rate) > self.limit {
                for m in talk.iter_mut().take(before) {
                    let said = m["text"].as_str().unwrap_or("").to_string();
                    if said.len() > SHORT { m["text"] = json!(first(&said, SHORT) + "…") }
                }
            }
            // The newest results have to share what is left.
            let over = tokens(talk, self.rate) - self.limit;
            if over > 0.0 {
                let new: Vec<(usize, usize)> = results(talk).into_iter().filter(|(i, _)| *i > last).collect();
                let left = new.iter().map(|x| x.1).sum::<usize>() as f64 - over * self.rate;
                let each = (left / new.len().max(1) as f64) as i64 - 120;
                if each < 200 { return Err("This task is longer than the model can read at once. Give it more context under All settings, or a shorter task.".into()) }
                for (i, _) in new {
                    let number = talk[i]["held"].as_u64().unwrap_or(0) as usize;
                    let text = self.held[number].clone();
                    talk[i]["text"] = json!(self.shown(&text, number, 0, each as usize / 2)); // Letters outside English take more than one byte.
                }
            }
        }
        let sent = size(rules, tools, talk) as f64;
        self.whole = sent + talk.iter().filter(|m| m["aside"] == json!(true)).map(|m| self.held[m["held"].as_u64().unwrap_or(0) as usize].len() as f64 - m["text"].as_str().unwrap_or("").len() as f64).sum::<f64>();
        self.saved += (self.whole - sent).max(0.0) / self.rate;
        Ok(())
    }

    /// How full it is, from 0 to 1.
    pub fn share(&self, rules: &str, tools: &[Value], talk: &[Value]) -> f64 { size(rules, tools, talk) as f64 / self.rate / self.limit }

    /// The model says how many tokens it read, which is what a character really takes with it.
    pub fn learn(&mut self, rules: &str, tools: &[Value], talk: &[Value], read: u64) {
        let sent = size(rules, tools, talk) as f64;
        if read > 200 { self.rate = (sent / read as f64).clamp(1.0, 5.0) }
    }
}

#[derive(Default)]
struct Told { numbers: Vec<f64>, names: BTreeSet<String> }

/// Each number and each name with digits in a text, with how many decimals it was written with.
pub fn figures(text: &str) -> Vec<(String, Option<(f64, usize)>, bool)> {
    let c: Vec<char> = text.chars().collect();
    let (mut out, mut i) = (Vec::new(), 0);
    while i < c.len() {
        if !c[i].is_alphanumeric() { i += 1; continue }
        let from = i;
        while i < c.len() && (c[i].is_alphanumeric() || "-./,:_".contains(c[i]) && c.get(i + 1).is_some_and(|n| n.is_alphanumeric())) { i += 1 }
        let token: String = c[from..i].iter().collect();
        if !token.chars().any(|c| c.is_ascii_digit()) { continue }
        let line = c[..from].iter().rev().take_while(|c| **c != '\n').all(|c| c.is_whitespace() || *c == '*');
        let marker = line && matches!(c.get(i), Some('.' | ')')) || from > 0 && c[from - 1] == '[' && c.get(i) == Some(&']');
        out.push((token.to_lowercase(), number(&token), marker));
    }
    out
}

/// 12,400 and 7.1 and 7,1 and 40mm. Not SP-070 and not 2026-12-22, which are names.
fn number(token: &str) -> Option<(f64, usize)> {
    let end = token.find(|c: char| !c.is_ascii_digit() && c != '.' && c != ',').unwrap_or(token.len());
    let (digits, unit) = token.split_at(end);
    if digits.is_empty() || unit.chars().count() > 4 || !unit.chars().all(|c| c.is_alphabetic() || c == '/') { return None }
    let parts: Vec<&str> = digits.split(',').collect();
    let grouped = parts.len() > 1 && parts[1..].iter().enumerate().all(|(i, p)| p.split('.').next().is_some_and(|p| p.len() == 3) && (i + 2 == parts.len() || !p.contains('.')));
    let plain = if grouped { digits.replace(',', "") } else { digits.replace(',', ".") };
    let decimals = plain.split_once('.').map_or(0, |(_, d)| d.len());
    plain.parse().ok().map(|v| (v, decimals))
}

/// Figures and part numbers of an answer that stand in nothing the agent was given. It may have worked them out, or made them up.
/// Whole numbers up to ten are left out: they stand in nearly every text, so finding one says nothing.
pub fn unseen(answer: &str, given: &[&str]) -> Vec<String> {
    let mut told = Told::default();
    for text in given {
        for (token, value, _) in figures(text) {
            if let Some((v, _)) = value { told.numbers.push(v) }
            for part in token.split(['-', '/', ':', '.', ',', '_']) { if let Ok(v) = part.parse::<f64>() { told.numbers.push(v) } }
            told.names.insert(token);
        }
    }
    let mut out: Vec<String> = Vec::new();
    for (token, value, marker) in figures(answer) {
        if marker || told.names.contains(&token) || out.contains(&token) { continue }
        let known = match value {
            Some((v, 0)) if v <= 10.0 => true,
            // Rounded, or a share as a percentage.
            Some((v, d)) => { let ten = 10f64.powi(d as i32); told.numbers.iter().any(|x| [*x, x * 100.0].iter().any(|x| ((x * ten).round() / ten - v).abs() < 1e-9 * v.abs().max(1.0))) }
            None => token.split(['-', '/', ':', '_']).all(|p| p.parse::<f64>().is_ok_and(|v| told.numbers.contains(&v))), // A date in another form
        };
        if !known { out.push(token) }
    }
    out.truncate(20);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn talk(room: &mut Room, count: usize, long: usize) -> Vec<Value> {
        let mut talk = vec![json!({"role": "user", "text": "Which mill?"})];
        for i in 0..count {
            talk.push(json!({"role": "assistant", "text": "", "calls": [{"id": format!("c{i}"), "name": "find_rows", "input": {}}]}));
            talk.push(room.keep(json!({"role": "tool", "id": format!("c{i}"), "name": "find_rows"}), format!("start{i} {} end{i}", "x".repeat(long))));
        }
        talk
    }

    #[test]
    fn old_results_go_first_and_can_be_read_again() {
        let mut room = Room::new(4000, 500);
        let mut said = talk(&mut room, 8, 1500);
        assert!(room.share("", &[], &said) > 1.0);
        room.fit("", &[], &mut said, 0).unwrap();
        assert!(room.share("", &[], &said) <= 0.75);
        assert_eq!(said[0]["text"], "Which mill?");
        assert!(said[2]["text"].as_str().unwrap().contains("Result 1 was set aside") && said[2]["text"].as_str().unwrap().contains("start0"));
        for i in [12, 14, 16] { assert!(said[i]["aside"].is_null()) } // The newest three
        let count = room.aside.len();
        room.fit("", &[], &mut said, 0).unwrap();
        assert_eq!(room.aside.len(), count); // Once is enough.
        assert!(room.saved > 0.0 && room.reads());
        assert!(room.again(&json!({"result": 1})).unwrap().1.ends_with("end0"));
        assert!(room.again(&json!({"result": 1, "words": "END0"})).unwrap().1.len() < 400);
        assert_eq!(room.again(&json!({"result": 1, "words": "lathe"})).unwrap().1, "Those words aren't in it.");
        for bad in [0, 9] { assert!(room.again(&json!({"result": bad})).is_err()) }
    }

    #[test]
    fn a_long_result_is_read_in_parts_that_add_up() {
        let mut room = Room::new(2048, 500);
        let text: String = (0..3000).map(|i| format!("{i} ")).collect();
        let shown = room.keep(json!({}), text.clone())["text"].as_str().unwrap().to_string();
        assert!(room.reads() && shown.contains("read_again with result 1, from"));
        let (mut all, mut from) = (String::new(), 0);
        loop {
            let part = room.again(&json!({"result": 1, "from": from})).unwrap().1;
            let (body, more) = part.rsplit_once("\n(Characters").map_or((part.as_str(), false), |(b, _)| (b, true));
            all.push_str(body);
            from = all.chars().count();
            if !more { break }
        }
        assert_eq!(all, text);
    }

    #[test]
    fn many_results_at_once_share_the_room_and_a_task_that_never_fits_says_so() {
        let mut room = Room::new(4000, 500);
        let mut said = vec![json!({"role": "user", "text": "Go"}), json!({"role": "assistant", "text": ""})];
        for _ in 0..6 { let m = room.keep(json!({"role": "tool"}), "é".repeat(9000)); said.push(m) }
        room.fit("", &[], &mut said, 0).unwrap();
        assert!(room.share("", &[], &said) <= 1.0);
        assert!(said[2..].iter().all(|m| m["aside"].is_null() && m["text"].as_str().unwrap().contains("read_again")));
        assert!(Room::new(2048, 500).fit("", &[], &mut [json!({"role": "user", "text": "x".repeat(20_000)})], 0).is_err());
        // What was said before this task gives way too.
        let mut said = vec![json!({"role": "user", "text": "a".repeat(9000)}), json!({"role": "assistant", "text": "b".repeat(9000)}), json!({"role": "user", "text": "Now?"})];
        room.fit("", &[], &mut said, 2).unwrap();
        assert!(said[0]["text"].as_str().unwrap().len() < 500 && said[2]["text"] == "Now?");
    }

    #[test]
    fn it_learns_how_many_tokens_a_text_takes() {
        let mut room = Room::new(4000, 500);
        let said = [json!({"role": "user", "text": "工".repeat(1000)})];
        let before = room.share("", &[], &said);
        room.learn("", &[], &said, 1500);
        assert!((room.rate - 3024.0 / 1500.0).abs() < 1e-9 && room.share("", &[], &said) > before);
    }

    #[test]
    fn figures_that_nobody_gave_it_are_named() {
        let given = ["Order 1042 of 2026-12-22: 12,400.50 EUR, 0.1243 scrap", "{\"rows\":[[1,\"SKF-7014\",250]]}"];
        for fine in ["12400.50 EUR", "€12,400.5 on 22 December 2026", "Scrap is 12.4% [3].", "1. Order 1042\n2. Bearing skf-7014, 250 pieces", "due 22/12/2026", "2 of 3 machines", "250pcs"] { assert_eq!(unseen(fine, &given), Vec::<String>::new(), "{fine}") }
        assert_eq!(unseen("Order 1043 takes SKF-7015, 251 pieces for 12,450.50 EUR, 7,2 mm", &given), ["1043", "skf-7015", "251", "12,450.50", "7,2"]);
    }
}

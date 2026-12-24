//! What a model wants to write down, held against what it was told. Asked to add a customer, a model likes to fill the empty fields too,
//! with a contact, an address and a phone number that sound right. So every value of a change has to stand in what the person said or in
//! what was read. One that nobody said is left out if the action can do without it. One that is needed goes back to the model once. If it
//! stays with it, the person sees on the card that nobody said it.
//!
//! This is a rule about words and numbers and asks no model. It finds what was made up as a whole. It doesn't notice a value that was
//! said about something else, which is one reason why a person still decides.

use crate::base::days;
use crate::dated::{Day, find, numeric, told};
use crate::room::figures;
use serde_json::{Map, Value, json};
use std::collections::BTreeSet;

pub struct Heard {
    words: BTreeSet<String>,
    joined: String,
    numbers: Vec<f64>,
    days: Vec<Day>,    // What the person said about time (dated.rs),
    figures: Vec<i64>, // the days written as 1/15,
    vague: bool,       // and whether they said it in a way that isn't read here: another language, or "in a few weeks".
}

/// Words that say nothing about whether something was said, and what a model writes for "nobody told me".
const SMALL: &str = " a an the of for in on at to and or is are be it its this that with by from as no not none unknown unspecified specified said given known provided yet na n mr mrs ms ";
/// Said about time, but not read here.
const VAGUE: &str = " fortnight christmas easter thanksgiving holidays heute morgen gestern montag dienstag mittwoch donnerstag freitag samstag sonntag woche wochen monat januar februar märz mai juni juli oktober dezember hoy ayer mañana lunes martes miércoles jueves viernes sábado domingo semana semanas mes meses enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre demain hier lundi mardi mercredi jeudi vendredi samedi dimanche semaine semaines mois janvier février mars avril juin juillet août septembre octobre novembre décembre ";
const COUNTS: [(&str, f64); 34] = [
    ("two", 2.0), ("three", 3.0), ("four", 4.0), ("five", 5.0), ("six", 6.0), ("seven", 7.0), ("eight", 8.0), ("nine", 9.0), ("ten", 10.0), ("eleven", 11.0), ("twelve", 12.0), ("thirteen", 13.0), ("fourteen", 14.0),
    ("fifteen", 15.0), ("sixteen", 16.0), ("seventeen", 17.0), ("eighteen", 18.0), ("nineteen", 19.0), ("twenty", 20.0), ("thirty", 30.0), ("forty", 40.0), ("fifty", 50.0), ("sixty", 60.0), ("seventy", 70.0), ("eighty", 80.0),
    ("ninety", 90.0), ("one", 1.0), ("couple", 2.0), ("pair", 2.0), ("both", 2.0), ("half", 0.5), ("hundred", 100.0), ("thousand", 1000.0), ("dozen", 12.0),
];

fn tokens(text: &str) -> Vec<String> { text.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|t| !t.is_empty()).map(String::from).collect() }
fn bare(text: &str) -> String { text.to_lowercase().chars().filter(|c| c.is_alphanumeric()).collect() }
fn among(list: &str, word: &str) -> bool { list.contains(&format!(" {word} ")) }
fn digits(word: &str) -> bool { word.chars().any(|c| c.is_ascii_digit()) }

/// One more word of a number: what the number is now, and the one before it if this word begins another.
fn grown(now: Option<f64>, name: &str, v: f64) -> (f64, Option<f64>) {
    match (now, name) { (Some(n), "hundred" | "thousand" | "dozen") => (n * v, None), (Some(n), _) if n >= 100.0 || n >= 20.0 && v < 10.0 => (n + v, None), (now, _) => (v, now) }
}

/// "Twenty-five" is 25, if a text is nothing but one number.
pub fn spelled(text: &str) -> Option<f64> {
    let mut now = None;
    for word in tokens(text).iter().filter(|w| *w != "and" && *w != "a") {
        let &(name, v) = COUNTS.iter().find(|c| c.0 == word)?;
        let (number, before) = grown(now, name, v);
        if before.is_some() { return None }
        now = Some(number);
    }
    now
}

impl Heard {
    /// `said` is what the person said, and `read` what came back from tools. A day may be copied from either, but only the person's words
    /// can mean one.
    pub fn of(said: &[&str], read: &[&str], today: i64) -> Heard {
        let mut out = Heard { words: BTreeSet::new(), joined: String::new(), numbers: vec![0.0, 1.0], days: Vec::new(), figures: Vec::new(), vague: false };
        for text in said {
            out.days.extend(find(text, today));
            out.figures.extend(numeric(text, today));
            let words = tokens(text);
            out.vague |= words.iter().any(|w| among(VAGUE, w)) || words.windows(3).any(|w| ["few", "couple", "several"].contains(&&*w[0]) && w[1..].iter().any(|u| ["days", "weeks", "months"].contains(&&**u)));
        }
        for text in said.iter().chain(read) {
            out.joined += &bare(text);
            out.joined.push('\n');
            for (token, value, _) in figures(text) {
                out.numbers.extend(value.map(|v| v.0));
                out.numbers.extend(token.split(|c: char| !c.is_ascii_digit()).filter_map(|p| p.parse::<f64>().ok()));
            }
            // "Three hundred and twenty" is 320, and each part of it was said too.
            let mut now: Option<f64> = None;
            for word in tokens(text) {
                let Some(&(name, v)) = COUNTS.iter().find(|c| c.0 == word) else {
                    if word != "and" { out.numbers.extend(now.take()) }
                    out.words.insert(word);
                    continue;
                };
                out.numbers.push(v);
                let (number, before) = grown(now, name, v);
                out.numbers.extend(before);
                now = Some(number);
                out.words.insert(word);
            }
            out.numbers.extend(now);
        }
        out
    }

    fn number(&self, v: f64) -> bool { self.numbers.iter().any(|x| (x - v).abs() <= 1e-9 * v.abs().max(1.0)) }

    fn word(&self, word: &str) -> bool {
        if digits(word) { return self.words.contains(word) || word.parse::<f64>().is_ok_and(|v| self.number(v)) }
        // "Scratch" was said by who said "scratches".
        let long = word.chars().count();
        self.words.contains(word) || long >= 3 && self.words.iter().any(|w| w.chars().count() >= 3 && w.chars().zip(word.chars()).take_while(|(a, b)| a == b).count() >= long.min(w.chars().count()).min(6))
    }

    pub fn knows(&self, value: &Value) -> bool {
        match value {
            Value::Number(n) => n.as_f64().is_some_and(|v| self.number(v)),
            Value::String(s) => self.text(s),
            Value::Array(all) => all.iter().all(|v| self.knows(v)),
            Value::Object(all) => all.values().all(|v| self.knows(v)),
            _ => true,
        }
    }

    fn text(&self, s: &str) -> bool {
        let whole = bare(s);
        if whole.is_empty() || self.joined.contains(&whole) { return true }
        let parts: Vec<&str> = s.trim().split(|c: char| !c.is_ascii_digit()).collect();
        let part = |i: usize| parts.get(i).and_then(|p| p.parse::<f64>().ok());
        // 2027-01-15 was said by who said "January 15", and 2026-12-25 on the Thursday before it by who said "Friday". "The Tuesday after
        // New Year" is a Tuesday too.
        if let Some(day) = s.get(..10).and_then(days) {
            return self.vague || self.figures.contains(&day) || self.days.iter().any(|d| {
                (d.from..=d.to).contains(&day) || d.or.is_some_and(|(a, b)| (a..=b).contains(&day)) || d.said.ends_with("day") && d.from == d.to && self.joined.contains("after") && (day - d.from) % 7 == 0 && (0..70).contains(&(day - d.from))
            });
        }
        // 14:00 was said by who said "2 pm".
        if parts.len() == 2 && s.contains(':') && parts[1].len() == 2 { return part(0).is_some_and(|h| h > 1.0 && self.number(h) || h > 12.0 && self.number(h - 12.0) || self.words.contains("noon") || self.words.contains("midnight")) }
        // Addresses, phone numbers and codes are right as a whole or not at all.
        let count = s.chars().filter(char::is_ascii_digit).count();
        if s.contains('@') && !s.trim().contains(' ') || count >= 5 && s.chars().filter(|c| c.is_alphabetic()).count() <= count { return false }
        let said: Vec<String> = tokens(s).into_iter().filter(|t| !among(SMALL, t) && (digits(t) || t.chars().count() >= 2)).collect();
        let (marked, plain): (Vec<&String>, Vec<&String>) = said.iter().partition(|t| digits(t));
        marked.iter().all(|t| self.word(t)) && (plain.is_empty() || plain.iter().any(|t| self.word(t)))
    }

    /// What the person's words about time mean, as a sentence.
    pub fn when(&self) -> String { told(&self.days) }
}

/// A change as it may go on: what is left of it, what was left out, and what is needed though nobody said it.
pub fn sift(input: &Value, of: &Value, heard: &Heard) -> (Value, Vec<Value>, Vec<Value>) {
    let (mut kept, mut left, mut doubt) = (Map::new(), Vec::new(), Vec::new());
    for (key, value) in input.as_object().into_iter().flatten() {
        let (field, must) = (&of["properties"][key], of["required"].as_array().is_some_and(|r| r.contains(&json!(key))));
        if field["enum"].is_array() || value.is_boolean() || value.is_null() { kept.insert(key.clone(), value.clone()); continue }
        if let (Some(rows), true) = (value.as_array(), field["items"]["properties"].is_object()) {
            let mut out = Vec::new();
            for row in rows { let (k, l, d) = sift(row, &field["items"], heard); out.push(k); left.extend(l); doubt.extend(d) }
            kept.insert(key.clone(), json!(out));
            continue;
        }
        let note = json!({"field": key.replace('_', " "), "value": value});
        if heard.knows(value) { kept.insert(key.clone(), value.clone()); } else if must { kept.insert(key.clone(), value.clone()); doubt.push(note) } else { left.push(note) }
    }
    (Value::Object(kept), left, doubt)
}

/// The same for a call that another program made: `{"input", "schema", "given": [texts]}`.
pub fn run(ask: &Value) -> Result<Value, String> {
    let given: Vec<&str> = ask["given"].as_array().ok_or("Say what was given.")?.iter().filter_map(Value::as_str).collect();
    let today = days(&crate::serve::today()).unwrap_or(0);
    let (input, left, doubt) = sift(&ask["input"], &ask["schema"], &Heard::of(&given, &[], today));
    Ok(json!({"input": input, "left": left, "doubt": doubt}))
}

/// What a call lacks before it can be a change at all, for the model to put right. A gate would only say that a person has to decide.
pub fn lacks(input: &Value, of: &Value) -> Vec<String> {
    of["required"].as_array().into_iter().flatten().filter_map(Value::as_str).filter(|k| input[*k].is_null() || input[*k] == json!("")).map(String::from).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn names(notes: &[Value]) -> Vec<&str> { notes.iter().filter_map(|n| n["field"].as_str()).collect() }
    fn heard(said: &str) -> Heard { Heard::of(&[said], &[], days("2026-12-24").unwrap()) } // A Thursday.

    #[test]
    fn a_number_in_words_is_a_number() {
        let of = |text: &str| spelled(text);
        assert_eq!((of("thirty"), of("Twenty-five"), of("three hundred and twenty"), of("a dozen"), of("two thousand")), (Some(30.0), Some(25.0), Some(320.0), Some(12.0), Some(2000.0)));
        assert_eq!((of("two three"), of("thirty days"), of(""), of("a")), (None, None, None, None));
    }

    #[test]
    fn what_nobody_said_is_left_out() {
        let customer = json!({"properties": {"name": {"type": "string"}, "contact": {"type": "string"}, "email": {"type": "string"}, "phone": {"type": "string"}}, "required": ["name"]});
        let made_up = json!({"name": "Red River Pumps", "contact": "Jane Doe", "email": "jane.doe@redriverpumps.com", "phone": "555-0123"});
        let (kept, left, doubt) = sift(&made_up, &customer, &heard("Red River Pumps just became a client"));
        assert_eq!((kept, names(&left), doubt.len()), (json!({"name": "Red River Pumps"}), vec!["contact", "email", "phone"], 0));
        assert_eq!(sift(&made_up, &customer, &heard("Red River Pumps just became a client. Jane is who we talk to, jane.doe@redriverpumps.com or 555 0123")).0, made_up);
        // It was read somewhere.
        assert!(Heard::of(&[], &["{\"contact\":\"Jane Doe\",\"phone\":\"555-0123\"}"], 0).knows(&json!("Jane Doe")));
    }

    #[test]
    fn what_is_needed_stays_and_is_named() {
        let closed = json!({"properties": {"name": {"type": "string"}, "first": {"type": "string"}, "last": {"type": "string"}}, "required": ["name", "first"]});
        let heard = heard("We are shut on January 2");
        let (kept, left, doubt) = sift(&json!({"name": "January 2", "first": "2026-12-24", "last": "2027-01-02"}), &closed, &heard);
        assert_eq!((kept["first"].as_str(), names(&left), names(&doubt)), (Some("2026-12-24"), vec![], vec!["first"]));
        assert_eq!(sift(&json!({"name": "January 2", "first": "2027-01-02"}), &closed, &heard).2.len(), 0);
        let order = json!({"properties": {"lines": {"type": "array", "items": {"properties": {"product": {"type": "string"}, "quantity": {"type": "integer"}, "due": {"type": "string"}}, "required": ["product", "quantity"]}}}, "required": ["lines"]});
        let (kept, left, doubt) = sift(&json!({"lines": [{"product": "Star tracker", "quantity": 30, "due": "2027-02-28"}, {"product": "Bracket", "quantity": 7}]}), &order, &super::tests::heard("Lumen wants 30 star trackers and some brackets"));
        assert_eq!((kept["lines"][0].clone(), names(&left), &doubt), (json!({"product": "Star tracker", "quantity": 30}), vec!["due"], &vec![json!({"field": "quantity", "value": 7})]));
        assert_eq!(lacks(&json!({"found": [1.5]}), &json!({"required": ["measure", "found"]})), ["measure"]);
    }

    #[test]
    fn it_takes_what_was_said_in_other_words() {
        for (said, value) in [
            ("by January 15", json!("2027-01-15")), ("by next Friday", json!("2027-01-01")), ("bis nächste Woche", json!("2027-01-01")), ("in February", json!("2027-02-28")), ("from 6 to 2 pm", json!("06:00")), ("from 6 to 2 pm", json!("14:00")),
            ("a dozen brackets", json!(12)), ("three hundred and twenty screws", json!(320)), ("twenty five of them", json!(25)), ("$1,250.50 each", json!(1250.5)), ("it needs a new one", json!(1)), ("4 have scratches", json!("Scratch")),
            ("the oven went down, a fuse", json!("Fuse blown")), ("nobody knows why", json!("Unknown")), ("batch b-77 came", json!("B77")), ("Red River Pumps", json!("red river")), ("It stopped 14 times in 90 days", json!("Stopped 14 times within the last 90 days.")), ("the readings were 12.01 and 12", json!([12.01, 12.0])), ("Monday to Friday", json!("Mon to Fri")),
            ("20 star trackers by Friday", json!("2026-12-25")), ("it came on Tuesday", json!("2026-12-22")), ("bis 15.1.", json!("2027-01-15")), ("due 1/15", json!("2027-01-15")), ("the Tuesday after New Year", json!("2027-01-05")), ("in a couple of weeks", json!("2027-01-08")),
            ("end of next week", json!("2027-01-01")), ("within 30 days", json!("2027-01-10")), ("due 2027-04-10", json!("2027-04-10")),
        ] { assert!(heard(said).knows(&value), "{said}: {value}") }
        for (said, value) in [
            ("We are shut on January 2", json!("2026-12-24")), ("make 40 brackets", json!("2027-01-31")), ("85 dollars", json!(8500)), ("some brackets", json!(20)), ("Red River Pumps", json!("info@redriverpumps.com")),
            ("order it", json!("PO-2026-1187")), ("It stopped 14 times in 90 days", json!("It stopped 19 times in the last 90 days.")),
            ("Mill 2 is down", json!("Spindle too hot")), ("Mill 1 is down", json!("Mill 2")), ("we start early", json!("06:00")), ("the readings were 12.01 and 12", json!([12.01, 11.98])),
            // Another day than the one that was said, though its number or its weekday stands there.
            ("25 sun sensors by Friday", json!("2026-12-29")), ("25 sun sensors by Friday", json!("2027-01-08")), ("20 of them on Mill 1", json!("2027-01-20")), ("by January 15", json!("2027-02-15")), ("in ten days", json!("2027-01-10")), ("they need 12 days", json!("2027-01-05")),
        ] { assert!(!heard(said).knows(&value), "{said}: {value}") }
        // What a tool gave holds many numbers, and none of them is a day.
        let read = Heard::of(&["plan it"], &["{\"days\":12,\"stock\":20,\"due\":\"2027-01-08\",\"week\":3}"], days("2026-12-24").unwrap());
        assert!(read.knows(&json!("2027-01-08")) && !read.knows(&json!("2027-01-20")) && !read.knows(&json!("2027-01-12")));
        assert_eq!(heard("25 by Friday").when(), "“friday” is 2026-12-25");
    }
}

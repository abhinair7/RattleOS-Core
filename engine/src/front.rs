//! What a sentence in the one field needs, once it is neither a change nor something that the records know: a job for once, which
//! takes reading and judging, or something that comes back and is better built. For a job, what it has to read and nothing else, so
//! that an agent starts with the fewest rights. No model is asked.
//!
//!   {"text", "reads": [{"name", "about"}], "named": ["machine", ...]}  ->  {"way": "agent" | "build", "reads": [...], "why"}

use crate::{pick, words};
use serde_json::{Value, json};

const MOST: usize = 6;
const POLITE: &[&str] = &["please", "can you", "could you", "would you", "will you", "i want you to", "i need you to", "i would like you to", "i'd like you to", "help me to", "help me", "i need", "i want", "give me", "get me", "let's", "hey", "ok", "okay", "now", "quickly"];
/// Words that a job for once begins with.
const JOBS: &[&str] = &["analyse", "analyze", "calculate", "check", "collect", "compare", "describe", "draft", "estimate", "evaluate", "examine", "explain", "explore", "figure", "find", "gather", "go", "identify", "inspect", "investigate", "list", "look", "outline", "point", "prepare", "propose", "rank", "read", "recommend", "research", "review", "scan", "search", "see", "study", "suggest", "summarise", "summarize", "tell", "translate", "work", "write", "a summary", "a report", "a list", "an overview", "a comparison", "an explanation", "a draft", "the reasons"];
const ASKING: &[&str] = &["who", "what", "which", "how", "when", "where", "why", "should", "could", "would", "can", "do", "does", "did", "is", "are", "was", "were", "will", "has", "have"];
/// It comes back, so it is worth building once.
const AGAIN: &[&str] = &["every", "each", "daily", "weekly", "monthly", "nightly", "whenever", "always", "never", "constantly", "regularly", "usually", "often", "automatically", "automate"];
/// What people say for things that a record calls by another name.
const MEANS: &[(&str, &str)] = &[
    ("overheat hot vibrat noise broke break breakdown stand still repair maintenance spindle coolant", "machines stops"),
    ("complain defect scrap reject wrong bad quality fault crack scratch", "faults measures"),
    ("scrap defect reject rework crack scratch", "faults"), // Words that name the record itself count twice.
    ("cause reason", "stops faults"),
    ("late delay deadline promise behind", "orders work_orders purchases"),
    ("produc made output shift happen", "runs stops work_orders"),
    ("capacity take fit make produce finish manage", "work_orders steps shifts"),
    ("supplier vendor buy bought purchas deliver price", "suppliers purchases materials"),
    ("stock inventory shelf reorder shortage", "products materials"),
    ("buy need order reorder shortage", "planning materials"),
    ("buy reorder", "planning"),
    ("pay paid owe money invoice bill overdue margin", "invoices customers"),
    ("customer client account call meeting discount effort", "customers orders"),
    ("ship send dispatch", "orders products"),
    ("decid decision agreed", "decisions"),
    ("product part piece", "products"),
];
const NAMED: &[(&str, &str)] = &[("machine", "machines stops"), ("customer", "customers orders invoices"), ("supplier", "suppliers purchases"), ("material", "materials purchases"), ("product", "products")];

fn begins(text: &str, with: &[&str]) -> bool {
    with.iter().any(|w| text.strip_prefix(w).is_some_and(|rest| rest.is_empty() || rest.starts_with(|c: char| !c.is_alphanumeric())))
}

/// Without the words that only make it polite.
fn plain(text: &str) -> String {
    let mut text = text.trim().to_lowercase().replace('\u{2019}', "'");
    while let Some(rest) = POLITE.iter().filter_map(|p| text.strip_prefix(p).filter(|r| r.starts_with(|c: char| !c.is_alphanumeric()))).min_by_key(|r| r.len()) {
        text = rest.trim_start_matches(|c: char| !c.is_alphanumeric()).to_string();
    }
    text
}

/// A job for somebody, however politely it is put, or something that has to happen again and again.
pub fn job(said: &str) -> bool {
    let text = plain(said);
    begins(&text, JOBS) || said.to_lowercase().split(|c: char| !c.is_alphanumeric()).any(|w| w == "me")
}
fn once(text: &str) -> bool {
    let spoken: Vec<&str> = text.split(|c: char| !c.is_alphanumeric() && c != '\'').filter(|w| !w.is_empty()).collect();
    let comes_back = spoken.iter().enumerate().any(|(i, w)| AGAIN.contains(w) && !(matches!(*w, "every" | "each") && spoken.get(i + 1).is_some_and(|next| !TIMES.contains(next))));
    !comes_back && (begins(text, JOBS) || begins(text, ASKING) || text.ends_with('?'))
}
const TIMES: &[&str] = &["day", "morning", "evening", "night", "week", "month", "quarter", "year", "hour", "shift", "time", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];

pub fn run(given: &Value) -> Result<Value, String> {
    let said = given["text"].as_str().filter(|t| !t.trim().is_empty()).ok_or("Say what you need.")?;
    let text = plain(said);
    if !once(&text) {
        return Ok(json!({"way": "build"}));
    }
    let reads: Vec<&Value> = given["reads"].as_array().into_iter().flatten().collect();
    let names: Vec<&str> = reads.iter().filter_map(|r| r["name"].as_str()).collect();
    let mut score: Vec<(f64, usize)> = names.iter().enumerate().map(|(i, _)| (0.0, i)).collect();
    let mut add = |wanted: &str, much: f64| {
        for w in wanted.split(' ') {
            if let Some(i) = names.iter().position(|n| *n == w) {
                score[i].0 += much;
            }
        }
    };
    let asked: Vec<String> = text.split(|c: char| !c.is_alphanumeric()).filter(|w| w.len() > 2).map(String::from).chain(words::terms(&text)).collect::<std::collections::BTreeSet<_>>().into_iter().collect();
    for (these, wanted) in MEANS {
        let hits = these.split(' ').filter(|t| asked.iter().any(|a| a.starts_with(t) || (t.len() > 4 && t.starts_with(a.as_str()) && a.len() > 3))).count();
        add(wanted, hits as f64);
    }
    for kind in given["named"].as_array().into_iter().flatten().filter_map(Value::as_str) {
        for (named, wanted) in NAMED {
            if *named == kind {
                add(wanted, 2.0);
            }
        }
    }
    let tools: Vec<Value> = reads.iter().map(|r| json!({"name": r["name"], "about": r["about"], "input": {}})).collect();
    for (place, i) in pick::best(&tools, &text).into_iter().enumerate() {
        score[i].0 += 1.5 / (place + 1) as f64;
    }
    score.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    let top = score.first().map_or(0.0, |s| s.0);
    let picked: Vec<&str> = score.iter().filter(|s| s.0 > 0.0 && s.0 >= top / 3.0).take(MOST).map(|s| names[s.1]).collect();
    Ok(json!({"way": "agent", "reads": picked}))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn way(text: &str) -> String {
        run(&json!({"text": text, "reads": []})).unwrap()["way"].as_str().unwrap().into()
    }

    #[test]
    fn a_job_for_once_is_told_from_something_that_comes_back() {
        for text in ["Could you please find out why the oven is slow?", "I need a summary of the faults", "list every torque value", "how could we ship it faster"] {
            assert_eq!(way(text), "agent", "{text}");
        }
        for text in ["Check the oven every morning", "We lose orders", "Each time the oven stops, nobody knows", "the oven is slow"] {
            assert_eq!(way(text), "build", "{text}");
        }
        assert!(run(&json!({"text": "  "})).is_err());
    }

    #[test]
    fn it_gets_what_the_words_need_and_no_more() {
        let reads = json!([{"name": "machines", "about": "Every machine and whether it runs"}, {"name": "stops", "about": "When machines stood still and why"}, {"name": "invoices", "about": "Bills and whether they are paid"}, {"name": "customers", "about": "Who buys"}, {"name": "orders", "about": "What was ordered"}]);
        let got = run(&json!({"text": "Find out why Mill 2 overheats", "reads": reads, "named": ["machine"]})).unwrap();
        assert_eq!(got["reads"], json!(["machines", "stops"]));
        let got = run(&json!({"text": "Write a note about the weather", "reads": reads})).unwrap();
        assert_eq!(got["reads"], json!([]));
    }
}

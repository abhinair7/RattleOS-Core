//! Session model. No files, external models or tools. Only explicit input.
use serde_json::{Value, json};
use std::collections::BTreeMap;

fn guess<'a>(
    seq: &[&'a str],
    context: &[&str],
    depth: usize,
    support: usize,
) -> Option<(&'a str, usize)> {
    if depth > 0 && context.is_empty() {
        return None;
    }
    for n in (0..=depth.min(context.len())).rev() {
        let mut counts = BTreeMap::new();
        for w in seq.windows(n + 1) {
            if w[..n] == context[context.len() - n..] {
                *counts.entry(w[n]).or_insert(0usize) += 1;
            }
        }
        if let Some((word, k)) = counts.iter().max_by_key(|(_, k)| **k) {
            if *k >= support && (depth == 0 || counts.values().filter(|v| *v == k).count() == 1) {
                return Some((*word, *k));
            }
        }
        if depth > 0 && n <= 1 {
            break;
        }
    }
    None
}
fn tokens(s: &str) -> Vec<String> {
    s.split(|c: char| !c.is_alphanumeric())
        .filter(|s| !s.is_empty())
        .map(str::to_lowercase)
        .collect()
}
fn vector(words: &[String]) -> BTreeMap<&str, f64> {
    let mut v = BTreeMap::new();
    for word in words {
        *v.entry(word.as_str()).or_insert(0.) += 1.;
    }
    let length = v.values().map(|x| x * x).sum::<f64>().sqrt();
    for x in v.values_mut() {
        *x /= length
    }
    v
}
pub fn run(body: &Value) -> Result<Value, String> {
    let depth = body["depth"]
        .as_u64()
        .filter(|x| (1..=5).contains(x))
        .ok_or("Choose 1 to 5 context tokens.")? as usize;
    let support = body["support"]
        .as_u64()
        .filter(|x| (2..=10).contains(x))
        .ok_or("Choose 2 to 10 examples.")? as usize;
    let history = body["events"]
        .as_array()
        .filter(|v| v.len() <= 160)
        .ok_or("Use at most 160 app visits.")?;
    let events = history
        .iter()
        .map(|v| {
            v.as_str()
                .filter(|s| {
                    !s.is_empty()
                        && s.len() <= 40
                        && s.bytes().all(|b| b.is_ascii_lowercase() || b == b'_')
                })
                .ok_or("Invalid app ID.")
        })
        .collect::<Result<Vec<_>, _>>()?;
    // Score only on covered steps, before revealing the next observation.
    let (mut seen, mut hits, mut base) = (0, 0, 0);
    for i in 1..events.len() {
        let past = &events[..i];
        if let Some((app, _)) = guess(past, past, depth, support) {
            seen += 1;
            hits += i32::from(app == events[i]);
            base += i32::from(guess(past, past, 0, 1).is_some_and(|(a, _)| a == events[i]));
        }
    }
    let next = guess(&events, &events, depth, support)
        .filter(|_| seen >= 5 && hits > base && hits * 2 > seen);
    let text = body["approved"]
        .as_str()
        .filter(|s| s.len() <= 24000)
        .ok_or("Keep approved examples under 24 KB.")?;
    let query = body["query"]
        .as_str()
        .filter(|s| s.len() <= 512)
        .ok_or("Keep the question under 512 bytes.")?;
    let q = tokens(query);
    let v = vector(&q);
    let mut matches = vec![];
    let mut words = vec![];
    for (i, line) in text.lines().enumerate() {
        let row = tokens(line);
        let sim = vector(&row)
            .iter()
            .map(|(w, x)| x * v.get(w).unwrap_or(&0.))
            .sum::<f64>();
        if sim >= 0.25 {
            matches.push((i + 1, sim));
        }
        words.extend(row);
        words.push(String::new());
    }
    matches.sort_by(|a, b| b.1.total_cmp(&a.1));
    matches.truncate(3);
    let word = guess(
        &words.iter().map(String::as_str).collect::<Vec<_>>(),
        &q.iter().map(String::as_str).collect::<Vec<_>>(),
        depth,
        support,
    )
    .filter(|(w, _)| !w.is_empty());
    Ok(json!({"next":next,"seen":seen,"hits":hits,"baseline":base,"sources":matches,"word":word}))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn learns_and_forgets() {
        let mut b = json!({"depth":2,"support":2,"events":(["stock","orders"].repeat(10)),"approved":"Review stock before shipping\nReview stock before booking","query":"review stock"});
        let r = run(&b).unwrap();
        assert_eq!(r["next"][0], "stock");
        assert_eq!(r["word"][0], "before");
        assert_eq!(r["sources"].as_array().unwrap().len(), 2);
        b["query"] = json!("");
        assert!(run(&b).unwrap()["word"].is_null());
        b["events"] = json!([]);
        b["approved"] = json!("");
        let r = run(&b).unwrap();
        assert!(r["next"].is_null() && r["word"].is_null());
        assert_eq!(r["seen"], 0);
        b["depth"] = json!(0);
        assert!(run(&b).is_err());
    }
    #[test]
    fn no_future_or_cross_line_training() {
        let b = json!({"depth":1,"support":2,"events":["a","b","a","b","a"],"approved":"end\nstart end\nstart","query":"end"});
        let r = run(&b).unwrap();
        assert_eq!(r["seen"], 0);
        assert!(r["word"].is_null());
    }
}

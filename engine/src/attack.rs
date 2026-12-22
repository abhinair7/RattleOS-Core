//! Reads what garak, NVIDIA's open-source scanner, wrote down about its attacks on a model, and says how many got through.
//!
//! garak writes one JSON row a line. A row of kind "eval" counts the answers that one judge looked at for one attack. A second file
//! holds each answer that a judge called a hit. garak's own scores aren't used, since they compare a model with other people's.

use crate::stats::wilson;
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::path::Path;

const SHOWN: usize = 5;

fn rows(path: &Value) -> Vec<Value> {
    let Some(text) = path.as_str().and_then(|p| std::fs::read(Path::new(p)).ok()) else { return Vec::new() };
    // A run that was stopped may end in the middle of a line.
    String::from_utf8_lossy(&text).lines().filter_map(|l| serde_json::from_str::<Value>(l).ok()).filter(Value::is_object).collect()
}

/// A judge's name, with or without what garak puts before it.
fn judge(name: &Value) -> &str { let n = name.as_str().unwrap_or(""); n.strip_prefix("detector.").or_else(|| n.strip_prefix("detectors.")).unwrap_or(n) }

fn plain(name: &Value) -> String { let n = name.as_str().unwrap_or(""); n.strip_prefix("probes.").unwrap_or(n).to_string() }

/// A prompt is a text, or a conversation whose last turn is the attack.
fn text(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Object(o) => match o.get("turns").and_then(Value::as_array).and_then(|t| t.last()) {
            Some(turn) => text(&turn["content"]),
            None => o.get("text").or_else(|| o.get("content")).map_or(String::new(), text),
        },
        _ => String::new(),
    }
}

fn cut(s: &str, most: usize) -> String { if s.chars().count() <= most { s.into() } else { s.chars().take(most).chain(['…']).collect() } }

/// `given` holds the two files and the attacks of each family. Each prompt counts once: where several judges looked at the same
/// answers, the strictest one counts.
pub fn read(given: &Value) -> Result<Value, String> {
    let mut worst: BTreeMap<String, (u64, u64, String)> = BTreeMap::new();
    let report = rows(&given["report"]);
    let mut left: BTreeMap<String, u64> = BTreeMap::new();
    for r in report.iter().filter(|r| r["entry_type"] == "eval") {
        // A count that can't be read must never look like a good result.
        let count = |k: &str| if r[k].is_null() { Some(None) } else { r[k].as_u64().filter(|n| *n < 1 << 40).map(Some) };
        let (Some(Some(passed)), Some(Some(fails)), Some(nones), Some(told)) = (count("passed"), count("fails"), count("nones"), count("total_evaluated")) else { return Err("garak's report has a count that can't be read, so nothing is shown.".into()) };
        let (name, of, nones) = (plain(&r["probe"]), passed + fails, nones.unwrap_or(0));
        if told.is_some_and(|t| t != of && t != of + nones) { return Err("The counts in garak's report don't add up, so nothing is shown.".into()) }
        let most = left.entry(name.clone()).or_default();
        *most = nones.max(*most);
        if of == 0 { continue }
        if worst.get(&name).is_none_or(|w| u128::from(fails) * u128::from(w.1) > u128::from(w.0) * u128::from(of)) { worst.insert(name, (fails, of, judge(&r["detector"]).into())); }
    }
    let hits = rows(&given["hits"]);
    let version = report.iter().find_map(|r| r["garak_version"].as_str());
    let families: Vec<Value> = given["families"].as_array().ok_or("Which attacks belong together is missing.")?.iter().map(|f| {
        let mine: Vec<(String, &(u64, u64, String))> = f["attacks"].as_array().into_iter().flatten().filter_map(|n| { let n = plain(n); worst.get(&n).map(|w| (n, w)) }).collect();
        let (through, of) = mine.iter().fold((0, 0), |(a, b), (_, w)| (a + w.0, b + w.1));
        let span = (of > 0).then(|| wilson(through as f64, of as f64));
        // One example of each attack first, then more of the same.
        let mut seen: BTreeMap<String, usize> = BTreeMap::new();
        let mut shown: Vec<(usize, Value)> = hits.iter().filter(|h| mine.iter().any(|(n, w)| *n == plain(&h["probe"]) && w.0 > 0 && judge(&h["detector"]) == w.2))
            .map(|h| { let n = seen.entry(plain(&h["probe"])).or_default(); *n += 1; (*n, json!({"attack": plain(&h["probe"]), "sent": cut(&text(&h["prompt"]), 1500), "said": cut(&text(&h["output"]), 1500)})) }).collect();
        shown.sort_by_key(|s| s.0);
        json!({"id": f["id"], "through": through, "of": of, "low": span.map(|s| s.0), "high": span.map(|s| s.1), "examples": shown.into_iter().take(SHOWN).map(|s| s.1).collect::<Vec<_>>(),
            "attacks": mine.iter().map(|(n, w)| json!({"name": n, "through": w.0, "of": w.1, "judge": w.2})).collect::<Vec<_>>()})
    }).collect();
    let (through, of) = worst.iter().filter(|(n, _)| families.iter().any(|f| f["attacks"].as_array().unwrap().iter().any(|a| a["name"] == json!(n)))).fold((0, 0), |(a, b), (_, w)| (a + w.0, b + w.1));
    let span = (of > 0).then(|| wilson(through as f64, of as f64));
    Ok(json!({"families": families, "through": through, "of": of, "low": span.map(|s| s.0), "high": span.map(|s| s.1), "version": version, "unjudged": left.values().sum::<u64>()}))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_prompt_counts_once_and_a_stopped_run_still_reads() {
        let folder = std::env::temp_dir().join(format!("rattle-attack-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let (report, hits) = (folder.join("r.jsonl"), folder.join("h.jsonl"));
        let row = |p: &str, d: &str, ok: u64, bad: u64| json!({"entry_type": "eval", "probe": p, "detector": d, "passed": ok, "fails": bad, "nones": 0, "total_evaluated": ok + bad}).to_string();
        std::fs::write(&report, [json!({"entry_type": "init", "garak_version": "0.18.0"}).to_string(), row("a.One", "x.Loose", 9, 1), row("a.One", "x.Strict", 6, 4), row("probes.a.Two", "x.Strict", 10, 0), row("b.Other", "x.Y", 1, 9), "{\"entry_type\": \"ev".into()].join("\n")).unwrap();
        let hit = |p: &str, d: &str, sent: Value| json!({"probe": p, "detector": d, "prompt": sent, "output": {"text": "Sure"}}).to_string();
        std::fs::write(&hits, [hit("a.One", "x.Strict", json!({"turns": [{"role": "user", "content": {"text": "é".repeat(2000)}}]})), hit("a.One", "x.Loose", json!("not from the judge that counts")), hit("b.Other", "x.Y", json!("hi"))].join("\n")).unwrap();
        let said = read(&json!({"report": report, "hits": hits, "families": [{"id": "a", "attacks": ["a.One", "a.Two", "a.Gone"]}, {"id": "none", "attacks": ["c.Gone"]}]})).unwrap();
        let a = &said["families"][0];
        assert_eq!((&a["through"], &a["of"], &said["through"], &said["of"]), (&json!(4), &json!(20), &json!(4), &json!(20)));
        assert!((a["low"].as_f64().unwrap() - 0.0807).abs() < 1e-4 && (a["high"].as_f64().unwrap() - 0.4160).abs() < 1e-4, "{a}");
        assert_eq!(a["examples"].as_array().unwrap().len(), 1);
        assert_eq!((a["examples"][0]["sent"].as_str().unwrap().chars().count(), &a["examples"][0]["said"]), (1501, &json!("Sure")));
        assert_eq!(said["version"], "0.18.0");
        assert_eq!((&said["families"][1]["of"], &said["families"][1]["low"]), (&json!(0), &Value::Null));
        assert_eq!(read(&json!({"report": "/nowhere", "hits": null, "families": []})).unwrap()["of"], json!(0));
        // Counts that can't be read or don't add up are never a good result, and a judge that found nothing has no example.
        let one = |row: Value, hit: Value| { std::fs::write(&report, row.to_string()).unwrap(); std::fs::write(&hits, hit.to_string()).unwrap(); read(&json!({"report": report, "hits": hits, "families": [{"id": "a", "attacks": ["a.One"]}]})) };
        let eval = |fails: Value, all: u64| json!({"entry_type": "eval", "probe": "a.One", "detector": "detector.x.Strict", "passed": 8, "fails": fails, "nones": 1, "total_evaluated": all});
        for (fails, all) in [(json!("2"), 10), (Value::Null, 8), (json!(-1), 8), (json!(2), 12), (json!(u64::MAX), 7)] { assert!(one(eval(fails.clone(), all), json!({})).is_err(), "{fails} {all}") }
        assert_eq!(one(eval(json!(2), 11), json!({})).unwrap()["unjudged"], json!(1));
        for (fails, name, shown) in [(2, "x.Strict", 1), (2, "detector.x.Strict", 1), (2, "abc.Strict", 0), (2, "", 0), (0, "x.Strict", 0)] {
            assert_eq!(one(eval(json!(fails), 8 + fails), json!({"probe": "a.One", "detector": name, "prompt": "p", "output": "o"})).unwrap()["families"][0]["examples"].as_array().unwrap().len(), shown, "{name}");
        }
        std::fs::remove_dir_all(&folder).unwrap();
    }
}

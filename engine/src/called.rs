//! What a sentence calls by name. People write "mill two" for Mill 2, "star trackers" for Star tracker, "the oven" for Oven 6 and "Cobalt"
//! for Cobalt Space Labs. A small model that reads "warn me when sun sensors drop to 20" doesn't know that sun sensors are a product here,
//! and says that it can't help. So it is told what they are, in the person's own words. No name from the records goes along.

use crate::words::stem;
use serde_json::{Value, json};
use std::collections::HashMap;

struct Word { at: usize, end: usize, form: String, big: bool }

/// A word that begins more names than this is what the things are, as in "Customer 0015", and calls none of them.
const MANY: usize = 20;
const DIGITS: [&str; 13] = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];

fn split(text: &str) -> Vec<Word> {
    let (mut out, mut from) = (Vec::new(), None);
    for (i, c) in text.char_indices().chain([(text.len(), ' ')]) {
        match (c.is_alphanumeric(), from) {
            (true, None) => from = Some(i),
            (false, Some(at)) => {
                let low = text[at..i].to_lowercase();
                let form = DIGITS.iter().position(|d| *d == low).map_or_else(|| stem(&low), |n| n.to_string());
                out.push(Word { at, end: i, form, big: text[at..i].starts_with(char::is_uppercase) });
                from = None;
            }
            _ => {}
        }
    }
    out
}

/// `names` are pairs of what something is and what it is called. Each find is `{"said", "kind", "names"}`, in the order of the sentence.
pub fn find(text: &str, names: &[(String, String)]) -> Vec<Value> {
    let said = split(text);
    let parts: Vec<Vec<String>> = names.iter().map(|(_, name)| split(name).into_iter().map(|w| w.form).collect()).collect();
    let mut first: HashMap<&str, Vec<usize>> = HashMap::new();
    for (i, p) in parts.iter().enumerate() { if let Some(w) = p.first() { first.entry(w).or_default().push(i) } }
    let (mut out, mut at) = (Vec::new(), 0);
    while at < said.len() {
        // How many words of a name stand here, if they are enough to mean it: all of it, all but its size or number, or the first word of a firm.
        let mut found: Vec<(usize, bool, usize)> = first.get(said[at].form.as_str()).into_iter().flatten().filter_map(|&i| {
            let p = &parts[i];
            let same = p.iter().zip(&said[at..]).take_while(|(a, b)| **a == b.form).count();
            let base = p.iter().take_while(|w| !w.contains(|c: char| c.is_ascii_digit())).count();
            let firm = ["customer", "supplier"].contains(&names[i].0.as_str()) && said[at].big && said[at].form.len() >= 4;
            (same == p.len() || base > 0 && same >= base || firm).then_some((same, same == p.len(), i))
        }).collect();
        let Some(&(most, whole, _)) = found.iter().max() else { at += 1; continue };
        found.retain(|f| (f.0, f.1) == (most, whole));
        if !whole && found.len() > MANY { at += 1; continue }
        let words = &text[said[at].at..said[at + most - 1].end];
        let mut kinds: Vec<&str> = Vec::new();
        for f in &found { if !kinds.contains(&names[f.2].0.as_str()) { kinds.push(&names[f.2].0) } }
        for kind in kinds { out.push(json!({"said": words, "kind": kind, "names": found.iter().filter(|f| names[f.2].0 == kind).map(|f| &names[f.2].1).collect::<Vec<_>>()})) }
        at += most;
    }
    out
}

/// `{"text", "names": [[kind, name], ...]}` gives `{"found"}`.
pub fn run(ask: &Value) -> Result<Value, String> {
    let names: Vec<(String, String)> = ask["names"].as_array().ok_or("Say which names there are.")?.iter().filter_map(|n| Some((n[0].as_str()?.into(), n[1].as_str()?.into()))).collect();
    Ok(json!({"found": find(ask["text"].as_str().ok_or("Say what was said.")?, &names)}))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_are_found_as_people_say_them() {
        let names: Vec<(String, String)> = [("machine", "Mill 1"), ("machine", "Mill 2"), ("machine", "Oven 6"), ("product", "Star tracker"), ("product", "Sun sensor"), ("product", "Battery module"), ("customer", "Cobalt Space Labs"),
            ("customer", "First Light Optics"), ("material", "Titanium screw, M4"), ("material", "Titanium sheet, 2 mm"), ("supplier", "Calder Titanium"), ("material", "Sun sensor")].map(|(k, n)| (k.into(), n.into())).into();
        let of = |text: &str| find(text, &names).iter().map(|f| format!("{}: {} {}", f["said"].as_str().unwrap(), f["kind"].as_str().unwrap(), f["names"].as_array().unwrap().iter().map(|n| n.as_str().unwrap()).collect::<Vec<_>>().join("|"))).collect::<Vec<_>>();
        assert_eq!(of("restart mill two"), ["mill two: machine Mill 2"]);
        assert_eq!(of("The mill is loud"), ["mill: machine Mill 1|Mill 2"]);
        assert_eq!(of("warn me when sun sensors drop to 20"), ["sun sensors: product Sun sensor", "sun sensors: material Sun sensor"]);
        assert_eq!(of("Cobalt wants two star trackers"), ["Cobalt: customer Cobalt Space Labs", "star trackers: product Star tracker"]);
        assert_eq!(of("Buy 500 titanium screws, M4 from Calder"), ["titanium screws, M4: material Titanium screw, M4", "Calder: supplier Calder Titanium"]);
        assert_eq!(of("the oven went down, and battery modules are late"), ["oven: machine Oven 6", "battery modules: product Battery module"]);
        // An everyday word isn't a firm, and half of a name isn't the thing.
        assert_eq!(of("ship the first order to them, the star is broken, titanium is dear"), Vec::<String>::new());
        assert_eq!(of("Größe 12 für Mill 1"), ["Mill 1: machine Mill 1"]);
        let many: Vec<(String, String)> = (0..500).map(|n| ("customer".to_string(), format!("Customer {n:04}x"))).collect();
        assert!(find("Which customers are in there twice?", &many).is_empty(), "a word that all share is no name");
        assert_eq!(find("Call Customer 0007x", &many).len(), 1);
    }
}

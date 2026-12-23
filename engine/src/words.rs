//! Ranks passages by their words, the way a person in a shop asks for them. The same rules as `apps/search.py`, which the
//! Documents window uses: stems instead of forms, words of the same meaning, neighbours that stay together, and part numbers
//! that never stand in for each other (SP-070 isn't SP-007).

use std::collections::{HashMap, HashSet};

const STOP: &str = "a an the and or for on of in at with from this that there those about after before by to do does did is was are were be been can could may must should would how when where what which why who i we you me my our it its them they us please find show tell get have has had if into per as much many often long under any these their your then than up out off so just still now here got need want like also really";
/// Only for questions. The index and the counts stay literal.
const RELATED: [&str; 20] = [
    "late delay overdue", "penalty deduction deduct", "ship shipment delivery deliver", "price cost", "contract agreement", "warranty guarantee", "cancel terminate termination",
    "batch lot", "jig fixture", "inspect inspection check", "calibrate calibration", "reject rejection", "tight tighten torque", "vibrate vibration shake", "glue adhesive epoxy",
    "temperature temp hot", "wood wooden timber", "drawing print blueprint", "quality qa", "gauge gage indicator",
];
const STANDARDS: [&str; 8] = ["ams", "iso", "astm", "din", "sae", "ansi", "en", "jis"];

pub(crate) fn stem(word: &str) -> String {
    let n = word.chars().count();
    let cut = |word: &str, k: usize| word[..word.len() - k].to_string();
    if n > 4 && (word.ends_with("ies") || word.ends_with("ied")) { return cut(word, 3) + "y" }
    if ["ches", "shes", "xes", "sses"].iter().any(|e| word.ends_with(e)) { return cut(word, 2) }
    let mut word = word.to_string();
    if n > 3 && word.ends_with('s') && !["ss", "us", "is"].iter().any(|e| word.ends_with(e)) { word.pop(); }
    let n = word.chars().count();
    if n > 5 && word.ends_with("ing") || n > 4 && word.ends_with("ed") && !word.ends_with("eed") {
        word = cut(&word, if word.ends_with("ing") { 3 } else { 2 });
        let end: Vec<char> = word.chars().rev().take(2).collect();
        if end.len() == 2 && end[0] == end[1] && "bdgmnprt".contains(end[0]) { word.pop(); }
    }
    if word.chars().count() > 3 && word.ends_with('e') { word.pop(); }
    word
}

/// The words of a text that carry meaning, as stems. A number with a point stays one word, and so does a part number.
pub fn terms(text: &str) -> Vec<String> {
    let c: Vec<char> = text.chars().flat_map(|c| match c {
        '\u{2010}'..='\u{2014}' | '−' => vec!['-'],
        '’' => vec!['\''],
        'ﬁ' => vec!['f', 'i'],
        'ﬂ' => vec!['f', 'l'],
        '²' => vec!['2'],
        '³' => vec!['3'],
        c => c.to_lowercase().collect(),
    }).collect();
    let stop: HashSet<&str> = STOP.split(' ').collect();
    let word = |i: usize| c.get(i).is_some_and(|c| c.is_alphanumeric());
    let digit = |i: usize| c.get(i).is_some_and(char::is_ascii_digit);
    let (mut out, mut i): (Vec<String>, usize) = (Vec::new(), 0);
    while i < c.len() {
        if !word(i) { i += 1; continue }
        // Letters and digits, with ".5" and "-page" as part of it.
        let mut token = String::new();
        loop {
            while word(i) { token.push(c[i]); i += 1 }
            if c.get(i) == Some(&'.') && digit(i + 1) { token.push('.'); i += 1; while digit(i) { token.push(c[i]); i += 1 } }
            if c.get(i) != Some(&'-') { break }
            if word(i + 1) { token.push('-'); i += 1; continue }
            // A word that was broken at the end of a line.
            let mut next = i + 1;
            while c.get(next).is_some_and(|c| c.is_whitespace()) { next += 1 }
            if next > i + 1 && c[i + 1..next].contains(&'\n') && c.get(next).is_some_and(|c| c.is_ascii_lowercase()) && c[i - 1].is_ascii_lowercase() { i = next; continue }
            break
        }
        // "driver's" is a driver, and "can't" is a can.
        if c.get(i) == Some(&'\'') {
            let rest: String = c[i + 1..].iter().take_while(|c| c.is_alphabetic()).collect();
            if ["s", "re", "ve", "ll", "d", "m", "t"].contains(&rest.as_str()) { i += 1 + rest.chars().count() }
        }
        if STANDARDS.contains(&token.as_str()) && c.get(i).is_some_and(|c| c.is_whitespace()) && digit(i + 1) { // "ISO 2768" is one name.
            i += 1;
            while word(i) { token.push(c[i]); i += 1 }
        }
        if token.chars().any(|c| c.is_ascii_digit()) { out.push(token.replace('-', "").replace('.', "decimal")) } else {
            for part in token.split('-') {
                if stop.contains(part) { continue }
                let part = stem(part);
                if !part.is_empty() && !stop.contains(part.as_str()) { out.push(part) }
            }
        }
    }
    out
}

fn code(term: &str) -> bool {
    term.chars().any(|c| c.is_ascii_digit()) && !term.replace("decimal", "").chars().all(|c| c.is_ascii_digit())
}

/// Lists of the same few words are poor answers, whatever they match.
fn quality(words: &[&str]) -> f64 {
    if words.len() < 6 { return 1.0 }
    let mut count: HashMap<&str, usize> = HashMap::new();
    for w in words { *count.entry(w).or_default() += 1 }
    let peak = count.values().copied().max().unwrap_or(1) as f64;
    let pairs: HashSet<(&str, &str)> = words.windows(2).map(|w| (w[0], w[1])).collect();
    ((2.0 + words.len() as f64 * 0.12) / peak).min(1.4 * pairs.len() as f64 / (words.len() - 1) as f64).min(1.0)
}

/// What a question looks for.
pub struct Asked { terms: Vec<String>, codes: HashSet<String>, prefixes: HashSet<String>, related: HashMap<String, Vec<String>> }

impl Asked {
    pub fn new(question: &str) -> Asked {
        let mut seen = HashSet::new();
        let terms: Vec<String> = terms(&question.chars().take(8192).collect::<String>()).into_iter().filter(|t| seen.insert(t.clone())).take(48).collect();
        let codes: HashSet<String> = terms.iter().filter(|t| code(t)).cloned().collect();
        let prefixes = codes.iter().map(|t| t.chars().take_while(char::is_ascii_alphabetic).collect::<String>()).filter(|p| !p.is_empty()).collect();
        let mut related = HashMap::new();
        for group in RELATED {
            let family = self::terms(group);
            for t in terms.iter().filter(|t| family.contains(t)) { related.insert(t.clone(), family.iter().filter(|f| *f != t).cloned().collect()); }
        }
        Asked { terms, codes, prefixes, related }
    }
    /// For the index, which only says what comes into question. It can't rank, since its counts would include documents that aren't open to the asker.
    pub fn query(&self) -> Option<String> {
        let mut all: Vec<&String> = self.terms.iter().chain(self.related.values().flatten()).collect();
        all.sort_unstable();
        all.dedup();
        (!all.is_empty()).then(|| all.iter().map(|t| format!("\"{t}\"")).collect::<Vec<_>>().join(" OR "))
    }

    /// The best first. Each has its number, the words of its title and the words of its text.
    pub fn rank(&self, found: &[(i64, String, String)]) -> Vec<i64> {
        struct Held<'a> { id: i64, title: HashSet<&'a str>, body: String, hits: Vec<&'a str>, weak: usize, codes: usize, quality: f64 }
        let mut count: HashMap<&str, usize> = HashMap::new();
        let mut held = Vec::new();
        for (id, title, text) in found {
            let (title, words): (HashSet<&str>, Vec<&str>) = (title.split(' ').collect(), text.split(' ').collect());
            let all: HashSet<&str> = title.iter().chain(&words).copied().collect();
            let hits: Vec<&str> = self.terms.iter().map(String::as_str).filter(|t| all.contains(t)).collect();
            let codes = hits.iter().filter(|t| self.codes.contains(**t)).count();
            if codes == 0 && all.iter().any(|w| self.prefixes.iter().any(|p| w.strip_prefix(p.as_str()).is_some_and(|r| r.starts_with(|c: char| c.is_ascii_digit())))) { continue }
            let weak = self.related.iter().filter(|(t, family)| !all.contains(t.as_str()) && family.iter().any(|f| all.contains(f.as_str()))).count();
            if hits.is_empty() && weak == 0 { continue }
            for h in &hits { *count.entry(h).or_default() += 1 }
            held.push(Held { id: *id, title, body: format!(" {text} "), hits, weak, codes, quality: quality(&words) });
        }
        let weight: HashMap<&str, f64> = count.iter().map(|(t, n)| (*t, 1.0 + ((1 + held.len()) as f64 / (1 + n) as f64).ln())).collect();
        let pairs: Vec<String> = self.terms.windows(2).map(|w| format!(" {} {} ", w[0], w[1])).collect();
        // More than everything else together, so that a passage with the right part number always comes first.
        let bonus = 1.4 * weight.values().sum::<f64>() + 0.6 * pairs.len() as f64 + 1.0;
        let mut out: Vec<(f64, i64)> = held.iter().map(|h| {
            let score = h.hits.iter().map(|t| weight[t] * if h.title.contains(t) { 1.4 } else { 1.0 }).sum::<f64>() + 0.6 * pairs.iter().filter(|p| h.body.contains(*p)).count() as f64 + (0.6 * h.weak as f64).min(0.8);
            (bonus * h.codes as f64 + score * h.quality, h.id)
        }).collect();
        out.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
        out.into_iter().map(|(_, id)| id).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn words_become_what_they_mean() {
        assert_eq!(terms("The driver’s batches were tightened to 0.012 mm, see SP-007 and ISO 2768"), ["driver", "batch", "tighten", "0decimal012", "mm", "see", "sp007", "iso2768"]);
        assert_eq!(terms("a calibra-\n tion check"), ["calibration", "check"]);
        assert!(terms("  – ’ . ").is_empty());
    }

    #[test]
    fn a_part_number_never_stands_in_for_another() {
        let rows = [(1, "bolt sp070 torqu bolt sp070".into()), (2, "general torqu note".into()), (3, "sp007 torqu".into())].map(|(i, t): (i64, String)| (i, String::new(), t));
        assert_eq!(Asked::new("What torque for SP-007?").rank(&rows), [3, 2]);
        assert_eq!(Asked::new("How tight?").rank(&rows), [1, 2, 3]); // As good as each other, so in order.
        assert!(Asked::new("what is it").query().is_none());
    }
}

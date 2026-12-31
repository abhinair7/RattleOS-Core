//! The one referee. Everything in Rattle OS that compares two things asks here: models, settings, forecasts, search and trained models.
//!
//! 1. Every contender answers the same questions, and none of them had a part in choosing a contender.
//! 2. The comparison is made question by question. Hard questions are hard for both, so they don't blur the difference.
//! 3. Questions that come from one place, such as one document, are right or wrong together, so they count as one piece of evidence.
//! 4. With several contenders at once, one of them looks good by luck. Holm's correction takes that away.
//! 5. A contender only counts as better if chance explains the difference in fewer than 5 of 100 cases. Otherwise what is in use stays.
//!
//! What a mistake costs is said by a person. A right answer counts 1, "I don't know" 0 and a wrong one minus its cost. Someone who says
//! how sure they are is also scored by surprise (log loss): being sure and wrong costs most.

use crate::stats::{Units, enough, fisher, flips, holm, visible, wilson, within95};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

pub const LEVEL: f64 = 0.05;

/// What one question is scored in. More is always better.
#[derive(Clone, Copy, PartialEq)]
pub enum Kind {
    Right,  // 1 or 0.
    Points, // Whole numbers.
    Amount, // Anything else, such as how far off a forecast was, with a minus.
}

pub struct Outcome {
    pub gap: f64,
    pub low: f64, // The range that holds the true gap 19 times of 20, for this comparison alone.
    pub high: f64,
    pub p: f64, // Corrected for the other contenders.
    pub says: &'static str,
    pub sees: f64, // The smallest gap that so many questions would show, in 4 of 5 tries.
    pub needed: Option<u64>, // How many questions would show this gap, if it is real.
}

/// The variance of the difference on one question.
fn spread(gaps: &[f64]) -> f64 {
    let n = gaps.len() as f64;
    let mean = gaps.iter().sum::<f64>() / n;
    gaps.iter().map(|g| (g - mean).powi(2)).sum::<f64>() / (n - 1.0).max(1.0)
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

/// Everyone against `base`, on the same questions in the same order. `units` says which of them stand next to each other and belong together.
pub fn compare(base: &[f64], others: &[Vec<f64>], units: &Units, kind: Kind) -> Vec<Outcome> {
    let alone = units.independent();
    let mut out: Vec<Outcome> = others.iter().map(|other| {
        assert!(other.len() == base.len() && !base.is_empty(), "everyone answers the same questions");
        let gaps: Vec<f64> = other.iter().zip(base).map(|(a, b)| a - b).collect();
        let said = units.mean(&gaps);
        let (mut gap, mut low, mut high, mut p) = (said.mean, said.low, said.high, said.p);
        if kind != Kind::Amount {
            let mut at = 0;
            p = flips(&units.sizes.iter().map(|s| { let sum: f64 = gaps[at..at + s].iter().sum(); at += s; sum.round() as i64 }).collect::<Vec<_>>());
        }
        if kind == Kind::Right && alone {
            let (won, lost) = (gaps.iter().filter(|g| **g > 0.0).count(), gaps.iter().filter(|g| **g < 0.0).count());
            let both = other.iter().zip(base).filter(|(a, b)| **a > 0.5 && **b > 0.5).count();
            (gap, low, high) = difference(both, won, lost, gaps.len() - both - won - lost);
        }
        // Questions that go together add less, which shows in the wider interval.
        let vary = if !alone && said.high.is_finite() { ((said.high - said.low) / 2.0 / within95(units.sizes.len() as f64 - 1.0)).powi(2) * gaps.len() as f64 } else { spread(&gaps) };
        Outcome { gap, low, high, p, says: "", sees: visible(vary, gaps.len() as f64), needed: (gap != 0.0).then(|| enough(vary, gap).ceil().min(1e9) as u64) }
    }).collect();
    let sure = holm(&out.iter().map(|o| o.p).collect::<Vec<_>>());
    for (o, p) in out.iter_mut().zip(sure) {
        o.p = p;
        o.says = if p < LEVEL && o.gap > 0.0 { "better" } else if p < LEVEL && o.gap < 0.0 { "worse" } else { "unclear" };
        if o.says != "unclear" { o.needed = None }
    }
    out
}

/// Which of several contenders to use: the one with the most, among those that are better than `base` by more than chance. None keeps the base.
pub fn best(all: &[Outcome]) -> Option<usize> {
    (0..all.len()).filter(|&i| all[i].says == "better").max_by(|&a, &b| all[a].gap.total_cmp(&all[b].gap))
}

/// Shares of different things, each against all the others: (good, all, good among the others, all others).
pub fn apart(shares: &[(usize, usize, usize, usize)]) -> Vec<(f64, &'static str)> {
    let p: Vec<f64> = shares.iter().map(|&(a, n, b, m)| if n == 0 || m == 0 { 1.0 } else { fisher(a, n - a, b, m - b) }).collect();
    holm(&p).into_iter().zip(shares).map(|(p, &(a, n, b, m))| (p, if p >= LEVEL { "unclear" } else if a * m < b * n { "worse" } else { "better" })).collect()
}

/// How surprised someone is who gave the truth this chance. Nobody is ever quite sure, so it stays finite.
pub fn surprise(chance: f64) -> f64 { -chance.clamp(1e-6, 1.0).ln() }

/// From which chance on an answer is worth giving, if a wrong one costs so much more than a right one brings. Below it, a person decides.
pub fn worth(cost: f64) -> f64 { cost / (1.0 + cost) }

/// What an answer says when it can't be known. Someone who says so claims nothing, and neither does an answer that never came. But "there
/// is no record of a payment, and the balance is 900" is a claim: whatever goes with the words has to be about what isn't known.
pub const SILENT: &str = "The documents don't say.";
pub fn silent(text: &str) -> bool {
    const ABOUT: [&str; 28] = ["please ", "you ", "ask ", "check ", "contact ", "if ", "try ", "i ", "i'm ", "sorry", "let ", "would ", "could ", "they ", "the documents ", "the passages ", "the records ", "these ", "those ", "none ", "nothing ", "neither ", "this isn't ", "that isn't ", "it isn't ", "it doesn't ", "without ", "for that "];
    let text = text.to_lowercase().replace(['‘', '’'], "'").split_whitespace().collect::<Vec<_>>().join(" ");
    let unknown = |s: &str| ["documents don't", "documents do not", "not in the documents", "passages don't", "passages do not", "records don't", "records do not", "don't know", "do not know", "can't tell", "cannot tell", "can't say", "cannot say", "can't be known", "cannot be known", "no record of", "no information"].iter().find_map(|w| s.find(w).map(|i| (i, i + w.len())));
    let figure = |s: &str| s.contains(|c: char| c.is_ascii_digit());
    let mut said = false;
    let mut parts = text;
    for w in [". ", "! ", "? ", ": ", " but ", " so ", " however", " although ", " though ", " while ", " yet "] { parts = parts.replace(w, ";") }
    for s in parts.split(';').map(|s| s.trim_matches([' ', ','])).filter(|s| s.contains(char::is_alphanumeric)) {
        if let Some((from, end)) = unknown(s) {
            said = true;
            // "It is 900 and I don't know when": what stands beside the words is an answer after all.
            if s[..from].rfind(" and ").is_some_and(|i| figure(&s[..i])) || [" and the ", " and it "].iter().filter_map(|w| s[end..].find(w)).min().is_some_and(|i| figure(&s[end + i..])) { return false }
        } else if figure(s) || !ABOUT.iter().any(|w| s.starts_with(w)) { return false }
    }
    said
}

struct Answer { right: bool, silent: bool, sure: Option<f64>, kind: String }

/// `given` holds "questions" [{"id", "from"?, "seen"?}], "contenders" [{"name", "answers": [{"right", "texts"? of what was said, "sure"?, "kind"?}]}], and
/// "cost": what a wrong answer costs, as one number or one for each kind of mistake. The first contender is the one in use.
pub fn judge(given: &Value) -> Result<Value, String> {
    let questions = given["questions"].as_array().filter(|q| !q.is_empty()).ok_or("There are no questions.")?;
    let ids: BTreeSet<String> = questions.iter().map(|q| q["id"].to_string()).collect();
    if ids.len() != questions.len() || questions.iter().any(|q| q["id"].is_null()) { return Err("Each question needs a name of its own.".into()) }
    if questions.iter().any(|q| q["seen"] == json!(true)) { return Err("Some of these questions were used to choose a contender. Test on others.".into()) }
    let price = |kind: &str| -> Result<f64, String> {
        let v = match &given["cost"] { Value::Null => 0.0, Value::Object(o) => o.get(kind).or(o.get("")).and_then(Value::as_f64).ok_or(format!("Say what the mistake {kind:?} costs."))?, v => v.as_f64().ok_or("A cost has to be a number.")? };
        if v.is_finite() && (0.0..=1e9).contains(&v) { Ok(v) } else { Err("A cost can't be below zero.".into()) }
    };
    // Questions from one place stand next to each other, those from nowhere stand alone.
    let mut homes: BTreeMap<(bool, String), Vec<usize>> = BTreeMap::new();
    for (i, q) in questions.iter().enumerate() { homes.entry(if q["from"].is_null() { (false, format!("{i:09}")) } else { (true, q["from"].to_string()) }).or_default().push(i) }
    let order: Vec<usize> = homes.values().flatten().copied().collect();
    let units = Units { sizes: homes.values().map(Vec::len).collect() };

    let (mut names, mut points, mut told) = (Vec::new(), Vec::new(), Vec::new());
    let mut whole = true;
    for c in given["contenders"].as_array().ok_or("There are no contenders.")? {
        let name = c["name"].as_str().ok_or("A contender has no name.")?;
        if names.contains(&name) { return Err(format!("{name} is there twice.")) }
        let answers: Vec<Answer> = c["answers"].as_array().ok_or("A contender has no answers.")?.iter().map(|a| {
            let right = a["right"].as_bool().ok_or(format!("{name} has an answer that nobody marked."))?;
            let sure = a["sure"].as_f64();
            if sure.is_some_and(|s| !(0.0..=1.0).contains(&s)) { return Err("A chance lies between 0 and 1.".to_string()) }
            Ok(Answer { right, silent: !right && a["texts"].as_array().is_some_and(|all| !all.is_empty() && all.iter().filter_map(Value::as_str).all(|t| t.is_empty() || silent(t))), sure, kind: a["kind"].as_str().unwrap_or("").into() })
        }).collect::<Result<_, String>>()?;
        if answers.len() != questions.len() { return Err(format!("{name} answered {} of {} questions. Everyone has to answer the same ones.", answers.len(), questions.len())) }
        let mine: Vec<f64> = answers.iter().map(|a| if a.right { Ok(1.0) } else if a.silent { Ok(0.0) } else { price(&a.kind).map(|p| -p) }).collect::<Result<_, _>>()?;
        whole &= mine.iter().all(|p| p.fract() == 0.0 && p.abs() < 1e4);
        let laid: Vec<f64> = order.iter().map(|&i| mine[i]).collect();
        let good: Vec<f64> = order.iter().map(|&i| f64::from(answers[i].right)).collect();
        let (share, low, high) = units.share(&good);
        let chances: Vec<f64> = answers.iter().filter_map(|a| a.sure.map(|s| surprise(if a.right { s } else { 1.0 - s }))).collect();
        // An answer is only given if it is surer than its cost asks for. That line comes from the cost, not from these answers.
        let hand = (chances.len() == answers.len()).then(|| -> Result<Value, String> {
            let lines = answers.iter().map(|a| price(&a.kind).map(worth)).collect::<Result<Vec<_>, _>>()?;
            let kept: Vec<&Answer> = answers.iter().zip(&lines).filter(|(a, line)| !a.silent && a.sure >= Some(**line)).map(|(a, _)| a).collect();
            let ok = kept.iter().filter(|a| a.right).count();
            let (low, high) = if kept.is_empty() { (0.0, 1.0) } else { wilson(ok as f64, kept.len() as f64) };
            let from = |pick: fn(f64, f64) -> f64| lines.iter().copied().reduce(pick);
            Ok(json!({"from": from(f64::min), "to": from(f64::max), "given": kept.len(), "right": ok, "low": low, "high": high, "person": answers.len() - kept.len()}))
        }).transpose()?;
        told.push(json!({"name": name, "right": answers.iter().filter(|a| a.right).count(), "silent": answers.iter().filter(|a| a.silent).count(), "wrong": answers.iter().filter(|a| !a.right && !a.silent).count(), "of": answers.len(), "share": share, "low": low, "high": high,
            "points": mine.iter().sum::<f64>(), "surprise": (chances.len() == answers.len()).then(|| chances.iter().sum::<f64>() / chances.len() as f64), "hand": hand}));
        names.push(name);
        points.push(laid);
    }
    if names.is_empty() { return Err("There are no contenders.".into()) }
    let free = given["cost"].is_null() || given["cost"].as_f64() == Some(0.0);
    let kind = if free { Kind::Right } else if whole { Kind::Points } else { Kind::Amount };
    let all = compare(&points[0], &points[1..], &units, kind);
    let pick = best(&all).map_or(0, |i| i + 1);
    let mut said = Vec::new();
    for (i, o) in all.iter().enumerate() {
        let gaps = |want: fn(f64) -> bool| order.iter().enumerate().filter(|(at, _)| want(points[i + 1][*at] - points[0][*at])).map(|(_, &q)| questions[q]["id"].clone()).collect::<Vec<_>>();
        said.push(json!({"name": names[i + 1], "against": names[0], "gap": o.gap, "low": o.low, "high": o.high, "p": o.p, "won": gaps(|g| g > 0.0), "lost": gaps(|g| g < 0.0), "says": o.says, "sees": o.sees, "needed": o.needed}));
    }
    Ok(json!({"contenders": told, "against": said, "use": names[pick], "questions": questions.len(), "evidence": units.sizes.len()}))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::stats::mcnemar;

    struct Dice(u64);
    impl Dice {
        fn next(&mut self) -> f64 { self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15); let mut z = self.0; z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9); z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb); ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64 }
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
    fn small_gaps_need_many_questions() {
        let few = |a: usize, b: usize, n: usize| { let g: Vec<f64> = (0..n).map(|i| if i < a { 1.0 } else if i < a + b { -1.0 } else { 0.0 }).collect(); enough(spread(&g), (a as f64 - b as f64) / n as f64) };
        assert!(few(4, 2, 40) > 400.0 && few(10, 0, 20) < 20.0);
    }

    #[test]
    fn a_plain_comparison_is_mcnemars_test() {
        let base: Vec<f64> = (0..40).map(|i| f64::from(i >= 14)).collect();
        let other: Vec<f64> = (0..40).map(|i| f64::from(i < 14 || i >= 17)).collect();
        let o = &compare(&base, &[other], &Units::alone(40), Kind::Right)[0];
        assert_eq!((o.says, o.needed), ("better", None));
        assert!((o.p - mcnemar(14, 3)).abs() < 1e-12 && o.low > 0.0);
        assert_eq!(best(&[]), None);
    }

    #[test]
    fn luck_wins_at_most_five_times_in_a_hundred() {
        // Eight contenders that are all as good as the one in use, on questions that go together in fives.
        let (mut dice, mut wrong, mut naive) = (Dice(3), 0, 0);
        let (homes, each) = (24, 5);
        for _ in 0..1000 {
            let mut roll = || -> Vec<f64> { (0..homes).flat_map(|_| [f64::from(dice.next() < 0.6); 5]).collect() };
            let base = roll();
            let others: Vec<Vec<f64>> = (0..8).map(|_| roll()).collect();
            wrong += usize::from(compare(&base, &others, &Units { sizes: vec![each; homes] }, Kind::Points).iter().any(|o| o.says != "unclear"));
            naive += usize::from(others.iter().any(|o| compare(&base, std::slice::from_ref(o), &Units::alone(homes * each), Kind::Right)[0].says != "unclear"));
        }
        assert!(wrong <= 60 && naive > 800, "{wrong} and {naive} of 1,000");
    }

    #[test]
    fn a_real_difference_is_found_and_planned() {
        let (mut dice, mut found, mut most) = (Dice(5), 0, 0);
        for _ in 0..300 {
            let base: Vec<f64> = (0..200).map(|_| f64::from(dice.next() < 0.6)).collect();
            let other: Vec<f64> = (0..200).map(|_| f64::from(dice.next() < 0.76)).collect();
            let o = &compare(&base, &[other], &Units::alone(200), Kind::Right)[0];
            found += usize::from(o.says == "better");
            most += usize::from(o.low <= 0.16 && 0.16 <= o.high);
        }
        assert!(found > 230 && most >= 276, "{found} and {most} of 300"); // The plan says 4 of 5 or more, the interval 19 of 20.
    }

    #[test]
    fn surprise_and_what_an_answer_is_worth() {
        assert!((surprise(0.9) - 0.105_360_5).abs() < 1e-6 && (surprise(0.01) - 4.605_170_2).abs() < 1e-6 && surprise(0.0).is_finite() && surprise(1.0) == 0.0);
        for cost in [1.0, 3.0, 9.0] { let gain = |p: f64| p - (1.0 - p) * cost; assert!(gain(worth(cost) + 0.01) > 0.0 && gain(worth(cost) - 0.01) < 0.0) }
        assert!(silent("I don’t  know.") && silent("The documents do not say.") && !silent("9 Nm"));
        assert!(silent("There is no record of invoice 1042. Please check the number.") && silent("The records don't say. They only describe the pump.") && silent("For invoice 1042, the documents don't say, so please ask the supplier.") && silent("Sorry, I can't tell. If you add the drawing, I can look again!"));
        for claim in ["There is no record of payment. The balance is $900.", "The documents don't say, but it is 9 Nm.", "The balance is $900, but I do not know the due date.", "It is 9 Nm and I don't know why", "I don't know the price: 12.50", "The records don't say. Kestrel is the supplier.", "", "Kestrel"] { assert!(!silent(claim), "{claim}") }
    }

    #[test]
    fn suppliers_are_told_apart_only_beyond_chance() {
        let said = apart(&[(5, 20, 107, 137), (40, 52, 72, 105), (0, 0, 112, 157), (31, 32, 81, 125)]);
        assert_eq!(said.iter().map(|s| s.1).collect::<Vec<_>>(), ["worse", "unclear", "unclear", "better"]);
        assert_eq!(apart(&[(3, 4, 0, 0)])[0], (1.0, "unclear"));
    }

    fn asked(cost: Value, a: &[(bool, &str, f64)], b: &[(bool, &str, f64)]) -> Result<Value, String> {
        let say = |all: &[(bool, &str, f64)]| all.iter().map(|(r, t, s)| json!({"right": r, "texts": [t], "sure": s, "kind": "late"})).collect::<Vec<_>>();
        judge(&json!({"cost": cost, "questions": (0..a.len()).map(|i| json!({"id": i})).collect::<Vec<_>>(), "contenders": [{"name": "now", "answers": say(a)}, {"name": "new", "answers": say(b)}]}))
    }

    #[test]
    fn what_a_mistake_costs_can_turn_the_result() {
        // The new one is right more often, and wrong where the other says that it doesn't know.
        let (now, new): (Vec<_>, Vec<_>) = (0..60).map(|i| if i < 30 { ((true, "", 0.9), (true, "", 0.9)) } else if i < 45 { ((false, "I don't know", 0.5), (true, "", 0.9)) } else { ((false, "I don't know", 0.5), (false, "9 Nm", 0.9)) }).unzip();
        let says = |cost: Value| asked(cost, &now, &new).unwrap();
        assert_eq!((says(json!(0))["use"].as_str(), says(json!(9))["use"].as_str(), says(json!({"late": 9.5}))["use"].as_str()), (Some("new"), Some("now"), Some("now")));
        let cheap = says(json!(1));
        assert_eq!((cheap["against"][0]["says"].as_str(), cheap["contenders"][0]["silent"].as_u64(), cheap["contenders"][1]["wrong"].as_u64()), (Some("unclear"), Some(30), Some(15)));
        assert_eq!(cheap["contenders"][1]["hand"], json!({"from": 0.5, "to": 0.5, "given": 60, "right": 45, "low": wilson(45.0, 60.0).0, "high": wilson(45.0, 60.0).1, "person": 0}));
        assert_eq!(says(json!(19))["contenders"][1]["hand"]["person"], 60); // 90% sure isn't enough when a mistake costs 19 times as much.
        assert!(asked(json!({"early": 1}), &now, &new).unwrap_err().contains("late"));
        // Each kind of mistake has a line of its own, whatever comes first.
        let one = |kind: &str| json!({"right": false, "sure": 0.6, "kind": kind});
        let said = judge(&json!({"cost": {"low": 1, "high": 9}, "questions": [{"id": 0}, {"id": 1}], "contenders": [{"name": "a", "answers": [one("low"), one("high")]}, {"name": "b", "answers": [one("high"), one("low")]}]})).unwrap();
        for c in said["contenders"].as_array().unwrap() { assert_eq!((c["hand"]["from"].as_f64(), c["hand"]["to"].as_f64(), c["hand"]["given"].as_u64(), c["hand"]["person"].as_u64()), (Some(0.5), Some(0.9), Some(1), Some(1))) }
    }

    #[test]
    fn unfair_tests_are_refused() {
        let q = |more: Value| { let mut q = json!([{"id": 1}, {"id": 2}]); if !more.is_null() { q[0] = more } q };
        let run = |questions: Value, answers: usize| judge(&json!({"questions": questions, "contenders": [{"name": "a", "answers": vec![json!({"right": true}); 2]}, {"name": "b", "answers": vec![json!({"right": true}); answers]}]}));
        assert_eq!(run(q(Value::Null), 2).unwrap()["use"], "a");
        for (questions, answers, says) in [(q(json!({"id": 1, "seen": true})), 2, "used to choose"), (q(json!({"id": 2})), 2, "name of its own"), (q(Value::Null), 1, "same ones"), (json!([]), 2, "no questions")] { assert!(run(questions, answers).unwrap_err().contains(says), "{says}") }
        let twice = judge(&json!({"questions": [{"id": 1}], "contenders": [{"name": "a", "answers": [{"right": true}]}, {"name": "a", "answers": [{"right": true}]}]}));
        assert!(twice.is_err() && judge(&json!({"questions": [{"id": 1}], "contenders": [{"name": "a", "answers": [{"right": null}]}]})).is_err());
    }
}

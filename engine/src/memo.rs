//! Decisions that come back to be checked.
//!
//! On the day of a decision, `expect` says where a figure will likely be if nothing changes. The range comes from the figure's own past:
//! how much it moved between every two stretches of the same length. It is kept with the decision, so nobody can move it afterwards.
//! Stretches overlap, so there is less evidence than their number suggests, and the range is taken wider than the plain count would.
//! It says nothing before the past is 12 times as long as the stretch. On made-up histories, from pure noise to a slow drift, it then
//! held between 84 and 94 of 100 times (see the test), and it is called "9 of 10".
//!
//! `judge` looks at what came: inside what was expected, more than the figure usually moves, and more than others of its kind moved.
//! Over many decisions it says whether the person was too sure, and how much wider the ranges should have been. None of this shows that
//! a decision was the cause. That needs a comparison that somebody planned.

use serde_json::{Value, json};

const LEVEL: f64 = 0.9;
const WIDER: f64 = 1.5; // The tails are cut this much further out, since neighbouring stretches share weeks.
const PAST: usize = 12; // How many times the stretch the past has to be long.
const LEAST: usize = 24; // Weeks.

type Week = Option<(f64, f64)>; // What was counted and out of how many. None where nothing was recorded.

/// The figure over some weeks: a share or an average if `ratio`, otherwise the amount for each week.
fn over(weeks: &[Week], ratio: bool) -> Option<f64> {
    let known: Vec<(f64, f64)> = weeks.iter().copied().collect::<Option<_>>()?;
    let (top, of) = known.iter().fold((0.0, 0.0), |a, w| (a.0 + w.0, a.1 + w.1));
    if !ratio { Some(top / weeks.len() as f64) } else if of > 0.0 { Some(top / of) } else { None }
}

/// How far the figure can go from here in as many weeks: (down, up), and from how many stretches that comes.
fn usual(weeks: &[Week], span: usize, ratio: bool) -> Option<(f64, f64, usize)> {
    if weeks.len() < (PAST * span).max(LEAST) { return None }
    let mut moved: Vec<f64> = (span..=weeks.len() - span).filter_map(|i| Some(over(&weeks[i..i + span], ratio)? - over(&weeks[i - span..i], ratio)?)).collect();
    let n = moved.len();
    if n < 18 { return None } // Too many weeks without anything to count.
    moved.sort_by(f64::total_cmp);
    let cut = (((n + 1) as f64 * (1.0 - LEVEL) / 2.0 / WIDER) as usize).max(1);
    Some((moved[cut - 1], moved[n - cut], n))
}

fn weeks_of(given: &Value) -> Result<Vec<Week>, String> {
    given["weeks"].as_array().ok_or("The weeks are missing.")?.iter().map(|w| {
        if w.is_null() { return Ok(None) }
        let pair = (w[0].as_f64(), w[1].as_f64());
        match pair { (Some(a), Some(b)) if a.is_finite() && b.is_finite() && b >= 0.0 => Ok(Some((a, b))), _ => Err(format!("A week can't be read: {w}")) }
    }).collect()
}

fn expect(given: &Value) -> Result<Value, String> {
    let (weeks, ratio) = (weeks_of(given)?, given["ratio"] == true);
    let span = given["span"].as_u64().filter(|n| (1..=104).contains(n)).ok_or("A decision is checked after 1 to 104 weeks.")? as usize;
    if weeks.len() > 2000 { return Err("That is more than 2,000 weeks.".into()) }
    let now = if weeks.len() >= span { over(&weeks[weeks.len() - span..], ratio) } else { None };
    let most = given["most"].as_f64().unwrap_or(f64::INFINITY);
    let place = |from: f64, by: f64| (from + by).clamp(0.0, most);
    // The same rule, on the past: made from what was known then, and held against what came.
    let (mut tried, mut held) = (0, 0);
    for until in span..weeks.len().saturating_sub(span) + 1 {
        let (Some(from), Some(came)) = (over(&weeks[until - span..until], ratio), over(&weeks[until..until + span], ratio)) else { continue };
        let Some((down, up, _)) = usual(&weeks[..until], span, ratio) else { continue };
        tried += 1;
        held += usize::from(came >= place(from, down) - 1e-9 && came <= place(from, up) + 1e-9);
    }
    let range = now.and_then(|now| usual(&weeks, span, ratio).map(|(down, up, n)| (place(now, down), place(now, up), n)));
    Ok(json!({"now": now, "low": range.map(|r| r.0), "high": range.map(|r| r.1), "stretches": range.map_or(0, |r| r.2), "need": (PAST * span).max(LEAST), "have": weeks.len(), "tried": tried, "held": held}))
}

/// The chance of exactly 0, 1, 2 … being right, when each has its own chance.
fn right(chances: &[f64]) -> Vec<f64> {
    let mut p = vec![1.0];
    for &c in chances {
        p.push(0.0);
        for i in (0..p.len()).rev() { p[i] = p[i] * (1.0 - c) + if i > 0 { p[i - 1] * c } else { 0.0 } }
    }
    p
}

/// Ranges that a person was "80 of 100" sure of should hold 8 times of 10.
fn sureness(all: &[Value]) -> Result<Value, String> {
    let (mut chances, mut hits, mut far) = (Vec::new(), 0, Vec::new());
    for d in all {
        let sure = d["sure"].as_f64().filter(|s| (1.0..100.0).contains(s)).ok_or("How sure somebody was goes from 1 to 99.")? / 100.0;
        let came = d["came"].as_f64().ok_or("What came is missing.")?;
        let (low, high) = (d["low"].as_f64(), d["high"].as_f64());
        chances.push(sure);
        hits += usize::from(low.is_none_or(|l| came >= l) && high.is_none_or(|h| came <= h));
        if let (Some(l), Some(h)) = (low, high) && h > l { far.push((((came - (l + h) / 2.0).abs()) / ((h - l) / 2.0), sure)) }
    }
    let p = right(&chances);
    let (fewer, more) = (p[..=hits].iter().sum::<f64>(), p[hits..].iter().sum::<f64>());
    // The smallest factor with which as many ranges would have held as the person said.
    far.sort_by(|a, b| a.0.total_cmp(&b.0));
    let wanted = far.iter().map(|f| f.1).sum::<f64>();
    let factor = far.iter().enumerate().find(|(i, _)| (i + 1) as f64 >= wanted - 1e-9).map(|(_, f)| f.0);
    let says = if fewer < 0.05 { "too sure" } else if more < 0.05 { "too careful" } else { "unclear" };
    Ok(json!({"of": all.len(), "held": hits, "said": chances.iter().sum::<f64>(), "says": says, "chance": if fewer < more { fewer } else { more }, "factor": factor}))
}

fn judge(given: &Value) -> Result<Value, String> {
    let moved = given["moved"].as_f64();
    let others: Vec<f64> = given["others"].as_array().map_or(vec![], |v| v.iter().filter_map(Value::as_f64).collect());
    // How many others of its kind went at least as far the same way.
    let as_far = moved.map(|m| others.iter().filter(|o| if m < 0.0 { **o <= m } else { **o >= m }).count());
    Ok(json!({"others": others.len(), "as_far": as_far, "sureness": sureness(given["checked"].as_array().map_or(&[], Vec::as_slice))?}))
}

pub fn run(given: &Value) -> Result<Value, String> {
    match given["do"].as_str() { Some("expect") => expect(given), Some("judge") => judge(given), _ => Err("Say what to do: expect or judge.".into()) }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Dice(u64);
    impl Dice {
        fn next(&mut self) -> f64 { self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15); let mut z = self.0; z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9); z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB); ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64 }
        fn bell(&mut self) -> f64 { (-2.0 * (1.0 - self.next()).ln()).sqrt() * (std::f64::consts::TAU * self.next()).cos() }
    }

    fn history(kind: usize, n: usize, dice: &mut Dice) -> Vec<Week> {
        let (mut drift, mut echo, turn) = (0.0, 0.0, dice.next() * std::f64::consts::TAU);
        (0..n).map(|t| {
            let z = dice.bell();
            Some((50.0 + match kind {
                0 => z,                                                                    // Pure noise.
                1 => { drift += z * 0.3; drift }                                           // A slow drift.
                2 => { echo = 0.7 * echo + z; echo }                                       // One week resembles the last.
                3 => { drift += z * 0.15; drift + dice.bell() }                            // Drift and noise.
                4 => z.exp(),                                                              // Rare large weeks.
                _ => 3.0 * (std::f64::consts::TAU * t as f64 / 52.0 + turn).sin() + z,     // Seasons.
            }, 1.0))
        }).collect()
    }

    #[test]
    fn the_usual_range_holds_about_nine_times_of_ten() {
        let mut dice = Dice(11);
        for span in [1, 2, 4, 8] {
            for kind in 0..6 {
                let (mut held, tries, n) = (0, 700, (PAST * span).max(LEAST));
                for _ in 0..tries {
                    let all = history(kind, n + span, &mut dice);
                    let (from, came) = (over(&all[n - span..n], false).unwrap(), over(&all[n..], false).unwrap());
                    let (down, up, _) = usual(&all[..n], span, false).unwrap();
                    held += usize::from(came >= from + down && came <= from + up);
                }
                let share = held as f64 / tries as f64;
                assert!((0.83..0.97).contains(&share), "{span} weeks, kind {kind}: {share}");
            }
        }
    }

    #[test]
    fn says_nothing_without_enough_past() {
        let weeks: Vec<Value> = (0..47).map(|n| json!([n % 5, 10])).collect();
        let said = expect(&json!({"weeks": weeks, "span": 4, "ratio": true, "most": 1})).unwrap();
        assert_eq!((said["low"].clone(), said["need"].as_u64(), said["have"].as_u64()), (Value::Null, Some(48), Some(47)));
        assert!(said["now"].as_f64().unwrap() > 0.0);
        let mut empty = vec![Value::Null; 60];
        empty.extend(weeks[..4].to_vec());
        assert!(expect(&json!({"weeks": empty, "span": 4, "ratio": true})).unwrap()["low"].is_null());
        for wrong in [json!({"weeks": [[1, 1]], "span": 0}), json!({"weeks": [["a", 1]], "span": 1}), json!({"span": 1}), json!({"weeks": [[1, -1]], "span": 1})] {
            assert!(expect(&wrong).is_err(), "{wrong}");
        }
    }

    #[test]
    fn a_share_stays_a_share_and_an_empty_week_isn_t_zero() {
        let weeks: Vec<Value> = (0..60).map(|n| json!([if n % 7 == 0 { 8 } else { 10 }, 10])).collect();
        let said = expect(&json!({"weeks": weeks, "span": 2, "ratio": true, "most": 1})).unwrap();
        assert!(said["high"].as_f64().unwrap() <= 1.0 && said["low"].as_f64().unwrap() >= 0.0);
        assert!(said["held"].as_u64().unwrap() * 10 >= said["tried"].as_u64().unwrap() * 8);
        assert_eq!(over(&[Some((3.0, 4.0)), Some((0.0, 0.0))], true), Some(0.75));
        assert_eq!(over(&[Some((0.0, 0.0))], true), None);
        assert_eq!(over(&[Some((6.0, 0.0)), Some((2.0, 0.0))], false), Some(4.0));
        assert_eq!(over(&[Some((6.0, 0.0)), None], false), None);
    }

    #[test]
    fn being_too_sure_shows() {
        let one = |sure: i64, low: Value, high: Value, came: f64| json!({"sure": sure, "low": low, "high": high, "came": came});
        assert!((right(&[0.8; 10])[8] - 0.301989888).abs() < 1e-9 && (right(&[0.5, 0.9, 0.2]).iter().sum::<f64>() - 1.0).abs() < 1e-12);
        // Ten ranges at 90 of 100, and five of them missed by as much again as they were wide to each side.
        let all: Vec<Value> = (0..10).map(|n| one(90, json!(-1), json!(1), if n < 5 { 0.5 } else { 2.0 })).collect();
        let said = judge(&json!({"checked": all, "moved": -3.0, "others": [-4.0, 1.0, 2.0]})).unwrap();
        assert_eq!((said["sureness"]["says"].as_str(), said["sureness"]["held"].as_u64(), said["sureness"]["factor"].as_f64()), (Some("too sure"), Some(5), Some(2.0)));
        assert_eq!((said["as_far"].as_u64(), said["others"].as_u64()), (Some(1), Some(3)));
        let few = judge(&json!({"checked": [one(80, json!(1), Value::Null, 0.0)]})).unwrap();
        assert_eq!((few["sureness"]["says"].as_str(), few["sureness"]["held"].as_u64(), few["as_far"].is_null()), (Some("unclear"), Some(0), true));
        let safe: Vec<Value> = (0..12).map(|_| one(50, json!(0), json!(9), 5.0)).collect();
        assert_eq!(judge(&json!({"checked": safe})).unwrap()["sureness"]["says"], "too careful");
        assert!(judge(&json!({"checked": [one(100, json!(0), json!(1), 0.0)]})).is_err());
        assert_eq!(judge(&json!({})).unwrap()["sureness"]["of"], 0);
    }
}

//! Quality: whether a measured size has really moved or only wobbles, what a process can hold, and where faults come from.
//!
//! Charts. A sample more than three standard errors from the middle is a signal, as Shewhart drew it. So is a small shift that
//! lasts, which such a chart misses for weeks: a running sum (CUSUM, Page) of how far each sample is from the middle, less half a
//! standard error, that reaches five. The middle is never known, only estimated, and limits from a few samples raise far more false
//! alarms than books promise. So each sample is held against all those before it, with the t distribution for how little they say
//! (the self-starting CUSUM of Hawkins, 1987). A steady process then moves by mistake about once in 460 samples, whatever its true
//! middle is. A test below draws that number, and how soon a real shift is found. The sum says that something moved, and not well since
//! when. That is the sample at which the readings part best into two levels, the likeliest one (Hinkley, 1970).
//!
//! What a process can hold (Cp, Cpk) is only said while it is steady: a process that moves holds nothing for long.
//!
//! Causes. Pieces of one run are bad together, so a run counts as one piece of evidence. Faults of a machine, a shift or a batch are
//! held against those of the others that did the same step, by mixing the runs of each step (a permutation test), with Holm's
//! correction over everything that was looked at.

use crate::fair::LEVEL;
use crate::stats::{Luck, beyond, holm, normal, wilson};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

const LEAST: usize = 10; // With fewer there is no chart at all.
const SLACK: f64 = 0.5;
const REACH: f64 = 5.0;
const MIXES: usize = 4999;
const FRESH: usize = 5; // A single sample far off needs a person while it is among the last ones. After that, what followed was fine.

fn num(v: &Value) -> Option<f64> { v.as_f64().filter(|x| x.is_finite()) }
fn list<'a>(v: &'a Value, k: &str) -> &'a [Value] { v[k].as_array().map_or(&[], Vec::as_slice) }
fn sum(v: impl Iterator<Item = f64>) -> f64 { v.fold(0.0, |a, b| a + b) }
fn mean(v: &[f64]) -> f64 { sum(v.iter().copied()) / v.len() as f64 }

/// How far single pieces are apart when nothing changes. From within the samples, or from one piece to the next if each is one piece.
fn spread(groups: &[Vec<f64>]) -> f64 {
    let (mut squares, mut free) = (0.0, 0.0);
    for g in groups { let m = mean(g); squares += sum(g.iter().map(|x| (x - m).powi(2))); free += g.len() as f64 - 1.0 }
    if free > 0.0 { return (squares / free).sqrt() }
    let steps: Vec<f64> = groups.windows(2).map(|w| (w[1][0] - w[0][0]).abs()).collect();
    if steps.is_empty() { 0.0 } else { mean(&steps) / (2.0 / std::f64::consts::PI.sqrt()) }
}

struct Limits { middle: f64, spread: f64 }
impl Limits {
    fn of(groups: &[Vec<f64>]) -> Limits {
        let all = sum(groups.iter().map(|g| g.len() as f64));
        Limits { middle: sum(groups.iter().flatten().copied()) / all, spread: spread(groups) }
    }
    fn away(&self, g: &[f64]) -> f64 { (mean(g) - self.middle) / (self.spread / (g.len() as f64).sqrt()) }
}

/// The sample at which it is clear that the process has moved.
fn watch(groups: &[Vec<f64>]) -> Option<usize> {
    let single = groups.iter().all(|g| g.len() == 1);
    let (mut up, mut down) = (0.0f64, 0.0f64);
    // Pieces so far, their mean, and the squares that say how far they are apart: within samples, or around the mean if each is one piece.
    let (mut pieces, mut middle, mut squares, mut free) = (0.0, 0.0, 0.0, 0.0);
    for (at, g) in groups.iter().enumerate() {
        let (n, m) = (g.len() as f64, mean(g));
        if free >= 2.0 && squares > 0.0 {
            let t = (m - middle) / (squares / free * (1.0 / pieces + 1.0 / n)).sqrt();
            let z = normal(beyond(t, free) / 2.0).abs().min(3.0).copysign(t); // One sample alone, however far off, is no move.
            (up, down) = ((up + z - SLACK).max(0.0), (down - z - SLACK).max(0.0));
            if at >= LEAST && up.max(down) >= REACH { return Some(at) }
        }
        if single { squares += (m - middle).powi(2) * pieces / (pieces + 1.0); free = pieces } else { squares += sum(g.iter().map(|x| (x - m).powi(2))); free += n - 1.0 }
        middle += (m - middle) * n / (pieces + n);
        pieces += n;
    }
    None
}

/// The sample since which the process likely is where it is now. A single one far off counts as three standard errors, as above.
fn since(groups: &[Vec<f64>]) -> usize {
    let limits = Limits::of(groups);
    let near: Vec<(f64, f64)> = groups.iter().map(|g| { let (n, far) = (g.len() as f64, 3.0 * limits.spread / (g.len() as f64).sqrt()); (n, mean(g).clamp(limits.middle - far, limits.middle + far)) }).collect();
    let (pieces, total) = near.iter().fold((0.0, 0.0), |a, (n, m)| (a.0 + n, a.1 + n * m));
    let (mut count, mut held, mut best) = (0.0, 0.0, (f64::NEG_INFINITY, 0));
    for (at, (n, m)) in near.iter().enumerate() {
        if at > 0 {
            let apart = held / count - (total - held) / (pieces - count);
            let gain = count * (pieces - count) * apart * apart;
            if gain > best.0 { best = (gain, at) }
        }
        (count, held) = (count + n, held + n * m);
    }
    best.1
}

/// Cp and Cpk, with the range that holds Cpk 19 times of 20 (Bissell, 1990).
fn holds(middle: f64, spread: f64, n: f64, low: Option<f64>, high: Option<f64>) -> Value {
    if spread <= 0.0 || (low.is_none() && high.is_none()) { return Value::Null }
    let side = |x: Option<f64>, sign: f64| x.map(|x| sign * (x - middle) / (3.0 * spread));
    let cpk = [side(high, 1.0), side(low, -1.0)].into_iter().flatten().fold(f64::INFINITY, f64::min);
    let half = 1.959_964 * (1.0 / (9.0 * n) + cpk * cpk / (2.0 * (n - 1.0).max(1.0))).sqrt();
    json!({ "cp": low.zip(high).map(|(l, h)| (h - l) / (6.0 * spread)), "cpk": cpk, "low": cpk - half, "high": cpk + half, "pieces": n })
}

fn chart(g: &Value) -> Value {
    let groups: Vec<Vec<f64>> = list(g, "samples").iter().map(|s| s.as_array().map_or(vec![], |v| v.iter().filter_map(num).collect())).filter(|v: &Vec<f64>| !v.is_empty()).collect();
    let (low, high) = (num(&g["low"]), num(&g["high"]));
    let all: Vec<f64> = groups.iter().flatten().copied().collect();
    let outside = all.iter().filter(|x| low.is_some_and(|l| **x < l) || high.is_some_and(|h| **x > h)).count();
    let mut out = json!({ "id": g["id"], "samples": groups.len(), "pieces": all.len(), "outside": outside, "state": "few", "more": LEAST.saturating_sub(groups.len()) });
    if groups.len() < LEAST { return out }
    // The limits come from everything before the move.
    let moved = watch(&groups).map(|at| { let from = since(&groups); (at.max(from), from) });
    let first = &groups[..moved.map_or(groups.len(), |m| m.1.max(LEAST))];
    let mut limits = Limits::of(first);
    if limits.spread <= 0.0 { out["state"] = json!("flat"); return out }
    // A sample far off would widen its own limits, so it is left out of them once.
    let calm: Vec<Vec<f64>> = first.iter().filter(|g| limits.away(g).abs() <= 3.0).cloned().collect();
    if calm.len() >= LEAST { limits = Limits::of(&calm) }
    let far: Vec<usize> = (0..groups.len()).filter(|n| limits.away(&groups[*n]).abs() > 3.0).collect();
    let fresh = far.last().filter(|n| **n + FRESH >= groups.len());
    let each = groups.iter().map(|g| { let half = 3.0 * limits.spread / (g.len() as f64).sqrt(); json!({ "mean": mean(g), "low": limits.middle - half, "high": limits.middle + half, "out": limits.away(g).abs() > 3.0 }) }).collect::<Vec<_>>();
    out["state"] = json!(if moved.is_some() { "moved" } else if fresh.is_some() { "out" } else { "steady" });
    out["far"] = json!(far);
    out["middle"] = json!(limits.middle);
    out["spread"] = json!(limits.spread);
    out["points"] = json!(each);
    if let Some((at, from)) = moved {
        let since: Vec<f64> = groups[from..].iter().flatten().copied().collect();
        out["signal"] = json!({ "at": at, "from": from, "by": mean(&since) - limits.middle, "now": mean(&since) });
        // Where it is now, said as a warning and not as what it can hold.
        out["now"] = holds(mean(&since), limits.spread, since.len() as f64, low, high);
    } else {
        out["holds"] = holds(mean(&all), spread(&groups), all.len() as f64, low, high);
    }
    out
}

struct Run { step: i64, bad: f64, pieces: f64, marks: Vec<(String, String)> }

type Mark = (String, String);
struct Found { mark: Mark, more: f64, p: f64, bad: f64, pieces: f64, other: (f64, f64), runs: usize }

/// How each machine, shift and batch did against the others in the same steps. With `apart`, only runs that are alike in that mark too are compared.
fn against(runs: &[Run], apart: Option<&Mark>) -> Vec<Found> {
    let mut levels: BTreeSet<Mark> = BTreeSet::new();
    for r in runs { levels.extend(r.marks.iter().cloned()) }
    let mut steps: BTreeMap<(i64, bool), Vec<usize>> = BTreeMap::new();
    for (n, r) in runs.iter().enumerate() { steps.entry((r.step, apart.is_some_and(|a| r.marks.contains(a)))).or_default().push(n) }
    // Faults that a run would have if all runs of its step were alike.
    let mut over = vec![0.0; runs.len()];
    for of in steps.values() {
        let share = sum(of.iter().map(|&n| runs[n].bad)) / sum(of.iter().map(|&n| runs[n].pieces)).max(1.0);
        for &n in of { over[n] = runs[n].bad - share * runs[n].pieces }
    }
    let mut found: Vec<Found> = vec![];
    for mark in levels {
        let has: Vec<bool> = runs.iter().map(|r| r.marks.contains(&mark)).collect();
        // Only steps that some runs did with it and some without say anything.
        let mixed: Vec<&Vec<usize>> = steps.values().filter(|of| of.iter().any(|&n| has[n]) && of.iter().any(|&n| !has[n])).collect();
        let (with, without): (Vec<usize>, Vec<usize>) = mixed.iter().flat_map(|of| of.iter().copied()).partition(|&n| has[n]);
        if with.len() < 3 || without.len() < 3 { continue }
        let seen = sum(with.iter().map(|&n| over[n]));
        let mut luck = Luck(11);
        let mut as_far = 1;
        for _ in 0..MIXES {
            let mut total = 0.0;
            for of in &mixed {
                let mut rest: Vec<f64> = of.iter().map(|&n| over[n]).collect();
                for k in 0..of.iter().filter(|&&n| has[n]).count() { let at = k + (luck.next() * (rest.len() - k) as f64) as usize; rest.swap(k, at); total += rest[k] }
            }
            as_far += usize::from(total >= seen - 1e-9);
        }
        let of = |v: &[usize]| (sum(v.iter().map(|&n| runs[n].bad)), sum(v.iter().map(|&n| runs[n].pieces)));
        let (bad, pieces) = of(&with);
        found.push(Found { mark, more: seen, p: as_far as f64 / (MIXES + 1) as f64, bad, pieces, other: of(&without), runs: with.len() });
    }
    found
}

/// Which machine, shift or batch has more faults than the others that did the same steps. A shift that only worked more often on the bad
/// machine isn't a cause, so what is found after the first one has to show beside it as well.
fn causes(runs: &[Run]) -> Vec<Value> {
    let found = against(runs, None);
    let mut sure = holm(&found.iter().map(|f| f.p).collect::<Vec<_>>());
    if sure.iter().filter(|p| **p < LEVEL).count() > 1 {
        let top = (0..found.len()).min_by(|a, b| sure[*a].total_cmp(&sure[*b]).then(found[*b].more.total_cmp(&found[*a].more))).unwrap_or(0);
        let beside = against(runs, Some(&found[top].mark));
        let still = holm(&beside.iter().map(|f| f.p).collect::<Vec<_>>());
        for n in (0..found.len()).filter(|n| *n != top) {
            sure[n] = sure[n].max(beside.iter().position(|b| b.mark == found[n].mark).map_or(1.0, |at| still[at]));
        }
    }
    let mut out: Vec<(f64, Value)> = found.into_iter().zip(sure).map(|(f, p)| (p, json!({ "what": f.mark.0, "which": f.mark.1, "bad": f.bad, "pieces": f.pieces, "runs": f.runs, "other_bad": f.other.0, "other_pieces": f.other.1, "more": f.more, "p": p, "sure": p < LEVEL && f.more > 0.0 }))).collect();
    out.sort_by(|a, b| a.0.total_cmp(&b.0));
    out.into_iter().map(|o| o.1).collect()
}

/// The share of pieces that come through every step right the first time.
fn through(shares: &[f64]) -> f64 { shares.iter().product() }

pub fn run(given: &Value) -> Result<Value, String> {
    let mut steps: BTreeMap<i64, Vec<(i64, f64, f64)>> = BTreeMap::new(); // By product: step, right the first time, all.
    for s in list(given, "steps") { steps.entry(s["product"].as_i64().unwrap_or(0)).or_default().push((s["step"].as_i64().unwrap_or(0), num(&s["right"]).unwrap_or(0.0), num(&s["all"]).unwrap_or(0.0))) }
    let yields: Vec<Value> = steps.into_iter().map(|(product, of)| {
        let known: Vec<f64> = of.iter().filter(|s| s.2 > 0.0).map(|s| s.1 / s.2).collect();
        json!({ "product": product, "rolled": (known.len() == of.len() && !known.is_empty()).then(|| through(&known)),
            "steps": of.iter().map(|s| { let (low, high) = if s.2 > 0.0 { wilson(s.1, s.2) } else { (0.0, 1.0) }; json!({ "step": s.0, "right": s.1, "all": s.2, "low": low, "high": high }) }).collect::<Vec<_>>() })
    }).collect();
    let kinds: Vec<Value> = list(given, "faults").iter().map(|f| {
        let runs: Vec<Run> = list(f, "runs").iter().map(|r| Run { step: r["step"].as_i64().unwrap_or(0), bad: num(&r["bad"]).unwrap_or(0.0), pieces: num(&r["pieces"]).unwrap_or(0.0),
            marks: r["marks"].as_object().map_or(vec![], |m| m.iter().filter_map(|(k, v)| Some((k.clone(), v.as_str()?.to_string()))).collect()) }).filter(|r| r.pieces > 0.0).collect();
        json!({ "kind": f["kind"], "causes": causes(&runs) })
    }).collect();
    Ok(json!({ "gauges": list(given, "gauges").iter().map(chart).collect::<Vec<_>>(), "yields": yields, "faults": kinds }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(a: f64, b: f64, by: f64) { assert!((a - b).abs() < by, "{a} {b}") }
    fn bell(luck: &mut Luck) -> f64 { (-2.0 * (1.0 - luck.next()).ln()).sqrt() * (std::f64::consts::TAU * luck.next()).cos() }

    #[test]
    fn the_numbers_of_the_handbook_come_out() {
        // NIST/SEMATECH e-Handbook, 6.3.2.2: ten batches of a flow rate, limits 45.8159 and 55.8041.
        let flow: Vec<Vec<f64>> = [49.6, 47.6, 49.9, 51.3, 47.8, 51.2, 52.6, 52.4, 53.6, 52.1].iter().map(|x| vec![*x]).collect();
        let l = Limits::of(&flow);
        close(l.middle, 50.81, 1e-9);
        close(l.middle + 3.0 * l.spread, 55.8041, 2e-3);
        close(l.middle - 3.0 * l.spread, 45.8159, 2e-3);
        // 6.1.6: limits 8 and 20, middle 16, spread 2.
        let h = holds(16.0, 2.0, 50.0, Some(8.0), Some(20.0));
        close(h["cp"].as_f64().unwrap(), 1.0, 1e-9);
        close(h["cpk"].as_f64().unwrap(), 0.6667, 1e-4);
        assert!(h["low"].as_f64().unwrap() < 0.6667 && h["high"].as_f64().unwrap() > 0.6667);
        close(through(&[0.95, 0.84, 0.88]), 0.70, 0.005);
    }

    #[test]
    fn a_steady_process_is_left_alone_and_a_shift_is_found() {
        // Nobody tells it the middle or the spread, which are other ones each time.
        let mut luck = Luck(5);
        let mut wait = |pieces: usize, before: usize, shift: f64| {
            let (rounds, mut all, mut kept) = (600, 0.0, 0.0);
            for _ in 0..rounds {
                let (middle, spread) = (40.0 * luck.next(), 0.1 + luck.next());
                let g: Vec<Vec<f64>> = (0..before + 1500).map(|n| (0..pieces).map(|_| middle + spread * (if n >= before { shift / (pieces as f64).sqrt() } else { 0.0 } + bell(&mut luck))).collect()).collect();
                let at = watch(&g).map_or(g.len(), |at| at + 1);
                if at > before { all += (at - before) as f64; kept += 1.0 }
            }
            all / kept
        };
        let (still, alone) = (wait(3, 0, 0.0), wait(1, 0, 0.0));
        // Cut off at 1500, a wait of 465 on average shows as 450.
        assert!((400.0..510.0).contains(&still) && (400.0..510.0).contains(&alone), "{still} {alone}");
        let (one, two) = (wait(3, 60, 1.0), wait(3, 60, 2.0));
        assert!((9.0..16.0).contains(&one) && two < 5.0, "{one} {two}");
    }

    #[test]
    fn the_day_of_a_move_is_right_or_nearly() {
        let mut luck = Luck(5);
        let mut off: Vec<usize> = (0..400).map(|_| {
            // Three pieces a sample, and a shift of one and a half times how far pieces are apart, at sample 30 of 50.
            let g: Vec<Vec<f64>> = (0..50).map(|n| (0..3).map(|_| normal(luck.next()) + if n >= 30 { 1.5 } else { 0.0 }).collect()).collect();
            since(&g).abs_diff(30)
        }).collect();
        off.sort_unstable();
        assert!(off[200] == 0 && off[360] <= 1 && off[395] <= 4, "{} {} {}", off[200], off[360], off[395]);
    }

    #[test]
    fn the_chart_says_since_when_and_by_how_much() {
        let off = |n: usize| if n == 27 { 0.006 } else { (if n >= 40 { 0.004 } else { 0.0 }) + if n % 2 == 0 { 0.0008 } else { -0.0008 } };
        let samples: Vec<Vec<f64>> = (0..60).map(|n| [-0.004, -0.002, 0.0, 0.002, 0.004].iter().map(|x| 40.0 + x + off(n)).collect()).collect();
        // One sample of these forty is far off. The twelve after it are fine, so nothing has moved.
        let said = chart(&json!({ "id": 1, "low": 39.98, "high": 40.02, "samples": samples[..40] }));
        assert_eq!((&said["state"], &said["far"]), (&json!("steady"), &json!([27])));
        assert_eq!(chart(&json!({ "id": 1, "samples": samples[..29] }))["state"], "out");
        close(said["holds"]["cp"].as_f64().unwrap(), 0.04 / (6.0 * 0.003_162_278), 1e-3);
        let said = chart(&json!({ "id": 1, "low": 39.98, "high": 40.02, "samples": samples }));
        assert_eq!(said["state"], "moved");
        assert!(said["holds"].is_null() && said["signal"]["from"] == 40 && said["signal"]["at"].as_u64().unwrap() <= 43, "{}", said["signal"]);
        close(said["signal"]["by"].as_f64().unwrap(), 0.004, 5e-5);
        assert_eq!(chart(&json!({ "id": 1, "samples": [[1.0], [1.1]] }))["more"], 8);
        assert_eq!(chart(&json!({ "id": 1, "samples": vec![vec![1.0]; 30] }))["state"], "flat");
    }

    fn runs(luck: &mut Luck, worse: f64) -> Vec<Run> {
        (0..160).map(|n| {
            let (step, machine) = (n as i64 % 4, if luck.next() < 0.5 { "Mill 1" } else { "Mill 2" });
            // Bad pieces come in clumps: most runs have none.
            let bad = if luck.next() < 0.15 + if machine == "Mill 2" { worse } else { 0.0 } { 1.0 + (luck.next() * 6.0).floor() } else { 0.0 };
            Run { step, bad, pieces: 20.0, marks: vec![("machine".into(), machine.into()), ("shift".into(), ["Early", "Late"][(luck.next() * 2.0) as usize].into())] }
        }).collect()
    }

    #[test]
    fn a_cause_is_named_when_there_is_one_and_rarely_when_not() {
        let mut luck = Luck(21);
        let found = causes(&runs(&mut luck, 0.35));
        assert!(found[0]["sure"] == true && found[0]["which"] == "Mill 2", "{found:?}");
        let wrong = (0..60).filter(|_| causes(&runs(&mut luck, 0.0)).iter().any(|c| c["sure"] == true)).count();
        assert!(wrong <= 7, "{wrong} of 60"); // 1 of 20 is the promise, which is 3 here, give or take.
    }

    #[test]
    fn a_shift_that_only_worked_more_on_the_bad_machine_is_no_cause() {
        let mut luck = Luck(5);
        let mut made = |late_adds: f64| -> Vec<Run> {
            (0..240).map(|n| {
                let late = luck.next() < 0.5;
                let bad_mill = luck.next() < if late { 0.8 } else { 0.2 };
                let share = 0.02 + if bad_mill { 0.2 } else { 0.0 } + if late { late_adds } else { 0.0 };
                let bad = (0..6).filter(|_| luck.next() < share).count() as f64;
                Run { step: n % 2, bad, pieces: 6.0, marks: vec![("machine".into(), if bad_mill { "Mill 2" } else { "Mill 1" }.into()), ("shift".into(), if late { "Late" } else { "Early" }.into())] }
            }).collect()
        };
        let sure = |runs: &[Run]| causes(runs).iter().filter(|c| c["sure"] == true).map(|c| c["which"].as_str().unwrap().to_string()).collect::<Vec<_>>();
        let wrong = (0..30).filter(|_| sure(&made(0.0)).contains(&"Late".to_string())).count();
        assert!(wrong <= 4, "{wrong} of 30");
        // When both do harm, both are named.
        let both = (0..10).filter(|_| { let s = sure(&made(0.25)); s.contains(&"Late".to_string()) && s.contains(&"Mill 2".to_string()) }).count();
        assert!(both >= 8, "{both} of 10");
    }

    #[test]
    fn a_product_without_records_for_a_step_gets_no_total() {
        let said = run(&json!({ "steps": [{ "product": 1, "step": 1, "right": 95, "all": 100 }, { "product": 1, "step": 2, "right": 0, "all": 0 }, { "product": 2, "step": 3, "right": 9, "all": 10 }] })).unwrap();
        assert!(said["yields"][0]["rolled"].is_null());
        assert_eq!(said["yields"][1]["rolled"], 0.9);
    }
}

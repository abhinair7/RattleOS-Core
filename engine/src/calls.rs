//! What the calls to models took and cost: the figures behind the window "AI cost and speed". The rows come from the table that
//! launcher/meter.py keeps, which holds no word of what was said.
//!
//! A time is given with the range that the calls support, and nothing is called slower, or forecast, before there is enough to go by.

use crate::base::{Base, days};
use crate::sqlite::Cell;
use crate::stats::{Luck, holm, ln_gamma, normal};
use crate::supply::date;
use serde_json::{Value, json};
use std::collections::BTreeMap;

const TABLE: &str = "AI calls";
const NOW: i64 = 7; // Days that count as now when speed is compared, against the 28 before them.

#[derive(Clone, Default)]
struct Call {
    day: i64, asker: String, model: String, place: String, result: String, run: String,
    total: f64, waited: f64, load: f64, first: Option<f64>, read: Option<f64>, cached: f64, wrote: Option<f64>, cost: Option<f64>,
}

impl Call {
    fn ended(&self) -> bool { self.result == "Done" || self.result == "Cut short" }
}

fn calls(base: &Base) -> Result<Vec<Call>, String> {
    let rows = base.db.all(&format!("SELECT \"Day\", \"Asked by\", \"Model\", \"Where\", \"Result\", \"Run\", \"Seconds\", \"Waited\", \"Loading\", \"First word\", \"Tokens read\", \"From cache\", \"Tokens written\", \"Cost\" FROM \"{TABLE}\""), &[])?;
    Ok(rows.into_iter().filter_map(|r| {
        let text = |i: usize| match &r[i] { Cell::Text(t) => t.clone(), _ => String::new() };
        let number = |i: usize| match &r[i] { Cell::Int(n) => Some(*n as f64), Cell::Real(n) => Some(*n), _ => None };
        Some(Call { day: days(&text(0))?, asker: text(1), model: text(2), place: text(3), result: text(4), run: text(5), total: number(6)?, waited: number(7).unwrap_or(0.0), load: number(8).unwrap_or(0.0),
            first: number(9), read: number(10), cached: number(11).unwrap_or(0.0), wrote: number(12), cost: number(13) })
    }).collect())
}

fn middle(mut v: Vec<f64>) -> Option<f64> {
    v.sort_by(f64::total_cmp);
    let n = v.len();
    (n > 0).then(|| if n % 2 == 1 { v[n / 2] } else { (v[n / 2 - 1] + v[n / 2]) / 2.0 })
}

/// The time that this share of the calls stays within: [one that really happened, the ends of its range]. The range holds the true value
/// in at least 95 of 100 cases, whatever the shape of the times, because it only counts how many calls can fall below it by luck (the
/// binomial distribution). With too few calls an end stays open.
fn within(times: &[f64], share: f64) -> Value {
    let mut v = times.to_vec();
    v.sort_by(f64::total_cmp);
    let n = v.len();
    if n == 0 { return Value::Null }
    let (mut below, mut low, mut high) = (0.0, None, None);
    for k in 0..n { // `below` becomes the chance that at most k calls stay under the true value.
        let (a, b) = (k as f64, (n - k) as f64);
        below += (ln_gamma(n as f64 + 1.0) - ln_gamma(a + 1.0) - ln_gamma(b + 1.0) + a * share.ln() + b * (1.0 - share).ln()).exp();
        if below <= 0.025 { low = Some(v[k]) }
        if below >= 0.975 && high.is_none() { high = Some(v[k]) }
    }
    json!([v[((share * n as f64).ceil() as usize).clamp(1, n) - 1], low, high])
}

/// What a call of a given size takes, learned from others: seconds = a + b * tokens read anew + c * tokens written, with none of them
/// below 0. A long call may be off by more than a short one, so each counts by its own length (weighted least squares).
fn pace(from: &[&Call]) -> Option<[f64; 3]> {
    let rows: Vec<([f64; 3], f64)> = from.iter().filter_map(|c| Some(([1.0, (c.read? - c.cached).max(0.0), c.wrote?], c.total))).filter(|r| r.1 > 0.0).collect();
    if rows.len() < 20 { return None }
    let mut weights: Vec<f64> = rows.iter().map(|r| 1.0 / (r.1 * r.1)).collect();
    let mut best = None;
    for _ in 0..4 {
        let mut least = f64::INFINITY;
        for used in 1..8usize { // Every choice of parts, since one that would come out below 0 has to go.
            let on: Vec<usize> = (0..3).filter(|i| used >> i & 1 == 1).collect();
            let mut m = vec![vec![0.0; on.len() + 1]; on.len()];
            for ((x, t), w) in rows.iter().zip(&weights) { for (i, &a) in on.iter().enumerate() { for (j, &b) in on.iter().enumerate() { m[i][j] += w * x[a] * x[b] } m[i][on.len()] += w * x[a] * t } }
            let Some(found) = solved(m) else { continue };
            if found.iter().any(|v| *v < 0.0) { continue }
            let mut c = [0.0; 3];
            for (&i, v) in on.iter().zip(found) { c[i] = v }
            let loss: f64 = rows.iter().zip(&weights).map(|((x, t), w)| w * (t - x.iter().zip(c).map(|(a, b)| a * b).sum::<f64>()).powi(2)).sum();
            if loss < least { (least, best) = (loss, Some(c)) }
        }
        let c = best?;
        weights = rows.iter().map(|(x, _)| 1.0 / x.iter().zip(c).map(|(a, b)| a * b).sum::<f64>().max(1e-3).powi(2)).collect();
    }
    best
}

/// Gauss' elimination with the largest pivot. None if the equations don't settle every value.
fn solved(mut m: Vec<Vec<f64>>) -> Option<Vec<f64>> {
    let n = m.len();
    let size: Vec<f64> = (0..n).map(|i| m[i][i].abs().sqrt()).collect(); // So that tokens and seconds count alike.
    if size.contains(&0.0) { return None }
    for i in 0..n { for j in 0..n { m[i][j] /= size[i] * size[j] } m[i][n] /= size[i] }
    for i in 0..n {
        let top = (i..n).max_by(|&a, &b| m[a][i].abs().total_cmp(&m[b][i].abs()))?;
        m.swap(i, top);
        if m[i][i].abs() < 1e-9 { return None }
        for r in 0..n { if r != i { let f = m[r][i] / m[i][i]; for c in i..=n { m[r][c] -= f * m[i][c] } } }
    }
    Some((0..n).map(|i| m[i][n] / m[i][i] / size[i]).collect())
}

/// The chance that two groups differ this much in rank by luck alone (Mann and Whitney, with ties), so one very slow call sways nothing.
fn ranked(a: &[f64], b: &[f64]) -> f64 {
    let mut all: Vec<(f64, bool)> = a.iter().map(|v| (*v, true)).chain(b.iter().map(|v| (*v, false))).collect();
    all.sort_by(|x, y| x.0.total_cmp(&y.0));
    let (n1, n2, n) = (a.len() as f64, b.len() as f64, all.len() as f64);
    let (mut sum, mut ties, mut i) = (0.0, 0.0, 0);
    while i < all.len() {
        let mut j = i;
        while j < all.len() && all[j].0 == all[i].0 { j += 1 }
        let (t, rank) = ((j - i) as f64, (i + j + 1) as f64 / 2.0);
        sum += rank * all[i..j].iter().filter(|x| x.1).count() as f64;
        ties += t * t * t - t;
        i = j;
    }
    let u = sum - n1 * (n1 + 1.0) / 2.0;
    let spread = (n1 * n2 / 12.0 * (n + 1.0 - ties / (n * (n - 1.0)))).sqrt();
    if spread <= 0.0 { return 1.0 }
    let z = ((u - n1 * n2 / 2.0).abs() - 0.5).max(0.0) / spread;
    2.0 * tail(z)
}

/// The chance that a normal value lies above z.
fn tail(z: f64) -> f64 {
    let (mut low, mut high) = (1e-12, 0.5); // `normal` is its inverse.
    for _ in 0..60 { let m = (low + high) / 2.0; if -normal(m) > z { low = m } else { high = m } }
    (low + high) / 2.0
}

/// How many times as long this model takes now as before, and the chance of that by luck. Longer questions and answers take longer, so
/// every call is held against what the earlier ones say about its size. Calls of one run come at one moment and count as one.
fn slower(before: &[&Call], now: &[&Call]) -> Option<(f64, f64, usize)> {
    let [a, b, c] = pace(before)?;
    let off = |from: &[&Call]| -> Vec<f64> {
        let mut runs: BTreeMap<String, Vec<f64>> = BTreeMap::new();
        for (n, call) in from.iter().enumerate() {
            let (Some(read), Some(wrote)) = (call.read, call.wrote) else { continue };
            let expected = a + b * (read - call.cached).max(0.0) + c * wrote;
            if expected > 0.0 && call.total > 0.0 { runs.entry(if call.run.is_empty() { format!("#{n}") } else { call.run.clone() }).or_default().push(call.total / expected) }
        }
        runs.into_values().filter_map(middle).collect()
    };
    let (was, is) = (off(before), off(now));
    if was.len() < 12 || is.len() < 8 { return None }
    Some((middle(is.clone())? / middle(was.clone())?, ranked(&is, &was), is.len()))
}

/// Where the month ends if its remaining days are like those of the last four weeks: [8 of 10 months end above this, the middle, 8 of 10
/// below]. Working days are drawn from working days. Each round first draws a history that could as well have been, since four weeks
/// don't show the true average either.
fn ends(costs: &BTreeMap<i64, f64>, first: i64, today: i64) -> Option<[f64; 3]> {
    let from = first.max(today - 28);
    if today - from < 14 { return None }
    let free = |d: i64| (d + 3).rem_euclid(7) >= 5; // 1970 began on a Thursday.
    let (month, spent) = (date(today)[..7].to_string(), |d: i64| costs.get(&d).copied().unwrap_or(0.0));
    let sofar: f64 = (today - 31..=today).filter(|d| date(*d)[..7] == month).map(spent).sum();
    let rest: Vec<i64> = (today + 1..today + 32).filter(|d| date(*d)[..7] == month).collect();
    let pools: Vec<Vec<f64>> = [false, true].iter().map(|f| (from..today).filter(|d| free(*d) == *f).map(spent).collect()).collect();
    let (mut luck, mut sums) = (Luck(7), vec![]);
    for _ in 0..4000 {
        let drawn: Vec<Vec<f64>> = pools.iter().map(|p| p.iter().map(|_| p[(luck.next() * p.len() as f64) as usize]).collect()).collect();
        sums.push(sofar + rest.iter().map(|d| { let p = &drawn[usize::from(free(*d))]; p[(luck.next() * p.len() as f64) as usize] }).sum::<f64>());
    }
    sums.sort_by(f64::total_cmp);
    Some([sums[400], sums[2000], sums[3600]])
}

/// What the same tokens would cost at another price. Another model splits text differently and answers at another length, so it is a guide.
/// Some prices rise for a long question, and what came from a cache costs less where the seller says so.
fn elsewhere(c: &Call, p: &Value) -> Option<f64> {
    let (read, wrote) = (c.read.unwrap_or(0.0), c.wrote.unwrap_or(0.0));
    let price = if p["over"].as_f64().is_some_and(|n| read > n) { &p["then"] } else { &p["price"] };
    let n = |i: usize| price[i].as_f64();
    Some(((read - c.cached).max(0.0) * n(0)? + c.cached * n(2).or(n(0))? + wrote * n(1)?) / 1e6)
}

/// Everything that is said about one group of calls.
fn summed(of: &[&Call]) -> Value {
    let done: Vec<&&Call> = of.iter().filter(|c| c.ended()).collect();
    let sum = |f: &dyn Fn(&Call) -> Option<f64>| of.iter().filter_map(|c| f(c)).sum::<f64>();
    let count = |result: &str| of.iter().filter(|c| c.result == result).count();
    let totals: Vec<f64> = done.iter().map(|c| c.total + c.waited).collect();
    let firsts: Vec<f64> = done.iter().filter_map(|c| c.first.map(|f| f + c.waited)).collect();
    // What a second of a call went into, for those whose first word is known.
    let split: Vec<&&&Call> = done.iter().filter(|c| c.first.is_some()).collect();
    let part = |f: &dyn Fn(&Call) -> f64| split.iter().map(|c| f(c)).sum::<f64>();
    let first = |c: &Call| c.first.unwrap_or(0.0).clamp(0.0, c.total);
    json!({
        "calls": of.len(), "failed": count("Failed"), "stopped": count("Stopped"), "cut": count("Cut short"),
        "cost": sum(&|c| c.cost), "unpriced": of.iter().filter(|c| c.cost.is_none()).count(),
        "read": sum(&|c| c.read), "cached": sum(&|c| Some(c.cached)), "wrote": sum(&|c| c.wrote), "uncounted": of.iter().filter(|c| c.read.is_none()).count(),
        "half": within(&totals, 0.5), "most": within(&totals, 0.95), "first": within(&firsts, 0.5), "timed": totals.len(),
        "parts": {"calls": split.len(), "waited": part(&|c| c.waited), "loading": part(&|c| c.load.min(first(c))), "reading": part(&|c| first(c) - c.load.min(first(c))), "writing": part(&|c| c.total - first(c))},
        "speed": middle(done.iter().filter_map(|c| { let (w, f) = (c.wrote?, c.first?); (w >= 8.0 && c.total - f > 0.02).then(|| (w - 1.0) / (c.total - f)) }).collect()),
    })
}

fn grouped<'a>(of: &[&'a Call], key: impl Fn(&Call) -> (String, String)) -> Vec<((String, String), Vec<&'a Call>)> {
    let mut groups: BTreeMap<(String, String), Vec<&Call>> = BTreeMap::new();
    for c in of { groups.entry(key(c)).or_default().push(c) }
    let mut out: Vec<_> = groups.into_iter().collect();
    out.sort_by_key(|g| std::cmp::Reverse(g.1.len()));
    out
}

pub fn used(base: &Base, given: &Value) -> Result<Value, String> {
    let today = days(given["at"].as_str().and_then(|a| a.get(..10)).unwrap_or("")).ok_or("The day is missing.")?;
    let all = calls(base)?;
    let from = given["from"].as_str().and_then(days).unwrap_or(i64::MIN);
    let of: Vec<&Call> = all.iter().filter(|c| c.day >= from && c.day <= today).collect();
    let named = |c: &Call| (c.model.clone(), c.place.clone());
    // A model on this computer and one of the same name elsewhere are two. So is their speed.
    let mut paces = BTreeMap::new();
    let (now, before): (Vec<&Call>, Vec<&Call>) = all.iter().filter(|c| c.ended() && c.day > today - NOW - 28 && c.day <= today).partition(|c| c.day > today - NOW);
    let earlier: BTreeMap<_, _> = grouped(&before, named).into_iter().collect();
    for (name, is) in grouped(&now, named) { if let Some(said) = earlier.get(&name).and_then(|was| slower(was, &is)) { paces.insert(name, said); } }
    let sure = holm(&paces.values().map(|s| s.1).collect::<Vec<_>>());
    let paces: BTreeMap<_, _> = paces.into_iter().zip(sure).map(|((name, (times, _, runs)), p)| (name, json!({"times": times, "luck": p, "runs": runs, "changed": p < 0.01 && !(0.87..1.15).contains(&times)}))).collect();
    let models: Vec<Value> = grouped(&of, named).into_iter().map(|(name, some)| { let mut v = summed(&some); v["model"] = json!(name.0); v["where"] = json!(name.1); v["pace"] = paces.get(&name).cloned().unwrap_or(Value::Null); v }).collect();
    let askers: Vec<Value> = grouped(&of, |c| (c.asker.clone(), String::new())).into_iter().map(|(name, some)| { let mut v = summed(&some); v["asker"] = json!(name.0); v }).collect();
    let mut per: BTreeMap<i64, (usize, f64, f64)> = BTreeMap::new();
    for c in &of { let d = per.entry(c.day).or_default(); d.0 += 1; d.1 += c.cost.unwrap_or(0.0); d.2 += c.total }
    let mut costs: BTreeMap<i64, f64> = BTreeMap::new();
    for c in &all { *costs.entry(c.day).or_default() += c.cost.unwrap_or(0.0) }
    let first = all.iter().map(|c| c.day).min().unwrap_or(today);
    let month = date(today)[..7].to_string();
    let this: Vec<&Call> = all.iter().filter(|c| c.day <= today && c.day > today - 31 && date(c.day)[..7] == month).collect();
    let others: Vec<Value> = given["prices"].as_array().into_iter().flatten().filter_map(|p| Some(json!([p["name"], of.iter().map(|c| elsewhere(c, p)).sum::<Option<f64>>()?]))).collect();
    Ok(json!({"all": summed(&of), "models": models, "askers": askers, "days": per.iter().map(|(d, (n, c, s))| json!([date(*d), n, c, s])).collect::<Vec<_>>(), "since": date(first),
        "month": {"name": month, "calls": this.len(), "tokens": this.iter().map(|c| c.read.unwrap_or(0.0) + c.wrote.unwrap_or(0.0)).sum::<f64>(), "cost": this.iter().filter_map(|c| c.cost).sum::<f64>(), "unpriced": this.iter().filter(|c| c.cost.is_none()).count(), "ends": ends(&costs, first, today), "waits": (14 - (today - first)).max(0)}, "others": others}))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn call(luck: &mut Luck, day: i64, slow: f64) -> Call {
        let (read, wrote) = ((luck.next() * 4000.0).floor() + 50.0, (luck.next() * 300.0).floor() + 5.0);
        let noise = (normal(luck.next().clamp(1e-9, 1.0 - 1e-9)) * 0.25).exp();
        Call { day, model: "m".into(), place: "This computer".into(), result: "Done".into(), total: (0.2 + read * 0.002 + wrote * 0.07) * noise * slow, first: Some(0.2), read: Some(read), wrote: Some(wrote), ..Call::default() }
    }

    #[test]
    fn a_range_holds_the_true_time_as_often_as_it_says() {
        // The times follow a skewed law whose true half and 95% are known. Each range has to hold them in at least 95 of 100 samples.
        let mut luck = Luck(3);
        for (n, share) in [(15, 0.5), (60, 0.5), (300, 0.5), (90, 0.95), (400, 0.95)] {
            let truth = (normal(share) * 0.8).exp();
            let (mut held, mut open) = (0, 0);
            for _ in 0..2000 {
                let times: Vec<f64> = (0..n).map(|_| (normal(luck.next().clamp(1e-12, 1.0 - 1e-12)) * 0.8).exp()).collect();
                let said = within(&times, share);
                held += usize::from(said[1].as_f64().unwrap_or(0.0) <= truth && said[2].as_f64().unwrap_or(f64::MAX) >= truth);
                open += usize::from(said[2].is_null());
            }
            assert!(held >= 1885, "{n} {share}: {held}"); // 95% of 2,000, less three standard errors.
            assert_eq!(open, 0, "{n} {share}");
        }
        assert_eq!(within(&[1.0, 2.0, 3.0], 0.95), json!([3.0, 2.0, null])); // Three calls can't say how slow the slowest are.
        assert_eq!(within(&[], 0.5), Value::Null);
    }

    #[test]
    fn slower_is_said_when_it_is_and_not_because_the_questions_grew() {
        let mut luck = Luck(11);
        let (mut false_alarms, mut found) = (0, 0);
        for round in 0..300 {
            let was: Vec<Call> = (0..60).map(|_| call(&mut luck, 0, 1.0)).collect();
            // Now the questions are three times as long and the answers twice, which alone must not count as slower.
            let grown = |luck: &mut Luck, slow: f64| (0..25).map(|_| { let mut c = call(luck, 30, 1.0); let (r, w) = (c.read.unwrap() * 3.0, c.wrote.unwrap() * 2.0); c.total *= (0.2 + r * 0.002 + w * 0.07) / (0.2 + c.read.unwrap() * 0.002 + c.wrote.unwrap() * 0.07) * slow; (c.read, c.wrote) = (Some(r), Some(w)); c }).collect::<Vec<_>>();
            let (same, slow) = (grown(&mut luck, 1.0), grown(&mut luck, 1.4));
            let ask = |is: &[Call]| slower(&was.iter().collect::<Vec<_>>(), &is.iter().collect::<Vec<_>>()).unwrap();
            let (times, p, _) = ask(&same);
            false_alarms += usize::from(p < 0.01 && !(0.87..1.15).contains(&times));
            let (times, p, runs) = ask(&slow);
            found += usize::from(p < 0.01 && times > 1.15);
            assert_eq!(runs, 25, "{round}");
        }
        assert!(false_alarms <= 9, "{false_alarms} of 300");
        assert!(found >= 270, "{found} of 300");
        // One run that asked forty times at one bad moment is one piece of evidence.
        let was: Vec<Call> = (0..60).map(|_| call(&mut luck, 0, 1.0)).collect();
        let once: Vec<Call> = (0..40).map(|_| Call { run: "r1".into(), ..call(&mut luck, 30, 3.0) }).collect();
        assert!(slower(&was.iter().collect::<Vec<_>>(), &once.iter().collect::<Vec<_>>()).is_none());
    }

    #[test]
    fn the_end_of_the_month_falls_into_its_range_as_often_as_it_says() {
        let today = days("2026-11-12").unwrap();
        let (mut luck, mut held) = (Luck(5), 0);
        for _ in 0..600 {
            let mut costs = BTreeMap::new();
            for d in today - 28..=today + 31 { // Working days cost about five times as much as others, each day by its own luck.
                let much = if (d + 3).rem_euclid(7) >= 5 { 1.0 } else { 5.0 };
                costs.insert(d, much * (normal(luck.next().clamp(1e-9, 1.0 - 1e-9)) * 0.6).exp());
            }
            let truth: f64 = costs.iter().filter(|(d, _)| date(**d).starts_with("2026-11")).map(|(_, c)| c).sum();
            let known: BTreeMap<i64, f64> = costs.into_iter().filter(|(d, _)| *d <= today).collect();
            let [low, half, high] = ends(&known, today - 28, today).unwrap();
            assert!(low <= half && half <= high);
            held += usize::from(low <= truth && truth <= high);
        }
        assert!((450..=540).contains(&held), "{held} of 600, and 480 are promised");
        assert!(ends(&BTreeMap::new(), today - 13, today).is_none()); // Not even two weeks to go by.
    }

    #[test]
    fn the_same_tokens_at_another_price() {
        let c = Call { read: Some(150_000.0), cached: 100_000.0, wrote: Some(2_000.0), ..Call::default() };
        let near = |p: Value, cost: Option<f64>| { let said = elsewhere(&c, &p); assert!(said.zip(cost).map_or(said == cost, |(a, b)| (a - b).abs() < 1e-12), "{p}: {said:?}") };
        near(json!({"price": [4, 20, 0.2]}), Some(0.26)); // 50,000 at $4, 100,000 at $0.20 and 2,000 at $20 a million.
        near(json!({"price": [0.1, 0.5, 0.01], "over": 100_000, "then": [0.5, 2.5, 0.05]}), Some(0.035));
        near(json!({"price": [1, 1, null]}), Some(0.152)); // No price for a cache: the full one.
        near(json!({"price": [null, 1]}), None);
    }

    #[test]
    fn ranks_agree_with_scipy() {
        // scipy.stats.mannwhitneyu([1, 2, 2, 5, 7, 9], [3, 5, 8, 8, 10, 12, 14], method="asymptotic"), SciPy 1.13.1.
        let p = ranked(&[1.0, 2.0, 2.0, 5.0, 7.0, 9.0], &[3.0, 5.0, 8.0, 8.0, 10.0, 12.0, 14.0]);
        assert!((p - 0.062_203_336_674_775).abs() < 1e-6, "{p}");
        assert_eq!(ranked(&[1.0; 5], &[1.0; 5]), 1.0);
    }
}

//! Maintenance: whether a part wears out or fails by chance, when changing it costs least, how many to keep, and how reliable a machine is.
//!
//! Wear or chance. If a part fails by chance, its age says nothing, and changing it early only costs money. Then its failures lie anywhere
//! in the hours that its machines ran. So the failures seen are thrown over those hours again and again, and what comes out is held
//! against what happened: failures that keep coming at a high age are wear, and many right after a change are bad parts or bad fitting.
//! With Holm's correction over all parts that were looked at.
//!
//! When to change. Lives follow a Weibull distribution, where parts that still run or were changed in time count as "lasted at least
//! this long". A handful of failures leaves its shape and scale unsure, so neither is taken as known: every pair that fits the lives is
//! weighed by how well it fits (flat before the data in the logarithm of both), and the age of change is the one that costs least for
//! each hour of running on average over all of them (Barlow and Hunter's age replacement, 1960).
//!
//! When exactly. Waiting for a gap in the plan risks a breakdown, and changing at once throws life away. Each moment on offer is priced
//! with both, and with what the machine would lose at that moment.

use crate::fair::LEVEL;
use crate::stats::{Luck, holm, ln_gamma};
use serde_json::{Value, json};

const LEAST: usize = 3; // With fewer failures nothing is said about wear.
const THROWS: usize = 4999;

fn num(v: &Value) -> Result<f64, String> { v.as_f64().filter(|x| x.is_finite() && *x >= 0.0).ok_or_else(|| "A number is missing or below zero.".into()) }
fn list<'a>(v: &'a Value, k: &str) -> &'a [Value] { v[k].as_array().map_or(&[], Vec::as_slice) }

/// The regularized incomplete gamma function P(a, x): the chance that a gamma-distributed value of shape `a` is below `x`.
fn below(a: f64, x: f64) -> f64 {
    if x <= 0.0 { return 0.0 }
    let front = (a * x.ln() - x - ln_gamma(a)).exp();
    if x < a + 1.0 {
        let (mut term, mut sum, mut n) = (1.0 / a, 1.0 / a, a);
        for _ in 0..10_000 { n += 1.0; term *= x / n; sum += term; if term < sum * 1e-16 { break } }
        return (front * sum).min(1.0);
    }
    let safe = |v: f64| if v.abs() < 1e-300 { 1e-300 } else { v };
    let mut b = x + 1.0 - a;
    let (mut c, mut d) = (1e300, 1.0 / safe(b));
    let mut out = d;
    for i in 1..10_000 {
        let k = -f64::from(i) * (f64::from(i) - a);
        b += 2.0;
        d = 1.0 / safe(k * d + b);
        c = safe(b + k / c);
        out *= c * d;
        if (c * d - 1.0).abs() < 1e-16 { break }
    }
    1.0 - front * out
}

/// The value that a gamma distribution of this shape stays under with this chance.
fn gamma_at(a: f64, share: f64) -> f64 {
    let (mut low, mut high) = (0.0, a + 1.0);
    while below(a, high) < share { high *= 2.0 }
    for _ in 0..100 { let m = (low + high) / 2.0; if below(a, m) < share { low = m } else { high = m } }
    (low + high) / 2.0
}

/// One place for a part in one machine: how many hours it was watched, and when the part there was changed. `true` where it had broken.
#[derive(Clone)]
struct Place { hours: f64, changes: Vec<(f64, bool)> }

impl Place {
    fn read(v: &Value) -> Result<Place, String> {
        let hours = num(&v["hours"])?;
        let mut changes = list(v, "changes").iter().map(|c| Ok((num(&c[0])?, c[1] == json!(true)))).collect::<Result<Vec<_>, String>>()?;
        if changes.iter().any(|c| c.0 > hours) { return Err("A part was changed after the last hour that its machine ran.".into()) }
        changes.sort_by(|a, b| a.0.total_cmp(&b.0));
        Ok(Place { hours, changes })
    }
    /// How long each part lasted, and whether it broke. The last one still runs.
    fn lives(&self) -> Vec<(f64, bool)> {
        let mut from = 0.0;
        self.changes.iter().copied().chain([(self.hours, false)]).filter_map(|(at, broke)| { let t = at - from; from = at; (t > 0.0).then_some((t, broke)) }).collect()
    }
}

fn lives(places: &[Place]) -> Vec<(f64, bool)> { places.iter().flat_map(Place::lives).collect() }

/// How far the lives lean to wear: the slope of the likelihood at the shape that means chance (Weibull shape 1, the score test).
fn lean(lives: &[(f64, bool)]) -> f64 {
    let (all, fell) = (lives.iter().map(|l| l.0).sum::<f64>(), lives.iter().filter(|l| l.1).count() as f64);
    fell + lives.iter().filter(|l| l.1).map(|l| l.0.ln()).sum::<f64>() - fell / all * lives.iter().map(|l| l.0 * l.0.ln()).sum::<f64>()
}

/// The chance that parts which fail by chance lean this far, to either side.
fn by_chance(places: &[Place]) -> f64 {
    let seen = lean(&lives(places));
    let mut luck = Luck(20_261_223);
    let (mut over, mut under) = (1.0, 1.0);
    for _ in 0..THROWS {
        let thrown: Vec<Place> = places.iter().map(|p| {
            let mut changes: Vec<(f64, bool)> = p.changes.iter().map(|&(at, broke)| if broke { (luck.next() * p.hours, true) } else { (at, false) }).collect();
            changes.sort_by(|a, b| a.0.total_cmp(&b.0));
            Place { hours: p.hours, changes }
        }).collect();
        let now = lean(&lives(&thrown));
        if now >= seen { over += 1.0 }
        if now <= seen { under += 1.0 }
    }
    (2.0 * f64::min(over, under) / (THROWS + 1) as f64).min(1.0)
}

/// The Weibull distribution that fits best: its shape and scale. More than 1 is wear.
fn weibull(lives: &[(f64, bool)]) -> (f64, f64) {
    let top = lives.iter().map(|l| l.0).fold(0.0, f64::max);
    let fell = lives.iter().filter(|l| l.1).count() as f64;
    let logs = lives.iter().filter(|l| l.1).map(|l| (l.0 / top).ln()).sum::<f64>() / fell;
    let slope = |b: f64| { let (mut s, mut l) = (0.0, 0.0); for (t, _) in lives { let x = t / top; let p = x.powf(b); s += p; l += p * x.ln() } l / s - 1.0 / b - logs };
    let (mut low, mut high) = (0.01, 100.0);
    for _ in 0..200 { let m = (low + high) / 2.0; if slope(m) < 0.0 { low = m } else { high = m } }
    let b = (low + high) / 2.0;
    (b, top * (lives.iter().map(|l| (l.0 / top).powf(b)).sum::<f64>() / fell).powf(1.0 / b))
}

/// One way that the lives could be spread, and how likely it is after what was seen.
#[derive(Clone, Copy)]
struct Way { shape: f64, scale: f64, weight: f64 }
impl Way {
    fn lasts(&self, t: f64) -> f64 { (-(t / self.scale).powf(self.shape)).exp() }
    fn mean(&self) -> f64 { self.scale * ln_gamma(1.0 + 1.0 / self.shape).exp() }
}

fn ways(lives: &[(f64, bool)]) -> Vec<Way> {
    const SHAPES: usize = 60;
    const SCALES: usize = 15;
    let top = lives.iter().map(|l| l.0).fold(0.0, f64::max);
    let fell = lives.iter().filter(|l| l.1).count() as f64;
    let logs: f64 = lives.iter().filter(|l| l.1).map(|l| (l.0 / top).ln()).sum();
    // For one shape b, the sum of t^b says everything about the scale, whose power -b then follows a gamma distribution.
    let shapes: Vec<(f64, f64, f64)> = (0..SHAPES).map(|i| {
        let b = (0.4f64.ln() + (15f64 / 0.4).ln() * (i as f64 + 0.5) / SHAPES as f64).exp();
        let sum: f64 = lives.iter().map(|l| (l.0 / top).powf(b)).sum();
        (b, sum, fell * b.ln() + b * logs - fell * sum.ln())
    }).collect();
    let most = shapes.iter().map(|s| s.2).fold(f64::MIN, f64::max);
    let total: f64 = shapes.iter().map(|s| (s.2 - most).exp()).sum();
    let draws: Vec<f64> = (0..SCALES).map(|j| gamma_at(fell, (j as f64 + 0.5) / SCALES as f64)).collect();
    shapes.iter().filter(|s| s.2 - most > -14.0).flat_map(|&(shape, sum, fit)| draws.iter().map(move |g| Way { shape, scale: top * (sum / g).powf(1.0 / shape), weight: (fit - most).exp() / total / SCALES as f64 })).collect()
}

/// What an hour of running costs in the long run if the part is changed at each age, up to `far`: (age, cost), averaged over the ways.
fn costs(ways: &[Way], planned: f64, broken: f64, far: f64, steps: usize) -> Vec<(f64, f64)> {
    let gap = far / steps as f64;
    let mut out: Vec<(f64, f64)> = (1..=steps).map(|i| (i as f64 * gap, 0.0)).collect();
    for w in ways {
        let (mut ran, mut before) = (0.0, 1.0);
        for spot in &mut out {
            let last = w.lasts(spot.0);
            // Simpson's rule for the hours that a part runs on average until it breaks or is changed.
            ran += gap / 6.0 * (before + 4.0 * w.lasts(spot.0 - gap / 2.0) + last);
            spot.1 += w.weight * (planned * last + broken * (1.0 - last)) / ran;
            before = last;
        }
    }
    out
}

/// The hours a part of this age still runs on average within the next `more`, and the chance that it breaks in them.
fn ahead(w: &Way, age: f64, more: f64) -> (f64, f64) {
    const STEPS: usize = 24;
    let now = w.lasts(age).max(1e-300);
    let gap = more / STEPS as f64;
    let at = |u: f64| w.lasts(age + u) / now;
    ((0..STEPS).map(|i| { let u = i as f64 * gap; gap / 6.0 * (at(u) + 4.0 * at(u + gap / 2.0) + at(u + gap)) }).sum(), 1.0 - at(more))
}

/// Which share of parts has broken by each age, averaged over the ways, turned around: the age by which this share has.
fn age_at(ways: &[Way], share: f64, far: f64) -> f64 {
    let (mut low, mut high) = (0.0, far * 20.0);
    for _ in 0..60 { let m = (low + high) / 2.0; if ways.iter().map(|w| w.weight * (1.0 - w.lasts(m))).sum::<f64>() < share { low = m } else { high = m } }
    (low + high) / 2.0
}

fn part(given: &Value, places: &[Place], state: &str, p: f64) -> Result<Value, String> {
    let (lives, planned, broken) = (lives(places), num(&given["planned"])?, num(&given["broken"])?);
    let fell = lives.iter().filter(|l| l.1).count();
    let mut out = json!({"id": given["id"], "state": state, "fell": fell, "p": p, "hours": lives.iter().map(|l| l.0).sum::<f64>(), "lives": lives.iter().map(|l| json!([l.0, l.1])).collect::<Vec<_>>()});
    if fell < LEAST { return Ok(out) }
    let (shape, scale) = weibull(&lives);
    let ways = ways(&lives);
    let far = lives.iter().map(|l| l.0).fold(0.0, f64::max).max(scale) * 1.5;
    out["shape"] = json!(shape);
    out["scale"] = json!(scale);
    out["half"] = json!(age_at(&ways, 0.5, far));
    out["tenth"] = json!(age_at(&ways, 0.1, far));
    // Left to run until it breaks, an hour costs this much.
    let left: f64 = ways.iter().map(|w| w.weight * broken / w.mean()).sum();
    let curve = costs(&ways, planned, broken, far, 240);
    let best = curve.iter().copied().min_by(|a, b| a.1.total_cmp(&b.1)).unwrap();
    let pays = state == "wear" && best.1 < left * 0.98;
    out["until"] = json!(left);
    out["curve"] = json!(curve.iter().step_by(4).map(|c| json!([c.0.round(), c.1])).collect::<Vec<_>>());
    if pays {
        let near: Vec<f64> = curve.iter().filter(|c| c.1 <= best.1 * 1.02).map(|c| c.0).collect();
        out["change"] = json!({"at": best.0, "cost": best.1, "from": near[0], "to": near[near.len() - 1]});
    }
    let worth = if pays { best.1 } else { left };
    let mut runs = Vec::new();
    for r in list(given, "running") {
        let (age, week) = (num(&r["age"])?, num(&r["week"])?);
        let sum = |f: &dyn Fn(&Way) -> f64| ways.iter().map(|w| w.weight * f(w)).sum::<f64>();
        let price = |more: f64, slot: f64| sum(&|w| { let (ran, breaks) = ahead(w, age, more); breaks * broken + (1.0 - breaks) * (planned + slot) - worth * ran });
        let mut slots = list(r, "slots").iter().map(|s| Ok((s["id"].clone(), num(&s["hours"])?, num(&s["cost"])?))).collect::<Result<Vec<_>, String>>()?.into_iter().map(|(id, more, slot)| json!({"id": id, "hours": more, "price": price(more, slot), "breaks": sum(&|w| ahead(w, age, more).1)})).collect::<Vec<_>>();
        slots.sort_by(|a, b| a["price"].as_f64().unwrap().total_cmp(&b["price"].as_f64().unwrap()));
        // The price of never planning it: it breaks sooner or later, and until then every hour is worth what an hour costs.
        let never = sum(&|w| broken - worth * ahead(w, age, w.scale * 6.0).0);
        runs.push(json!({"id": r["id"], "age": age, "week": sum(&|w| ahead(w, age, week).1), "month": sum(&|w| ahead(w, age, week * 4.0).1), "never": never, "slots": if pays { slots } else { Vec::new() }, "due": if pays { json!((best.0 - age).max(0.0)) } else { Value::Null }}));
    }
    out["running"] = json!(runs);
    Ok(out)
}

/// Whether something happens more and more often: the test of Military Handbook 189 over several machines, each watched for its own
/// time. Gives the chance that steady events crowd this much towards the end.
fn lately(watched: &[(f64, Vec<f64>)]) -> f64 {
    let (mut sum, mut n) = (0.0, 0.0);
    for (hours, at) in watched { for t in at { sum += (hours / t.max(hours * 1e-9)).ln(); n += 1.0 } }
    if n == 0.0 { 1.0 } else { below(n, sum) }
}

/// Hours between failures, with the range that holds in 90 of 100 cases if they come by chance: None on a side that can't be said.
fn between(hours: f64, fell: f64) -> (Option<f64>, f64, Option<f64>) {
    ((fell > 0.0).then(|| hours / fell), hours / gamma_at(fell + 1.0, if fell > 0.0 { 0.95 } else { 0.9 }), (fell > 0.0).then(|| hours / gamma_at(fell, 0.05)))
}

/// How many of a spare to keep. Demand while a new one is on its way follows from how many were needed in the time watched, where that
/// rate isn't known exactly either (a negative binomial distribution). Gives for each number: the chance that one is there when it is
/// needed, how many machines wait for one at any time on average, and what keeping and waiting cost in a year.
fn spare(needed: f64, days: f64, wait: f64, price: f64, hold: f64, down: f64) -> Vec<(f64, f64, f64)> {
    let (a, q) = (needed + 0.5, days / (days + wait));
    let chance = |k: usize| { let k = k as f64; (ln_gamma(a + k) - ln_gamma(a) - ln_gamma(k + 1.0) + a * q.ln() + k * (1.0 - q).max(1e-300).ln()).exp() };
    let mean = a * wait / days;
    let (mut under, mut short, mut out) = (0.0, mean, Vec::new());
    for keep in 0..=60usize {
        // `under`: fewer than `keep` are on their way, so one is on the shelf. `short`: how many wait on average.
        out.push((under, short, keep as f64 * price * hold + short * down * 365.0));
        under += chance(keep);
        short -= 1.0 - under;
        short = short.max(0.0);
        if under > 1.0 - 1e-9 { break }
    }
    out
}

pub fn run(given: &Value) -> Result<Value, String> {
    let parts = list(given, "parts");
    let places = parts.iter().map(|p| list(p, "places").iter().map(Place::read).collect::<Result<Vec<_>, _>>()).collect::<Result<Vec<_>, _>>()?;
    let enough = |ps: &[Place]| ps.iter().flat_map(|p| &p.changes).filter(|c| c.1).count() >= LEAST;
    let tried: Vec<usize> = (0..parts.len()).filter(|&i| enough(&places[i])).collect();
    let sure = holm(&tried.iter().map(|&i| by_chance(&places[i])).collect::<Vec<_>>());
    let mut out = Vec::new();
    for (i, p) in parts.iter().enumerate() {
        let p_ = tried.iter().position(|&t| t == i).map_or(1.0, |t| sure[t]);
        let state = if !enough(&places[i]) { "few" } else if p_ > LEVEL { "chance" } else if lean(&lives(&places[i])) > 0.0 { "wear" } else { "early" };
        out.push(part(p, &places[i], state, p_)?);
    }
    let watched = list(given, "stops").iter().map(|s| list(s, "machines").iter().map(|m| Ok((num(&m["hours"])?, list(m, "at").iter().map(num).collect::<Result<Vec<_>, _>>()?))).collect::<Result<Vec<_>, String>>()).collect::<Result<Vec<_>, _>>()?;
    let more = holm(&watched.iter().map(|w| lately(w)).collect::<Vec<_>>());
    let stops: Vec<Value> = list(given, "stops").iter().zip(&more).map(|(s, p)| json!({"id": s["id"], "p": p, "more": *p <= LEVEL})).collect();
    let machines = list(given, "machines").iter().map(|m| {
        let (hours, down, fell) = (num(&m["hours"])?, num(&m["down"])?, num(&m["fell"])?);
        let (mean, low, high) = between((hours - down).max(0.0), fell);
        Ok(json!({"id": m["id"], "between": mean, "low": low, "high": high, "repair": if fell > 0.0 { json!(down / fell) } else { Value::Null }, "ready": if hours > 0.0 { json!((1.0 - down / hours).max(0.0)) } else { Value::Null }}))
    }).collect::<Result<Vec<_>, String>>()?;
    let spares = list(given, "spares").iter().map(|s| {
        let (needed, days, wait) = (num(&s["needed"])?, num(&s["days"])?, num(&s["wait"])?);
        if days <= 0.0 || wait <= 0.0 { return Ok(json!({"id": s["id"], "keep": null})) }
        let all = spare(needed, days, wait, num(&s["price"])?, num(&s["hold"])?, num(&s["down"])?);
        let best = (0..all.len()).min_by(|&a, &b| all[a].2.total_cmp(&all[b].2)).unwrap();
        Ok(json!({"id": s["id"], "keep": best, "levels": all.iter().take(best + 4).map(|l| json!({"there": l.0, "waiting": l.1, "cost": l.2})).collect::<Vec<_>>()}))
    }).collect::<Result<Vec<_>, String>>()?;
    Ok(json!({"parts": out, "stops": stops, "machines": machines, "spares": spares}))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn near(a: f64, b: f64, off: f64) { assert!((a - b).abs() <= off, "{a} is not {b}") }
    fn drawn(luck: &mut Luck, shape: f64, scale: f64) -> f64 { scale * (-(1.0 - luck.next()).ln()).powf(1.0 / shape) }
    /// Machines that run for so long, with a new part whenever one breaks.
    fn made(luck: &mut Luck, machines: usize, hours: f64, shape: f64, scale: f64) -> Vec<Place> {
        (0..machines).map(|_| { let (mut at, mut changes) = (0.0, Vec::new()); loop { at += drawn(luck, shape, scale); if at >= hours { break } changes.push((at, true)) } Place { hours, changes } }).collect()
    }

    #[test]
    fn the_gamma_function_matches_scipy() {
        near(below(2.0, 1.0), 0.264_241_117_657_115_4, 1e-13);
        near(below(10.0, 15.0), 0.930_146_339_300_545_6, 1e-9);
        near(below(0.5, 0.5), 0.682_689_492_137_085_9, 1e-12);
        near(gamma_at(3.0, 0.95) * 2.0, 12.591_587_243_743_977, 1e-9); // The chi-square table: 6 degrees of freedom.
    }

    #[test]
    fn a_life_matches_nist() {
        // https://itl.nist.gov/div898/handbook/apr/section4/apr413.htm: 20 on test, 10 broke, 10 still ran at 500 hours.
        let mut lives: Vec<(f64, bool)> = [54.0, 187.0, 216.0, 240.0, 244.0, 335.0, 361.0, 373.0, 375.0, 386.0].map(|t| (t, true)).to_vec();
        lives.extend([(500.0, false); 10]);
        let (shape, scale) = weibull(&lives);
        near(shape, 1.7208, 5e-5);
        near(scale, 606.5280, 5e-4);
        near(Way { shape, scale, weight: 1.0 }.mean(), 540.737, 5e-3);
        // The ways weighed by the data lie around it.
        let ways = ways(&lives);
        near(ways.iter().map(|w| w.weight).sum::<f64>(), 1.0, 1e-4);
        near(ways.iter().map(|w| w.weight * w.shape).sum::<f64>(), shape, 0.15);
    }

    #[test]
    fn the_best_age_matches_the_published_one() {
        // https://reliawiki.com/index.php/Optimum_Replacement_Time_Example: shape 2.5, scale 1000 h, $5 unplanned, $1 planned: 493.0470 h, $0.003462 an hour.
        let known = [Way { shape: 2.5, scale: 1000.0, weight: 1.0 }];
        let best = costs(&known, 1.0, 5.0, 600.0, 60_000).into_iter().min_by(|a, b| a.1.total_cmp(&b.1)).unwrap();
        near(best.0, 493.0470, 0.02);
        near(best.1, 0.003462, 5e-7);
    }

    #[test]
    fn the_trend_and_the_range_match_nist() {
        // https://itl.nist.gov/div898/handbook/apr/section2/apr234.htm gives 79% and 98.9% for a system that gets better.
        near(1.0 - lately(&[(300.0, vec![22.0, 58.0, 71.0, 156.0, 225.0])]), 0.21, 0.005);
        near(lately(&[(1500.0, vec![5.0, 40.0, 43.0, 175.0, 389.0, 712.0, 747.0, 795.0, 1299.0, 1478.0])]), 0.989, 5e-4);
        // https://itl.nist.gov/div898/handbook/apr/section4/apr451.htm: 2 failures in 800 hours.
        let (mean, low, high) = between(800.0, 2.0);
        near(mean.unwrap(), 400.0, 1e-9);
        near(low, 127.0, 0.5);
        near(high.unwrap(), 2251.0, 0.6);
        let (none, low, open) = between(616.0, 0.0);
        assert!(none.is_none() && open.is_none());
        near(low, 267.5, 0.1);
    }

    #[test]
    fn chance_is_seldom_taken_for_wear_and_wear_is_found() {
        let mut luck = Luck(7);
        let (mut wrong, mut found, tries) = (0, 0, 120);
        for _ in 0..tries {
            let chance = made(&mut luck, 2, 6000.0, 1.0, 1300.0);
            if chance.iter().flat_map(|p| &p.changes).count() >= LEAST && by_chance(&chance) <= LEVEL { wrong += 1 }
            let wear = made(&mut luck, 2, 6000.0, 5.0, 1500.0);
            if by_chance(&wear) <= LEVEL && lean(&lives(&wear)) > 0.0 { found += 1 }
        }
        assert!(wrong <= 13, "{wrong} of {tries} by chance"); // 5% of 120 is 6. More than 13 happens in fewer than 1 of 200 runs.
        assert!(found >= tries * 9 / 10, "{found} of {tries} found");
    }

    #[test]
    fn the_age_from_a_few_failures_costs_little_more_than_the_best() {
        // Nobody knows the true lives. What is lost by going from eight failures, measured with the truth in hand, against always waiting.
        let (mut luck, truth) = (Luck(11), [Way { shape: 5.0, scale: 1500.0, weight: 1.0 }]);
        let real = costs(&truth, 1000.0, 5000.0, 2400.0, 2400);
        let best = real.iter().map(|c| c.1).fold(f64::MAX, f64::min);
        let (mut lost, mut worst, tries) = (0.0, 0.0f64, 40);
        for _ in 0..tries {
            let seen = lives(&made(&mut luck, 2, 6000.0, 5.0, 1500.0));
            let ours = costs(&ways(&seen), 1000.0, 5000.0, 2400.0, 240).into_iter().min_by(|a, b| a.1.total_cmp(&b.1)).unwrap().0;
            let more = real[ours.round() as usize - 1].1 / best - 1.0;
            lost += more / f64::from(tries);
            worst = worst.max(more);
        }
        let waiting = 5000.0 / truth[0].mean() / best - 1.0;
        assert!(lost < 0.06 && waiting > 1.0, "{lost} more than the best on average, {worst} at worst, {waiting} for waiting");
    }

    #[test]
    fn a_spare_is_there_as_often_as_said() {
        // Hours are drawn one by one: a need comes by chance, takes one from the shelf, and a new one arrives `wait` days later.
        let (rate, wait, days) = (4.0 / 365.0, 45.0, 8_000_000.0); // About 88,000 needs, so chance moves the share by less than 0.002.
        let said = spare(rate * days, days, wait, 100.0, 0.2, 50.0);
        for keep in 1..4usize {
            let (mut luck, mut at, mut coming, mut there, mut all) = (Luck(keep as u64), 0.0, std::collections::VecDeque::new(), 0.0, 0.0);
            loop {
                at -= (1.0 - luck.next()).ln() / rate;
                if at > days { break }
                while coming.front().is_some_and(|&c| c <= at) { coming.pop_front(); }
                all += 1.0;
                if coming.len() < keep { there += 1.0 }
                coming.push_back(at + wait);
            }
            near(there / all, said[keep].0, 0.007);
        }
        assert!(said.windows(2).all(|w| w[1].0 > w[0].0 && w[1].1 <= w[0].1));
    }

    #[test]
    fn it_says_when_to_change_and_when_not_to() {
        let mut luck = Luck(3);
        let read = |places: Vec<Place>| places.iter().map(|p| json!({"hours": p.hours, "changes": p.changes.iter().map(|c| json!([c.0, c.1])).collect::<Vec<_>>()})).collect::<Vec<_>>();
        let slots = json!([{"id": "now", "hours": 0, "cost": 1500}, {"id": "gap", "hours": 60, "cost": 0}, {"id": "late", "hours": 600, "cost": 0}]);
        // By hand: 5 / 1500 x (1450 / 1500)^4 = 0.0029 an hour, so 16% in 60 hours, and that costs 4,500 more each time: about 720.
        let cheap = json!([{"id": "now", "hours": 0, "cost": 200}, {"id": "gap", "hours": 60, "cost": 0}]);
        let said = run(&json!({"parts": [
            {"id": 1, "places": read(made(&mut luck, 2, 9000.0, 5.0, 1500.0)), "planned": 1500, "broken": 6000, "running": [{"id": "old", "age": 1450, "week": 70, "slots": slots}, {"id": "new", "age": 100, "week": 70, "slots": slots}, {"id": "cheap", "age": 1450, "week": 70, "slots": cheap}]},
            {"id": 2, "places": read(made(&mut luck, 2, 9000.0, 1.0, 1500.0)), "planned": 1500, "broken": 6000, "running": [{"id": "old", "age": 1450, "week": 70, "slots": slots}]},
            {"id": 3, "places": [{"hours": 900, "changes": [[400, true]]}], "planned": 1, "broken": 2}]})).unwrap();
        let [wear, chance, few] = [0, 1, 2].map(|i| &said["parts"][i]);
        assert_eq!((&wear["state"], &chance["state"], &few["state"]), (&json!("wear"), &json!("chance"), &json!("few")));
        let at = wear["change"]["at"].as_f64().unwrap();
        assert!((700.0..1300.0).contains(&at), "{at}");
        assert_eq!(wear["running"][0]["slots"][0]["id"], json!("gap")); // The old one at the next gap, not in the middle of a job and not in two months.
        assert_eq!(wear["running"][2]["slots"][0]["id"], json!("now")); // Stopping for 200 is worth it.
        assert_eq!(wear["running"][1]["slots"][0]["id"], json!("late"));
        assert!(wear["running"][0]["week"].as_f64() > wear["running"][1]["week"].as_f64());
        assert!(chance["change"].is_null() && chance["running"][0]["slots"].as_array().unwrap().is_empty());
        assert!(few["half"].is_null());
    }
}

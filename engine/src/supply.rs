//! Supply chain: when each delivery will really come, what to order, when and from whom, and what waits for it.
//!
//! Nothing here asks a model. What a supplier did before says what it will do next, use in past weeks says what the next weeks
//! need, and both are drawn from as they were, with no assumption that they follow a bell curve. Every method counts by how close it
//! came on weeks that it hadn't seen, the stock for safety also covers how far the forecast itself may be off, and the plan as a whole
//! is tried on past weeks against the levels in use now.
//!
//! Methods: Croston's forecast for parts that move rarely (https://otexts.com/fpp3/counts.html) with the correction of Syntetos and
//! Boylan, the economic order quantity, and safety stock for changing demand and delivery times as the textbook has it
//! (https://www.spscommerce.com/community/articles/how-to-calculate-safety-stock-formulas-and-methods-that-fit-your-data), shown
//! beside what the drawn weeks and deliveries say.

use crate::base::days;
use crate::fair::{Kind, apart, compare};
use crate::signals::{Target, weigh};
use crate::stats::{Units, normal, wilson};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use std::sync::{Arc, Mutex};

const DRAWS: usize = 2000;
const REVIEW: f64 = 7.0; // Days. Someone looks at the plan once a week.
const NEW: usize = 8; // Weeks of use that a forecast needs.

struct Dice(u64);
impl Dice {
    fn roll(&mut self) -> f64 { self.0 ^= self.0 << 13; self.0 ^= self.0 >> 7; self.0 ^= self.0 << 17; (self.0 >> 11) as f64 / (1u64 << 53) as f64 }
    fn pick(&mut self, n: usize) -> usize { ((self.roll() * n as f64) as usize).min(n - 1) }
}

pub(crate) use crate::day::date;

/// A sum that starts from nought. An empty one of the standard library is "-0".
fn sum(v: impl Iterator<Item = f64>) -> f64 { v.fold(0.0, |a, b| a + b) }
fn num(v: &Value, k: &str) -> f64 { v[k].as_f64().unwrap_or(0.0) }
fn id(v: &Value, k: &str) -> i64 { v[k].as_i64().unwrap_or(0) }
fn list<'a>(v: &'a Value, k: &str) -> &'a [Value] { v[k].as_array().map_or(&[], Vec::as_slice) }
fn at(v: &Value, k: &str) -> Result<i64, String> { v[k].as_str().and_then(days).ok_or_else(|| format!("A date can't be read: {}", v[k])) }

/// The value that `share` of the sorted draws stay at or under.
fn quantile(sorted: &[f64], share: f64) -> f64 { sorted[((sorted.len() as f64 * share).ceil() as usize).clamp(1, sorted.len()) - 1] }

struct Line { id: i64, purchase: i64, supplier: i64, material: i64, quantity: f64, price: f64, day: i64, due: i64, good: f64, bad: f64, came: Option<i64>, open: bool }

/// How late a supplier's deliveries come. One with few deliveries borrows from all of them, and how much is what would have
/// foretold past deliveries best.
struct Delays { own: BTreeMap<i64, Vec<f64>>, all: Vec<f64>, trust: f64 }

impl Delays {
    /// From the deliveries that came on these days. Lines that came together are one delivery.
    fn read(lines: &[Line], from: i64, until: i64) -> Delays {
        let came: BTreeSet<(i64, i64, i64, i64)> = lines.iter().filter_map(|l| l.came.filter(|c| (from..=until).contains(c)).map(|c| (c, l.supplier, l.purchase, l.due))).collect();
        let mut held: BTreeMap<i64, Vec<(i64, f64)>> = BTreeMap::new(); // Which purchase, and how many days late.
        for (c, supplier, purchase, due) in came.iter().rev().take(3000).rev() { held.entry(*supplier).or_default().push((*purchase, (c - due) as f64)) }
        for v in held.values_mut() { let n = v.len(); if n > 200 { v.drain(..n - 200); } }
        let all: Vec<(i64, f64)> = held.values().flatten().copied().collect();
        let mut trust = 4.0;
        // Each purchase is left out in turn, from its supplier's past and from everybody's. The score is CRPS, how far a spread of
        // guesses is from what came, in days.
        let mut best = f64::INFINITY;
        for way in [0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 1e9] {
            let (mut sum, mut count) = (0.0, 0);
            for v in held.values() {
                for (out, came) in v.iter().step_by((v.len() / 12).max(1)) {
                    let mine: Vec<f64> = v.iter().filter(|x| x.0 != *out).map(|x| x.1).collect();
                    let rest: Vec<f64> = all.iter().step_by((all.len() / 150).max(1)).filter(|x| x.0 != *out).map(|x| x.1).collect();
                    if rest.is_empty() { continue }
                    let share = mine.len() as f64 / (mine.len() as f64 + way);
                    let mut guesses: Vec<(f64, f64)> = mine.iter().map(|x| (*x, share / mine.len() as f64)).collect();
                    guesses.extend(rest.iter().map(|x| (*x, (1.0 - share) / rest.len() as f64)));
                    sum += crps(&mut guesses, *came);
                    count += 1;
                }
            }
            if count > 0 && sum / f64::from(count) < best - 1e-9 { best = sum / f64::from(count); trust = way }
        }
        Delays { own: held.into_iter().map(|(k, v)| (k, v.into_iter().map(|x| x.1).collect())).collect(), all: all.into_iter().map(|x| x.1).collect(), trust }
    }

    fn of(&self, supplier: i64) -> &[f64] { self.own.get(&supplier).map_or(&[], Vec::as_slice) }
    /// One delay for this supplier.
    fn draw(&self, supplier: i64, dice: &mut Dice) -> f64 { self.one(self.of(supplier), &self.all, dice).unwrap_or(0.0) }
    fn one(&self, mine: &[f64], all: &[f64], dice: &mut Dice) -> Option<f64> {
        if all.is_empty() { return None }
        let share = mine.len() as f64 / (mine.len() as f64 + self.trust);
        Some(if !mine.is_empty() && dice.roll() < share { mine[dice.pick(mine.len())] } else { all[dice.pick(all.len())] })
    }
    /// Many delays, sorted, none shorter than the `passed` days that have gone by already. None if nobody was ever that late.
    fn many(&self, supplier: i64, passed: Option<f64>, dice: &mut Dice) -> Option<Vec<f64>> {
        let fits = |v: &[f64]| -> Vec<f64> { v.iter().copied().filter(|x| passed.is_none_or(|p| *x >= p)).collect() };
        let (mine, all) = (fits(self.of(supplier)), fits(&self.all));
        let mut out = (0..DRAWS).map(|_| self.one(&mine, &all, dice)).collect::<Option<Vec<f64>>>()?;
        out.sort_by(f64::total_cmp);
        Some(out)
    }
}

/// The continuous ranked probability score of weighted guesses.
fn crps(held: &mut [(f64, f64)], came: f64) -> f64 {
    held.sort_by(|a, b| a.0.total_cmp(&b.0));
    let (mut off, mut spread, mut below, mut sum) = (0.0, 0.0, 0.0, 0.0);
    for (x, w) in held.iter() { off += w * (x - came).abs(); spread += w * (x * below - sum); below += w; sum += w * x }
    off - spread
}

/// A straight line, or a wave of a year, through past weeks, the newest counting most. Its mean over the next `ahead` weeks.
fn drawn(weeks: &[f64], ahead: usize, half: f64, wave: bool) -> f64 {
    let n = weeks.len();
    let shape = |i: usize| if wave { let turn = i as f64 / 52.0 * std::f64::consts::TAU; [1.0, turn.sin(), turn.cos()] } else { [1.0, (i as f64 - n as f64) / 26.0, 0.0] };
    let (mut a, mut b, fade) = ([[0.0; 3]; 3], [0.0; 3], 0.5f64.powf(1.0 / half));
    let mut counts = 1.0;
    for i in (0..n).rev() {
        let x = shape(i);
        for r in 0..3 { b[r] += counts * x[r] * weeks[i]; for c in 0..3 { a[r][c] += counts * x[r] * x[c] } }
        counts *= fade;
    }
    for r in 1..3 { a[r][r] += a[0][0] * 0.02 } // A little pull towards no slope and no wave, so that few weeks don't make one up.
    for r in 0..3 {
        for below in r + 1..3 { let k = a[below][r] / a[r][r]; for c in r..3 { a[below][c] -= k * a[r][c] } b[below] -= k * b[r] }
    }
    let mut fit = [0.0; 3];
    for r in (0..3).rev() { fit[r] = (b[r] - (r + 1..3).map(|c| a[r][c] * fit[c]).sum::<f64>()) / a[r][r] }
    ((n..n + ahead).map(|i| shape(i).iter().zip(fit).map(|(x, f)| x * f).sum::<f64>()).sum::<f64>() / ahead as f64).max(0.0)
}

/// What a week needs over the next `ahead` weeks, on average, by each method.
fn guess(way: usize, weeks: &[f64], ahead: usize) -> f64 {
    let n = weeks.len();
    let mean = |v: &[f64]| v.iter().sum::<f64>() / v.len() as f64;
    match way {
        1 => weeks[n - 1],
        2 => weeks.iter().skip(1).fold(mean(&weeks[..n.min(4)]), |s, x| s + 0.2 * (x - s)),
        3 => {
            let (mut size, mut gap, mut since, mut any) = (0.0, 1.0, 0.0, false);
            for x in weeks {
                since += 1.0;
                if *x > 0.0 { if any { size += 0.1 * (x - size); gap += 0.1 * (since - gap) } else { (size, gap, any) = (*x, since, true) } since = 0.0 }
            }
            if any { 0.95 * size / gap } else { 0.0 }
        }
        4 if n >= 52 => mean(&weeks[n - 52..(n - 52 + ahead).min(n)]),
        5 => drawn(weeks, ahead, 30.0, false),
        6 if n >= 52 => drawn(weeks, ahead, 200.0, true),
        4 | 7 => mean(weeks),
        _ => mean(&weeks[n.saturating_sub(13)..]),
    }
}
const MANY: usize = 8;
const FADE: f64 = 0.95; // What a miss counts beside one that is a week newer.
const WAYS: [&str; MANY] = ["The mean of the last 13 weeks", "The same as last week", "Exponential smoothing", "Croston, for parts that move rarely", "The same weeks a year ago", "Its trend", "The time of year", "The mean of all weeks"];

/// `off` is the error as a share of what was used, and `plain` that of repeating last week, on the same weeks. `way` is the method that
/// counts most, and `unsure` how far a week's mean may be from the forecast, as a standard deviation.
/// `misses` are its errors on past stretches, the newest last. `other` is what another forecaster says instead: for the next weeks and
/// for the next half year, how much they may need together, from little to much and each as likely as the next.
#[derive(Clone)]
struct Forecast { week: f64, way: usize, off: Option<f64>, plain: Option<f64>, tested: usize, ahead: usize, counts: [f64; MANY], unsure: f64, misses: Vec<f64>, other: Option<[(f64, Vec<f64>); 2]> }

impl Forecast {
    fn at(&self, weeks: &[f64]) -> f64 { self.counts.iter().enumerate().filter(|(_, c)| **c > 0.0).map(|(way, c)| c * guess(way, weeks, self.ahead)).sum() }
    /// What a week may really need: the forecast, and how far it may be off.
    fn draw(&self, dice: &mut Dice) -> f64 { (self.week + self.unsure * (-2.0 * (1.0 - dice.roll()).ln()).sqrt() * (dice.roll() * std::f64::consts::TAU).cos()).max(0.0) }
    /// The use over so many days.
    fn over(&self, weeks: &[f64], days: f64, dice: &mut Dice) -> f64 {
        match &self.other { Some(both) => until(both, dice.pick(GUESSES), days), None => used(weeks, self.draw(dice), days, dice) }
    }
    /// The use of each day from now on. Another forecaster says how much a stretch needs, and not which day.
    fn daily<'a>(&'a self, weeks: &'a [f64], dice: &mut Dice) -> impl Fn(usize) -> f64 + 'a {
        let (at, pick) = (dice.pick(weeks.len()), dice.pick(GUESSES));
        let shift = if self.other.is_some() { 0.0 } else { self.draw(dice) / (sum(weeks.iter().copied()) / weeks.len() as f64).max(1e-9) };
        move |day| match &self.other { Some(both) => until(both, pick, day as f64 + 1.0) - until(both, pick, day as f64), None => shift / 7.0 * weeks[(at + day / 7) % weeks.len()] }
    }
}

/// What is used within so many days, by one of the guesses about a stretch and a longer one. Between them it goes evenly.
fn until([(near, few), (far, many)]: &[(f64, Vec<f64>); 2], pick: usize, days: f64) -> f64 {
    let (weeks, a) = (days / 7.0, few[pick]);
    if weeks <= *near { a * weeks / near } else { a + (many[pick] - a).max(0.0) * (weeks - near) / (far - near) }
}

/// Another forecaster, who is asked only if the owner wants that. What isn't said yet is asked for, and the plan does without it.
/// It speaks for the materials that cost most, and only if it came closer than the forecast here, on the same past weeks of them all.
#[derive(Default)]
struct Other { said: BTreeMap<Ask, Vec<f64>>, asks: Mutex<BTreeSet<Ask>>, whom: BTreeSet<i64>, closer: Vec<bool>, off: BTreeMap<i64, Offs>, whole: (f64, f64, usize) }
/// A material, how many of its weeks are known, for how many weeks to come, and how many guesses.
type Ask = (i64, usize, usize, usize);
/// How far off the other one, the forecast here and repeating last week were, and what was used.
type Offs = ([f64; 3], f64, usize);
const WHOM: usize = 300;
const GUESSES: usize = 100;
const LOOKS: usize = 26; // Past stretches for each material.
const FAR: usize = 26; // Weeks.

impl Other {
    fn look(&self, ask: Ask) -> Option<&Vec<f64>> {
        if !self.whom.contains(&ask.0) { return None }
        let found = self.said.get(&ask);
        if found.is_none() { self.asks.lock().expect("no plan stopped halfway").insert(ask); }
        found
    }
    /// What it says, if so many weeks ago it was known to be closer.
    fn trusted(&self, ask: Ask, ago: usize) -> Option<&Vec<f64>> { self.look(ask).filter(|_| self.closer.get(ago) == Some(&true)) }
    /// `held` has each material's weeks and forecast, and `worth` is what the use of one costs.
    fn read(given: &Value, held: &[(i64, Vec<f64>, usize, Forecast)], worth: &dyn Fn(i64) -> f64) -> Other {
        let mut other = Other::default();
        if given["other"].is_null() { return other }
        for x in list(given, "other") {
            let mut all: Vec<f64> = list(x, "said").iter().filter_map(Value::as_f64).filter(|v| v.is_finite() && *v >= 0.0).collect();
            let ask = (id(x, "id"), id(x, "weeks") as usize, id(x, "ahead") as usize, all.len());
            if all.is_empty() || all.len() != list(x, "said").len() { continue }
            all.sort_by(f64::total_cmp);
            other.said.insert(ask, all);
        }
        let mut most: Vec<(f64, i64)> = held.iter().map(|h| (h.1.iter().rev().take(52).sum::<f64>() * worth(h.0), h.0)).collect();
        most.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
        other.whom = most.iter().take(WHOM).map(|m| m.1).collect();
        let long = held.iter().map(|h| h.1.len()).max().unwrap_or(0);
        let mut known = vec![(0.0, 0.0, 0); long + 1]; // By how many weeks ago the end of a stretch was: both errors, and how many.
        for (mid, weeks, ahead, f) in held.iter().filter(|h| other.whom.contains(&h.0)) {
            let (n, first) = (weeks.len(), (weeks.len() + 1).saturating_sub(ahead + f.misses.len()));
            let mut offs: Offs = Default::default();
            for i in f.misses.len().saturating_sub(LOOKS)..f.misses.len() {
                let t = first + i;
                let Some(said) = other.look((*mid, t, *ahead, 1)) else { continue };
                let truth = sum(weeks[t..t + ahead].iter().copied());
                let usual = (sum(weeks[..t].iter().copied()) / t as f64 * *ahead as f64).max(1e-9);
                let off = [(said[0] - truth).abs(), f.misses[i].abs(), (weeks[t - 1] * *ahead as f64 - truth).abs()];
                let k = &mut known[n - t - ahead];
                *k = (k.0 + off[0] / usual, k.1 + off[1] / usual, k.2 + 1);
                offs = (std::array::from_fn(|j| offs.0[j] + off[j]), offs.1 + truth, offs.2 + 1);
            }
            if offs.2 > 0 { other.off.insert(*mid, offs); }
        }
        for ago in (0..long).rev() { known[ago] = (known[ago].0 + known[ago + 1].0, known[ago].1 + known[ago + 1].1, known[ago].2 + known[ago + 1].2) }
        other.whole = known[0];
        other.closer = known.iter().map(|k| k.2 >= NEW && k.0 < k.1).collect();
        other
    }
}

/// Every method foretells past weeks that it hadn't seen, and counts by how close it came. No single one is right for every part, and
/// together they miss by less than the best of them picked by the past. Newer misses count more. With few weeks to go by, smoothing
/// counts most.
fn forecast(weeks: &[f64], ahead: usize) -> Forecast {
    let n = weeks.len();
    let ways: Vec<usize> = (0..MANY).filter(|w| n >= [0, 0, 0, 0, 104, 26, 78, 0][*w]).collect();
    let points: Vec<usize> = ((n / 2).max(NEW)..(n + 1).saturating_sub(ahead)).collect();
    let truth: Vec<f64> = points.iter().map(|&t| weeks[t..t + ahead].iter().sum()).collect();
    let said: Vec<[f64; MANY]> = points.iter().map(|&t| { let mut all = [0.0; MANY]; for &w in &ways { all[w] = guess(w, &weeks[..t], ahead) * ahead as f64 } all }).collect();
    // How much each counts after so many errors, given as sums.
    let counts = |errors: &[f64; MANY], seen: usize| -> [f64; MANY] {
        let (mut out, trust) = ([0.0; MANY], (seen as f64 / (2 * ahead) as f64).min(1.0));
        if seen < 6 { out[0] = trust } else {
            let least = ways.iter().map(|&w| errors[w]).fold(f64::INFINITY, f64::min) + 1e-9;
            for &w in &ways { out[w] = (least / (errors[w] + 1e-9)).powi(3) }
            let all = sum(out.iter().copied()) / trust;
            for x in &mut out { *x /= all }
        }
        out[2] += 1.0 - trust;
        out
    };
    // What the mix would have said on each of these days, from the errors that were known by then.
    let (mut errors, mut misses) = ([0.0; MANY], Vec::with_capacity(points.len()));
    for i in 0..points.len() {
        if i >= ahead { for &w in &ways { errors[w] = errors[w] * FADE + (said[i - ahead][w] - truth[i - ahead]).abs() } }
        let by = counts(&errors, (i + 1).saturating_sub(ahead));
        misses.push(truth[i] - by.iter().zip(&said[i]).map(|(c, s)| c * s).sum::<f64>());
    }
    let whole: [f64; MANY] = std::array::from_fn(|w| said.iter().zip(&truth).fold(0.0, |e, (s, t)| e * FADE + (s[w] - t).abs()));
    let mean = |v: &mut dyn Iterator<Item = f64>, many: usize| v.sum::<f64>() / many.max(1) as f64;
    let mut f = Forecast { week: 0.0, way: 0, off: None, plain: None, tested: 0, ahead, counts: counts(&whole, points.len()), unsure: 0.0, misses: Vec::new(), other: None };
    f.way = (0..MANY).fold(0, |best, w| if f.counts[w] > f.counts[best] { w } else { best });
    f.week = f.at(weeks);
    let recent = &weeks[n.saturating_sub(26)..];
    let middle = mean(&mut recent.iter().copied(), recent.len());
    // A mean of few weeks is off by chance alone, and by more where past forecasts missed by more than weeks differ.
    let mut unsure = mean(&mut recent.iter().map(|x| (x - middle).powi(2)), recent.len()) / recent.len() as f64;
    if points.len() >= 6 {
        let used = mean(&mut truth.iter().copied(), truth.len());
        if used > 0.0 { f.off = Some(mean(&mut misses.iter().map(|x| x.abs()), misses.len()) / used); f.plain = Some(mean(&mut said.iter().zip(&truth).map(|(s, t)| (s[1] - t).abs()), points.len()) / used) }
        f.tested = points.len();
        let level = mean(&mut weeks.iter().copied(), n).max(1e-9);
        let stretch = mean(&mut (0..n).map(|i| ((0..ahead).map(|k| weeks[(i + k) % n]).sum::<f64>() - level * ahead as f64).powi(2)), n) * (f.week / level).powi(2);
        unsure += (mean(&mut misses.iter().map(|x| x * x), misses.len()) - stretch).max(0.0) / (2 * ahead * ahead) as f64; // Half, since part of a miss is weeks that differ.
    }
    f.unsure = unsure.sqrt();
    f.misses = misses;
    f
}

/// Use over so many days, taken from a stretch of past weeks as they followed each other, and moved to the level of the forecast.
fn used(weeks: &[f64], level: f64, over: f64, dice: &mut Dice) -> f64 {
    let (n, mut left, mut at, mut sum) = (weeks.len(), over / 7.0, dice.pick(weeks.len()), 0.0);
    let shift = level / (weeks.iter().sum::<f64>() / n as f64).max(1e-9);
    while left > 0.0 { sum += weeks[at % n] * left.min(1.0); left -= 1.0; at += 1 }
    sum * shift
}

/// How sure the plan could be, for the price of each step.
const RUNGS: [f64; 5] = [0.8, 0.9, 0.95, 0.98, 0.99];
/// What one material adds to the figures of the whole company.
#[derive(Default)]
struct Sums { value: f64, daily: f64, wrong: f64, total: f64, rungs: [f64; 5], span: usize, tried: Option<([f64; 2], [f64; 2])> }
struct Plan { point: f64, mean: f64, amount: f64, eoq: f64, books: f64, need: Vec<f64> }

/// Sums of parts of a week miss whole pieces by less than this.
const TINY: f64 = 1e-6;
/// The level to order at and how much. `committed` is what planned work takes in that time, if that is more.
fn plan(weeks: &[f64], f: &Forecast, lead: f64, late: &dyn Fn(&mut Dice) -> f64, offer: (f64, f64, f64), rates: (f64, f64, f64), committed: f64, draws: usize, dice: &mut Dice) -> Plan {
    let ((price, least, pack), (service, holding, placing), level) = (offer, rates, f.week);
    let mut need: Vec<f64> = Vec::with_capacity(draws);
    let mut spans: Vec<f64> = Vec::with_capacity(draws);
    for _ in 0..draws {
        let span = (lead + late(dice)).max(0.0) + REVIEW;
        spans.push(span / 7.0);
        need.push(f.over(weeks, span, dice).max(committed));
    }
    let middle = need.iter().sum::<f64>() / draws as f64;
    need.sort_by(f64::total_cmp);
    let year = level * 52.0;
    let eoq = if year > 0.0 && price > 0.0 && holding > 0.0 { (2.0 * placing * year / (holding * price)).sqrt() } else { least };
    let amount = up(eoq.min((level * 26.0).max(1.0)), least, pack);
    // The textbook: z · √(L·σd² + d²·σL²).
    let spread = |v: &[f64]| { let m = v.iter().sum::<f64>() / v.len() as f64; (m, v.iter().map(|x| (x - m).powi(2)).sum::<f64>() / v.len() as f64) };
    let ((d, vd), (l, vl)) = (spread(weeks), spread(&spans));
    let k = level / d.max(1e-9);
    Plan { point: ((quantile(&need, service) - TINY).ceil() - 1.0).max(0.0), mean: middle, amount, eoq, books: level * l + normal(service) * (l * vd * k * k + level * level * vl).sqrt(), need }
}

/// What a supplier asks for one material.
#[derive(Clone, Copy)]
struct Offer { supplier: i64, price: f64, days: f64, least: f64, pack: f64 }

/// How many weeks a forecast has to cover: until an order that is placed now is there, and the plan is looked at again.
fn covers(offers: &[Offer]) -> usize {
    let soonest = offers.iter().map(|o| o.days).fold(f64::INFINITY, f64::min);
    if soonest.is_finite() { ((soonest + REVIEW) / 7.0).round().clamp(1.0, 12.0) as usize } else { 4 }
}

/// Every supplier that sells it, the best first: by what a year with it costs, which is the goods, placing orders, and the stock that
/// its delays call for. `lift` is by which factor early signals change the forecast, and `other` what another forecaster says about so
/// many weeks, if that is to be believed.
fn choose(weeks: &[f64], offers: &[Offer], delays: &Delays, rates: (f64, f64, f64), committed: &dyn Fn(f64) -> f64, draws: usize, lift: f64, other: &dyn Fn(usize) -> Option<Vec<f64>>, dice: &mut Dice) -> (Forecast, usize, Vec<(f64, Offer, Plan)>) {
    let ahead = covers(offers);
    let said = |ahead: usize| {
        let both = [ahead, FAR].map(|a| (a as f64, other(a).unwrap_or_default().into_iter().map(|x| x * lift).collect::<Vec<_>>()));
        both.iter().all(|b| b.1.len() == GUESSES).then_some(both)
    };
    let mut f = forecast(weeks, ahead);
    f.week *= lift;
    f.unsure *= lift;
    f.other = said(ahead);
    if let Some([(ahead, all), _]) = &f.other { f.week = sum(all.iter().copied()) / all.len() as f64 / ahead }
    let year = f.week * 52.0;
    let mut ways: Vec<(f64, Offer, Plan)> = offers.iter().map(|o| {
        let f = Forecast { other: said(covers(&[*o])).filter(|_| f.other.is_some()), ..f.clone() }; // Each supplier takes another time.
        let p = plan(weeks, &f, o.days, &|d| delays.draw(o.supplier, d), (o.price, o.least, o.pack), rates, committed(o.days + REVIEW), draws, dice);
        (year * o.price + rates.2 * year / p.amount + rates.1 * o.price * (p.amount / 2.0 + (p.point - p.mean).max(0.0)), *o, p)
    }).collect();
    ways.sort_by(|a, b| a.0.total_cmp(&b.0));
    if let (Some(_), Some((_, o, _))) = (&f.other, ways.first()) { f.other = said(covers(&[*o])).or(f.other) }
    (f, ahead, ways)
}

const YEAR: usize = 365;
/// When to order: the first day on which an order would help and the one a week later would come too late. The days that count are those
/// from the arrival of an order placed that day to the arrival of one placed a week later. What is missing before, no order can change,
/// and it is reported as running out. `short` is what would be missing by then, and `until` what is needed until a later delivery takes over.
struct Moment { first: Option<usize>, short: f64, until: f64 }

/// Day by day, with each delivery counted from the day it comes. `coming` holds the days that a delivery may take, and how much it
/// brings. `work` is what planned work takes, and in how many days it is due.
fn moment(stock: f64, weeks: &[f64], f: &Forecast, lead: f64, late: &dyn Fn(&mut Dice) -> f64, coming: &[(Vec<f64>, f64)], work: &[(i64, f64)], service: f64, dice: &mut Dice) -> Moment {
    const TIMES: usize = 1000;
    let week = REVIEW as usize;
    let (mut missed, mut short, mut until) = (vec![0usize; YEAR + 1], Vec::with_capacity(TIMES), Vec::with_capacity(TIMES));
    let mut gap: Vec<f64> = Vec::new(); // What is missing at the end of each day.
    for _ in 0..TIMES {
        let here = (lead + late(dice)).max(0.0).ceil() as usize;
        let needs = f.daily(weeks, dice);
        let mut come: Vec<(usize, f64)> = coming.iter().map(|(when, left)| (when[dice.pick(when.len())].max(0.0) as usize, *left)).collect();
        come.sort_by_key(|c| c.0);
        let (mut use_, mut planned, mut got, mut next, mut job) = (0.0, 0.0, 0.0, 0, 0);
        gap.clear();
        for day in 0..=YEAR + here + week {
            while next < come.len() && come[next].0 <= day { got += come[next].1; next += 1 }
            while job < work.len() && work[job].0 <= day as i64 { planned += work[job].1; job += 1 }
            use_ += needs(day);
            gap.push(f64::max(use_, planned) - got - stock);
        }
        let most = |from: usize, to: usize| gap[from.min(gap.len() - 1)..to.min(gap.len())].iter().copied().fold(f64::NEG_INFINITY, f64::max);
        for (day, m) in missed.iter_mut().enumerate() { if most(day + here, day + here + week) > TINY { *m += 1 } }
        short.push(most(here, here + week).max(0.0));
        until.push(come.iter().find(|c| c.0 >= here + week).map_or(f64::INFINITY, |c| most(here, c.0).max(0.0)));
    }
    short.sort_by(f64::total_cmp);
    until.sort_by(f64::total_cmp);
    Moment { first: missed.iter().position(|m| *m as f64 > (1.0 - service) * TIMES as f64), short: quantile(&short, service), until: quantile(&until, service) }
}

/// Whole packs, and never less than the supplier sells.
fn up(count: f64, least: f64, pack: f64) -> f64 { let pack = pack.max(1.0); ((count.max(least).max(1.0) / pack) - 1e-9).ceil() * pack }

struct Tried { short: f64, held: f64 }
/// What a rule says in one week: the level to order at, how much, how many days an order takes, and how late this week's comes.
struct Rule { point: f64, amount: f64, days: f64, late: f64 }

/// Go through past weeks with one rule for ordering, day by day. Someone looks once a week, and an order that takes no time is there
/// the same day. Everything that decides is known on that day.
fn replay(weeks: &[f64], from: usize, start: f64, rule: &dyn Fn(usize) -> Rule) -> Tried {
    let (mut stock, mut owed, mut due, mut out) = (start, 0.0, Vec::<(f64, f64)>::new(), Tried { short: 0.0, held: 0.0 });
    for t in from..weeks.len() {
        let mut short = false;
        for day in 0..7 {
            let now = (t * 7 + day) as f64;
            if day == 0 {
                let r = rule(t);
                let have = stock - owed + due.iter().map(|d| d.1).sum::<f64>();
                let lacks = r.point + 1.0 - have; // Pieces are whole, so ordering at 9 means that 10 is enough.
                if lacks > TINY {
                    let packs = (lacks / r.amount.max(1.0) - TINY).ceil().max(1.0);
                    due.push((now + (r.days + r.late).max(0.0), packs * r.amount));
                }
            }
            due.retain(|(when, count)| if *when <= now { stock += count; false } else { true });
            let need = weeks[t] / 7.0 + owed; // Work that couldn't start is late, not lost.
            owed = (need - stock).max(0.0);
            stock = (stock - need).max(0.0);
            short |= owed > TINY;
            out.held += stock / 7.0;
        }
        if short { out.short += 1.0 }
    }
    let n = (weeks.len() - from) as f64;
    Tried { short: out.short / n, held: out.held / n }
}

pub fn run(given: &Value) -> Result<Value, String> {
    let today = at(given, "today")?;
    let rates = (num(given, "service").clamp(0.5, 0.999), num(given, "holding").clamp(0.0, 2.0), num(given, "placing").max(0.0));
    let slip = num(given, "slip").clamp(0.0, 1.0); // What a week's delay costs, as a share of the order.
    let mut lines = Vec::new();
    for l in list(given, "lines") {
        let (quantity, mut good, mut came) = (num(l, "quantity"), 0.0, None);
        let mut arrivals: Vec<(i64, f64, f64)> = Vec::new();
        for a in list(l, "arrivals") { arrivals.push((at(a, "day")?, num(a, "good"), num(a, "bad"))) }
        arrivals.sort_by_key(|a| a.0);
        for a in &arrivals { good += a.1; if came.is_none() && good >= quantity - 1e-9 { came = Some(a.0) } }
        lines.push(Line { id: id(l, "id"), purchase: id(l, "purchase"), supplier: id(l, "supplier"), material: id(l, "material"), quantity, price: num(l, "price"), day: at(l, "day")?, due: at(l, "due")?, good, bad: arrivals.iter().map(|a| a.2).sum(), came, open: l["open"] == json!(true) && came.is_none() });
    }
    let delays = Delays::read(&lines, i64::MIN, today);
    let seed = |n: i64| Dice(0x9E37_79B9_7F4A_7C15 ^ (n as u64 + 1).wrapping_mul(0xD6E8_FEB8_6659_FD93));

    // Each delivery that is still to come.
    struct Coming { line: usize, left: f64, when: Vec<f64>, never: bool }
    let mut coming: Vec<Coming> = Vec::new();
    for (i, l) in lines.iter().enumerate().filter(|(_, l)| l.open) {
        let passed = (today >= l.due).then_some((today - l.due) as f64);
        let drawn = delays.many(l.supplier, passed, &mut seed(l.id));
        let known = !delays.all.is_empty();
        let when = drawn.clone().unwrap_or_else(|| vec![passed.filter(|p| *p > 0.0).map_or(0.0, |p| p + 7.0)]).iter().map(|d| (l.due as f64 + d).max(today as f64)).collect();
        coming.push(Coming { line: i, left: l.quantity - l.good, when, never: known && drawn.is_none() });
    }
    coming.sort_by(|a, b| quantile(&a.when, 0.5).total_cmp(&quantile(&b.when, 0.5)).then(lines[a.line].id.cmp(&lines[b.line].id)));

    // Weeks of use, the last one ending today.
    let mut uses: BTreeMap<i64, Vec<(i64, f64)>> = BTreeMap::new();
    for u in list(given, "uses") { uses.entry(id(u, "material")).or_default().push((at(u, "day")?, num(u, "quantity"))) }
    let weekly = |m: i64| -> Vec<f64> {
        let Some(all) = uses.get(&m) else { return Vec::new() };
        let first = all.iter().map(|u| u.0).min().unwrap_or(today);
        let n = (((today - first) / 7) as usize + 1).min(156);
        let mut out = vec![0.0; n];
        for (day, count) in all { let back = (today - day).div_euclid(7); if back >= 0 && (back as usize) < n { out[n - 1 - back as usize] += count } }
        if n > 1 && (today - first + 1) % 7 != 0 { out.remove(0); } // The first week isn't a whole one.
        out
    };

    // What planned work takes, the soonest first: from the shelf, then from the deliveries that come first.
    let materials = list(given, "materials");
    let mut shelf: BTreeMap<i64, f64> = materials.iter().map(|m| (id(m, "id"), num(m, "stock"))).collect();
    let mut left: Vec<f64> = coming.iter().map(|c| c.left).collect();
    let mut jobs: Vec<(&Value, i64)> = Vec::new();
    for j in list(given, "jobs") { jobs.push((j, at(j, "due")?)) }
    jobs.sort_by_key(|j| (j.1, id(j.0, "id")));
    let mut waits: Vec<(i64, i64, i64, f64, Vec<(usize, f64)>, f64)> = Vec::new(); // Job, due, material, short, from which deliveries, not ordered.
    let mut committed: BTreeMap<i64, Vec<(i64, f64)>> = BTreeMap::new();
    for (j, due) in &jobs {
        for p in list(j, "parts") {
            let (m, need) = (id(p, "material"), num(p, "quantity"));
            committed.entry(m).or_default().push((*due, need));
            let here = shelf.get(&m).copied().unwrap_or(0.0).min(need);
            shelf.entry(m).and_modify(|s| *s -= here);
            let mut short = need - here;
            if short <= 1e-9 { continue }
            let (all, mut from) = (short, Vec::new());
            for (k, c) in coming.iter().enumerate() {
                if lines[c.line].material != m || left[k] <= 0.0 { continue }
                let part = short.min(left[k]);
                left[k] -= part;
                short -= part;
                from.push((k, part));
                if short <= 1e-9 { break }
            }
            waits.push((id(j, "id"), *due, m, all, from, if short > 1e-9 { short } else { 0.0 }));
        }
    }
    let orders = list(given, "orders");
    let hanging = |job: i64| -> Vec<&Value> { orders.iter().filter(|o| list(o, "jobs").iter().any(|x| x.as_i64() == Some(job))).collect() };

    let arriving: Vec<Value> = coming.iter().enumerate().map(|(k, c)| {
        let l = &lines[c.line];
        let (low, mid, high) = (quantile(&c.when, 0.05), quantile(&c.when, 0.5), quantile(&c.when, 0.95));
        let held: Vec<&(i64, i64, i64, f64, Vec<(usize, f64)>, f64)> = waits.iter().filter(|w| w.4.iter().any(|f| f.0 == k)).collect();
        let mut seen: BTreeMap<i64, f64> = BTreeMap::new();
        let mut cost = 0.0;
        for w in &held {
            let weeks = c.when.iter().map(|x| (x - w.1 as f64).max(0.0) / 7.0).sum::<f64>() / c.when.len() as f64;
            for o in hanging(w.0) { if seen.insert(id(o, "order"), num(o, "total")).is_none() { cost += num(o, "total") * slip * weeks } }
        }
        json!({"line": l.id, "purchase": l.purchase, "supplier": l.supplier, "material": l.material, "left": c.left, "quantity": l.quantity, "value": c.left * l.price, "ordered": date(l.day), "due": date(l.due), "low": date(low as i64), "when": date(mid as i64), "high": date(high as i64),
            "late": c.when.iter().filter(|x| **x > l.due as f64).count() as f64 / c.when.len() as f64, "never": c.never, "known": !delays.all.is_empty(),
            "jobs": held.iter().map(|w| json!({"job": w.0, "due": date(w.1), "slips": c.when.iter().filter(|x| **x > w.1 as f64).count() as f64 / c.when.len() as f64})).collect::<Vec<_>>(), "orders": seen.keys().collect::<Vec<_>>(), "money": sum(seen.values().copied()), "cost": cost})
    }).collect();

    // Each material: how it moves, when it runs out, and what to order.
    let mut offers: BTreeMap<i64, Vec<&Value>> = BTreeMap::new();
    for o in list(given, "offers") { offers.entry(id(o, "material")).or_default().push(o) }
    let sells = |mid: i64| -> Vec<Offer> { offers.get(&mid).map_or(&[][..], Vec::as_slice).iter().map(|o| Offer { supplier: id(o, "supplier"), price: num(o, "price"), days: num(o, "days"), least: num(o, "least"), pack: num(o, "pack") }).collect() };
    let moves = |weeks: &[f64]| weeks.len() >= NEW && weeks.iter().any(|x| *x > 0.0);

    // Early signals change a forecast only if they made it closer on weeks that they hadn't seen.
    let held: Vec<(i64, Vec<f64>, usize, Forecast)> = if list(given, "signals").is_empty() && given["other"].is_null() { Vec::new() } else {
        materials.iter().map(|m| (id(m, "id"), weekly(id(m, "id")))).filter(|m| moves(&m.1)).map(|(mid, weeks)| { let ahead = covers(&sells(mid)); let f = forecast(&weeks, ahead); (mid, weeks, ahead, f) }).collect()
    };
    let costs: BTreeMap<i64, f64> = materials.iter().map(|m| (id(m, "id"), num(m, "cost"))).collect();
    let other = Other::read(given, &held, &|m| costs[&m]);
    let (signals, lifts) = if list(given, "signals").is_empty() { (Vec::new(), BTreeMap::new()) } else {
        let plain: Vec<Box<dyn Fn(&[f64]) -> f64 + '_>> = held.iter().map(|h| Box::new(|w: &[f64]| other.trusted((h.0, w.len(), h.2, 1), 0).map_or_else(|| h.3.at(w), |said| said[0] / h.2 as f64)) as Box<dyn Fn(&[f64]) -> f64 + '_>).collect();
        let targets: Vec<(i64, Target)> = held.iter().zip(&plain).map(|(h, plain)| (h.0, Target { weeks: &h.1, ahead: h.2, plain })).collect();
        let (shown, lifts) = weigh(list(given, "signals"), today, &targets);
        (shown, held.iter().zip(lifts).filter_map(|(h, l)| l.map(|l| (h.0, l))).collect::<BTreeMap<_, _>>())
    };
    let pasts: Mutex<BTreeMap<(i64, i64), Arc<Delays>>> = Mutex::default(); // How late suppliers were between two days.
    let one = |m: &Value| -> (Value, Sums) {
        let mut sums = Sums::default();
        let (mid, stock, weeks) = (id(m, "id"), num(m, "stock"), weekly(id(m, "id")));
        let mut dice = seed(mid ^ 0x5555);
        let mine: Vec<usize> = (0..coming.len()).filter(|&k| lines[coming[k].line].material == mid).collect();
        let ordered = sum(mine.iter().map(|&k| coming[k].left));
        let need = committed.get(&mid).map_or(0.0, |v| sum(v.iter().map(|x| x.1)));
        let missing = sum(waits.iter().filter(|w| w.2 == mid).map(|w| w.5));
        sums.value = stock * num(m, "cost");
        let mut out = json!({"id": mid, "stock": stock, "ordered": ordered, "needed": need, "missing": missing, "weeks": weeks.iter().rev().take(52).rev().collect::<Vec<_>>()});
        let (there, lift) = (sells(mid), lifts.get(&mid));
        if moves(&weeks) {
            let within = |lead: f64| committed.get(&mid).map_or(0.0, |v| v.iter().filter(|x| (x.0 - today) as f64 <= lead).map(|x| x.1).sum::<f64>());
            let (f, ahead, ways) = choose(&weeks, &there, &delays, rates, &within, DRAWS, lift.map_or(1.0, |l| l.0), &|ahead| other.trusted((mid, weeks.len(), ahead, GUESSES), 0).cloned(), &mut dice);
            sums.daily = f.week / 7.0 * num(m, "cost");
            let offs = other.off.get(&mid).filter(|o| f.other.is_some() && o.1 > 0.0).map(|o| (o.0.map(|x| x / o.1), o.2));
            if let Some(off) = offs.map(|o| o.0[0]).or(f.off) { let worth = weeks.iter().sum::<f64>() * num(m, "cost"); sums.wrong = off * worth; sums.total = worth }
            out["week"] = json!(f.week);
            if let Some((by, which)) = lift { out["signal"] = json!({"id": signals[*which]["id"], "lift": by}) }
            out["way"] = match offs {
                Some(([off, own, plain], tested)) => json!({"name": "Chronos", "off": off, "own": own, "plain": plain, "tested": tested, "ahead": ahead}),
                None => json!({"name": WAYS[f.way], "off": f.off, "plain": f.plain, "tested": f.tested, "ahead": ahead}),
            };
            // Day by day, with deliveries when they are likely to come.
            let level = f.week.max(1e-9);
            let mut ends: Vec<f64> = (0..500).map(|_| {
                let mut come: Vec<(f64, f64)> = mine.iter().filter(|&&k| !coming[k].never).map(|&k| (coming[k].when[dice.pick(coming[k].when.len())] - today as f64, coming[k].left)).collect();
                come.sort_by(|a, b| a.0.total_cmp(&b.0));
                let (mut have, mut next, needs) = (stock, 0, f.daily(&weeks, &mut dice));
                for day in 0..182 {
                    while next < come.len() && come[next].0 <= day as f64 { have += come[next].1; next += 1 }
                    have -= needs(day);
                    if have < 0.0 { return day as f64 }
                }
                182.0
            }).collect();
            ends.sort_by(f64::total_cmp);
            out["days"] = json!(if level > 1e-9 { stock / level * 7.0 } else { 0.0 });
            out["out"] = json!({"low": date(today + quantile(&ends, 0.05) as i64), "when": date(today + quantile(&ends, 0.5) as i64), "far": quantile(&ends, 0.5) >= 182.0, "never": quantile(&ends, 0.05) >= 182.0, "soon": ends.iter().filter(|x| **x <= 30.0).count() as f64 / ends.len() as f64});
            if let Some((cost, o, p)) = ways.first() {
                for (rung, share) in sums.rungs.iter_mut().zip(RUNGS) { *rung = (quantile(&p.need, share) - p.mean).max(0.0) * o.price }
                let there_by: Vec<(Vec<f64>, f64)> = mine.iter().filter(|&&k| !coming[k].never).map(|&k| (coming[k].when.iter().map(|w| w - today as f64).collect(), coming[k].left)).collect();
                let mut work: Vec<(i64, f64)> = committed.get(&mid).map_or(&[][..], Vec::as_slice).iter().map(|x| (x.0 - today, x.1)).collect();
                work.sort_by_key(|x| x.0);
                let when = moment(stock, &weeks, &f, o.days, &|d| delays.draw(o.supplier, d), &there_by, &work, rates.0, &mut dice);
                let now = when.first == Some(0) || there_by.is_empty() && stock <= p.point;
                let amount = if now { up(when.short.max(p.amount.min(when.until)), o.least, o.pack) } else { p.amount };
                let by = if now { 0 } else { when.first.map_or(((stock + ordered - p.point) / level * 7.0).clamp(YEAR as f64, 3650.0) as i64, |d| d as i64) };
                out["plan"] = json!({"supplier": o.supplier, "price": o.price, "point": p.point, "safety": (p.point - p.mean).max(0.0).round(), "books": p.books.ceil(), "amount": amount, "eoq": p.eoq.round(), "work": within(o.days + REVIEW), "now": now, "by": date(today + by), "cost": amount * o.price, "year": cost,
                    "others": ways[1..].iter().map(|(c, o, p)| json!({"supplier": o.supplier, "price": o.price, "more": c - cost, "point": p.point})).collect::<Vec<_>>()});
                // Would it have worked? The last 40 of 100 weeks, against the level in use now. Every four weeks the plan is made
                // anew from what was known on that day: the use, the deliveries and the orders until then, and what the suppliers
                // asked in them. Who had never sold it before counts only if nobody had, with the terms that are written down.
                let (n, cut) = (weeks.len(), weeks.len() * 3 / 5);
                if n >= 40 && weeks[cut..].iter().any(|x| *x > 0.0) {
                    let mut dice = seed(mid ^ 0xAAAA); // Its own, so that nothing of today changes what is drawn here.
                    let bought: Vec<&Line> = lines.iter().filter(|l| l.material == mid).collect();
                    let known = |from: i64, until: i64| pasts.lock().expect("no plan stopped halfway").entry((from, until)).or_insert_with(|| Arc::new(Delays::read(&lines, from, until))).clone();
                    let mut rules: Vec<(Offer, f64, f64, f64)> = Vec::new(); // From whom, the level, how much, and how much was usual.
                    for t in (cut..n).step_by(4) {
                        let that = today - 7 * (n - t) as i64;
                        let before: Vec<&&Line> = bought.iter().filter(|l| l.day <= that).collect();
                        let asked: Vec<Offer> = there.iter().filter_map(|o| before.iter().filter(|l| l.supplier == o.supplier && l.price > 0.0).max_by_key(|l| (l.day, l.id)).map(|l| Offer { price: l.price, days: (l.due - l.day) as f64, ..*o })).collect();
                        let (_, _, ways) = choose(&weeks[..t], if asked.is_empty() { &there } else { &asked }, &known(i64::MIN, that), rates, &|_| 0.0, 400, 1.0, &|ahead| other.trusted((mid, t, ahead, GUESSES), n - t).cloned(), &mut dice);
                        let Some((_, o, p)) = ways.into_iter().next() else { continue };
                        let mut usual: Vec<f64> = before.iter().map(|l| l.quantity).collect();
                        usual.sort_by(f64::total_cmp);
                        rules.push((o, p.point, p.amount, if usual.is_empty() { p.amount } else { quantile(&usual, 0.5) }));
                    }
                    let level = num(m, "reorder");
                    let start = (rules[0].1 + rules[0].2).max(level + rules[0].3);
                    // How late the order of a week comes is drawn from what really came in the 30 weeks until four weeks after it was
                    // promised, or from everything until then if those are fewer than ten. The rule hasn't seen the last part, and what
                    // came later still doesn't count.
                    let around: Vec<Arc<Delays>> = (cut..n).map(|t| {
                        let promised = today - 7 * (n - t) as i64 + rules[(t - cut) / 4].0.days as i64 / 7 * 7;
                        let until = (promised + 28).min(today);
                        let near = known(until - 210, until);
                        if near.all.len() < 10 { known(i64::MIN, until) } else { near }
                    }).collect();
                    let (mut a, mut b) = (Tried { short: 0.0, held: 0.0 }, Tried { short: 0.0, held: 0.0 });
                    const RUNS: usize = 40;
                    for _ in 0..RUNS {
                        let late: Vec<f64> = around.iter().enumerate().map(|(k, then)| then.draw(rules[k / 4].0.supplier, &mut dice)).collect();
                        let rule = |t: usize, new: bool| { let r = &rules[(t - cut) / 4]; Rule { point: if new { r.1 } else { level }, amount: if new { r.2 } else { r.3 }, days: r.0.days, late: late[t - cut] } };
                        let (x, y) = (replay(&weeks, cut, start, &|t| rule(t, false)), replay(&weeks, cut, start, &|t| rule(t, true)));
                        a.short += x.short / RUNS as f64; a.held += x.held / RUNS as f64; b.short += y.short / RUNS as f64; b.held += y.held / RUNS as f64;
                    }
                    let price = num(m, "cost");
                    sums.tried = Some(([a.short, b.short], [a.held * price, b.held * price]));
                    sums.span = n - cut;
                    out["tried"] = json!({"weeks": n - cut, "short": [a.short, b.short], "held": [a.held * price, b.held * price]});
                }
            }
        }
        (out, sums)
    };
    let many = std::thread::available_parallelism().map_or(1, usize::from).min(materials.len().max(1));
    let done: Vec<(Value, Sums)> = std::thread::scope(|s| {
        let parts: Vec<_> = materials.chunks(materials.len().div_ceil(many).max(1)).map(|part| s.spawn(|| part.iter().map(one).collect::<Vec<_>>())).collect();
        parts.into_iter().flat_map(|p| p.join().expect("a material is planned")).collect()
    });
    let (seen, sums): (Vec<Value>, Vec<Sums>) = done.into_iter().unzip();
    let of = |f: &dyn Fn(&Sums) -> f64| sum(sums.iter().map(f));
    let (value, daily, wrong, total) = (of(&|s| s.value), of(&|s| s.daily), of(&|s| s.wrong), of(&|s| s.total));
    let tried: Vec<_> = sums.iter().filter_map(|s| s.tried).collect();
    let pair = |f: &dyn Fn(&([f64; 2], [f64; 2])) -> f64| sum(tried.iter().map(f));

    // Each supplier against all the others. What one purchase promised for one day is one delivery, however many lines it has.
    let mut parts: BTreeMap<(i64, i64, i64), Vec<&Line>> = BTreeMap::new();
    for l in &lines { parts.entry((l.supplier, l.purchase, l.due)).or_default().push(l) }
    // From whom, and how many days late the last of it was.
    let judged: Vec<(i64, i64)> = parts.iter().filter(|((_, _, due), v)| *due < today || v.iter().all(|l| l.came.is_some())).map(|((s, _, due), v)| (*s, v.iter().map(|l| l.came.unwrap_or(today) - due).max().unwrap_or(0))).collect();
    let kept = |d: &&(i64, i64)| d.1 <= 0;
    let mut suppliers: Vec<(Value, (usize, usize, usize, usize))> = list(given, "suppliers").iter().map(|s| {
        let sid = id(s, "id");
        let mine: Vec<&(i64, i64)> = judged.iter().filter(|d| d.0 == sid).collect();
        let good = mine.iter().filter(|d| kept(d)).count();
        let others = judged.len() - mine.len();
        let theirs = judged.iter().filter(|d| d.0 != sid && kept(d)).count();
        let mut late: Vec<f64> = mine.iter().filter(|d| !kept(d)).map(|d| d.1 as f64).collect();
        late.sort_by(f64::total_cmp);
        let (got, bad) = lines.iter().filter(|l| l.supplier == sid).fold((0.0, 0.0), |a, l| (a.0 + l.good + l.bad, a.1 + l.bad));
        let year = |from: i64, to: i64| lines.iter().filter(move |l| l.supplier == sid && l.day > today - from && l.day <= today - to).collect::<Vec<_>>();
        // The same goods at the prices of half a year ago and now.
        let (now, then) = (year(183, 0), year(366, 183));
        let mean = |v: &[&Line], m: i64| { let (q, x) = v.iter().filter(|l| l.material == m && l.price > 0.0).fold((0.0, 0.0), |a, l| (a.0 + l.quantity, a.1 + l.quantity * l.price)); (q > 0.0).then(|| x / q) };
        let (mut a, mut b) = (0.0, 0.0);
        for l in now.iter().filter(|l| l.price > 0.0) { if let Some(old) = mean(&then, l.material) { a += l.quantity * l.price; b += l.quantity * old } }
        let range = (!mine.is_empty()).then(|| wilson(good as f64, mine.len() as f64));
        (json!({"id": sid, "of": mine.len(), "kept": good, "low": range.map(|r| r.0), "high": range.map(|r| r.1), "days": (!late.is_empty()).then(|| quantile(&late, 0.5)), "worst": late.last(), "bad": (got > 0.0).then(|| bad / got), "spend": sum(year(365, 0).iter().map(|l| l.quantity * l.price)),
            "price": (b > 0.0).then(|| a / b - 1.0), "open": lines.iter().filter(|l| l.supplier == sid && l.open).count(), "others": (others > 0).then(|| theirs as f64 / others as f64)}), (good, mine.len(), theirs, others))
    }).collect();
    let said = apart(&suppliers.iter().map(|s| s.1).collect::<Vec<_>>());
    for ((s, _), (p, says)) in suppliers.iter_mut().zip(said) { (s["p"], s["says"]) = (json!(p), json!(says)) }
    let all = judged.len();
    let good = judged.iter().filter(kept).count();
    let range = (all > 0).then(|| wilson(good as f64, all as f64));
    let count = tried.len().max(1) as f64;
    let units = Units::alone(tried.len());
    let less = |pick: &dyn Fn(&([f64; 2], [f64; 2])) -> f64| tried.iter().map(|t| -pick(t)).collect::<Vec<_>>();
    let gain = (tried.len() > 1).then(|| (compare(&less(&|t| t.0[0]), &[less(&|t| t.0[1])], &units, Kind::Amount).remove(0), compare(&less(&|t| t.1[0]), &[less(&|t| t.1[1])], &units, Kind::Amount).remove(0)));
    // What is still to be asked, each material with its weeks.
    let mut asks: BTreeMap<i64, Vec<[usize; 3]>> = BTreeMap::new();
    for (m, weeks, ahead, many) in other.asks.lock().expect("no plan stopped halfway").iter() { asks.entry(*m).or_default().push([*weeks, *ahead, *many]) }
    let (theirs, own, tested) = other.whole;
    Ok(json!({
        "asks": asks.iter().map(|(m, of)| json!({"id": m, "weeks": held.iter().find(|h| h.0 == *m).map(|h| &h.1), "of": of})).collect::<Vec<_>>(),
        "other": (tested > 0).then(|| json!({"used": other.closer.first() == Some(&true), "off": theirs / tested as f64, "own": own / tested as f64, "tested": tested, "materials": other.off.len()})),
        "arriving": arriving, "materials": seen, "signals": signals, "suppliers": suppliers.into_iter().map(|s| s.0).collect::<Vec<_>>(), "trust": delays.trust,
        "waits": waits.iter().map(|(job, due, m, short, from, missing)| json!({"job": job, "due": date(*due), "material": m, "short": short, "lines": from.iter().map(|(k, q)| json!({"line": lines[coming[*k].line].id, "quantity": q})).collect::<Vec<_>>(), "missing": missing,
            "orders": hanging(*job).iter().map(|o| o["order"].clone()).collect::<Vec<_>>(), "money": sum(hanging(*job).iter().map(|o| num(o, "total")))})).collect::<Vec<_>>(),
        "figures": {"kept": good, "of": all, "low": range.map(|r| r.0), "high": range.map(|r| r.1), "stock": value, "days": (daily > 0.0).then(|| value / daily), "off": (total > 0.0).then(|| wrong / total), "rungs": RUNGS.iter().enumerate().map(|(i, r)| json!([r, of(&|s| s.rungs[i])])).collect::<Vec<_>>()},
        "tried": (!tried.is_empty()).then(|| json!({"materials": tried.len(), "weeks": sums.iter().map(|s| s.span).max(), "short": [pair(&|t| t.0[0]) / count, pair(&|t| t.0[1]) / count], "held": [pair(&|t| t.1[0]), pair(&|t| t.1[1])],
            "sure": gain.map(|(s, h)| json!({"short": [s.low, s.high, s.p], "held": [h.low * count, h.high * count, h.p]}))})),
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dates_come_back() {
        for (day, text) in [(0, "1970-01-01"), (19_782, "2024-02-29"), (20_819, "2027-01-01"), (-1, "1969-12-31")] { assert_eq!(date(day), text); assert_eq!(days(text), Some(day)) }
    }

    #[test]
    fn crps_is_the_distance_for_one_guess_and_the_known_value_for_two() {
        assert!((crps(&mut [(3.0, 1.0)], 5.0) - 2.0).abs() < 1e-12);
        assert!((crps(&mut [(0.0, 0.5), (1.0, 0.5)], 0.0) - 0.25).abs() < 1e-12); // Half the mean distance, less a quarter of the spread.
    }

    #[test]
    fn croston_and_the_mean_as_in_the_book() {
        // Demand of 6 each third week: 6 / 3 a week, less the bias of one twentieth.
        let weeks: Vec<f64> = (0..60).map(|i| if i % 3 == 2 { 6.0 } else { 0.0 }).collect();
        assert!((guess(3, &weeks, 1) - 1.9).abs() < 1e-9);
        assert_eq!((guess(1, &[1.0, 4.0], 1), guess(0, &[1.0, 3.0], 1)), (4.0, 2.0));
    }

    #[test]
    fn the_level_matches_the_textbook_where_the_textbook_holds() {
        // Bell-shaped weeks that don't depend on each other, and a delivery that is always on time.
        let mut d = Dice(7);
        let weeks: Vec<f64> = (0..156).map(|_| 100.0 + 12.0 * ((0..12).map(|_| d.roll()).sum::<f64>() - 6.0)).collect();
        let sure = |week: f64| Forecast { week, way: 0, off: None, plain: None, tested: 0, ahead: 4, counts: [0.0; MANY], unsure: 0.0, misses: Vec::new(), other: None };
        let p = plan(&weeks, &sure(100.0), 21.0, &|_| 0.0, (10.0, 1.0, 1.0), (0.95, 0.2, 60.0), 0.0, 4000, &mut Dice(9));
        assert!((p.mean - 400.0).abs() < 5.0 && (p.point - p.books).abs() < 8.0, "{} {}", p.point, p.books);
        assert!((p.eoq - (2.0f64 * 60.0 * 5200.0 / 2.0).sqrt()).abs() < 1e-9);
        // A supplier that is sometimes three weeks late calls for more.
        let late = plan(&weeks, &sure(100.0), 21.0, &|d| if d.roll() < 0.3 { 21.0 } else { 0.0 }, (10.0, 1.0, 1.0), (0.95, 0.2, 60.0), 0.0, 4000, &mut Dice(9));
        assert!(late.point > p.point + 200.0);
    }

    #[test]
    fn packs_and_least_amounts() { assert_eq!([up(0.0, 1.0, 1.0), up(101.0, 50.0, 25.0), up(10.0, 50.0, 20.0), up(75.0, 0.0, 25.0)], [1.0, 125.0, 60.0, 75.0]) }

    fn line(n: i64, supplier: i64, day: i64, due: i64, came: Option<i64>) -> Value {
        json!({"id": n, "purchase": n, "supplier": supplier, "material": 1, "quantity": 100, "price": 200, "day": date(day), "due": date(due), "open": came.is_none(), "arrivals": came.map(|c| vec![json!({"day": date(c), "good": 100, "bad": 0})]).unwrap_or_default()})
    }

    fn company() -> Value {
        let t = 20_819;
        let mut lines: Vec<Value> = (0..40).map(|i| line(i + 1, 1, t - 400 + i * 9, t - 380 + i * 9, Some(t - 380 + i * 9 + if i % 10 == 0 { 2 } else { 0 }))).collect(); // Nearly always on time
        lines.extend((0..40).map(|i| line(i + 100, 2, t - 400 + i * 9, t - 380 + i * 9, Some(t - 380 + i * 9 + if i % 2 == 0 { 14 } else { -1 })))); // Two weeks late, half the time
        lines.push(line(900, 2, t - 20, t - 3, None));
        json!({"today": date(t), "service": 0.95, "holding": 0.2, "placing": 600, "slip": 0.01, "suppliers": [{"id": 1}, {"id": 2}, {"id": 3}], "materials": [{"id": 1, "stock": 30, "reorder": 10, "cost": 200}, {"id": 2, "stock": 5, "reorder": 1, "cost": 100}],
            "offers": [{"supplier": 1, "material": 1, "price": 200.2, "days": 20, "least": 10, "pack": 10}, {"supplier": 2, "material": 1, "price": 200, "days": 20, "least": 10, "pack": 10}],
            "lines": lines, "uses": (0..400).step_by(4).map(|i| json!({"material": 1, "day": date(t - i), "quantity": 8 + i % 3})).collect::<Vec<_>>(),
            "jobs": [{"id": 7, "due": date(t + 2), "parts": [{"material": 1, "quantity": 50}, {"material": 2, "quantity": 9}]}, {"id": 8, "due": date(t + 40), "parts": [{"material": 1, "quantity": 90}]}],
            "orders": [{"order": 55, "total": 10000, "jobs": [7]}]})
    }

    #[test]
    fn a_whole_company_is_planned() {
        let said = run(&company()).unwrap();
        let s = |i: usize| &said["suppliers"][i];
        assert_eq!((&s(0)["says"], &s(1)["says"], &s(2)["says"], &s(2)["low"]), (&json!("better"), &json!("worse"), &json!("unclear"), &Value::Null));
        assert_eq!((&s(0)["kept"], &s(0)["of"], &s(1)["kept"], &s(1)["of"], &s(1)["days"]), (&json!(36), &json!(40), &json!(20), &json!(41), &json!(14.0)));
        // Three days over, and this supplier is two weeks late when it is late.
        let a = &said["arriving"][0];
        assert_eq!((&a["when"], &a["late"], &a["never"], &a["money"], &a["orders"]), (&json!(date(20_819 - 3 + 14)), &json!(1.0), &json!(false), &json!(10000.0), &json!([55])));
        assert!((num(a, "cost") - 10000.0 * 0.01 * 9.0 / 7.0).abs() < 1e-6);
        // 30 on the shelf and 100 on the way, for 50 and then 90: the second one lacks 10.
        let w = said["waits"].as_array().unwrap();
        assert_eq!((id(&w[0], "job"), num(&w[0], "short"), num(&w[0], "missing")), (7, 20.0, 0.0));
        assert_eq!((id(&w[1], "material"), num(&w[1], "missing")), (2, 4.0));
        assert_eq!((id(&w[2], "job"), num(&w[2], "missing")), (8, 10.0));
        // The reliable supplier may cost a little more, since it needs less on the shelf.
        let p = &said["materials"][0]["plan"];
        // What the second one lacks has to be ordered 20 days and the week between two looks before it, and not today already.
        assert_eq!((&p["supplier"], &p["now"]), (&json!(1), &json!(false)), "{p}");
        assert!((10..=13).contains(&(days(p["by"].as_str().unwrap()).unwrap() - 20_819)), "{p}");
        assert!(num(&p["others"][0], "more") > 0.0 && num(&p["others"][0], "point") > num(p, "point"));
        assert_eq!(num(p, "amount") % 10.0, 0.0);
        // The level of 10 in use now runs dry. The plan doesn't.
        let t = &said["tried"];
        assert!(num(&json!({"x": t["short"][0]}), "x") > 0.1 && num(&json!({"x": t["short"][1]}), "x") < 0.05, "{t}");
        assert!(said["materials"][1]["plan"].is_null()); // Nothing is known about how it moves.
    }

    /// One material that costs 1.00, of which ten a week are used, and a supplier that needs a week.
    fn plain(weeks: i64) -> Value {
        json!({"today": date(20_809), "service": 0.95, "holding": 0.2, "placing": 0, "slip": 0, "suppliers": [{"id": 1}], "materials": [{"id": 1, "stock": 0, "reorder": 0, "cost": 100}],
            "offers": [{"supplier": 1, "material": 1, "price": 100, "days": 7, "least": 1, "pack": 1}], "lines": [], "uses": (0..weeks).map(|i| json!({"material": 1, "day": date(20_803 - 7 * i), "quantity": 10})).collect::<Vec<_>>()})
    }
    fn bought(n: i64, purchase: i64, supplier: i64, count: i64, day: i64, due: i64, came: Option<i64>) -> Value {
        json!({"id": n, "purchase": purchase, "supplier": supplier, "material": 1, "quantity": count, "price": 100, "day": date(day), "due": date(due), "open": came.is_none(), "arrivals": came.map(|c| vec![json!({"day": date(c), "good": count, "bad": 0})]).unwrap_or_default()})
    }

    #[test]
    fn the_past_is_tried_without_knowing_the_future() {
        let t = 20_809;
        let tried = |more: Vec<Value>| {
            let mut c = plain(40);
            let mut lines: Vec<Value> = (0..30).map(|i| bought(i + 1, i + 1, 1, 20, t - 280 + 7 * i, t - 273 + 7 * i, Some(t - 273 + 7 * i + i % 3))).collect();
            lines.extend(more);
            c["lines"] = json!(lines);
            run(&c).unwrap()["materials"][0]["tried"].clone()
        };
        let small = tried(vec![bought(900, 900, 1, 10, t, t + 7, None)]);
        assert!(small.is_object());
        // An order that was placed today says nothing about what anyone knew then, however large it is, and from whomever.
        assert_eq!(small, tried(vec![bought(900, 900, 1, 1000, t, t + 7, None)]));
        assert_eq!(small, tried(vec![bought(900, 900, 2, 1000, t, t + 1, None)]));
        assert_eq!(small, tried(vec![]));
    }

    /// Weeks that jump between two amounts, which no method here foretells, and another forecaster who says `guess(what comes)`.
    fn beside(guess: &dyn Fn(f64, usize) -> f64) -> (Value, Value, Value) {
        let mut c = plain(60);
        let mut d = Dice(5);
        let weeks: Vec<f64> = (0..60).map(|_| if d.roll() < 0.5 { 4.0 } else { 16.0 }).collect();
        for (i, u) in c["uses"].as_array_mut().unwrap().iter_mut().enumerate() { u["quantity"] = json!(weeks[59 - i]) }
        let alone = run(&c).unwrap();
        c["other"] = json!([]);
        let first = run(&c).unwrap();
        let mut said = Vec::new();
        for one in list(&first, "asks") {
            let all: Vec<f64> = list(one, "weeks").iter().map(|x| x.as_f64().unwrap()).collect();
            for ask in list(one, "of") {
                let [known, ahead, many] = [0, 1, 2].map(|i| ask[i].as_u64().unwrap() as usize);
                let came = (known..known + ahead).map(|i| all.get(i).copied().unwrap_or(10.0)).sum::<f64>();
                said.push(json!({"id": one["id"], "weeks": known, "ahead": ahead, "said": vec![guess(came, all.len() - known); many]}));
            }
        }
        c["other"] = json!(said);
        (alone, first, run(&c).unwrap())
    }

    #[test]
    fn another_forecaster_is_believed_only_if_it_was_closer() {
        let (alone, first, with) = beside(&|came, _| came);
        // Before it has said anything, the plan is the one without it.
        assert_eq!((&alone["materials"], &alone["asks"], &alone["other"]), (&first["materials"], &json!([]), &Value::Null));
        assert!(!list(&first, "asks").is_empty() && first["other"].is_null() && list(&with, "asks").is_empty());
        let way = &with["materials"][0]["way"];
        assert_eq!((&with["other"]["used"], &way["name"], &way["off"]), (&json!(true), &json!("Chronos"), &json!(0.0)), "{way}");
        assert!(num(way, "own") > 0.2);
        assert_eq!(num(&with["materials"][0], "week"), 10.0);
        assert_eq!(num(&with["materials"][0]["plan"], "point"), 19.0); // It is sure of ten a week, for two weeks.
        // One that says far too much is asked, and then left out.
        let (alone, _, with) = beside(&|came, _| came * 3.0 + 50.0);
        assert_eq!((&with["other"]["used"], &with["materials"]), (&json!(false), &alone["materials"]));
    }

    #[test]
    fn the_past_does_not_know_yet_who_will_be_closer() {
        let mut d = Dice(5);
        let weeks: Vec<f64> = (0..60).map(|_| if d.roll() < 0.5 { 4.0 } else { 16.0 }).collect();
        let held = [(1, weeks.clone(), 2, forecast(&weeks, 2))];
        // It says what comes, and `wrong` more than that about a stretch that ended so many weeks ago.
        let closer = |wrong: &dyn Fn(usize) -> f64| {
            let said: Vec<Value> = (30..=58).map(|t| json!({"id": 1, "weeks": t, "ahead": 2, "said": [weeks[t] + weeks[t + 1] + wrong(58 - t)]})).collect();
            Other::read(&json!({"other": said}), &held, &|_| 1.0).closer
        };
        // Wrong for long, and right of late. It is believed today, and wasn't when the last right one hadn't ended yet.
        let late = closer(&|ago| if ago < 14 { 0.0 } else { 9.0 });
        assert_eq!((late[0], late[14]), (true, false));
        // What ended later than a day changes nothing that was believed on that day.
        assert_eq!(late[14..], closer(&|ago| if ago < 14 { 500.0 } else { 9.0 })[14..]);
        assert!(!closer(&|ago| if ago < 14 { 500.0 } else { 9.0 })[0]);
        // Fewer than eight stretches show nothing.
        assert_eq!(closer(&|_| 0.0).iter().position(|x| !x), Some(26 - NEW + 1));
    }

    #[test]
    fn a_stretch_goes_evenly_and_what_cannot_be_read_is_left_out() {
        let both = [(2.0, vec![10.0]), (26.0, vec![58.0])];
        assert_eq!([0.0, 7.0, 14.0, 98.0, 182.0, 364.0].map(|d| until(&both, 0, d)), [0.0, 5.0, 10.0, 34.0, 58.0, 110.0]);
        let mut c = plain(60);
        c["other"] = json!([{"id": 1, "weeks": 60, "ahead": 2, "said": [null, -4]}, {"id": 9, "weeks": 1, "ahead": 1, "said": []}]);
        assert_eq!(run(&c).unwrap()["other"], Value::Null);
    }

    #[test]
    fn an_order_that_takes_no_time_is_there_the_same_day() {
        let mut c = plain(40);
        c["offers"][0]["days"] = json!(0);
        let t = run(&c).unwrap()["materials"][0]["tried"].clone();
        assert_eq!(t["short"][1], json!(0.0), "{t}");
        // With a week between the order and the shelf, the use of that week has to be there before.
        let t = run(&plain(40)).unwrap()["materials"][0]["tried"].clone();
        assert_eq!(t["short"][1], json!(0.0), "{t}");
    }

    #[test]
    fn a_far_delivery_does_not_hold_back_an_urgent_order() {
        let t = 20_809;
        let mut c = plain(8);
        c["suppliers"] = json!([{"id": 1}, {"id": 2}]);
        c["offers"] = json!([c["offers"][0], {"supplier": 2, "material": 1, "price": 100, "days": 60, "least": 1, "pack": 1}]);
        c["lines"] = json!([bought(1, 1, 2, 100, t, t + 60, None)]);
        let said = run(&c).unwrap();
        let p = &said["materials"][0]["plan"];
        assert_eq!((&p["supplier"], &p["now"], &p["by"]), (&json!(1), &json!(true), &json!(date(t))), "{p}");
        assert!((20.0..=100.0).contains(&num(p, "amount")), "{p}"); // Enough for the two months until the other one comes, and no more.
        // The same delivery next week is enough for now. The next order is due before it is used up.
        c["lines"] = json!([bought(1, 1, 2, 100, t - 53, t + 1, None)]);
        c["materials"][0]["stock"] = json!(5);
        let said = run(&c).unwrap();
        let p = &said["materials"][0]["plan"];
        let by = days(p["by"].as_str().unwrap()).unwrap() - t;
        assert!(p["now"] == json!(false) && (50..=66).contains(&by), "{by} {p}"); // 105 last 73 days, less the two weeks that an order has to cover.
    }

    #[test]
    fn an_order_that_cannot_help_is_not_asked_for() {
        let t = 20_809;
        let mut c = plain(8);
        for u in c["uses"].as_array_mut().unwrap() { u["quantity"] = json!(7) }
        // Nothing is left for three days, and then more than enough comes. A new order takes seven days, so it couldn't help.
        c["lines"] = json!([bought(1, 1, 1, 100, t, t + 3, None)]);
        let said = run(&c).unwrap();
        let m = &said["materials"][0];
        assert_eq!((&m["out"]["when"], &m["out"]["soon"], &m["plan"]["now"]), (&json!(date(t)), &json!(1.0), &json!(false)), "{m}");
        assert!(days(m["plan"]["by"].as_str().unwrap()).unwrap() > t + 60);
        // One that is there tomorrow could.
        c["offers"][0]["days"] = json!(1);
        assert_eq!(run(&c).unwrap()["materials"][0]["plan"]["now"], json!(true));
    }

    #[test]
    fn stock_that_just_lasts_is_not_ordered_early() {
        let t = 20_809;
        let mut c = plain(8);
        for u in c["uses"].as_array_mut().unwrap() { u["quantity"] = json!(7) }
        for (stock, now, by) in [(14, false, 1), (13, true, 0), (15, false, 2)] {
            c["materials"][0]["stock"] = json!(stock);
            let said = run(&c).unwrap();
            let p = &said["materials"][0]["plan"];
            assert_eq!((&p["point"], &p["now"], &p["by"]), (&json!(13.0), &json!(now), &json!(date(t + by))), "{stock} {p}");
        }
        // The same for a time that isn't whole weeks.
        c["offers"][0]["days"] = json!(22);
        c["materials"][0]["stock"] = json!(29);
        let said = run(&c).unwrap();
        let p = &said["materials"][0]["plan"];
        assert_eq!((&p["point"], &p["now"], &p["by"]), (&json!(28.0), &json!(false), &json!(date(t + 1))), "{p}");
    }

    #[test]
    fn what_is_due_today_may_still_come_today() {
        let t = 20_809;
        let mut c = plain(8);
        c["materials"][0]["stock"] = json!(7);
        for u in c["uses"].as_array_mut().unwrap() { u["quantity"] = json!(7) }
        c["lines"] = json!([bought(1, 1, 1, 100, t - 7, t, None), bought(2, 2, 1, 10, t - 17, t - 10, Some(t - 10))]);
        let said = run(&c).unwrap();
        let (a, p) = (&said["arriving"][0], &said["materials"][0]["plan"]);
        assert_eq!((&a["never"], &a["when"], &a["late"], &p["now"]), (&json!(false), &json!(date(t)), &json!(0.0), &json!(false)), "{a} {p}");
        // Yesterday's is late for sure, and nobody was ever that late.
        c["lines"][0] = bought(1, 1, 1, 100, t - 8, t - 1, None);
        let said = run(&c).unwrap();
        assert_eq!((&said["arriving"][0]["never"], &said["arriving"][0]["late"]), (&json!(true), &json!(1.0)));
    }

    #[test]
    fn a_delivery_changes_no_week_long_before_it() {
        let t = 20_809;
        let mut c = plain(40);
        c["lines"] = json!([bought(1, 1, 1, 10, t - 37, t - 30, None)]);
        let open = run(&c).unwrap()["materials"][0]["tried"].clone();
        c["lines"] = json!([bought(1, 1, 1, 10, t - 37, t - 30, Some(t))]);
        let came = run(&c).unwrap()["materials"][0]["tried"].clone();
        // Sixteen weeks are replayed. Only an order that was promised for the last four weeks can come that late, so the first eleven stay.
        let short = |v: &Value| v["short"][1].as_f64().unwrap() * 16.0;
        assert!(short(&came) - short(&open) <= 4.0 + 1e-6, "{open} {came}");
    }

    #[test]
    fn lines_of_one_purchase_are_one_delivery() {
        let t = 20_809;
        let mut c = plain(8);
        c["suppliers"] = json!([{"id": 1}, {"id": 2}]);
        c["lines"] = json!((0..12).map(|i| bought(i + 1, 1 + i / 6, 1 + i / 6, 10, t - 40, t - 30, Some(t - 30 + i / 6))).collect::<Vec<_>>());
        let said = run(&c).unwrap();
        for s in list(&said, "suppliers") { assert_eq!((&s["of"], &s["p"], &s["says"]), (&json!(1), &json!(1.0), &json!("unclear"))) }
        assert_eq!((&said["figures"]["kept"], &said["figures"]["of"]), (&json!(1), &json!(2)));
        // A delivery is on time when the last of it is.
        c["lines"] = json!([bought(1, 1, 1, 10, t - 40, t - 30, Some(t - 30)), bought(2, 1, 1, 10, t - 40, t - 30, Some(t - 21))]);
        let said = run(&c).unwrap();
        assert_eq!((&said["suppliers"][0]["kept"], &said["suppliers"][0]["of"], &said["suppliers"][0]["days"]), (&json!(0), &json!(1), &json!(9.0)));
    }

    #[test]
    fn the_delivery_that_is_left_out_is_not_in_the_guess() {
        let line = |purchase: i64, supplier: i64, came: i64| Line { id: purchase, purchase, supplier, material: 1, quantity: 1.0, price: 1.0, day: 0, due: 10, good: 1.0, bad: 0.0, came: Some(came), open: false };
        // Each supplier has a delay of its own. A guess from all the others is always wrong, so its own past has to win, and it does
        // so only if nothing of what is left out is among the guesses.
        let lines: Vec<Line> = (0..24).map(|i| line(i, i % 4, 10 + 10 * (i % 4))).collect();
        assert_eq!(Delays::read(&lines, i64::MIN, 100).trust, 0.5);
        // Every supplier delivered once, so nothing of its own is left to go by, and no way of borrowing is better than another.
        let once: Vec<Line> = (0..4).map(|i| line(i, i, 10 + 10 * i)).collect();
        assert_eq!(Delays::read(&once, i64::MIN, 100).trust, 0.5);
        // Nobody else delivered, and one of two is left out: the other one is all there is. With both in the guess it would be nearer.
        let (a, b) = (line(1, 1, 10), line(2, 1, 40));
        let d = Delays::read(&[a, b], i64::MIN, 100);
        assert_eq!((d.of(1), d.all.len()), (&[0.0, 30.0][..], 2));
        assert_eq!(Delays::read(&lines, 20, 30).all.len(), 12); // Only what came on these days.
    }

    #[test]
    fn an_empty_company_and_bad_dates() {
        let said = run(&json!({"today": "2027-01-01"})).unwrap();
        assert_eq!((&said["arriving"], &said["tried"], &said["figures"]["of"]), (&json!([]), &Value::Null, &json!(0)));
        assert!(run(&json!({"today": "soon"})).is_err());
        // The first order ever, with nothing to go by.
        let one = run(&json!({"today": "2027-01-10", "suppliers": [{"id": 1}], "materials": [{"id": 1, "stock": 0}], "lines": [line(1, 1, 20_819, 20_825, None)]})).unwrap();
        assert_eq!((&one["arriving"][0]["known"], &one["arriving"][0]["never"]), (&json!(false), &json!(false)));
    }

    #[test]
    fn a_forecast_follows_growth_and_the_time_of_year_and_not_luck() {
        let mut d = Dice(3);
        let noise: Vec<f64> = (0..104).map(|_| 50.0 + 20.0 * d.roll()).collect();
        assert!((forecast(&noise, 3).week - 60.0).abs() < 2.0);
        let steps: Vec<f64> = (0..104).map(|i| 20.0 + f64::from(i) * 3.0).collect(); // The next two weeks need 332 and 335.
        assert!((forecast(&steps, 2).week - 333.5).abs() < 5.0, "{}", forecast(&steps, 2).week);
        let wave = |i: usize| 100.0 + 60.0 * (i as f64 / 52.0 * std::f64::consts::TAU).sin();
        let year: Vec<f64> = (0..130).map(wave).collect();
        let (f, came) = (forecast(&year, 4), (130..134).map(wave).sum::<f64>() / 4.0);
        assert!((f.week - came).abs() < 0.08 * came, "{} {came}", f.week);
        assert!((guess(0, &year, 4) - came).abs() > 0.4 * came); // The mean of the last 13 weeks comes nowhere near.
    }

    #[test]
    fn what_should_be_enough_19_times_in_20_is() {
        // 400 parts with few weeks to go by and a level that nobody knows. Before the forecast's own error counted, 89 in 100 had enough.
        let (mut d, mut held) = (Dice(11), 0);
        for _ in 0..400 {
            let (middle, wide) = (20.0 + 200.0 * d.roll(), 0.2 + 0.8 * d.roll());
            let weeks: Vec<f64> = (0..30).map(|_| (middle * (1.0 + wide * (d.roll() + d.roll() - 1.0) * 1.5)).max(0.0)).collect();
            let f = forecast(&weeks[..26], 4);
            let mut need: Vec<f64> = (0..600).map(|_| used(&weeks[..26], f.draw(&mut d), 28.0, &mut d)).collect();
            need.sort_by(f64::total_cmp);
            if weeks[26..].iter().sum::<f64>() <= quantile(&need, 0.95) { held += 1 }
        }
        assert!((372..=392).contains(&held), "{held} of 400");
    }
}

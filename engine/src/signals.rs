//! Early signals: counts that may say earlier than the past use what will be needed, such as quote requests or late payments.
//!
//! A signal is only used if forecasts with it were closer on weeks that it hadn't seen. For each past week the forecast is made as it
//! would have been made then: how much the signal matters, and how many weeks it runs ahead, are learned only from weeks whose outcome
//! was known by that week. The two forecasts are then compared week by week, and each stretch of time counts once (`fair.rs`). With
//! several signals at once, one looks good by luck, so Holm's correction goes over all of them. This is done anew for every plan, so a
//! signal that stops helping stops counting.

use crate::fair::{Kind, LEVEL, compare};
use crate::stats::{Units, holm};
use serde_json::{Value, json};

/// How many weeks a signal may run ahead.
const LAGS: [usize; 9] = [0, 1, 2, 3, 4, 6, 8, 10, 13];
const LATELY: usize = 4; // Weeks that are compared
const BEFORE: usize = 13; // with these before them.
const LEARN: usize = 20; // Weeks with a known outcome before a guess counts.
const TRIED: usize = 20; // Weeks that a signal is tried on, at least.

/// What is forecast: the use of each week until now, how many weeks a forecast covers, and the forecast that is made without signals.
pub struct Target<'a> { pub weeks: &'a [f64], pub ahead: usize, pub plain: &'a dyn Fn(&[f64]) -> f64 }

#[derive(Default, Clone)]
pub struct Said {
    pub kept: bool,
    pub gain: f64, // By which share of its error a forecast came closer, with the range that holds it 19 times of 20.
    pub low: f64,
    pub high: f64,
    pub tested: usize, // Weeks. None if the past is too short.
    pub needed: Option<u64>, // How many weeks would show this gain, if it is real.
    pub lag: usize,
    pub lifts: Vec<(usize, f64)>, // For each target that it speaks for: by which factor its next weeks differ.
}

/// A signal in weeks that end today, the last one at the end, and NaN where nothing is known. `days` holds for each day how many entries
/// there were and what they sum to. What `adds` up is nought in a week without an entry, and a level stays as it was last seen.
fn weekly(days: &[(i64, f64, f64)], today: i64, weeks: usize, adds: bool) -> Vec<f64> {
    let mut sums = vec![(0.0, 0.0); weeks];
    let mut first = i64::MAX;
    for (day, count, sum) in days.iter().filter(|d| d.0 <= today) {
        first = first.min(*day);
        if let Some(back) = usize::try_from((today - day) / 7).ok().filter(|b| *b < weeks) { let w = &mut sums[weeks - 1 - back]; w.0 += count; w.1 += sum }
    }
    let mut last = f64::NAN;
    sums.iter().enumerate().map(|(i, (count, sum))| {
        let begins = today - 7 * (weeks - i) as i64 + 1;
        if !adds { if *count > 0.0 { last = sum / count } last } else if begins >= first { *sum } else { f64::NAN }
    }).collect()
}

/// What each signal is worth, for the page, and the factor for each material that one of them speaks for, with that signal's place.
pub fn weigh(given: &[Value], today: i64, targets: &[(i64, Target)]) -> (Vec<Value>, Vec<Option<(f64, usize)>>) {
    let long = targets.iter().map(|t| t.1.weeks.len()).max().unwrap_or(0);
    let held: Vec<(Vec<f64>, Vec<usize>)> = given.iter().map(|s| {
        let days: Vec<(i64, f64, f64)> = s["days"].as_array().into_iter().flatten().filter_map(|d| Some((crate::base::days(d[0].as_str()?)?, d[1].as_f64()?, d[2].as_f64().unwrap_or(0.0)))).collect();
        let whom = targets.iter().enumerate().filter(|(_, t)| s["materials"].as_array().is_none_or(|m| m.iter().any(|x| x.as_i64() == Some(t.0)))).map(|(i, _)| i).collect();
        (weekly(&days, today, long, s["adds"] == json!(true)), whom)
    }).collect();
    let only: Vec<Target> = targets.iter().map(|t| Target { weeks: t.1.weeks, ahead: t.1.ahead, plain: t.1.plain }).collect();
    let said = judge(&held, &only);
    let mut lifts: Vec<Option<(f64, usize)>> = vec![None; targets.len()];
    let mut order: Vec<usize> = (0..said.len()).filter(|&i| said[i].kept).collect();
    order.sort_by(|&a, &b| said[b].gain.total_cmp(&said[a].gain)); // The one that helps most speaks first.
    for i in order { for (k, lift) in &said[i].lifts { lifts[*k].get_or_insert((*lift, i)); } }
    let shown = given.iter().zip(&held).zip(&said).enumerate().map(|(i, ((s, (weeks, _)), one))| {
        let of: Vec<f64> = lifts.iter().flatten().filter(|l| l.1 == i).map(|l| l.0).collect();
        json!({"id": s["id"], "kept": one.kept, "gain": one.gain, "low": one.low, "high": one.high, "tested": one.tested, "needed": one.needed, "lag": one.lag, "now": change(weeks, long, 0).map(f64::exp),
            "weeks": weeks.iter().rev().take(52).rev().map(|x| x.is_finite().then_some(*x)).collect::<Vec<_>>(), "lift": (!of.is_empty()).then(|| of.iter().sum::<f64>() / of.len() as f64)})
    }).collect();
    (shown, lifts)
}

/// How much more there was lately than before, seen from the start of week `t`.
fn change(signal: &[f64], t: usize, lag: usize) -> Option<f64> {
    let end = t.checked_sub(lag)?;
    let (mid, from) = (end.checked_sub(LATELY)?, end.checked_sub(LATELY + BEFORE)?);
    let part = &signal[from..end];
    if part.iter().any(|x| x.is_nan()) { return None }
    let mean = |v: &[f64]| v.iter().sum::<f64>() / v.len() as f64;
    let (now, was) = (mean(&signal[mid..end]), mean(&signal[from..mid]));
    let some = 0.2 * mean(part) + 1e-9; // So that one more than none isn't endless.
    Some(((now + some) / (was + some)).ln().clamp(-1.5, 1.5))
}

#[derive(Default, Clone, Copy)]
struct Sums { both: f64, own: f64, count: f64 }
impl Sums {
    fn add(&mut self, x: f64, off: f64, weight: f64) { self.both += weight * x * off; self.own += weight * x * x; self.count += weight }
}

/// One signal, for the targets that it speaks for.
fn alone(signal: &[f64], targets: &[Target], whom: &[usize]) -> (Said, Vec<f64>) {
    let end = signal.len(); // Now. Everything is counted from the same first week.
    let mut all = [Sums::default(); LAGS.len()];
    let mut each = vec![[Sums::default(); LAGS.len()]; whom.len()];
    let mut missed = [0.0; LAGS.len()]; // How far off each lag was until now, against the plain forecast.
    // What was guessed in each week, for each target: the plain guess, and one for each lag.
    let mut guesses: Vec<Vec<Option<(f64, [Option<f64>; LAGS.len()])>>> = vec![vec![None; end + 1]; whom.len()];
    let mut gains: Vec<(f64, f64)> = Vec::new();
    let mut picks: Vec<Option<usize>> = vec![None; end + 1];
    // What a target usually takes, from what was known at the start of a week. Everybody's error counts as a share of it.
    let size = |i: usize, t: usize| { let past = &targets[i].weeks[..t - (end - targets[i].weeks.len())]; past.iter().sum::<f64>() / past.len().max(1) as f64 * targets[i].ahead as f64 };
    let mut said = Said::default();
    for t in 0..=end {
        // What has become known by now.
        for (k, &i) in whom.iter().enumerate() {
            let ahead = targets[i].ahead;
            let Some(then) = t.checked_sub(ahead) else { continue };
            let Some((plain, by)) = guesses[k][then] else { continue };
            let start = end - targets[i].weeks.len();
            let came: f64 = targets[i].weeks[then - start..t - start].iter().sum();
            let size = size(i, then);
            for (l, lag) in LAGS.iter().enumerate() {
                let Some(x) = change(signal, then, *lag) else { continue };
                if plain > 0.0 {
                    let off = ((came - plain) / plain).clamp(-1.0, 2.0);
                    all[l].add(x, off, 1.0 / whom.len() as f64);
                    each[k][l].add(x, off, 1.0);
                }
                if let (Some(guess), true) = (by[l], size > 0.0) { missed[l] += ((guess - came).abs() - (plain - came).abs()) / size / whom.len() as f64 }
            }
        }
        // The lag that would have been best so far.
        let ready = |l: &usize| all[*l].count >= LEARN as f64 / 2.0;
        picks[t] = (0..LAGS.len()).filter(ready).filter(|&l| change(signal, t, LAGS[l]).is_some()).min_by(|&a, &b| missed[a].total_cmp(&missed[b]));
        for (k, &i) in whom.iter().enumerate() {
            let start = end - targets[i].weeks.len();
            if t < start + 8 { continue }
            let plain = (targets[i].plain)(&targets[i].weeks[..t - start]) * targets[i].ahead as f64;
            let mut by = [None; LAGS.len()];
            for (l, lag) in LAGS.iter().enumerate() {
                let (Some(x), a, e) = (change(signal, t, *lag), all[l], each[k][l]) else { continue };
                if !ready(&l) || a.own <= 0.0 { continue }
                // Everybody's slope is drawn towards none, and each target's own towards everybody's.
                let usual = a.own / a.count;
                let slope = a.both / (a.own + 8.0 * usual);
                let mine = (e.both + 26.0 * usual * slope) / (e.own + 26.0 * usual);
                by[l] = Some(plain * (1.0 + (mine * x).clamp(-0.6, 1.5)));
            }
            guesses[k][t] = Some((plain, by));
        }
    }
    for t in 0..end {
        let Some(l) = picks[t].filter(|&l| t >= LEARN && all[l].count > 0.0) else { continue };
        let (mut gain, mut off, mut count) = (0.0, 0.0, 0.0);
        for (k, &i) in whom.iter().enumerate() {
            let (ahead, start) = (targets[i].ahead, end - targets[i].weeks.len());
            if t + ahead > end { continue }
            let Some((plain, by)) = guesses[k][t] else { continue };
            let Some(guess) = by[l] else { continue };
            let came: f64 = targets[i].weeks[t - start..t + ahead - start].iter().sum();
            let size = size(i, t);
            if size <= 0.0 { continue }
            gain += ((plain - came).abs() - (guess - came).abs()) / size;
            off += (plain - came).abs() / size;
            count += 1.0;
        }
        if count > 0.0 { gains.push((gain / count, off / count)) }
    }
    said.tested = if gains.len() >= TRIED { gains.len() } else { 0 };
    if let Some(l) = picks[end] {
        said.lag = LAGS[l];
        for (k, &i) in whom.iter().enumerate() {
            if let Some((plain, by)) = guesses[k][end] { if let (Some(guess), true) = (by[l], plain > 0.0) { said.lifts.push((i, guess / plain)) } }
        }
    }
    let off = gains.iter().map(|g| g.1).sum::<f64>() / gains.len().max(1) as f64;
    (said, gains.into_iter().map(|g| if off > 0.0 { g.0 / off } else { 0.0 }).collect())
}

/// Each signal is as long as the longest target, and holds NaN where nothing is known. `whom` says for which targets it speaks.
pub fn judge(signals: &[(Vec<f64>, Vec<usize>)], targets: &[Target]) -> Vec<Said> {
    let tried: Vec<(Said, Vec<f64>)> = signals.iter().map(|(s, whom)| alone(s, targets, whom)).collect();
    let mut out: Vec<Said> = Vec::new();
    let mut chances: Vec<f64> = Vec::new();
    for (mut said, gains) in tried {
        let mut p = 1.0;
        if said.tested > 0 {
            let one = compare(&vec![0.0; gains.len()], &[gains.clone()], &Units::in_time(gains.len()), Kind::Amount).remove(0);
            (said.gain, said.low, said.high, said.needed, p) = (one.gap, one.low, one.high, one.needed.filter(|_| one.gap > 0.0), one.p);
        }
        chances.push(p);
        out.push(said);
    }
    // One that couldn't be tried yet can't be let in, so it takes no part.
    let tried: Vec<usize> = (0..out.len()).filter(|&i| out[i].tested > 0).collect();
    for (&i, p) in tried.iter().zip(holm(&tried.iter().map(|&i| chances[i]).collect::<Vec<_>>())) { out[i].kept = p < LEVEL && out[i].gain > 0.0; }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Dice(u64);
    impl Dice {
        fn roll(&mut self) -> f64 { self.0 ^= self.0 << 13; self.0 ^= self.0 >> 7; self.0 ^= self.0 << 17; (self.0 >> 11) as f64 / (1u64 << 53) as f64 }
        fn bell(&mut self) -> f64 { (0..12).map(|_| self.roll()).sum::<f64>() - 6.0 }
    }
    fn mean13(w: &[f64]) -> f64 { let v = &w[w.len().saturating_sub(13)..]; v.iter().sum::<f64>() / v.len() as f64 }

    /// A made-up company: how busy it is moves slowly, and materials follow that with luck of their own.
    fn busy(dice: &mut Dice, weeks: usize, drift: f64) -> Vec<f64> {
        let mut x = 0.0;
        (0..weeks).map(|_| { x = 0.9 * x + drift * dice.bell(); x }).collect()
    }
    fn company(dice: &mut Dice, trend: &[f64], ahead: usize, many: usize) -> Vec<Vec<f64>> {
        (0..many).map(|_| { let size = 20.0 + 200.0 * dice.roll(); (0..trend.len() - ahead).map(|t| (size * (trend[t] + 0.35 * dice.bell()).exp()).round()).collect() }).collect()
    }

    fn rates(runs: u64, weeks: usize, drift: f64, make: &dyn Fn(&mut Dice, &[f64], usize) -> Vec<Vec<f64>>) -> (f64, f64, f64) {
        let (mut kept, mut any, mut gain) = (0.0, 0.0, 0.0);
        let mut count = 0.0;
        for run in 0..runs {
            let mut dice = Dice(0x1234_5678_9abc_def1 ^ (run + 1).wrapping_mul(0x9E37_79B9_7F4A_7C15));
            for _ in 0..10 { dice.roll(); }
            let trend = busy(&mut dice, weeks + 6, drift);
            let used = company(&mut dice, &trend, 6, 12);
            let targets: Vec<Target> = used.iter().map(|w| Target { weeks: w, ahead: 3, plain: &mean13 }).collect();
            let signals: Vec<(Vec<f64>, Vec<usize>)> = make(&mut dice, &trend, weeks).into_iter().map(|s| (s, (0..used.len()).collect())).collect();
            let said = judge(&signals, &targets);
            let k = said.iter().filter(|s| s.kept).count() as f64;
            kept += k; count += said.len() as f64; if k > 0.0 { any += 1.0 }
            gain += said[0].gain;
        }
        (kept / count, any / runs as f64, gain / runs as f64)
    }

    type Make = dyn Fn(&mut Dice, &[f64], usize) -> Vec<Vec<f64>>;

    #[test]
    fn luck_is_not_let_in() {
        // Series that have nothing to do with the use. Slow ones are the dangerous kind, since any two of them seem to go together.
        let noise: &Make = &|d, _, n| (0..5).map(|_| (0..n).map(|_| (10.0 + 3.0 * d.bell()).max(0.0)).collect()).collect();
        let walks: &Make = &|d, _, n| (0..5).map(|_| { let mut x = 0.0; (0..n).map(|_| { x += 0.08 * d.bell(); 20.0 * f64::exp(x) }).collect() }).collect();
        let slow: &Make = &|d, _, n| (0..5).map(|_| busy(d, n, 0.12).iter().map(|x| 20.0 * x.exp()).collect()).collect();
        for make in [noise, walks, slow] {
            let (_, any, _) = rates(100, 104, 0.12, make);
            assert!(any <= 0.05, "one of five was let in in {any} of all companies");
        }
    }

    #[test]
    fn a_signal_that_runs_ahead_is_found() {
        let real: &Make = &|d, trend, n| vec![(0..n).map(|t| (20.0 * (trend[t + 6] + 0.2 * d.bell()).exp()).round()).collect()];
        let (kept, _, gain) = rates(100, 156, 0.12, real);
        assert!(kept > 0.65 && gain > 0.1, "kept in {kept}, {gain} closer");
    }

    #[test]
    fn nothing_after_a_week_changes_what_was_guessed_in_it() {
        // The gains until a week have to be the same, whatever comes later in the signal and in the use.
        let mut d = Dice(99);
        let trend = busy(&mut d, 126, 0.12);
        let used = company(&mut d, &trend, 6, 4);
        let quotes: Vec<f64> = (0..120).map(|t| 20.0 * (trend[t + 6] + 0.1 * d.bell()).exp()).collect();
        let gains = |used: &[Vec<f64>], quotes: &[f64]| alone(quotes, &used.iter().map(|w| Target { weeks: w, ahead: 3, plain: &mean13 }).collect::<Vec<_>>(), &[0, 1, 2, 3]).1;
        let (whole, cut) = (gains(&used, &quotes), gains(&used.iter().map(|u| u[..90].to_vec()).collect::<Vec<_>>(), &quotes[..90]));
        let share = whole[0] / cut[0]; // Both are shares of the mean error, which differs.
        assert!(cut.len() > 30 && cut.iter().zip(&whole).all(|(a, b)| (a * share - b).abs() < 1e-9));
    }

    #[test]
    fn weeks_without_an_entry() {
        let days = [(100, 2.0, 8.0), (85, 1.0, 5.0), (107, 1.0, 3.0), (120, 1.0, 99.0)];
        // Weeks end on days 86, 93, 100 and 107. The first entry is on day 85, so the first week isn't a whole one.
        let shown = |adds| weekly(&days, 107, 4, adds).iter().map(|x| if x.is_nan() { -1.0 } else { *x }).collect::<Vec<_>>();
        assert_eq!((shown(true), shown(false)), (vec![-1.0, 0.0, 8.0, 3.0], vec![5.0, 5.0, 4.0, 3.0]));
    }

    #[test]
    fn too_little_past_and_nothing_at_all() {
        let short = vec![5.0; 30];
        let said = judge(&[(short.clone(), vec![0]), (vec![f64::NAN; 30], vec![0]), (short.clone(), vec![])], &[Target { weeks: &short, ahead: 2, plain: &mean13 }]);
        assert!(said.iter().all(|s| !s.kept && s.tested == 0));
        assert!(judge(&[], &[]).is_empty());
        let (shown, lifts) = weigh(&[json!({"id": "x", "days": [["soon", 1, 1]], "adds": true})], 20_000, &[]);
        assert_eq!((shown.len(), lifts.len(), &shown[0]["tested"]), (1, 0, &json!(0)));
    }
}

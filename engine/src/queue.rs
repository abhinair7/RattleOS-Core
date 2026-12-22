//! How many copies of a server hold a load? A simulation of one line in front of many servers, checked against theory.
//!
//! Work arrives at random (a Poisson process) and goes to the first free copy. How long each piece takes follows a lognormal
//! distribution with the mean and the spread that were measured. The simulation is repeated with other luck, so each answer
//! comes with its 95% interval. With an exponential service time the exact answer is known (Erlang's C formula), and the
//! tests hold the simulation to it.
//!
//! What it leaves out: arrivals that come in bursts, copies that slow each other down, and copies that fail.

use crate::stats;
use serde_json::{Value, json};
use std::cmp::Reverse;
use std::collections::BinaryHeap;

/// SplitMix64. The same seed gives the same luck on every computer.
struct Luck(u64);

impl Luck {
    fn next(&mut self) -> f64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64
    }

    fn wait(&mut self, mean: f64) -> f64 {
        -mean * (1.0 - self.next()).ln()
    }

    fn normal(&mut self) -> f64 {
        (-2.0 * (1.0 - self.next()).ln()).sqrt() * (std::f64::consts::TAU * self.next()).cos()
    }
}

#[derive(Clone, Copy)]
enum Takes {
    /// The mean and the spread of the logarithm.
    Lognormal(f64, f64),
    #[cfg(test)]
    Exponential(f64),
}

impl Takes {
    /// `spread` is the standard deviation divided by the mean.
    fn lognormal(mean: f64, spread: f64) -> Self {
        let s2 = (1.0 + spread * spread).ln();
        Takes::Lognormal(mean.ln() - s2 / 2.0, s2.sqrt())
    }

    fn draw(self, luck: &mut Luck) -> f64 {
        match self {
            Takes::Lognormal(m, s) => (m + s * luck.normal()).exp(),
            #[cfg(test)]
            Takes::Exponential(mean) => luck.wait(mean),
        }
    }
}

/// An order for times, which are never NaN here.
#[derive(PartialEq)]
struct At(f64);
impl Eq for At {}
impl PartialOrd for At {
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}
impl Ord for At {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        self.0.total_cmp(&other.0)
    }
}

struct Seen {
    waited: f64,
    late: f64,
    middle: f64,
    slowest: f64,
}

/// One run of `count` pieces of work, of which the first tenth only fills the line.
fn run(rate: f64, takes: Takes, copies: usize, count: usize, seed: u64) -> Seen {
    let mut luck = Luck(seed);
    let mut free: BinaryHeap<Reverse<At>> = (0..copies).map(|_| Reverse(At(0.0))).collect();
    let (mut now, warm) = (0.0, count / 10);
    let (mut waits, mut late, mut whole) = (0.0, 0usize, Vec::with_capacity(count - warm));
    for i in 0..count {
        now += luck.wait(1.0 / rate);
        let Reverse(At(open)) = free.pop().expect("at least one copy");
        let begins = open.max(now);
        let ends = begins + takes.draw(&mut luck);
        free.push(Reverse(At(ends)));
        if i >= warm {
            waits += begins - now;
            late += usize::from(begins > now);
            whole.push(ends - now);
        }
    }
    let n = whole.len();
    let mut at = |share: f64| *whole.select_nth_unstable_by(((n as f64 * share) as usize).min(n - 1), f64::total_cmp).1;
    Seen { waited: waits / n as f64, late: late as f64 / n as f64, middle: at(0.5), slowest: at(0.99) }
}

const TIMES: u64 = 12;

/// The mean over several runs, and how far off it may be in 95 of 100 cases.
fn often(seen: &[Seen], what: fn(&Seen) -> f64) -> (f64, f64) {
    let n = seen.len() as f64;
    let mean = seen.iter().map(what).sum::<f64>() / n;
    let sd = (seen.iter().map(|s| (what(s) - mean).powi(2)).sum::<f64>() / (n - 1.0)).sqrt();
    (mean, stats::within95(n - 1.0) * sd / n.sqrt())
}

fn answer(rate: f64, mean: f64, spread: f64, copies: usize, target: f64) -> Value {
    let busy = rate * mean / copies as f64;
    if busy >= 0.98 {
        // At this point the line grows for as long as anyone watches, or takes too long to settle for a run to say anything.
        return json!({"copies": copies, "busy": busy, "holds": false, "steady": busy < 1.0});
    }
    // A busier line needs a longer run before it settles.
    let count = ((30_000.0 / (1.0 - busy)) as usize).min(300_000);
    let takes = Takes::lognormal(mean, spread);
    let seen: Vec<Seen> = std::thread::scope(|all| {
        let runs: Vec<_> = (0..TIMES).map(|i| all.spawn(move || run(rate, takes, copies, count, 0x5eed + i * 7919))).collect();
        runs.into_iter().map(|r| r.join().expect("a run ends")).collect()
    });
    let slowest = often(&seen, |s| s.slowest);
    json!({"copies": copies, "busy": busy, "steady": true, "waited": often(&seen, |s| s.waited).0, "late": often(&seen, |s| s.late).0,
           "middle": often(&seen, |s| s.middle).0, "slowest": slowest.0, "give": slowest.1,
           "holds": slowest.0 + slowest.1 <= target})
}

/// The fewest copies that keep 99 of 100 pieces of work within the target, and its neighbours.
pub fn plan(given: &Value) -> Result<Value, String> {
    let number = |key: &str, least: f64, most: f64, name: &str| {
        given[key].as_f64().filter(|v| v.is_finite() && *v >= least && *v <= most).ok_or(format!("{name} has to be between {least} and {most}."))
    };
    let rate = number("rate", 1e-4, 1e6, "Work each second")?;
    let mean = number("mean", 1e-6, 86_400.0, "The time that one takes")?;
    let spread = number("spread", 0.0, 10.0, "The spread")?;
    let target = number("target", 1e-6, 864_000.0, "The target")?;
    let least = (rate * mean).ceil().max(1.0);
    if least > 5000.0 {
        return Err("That needs more than 5,000 copies, which is more than this can simulate.".into());
    }
    // Even alone, one in a hundred takes this long.
    let s = (1.0 + spread * spread).ln();
    let alone = (mean.ln() - s / 2.0 + 2.326_347_874_040_841 * s.sqrt()).exp();
    let least = least as usize;
    let mut rows = vec![];
    if alone < target {
        // Every copy more makes the wait shorter, so the first that holds is found by halving.
        let (mut low, mut high) = (least, least + 1);
        while !answer(rate, mean, spread, high, target)["holds"].as_bool().unwrap_or(false) {
            if high > 2 * least + 64 { break }
            low = high;
            high += (high - least).max(1);
        }
        while low < high {
            let middle = (low + high) / 2;
            if answer(rate, mean, spread, middle, target)["holds"].as_bool().unwrap_or(false) { high = middle } else { low = middle + 1 }
        }
        for copies in high.saturating_sub(2).max(1)..=high + 2 {
            rows.push(answer(rate, mean, spread, copies, target));
        }
    } else {
        for copies in least..least + 4 {
            rows.push(answer(rate, mean, spread, copies, target));
        }
    }
    let pick = rows.iter().find(|r| r["holds"] == true).map(|r| r["copies"].clone());
    Ok(json!({"rows": rows, "pick": pick, "alone": alone, "least": least, "runs": TIMES, "target": target}))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The chance that work has to wait, by Erlang's C formula.
    fn erlang(offered: f64, copies: usize) -> f64 {
        let mut block = 1.0;
        for c in 1..=copies {
            block = offered * block / (c as f64 + offered * block);
        }
        let busy = offered / copies as f64;
        block / (1.0 - busy * (1.0 - block))
    }

    #[test]
    fn it_agrees_with_erlang() {
        for (rate, copies) in [(0.7, 1), (4.0, 5), (17.0, 20)] {
            let seen: Vec<Seen> = (0..TIMES).map(|i| run(rate, Takes::Exponential(1.0), copies, 200_000, 11 + i)).collect();
            let theory = erlang(rate, copies);
            let (late, give) = often(&seen, |s| s.late);
            assert!((late - theory).abs() < 2.0 * give + 0.002, "{copies}: {late} and {theory}");
            let (waited, give) = often(&seen, |s| s.waited);
            assert!((waited - theory / (copies as f64 - rate)).abs() < 2.0 * give + 0.002, "{copies}: {waited}");
        }
    }

    #[test]
    fn it_agrees_with_pollaczek_and_khinchine() {
        // One copy, with a spread of its own: the mean wait is known for any distribution.
        let (rate, spread) = (0.6, 1.5);
        let seen: Vec<Seen> = (0..TIMES).map(|i| run(rate, Takes::lognormal(1.0, spread), 1, 300_000, 5 + i)).collect();
        let (waited, give) = often(&seen, |s| s.waited);
        let theory = rate * (1.0 + spread * spread) / (2.0 * (1.0 - rate));
        assert!((waited - theory).abs() < 2.0 * give + 0.01, "{waited} and {theory}, give {give}");
    }

    #[test]
    fn the_pick_is_the_fewest_that_holds() {
        let said = plan(&json!({"rate": 20.0, "mean": 0.4, "spread": 0.5, "target": 1.5})).unwrap();
        let pick = said["pick"].as_u64().unwrap();
        for row in said["rows"].as_array().unwrap() {
            assert_eq!(row["holds"] == true, row["copies"].as_u64().unwrap() >= pick, "{row}");
        }
        assert!(plan(&json!({"rate": 20.0, "mean": 2.0, "spread": 0.5, "target": 1.0})).unwrap()["pick"].is_null());
        assert!(plan(&json!({"rate": 1e6, "mean": 100.0, "spread": 0.5, "target": 1.0})).is_err());
        assert!(plan(&json!({"rate": -1.0, "mean": 1.0, "spread": 0.5, "target": 1.0})).is_err());
    }
}

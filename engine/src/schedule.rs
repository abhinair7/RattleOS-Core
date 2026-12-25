//! Planning: which job runs next on which machine, when each will be done, and what one more promise does to the others.
//!
//! A job is a row of steps. Each runs on one of the machines that can do it, waits for the step before it, and may need the machine
//! to be changed over first, unless that machine just made the same thing. Finding the best order is one of the hard problems (job
//! shop scheduling), so nobody gets a proof here that a plan is the best one. What can be said is measured: the search starts from
//! rules that people use, such as "earliest date first", keeps the best of them, and moves steps for as long as that helps. On the
//! well-known case of Fisher and Thompson, 6 jobs on 6 machines, it finds the best plan there is, and small cases are held against
//! every order that exists.
//!
//! How sure a date is comes from how long the same work took before, drawn as it was, with no bell curve assumed.
//!
//! Time in here is counted in working minutes, those in which the company is open. `Hours` turns them into minutes on the clock.

use crate::stats::{Luck, wilson};
use serde_json::{Value, json};
use std::collections::BTreeMap;

const DRAWS: usize = 2000;
const FEW: usize = 8; // Fewer past runs than this say nothing yet about the next one.
const EASIER: f64 = 0.9; // To find the machine that holds everything up, each in turn takes a tenth less time.

/// The stretches in which the company is open, in minutes from now, in order and apart from each other.
struct Hours(Vec<(f64, f64)>);
impl Hours {
    fn read(v: &Value) -> Result<Hours, String> {
        let all: Vec<(f64, f64)> = v.as_array().map_or(vec![], |a| a.iter().map(|x| (num(&x[0]), num(&x[1]))).collect());
        if all.is_empty() || all.iter().any(|x| x.1 <= x.0) || all.windows(2).any(|w| w[1].0 < w[0].1) { return Err("The working hours can't be read.".into()) }
        Ok(Hours(all))
    }
    /// How many working minutes have passed at this minute of the clock.
    fn worked(&self, clock: f64) -> f64 { self.0.iter().map(|(a, b)| (clock.min(*b) - a).max(0.0)).sum() }
    /// The minute of the clock at which so many have passed. After the last stretch that is known, work would go on around the clock.
    fn clock(&self, mut worked: f64) -> f64 {
        for (a, b) in &self.0 { if worked <= b - a + 1e-9 { return a + worked } worked -= b - a }
        self.0.last().map_or(0.0, |l| l.1) + worked
    }
    /// The same for work that begins then. At the end of a shift, that is the beginning of the next one.
    fn opens(&self, mut worked: f64) -> f64 {
        for (a, b) in &self.0 { if worked < b - a - 1e-9 { return a + worked } worked = (worked - (b - a)).max(0.0) }
        self.0.last().map_or(0.0, |l| l.1) + worked
    }
}

#[derive(Clone)]
struct Step { key: i64, on: Vec<usize>, from: f64, setup: f64, plan: f64, time: f64 } // `from`: when its material is there. `plan` as someone wrote it down, `time` as it usually takes.
#[derive(Clone)]
struct Job { id: i64, from: f64, due: f64, weight: f64, steps: Vec<Step> }
#[derive(Clone, Copy, Debug, PartialEq)]
struct Placed { job: usize, step: usize, machine: usize, begin: f64, end: f64 }
struct Machine { id: i64, last: i64, down: Option<f64>, stops: Vec<f64>, free: f64 }

fn num(v: &Value) -> f64 { v.as_f64().unwrap_or(0.0) }
fn list<'a>(v: &'a Value, k: &str) -> &'a [Value] { v[k].as_array().map_or(&[], Vec::as_slice) }
fn sum(v: impl Iterator<Item = f64>) -> f64 { v.fold(0.0, |a, b| a + b) }
fn middle(sorted: &[f64]) -> f64 { let n = sorted.len(); if n % 2 == 1 { sorted[n / 2] } else { (sorted[n / 2 - 1] + sorted[n / 2]) / 2.0 } }
fn at(sorted: &[f64], share: f64) -> f64 { sorted[((sorted.len() as f64 * share).ceil() as usize).clamp(1, sorted.len()) - 1] }

/// Plays an order of steps out: each goes on the machine that finishes it first, into the first gap that is long enough.
fn play(jobs: &[Job], machines: &[Machine], order: &[usize]) -> Vec<Placed> {
    struct Block { begin: f64, end: f64, key: i64, setup: f64 }
    let mut lanes: Vec<Vec<Block>> = machines.iter().map(|m| vec![Block { begin: 0.0, end: m.free, key: m.last, setup: 0.0 }]).collect();
    let (mut next, mut ready) = (vec![0; jobs.len()], jobs.iter().map(|j| j.from).collect::<Vec<_>>());
    let mut out = Vec::with_capacity(order.len());
    for &j in order {
        let step = &jobs[j].steps[next[j]];
        let mut best: Option<(f64, f64, usize, usize)> = None;
        for &m in &step.on {
            let lane = &lanes[m];
            for k in 0..lane.len() {
                let begin = ready[j].max(step.from).max(lane[k].end + if lane[k].key == step.key { 0.0 } else { step.setup });
                let end = begin + step.time;
                if best.is_some_and(|b| end >= b.0 - 1e-9) { break }
                if lane.get(k + 1).is_none_or(|a| end + if a.key == step.key { 0.0 } else { a.setup } <= a.begin + 1e-9) { best = Some((end, begin, m, k + 1)); break }
            }
        }
        let (end, begin, m, k) = best.expect("every step has a machine");
        lanes[m].insert(k, Block { begin, end, key: step.key, setup: step.setup });
        out.push(Placed { job: j, step: next[j], machine: m, begin, end });
        (ready[j], next[j]) = (end, next[j] + 1);
    }
    out
}

/// When each step begins, with setting up the machine before it.
fn from_setup(jobs: &[Job], machines: &[Machine], plan: &[Placed]) -> Vec<f64> {
    let step = |p: &Placed| &jobs[p.job].steps[p.step];
    plan.iter().map(|p| {
        let before = plan.iter().filter(|q| q.machine == p.machine && q.begin < p.begin).max_by(|a, b| a.begin.total_cmp(&b.begin)).map_or(machines[p.machine].last, |q| step(q).key);
        p.begin - if before == step(p).key { 0.0 } else { step(p).setup }
    }).collect()
}

/// What sets the day on which a job is done: for each step the time that it waits for material, the time that it waits for its machine, and
/// the time that it runs with setting up. All of them together are the time from now to its end. The last number is when each ends.
fn sets(jobs: &[Job], machines: &[Machine], plan: &[Placed], job: usize) -> Vec<(&'static str, Placed, f64, f64)> {
    let mut mine: Vec<(Placed, f64)> = plan.iter().copied().zip(from_setup(jobs, machines, plan)).filter(|(p, _)| p.job == job).collect();
    mine.sort_by_key(|(p, _)| p.step);
    let (mut ready, mut out) = (0.0f64, vec![]);
    for (p, from) in mine {
        let there = ready.max(jobs[job].from).max(jobs[job].steps[p.step].from);
        let start = from.max(there);
        out.extend([("material", p, there - ready, there), ("machine", p, start - there, start), ("work", p, p.end - start, p.end)].into_iter().filter(|s| s.2 > 1e-9));
        ready = p.end;
    }
    out
}

/// What lateness costs: for each job its weight, times how long after its day it is done. Being done sooner decides between equals.
fn late(jobs: &[Job], plan: &[Placed]) -> f64 {
    let mut done = vec![0.0f64; jobs.len()];
    for p in plan { done[p.job] = done[p.job].max(p.end) }
    sum(jobs.iter().zip(&done).map(|(j, d)| j.weight * ((d - j.due).max(0.0) + d * 1e-4)))
}

/// The rules that people use, as orders of steps: earliest date first, least room first, most worth per hour first, shortest first.
fn rules(jobs: &[Job]) -> Vec<Vec<usize>> {
    let length = |j: &Job| sum(j.steps.iter().map(|s| s.time + s.setup));
    let score: [&dyn Fn(&Job) -> f64; 4] = [&|j| j.due, &|j| j.due - length(j), &|j| -j.weight / length(j).max(1.0), &|j| length(j)];
    score.iter().map(|s| {
        let mut by: Vec<usize> = (0..jobs.len()).collect();
        by.sort_by(|&a, &b| s(&jobs[a]).total_cmp(&s(&jobs[b])).then(jobs[a].id.cmp(&jobs[b].id)));
        by.into_iter().flat_map(|j| std::iter::repeat_n(j, jobs[j].steps.len())).collect()
    }).collect()
}

/// Moves steps about for as long as it helps (simulated annealing): at first also to worse plans, less and less often.
fn search(jobs: &[Job], machines: &[Machine], starts: Vec<Vec<usize>>, tries: usize, cost: &dyn Fn(&[Job], &[Placed]) -> f64) -> (Vec<usize>, f64) {
    let worth = |o: &[usize]| cost(jobs, &play(jobs, machines, o));
    let (mut order, mut now) = starts.into_iter().map(|o| { let c = worth(&o); (o, c) }).min_by(|a, b| a.1.total_cmp(&b.1)).expect("there is a rule");
    let (mut best, mut least, n) = (order.clone(), now, order.len());
    if n < 2 { return (best, least) }
    let mut luck = Luck(7);
    let (hot, cold) = (now.max(1e-9) * 0.05, now.max(1e-9) * 1e-5);
    for t in 0..tries {
        let heat = hot * (cold / hot as f64).powf(t as f64 / tries as f64);
        let (a, b) = ((luck.next() * n as f64) as usize, (luck.next() * n as f64) as usize);
        if order[a] == order[b] { continue }
        let mut new = order.clone();
        if luck.next() < 0.5 { new.swap(a, b) } else { let j = new.remove(a); new.insert(b, j) }
        let c = worth(&new);
        if c < now || luck.next() < ((now - c) / heat).exp() { (order, now) = (new, c); if now < least - 1e-9 { (best, least) = (order.clone(), now) } }
    }
    (best, least)
}

/// How long work took against its plan, for each step if it ran often enough, else for its machine, else for all work.
struct Past { step: BTreeMap<i64, Vec<f64>>, machine: BTreeMap<i64, Vec<f64>>, all: Vec<f64> }
impl Past {
    fn new() -> Past { Past { step: BTreeMap::new(), machine: BTreeMap::new(), all: vec![] } }
    fn add(&mut self, step: i64, machine: i64, ratio: f64) {
        for v in [self.step.entry(step).or_default(), self.machine.entry(machine).or_default(), &mut self.all] { let k = v.partition_point(|x| *x < ratio); v.insert(k, ratio) }
    }
    fn of(&self, step: i64, machine: i64) -> Option<&[f64]> {
        [self.step.get(&step), self.machine.get(&machine), Some(&self.all)].into_iter().flatten().find(|v| v.len() >= FEW).map(Vec::as_slice)
    }
}

/// When each job is done in each of the draws, if the machines keep to the order of the plan. The same draw gives a step the same luck
/// in every plan, so two plans differ by what was changed and not by chance.
fn draws(jobs: &[Job], machines: &[Machine], plan: &[Placed], past: &Past) -> Vec<Vec<f64>> {
    let mut plan = plan.to_vec();
    plan.sort_by(|a, b| a.begin.total_cmp(&b.begin).then(a.step.cmp(&b.step)));
    let mut out = vec![Vec::with_capacity(DRAWS); jobs.len()];
    for draw in 0..DRAWS {
        let luck = |a: i64, b: usize| Luck(draw as u64 ^ (a as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15) ^ (b as u64 + 1).wrapping_mul(0xc2b2_ae3d_27d4_eb4f)).next();
        let mut lane: Vec<(f64, i64)> = machines.iter().map(|m| {
            // A machine that stands still: the past stops that lasted longer than this one has until now.
            let longer: Vec<f64> = m.down.map_or(vec![], |d| m.stops.iter().filter(|s| **s > d).map(|s| s - d).collect());
            (if longer.is_empty() { m.free } else { longer[(luck(-m.id, 0) * longer.len() as f64) as usize] }, m.last)
        }).collect();
        let mut ready: Vec<f64> = jobs.iter().map(|j| j.from).collect();
        for p in &plan {
            let (step, m) = (&jobs[p.job].steps[p.step], &mut lane[p.machine]);
            let time = past.of(step.key, machines[p.machine].id).map_or(step.time, |r| step.plan * r[(luck(jobs[p.job].id, p.step) * r.len() as f64) as usize]);
            let end = ready[p.job].max(step.from).max(m.0 + if m.1 == step.key { 0.0 } else { step.setup }) + time;
            (*m, ready[p.job]) = ((end, step.key), end);
        }
        for (o, r) in out.iter_mut().zip(ready) { o.push(r) }
    }
    out
}

fn job(v: &Value, hours: &Hours, places: &BTreeMap<i64, usize>, past: &Past) -> Result<Job, String> {
    let id = v["id"].as_i64().unwrap_or(0);
    let steps: Vec<Step> = list(v, "steps").iter().map(|s| {
        let on: Vec<usize> = list(s, "on").iter().filter_map(|m| places.get(&m.as_i64()?).copied()).collect();
        let (key, plan) = (s["key"].as_i64().unwrap_or(0), num(&s["time"]));
        if on.is_empty() || !plan.is_finite() || plan < 0.0 { return Err(format!("A step of job {id} can't be read.")) }
        let first = *places.iter().find(|p| *p.1 == on[0]).expect("it was just found").0;
        Ok(Step { key, from: hours.worked(num(&s["from"])), setup: num(&s["setup"]).max(0.0), plan, time: past.of(key, first).map_or(plan, |r| plan * middle(r)), on })
    }).collect::<Result<_, _>>()?;
    if steps.is_empty() { return Err(format!("Job {id} has no steps.")) }
    Ok(Job { id, from: hours.worked(num(&v["from"])), due: hours.worked(num(&v["due"])), weight: num(&v["weight"]).max(1.0), steps })
}

pub fn run(given: &Value) -> Result<Value, String> {
    let hours = Hours::read(&given["open"])?;
    let mut past = Past::new();
    let (mut inside, mut tried) = (0usize, 0usize);
    for r in list(given, "past") {
        let (step, machine, ratio) = (r["key"].as_i64().unwrap_or(0), r["machine"].as_i64().unwrap_or(0), num(&r["took"]) / num(&r["plan"]));
        if !(ratio.is_finite() && ratio > 0.0) { continue }
        // Was the range that should hold 8 of 10 right, as it stood before this one ran? It holds that many whatever the shape of the past.
        if let Some(v) = past.of(step, machine) {
            let n = v.len() as f64 + 1.0;
            let (low, high) = ((n * 0.1).floor() as usize, (n * 0.9).ceil() as usize);
            tried += 1;
            inside += usize::from((low == 0 || ratio >= v[low - 1]) && (high > v.len() || ratio <= v[high - 1]));
        }
        past.add(step, machine, ratio);
    }
    let machines: Vec<Machine> = list(given, "machines").iter().map(|m| {
        let (down, mut stops) = (m["down"].as_f64(), list(m, "stops").iter().map(num).collect::<Vec<_>>());
        stops.sort_by(f64::total_cmp);
        let longer: Vec<f64> = down.map_or(vec![], |d| stops.iter().filter(|s| **s > d).map(|s| s - d).collect());
        // Longer than every stop before: nobody knows, so it is planned as if it were back after as long again.
        let free = down.map_or(0.0, |d| if longer.is_empty() { d.max(1.0) } else { middle(&longer) });
        Machine { id: m["id"].as_i64().unwrap_or(0), last: m["last"].as_i64().unwrap_or(-1), down, stops, free }
    }).collect();
    let places: BTreeMap<i64, usize> = machines.iter().enumerate().map(|(n, m)| (m.id, n)).collect();
    let jobs: Vec<Job> = list(given, "jobs").iter().map(|j| job(j, &hours, &places, &past)).collect::<Result<_, _>>()?;
    let steps: usize = jobs.iter().map(|j| j.steps.len()).sum();
    if steps > 5000 { return Err("That is more work than can be planned at once.".into()) }
    let tries = |n: usize| (6_000_000 / (n * n).max(1)).clamp(300, 40_000);
    let sure = past.all.len() >= FEW;
    let chance = |v: &[f64], due: f64| v.iter().filter(|d| **d <= due + 1e-9).count() as f64 / v.len() as f64;
    let done = |jobs: &[Job], plan: &[Placed]| { let mut d = vec![0.0f64; jobs.len()]; for p in plan { d[p.job] = d[p.job].max(p.end) } d };
    let mut out = json!({ "jobs": [], "steps": [], "machines": [], "check": if tried > 0 { let (low, high) = wilson(inside as f64, tried as f64); json!({ "of": tried, "inside": inside, "low": low, "high": high }) } else { Value::Null }, "sure": sure });
    let (order, cost) = if jobs.is_empty() { (vec![], 0.0) } else { search(&jobs, &machines, rules(&jobs), tries(steps), &late) };
    let plan = play(&jobs, &machines, &order);
    let drawn = if sure && !jobs.is_empty() { draws(&jobs, &machines, &plan, &past) } else { vec![] };
    if !jobs.is_empty() {
        let (ends, simple) = (done(&jobs, &plan), play(&jobs, &machines, &rules(&jobs)[0]));
        let (by_rule, begins) = (done(&jobs, &simple), from_setup(&jobs, &machines, &plan));
        out["jobs"] = jobs.iter().enumerate().map(|(n, j)| {
            let mut v = drawn.get(n).cloned().unwrap_or_default();
            v.sort_by(f64::total_cmp);
            let alone = done(std::slice::from_ref(j), &play(std::slice::from_ref(j), &machines, &vec![0; j.steps.len()]))[0];
            json!({ "id": j.id, "begin": hours.opens(plan.iter().zip(&begins).filter(|p| p.0.job == n).map(|p| *p.1).fold(f64::INFINITY, f64::min)), "end": hours.clock(ends[n]), "late": ends[n] > j.due + 1e-9,
                "rule": hours.clock(by_rule[n]), "rule_late": by_rule[n] > j.due + 1e-9, "alone_late": alone > j.due + 1e-9,
                "chance": if sure { json!(chance(&v, j.due)) } else { Value::Null }, "safe": if sure { json!(hours.clock(at(&v, 0.9))) } else { Value::Null } })
        }).collect();
        out["steps"] = plan.iter().zip(&begins).map(|(p, from)| json!({ "job": jobs[p.job].id, "step": p.step, "key": jobs[p.job].steps[p.step].key, "machine": machines[p.machine].id, "begin": hours.opens(*from), "end": hours.clock(p.end) })).collect();
        // The machine that holds everything up is the one where a little less time saves the most lateness. How full a machine is only hints at it.
        let missed = |c: f64, ends: &[f64]| c - sum(jobs.iter().zip(ends).map(|(j, d)| j.weight * d * 1e-4));
        let base = missed(cost, &ends).max(0.0);
        out["machines"] = machines.iter().enumerate().map(|(n, m)| {
            let load = sum(plan.iter().filter(|p| p.machine == n).map(|p| p.end - p.begin));
            let saved = if base > 0.0 && load > 0.0 {
                let mut quick = jobs.clone();
                for p in &plan { if p.machine == n { quick[p.job].steps[p.step].time *= EASIER } }
                let (o, c) = search(&quick, &machines, vec![order.clone()], tries(steps) / 8, &late);
                let ends = done(&quick, &play(&quick, &machines, &o));
                Some((1.0 - (missed(c, &ends) / base).clamp(0.0, 1.0)).max(0.0))
            } else { None };
            json!({ "id": m.id, "load": load, "until": hours.clock(plan.iter().filter(|p| p.machine == n).map(|p| p.end).fold(m.free, f64::max)), "saves": saved })
        }).collect();
    }
    if !given["ask"].is_null() {
        // One more job, in three ways: nobody gives way, it goes first, and what is best for all of them together.
        let new = job(&given["ask"], &hours, &places, &past)?;
        let (mut all, n, k) = (jobs.clone(), jobs.len(), new.steps.len());
        let due = new.due;
        all.push(new);
        let behind: Vec<usize> = order.iter().copied().chain(std::iter::repeat_n(n, k)).collect();
        let ahead: Vec<usize> = std::iter::repeat_n(n, k).chain(order.iter().copied()).collect();
        let (shared, _) = search(&all, &machines, [rules(&all), vec![behind.clone(), ahead.clone()]].concat(), tries(steps + k), &late);
        out["ask"] = [("behind", behind), ("ahead", ahead), ("shared", shared)].into_iter().map(|(way, o)| {
            let plan = play(&all, &machines, &o);
            let ends = done(&all, &plan);
            let mut one = json!({ "way": way, "end": hours.clock(ends[n]), "late": ends[n] > due + 1e-9, "chance": null, "safe": null, "others": [] });
            let after = if sure { draws(&all, &machines, &plan, &past) } else { vec![] };
            if sure {
                let mut v = after[n].clone();
                v.sort_by(f64::total_cmp);
                (one["chance"], one["safe"]) = (json!(chance(&v, due)), json!(hours.clock(at(&v, 0.9))));
            }
            one["sets"] = sets(&all, &machines, &plan, n).into_iter().map(|(what, p, time, until)| json!({ "what": what, "key": all[n].steps[p.step].key, "machine": machines[p.machine].id, "time": time, "until": hours.opens(until) })).collect();
            one["others"] = jobs.iter().enumerate().filter_map(|(i, j)| {
                let (was, is) = if sure { (chance(&drawn[i], j.due), chance(&after[i], j.due)) } else { (f64::from(out["jobs"][i]["late"] == false), f64::from(ends[i] <= j.due + 1e-9)) };
                ((was - is).abs() >= 0.02).then(|| json!({ "id": j.id, "was": was, "is": is, "end": hours.clock(ends[i]) }))
            }).collect();
            one
        }).collect();
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn shop(table: &[&[(usize, f64)]]) -> (Vec<Job>, Vec<Machine>) {
        let wide = table.iter().flat_map(|r| r.iter().map(|s| s.0)).max().unwrap() + 1;
        let jobs = table.iter().enumerate().map(|(n, r)| Job { id: n as i64, from: 0.0, due: 0.0, weight: 1.0, steps: r.iter().enumerate().map(|(k, (m, t))| Step { key: (n * 100 + k) as i64, on: vec![*m], from: 0.0, setup: 0.0, plan: *t, time: *t }).collect() }).collect();
        (jobs, (0..wide).map(|m| Machine { id: m as i64, last: -1, down: None, stops: vec![], free: 0.0 }).collect())
    }
    fn whole(_: &[Job], plan: &[Placed]) -> f64 { plan.iter().map(|p| p.end).fold(0.0, f64::max) }

    /// Nothing overlaps on a machine or in a job, and nothing starts before it may.
    fn sound(jobs: &[Job], machines: &[Machine], plan: &[Placed]) {
        for (a, p) in plan.iter().enumerate() {
            assert!(jobs[p.job].steps[p.step].on.contains(&p.machine) && p.begin + 1e-9 >= jobs[p.job].from.max(jobs[p.job].steps[p.step].from).max(machines[p.machine].free));
            assert!((p.end - p.begin - jobs[p.job].steps[p.step].time).abs() < 1e-6);
            for q in &plan[a + 1..] {
                let key = |x: &Placed| jobs[x.job].steps[x.step].key;
                if p.machine == q.machine { let (x, y) = if p.begin <= q.begin { (p, q) } else { (q, p) }; assert!(x.end + if key(x) == key(y) { 0.0 } else { jobs[y.job].steps[y.step].setup } <= y.begin + 1e-6 || key(x) == key(y) && x.end <= y.begin + 1e-6 || between(plan, x, y), "{x:?} {y:?}") }
                if p.job == q.job { let (x, y) = if p.step < q.step { (p, q) } else { (q, p) }; assert!(x.end <= y.begin + 1e-6) }
            }
        }
    }
    /// Another step stands between two on one machine, so the change of tools is counted against that one.
    fn between(plan: &[Placed], x: &Placed, y: &Placed) -> bool { x.end <= y.begin + 1e-6 && plan.iter().any(|z| z.machine == x.machine && z.begin >= x.end - 1e-6 && z.end <= y.begin + 1e-6) }

    #[test]
    fn the_known_best_plan_of_fisher_and_thompson_is_found() {
        // Fisher and Thompson, 1963, "ft06": the best plan takes 55.
        let (jobs, machines) = shop(&[
            &[(2, 1.), (0, 3.), (1, 6.), (3, 7.), (5, 3.), (4, 6.)], &[(1, 8.), (2, 5.), (4, 10.), (5, 10.), (0, 10.), (3, 4.)], &[(2, 5.), (3, 4.), (5, 8.), (0, 9.), (1, 1.), (4, 7.)],
            &[(1, 5.), (0, 5.), (2, 5.), (3, 3.), (4, 8.), (5, 9.)], &[(2, 9.), (1, 3.), (4, 5.), (5, 4.), (0, 3.), (3, 1.)], &[(1, 3.), (3, 3.), (5, 9.), (0, 10.), (4, 4.), (2, 1.)],
        ]);
        let (order, cost) = search(&jobs, &machines, rules(&jobs), 40_000, &whole);
        sound(&jobs, &machines, &play(&jobs, &machines, &order));
        assert_eq!(cost, 55.0);
    }

    fn every(left: &mut Vec<usize>, order: &mut Vec<usize>, see: &mut dyn FnMut(&[usize])) {
        if left.iter().all(|n| *n == 0) { return see(order) }
        for j in 0..left.len() { if left[j] > 0 { left[j] -= 1; order.push(j); every(left, order, see); order.pop(); left[j] += 1 } }
    }

    #[test]
    fn small_cases_match_every_order_there_is() {
        let mut luck = Luck(3);
        for _ in 0..12 {
            let mut roll = |n: f64| (luck.next() * n).floor();
            let jobs: Vec<Job> = (0..3).map(|n| Job { id: n, from: roll(5.0), due: 4.0 + roll(14.0), weight: 1.0 + roll(9.0), steps: (0..3).map(|_| {
                let m = roll(3.0) as usize;
                Step { key: roll(4.0) as i64, on: if roll(3.0) == 0.0 { vec![m, (m + 1) % 3] } else { vec![m] }, from: roll(2.0) * roll(8.0), setup: roll(3.0), plan: 1.0, time: 1.0 + roll(6.0) }
            }).collect() }).collect();
            let machines: Vec<Machine> = (0..3).map(|m| Machine { id: m, last: -1, down: None, stops: vec![], free: roll(3.0) }).collect();
            let mut least = f64::INFINITY;
            every(&mut vec![3; 3], &mut vec![], &mut |o| least = least.min(late(&jobs, &play(&jobs, &machines, o))));
            let (order, cost) = search(&jobs, &machines, rules(&jobs), 20_000, &late);
            sound(&jobs, &machines, &play(&jobs, &machines, &order));
            assert!((cost - least).abs() < 1e-9, "{cost} {least}");
        }
    }

    #[test]
    fn work_stops_when_the_company_closes() {
        let hours = Hours(vec![(0.0, 60.0), (100.0, 160.0)]);
        assert_eq!([0.0, 60.0, 61.0, 120.0, 130.0].map(|w| hours.clock(w)), [0.0, 60.0, 101.0, 160.0, 170.0]);
        assert_eq!([0.0, 60.0, 61.0, 120.0].map(|w| hours.opens(w)), [0.0, 100.0, 101.0, 160.0]); // What begins when a shift ends begins with the next one.
        assert_eq!([0.0, 60.0, 80.0, 101.0, 500.0].map(|c| hours.worked(c)), [0.0, 60.0, 60.0, 61.0, 120.0]);
    }

    fn given(past: Value) -> Value {
        json!({ "open": [[0, 480], [1440, 1920], [2880, 3360], [4320, 4800]], "machines": [{ "id": 1 }, { "id": 2 }], "past": past,
            "jobs": [{ "id": 10, "from": 0, "due": 480, "weight": 100, "steps": [{ "key": 1, "on": [1], "setup": 0, "time": 240 }, { "key": 2, "on": [2], "setup": 0, "time": 200 }] },
                { "id": 11, "from": 0, "due": 1920, "weight": 100, "steps": [{ "key": 3, "on": [1], "setup": 0, "time": 200 }] }] })
    }

    #[test]
    fn a_chance_is_only_given_when_the_past_says_something() {
        let said = run(&given(json!([]))).unwrap();
        assert!(said["jobs"][0]["chance"].is_null() && said["jobs"][0]["late"] == false && said["check"].is_null());
        // Work that took from as planned to a third longer: 240 + 200 fits into 480 minutes for up to 9% more, which is 1 of 4 here.
        let past: Vec<Value> = (0..200).map(|n| json!({ "key": 1 + n % 3, "machine": 1 + n % 2, "plan": 100, "took": 100 + 10 * (n / 6 % 4) })).collect();
        let said = run(&given(json!(past))).unwrap();
        let chance = said["jobs"][0]["chance"].as_f64().unwrap();
        assert!((0.1..0.45).contains(&chance), "{chance}");
        assert_eq!(said["jobs"][1]["chance"], 1.0);
        let check = &said["check"];
        assert!(check["of"].as_i64().unwrap() > 150 && check["inside"].as_f64().unwrap() / check["of"].as_f64().unwrap() >= 0.75, "{check}");
    }

    #[test]
    fn one_more_promise_shows_who_pays_for_it() {
        let past: Vec<Value> = (0..60).map(|n| json!({ "key": 1 + n % 3, "machine": 1 + n % 2, "plan": 100, "took": 98 + n % 5 })).collect();
        let mut g = given(json!(past));
        g["ask"] = json!({ "id": -1, "from": 0, "due": 480, "weight": 50, "steps": [{ "key": 9, "on": [1], "setup": 0, "time": 230 }] });
        let said = run(&g).unwrap();
        let way = |w: &str| said["ask"].as_array().unwrap().iter().find(|a| a["way"] == w).unwrap().clone();
        // Behind the others it fits in after them, on the same day, only if job 11 waits. That one has until tomorrow.
        assert_eq!(way("behind")["others"], json!([]));
        assert!(way("behind")["chance"].as_f64().unwrap() < 0.1);
        assert!(way("ahead")["chance"].as_f64().unwrap() > 0.99);
        assert_eq!(way("ahead")["others"][0]["id"], 10);
        assert!(way("shared")["chance"].as_f64().unwrap() > 0.2 || way("shared")["others"] == json!([]));
        // Behind the others it is the machine that sets the day, and in front of them its own work.
        let most = |w: &str| way(w)["sets"].as_array().unwrap().iter().max_by(|a, b| num(&a["time"]).total_cmp(&num(&b["time"]))).unwrap()["what"].clone();
        assert_eq!((most("behind"), most("ahead")), (json!("machine"), json!("work")));
        // With material that comes late, nothing else matters, whoever goes first. The parts add up to the time until it is done.
        g["ask"]["steps"][0]["from"] = json!(3000);
        let said = run(&g).unwrap();
        for w in said["ask"].as_array().unwrap() {
            assert_eq!(w["sets"][0]["what"], "material", "{w}");
            let hours = Hours::read(&g["open"]).unwrap();
            assert!((sum(list(w, "sets").iter().map(|s| num(&s["time"]))) - hours.worked(num(&w["end"]))).abs() < 1e-6, "{w}");
        }
    }

    #[test]
    fn the_machine_that_holds_everything_up_is_named() {
        let steps = |a: f64, b: f64| json!([{ "key": 1, "on": [1], "setup": 0, "time": a }, { "key": 2, "on": [2], "setup": 0, "time": b }]);
        let jobs: Vec<Value> = (0..5).map(|n| json!({ "id": n, "from": 0, "due": 300, "weight": 10, "steps": steps(20.0, 100.0) })).collect();
        let said = run(&json!({ "open": [[0, 5000]], "machines": [{ "id": 1 }, { "id": 2 }], "jobs": jobs })).unwrap();
        let saves = |n: usize| said["machines"][n]["saves"].as_f64().unwrap();
        assert!(saves(1) > 0.1 && saves(1) > 4.0 * saves(0), "{} {}", saves(0), saves(1));
    }

    #[test]
    fn a_machine_that_stands_still_is_planned_with_as_long_as_such_stops_last() {
        let said = run(&json!({ "open": [[0, 5000]], "machines": [{ "id": 1, "down": 30, "stops": [10, 20, 60, 90, 120] }],
            "jobs": [{ "id": 1, "from": 0, "due": 300, "weight": 1, "steps": [{ "key": 1, "on": [1], "setup": 5, "time": 100 }] }] })).unwrap();
        assert_eq!(said["jobs"][0]["begin"], 60.0); // 30, 60 or 90 minutes more.
    }
}

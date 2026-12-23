//! What an IT team should do next for its company, so that its hours bring the most.
//!
//! Every idea needs something first: the phone system, the visits, the readings of the machines. Several ideas share those, so an idea
//! that looks poor alone can be cheap once another has paid for the connection. Which set of ideas is best, with everything they share
//! paid for once, is the project selection problem, and a minimum cut in a network solves it exactly. With a limit on hours it is a
//! knapsack on top of that, and every combination that could still win is tried. Then it says in which order.
//!
//! What a company hasn't told is a range. Each number is worked out from thousands of draws, and the next question is the one whose
//! answer is worth most. No model is asked, and the same numbers always give the same plan.
//!
//!   {"asks": [{key, low, high, per?}], "ideas": [{id, loses, gain, setup, each?, upkeep, needs, ways?}], "bases": [{id, hours, each?, have?}],
//!    "known": {key: number}, "team": hours a month, "spare": [key, share, least, most] where the team didn't say, "hour": key}

use crate::stats::{Luck, enough};
use serde_json::{Map, Value, json};

const DRAWS: usize = 4000;
const YEAR: f64 = 12.0;
const SURE: f64 = 0.75; // How often an idea has to pay within a year before it is recommended.
const BINS: usize = 8;
const MOST: usize = 32;

struct Ask { key: String, low: f64, high: f64, per: Option<usize>, known: Option<f64> }
struct Way { from: f64, name: String, gain: [f64; 2], setup: [f64; 2] }
struct Idea { id: String, loses: Vec<Factor>, ways: Vec<Way>, by: Option<usize>, each: Vec<([f64; 2], usize)>, upkeep: [f64; 2], needs: Vec<usize>, model: Option<([f64; 2], Vec<Factor>)> }
struct Base { id: String, hours: [f64; 2], each: Option<([f64; 2], usize)>, have: bool }
enum Factor { Key(usize), Range([f64; 2]) }

fn pair(v: &Value) -> Result<[f64; 2], String> {
    let two = match v { Value::Number(n) => [n.as_f64().unwrap_or(-1.0); 2], v => [v[0].as_f64().ok_or("A range has two numbers.")?, v[1].as_f64().ok_or("A range has two numbers.")?] };
    if two[0] < 0.0 || two[1] < two[0] || !two[1].is_finite() { return Err("A range goes from small to large.".into()) }
    Ok(two)
}
fn list(v: &Value) -> impl Iterator<Item = &Value> { v.as_array().into_iter().flatten() }
fn named(v: &Value, k: &str) -> Result<String, String> { v[k].as_str().filter(|s| !s.is_empty()).map(String::from).ok_or(format!("Something has no {k}.")) }

/// Nine in ten draws lie between the two numbers. Around a number that can't be under zero, the middle is their geometric mean.
fn draw(range: [f64; 2], dice: &mut Luck) -> f64 {
    let [a, b] = range;
    if a == b { return a }
    let bell = (-2.0 * (1.0 - dice.next()).ln()).sqrt() * (std::f64::consts::TAU * dice.next()).cos();
    if a <= 0.0 { return (b * (bell / 1.645).abs()).min(b * 2.0) }
    ((a.ln() + b.ln()) / 2.0 + (b.ln() - a.ln()) / 3.29 * bell).exp()
}

struct Plan { asks: Vec<Ask>, ideas: Vec<Idea>, bases: Vec<Base>, hour: usize }

fn read(given: &Value) -> Result<Plan, String> {
    let keys: Vec<String> = list(&given["asks"]).map(|a| named(a, "key")).collect::<Result<_, _>>()?;
    let at = |k: &str| keys.iter().position(|x| x == k).ok_or(format!("There is no number called {k}."));
    let factors = |v: &Value| list(v).map(|f| match f.as_str() { Some(k) => at(k).map(Factor::Key), None => pair(f).map(Factor::Range) }).collect::<Result<Vec<_>, String>>();
    let each = |v: &Value| -> Result<([f64; 2], usize), String> { Ok((pair(&v["hours"])?, at(v["per"].as_str().unwrap_or(""))?)) };
    let mut asks = vec![];
    for (i, a) in list(&given["asks"]).enumerate() {
        let per = a["per"].as_str().map(at).transpose()?;
        if per.is_some_and(|p| p >= i) { return Err("A number can only rest on one before it.".into()) }
        let known = given["known"][&keys[i]].as_f64();
        if known.is_some_and(|v| !(0.0..=1e12).contains(&v)) { return Err("That number can't be right.".into()) }
        let [low, high] = pair(&json!([a["low"], a["high"]]))?;
        asks.push(Ask { key: keys[i].clone(), low, high, per, known });
    }
    let bases: Vec<Base> = list(&given["bases"]).map(|b| Ok(Base { id: named(b, "id")?, hours: pair(&b["hours"])?, each: if b["each"].is_object() { Some(each(&b["each"])?) } else { None }, have: b["have"] == json!(true) })).collect::<Result<_, String>>()?;
    let mut ideas = vec![];
    for i in list(&given["ideas"]) {
        let needs = list(&i["needs"]).map(|n| bases.iter().position(|b| Some(b.id.as_str()) == n.as_str()).ok_or("An idea needs something that isn't listed.".to_string())).collect::<Result<_, _>>()?;
        let ways: Vec<Way> = list(&i["ways"]).map(|w| Ok(Way { from: w["from"].as_f64().unwrap_or(0.0), name: named(w, "way")?, gain: pair(&w["gain"])?, setup: pair(&w["setup"])? })).collect::<Result<_, String>>()?;
        if ways.is_empty() { return Err("An idea has no way to do it.".into()) }
        let model = if i["model"].is_object() { Some((pair(&i["model"]["seconds"])?, factors(&i["model"]["asked"])?)) } else { None };
        ideas.push(Idea { id: named(i, "id")?, loses: factors(&i["loses"])?, ways, by: i["by"].as_str().map(at).transpose()?, each: list(&i["each"]).map(each).collect::<Result<_, _>>()?, upkeep: pair(&i["upkeep"])?, needs, model });
    }
    if ideas.is_empty() || ideas.len() > MOST { return Err(format!("Between one and {MOST} ideas.")) }
    Ok(Plan { asks, ideas, bases, hour: at(given["hour"].as_str().unwrap_or(""))? })
}

struct Seen { facts: Vec<Vec<f64>>, stake: Vec<Vec<f64>>, brings: Vec<Vec<f64>>, setup: Vec<Vec<f64>>, base: Vec<Vec<f64>>, ways: Vec<usize>, asked: Vec<Vec<f64>> }

fn look(p: &Plan) -> Seen {
    let mut dice = Luck(20_261_223);
    let (n, m) = (p.ideas.len(), p.bases.len());
    let mut s = Seen { facts: vec![vec![]; p.asks.len()], stake: vec![vec![]; n], brings: vec![vec![]; n], setup: vec![vec![]; n], base: vec![vec![]; m], ways: vec![0; n], asked: vec![vec![]; n] };
    // The way that fits the size is decided once, at the middle of what is known, since a company picks one.
    let mut middle: Vec<f64> = vec![];
    for a in &p.asks { let v = a.known.unwrap_or(if a.low > 0.0 { (a.low * a.high).sqrt() } else { a.high / 2.0 } * a.per.map_or(1.0, |q| middle[q])); middle.push(v) }
    for (i, idea) in p.ideas.iter().enumerate() { let size = idea.by.map_or(0.0, |k| middle[k]); s.ways[i] = idea.ways.iter().rposition(|w| w.from <= size).unwrap_or(0) }
    for _ in 0..DRAWS {
        let mut f: Vec<f64> = vec![];
        // People round, so a number that was given is still a little uncertain.
        for a in &p.asks { let v = match a.known { Some(v) => v * draw([0.92, 1.0 / 0.92], &mut dice), None => draw([a.low, a.high], &mut dice) * a.per.map_or(1.0, |q| f[q]) }; f.push(v) }
        let hour = f[p.hour];
        let product = |all: &[Factor], dice: &mut Luck| all.iter().map(|x| match x { Factor::Key(k) => f[*k], Factor::Range(r) => draw(*r, dice) }).product::<f64>();
        for (i, idea) in p.ideas.iter().enumerate() {
            let way = &idea.ways[s.ways[i]];
            let stake = product(&idea.loses, &mut dice);
            s.stake[i].push(stake);
            s.brings[i].push(stake * draw(way.gain, &mut dice).min(1.0) - draw(idea.upkeep, &mut dice) * hour);
            s.setup[i].push(draw(way.setup, &mut dice) + idea.each.iter().map(|(r, k)| draw(*r, &mut dice) * f[*k]).sum::<f64>());
            if let Some((seconds, asked)) = &idea.model { let v = product(asked, &mut dice) * draw(*seconds, &mut dice); s.asked[i].push(v) }
        }
        for (b, base) in p.bases.iter().enumerate() { s.base[b].push(if base.have { 0.0 } else { draw(base.hours, &mut dice) + base.each.map_or(0.0, |(r, k)| draw(r, &mut dice) * f[k]) }) }
        for (k, v) in f.iter().enumerate() { s.facts[k].push(*v) }
    }
    s
}

fn mean(v: &[f64]) -> f64 { v.iter().sum::<f64>() / v.len().max(1) as f64 }
fn at(sorted: &[f64], share: f64) -> f64 { sorted[((sorted.len() - 1) as f64 * share).round() as usize] }
fn sorted(v: &[f64]) -> Vec<f64> { let mut v = v.to_vec(); v.sort_by(f64::total_cmp); v }

/// The best set of ideas when what they share is paid for once: Picard's closure as a minimum cut, with shortest paths first (Edmonds and Karp).
pub fn select(worth: &[f64], needs: &[Vec<usize>], cost: &[f64]) -> (Vec<bool>, f64) {
    let (n, m) = (worth.len(), cost.len());
    let (from, to, size) = (n + m, n + m + 1, n + m + 2);
    let endless = 1.0 + worth.iter().map(|v| v.abs()).sum::<f64>() + cost.iter().sum::<f64>();
    let mut left = vec![vec![0.0; size]; size];
    for i in 0..n {
        if worth[i] > 0.0 { left[from][i] = worth[i] } else { left[i][to] = -worth[i] }
        for &b in &needs[i] { left[i][n + b] = endless }
    }
    for b in 0..m { left[n + b][to] = cost[b] }
    let tiny = endless * 1e-12;
    loop {
        let mut before = vec![usize::MAX; size];
        before[from] = from;
        let mut line = std::collections::VecDeque::from([from]);
        while let Some(u) = line.pop_front() { for v in 0..size { if before[v] == usize::MAX && left[u][v] > tiny { before[v] = u; line.push_back(v) } } }
        if before[to] == usize::MAX {
            let taken: Vec<bool> = (0..n).map(|i| before[i] != usize::MAX).collect();
            let total = total(&taken, worth, needs, cost);
            return (taken, total);
        }
        let mut flow = f64::INFINITY;
        let mut v = to;
        while v != from { flow = flow.min(left[before[v]][v]); v = before[v] }
        v = to;
        while v != from { let u = before[v]; left[u][v] -= flow; left[v][u] += flow; v = u }
    }
}

fn used(taken: &[bool], needs: &[Vec<usize>], m: usize) -> Vec<bool> { let mut out = vec![false; m]; for (i, t) in taken.iter().enumerate() { if *t { for &b in &needs[i] { out[b] = true } } } out }
fn total(taken: &[bool], worth: &[f64], needs: &[Vec<usize>], cost: &[f64]) -> f64 { taken.iter().zip(worth).filter(|(t, _)| **t).map(|(_, v)| v).sum::<f64>() - used(taken, needs, cost.len()).iter().zip(cost).filter(|(u, _)| **u).map(|(_, c)| c).sum::<f64>() }

/// The best set that fits into the hours there are. What is left out can't bring more than its own worth, which rules out most combinations.
pub fn within(worth: &[f64], needs: &[Vec<usize>], cost: &[f64], hours: &[f64], shared: &[f64], most: f64) -> Vec<bool> {
    struct Try<'a> { worth: &'a [f64], needs: &'a [Vec<usize>], cost: &'a [f64], hours: &'a [f64], shared: &'a [f64], most: f64, rest: Vec<f64>, order: Vec<usize>, best: (f64, Vec<bool>) }
    fn go(t: &mut Try, k: usize, taken: &mut Vec<bool>, open: &mut Vec<bool>, spent: f64, value: f64) {
        if value > t.best.0 + 1e-9 { t.best = (value, taken.clone()) }
        if k == t.order.len() || value + t.rest[k] <= t.best.0 + 1e-9 { return }
        let i = t.order[k];
        let fresh: Vec<usize> = t.needs[i].iter().copied().filter(|b| !open[*b]).collect();
        let more = t.hours[i] + fresh.iter().map(|b| t.shared[*b]).sum::<f64>();
        if spent + more <= t.most {
            taken[i] = true;
            for b in &fresh { open[*b] = true }
            let v = value + t.worth[i] - fresh.iter().map(|b| t.cost[*b]).sum::<f64>();
            go(t, k + 1, taken, open, spent + more, v);
            taken[i] = false;
            for b in &fresh { open[*b] = false }
        }
        go(t, k + 1, taken, open, spent, value);
    }
    let mut order: Vec<usize> = (0..worth.len()).filter(|i| worth[*i] > 0.0).collect();
    order.sort_by(|a, b| worth[*b].total_cmp(&worth[*a]));
    let mut rest = vec![0.0; order.len() + 1];
    for k in (0..order.len()).rev() { rest[k] = rest[k + 1] + worth[order[k]] }
    let mut t = Try { worth, needs, cost, hours, shared, most, rest, order, best: (0.0, vec![false; worth.len()]) };
    go(&mut t, 0, &mut vec![false; worth.len()], &mut vec![false; cost.len()], 0.0, 0.0);
    t.best.1
}

/// The order in which the chosen ideas bring money soonest: first what brings most for each hour, with what it still has to connect counted in.
fn order(taken: &[bool], brings: &[f64], needs: &[Vec<usize>], hours: &[f64], shared: &[f64]) -> Vec<usize> {
    let mut open = vec![false; shared.len()];
    let mut left: Vec<usize> = (0..taken.len()).filter(|i| taken[*i]).collect();
    let mut out = vec![];
    // Up to eight are tried in every order. That is exact, and there are never more than 40,320 of them.
    if left.len() <= 8 && !left.is_empty() {
        fn all(left: &mut Vec<usize>, k: usize, f: &mut dyn FnMut(&[usize])) { if k == left.len() { return f(left) } for i in k..left.len() { left.swap(k, i); all(left, k + 1, f); left.swap(k, i) } }
        let mut best = (f64::INFINITY, left.clone());
        all(&mut left, 0, &mut |way| {
            let (mut open, mut done, mut late) = (vec![false; shared.len()], 0.0, 0.0);
            for &i in way { done += hours[i]; for &b in &needs[i] { if !open[b] { open[b] = true; done += shared[b] } } late += done * brings[i] }
            if late < best.0 - 1e-9 { best = (late, way.to_vec()) }
        });
        return best.1;
    }
    while !left.is_empty() {
        let rate = |i: usize| brings[i] / (hours[i] + needs[i].iter().filter(|b| !open[**b]).map(|b| shared[*b]).sum::<f64>()).max(1e-9);
        let (k, _) = left.iter().enumerate().max_by(|a, b| rate(*a.1).total_cmp(&rate(*b.1))).expect("not empty");
        let i = left.remove(k);
        for &b in &needs[i] { open[b] = true }
        out.push(i);
    }
    out
}

fn plain(s: &str) -> String { s.to_lowercase().replace('\u{2019}', "'").split(|c: char| !c.is_alphanumeric() && !"'$%.,".contains(c)).filter(|w| !w.is_empty()).collect::<Vec<_>>().join(" ") }
/// A stem of at least four letters also stands for longer words, and a shorter one has to be the word itself.
fn stands(said: &str, stem: &str) -> Option<usize> {
    let said = said.replace(['.', ',', '%', '$'], " ");
    said.match_indices(stem).find(|(i, _)| (*i == 0 || said.as_bytes()[i - 1] == b' ') && (stem.len() > 4 || said[i + stem.len()..].trim_start_matches('s').chars().next().is_none_or(|c| !c.is_alphanumeric()))).map(|(i, _)| i)
}

/// The industry that a sentence names, and the numbers in it with what they count. The longest name wins, and then the one said first.
pub fn hear(given: &Value) -> Result<Value, String> {
    let said = plain(given["hear"].as_str().ok_or("Say what your company does.")?);
    let mut best: Option<(usize, usize, &Value)> = None;
    for i in list(&given["industries"]) {
        for w in list(&i["words"]).filter_map(Value::as_str) {
            let Some(place) = stands(&said, &plain(w)) else { continue };
            // An industry of its own counts for more than the sector around it.
            let much = w.len() + i["code"].as_str().map_or(0, |c| if c.contains('-') || c.len() < 3 { 0 } else { c.len() });
            if best.is_none_or(|(m, p, _)| much > m || much == m && place < p) { best = Some((much, place, i)) }
        }
    }
    let words: Vec<&str> = said.split(' ').collect();
    let number = |w: &str| -> Option<f64> {
        let bare = w.trim_matches(|c: char| "$%.,'".contains(c)).replace(',', "");
        let (bare, times) = match bare.strip_suffix('k') { Some(b) => (b.to_string(), 1e3), None => match bare.strip_suffix('m') { Some(b) => (b.to_string(), 1e6), None => (bare, 1.0) } };
        let v = bare.parse::<f64>().ok().or_else(|| ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"].iter().position(|s| *s == bare).filter(|n| *n > 1).map(|n| n as f64))?;
        Some(v * times / if w.trim_end_matches(['.', ',']).ends_with('%') { 100.0 } else { 1.0 })
    };
    let (mut found, mut team) = (Map::new(), None);
    let has = |of: &Value| best.is_none_or(|(_, _, i)| of == "office" || i["own"] == *of || list(&i["kinds"]).any(|k| k == of));
    for (i, w) in words.iter().enumerate() {
        let Some(mut v) = number(w) else { continue };
        let mut from = i + 1;
        match words.get(from) { Some(&"thousand") => { v *= 1e3; from += 1 } Some(&"million") => { v *= 1e6; from += 1 } Some(&"percent") => { v /= 100.0; from += 1 } _ => {} }
        let share = w.contains('%') || words.get(i + 1) == Some(&"percent");
        // What it counts stands behind it, up to the next number or the end of the clause, or right before it.
        let end = words[from..].iter().take(5).position(|x| number(x).is_some()).map_or(words.len().min(from + 5), |n| from + n);
        let stop = words[from..end].iter().position(|x| x.ends_with([',', '.'])).map_or(end, |n| from + n + 1);
        let (after, before) = (words[from..stop].join(" "), words[i.saturating_sub(4)..i].join(" "));
        if ["hours a month", "hours per month", "hours each month"].iter().any(|h| after.starts_with(h)) { team = Some(v); continue }
        let mut hit: Option<(usize, usize, &Value)> = None;
        for a in list(&given["asks"]) {
            if !has(&a["of"]) || found.contains_key(a["key"].as_str().unwrap_or("")) || (a["unit"] == "share") != share { continue }
            for n in list(&a["nouns"]).filter_map(Value::as_str) {
                let place = stands(&after, n).or(if share { stands(&before, n).map(|p| 40 + before.len() - p) } else { None });
                if let Some(p) = place { if hit.is_none_or(|(q, l, _)| p < q || p == q && n.len() > l) { hit = Some((p, n.len(), a)) } }
            }
        }
        if let Some((_, _, a)) = hit { found.insert(a["key"].as_str().unwrap_or("").into(), json!(v)); }
    }
    Ok(json!({"code": best.map(|(_, _, i)| &i["code"]), "numbers": found, "team": team}))
}

pub fn run(given: &Value) -> Result<Value, String> {
    let p = read(given)?;
    let s = look(&p);
    let (n, m) = (p.ideas.len(), p.bases.len());
    let hour = mean(&s.facts[p.hour]);
    let needs: Vec<Vec<usize>> = p.ideas.iter().map(|i| i.needs.clone()).collect();
    // A year of what an idea brings, without what it takes to set up. What it shares is counted apart.
    let year = |i: usize, d: usize| s.brings[i][d] * YEAR - s.setup[i][d] * s.facts[p.hour][d];
    let shared_cost = |b: usize, d: usize| s.base[b][d] * s.facts[p.hour][d];
    let worth: Vec<f64> = (0..n).map(|i| (0..DRAWS).map(|d| year(i, d)).sum::<f64>() / DRAWS as f64).collect();
    let cost: Vec<f64> = (0..m).map(|b| (0..DRAWS).map(|d| shared_cost(b, d)).sum::<f64>() / DRAWS as f64).collect();
    let (hours, shared): (Vec<f64>, Vec<f64>) = (s.setup.iter().map(|v| mean(v)).collect(), s.base.iter().map(|v| mean(v)).collect());
    // Alone, each idea has to pay for everything that it needs.
    let pays: Vec<f64> = (0..n).map(|i| (0..DRAWS).filter(|d| year(i, *d) > needs[i].iter().map(|b| shared_cost(*b, *d)).sum::<f64>()).count() as f64 / DRAWS as f64).collect();
    // An idea that brings much on average but often nothing isn't recommended: its own year has to come out ahead in 3 of 4 draws.
    let firm: Vec<bool> = (0..n).map(|i| (0..DRAWS).filter(|d| year(i, *d) > 0.0).count() as f64 >= SURE * DRAWS as f64).collect();
    let mean_worth = worth.clone();
    let worth: Vec<f64> = (0..n).map(|i| if firm[i] { worth[i] } else { worth[i].min(-1.0) }).collect();
    let (best, all) = select(&worth, &needs, &cost);
    let team = given["team"].as_f64().filter(|t| *t > 0.0).or_else(|| {
        let (k, [share, least, most]) = (p.asks.iter().position(|a| Some(a.key.as_str()) == given["spare"][0].as_str())?, [1, 2, 3].map(|n| given["spare"][n].as_f64().unwrap_or(0.0)));
        Some((at(&sorted(&s.facts[k]), 0.5) * share).round().clamp(least, most.max(least)))
    });
    let half = team.map(|t| t * YEAR / 2.0); // What isn't running after half a year hardly pays in the first one.
    // A team with few hours still begins with the best that it can finish within one year, or within two.
    let taken = match half { Some(most) => [1.0, 2.0, 4.0].iter().map(|k| within(&worth, &needs, &cost, &hours, &shared, most * k)).find(|t| t.contains(&true)).unwrap_or(vec![false; n]), None => best.clone() };
    let brings: Vec<f64> = s.brings.iter().map(|v| mean(v)).collect();
    let line = order(&taken, &brings, &needs, &hours, &shared);
    let open = used(&taken, &needs, m);
    // An idea brings nothing before it runs, so its first year is shorter the later it comes.
    let (mut done, mut there) = (0.0, vec![false; m]);
    let late: Vec<f64> = line.iter().map(|i| { done += hours[*i]; for &b in &needs[*i] { if !there[b] { there[b] = true; done += shared[b] } } team.map_or(0.0, |t| (done / t).min(YEAR)) }).collect();
    // How often the whole plan pays, with everything that is shared paid once.
    let plan: Vec<f64> = (0..DRAWS).map(|d| line.iter().zip(&late).map(|(i, l)| year(*i, d) - s.brings[*i][d] * l).sum::<f64>() - (0..m).filter(|b| open[*b]).map(|b| shared_cost(b, d)).sum::<f64>()).collect();
    let spread = sorted(&plan);
    // One after the other alone, everybody connecting for themselves, as separate tools do it.
    let apart: f64 = line.iter().map(|i| needs[*i].iter().map(|b| shared[*b]).sum::<f64>()).sum::<f64>();
    let together: f64 = (0..m).filter(|b| open[*b]).map(|b| shared[b]).sum();
    // What an answer is worth: with it the choice can be made for that part of the draws alone.
    let score = |days: &[usize]| { let w: Vec<f64> = (0..n).map(|i| days.iter().map(|d| year(i, *d)).sum::<f64>() / days.len() as f64).collect(); let c: Vec<f64> = (0..m).map(|b| days.iter().map(|d| shared_cost(b, *d)).sum::<f64>() / days.len() as f64).collect(); (w, c) };
    let mut ask: Vec<(f64, usize)> = vec![];
    for (k, a) in p.asks.iter().enumerate() {
        if a.known.is_some() || a.low == a.high { continue }
        let mut by: Vec<usize> = (0..DRAWS).collect();
        by.sort_by(|x, y| s.facts[k][*x].total_cmp(&s.facts[k][*y]));
        let (usual, _) = select(&mean_worth, &needs, &cost);
        let gain = by.chunks(DRAWS / BINS).map(|days| { let (w, c) = score(days); let (_, v) = select(&w, &needs, &c); (v - total(&usual, &w, &needs, &c)).max(0.0) * days.len() as f64 / DRAWS as f64 }).sum::<f64>();
        // Where no answer would change the choice, the one that moves the total most still says most about what it is worth.
        let (x, y) = (&s.facts[k], &plan);
        let (mx, my) = (mean(x), mean(y));
        let (mut a_, mut b_, mut c_) = (0.0, 0.0, 0.0);
        for d in 0..DRAWS { let (u, v) = (x[d] - mx, y[d] - my); a_ += u * v; b_ += u * u; c_ += v * v }
        let moves = if b_ > 0.0 && c_ > 0.0 { a_ * a_ / (b_ * c_) } else { 0.0 };
        ask.push((gain + moves * 1e-3 * all.abs().max(1.0), k));
    }
    ask.sort_by(|a, b| b.0.total_cmp(&a.0));
    let known = |k: usize| p.asks[k].known.is_some();
    let mut months = 0.0;
    let mut spent = 0.0;
    let mut there = vec![false; m];
    let mut steps = Map::new();
    for (place, i) in line.iter().enumerate() {
        let fresh: Vec<usize> = needs[*i].iter().copied().filter(|b| !there[*b]).collect();
        for b in &fresh { there[*b] = true }
        spent += hours[*i] + fresh.iter().map(|b| shared[*b]).sum::<f64>();
        if let Some(t) = team { months = spent / t }
        steps.insert(p.ideas[*i].id.clone(), json!({"place": place + 1, "connects": fresh.iter().filter(|b| !p.bases[**b].have).map(|b| &p.bases[*b].id).collect::<Vec<_>>(), "hours": spent.round(), "months": team.map(|_| (months * 10.0).round() / 10.0)}));
    }
    let ideas: Vec<Value> = (0..n).map(|i| {
        let (b, st) = (sorted(&s.brings[i]), sorted(&s.stake[i]));
        let id = &p.ideas[i];
        let alone = mean_worth[i] - needs[i].iter().map(|b| cost[*b]).sum::<f64>();
        // How many a model has to answer at once in the busiest hour, taken as three times an even spread over 21 days of 8 hours, with 30% to spare.
        let once = (!s.asked[i].is_empty()).then(|| { let busy = at(&sorted(&s.asked[i]), 0.9) * 3.0 / (21.0 * 8.0 * 3600.0); (busy / 0.7).ceil().max(1.0) });
        json!({"id": id.id, "way": id.ways[s.ways[i]].name, "stake": mean(&s.stake[i]), "stake_low": at(&st, 0.1), "stake_high": at(&st, 0.9), "brings": brings[i], "low": at(&b, 0.1), "high": at(&b, 0.9), "hours": hours[i],
            "time": id.loses.iter().any(|f| matches!(f, Factor::Key(k) if *k == p.hour)), "year": mean_worth[i], "alone": alone, "pays": pays[i], "does": if taken[i] { "do" } else if best[i] { "later" } else if mean_worth[i] > 0.0 || pays[i] > 1.0 - SURE { "ask" } else { "leave" }, "shared": taken[i] && alone < 0.0, "step": steps.get(&id.id), "once": once})
    }).collect();
    Ok(json!({
        "ideas": ideas, "order": line.iter().map(|i| &p.ideas[*i].id).collect::<Vec<_>>(),
        "bases": (0..m).map(|b| json!({"id": p.bases[b].id, "hours": shared[b], "used": open[b], "opens": line.iter().filter(|i| needs[**i].contains(&b)).map(|i| &p.ideas[*i].id).collect::<Vec<_>>(), "have": p.bases[b].have})).collect::<Vec<_>>(),
        "year": mean(&plan), "low": at(&spread, 0.1), "high": at(&spread, 0.9), "pays": plan.iter().filter(|v| **v > 0.0).count() as f64 / DRAWS as f64, "month": line.iter().map(|i| brings[*i]).sum::<f64>(), "all": (0..n).filter(|i| best[*i]).map(|i| brings[i]).sum::<f64>(),
        "time": line.iter().filter(|i| p.ideas[**i].loses.iter().any(|f| matches!(f, Factor::Key(k) if *k == p.hour))).map(|i| brings[*i]).sum::<f64>() / hour,
        "hours": spent, "apart": apart, "together": together, "months": team.map(|_| months), "team": team, "cost": spent * hour,
        "ask": ask.first().map(|(v, k)| json!({"key": p.asks[*k].key, "changes": *v > 0.01 * all.abs()})),
        "numbers": p.asks.iter().enumerate().map(|(k, a)| { let v = sorted(&s.facts[k]); json!({"key": a.key, "value": a.known.unwrap_or(at(&v, 0.5)), "low": at(&v, 0.05), "high": at(&v, 0.95), "said": known(k)}) }).collect::<Vec<_>>(),
        "draws": DRAWS,
    }))
}

/// How long a trial on one part of the company has to run before a change of this size shows: two shares side by side, 95% sure of no false
/// alarm and 80% sure of seeing it.
pub fn trial(given: &Value) -> Result<Value, String> {
    let (p, less, week) = (given["share"].as_f64().unwrap_or(0.0), given["less"].as_f64().unwrap_or(0.0), given["week"].as_f64().unwrap_or(0.0));
    if !(0.0..1.0).contains(&p) || p == 0.0 || !(0.0..1.0).contains(&less) || less == 0.0 || week <= 0.0 { return Err("Enter how often it happens, how much better it should get, and how many there are in a week.".into()) }
    let q = p * (1.0 - less);
    let each = enough(p * (1.0 - p) + q * (1.0 - q), p - q).ceil();
    Ok(json!({"each": each, "weeks": (each / week).ceil()}))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Every set of ideas, one after the other.
    fn all(worth: &[f64], needs: &[Vec<usize>], cost: &[f64], fits: impl Fn(&[bool]) -> bool) -> f64 {
        (0..1u32 << worth.len()).map(|set| (0..worth.len()).map(|i| set >> i & 1 == 1).collect::<Vec<_>>()).filter(|t| fits(t)).map(|t| total(&t, worth, needs, cost)).fold(0.0, f64::max)
    }

    #[test]
    fn the_best_set_is_the_best_of_all_sets() {
        let mut dice = Luck(3);
        for round in 0..300 {
            let (n, m) = (2 + round % 9, 1 + round % 5);
            let worth: Vec<f64> = (0..n).map(|_| dice.next() * 100.0 - 20.0).collect();
            let cost: Vec<f64> = (0..m).map(|_| dice.next() * 90.0).collect();
            let needs: Vec<Vec<usize>> = (0..n).map(|_| (0..m).filter(|_| dice.next() < 0.4).collect()).collect();
            let (taken, value) = select(&worth, &needs, &cost);
            assert!((value - all(&worth, &needs, &cost, |_| true)).abs() < 1e-6, "round {round}");
            assert!((value - total(&taken, &worth, &needs, &cost)).abs() < 1e-9);
            let (hours, shared): (Vec<f64>, Vec<f64>) = ((0..n).map(|_| 5.0 + dice.next() * 40.0).collect(), (0..m).map(|_| dice.next() * 30.0).collect());
            let spends = |t: &[bool]| t.iter().zip(&hours).filter(|(t, _)| **t).map(|(_, h)| h).sum::<f64>() + used(t, &needs, m).iter().zip(&shared).filter(|(u, _)| **u).map(|(_, h)| h).sum::<f64>();
            let picked = within(&worth, &needs, &cost, &hours, &shared, 70.0);
            assert!(spends(&picked) <= 70.0);
            assert!((total(&picked, &worth, &needs, &cost) - all(&worth, &needs, &cost, |t| spends(t) <= 70.0)).abs() < 1e-6, "round {round}");
        }
    }

    #[test]
    fn two_ideas_pay_for_a_connection_that_neither_could_alone() {
        let (taken, value) = select(&[60.0, 60.0, -5.0], &[vec![0], vec![0], vec![]], &[100.0]);
        assert_eq!((taken, value), (vec![true, true, false], 20.0));
        assert_eq!(select(&[60.0], &[vec![0]], &[100.0]).0, [false]);
    }

    #[test]
    fn a_trial_takes_as_long_as_the_books_say() {
        // Fleiss, two shares of 10% and 5% with 95% and 80%: 432 each by the plain formula, without his correction for small numbers.
        assert_eq!(trial(&json!({"share": 0.10, "less": 0.5, "week": 100})).unwrap()["each"], 432.0);
        assert_eq!(trial(&json!({"share": 0.10, "less": 0.5, "week": 100})).unwrap()["weeks"], 5.0);
    }

    fn given(people: f64) -> Value {
        json!({"hour": "hour", "team": 40, "known": {"people": people},
            "asks": [{"key": "people", "low": 5, "high": 60}, {"key": "hour", "low": 40, "high": 70}, {"key": "visits", "low": 60, "high": 90, "per": "people"}],
            "bases": [{"id": "visits", "hours": [20, 60]}, {"id": "phone", "hours": [15, 40]}],
            "ideas": [
                {"id": "routes", "loses": ["people", [6, 18], "hour"], "by": "people", "upkeep": [2, 6], "needs": ["visits"], "ways": [{"from": 0, "way": "table", "gain": [0.02, 0.08], "setup": [4, 12]}, {"from": 8, "way": "calculation", "gain": [0.1, 0.3], "setup": [30, 90]}]},
                {"id": "calls", "loses": ["visits", [0.05, 0.2], [30, 90]], "upkeep": [2, 8], "needs": ["phone"], "ways": [{"way": "flow", "gain": [0.2, 0.5], "setup": [20, 60]}], "model": {"seconds": [10, 30], "asked": ["visits"]}},
                {"id": "costly", "loses": ["people", [1, 3]], "upkeep": [10, 20], "needs": [], "ways": [{"way": "agent", "gain": [0.1, 0.3], "setup": [80, 200]}]}]})
    }

    #[test]
    fn a_sentence_names_the_trade_and_its_numbers() {
        let given = |t: &str| { let v = hear(&json!({"hear": t, "industries": [{"code": "23", "words": ["contractor", "construction"], "kinds": ["projects"]}, {"code": "238220", "words": ["hvac", "heating", "air conditioning"], "kinds": ["visits"], "own": "hvac"}, {"code": "44-45", "words": ["shop", "store"], "kinds": ["sells"]}, {"code": "81", "words": ["repair shop"], "kinds": ["visits"]}],
            "asks": [{"key": "people", "nouns": ["technicians", "techs"], "of": "visits"}, {"key": "contracts", "nouns": ["contracts", "maintenance plans"], "of": "visits"}, {"key": "second", "nouns": ["callbacks"], "unit": "share", "of": "visits"}, {"key": "sites", "nouns": ["shops", "stores"], "of": "sells"}, {"key": "staff", "nouns": ["people", "employees"], "of": "office"}]})).unwrap(); (v["code"].as_str().unwrap_or("").to_string(), v["numbers"].clone(), v["team"].as_f64()) };
        assert_eq!(given("We are an HVAC contractor with 120 technicians and 3,400 maintenance plans, callbacks are 9%"), ("238220".into(), json!({"people": 120.0, "contracts": 3400.0, "second": 0.09}), None));
        assert_eq!(given("I run a car repair shop, four people. We can spare 20 hours a month."), ("81".into(), json!({"staff": 4.0}), Some(20.0)));
        assert_eq!(given("12 stores and 2k employees"), ("44-45".into(), json!({"sites": 12.0, "staff": 2000.0}), None));
        assert_eq!(given("We bring the workshop to life"), ("".into(), json!({}), None)); // A word inside another one isn't it.
    }

    #[test]
    fn size_changes_the_plan() {
        let way = |v: &Value, id: &str| v["ideas"].as_array().unwrap().iter().find(|i| i["id"] == id).unwrap().clone();
        let (small, large) = (run(&given(4.0)).unwrap(), run(&given(400.0)).unwrap());
        assert_eq!((way(&small, "routes")["way"].as_str(), way(&large, "routes")["way"].as_str()), (Some("table"), Some("calculation")));
        assert_eq!(way(&large, "routes")["does"], "do");
        assert_eq!(way(&small, "costly")["does"], "leave");
        assert!(large["year"].as_f64() > small["year"].as_f64());
        assert_eq!(run(&given(400.0)).unwrap(), large); // Same numbers, same plan.
        assert_eq!(way(&small, "calls")["once"], 1.0);
        assert!(way(&large, "calls")["once"].as_f64().unwrap() > 1.0);
        assert!(run(&json!({"asks": [], "ideas": [], "bases": [], "hour": "x"})).is_err());
    }
}

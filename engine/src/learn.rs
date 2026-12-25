//! Learns to predict one column of a table from the others: with gradient boosted trees, a neural network, or whichever does better.
//!
//! The rows are split four ways. Most are learned from. One set decides when to stop and which method did better. One sets how sure
//! the model may say it is. The last fifth only tests, and nothing else ever looks at it. The result is compared there with the
//! simplest guess, so a model that learned nothing says so. stats.rs says how sure the result itself is.

use crate::base::{Base, Column, days, quote};
use crate::net::Net;
use crate::sqlite::Cell;
use crate::fair::{Kind, compare};
use crate::stats::{Units, conformal90, fits, heat, holm, wilson};
use serde_json::{Value, json};
use std::collections::BTreeMap;

const BINS: usize = 64;
const DEPTH: usize = 4;
const ROUNDS: usize = 300;
const RATE: f64 = 0.1;
const PATIENCE: usize = 25;
const LEAST: usize = 50;
const MOST: usize = 200_000;

/// xorshift64*, so that the same rows always give the same model.
struct Dice(u64);

impl Dice {
    fn next(&mut self, below: usize) -> usize {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        ((self.0.wrapping_mul(0x2545_F491_4F6C_DD1D) >> 32) as usize * below) >> 32
    }
    fn shuffle(&mut self, list: &mut [usize]) {
        for i in (1..list.len()).rev() {
            list.swap(i, self.next(i + 1));
        }
    }
}

/// How one column becomes a number. NaN stands for "not known".
#[derive(Clone)]
struct Feature {
    name: String,
    kind: String,
    known: BTreeMap<String, f64>, // For words: each one's average outcome among the rows that were learned from.
    edges: Vec<f64>,
}

impl Feature {
    fn number(&self, cell: &Cell) -> f64 {
        match cell {
            Cell::Null => f64::NAN,
            Cell::Int(n) => *n as f64,
            Cell::Real(n) => *n,
            Cell::Text(t) if self.kind == "date" => days(t).map_or(f64::NAN, |d| d as f64),
            Cell::Text(t) => self.known.get(t).copied().unwrap_or(f64::NAN),
        }
    }
    fn bin(&self, x: f64) -> u8 {
        if x.is_nan() { 0 } else { self.edges.partition_point(|e| *e < x) as u8 + 1 }
    }
}

enum Tree {
    Leaf(f64),
    Split { feature: usize, bin: u8, less: Box<Tree>, more: Box<Tree> },
}

impl Tree {
    fn at(&self, row: &[u8]) -> f64 {
        match self {
            Tree::Leaf(v) => *v,
            Tree::Split { feature, bin, less, more } => if row[*feature] <= *bin { less.at(row) } else { more.at(row) },
        }
    }
    fn save(&self) -> Value {
        match self {
            Tree::Leaf(v) => json!(v),
            Tree::Split { feature, bin, less, more } => json!([feature, bin, less.save(), more.save()]),
        }
    }
    fn load(v: &Value, features: usize, depth: usize) -> Option<Tree> {
        if let Some(n) = v.as_f64() {
            return Some(Tree::Leaf(n));
        }
        let feature = v[0].as_u64()? as usize;
        if feature >= features || depth > DEPTH {
            return None;
        }
        Some(Tree::Split { feature, bin: v[1].as_u64()?.try_into().ok()?, less: Box::new(Tree::load(&v[2], features, depth + 1)?), more: Box::new(Tree::load(&v[3], features, depth + 1)?) })
    }

    /// Grow a tree that reduces the loss most, from each row's gradient and curvature.
    fn grow(rows: &mut [usize], table: &[Vec<u8>], grad: &[f64], curve: &[f64], depth: usize) -> Tree {
        let (g, h) = rows.iter().fold((0.0, 0.0), |(g, h), &r| (g + grad[r], h + curve[r]));
        let leaf = Tree::Leaf(-RATE * g / (h + 1.0));
        if depth == DEPTH || rows.len() < 20 {
            return leaf;
        }
        let score = |g: f64, h: f64| g * g / (h + 1.0);
        let mut best = (1e-9, 0, 0);
        for f in 0..table[rows[0]].len() {
            let mut sums = [(0.0, 0.0, 0usize); BINS + 1];
            for &r in rows.iter() {
                let s = &mut sums[table[r][f] as usize];
                *s = (s.0 + grad[r], s.1 + curve[r], s.2 + 1);
            }
            let (mut lg, mut lh, mut ln) = (0.0, 0.0, 0);
            for (bin, s) in sums.iter().enumerate().take(BINS) {
                (lg, lh, ln) = (lg + s.0, lh + s.1, ln + s.2);
                if ln < 8 || rows.len() - ln < 8 {
                    continue;
                }
                let gain = score(lg, lh) + score(g - lg, h - lh) - score(g, h);
                if gain > best.0 {
                    best = (gain, f, bin);
                }
            }
        }
        let (gain, feature, bin) = best;
        if gain <= 1e-9 {
            return leaf;
        }
        rows.sort_unstable_by_key(|&r| (table[r][feature] as usize > bin, r));
        let cut = rows.partition_point(|&r| table[r][feature] as usize <= bin);
        let (less, more) = rows.split_at_mut(cut);
        Tree::Split { feature, bin: bin as u8, less: Box::new(Tree::grow(less, table, grad, curve, depth + 1)), more: Box::new(Tree::grow(more, table, grad, curve, depth + 1)) }
    }
}

struct Model {
    target: Column,
    classes: Vec<String>, // Empty when the target is an amount.
    start: Vec<f64>,
    trees: Vec<Vec<Tree>>, // For each round, one tree for each class.
    features: Vec<Feature>,
    net: Option<Net>, // In place of the trees.
    heat: f64,        // What scores are divided by before they become chances.
    within: Option<f64>, // For an amount: 90 of 100 new rows are at most this far from the guess.
}

impl Model {
    fn scores(&self, row: &[u8]) -> Vec<f64> {
        if let Some(net) = &self.net {
            return net.scores(row);
        }
        let mut out = self.start.clone();
        for round in &self.trees {
            for (o, t) in out.iter_mut().zip(round) {
                *o += t.at(row);
            }
        }
        out
    }
    fn chances(&self, scores: &[f64]) -> Vec<f64> {
        Model::raw(&scores.iter().map(|s| s / self.heat).collect::<Vec<_>>())
    }
    fn raw(scores: &[f64]) -> Vec<f64> {
        let top = scores.iter().copied().fold(f64::MIN, f64::max);
        let raised: Vec<f64> = scores.iter().map(|s| (s - top).exp()).collect();
        let sum: f64 = raised.iter().sum();
        raised.iter().map(|r| r / sum).collect()
    }
    fn best(list: &[f64]) -> usize {
        (0..list.len()).max_by(|&a, &b| list[a].total_cmp(&list[b]).then(b.cmp(&a))).unwrap_or(0)
    }
    /// How wrong it is on some rows. Lower is better.
    fn loss(&self, scores: &[Vec<f64>], truth: &[f64], rows: &[usize]) -> f64 {
        rows.iter().map(|&r| if self.classes.is_empty() { (scores[r][0] - truth[r]).powi(2) } else { -Model::raw(&scores[r])[truth[r] as usize].max(1e-12).ln() }).sum::<f64>() / rows.len() as f64
    }

    fn fit(&mut self, table: &[Vec<u8>], truth: &[f64], learn: &[usize], check: &[usize]) {
        let mut scores = vec![self.start.clone(); truth.len()];
        let (mut best, mut keep) = (self.loss(&scores, truth, check), 0);
        for round in 0..ROUNDS {
            let chances: Vec<Vec<f64>> = scores.iter().map(|s| if self.classes.is_empty() { Vec::new() } else { Model::raw(s) }).collect();
            let grown: Vec<Tree> = (0..self.start.len()).map(|k| {
                let (mut grad, mut curve) = (vec![0.0; truth.len()], vec![1.0; truth.len()]);
                for &r in learn {
                    if self.classes.is_empty() {
                        grad[r] = scores[r][0] - truth[r];
                    } else {
                        let p = chances[r][k];
                        (grad[r], curve[r]) = (p - f64::from(truth[r] as usize == k), (p * (1.0 - p)).max(1e-6));
                    }
                }
                Tree::grow(&mut learn.to_vec(), table, &grad, &curve, 0)
            }).collect();
            for (s, row) in scores.iter_mut().zip(table) {
                for (s, t) in s.iter_mut().zip(&grown) {
                    *s += t.at(row);
                }
            }
            self.trees.push(grown);
            let now = self.loss(&scores, truth, check);
            if now < best - 1e-9 {
                (best, keep) = (now, round + 1);
            } else if round + 1 - keep >= PATIENCE {
                break;
            }
        }
        self.trees.truncate(keep);
    }

    fn save(&self) -> Value {
        json!({"target": {"name": self.target.name, "kind": self.target.kind, "choices": self.target.choices}, "classes": self.classes, "start": self.start,
            "trees": self.trees.iter().map(|r| r.iter().map(Tree::save).collect::<Vec<_>>()).collect::<Vec<_>>(),
            "net": self.net.as_ref().map(Net::save), "heat": self.heat, "within": self.within,
            "features": self.features.iter().map(|f| json!({"name": f.name, "kind": f.kind, "known": f.known, "edges": f.edges})).collect::<Vec<_>>()})
    }

    fn load(v: &Value) -> Option<Model> {
        let numbers = |v: &Value| v.as_array()?.iter().map(Value::as_f64).collect::<Option<Vec<f64>>>();
        let words = |v: &Value| v.as_array()?.iter().map(|x| x.as_str().map(String::from)).collect::<Option<Vec<String>>>();
        let features: Vec<Feature> = v["features"].as_array()?.iter().map(|f| Some(Feature {
            name: f["name"].as_str()?.into(), kind: f["kind"].as_str()?.into(), edges: numbers(&f["edges"])?,
            known: f["known"].as_object()?.iter().map(|(k, n)| Some((k.clone(), n.as_f64()?))).collect::<Option<_>>()?,
        })).collect::<Option<_>>()?;
        let trees = v["trees"].as_array()?.iter().map(|r| r.as_array()?.iter().map(|t| Tree::load(t, features.len(), 0)).collect::<Option<Vec<_>>>()).collect::<Option<_>>()?;
        let (classes, start) = (words(&v["classes"])?, numbers(&v["start"])?);
        let net = if v["net"].is_object() { Some(Net::load(&v["net"], features.len(), start.len())?) } else { None };
        Some(Model { target: Column { name: v["target"]["name"].as_str()?.into(), kind: v["target"]["kind"].as_str()?.into(), choices: words(&v["target"]["choices"])?, apart: false, tied: None },
                     classes, start, trees, features, net, heat: v["heat"].as_f64().filter(|h| *h > 0.0).unwrap_or(1.0), within: v["within"].as_f64() })
    }

    fn row(&self, cells: &[&Cell]) -> Vec<u8> {
        self.features.iter().zip(cells).map(|(f, c)| f.bin(f.number(c))).collect()
    }
}

fn class(c: &Column, cell: &Cell) -> String {
    match cell {
        Cell::Int(n) if c.kind == "yes" => if *n != 0 { "yes".into() } else { "no".into() },
        Cell::Text(t) => t.clone(),
        _ => String::new(),
    }
}

fn amount(cell: &Cell) -> f64 {
    match cell {
        Cell::Int(n) => *n as f64,
        Cell::Real(n) => *n,
        _ => 0.0,
    }
}

fn mean(list: impl Iterator<Item = f64>) -> f64 {
    let (sum, n) = list.fold((0.0, 0.0), |(s, n), x| (s + x, n + 1.0));
    if n > 0.0 { sum / n } else { 0.0 }
}

pub fn train(base: &Base, given: &Value) -> Result<Value, String> {
    let t = base.table(given)?;
    let target = t.columns.iter().position(|c| given["target"] == json!(c.name)).ok_or("Pick the column to predict.")?;
    let goal = &t.columns[target];
    let counted = ["number", "whole"].contains(&goal.kind.as_str());
    if !counted && !["yes", "choice"].contains(&goal.kind.as_str()) {
        return Err(format!("{} holds {}. A model can predict a number, yes or no, or a choice.", goal.name, if goal.kind == "date" { "dates" } else { "free text" }));
    }
    let skip: Vec<&str> = given["skip"].as_array().into_iter().flatten().filter_map(Value::as_str).collect();
    let rows: Vec<Vec<Cell>> = base.db.all(&format!("SELECT * FROM {} WHERE {} IS NOT NULL ORDER BY id LIMIT {}", quote(&t.name), quote(&goal.name), MOST + 1), &[])?
        .into_iter().map(|mut r| r.split_off(1)).collect();
    if rows.len() < LEAST {
        return Err(format!("{} rows have a value for {}. A model needs at least {LEAST}, and a few hundred to be useful.", rows.len(), goal.name));
    }
    if rows.len() > MOST {
        return Err("That is more than 200,000 rows.".into());
    }
    // With a date, the newest rows are the test, since a model is used on what comes next.
    let by = t.columns.iter().enumerate().find(|(i, c)| *i != target && c.kind == "date" && rows.iter().all(|r| r[*i] != Cell::Null)).map(|(i, _)| i);
    let by = if given["together"].is_string() { None } else { by };
    let mut dice = Dice(0x5EED_1234_5678_9ABC);
    let mut order: Vec<usize> = (0..rows.len()).collect();
    dice.shuffle(&mut order);
    if let Some(d) = by {
        order.sort_by(|&a, &b| match (&rows[a][d], &rows[b][d]) { (Cell::Text(x), Cell::Text(y)) => x.cmp(y), _ => a.cmp(&b) });
    }
    // Rows of one heat, machine or batch resemble each other. All of them go to the same side, or the test would be too easy.
    let together = given["together"].as_str().map(|n| t.columns.iter().position(|c| c.name == n && c.name != goal.name).ok_or("Pick the column that says which rows belong together.")).transpose()?;
    let (mut test, mut check, mut tune, mut learn): (Vec<usize>, Vec<usize>, Vec<usize>, Vec<usize>) = Default::default();
    let mut units = Units { sizes: Vec::new() };
    let mut groups = 0;
    if let Some(g) = together {
        let mut sets: BTreeMap<String, Vec<usize>> = BTreeMap::new();
        for (i, r) in rows.iter().enumerate() {
            // A row that doesn't say stands alone.
            let name = match &r[g] { Cell::Text(x) => x.clone(), Cell::Int(n) => n.to_string(), Cell::Real(n) => n.to_string(), Cell::Null => format!("\0{i}") };
            sets.entry(name).or_default().push(i);
        }
        groups = sets.len();
        if groups < 10 {
            return Err(format!("{} has {groups} different values. A fair test needs at least 10.", t.columns[g].name));
        }
        let mut sets: Vec<Vec<usize>> = sets.into_values().collect();
        let mut at: Vec<usize> = (0..sets.len()).collect();
        dice.shuffle(&mut at);
        for i in at {
            if test.len() * 5 < rows.len() { units.sizes.push(sets[i].len()) }
            let to = if test.len() * 5 < rows.len() { &mut test } else if check.len() * 8 < rows.len() { &mut check } else if tune.len() * 8 < rows.len() { &mut tune } else { &mut learn };
            to.append(&mut sets[i]);
        }
        if learn.len() < 20 {
            return Err(format!("Too few rows are left to learn from, since a few values of {} have most of them.", t.columns[g].name));
        }
    } else {
        let (rest, last) = order.split_at(rows.len() - rows.len() / 5);
        let mut rest = rest.to_vec();
        if by.is_none() { dice.shuffle(&mut rest) }
        test.extend(last);
        let part = rest.len() / 6;
        tune = rest.split_off(rest.len() - part);
        check = rest.split_off(rest.len() - part);
        units = if by.is_some() { Units::in_time(test.len()) } else { Units::alone(test.len()) };
        learn = rest;
    }
    let (learn, check, tune, test) = (&learn[..], &check[..], &tune[..], &test[..]);
    let fold: Vec<usize> = (0..rows.len()).map(|_| dice.next(5)).collect();

    let mut classes: Vec<String> = Vec::new();
    if !counted {
        for r in &rows {
            let c = class(goal, &r[target]);
            if !classes.contains(&c) { classes.push(c) }
        }
        classes.sort();
        if classes.len() < 2 {
            return Err(format!("{} is {} in every row, so there is nothing to learn.", goal.name, classes[0]));
        }
        if classes.len() > 12 {
            return Err(format!("{} has {} different values. A model here can tell at most 12 apart.", goal.name, classes.len()));
        }
    }
    let truth: Vec<f64> = rows.iter().map(|r| if counted { amount(&r[target]) } else { classes.iter().position(|c| *c == class(goal, &r[target])).unwrap_or(0) as f64 }).collect();
    let average = mean(learn.iter().map(|&r| truth[r]));
    let start = if counted { vec![average] } else {
        (0..classes.len()).map(|k| ((learn.iter().filter(|&&r| truth[r] as usize == k).count() as f64 + 0.5) / learn.len() as f64).ln()).collect()
    };

    let (mut features, mut used, mut left) = (Vec::new(), Vec::new(), Vec::new());
    let mut apart: Vec<BTreeMap<(String, usize), f64>> = Vec::new();
    for (i, c) in t.columns.iter().enumerate().filter(|(i, c)| *i != target && !skip.contains(&c.name.as_str())) {
        if Some(i) == together {
            left.push(json!({"name": c.name, "why": "It says which rows belong together"}));
            continue;
        }
        // A date that only grows can't be split on for days that are still to come.
        if Some(i) == by {
            left.push(json!({"name": c.name, "why": "It says when, so it sets which rows are the test"}));
            continue;
        }
        let mut others = BTreeMap::new();
        let mut f = Feature { name: c.name.clone(), kind: c.kind.clone(), known: BTreeMap::new(), edges: Vec::new() };
        if ["text", "choice"].contains(&c.kind.as_str()) {
            let mut sums: BTreeMap<&str, (f64, f64)> = BTreeMap::new();
            for &r in learn {
                if let Cell::Text(w) = &rows[r][i] {
                    let s = sums.entry(w).or_default();
                    *s = (s.0 + truth[r], s.1 + 1.0);
                }
            }
            if sums.len() > 200 || sums.len() * 4 > learn.len() {
                left.push(json!({"name": c.name, "why": "Nearly every row has its own value"}));
                continue;
            }
            // A row that is learned from must not see its own outcome in its word's average, so it gets the average of the other folds.
            let mut parts: BTreeMap<(&str, usize), (f64, f64)> = BTreeMap::new();
            for &r in learn {
                if let Cell::Text(w) = &rows[r][i] {
                    let s = parts.entry((w, fold[r])).or_default();
                    *s = (s.0 + truth[r], s.1 + 1.0);
                }
            }
            others = parts.iter().map(|((w, k), (sum, n))| { let all = sums[w]; ((w.to_string(), *k), (all.0 - sum + 10.0 * average) / (all.1 - n + 10.0)) }).collect();
            f.known = sums.into_iter().map(|(w, (sum, n))| (w.to_string(), (sum + 10.0 * average) / (n + 10.0))).collect();
        }
        let mut seen: Vec<f64> = learn.iter().map(|&r| f.number(&rows[r][i])).filter(|x| !x.is_nan()).collect();
        seen.sort_by(f64::total_cmp);
        let mut different = seen.clone();
        different.dedup();
        if different.len() < 2 {
            left.push(json!({"name": c.name, "why": "It is the same in every row"}));
            continue;
        }
        f.edges = if different.len() < BINS { different.windows(2).map(|w| w[0] + (w[1] - w[0]) / 2.0).collect() }
            else { (1..BINS).map(|b| seen[seen.len() * b / BINS]).collect() };
        f.edges.dedup();
        features.push(f);
        apart.push(others);
        used.push(i);
    }
    if features.is_empty() {
        return Err("No other column can help to predict it.".into());
    }
    let mut model = Model { target: goal.clone(), classes, start, trees: Vec::new(), features, net: None, heat: 1.0, within: None };
    let mut table: Vec<Vec<u8>> = rows.iter().map(|r| model.row(&used.iter().map(|&i| &r[i]).collect::<Vec<_>>())).collect();
    for &r in learn {
        for (f, &i) in used.iter().enumerate() {
            if let Cell::Text(w) = &rows[r][i] && let Some(x) = apart[f].get(&(w.clone(), fold[r])) { table[r][f] = model.features[f].bin(*x) }
        }
    }
    let table = table;
    let way = given["way"].as_str().unwrap_or("best");
    if !["best", "trees", "network"].contains(&way) {
        return Err("Pick decision trees, a neural network, or the better of both.".into());
    }
    // How wrong each is on the rows that were kept for choosing. The test rows play no part in the choice.
    let wrong = |m: &Model| {
        let scores: Vec<Vec<f64>> = check.iter().map(|&r| m.scores(&table[r])).collect();
        let held: Vec<f64> = check.iter().map(|&r| truth[r]).collect();
        m.loss(&scores, &held, &(0..check.len()).collect::<Vec<_>>())
    };
    let mut trees = None;
    if way != "network" {
        model.fit(&table, &truth, learn, check);
        trees = Some(wrong(&model));
    }
    if way != "trees" {
        let bins = model.features.iter().map(|f| f.edges.len() + 1).collect();
        let mut held = Model { net: None, heat: 1.0, within: None, target: model.target.clone(), classes: model.classes.clone(), start: model.start.clone(), trees: Vec::new(), features: Vec::new() };
        let net = Net::fit(bins, &table, &truth, learn, held.classes.len(), |n| dice.next(n), |net| {
            let scores: Vec<Vec<f64>> = check.iter().map(|&r| net.scores(&table[r])).collect();
            held.loss(&scores, &check.iter().map(|&r| truth[r]).collect::<Vec<_>>(), &(0..check.len()).collect::<Vec<_>>())
        });
        held.net = Some(net);
        if trees.is_none_or(|t| wrong(&held) < t) {
            model.net = held.net.take();
            model.trees.clear();
        }
    }

    if counted {
        model.within = conformal90(tune.iter().map(|&r| (model.scores(&table[r])[0] - truth[r]).abs()).collect());
    } else if tune.len() >= 20 {
        model.heat = heat(&tune.iter().map(|&r| model.scores(&table[r])).collect::<Vec<_>>(), &tune.iter().map(|&r| truth[r] as usize).collect::<Vec<_>>());
    }

    // Right or wrong for each test row: an error for an amount, 0 or 1 for a class.
    let miss = |row: &[u8], r: usize| {
        let s = model.scores(row);
        if counted { (s[0] - truth[r]).abs() } else { f64::from(Model::best(&s) != truth[r] as usize) }
    };
    let ours: Vec<f64> = test.iter().map(|&r| miss(&table[r], r)).collect();
    let common = Model::best(&model.start) as f64;
    let mut held: Vec<f64> = learn.iter().map(|&r| truth[r]).collect();
    held.sort_by(f64::total_cmp);
    let middle = held[held.len() / 2]; // Among single guesses, the median has the smallest absolute error.
    let simple: Vec<f64> = test.iter().map(|&r| if counted { (middle - truth[r]).abs() } else { f64::from(common != truth[r]) }).collect();
    let (error, plain) = (mean(ours.iter().copied()), mean(simple.iter().copied()));
    let less = |e: &[f64]| e.iter().map(|x| -x).collect::<Vec<_>>();
    let right = |e: &[f64]| e.iter().map(|x| 1.0 - x).collect::<Vec<_>>();
    let gap = if counted { compare(&less(&simple), &[less(&ours)], &units, Kind::Amount) } else { compare(&right(&simple), &[right(&ours)], &units, Kind::Right) }.remove(0);
    let test_used = if together.is_some() { "groups" } else if by.is_some() { "time" } else if counted { "t" } else { "mcnemar" };
    let better = gap.says == "better";
    let (_, low, high) = if counted { let e = units.mean(&ours); (e.mean, e.low.max(0.0), e.high) } else { units.share(&ours) };
    let inside = model.within.map(|half| {
        let (share, low, high) = units.share(&ours.iter().map(|e| f64::from(*e <= half)).collect::<Vec<_>>());
        json!({"half": half, "share": share, "low": low, "high": high})
    });
    // Do answers that say "80% sure" come true 80 times of 100?
    let chances = (!counted).then(|| {
        let mut said: Vec<(f64, f64)> = test.iter().zip(&ours).map(|(&r, miss)| { let p = model.chances(&model.scores(&table[r])); (p[Model::best(&p)], 1.0 - miss) }).collect();
        let p = units.independent().then(|| fits(&said.iter().map(|s| s.0).collect::<Vec<_>>(), &said.iter().map(|s| s.1).collect::<Vec<_>>()));
        said.sort_by(|a, b| a.0.total_cmp(&b.0));
        let parts = (said.len() / 20).clamp(1, 5);
        let bins: Vec<Value> = (0..parts).map(|i| {
            let some = &said[said.len() * i / parts..said.len() * (i + 1) / parts];
            let right = some.iter().map(|s| s.1).sum::<f64>();
            let (low, high) = wilson(right, some.len() as f64);
            json!({"sure": mean(some.iter().map(|s| s.0)), "right": right / some.len() as f64, "low": low, "high": high, "rows": some.len()})
        }).collect();
        json!({"bins": bins, "p": p, "heat": model.heat})
    });

    // What it loses once a column's values are dealt out at random. Several columns are tested at once, so Holm corrects for that.
    let mut matters: Vec<(f64, &str, f64)> = Vec::new();
    for (f, feature) in model.features.iter().enumerate() {
        let mut rise = vec![0.0; test.len()];
        for _ in 0..3 {
            let mut other = test.to_vec();
            dice.shuffle(&mut other);
            for (i, (&r, &o)) in test.iter().zip(&other).enumerate() {
                let mut row = table[r].clone();
                row[f] = table[o][f];
                rise[i] += (miss(&row, r) - ours[i]) / 3.0;
            }
        }
        let said = units.mean(&rise);
        matters.push((said.mean.max(0.0), &feature.name, if said.mean > 0.0 { said.p } else { 1.0 }));
    }
    let fair = holm(&matters.iter().map(|m| m.2).collect::<Vec<_>>());
    for (m, p) in matters.iter_mut().zip(fair) { m.2 = p }
    matters.sort_by(|a, b| b.0.total_cmp(&a.0));
    let all: f64 = matters.iter().map(|m| m.0).sum();
    let share = |m: f64| if all > 0.0 { m / all } else { 0.0 };
    // One column that settles nearly everything was probably filled in after the fact.
    let leak = (better && error < plain * 0.1 && share(matters[0].0) > 0.8).then_some(matters[0].1);
    let flagged = (goal.kind == "yes").then(|| {
        let yes = model.classes.iter().position(|c| c == "yes").unwrap_or(1);
        let said: Vec<(bool, bool)> = test.iter().map(|&r| (Model::best(&model.scores(&table[r])) == yes, truth[r] as usize == yes)).collect();
        let n = |f: &dyn Fn(&(bool, bool)) -> bool| said.iter().filter(|s| f(s)).count();
        json!({"said": n(&|s| s.0), "right": n(&|s| s.0 && s.1), "all": n(&|s| s.1)})
    });
    let report = json!({"table": t.name, "target": goal.name, "amount": counted, "rows": rows.len(), "tested": test.len(), "newest": by.map(|i| &t.columns[i].name), "rounds": model.trees.len(), "way": if model.net.is_some() { "network" } else { "trees" }, "compared": way == "best", "together": together.map(|i| &t.columns[i].name), "groups": groups,
        "error": error, "simple": plain, "guess": if counted { json!(middle) } else { json!(model.classes[common as usize]) }, "better": better, "low": low, "high": high, "gap": {"mean": gap.gap, "low": gap.low, "high": gap.high, "p": gap.p, "test": test_used}, "within": inside, "chances": chances, "learned": learn.len(), "chosen": check.len(), "tuned": tune.len(), "units": units.sizes.len(), "flagged": flagged, "leak": leak, "left": left,
        "matters": matters.iter().map(|(m, n, p)| json!({"name": n, "share": share(*m), "p": p})).collect::<Vec<_>>()});
    Ok(json!({"report": report, "model": model.save()}))
}

/// What a model says about rows, whose values are given by column name.
pub fn predict(held: &Value, base: &Base, given: &Value) -> Result<Value, String> {
    let model = Model::load(held).ok_or("That model can't be read.")?;
    let t = base.table(given)?;
    let places: Vec<&Column> = model.features.iter().map(|f| t.columns.iter().find(|c| c.name == f.name && c.kind == f.kind).ok_or(format!("The column {} changed since the model learned. Train it again.", f.name))).collect::<Result<_, _>>()?;
    let say = |cells: &[&Cell]| {
        let s = model.scores(&model.row(cells));
        if model.classes.is_empty() {
            return json!({"guess": s[0], "sure": null, "low": model.within.map(|w| s[0] - w), "high": model.within.map(|w| s[0] + w)});
        }
        let p = model.chances(&s);
        json!({"guess": model.classes[Model::best(&p)], "sure": p[Model::best(&p)]})
    };
    if let Some(values) = given["values"].as_object() {
        let cells: Vec<Cell> = places.iter().map(|c| c.take(values.get(&c.name).unwrap_or(&Value::Null))).collect::<Result<_, _>>()?;
        return Ok(say(&cells.iter().collect::<Vec<_>>()));
    }
    let columns: Vec<String> = places.iter().map(|c| quote(&c.name)).collect();
    let open = base.db.all(&format!("SELECT id, {} FROM {} WHERE {} IS NULL ORDER BY id DESC LIMIT 500", columns.join(", "), quote(&t.name), quote(&model.target.name)), &[])?;
    Ok(json!({"open": open.iter().map(|r| {
        let mut said = say(&r[1..].iter().collect::<Vec<_>>());
        said["id"] = if let Cell::Int(n) = r[0] { json!(n) } else { Value::Null };
        said
    }).collect::<Vec<_>>()}))
}

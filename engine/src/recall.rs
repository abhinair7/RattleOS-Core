//! Who has something from a bad delivery?
//!
//! Nobody writes down which delivery a part was taken from, and "oldest first" is only a guess. So this gives two numbers for each
//! part and each order that hold for every order in which people could have reached into the shelf: how many bad ones it has at
//! least, and at most. At least one: it has some. At most none: it can't have any. Everything between may have some.
//!
//! On one shelf with T things, S of them bad, whoever takes w gets between w - (T - S) and min(w, S) bad ones. S itself is only
//! known as a range. It moves with each day: the least that can be left is as if the bad ones went first, the most as if they went
//! last. What happened on one day has no order here, so each number takes the order that is worst for it.
//!
//! Until some day the books miss things: counts by hand, days on which orders left. Up to then nothing is certain, and whatever
//! came could still be there. This holds as long as the counts themselves are right.
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashMap};

#[derive(Clone, Copy, Debug, PartialEq, Default)]
struct Range { low: i64, high: i64 }

enum Step {
    /// This many came, and so many of them are bad.
    In(i64, Range),
    /// Someone counted, and found this many more or fewer than the books said.
    Count(i64),
    Out(usize, i64),
    /// It left on this day or later, while the books still had gaps. Nobody wrote down when.
    Sometime(usize, i64),
}

/// The bad ones that each taking got, and those that are still on the shelf. `now` is how many are there today, and the books are
/// whole after the day `since`.
fn shelf(now: i64, since: &str, steps: &[(String, Step)], takings: usize) -> (Vec<Range>, Range) {
    let mut days: BTreeMap<&str, Vec<&Step>> = BTreeMap::new();
    let (mut there, mut came) = (now, 0);
    let (mut got, mut later) = (vec![Range::default(); takings], vec![]);
    for (day, step) in steps {
        if day.as_str() > since {
            days.entry(day).or_default().push(step);
            there += match step { Step::In(n, _) => -n, Step::Count(n) => -n, Step::Out(_, n) | Step::Sometime(_, n) => *n };
        }
    }
    // The time with gaps: all that came by then may be in anything that left on the same day or later.
    let mut before: Vec<&(String, Step)> = steps.iter().filter(|(day, _)| day.as_str() <= since).collect();
    before.sort_by_key(|(day, step)| (day, !matches!(step, Step::In(..))));
    for (_, step) in before {
        match step {
            Step::In(_, r) => came += r.high,
            Step::Count(_) => {}
            Step::Out(id, n) => got[*id].high = came.min(*n),
            Step::Sometime(id, n) => later.push((*id, *n)),
        }
    }
    for (id, n) in later { got[id].high = came.min(n) }
    let mut there = there.max(0);
    let mut bad = Range { low: 0, high: came.min(there) };
    for steps in days.values() {
        let (mut fresh, mut gone) = (0, 0);
        for step in steps {
            match step {
                Step::In(n, r) => { there += n; came += r.high; bad.high += r.high; fresh += r.low }
                // Things that turn up may be bad ones that were thought to be used.
                Step::Count(n) if *n > 0 => { there += n; bad.high += n }
                Step::Count(n) => gone -= n,
                Step::Out(_, n) | Step::Sometime(_, n) => gone += n,
            }
        }
        if gone > there { bad.high += gone - there; there = gone }  // More was taken than the books had, so some had turned up before.
        bad.high = bad.high.min(came).min(there);
        // At no moment of the day were more good ones there than all of the day before and all that came.
        let sound = there - bad.low - fresh;
        for step in steps {
            if let Step::Out(id, n) | Step::Sometime(id, n) = step { got[*id] = Range { low: (n - sound).max(0), high: bad.high.min(*n) } }
        }
        there -= gone;
        bad = Range { low: (bad.low + fresh - gone).max(0), high: bad.high.min(there) };
    }
    (got, Range { low: bad.low.min(now), high: bad.high.min(now) })
}

fn count(v: &Value) -> Result<i64, String> {
    v.as_i64().filter(|n| n.abs() <= 1 << 40).ok_or("A number in the records is missing or far too large.".into())
}

fn text(v: &Value) -> String { v.as_str().unwrap_or("").into() }

/// `since`: the last day on which the books may miss something.
/// `material`: {now, came: [{day, good, bad: is it from the bad delivery}], counted: [{day, more}], used: [{day, amount, part}]}
/// `parts`: each time parts were finished, {id, day, product, good, scrap, each: how much of the material one takes}
/// `products`: {id, now, each, counted, sent: [{order, day, amount, sure: is that the day it left}]}
pub fn run(input: &Value) -> Result<Value, String> {
    let list = |v: &Value| v.as_array().cloned().unwrap_or_default();
    let fixes = |v: &Value| list(&v["counted"]).iter().map(|c| Ok((text(&c["day"]), Step::Count(count(&c["more"])?)))).collect::<Result<Vec<_>, String>>();
    let (material, products, since) = (&input["material"], list(&input["products"]), text(&input["since"]));

    let (mut steps, used) = (fixes(material)?, list(&material["used"]));
    for c in list(&material["came"]) {
        let n = count(&c["good"])?;
        let bad = if c["bad"] == json!(true) { n } else { 0 };
        steps.push((text(&c["day"]), Step::In(n, Range { low: bad, high: bad })));
    }
    for (i, u) in used.iter().enumerate() { steps.push((text(&u["day"]), Step::Out(i, count(&u["amount"])?))) }
    let (got, left) = shelf(count(&material["now"])?, &since, &steps, used.len());

    // From the material into the parts that were made of it.
    let parts: HashMap<String, Value> = list(&input["parts"]).into_iter().map(|p| (p["id"].to_string(), p)).collect();
    let mut into: HashMap<String, Vec<(String, Step)>> = HashMap::new();
    let mut made = vec![];
    for (u, r) in used.iter().zip(&got) {
        if let Some(p) = parts.get(&u["part"].to_string()) {
            let (good, scrap, each) = (count(&p["good"])?, count(&p["scrap"])?, count(&p["each"])?.max(1));
            let waste = (count(&u["amount"])? - each * (good + scrap)).max(0);  // Taken beyond the recipe. The bad ones may be in there.
            let least = (r.low - waste).max(0);
            let some = Range { low: ((least + each - 1) / each - scrap).max(0).min(good), high: r.high.min(good) };
            made.push(json!({"id": p["id"], "low": some.low, "high": some.high}));
            into.entry(p["product"].to_string()).or_default().push((text(&p["day"]), Step::In(good, some)));
        } else if r.high > 0 {  // Nobody wrote down what this went into, so it may be in anything that takes the material.
            for p in &products { into.entry(p["id"].to_string()).or_default().push((text(&u["day"]), Step::In(0, Range { low: 0, high: r.high }))) }
        }
    }
    // Parts that took nothing of it still stand on the same shelf.
    let took: Vec<String> = used.iter().map(|u| u["part"].to_string()).collect();
    for (id, p) in &parts {
        if !took.contains(id) { into.entry(p["product"].to_string()).or_default().push((text(&p["day"]), Step::In(count(&p["good"])?, Range::default()))) }
    }

    // From the parts into the orders that left.
    let (mut orders, mut here) = (BTreeMap::<i64, Range>::new(), vec![]);
    for p in &products {
        let sent = list(&p["sent"]);
        let mut steps = fixes(p)?;
        steps.append(&mut into.remove(&p["id"].to_string()).unwrap_or_default());
        for (i, s) in sent.iter().enumerate() {
            let n = count(&s["amount"])?;
            steps.push((text(&s["day"]), if s["sure"] == json!(true) { Step::Out(i, n) } else { Step::Sometime(i, n) }));
        }
        let (got, left) = shelf(count(&p["now"])?, &since, &steps, sent.len());
        for (s, r) in sent.iter().zip(got) {
            let all = orders.entry(count(&s["order"])?).or_default();
            *all = Range { low: all.low + r.low, high: all.high + r.high };
        }
        here.push(json!({"id": p["id"], "low": left.low, "high": left.high}));
    }
    Ok(json!({"material": {"low": left.low, "high": left.high}, "parts": made, "products": here,
        "orders": orders.iter().map(|(id, r)| json!({"id": id, "low": r.low, "high": r.high})).collect::<Vec<_>>()}))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::stats::Luck;

    fn pick(luck: &mut Luck, most: i64) -> i64 { ((luck.next() * (most + 1) as f64) as i64).min(most) }
    fn on(day: i64) -> String { format!("{day:04}") }

    /// Every way to reach into the shelf, tried one by one: the ranges must be exactly the least and the most that any of them gives.
    #[test]
    fn ranges_are_exact_when_the_days_are_known() {
        let mut luck = Luck(11);
        for _ in 0..4000 {
            let (start, mut there, mut steps, mut plan, mut n) = (pick(&mut luck, 5), 0, vec![], vec![], 0);
            there += start;
            for day in 0..8 {
                if luck.next() < 0.45 {
                    let (good, bad) = (pick(&mut luck, 4), pick(&mut luck, 1) * pick(&mut luck, 4));
                    steps.push((on(day), Step::In(good + bad, Range { low: bad, high: bad })));
                    plan.push((good + bad, bad, None)); there += good + bad;
                } else if there > 0 {
                    let w = 1 + pick(&mut luck, there - 1);
                    steps.push((on(day), Step::Out(n, w))); plan.push((0, w, Some(n))); n += 1; there -= w;
                }
            }
            let (got, left) = shelf(there, "", &steps, n);
            let mut seen = vec![Range { low: i64::MAX, high: -1 }; n + 1];
            fn walk(plan: &[(i64, i64, Option<usize>)], good: i64, bad: i64, taken: &mut Vec<i64>, seen: &mut Vec<Range>) {
                let Some((all, x, out)) = plan.first() else {
                    taken.push(bad);
                    for (s, t) in seen.iter_mut().zip(taken.iter()) { *s = Range { low: s.low.min(*t), high: s.high.max(*t) } }
                    taken.pop(); return;
                };
                if out.is_none() { return walk(&plan[1..], good + all - x, bad + x, taken, seen) }
                for b in (x - good).max(0)..=(*x).min(bad) { taken.push(b); walk(&plan[1..], good - (x - b), bad - b, taken, seen); taken.pop(); }
            }
            walk(&plan, start, 0, &mut vec![], &mut seen);
            assert_eq!(seen[n], left);
            assert_eq!(seen[..n], got[..]);
        }
    }

    /// Whatever really happened lies inside, also when days have no order, some are unknown, people counted wrong and the first days have gaps.
    #[test]
    fn the_truth_is_always_inside() {
        let mut luck = Luck(5);
        for round in 0..40_000 {
            let (mut good, mut bad, gaps) = (pick(&mut luck, 6), 0, pick(&mut luck, 4) - 1);
            let (mut books, mut steps, mut truth, mut lost) = (good, vec![], vec![], 0);
            for day in 0..6 {
                for _ in 0..pick(&mut luck, 3) {
                    match pick(&mut luck, 5) {
                        0 => { let n = pick(&mut luck, 5); good += n; books += n; steps.push((on(day), Step::In(n, Range::default()))) }
                        1 => { let n = pick(&mut luck, 5); bad += n; books += n; steps.push((on(day), Step::In(n, Range { low: n, high: n }))) }
                        2 if good + bad > 0 => {  // Something breaks, and only the next count shows it.
                            if luck.next() * ((good + bad) as f64) < bad as f64 { bad -= 1 } else { good -= 1 }
                            lost += 1; books -= 1;
                            if day > gaps { steps.push((on(day), Step::Count(-1))) }
                        }
                        _ if good + bad > 0 => {
                            let w = 1 + pick(&mut luck, good + bad - 1);
                            let b = (w - good).max(0) + pick(&mut luck, w.min(bad) - (w - good).max(0));
                            good -= w - b; bad -= b; books -= w;
                            let id = truth.len(); truth.push(b);
                            if day <= gaps && luck.next() < 0.5 { steps.push((on(pick(&mut luck, day)), Step::Sometime(id, w))) } else { steps.push((on(day), Step::Out(id, w))) }
                        }
                        _ => {}
                    }
                }
            }
            assert_eq!(books, good + bad);
            let (got, left) = shelf(good + bad, &if gaps < 0 { String::new() } else { on(gaps) }, &steps, truth.len());
            for (r, t) in got.iter().zip(&truth) { assert!(r.low <= *t && *t <= r.high, "round {round}: {r:?} without {t}, lost {lost}") }
            assert!(left.low <= bad && bad <= left.high, "round {round}: {left:?} without {bad} left");
        }
    }

    #[test]
    fn from_a_bad_delivery_to_the_orders() {
        // 10 good screws are there, 8 bad ones come, and a part takes 4. The first two parts use what could all be good.
        let ask = json!({"material": {"now": 2, "came": [{"day": "02", "good": 8, "bad": true}], "counted": [],
                "used": [{"day": "03", "amount": 8, "part": 1}, {"day": "05", "amount": 8, "part": 2}]},
            "parts": [{"id": 1, "day": "03", "product": 7, "good": 2, "scrap": 0, "each": 4}, {"id": 2, "day": "05", "product": 7, "good": 2, "scrap": 0, "each": 4}],
            "products": [{"id": 7, "now": 0, "counted": [], "sent": [{"order": 1, "day": "01", "amount": 1, "sure": true}, {"order": 2, "day": "04", "amount": 2, "sure": true},
                {"order": 3, "day": "06", "amount": 2, "sure": true}]}]});
        let out = run(&ask).unwrap();
        assert_eq!(out["material"], json!({"low": 0, "high": 2}));
        assert_eq!(out["orders"], json!([{"id": 1, "low": 0, "high": 0}, {"id": 2, "low": 0, "high": 2}, {"id": 3, "low": 0, "high": 2}]));
        // With nothing else on the shelf, the first parts must have them.
        let mut only = ask.clone();
        only["material"]["used"] = json!([{"day": "03", "amount": 8, "part": 1}]);
        only["material"]["now"] = json!(0);
        only["parts"].as_array_mut().unwrap().pop();
        only["products"][0]["sent"].as_array_mut().unwrap().pop();
        assert_eq!(run(&only).unwrap()["orders"][1], json!({"id": 2, "low": 2, "high": 2}));
        // Nobody wrote down what the material went into: everything after it may have some, and nothing is certain.
        only["material"]["used"][0]["part"] = json!(null);
        only["parts"] = json!([]);
        only["products"][0]["now"] = json!(1);
        assert_eq!(run(&only).unwrap()["orders"], json!([{"id": 1, "low": 0, "high": 0}, {"id": 2, "low": 0, "high": 2}]));
    }
}

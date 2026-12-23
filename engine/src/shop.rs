//! Production: where the time of each machine goes, in minutes and money, and what a piece costs.
//!
//! OEE = availability × performance × quality (https://www.oee.com/calculating-oee/). Time counts as planned while the company is open
//! and work is on the machine. Stops and changing over take from availability, running slower than planned from performance, and
//! pieces that weren't right the first time from quality. A machine without work is a different matter, so its time is shown apart.
use serde_json::{Value, json};
use std::collections::BTreeMap;

fn num(v: &Value) -> f64 { v.as_f64().filter(|x| x.is_finite()).unwrap_or(0.0) }
fn list<'a>(v: &'a Value, k: &str) -> &'a [Value] { v[k].as_array().map_or(&[], Vec::as_slice) }
fn sum(v: impl Iterator<Item = f64>) -> f64 { v.fold(0.0, |a, b| a + b) }

type Spans = Vec<(f64, f64)>;
/// Stretches of time in order, with those that touch made into one.
fn joined(mut v: Spans) -> Spans {
    v.retain(|s| s.1 > s.0);
    v.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut out: Spans = vec![];
    for s in v { match out.last_mut() { Some(l) if s.0 <= l.1 => l.1 = l.1.max(s.1), _ => out.push(s) } }
    out
}
/// What two rows of stretches have in common.
fn both(a: &[(f64, f64)], b: &[(f64, f64)]) -> Spans {
    let (mut i, mut j, mut out) = (0, 0, vec![]);
    while i < a.len() && j < b.len() {
        let (from, to) = (a[i].0.max(b[j].0), a[i].1.min(b[j].1));
        if to > from { out.push((from, to)) }
        if a[i].1 < b[j].1 { i += 1 } else { j += 1 }
    }
    out
}
fn long(v: &[(f64, f64)]) -> f64 { sum(v.iter().map(|s| s.1 - s.0)) }

/// What one good piece costs in cents: its material and machine time, and those of the pieces that were scrapped on the way.
fn cost(material: f64, steps: &[(f64, f64)]) -> f64 { steps.iter().fold(material, |so_far, (work, scrapped)| (so_far + work) / (1.0 - scrapped.clamp(0.0, 0.99))) }

pub fn run(given: &Value) -> Result<Value, String> {
    let span = |v: &Value| (num(&v["from"]), num(&v["to"]));
    let open = joined(list(given, "open").iter().map(|x| (num(&x[0]), num(&x[1]))).collect());
    let mut losses: Vec<(f64, f64, Value)> = vec![];
    let machines: Vec<Value> = list(given, "machines").iter().map(|m| {
        let (id, rate) = (&m["id"], m["rate"].as_f64());
        let runs: Vec<&Value> = list(given, "runs").iter().filter(|r| r["machine"] == *id).collect();
        let planned = both(&open, &joined(runs.iter().map(|r| span(r)).collect()));
        let mut why: BTreeMap<String, (f64, usize)> = BTreeMap::new();
        let mut still: Spans = vec![];
        for s in list(given, "stops").iter().filter(|s| s["machine"] == *id) {
            let part = both(&planned, &[span(s)]);
            if part.is_empty() { continue }
            let one = why.entry(s["reason"].as_str().unwrap_or("").trim().to_string()).or_default();
            (one.0, one.1) = (one.0 + long(&part), one.1 + 1);
            still.extend(part);
        }
        let (all, stopped) = (long(&planned), long(&joined(still)));
        let setup = sum(runs.iter().map(|r| num(&r["setup"]))).min(all - stopped);
        let running = all - stopped - setup;
        let ideal = sum(runs.iter().map(|r| num(&r["each"]) / 60.0 * (num(&r["good"]) + num(&r["rework"]) + num(&r["scrap"]))));
        let (right, again) = (sum(runs.iter().map(|r| num(&r["good"]))), sum(runs.iter().map(|r| num(&r["rework"]) + num(&r["scrap"]))));
        let wasted = sum(runs.iter().map(|r| num(&r["each"]) / 60.0 * (num(&r["rework"]) + num(&r["scrap"]))));
        let mut lose = |kind: &str, reason: &str, minutes: f64, times: usize| if minutes > 0.5 {
            let cents = rate.map(|r| minutes / 60.0 * r);
            losses.push((cents.unwrap_or(0.0), minutes, json!({ "kind": kind, "reason": reason, "machine": id, "minutes": minutes, "cents": cents, "times": times })));
        };
        for (reason, (minutes, times)) in &why { lose("stop", reason, *minutes, *times) }
        lose("setup", "", setup, runs.iter().filter(|r| num(&r["setup"]) > 0.0).count());
        lose("slow", "", running - ideal, runs.len());
        lose("again", "", wasted, again as usize);
        let share = |a: f64, b: f64| if b > 0.0 { json!(a / b) } else { Value::Null };
        let (available, speed, good) = (running / all, ideal / running, right / (right + again));
        json!({ "id": id, "open": long(&open), "planned": all, "stopped": stopped, "setup": setup, "running": running, "ideal": ideal, "right": right, "again": again,
            "availability": share(running, all), "performance": share(ideal, running), "quality": share(right, right + again),
            "oee": if all > 0.0 && running > 0.0 && right + again > 0.0 { json!(available * speed.min(1.0) * good) } else { Value::Null } })
    }).collect();
    losses.sort_by(|a, b| b.0.total_cmp(&a.0).then(b.1.total_cmp(&a.1)));
    let products: Vec<Value> = list(given, "products").iter().map(|p| {
        let steps = list(p, "steps");
        // Without a price for an hour or for a material there is no cost, and nobody should think that it is nought.
        let known = p["material"].is_number() && !steps.is_empty() && steps.iter().all(|s| s["rate"].is_number() && s["each"].is_number());
        let batch = num(&p["batch"]).max(1.0);
        let work: Vec<(f64, f64)> = steps.iter().map(|s| ((num(&s["setup"]) / batch + num(&s["each"]) / 60.0) / 60.0 * num(&s["rate"]), num(&s["scrapped"]))).collect();
        let (material, price) = (num(&p["material"]), num(&p["price"]));
        let mut hours: Vec<(i64, f64)> = vec![];
        for s in steps { let (m, t) = (s["machine"].as_i64().unwrap_or(0), (num(&s["setup"]) / batch + num(&s["each"]) / 60.0) / 60.0); match hours.iter_mut().find(|h| h.0 == m) { Some(h) => h.1 += t, None => hours.push((m, t)) } }
        json!({ "id": p["id"], "cost": known.then(|| cost(material, &work)), "plain": known.then(|| material + sum(work.iter().map(|w| w.0))), "work": known.then(|| sum(work.iter().map(|w| w.0))),
            "hours": hours.iter().map(|h| json!([h.0, h.1])).collect::<Vec<_>>(),
            // What an hour on each machine brings in with this product. On the machine that holds everything up, this is what counts.
            "brings": if p["material"].is_number() { hours.iter().filter(|h| h.1 > 0.0).map(|h| json!([h.0, (price - material) / h.1])).collect::<Vec<_>>() } else { vec![] } })
    }).collect();
    Ok(json!({ "machines": machines, "losses": losses.into_iter().map(|l| l.2).collect::<Vec<_>>(), "products": products }))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn close(v: &Value, right: f64, by: f64) { let v = v.as_f64().unwrap(); assert!((v - right).abs() < by, "{v} {right}") }

    #[test]
    fn the_published_example_comes_out() {
        // https://www.oee.com/calculating-oee/: a shift of 420 minutes, 47 of them stopped, 1 second a piece, 19,271 made, 423 rejected.
        let said = run(&json!({ "open": [[0, 420]], "machines": [{ "id": 1, "rate": 6000 }], "stops": [{ "machine": 1, "reason": "Jam", "from": 100, "to": 147 }],
            "runs": [{ "machine": 1, "from": 0, "to": 420, "setup": 0, "each": 1, "good": 19271 - 423, "rework": 23, "scrap": 400 }] })).unwrap();
        let m = &said["machines"][0];
        close(&m["availability"], 0.8881, 5e-5);
        close(&m["performance"], 0.8611, 5e-5);
        close(&m["quality"], 0.9780, 6e-5);
        close(&m["oee"], 0.7479, 5e-5);
        // Every lost minute stands in one of the losses.
        let lost: f64 = said["losses"].as_array().unwrap().iter().map(|l| l["minutes"].as_f64().unwrap()).sum();
        assert!((420.0 - lost - 0.7479 * 420.0).abs() < 0.05, "{lost}");
        assert_eq!((&said["losses"][0]["kind"], &said["losses"][1]["reason"]), (&json!("slow"), &json!("Jam")));
        close(&said["losses"][1]["cents"], 4700.0, 1e-6);
    }

    #[test]
    fn closed_hours_and_time_without_work_are_no_loss() {
        let said = run(&json!({ "open": [[0, 60], [100, 160]], "machines": [{ "id": 1 }, { "id": 2 }],
            "stops": [{ "machine": 1, "reason": "Belt", "from": 50, "to": 110 }, { "machine": 1, "reason": "Belt", "from": 150, "to": 155 }, { "machine": 2, "reason": "Belt", "from": 0, "to": 50 }],
            "runs": [{ "machine": 1, "from": 10, "to": 120, "setup": 5, "each": 60, "good": 40, "rework": 0, "scrap": 0 }] })).unwrap();
        let m = &said["machines"][0];
        close(&m["planned"], 70.0, 1e-9); // 10 to 60 and 100 to 120.
        close(&m["stopped"], 20.0, 1e-9); // 50 to 60 and 100 to 110. The other stop came when nothing was on the machine.
        close(&m["availability"], 45.0 / 70.0, 1e-9);
        assert!(said["machines"][1]["oee"].is_null() && said["losses"][0]["cents"].is_null());
        assert!(said["losses"].as_array().unwrap().iter().all(|l| l["machine"] == 1));
    }

    #[test]
    fn scrap_makes_the_good_pieces_dearer() {
        // 100 of material, an hour of 60, of which 1 of 10 is scrapped, then half an hour of 40 without scrap: (100 + 60) / 0.9 + 20.
        let said = run(&json!({ "products": [{ "id": 1, "price": 400, "material": 100, "batch": 1, "steps": [{ "machine": 1, "setup": 30, "each": 1800, "rate": 60, "scrapped": 0.1 }, { "machine": 2, "setup": 0, "each": 1800, "rate": 40, "scrapped": 0 }] },
            { "id": 2, "price": 400, "material": 100, "steps": [{ "machine": 1, "setup": 0, "each": 60, "rate": null }] }] })).unwrap();
        close(&said["products"][0]["cost"], 160.0 / 0.9 + 20.0, 1e-9);
        close(&said["products"][0]["plain"], 180.0, 1e-9);
        assert_eq!(said["products"][0]["brings"], json!([[1, 300.0], [2, 600.0]]));
        assert!(said["products"][1]["cost"].is_null());
    }
}

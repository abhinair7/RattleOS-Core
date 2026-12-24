//! What a month of a model costs in three ways: paid by the token, on rented GPUs, and on GPUs that are bought. The one number that
//! decides is how busy the GPUs are, since a rented one costs the same while it waits.

use serde_json::{Value, json};

const HOURS: f64 = 730.0; // In a month, on average.
const MOST: f64 = 4096.0; // GPUs.

struct Load { read: f64, write: f64, speed: f64, busy: f64, gpus: f64 }

impl Load {
    /// Hours that one group of GPUs needs for a month's text if it never waits. Reading is part of it: `speed` counts the tokens that are
    /// written while the usual share is read, which is how a load test measures it.
    fn hours(&self) -> f64 { self.write * 1e6 / self.speed / 3600.0 }
    /// Groups that keep up with the busiest hour, not with the average one.
    fn groups(&self) -> f64 { (self.hours() * self.busy / HOURS).ceil().max(1.0) }
    fn cards(&self) -> f64 { self.groups() * self.gpus }
    /// The share of what is there that gets used.
    fn used(&self) -> f64 { self.hours() / (self.groups() * HOURS) }
}

fn number(v: &Value, name: &str, least: f64, most: f64) -> Result<f64, String> {
    v[name].as_f64().filter(|n| (least..=most).contains(n)).ok_or(format!("{name} has to be between {least} and {most}."))
}

pub fn run(given: &Value) -> Result<Value, String> {
    let load = Load {
        read: number(given, "read", 0.0, 1e9)?, write: number(given, "write", 1e-6, 1e9)?, speed: number(given, "speed", 0.01, 1e9)?,
        busy: number(given, "busy", 1.0, HOURS)?, gpus: number(given, "gpus", 1.0, MOST)?,
    };
    let token = (number(given, "read_price", 0.0, 1e4)?, number(given, "write_price", 0.0, 1e4)?);
    let rent = number(given, "rent", 0.0, 1e4)?;
    let (price, years, watts, power, care) = (number(given, "price", 0.0, 1e9)?, number(given, "years", 0.5, 15.0)?, number(given, "watts", 0.0, 1e5)?, number(given, "power", 0.0, 10.0)?, number(given, "care", 0.0, 1e8)?);
    // Of one group, for a month. `price`, `watts` and `rent` are for one GPU with its share of the server, and `care` for all of it.
    let own = |groups: f64| groups * load.gpus * (price / (years * 12.0) + watts / 1000.0 * HOURS * power) + care;
    let month = |share: f64| {
        let l = Load { read: load.read * share, write: load.write * share, ..load };
        [l.read * token.0 + l.write * token.1, l.cards() * HOURS * rent, own(l.groups())]
    };
    let now = month(1.0);
    let hourly = 3600.0 * load.speed / 1e6 * (token.1 + if load.write > 0.0 { load.read / load.write * token.0 } else { 0.0 });
    // How busy one group has to be before it costs less than paying for each token. Above 1 it never does at these prices.
    let even = |cost: f64| if hourly > 0.0 { Some(cost / (hourly * HOURS)) } else { None };
    let (rented, owned) = (load.gpus * HOURS * rent, own(1.0));
    let names = ["token", "rent", "buy"];
    let best = (0..3).min_by(|a, b| now[*a].total_cmp(&now[*b])).unwrap_or(0);
    // From a hundredth of today's load to a hundred times as much, for the curve, and where the cheapest way changes on it.
    let line: Vec<Value> = (0..=80).map(|k| { let share = 10f64.powf(k as f64 / 20.0 - 2.0); let m = month(share); json!([share, m[0], m[1], m[2]]) }).collect();
    let cheapest = |share: f64| { let m = month(share); (0..3).min_by(|a, b| m[*a].total_cmp(&m[*b])).unwrap_or(0) };
    let mut turns = vec![];
    let mut last = cheapest(0.01);
    for k in 1..=4000 {
        let share = 10f64.powf(k as f64 / 1000.0 - 2.0);
        let now = cheapest(share);
        if now != last { turns.push(json!({"at": share, "to": names[now]})); last = now }
    }
    Ok(json!({
        "month": {"token": now[0], "rent": now[1], "buy": now[2]}, "best": names[best], "cards": load.cards(), "groups": load.groups(), "used": load.used(), "worth": hourly,
        "even": {"rent": even(rented), "buy": even(owned)}, "each": {"token": now[0] / load.write, "rent": now[1] / load.write, "buy": now[2] / load.write},
        "line": line, "turns": turns.first(), "months": if now[1] > now[2] - load.cards() * price / (years * 12.0) { Some(load.cards() * price / (now[1] - now[2] + load.cards() * price / (years * 12.0))) } else { None },
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn asked(more: &[(&str, f64)]) -> Value {
        let mut v = json!({"read": 0.0, "write": 100.0, "speed": 1111.111, "busy": 1.0, "gpus": 1.0, "read_price": 0.0, "write_price": 2.0, "rent": 4.5, "price": 36000.0, "years": 3.0, "watts": 1000.0, "power": 0.1, "care": 0.0});
        for (k, n) in more { v[*k] = json!(n) }
        run(&v).unwrap()
    }

    #[test]
    fn a_busy_gpu_pays_and_an_idle_one_does_not() {
        // Four million tokens an hour at $2 a million are $8, so a GPU for $4.50 an hour has to be busy 56% of the time.
        let v = asked(&[]);
        assert!((v["worth"].as_f64().unwrap() - 8.0).abs() < 1e-3);
        assert!((v["even"]["rent"].as_f64().unwrap() - 0.5625).abs() < 1e-3);
        assert_eq!(v["best"], "token"); // 100 million tokens are 25 hours of work in a month of 730.
        assert_eq!(asked(&[("write", 2000.0)])["best"], "buy");
        assert_eq!(asked(&[("write", 2000.0), ("price", 200_000.0)])["best"], "rent");
    }

    #[test]
    fn enough_gpus_for_the_busiest_hour() {
        // The same text in a fifth of the hours needs more GPUs, which then wait for the rest of the time.
        let (even, rush) = (asked(&[("write", 2000.0)]), asked(&[("write", 2000.0), ("busy", 5.0)]));
        assert_eq!((even["cards"].as_f64(), rush["cards"].as_f64()), (Some(1.0), Some(4.0)));
        assert!(rush["used"].as_f64().unwrap() < even["used"].as_f64().unwrap());
        assert!(rush["month"]["rent"].as_f64().unwrap() > even["month"]["rent"].as_f64().unwrap());
        assert_eq!(rush["month"]["token"], even["month"]["token"]);
    }

    #[test]
    fn the_turning_point_is_where_both_cost_the_same() {
        let v = asked(&[("price", 1e6)]);
        let at = v["turns"]["at"].as_f64().unwrap();
        let there = asked(&[("price", 1e6), ("write", 100.0 * at)]);
        let (t, r) = (there["month"]["token"].as_f64().unwrap(), there["month"]["rent"].as_f64().unwrap());
        assert!((t / r - 1.0).abs() < 0.01, "{t} {r}");
        assert_eq!(v["line"].as_array().unwrap().len(), 81);
    }

    #[test]
    fn bought_ones_have_paid_for_themselves_after_so_many_months() {
        // $4.50 for 730 hours against $73 of power: $3,212 a month less, for $36,000.
        assert!((asked(&[("write", 2000.0)])["months"].as_f64().unwrap() - 36000.0 / 3212.0).abs() < 1e-6);
        assert!(asked(&[("rent", 0.05)])["months"].is_null());
        assert!(asked(&[("write_price", 0.0)])["even"]["rent"].is_null());
    }

    #[test]
    fn what_cannot_be_is_refused() {
        for (k, n) in [("write", 0.0), ("speed", -1.0), ("gpus", 0.0), ("years", 0.0), ("busy", 0.5), ("rent", -1.0)] {
            let mut v = json!({"read": 0.0, "write": 1.0, "speed": 1.0, "busy": 1.0, "gpus": 1.0, "read_price": 0.0, "write_price": 2.0, "rent": 1.0, "price": 1.0, "years": 3.0, "watts": 1.0, "power": 0.1, "care": 0.0});
            v[k] = json!(n);
            assert!(run(&v).is_err(), "{k}");
        }
    }
}

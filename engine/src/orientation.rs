//! A uniform direction has uniform height on the unit sphere. Check that result
//! independently by sampling points in the unit ball and normalizing the radius.
use crate::stats::{Luck, wilson};
use serde_json::{Value, json};

pub fn run(input: &Value) -> Result<Value, String> {
    let degrees = input["degrees"].as_f64().filter(|d| (0.0..=90.0).contains(d))
        .ok_or("Use an angle between 0 and 90 degrees.")?;
    let samples = input["samples"].as_u64().filter(|n| (1..=10_000_000).contains(n))
        .ok_or("Use 1 to 10000000 samples.")?;
    let seed = input["seed"].as_u64().ok_or("Use a non-negative 64-bit integer seed.")?;
    let angle = degrees.to_radians();
    let (belt, edge) = angle.sin_cos();
    let mut luck = Luck(seed);
    let mut draw = || 2.0 * luck.next() - 1.0;
    let (mut horizontal, mut vertical) = (0u64, 0u64);
    for _ in 0..samples {
        let height = loop {
            let (x, y, z) = (draw(), draw(), draw());
            let r2 = x*x + y*y + z*z;
            if r2 > 0.0 && r2 <= 1.0 { break z.abs() / r2.sqrt() }
        };
        if height <= belt { horizontal += 1 }
        if height >= edge || degrees == 90.0 { vertical += 1 }
    }
    let report = |probability: f64, count: u64| {
        let (low, high) = wilson(count as f64, samples as f64);
        json!({"probability":probability, "count":count, "low":low, "high":high})
    };
    let h = report(belt, horizontal);
    // Half-angle form avoids subtraction of two nearly equal numbers.
    let v = report(if degrees == 90.0 { 1.0 } else { 2.0 * (angle / 2.0).sin().powi(2) }, vertical);
    Ok(json!({"degrees":degrees,"samples":samples,"seed":seed,
        "rod":{"horizontal":h,"vertical":v},"disc":{"horizontal":v,"vertical":h}}))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn sample(d: f64) -> Value {
        run(&json!({"degrees":d,"samples":100000,"seed":42})).unwrap()
    }
    #[test]
    fn belt_and_caps() {
        let r = sample(1.0);
        assert_eq!(r, sample(1.0));
        let h = &r["rod"]["horizontal"];
        let v = &r["rod"]["vertical"];
        assert_eq!(*v, r["disc"]["horizontal"]);
        assert_eq!(*h, r["disc"]["vertical"]);
        let ratio = h["probability"].as_f64().unwrap() / v["probability"].as_f64().unwrap();
        assert!((ratio - 114.58865).abs() < 0.00001);
        assert!((1400..2100).contains(&h["count"].as_u64().unwrap()));
        assert!((1..45).contains(&v["count"].as_u64().unwrap()));
    }
    #[test]
    fn tolerances_can_overlap() {
        let all = sample(90.0);
        for axis in ["horizontal","vertical"] {
            assert_eq!(all["rod"][axis]["count"], 100000);
            assert_eq!(all["rod"][axis]["probability"], 1.0);
        }
        assert_eq!(sample(0.0)["rod"]["vertical"]["probability"], 0.0);
        assert!(run(&json!({"degrees":91,"samples":1,"seed":0})).is_err());
        assert!(run(&json!({"degrees":1,"samples":10000001,"seed":0})).is_err());
    }
}

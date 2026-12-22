//! A small neural network: layers of ReLU units, trained with Adam on small batches, and stopped when it gets no better.
//!
//! Each input is a value's place among the values that were learned from, between -1 and 1, so one extreme reading can't
//! upset it. A second input for each column says that a value is missing.

use serde_json::{Value, json};

const HIDDEN: [usize; 2] = [64, 32];
const BATCH: usize = 32;
const STEP: f64 = 0.002;
const DECAY: f64 = 1e-4;
const DROP: f64 = 0.1;

struct Layer {
    wide: usize, // Inputs. Each unit has one weight for each, and one more on its own.
    weights: Vec<f64>,
}

pub struct Net {
    bins: Vec<f64>, // How many different places each column has.
    layers: Vec<Layer>,
    middle: f64,
    spread: f64,
}

impl Layer {
    fn out(&self, input: &[f64], last: bool) -> Vec<f64> {
        self.weights.chunks_exact(self.wide + 1).map(|unit| {
            let sum = unit[self.wide] + unit.iter().zip(input).map(|(w, x)| w * x).sum::<f64>();
            if last { sum } else { sum.max(0.0) }
        }).collect()
    }
}

impl Net {
    fn input(&self, row: &[u8]) -> Vec<f64> {
        row.iter().zip(&self.bins).flat_map(|(&b, n)| if b == 0 { [0.0, 1.0] } else { [2.0 * (f64::from(b) - 0.5) / n - 1.0, 0.0] }).collect()
    }

    pub fn scores(&self, row: &[u8]) -> Vec<f64> {
        let last = self.layers.len() - 1;
        let out = self.layers.iter().enumerate().fold(self.input(row), |x, (i, l)| l.out(&x, i == last));
        out.into_iter().map(|y| self.middle + self.spread * y).collect()
    }

    /// Backpropagation: add to `slope` how much this row's loss rises with each weight. `drop` may leave a unit out, or scale it.
    /// The tests compare every one of these numbers with the loss measured on both sides of the weight.
    fn slope(&self, input: &[f64], truth: f64, classes: usize, mut drop: impl FnMut(f64) -> f64, slope: &mut [Vec<f64>]) {
        let last = self.layers.len() - 1;
        let mut seen = vec![input.to_vec()];
        for (i, l) in self.layers.iter().enumerate() {
            let mut out = l.out(&seen[i], i == last);
            if i != last { for x in &mut out { *x = drop(*x) } }
            seen.push(out);
        }
        let out = &seen[last + 1];
        let mut error: Vec<f64> = if classes == 0 { vec![out[0] - (truth - self.middle) / self.spread] } else {
            let top = out.iter().copied().fold(f64::MIN, f64::max);
            let sum: f64 = out.iter().map(|o| (o - top).exp()).sum();
            out.iter().enumerate().map(|(k, o)| (o - top).exp() / sum - f64::from(k == truth as usize)).collect()
        };
        for i in (0..=last).rev() {
            let (l, input) = (&self.layers[i], &seen[i]);
            let mut back = vec![0.0; l.wide];
            for (u, &e) in error.iter().enumerate().filter(|(_, e)| **e != 0.0) {
                let at = u * (l.wide + 1);
                for j in 0..l.wide { slope[i][at + j] += e * input[j]; back[j] += e * l.weights[at + j] }
                slope[i][at + l.wide] += e;
            }
            // A unit that gave nothing passes nothing back.
            error = back.iter().zip(input).map(|(b, x)| if *x > 0.0 { *b } else { 0.0 }).collect();
        }
    }

    /// Learn from the rows in `learn`. `classes` is 0 for an amount. `loss` says how wrong the network is on rows kept for that,
    /// and the best version seen is the one that is kept.
    pub fn fit(bins: Vec<usize>, table: &[Vec<u8>], truth: &[f64], learn: &[usize], classes: usize, mut next: impl FnMut(usize) -> usize, loss: impl Fn(&Net) -> f64) -> Net {
        let mean = learn.iter().map(|&r| truth[r]).sum::<f64>() / learn.len() as f64;
        let spread = (learn.iter().map(|&r| (truth[r] - mean).powi(2)).sum::<f64>() / learn.len() as f64).sqrt().max(1e-12);
        let (middle, spread) = if classes == 0 { (mean, spread) } else { (0.0, 1.0) };
        let sizes = [&[bins.len() * 2], &HIDDEN[..], &[classes.max(1)]].concat();
        let mut chance = move || (next(1 << 20) as f64 + 0.5) / f64::from(1 << 20);
        let layers = sizes.windows(2).map(|s| {
            let reach = (6.0 / s[0] as f64).sqrt(); // He's rule, so that signals neither fade nor blow up.
            Layer { wide: s[0], weights: (0..s[1] * (s[0] + 1)).map(|i| if i % (s[0] + 1) == s[0] { 0.0 } else { (chance() * 2.0 - 1.0) * reach }).collect() }
        }).collect();
        let mut net = Net { bins: bins.iter().map(|&b| b.max(1) as f64).collect(), layers, middle, spread };
        let zero = |net: &Net| net.layers.iter().map(|l| vec![0.0; l.weights.len()]).collect::<Vec<_>>();
        let (mut slope, mut first, mut second) = (zero(&net), zero(&net), zero(&net));
        let copy = |net: &Net| net.layers.iter().map(|l| l.weights.clone()).collect::<Vec<_>>();
        let (mut best, mut kept, mut since, mut turn) = (loss(&net), copy(&net), 0, 0);
        let mut order = learn.to_vec();
        for _ in 0..(3_000_000 / learn.len()).clamp(8, 200) {
            for i in (1..order.len()).rev() { order.swap(i, (chance() * (i + 1) as f64) as usize) }
            for some in order.chunks(BATCH) {
                for s in &mut slope { s.fill(0.0) }
                for &r in some {
                    // Leaving some units out each time keeps any one of them from learning rows by heart.
                    net.slope(&net.input(&table[r]), truth[r], classes, |x| if chance() < DROP { 0.0 } else { x / (1.0 - DROP) }, &mut slope);
                }
                turn += 1;
                let (fade, fade2) = (1.0 - 0.9f64.powi(turn), 1.0 - 0.999f64.powi(turn));
                for (i, l) in net.layers.iter_mut().enumerate() {
                    for (j, w) in l.weights.iter_mut().enumerate() {
                        let g = slope[i][j] / some.len() as f64;
                        first[i][j] = 0.9 * first[i][j] + 0.1 * g;
                        second[i][j] = 0.999 * second[i][j] + 0.001 * g * g;
                        *w -= STEP * (first[i][j] / fade / ((second[i][j] / fade2).sqrt() + 1e-8) + DECAY * *w);
                    }
                }
            }
            let now = loss(&net);
            if now < best - 1e-6 { (best, kept, since) = (now, copy(&net), 0) } else { since += 1 }
            if since >= 15 { break }
        }
        for (l, w) in net.layers.iter_mut().zip(kept) { l.weights = w }
        net
    }

    pub fn save(&self) -> Value {
        json!({"bins": self.bins, "middle": self.middle, "spread": self.spread, "layers": self.layers.iter().map(|l| json!({"wide": l.wide, "weights": l.weights})).collect::<Vec<_>>()})
    }

    pub fn load(v: &Value, columns: usize, outputs: usize) -> Option<Net> {
        let numbers = |v: &Value| v.as_array()?.iter().map(Value::as_f64).collect::<Option<Vec<f64>>>();
        let layers: Vec<Layer> = v["layers"].as_array()?.iter().map(|l| Some(Layer { wide: l["wide"].as_u64()? as usize, weights: numbers(&l["weights"])? })).collect::<Option<_>>()?;
        let net = Net { bins: numbers(&v["bins"])?, layers, middle: v["middle"].as_f64()?, spread: v["spread"].as_f64()? };
        // Every layer has to fit the one before it.
        let mut wide = columns * 2;
        for l in &net.layers {
            if l.wide != wide || l.weights.is_empty() || l.weights.len() % (wide + 1) != 0 { return None }
            wide = l.weights.len() / (wide + 1);
        }
        (net.bins.len() == columns && !net.layers.is_empty() && wide == outputs).then_some(net)
    }
}


#[cfg(test)]
mod tests {
    use super::*;

    /// How wrong the network is on one row, worked out forwards only.
    fn loss(net: &Net, x: &[f64], truth: f64, classes: usize) -> f64 {
        let last = net.layers.len() - 1;
        let out = net.layers.iter().enumerate().fold(x.to_vec(), |x, (i, l)| l.out(&x, i == last));
        if classes == 0 { return (out[0] - (truth - net.middle) / net.spread).powi(2) / 2.0 }
        let top = out.iter().copied().fold(f64::MIN, f64::max);
        out.iter().map(|o| (o - top).exp()).sum::<f64>().ln() - (out[truth as usize] - top)
    }

    /// Every slope is compared with the change in loss when only that weight moves a little, up and down.
    #[test]
    fn backpropagation_matches_measured_slopes() {
        let mut seed = 7u64;
        let mut next = move || { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; (seed >> 11) as f64 / (1u64 << 53) as f64 * 2.0 - 1.0 };
        for classes in [0usize, 2, 5] {
            let sizes = [6, 9, 7, classes.max(1)];
            let layers = sizes.windows(2).map(|s| Layer { wide: s[0], weights: (0..s[1] * (s[0] + 1)).map(|_| next()).collect() }).collect();
            let mut net = Net { bins: vec![], layers, middle: 3.0, spread: 2.0 };
            let mut reached = 0;
            for row in 0..24 {
                let x: Vec<f64> = (0..6).map(|_| next()).collect();
                let truth = if classes == 0 { 3.0 + 4.0 * next() } else { f64::from(row % classes as u32) };
                let mut slope: Vec<Vec<f64>> = net.layers.iter().map(|l| vec![0.0; l.weights.len()]).collect();
                net.slope(&x, truth, classes, |x| x, &mut slope);
                reached += usize::from(slope[0].iter().any(|s| s.abs() > 1e-6));
                for i in 0..net.layers.len() { for j in 0..net.layers[i].weights.len() {
                    let (was, h) = (net.layers[i].weights[j], 1e-6);
                    net.layers[i].weights[j] = was + h; let up = loss(&net, &x, truth, classes);
                    net.layers[i].weights[j] = was - h; let down = loss(&net, &x, truth, classes);
                    net.layers[i].weights[j] = was;
                    let measured = (up - down) / (2.0 * h);
                    assert!((measured - slope[i][j]).abs() < 1e-6 * (1.0 + measured.abs()), "classes {classes} layer {i} weight {j}: {} against {measured}", slope[i][j]);
                } }
            }
            // Units can all be off for one row, and then nothing should pass back. For most rows something has to.
            assert!(reached > 12, "classes {classes}: only {reached} of 24 rows reached the first layer");
        }
    }
}

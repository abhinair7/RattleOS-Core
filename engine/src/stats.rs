//! How sure a result is. Each function names its method, and its tests hold values from SciPy 1.18.
//!
//! What these numbers cover: the luck of which rows were in the test. They take the trained model as given, so they don't say how much
//! another training run would differ. They hold for new rows only if those come from the same source as the test rows.

/// SplitMix64. The same seed gives the same luck on every computer.
pub(crate) struct Luck(pub(crate) u64);

impl Luck {
    pub(crate) fn next(&mut self) -> f64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64
    }
}

/// The natural logarithm of the gamma function, by Lanczos' approximation (g = 7, n = 9).
pub(crate) fn ln_gamma(x: f64) -> f64 {
    const C: [f64; 9] = [0.999_999_999_999_809_9, 676.520_368_121_885_1, -1_259.139_216_722_402_8, 771.323_428_777_653_1, -176.615_029_162_140_6, 12.507_343_278_686_905, -0.138_571_095_265_720_12, 9.984_369_578_019_572e-6, 1.505_632_735_149_311_6e-7];
    let x = x - 1.0;
    let sum = C.iter().enumerate().skip(1).fold(C[0], |s, (i, c)| s + c / (x + i as f64));
    let t = x + 7.5;
    0.5 * (2.0 * std::f64::consts::PI).ln() + (x + 0.5) * t.ln() - t + sum.ln()
}

/// The regularized incomplete beta function, by its continued fraction (Lentz' method).
fn beta(a: f64, b: f64, x: f64) -> f64 {
    if x <= 0.0 { return 0.0 }
    if x >= 1.0 { return 1.0 }
    if x > (a + 1.0) / (a + b + 2.0) { return 1.0 - beta(b, a, 1.0 - x) }
    let front = (ln_gamma(a + b) - ln_gamma(a) - ln_gamma(b) + a * x.ln() + b * (-x).ln_1p()).exp() / a;
    let safe = |v: f64| if v.abs() < 1e-300 { 1e-300 } else { v };
    let (mut c, mut d) = (1.0, 1.0 / safe(1.0 - (a + b) * x / (a + 1.0)));
    let mut out = d;
    for m in 1..500 {
        let m = f64::from(m);
        for step in [m * (b - m) * x / ((a + 2.0 * m - 1.0) * (a + 2.0 * m)), -(a + m) * (a + b + m) * x / ((a + 2.0 * m) * (a + 2.0 * m + 1.0))] {
            d = 1.0 / safe(1.0 + step * d);
            c = safe(1.0 + step / c);
            out *= c * d;
        }
        if (c * d - 1.0).abs() < 1e-15 { break }
    }
    front * out
}

/// The chance of a value at least this far from 0, in either direction, under Student's t distribution.
pub fn beyond(t: f64, free: f64) -> f64 {
    beta(free / 2.0, 0.5, free / (free + t * t))
}

/// The value that a normal distribution stays under with this chance (Acklam's approximation, right to seven digits).
pub fn normal(share: f64) -> f64 {
    if share > 0.5 { return -normal(1.0 - share) }
    let fold = |c: &[f64], x: f64| c.iter().fold(0.0, |a, b| a * x + b);
    if share < 0.02425 {
        let q = (-2.0 * share.max(1e-300).ln()).sqrt();
        return fold(&[-7.784894002430293e-3, -3.223964580411365e-1, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783], q)
            / fold(&[7.784695709041462e-3, 3.224671290700398e-1, 2.445134137142996, 3.754408661907416, 1.0], q);
    }
    let (q, r) = (share - 0.5, (share - 0.5).powi(2));
    fold(&[-3.969683028665376e1, 2.209460984245205e2, -2.759285104469687e2, 1.383577518672690e2, -3.066479806614716e1, 2.506628277459239], r) * q
        / fold(&[-5.447609879822406e1, 1.615858368580409e2, -1.556989798598866e2, 6.680131188771972e1, -1.328068155288572e1, 1.0], r)
}

/// The value that Student's t stays within, on both sides of 0, in 95 of 100 cases.
pub fn within95(free: f64) -> f64 {
    let (mut low, mut high) = (0.0, 1e4);
    for _ in 0..200 {
        let middle = (low + high) / 2.0;
        if beyond(middle, free) > 0.05 { low = middle } else { high = middle }
    }
    (low + high) / 2.0
}

const Z95: f64 = 1.959_963_984_540_054;
const Z80: f64 = 0.841_621_233_572_914;

/// Wilson's 95% interval for a share, from independent yes-or-no results.
pub fn wilson(right: f64, all: f64) -> (f64, f64) {
    let (p, z2) = (right / all, Z95 * Z95);
    let middle = (p + z2 / (2.0 * all)) / (1.0 + z2 / all);
    let half = Z95 / (1.0 + z2 / all) * (p * (1.0 - p) / all + z2 / (4.0 * all * all)).sqrt();
    ((middle - half).max(0.0), (middle + half).min(1.0))
}

/// McNemar's exact test: of the rows that only one of two methods got right, `a` and `b`, is the split further from even than chance gives?
#[cfg(test)] // `flips` gives the same for single questions. The tests hold one against the other.
pub fn mcnemar(a: usize, b: usize) -> f64 {
    let (few, n) = (a.min(b), (a + b) as f64);
    let halves = n * 0.5f64.ln();
    let tail: f64 = (0..=few).map(|k| (ln_gamma(n + 1.0) - ln_gamma(k as f64 + 1.0) - ln_gamma(n - k as f64 + 1.0) + halves).exp()).sum();
    (2.0 * tail).min(1.0)
}

/// Fisher's exact test of two shares, `a` of `a + b` against `c` of `c + d`, in both directions.
pub fn fisher(a: usize, b: usize, c: usize, d: usize) -> f64 {
    let ln = |n: usize| ln_gamma(n as f64 + 1.0);
    let (r1, r2, k, n) = (a + b, c + d, a + c, a + b + c + d);
    let chance = |x: usize| (ln(r1) + ln(r2) + ln(k) + ln(n - k) - ln(n) - ln(x) - ln(r1 - x) - ln(k - x) - ln(r2 + x - k)).exp();
    let seen = chance(a) * (1.0 + 1e-7);
    (k.saturating_sub(r2)..=k.min(r1)).map(chance).filter(|p| *p <= seen).sum::<f64>().min(1.0)
}

/// An exact test of whole-number differences between two methods on the same questions. If neither were better, each total could as
/// well have had the other sign (Fisher's sign flips), so every way of giving signs is counted. Totals of one question each, scored
/// 0 or 1, give McNemar's exact test. Questions about the same document go into one total, since they are right or wrong together.
pub fn flips(totals: &[i64]) -> f64 {
    let sizes: Vec<usize> = totals.iter().filter(|t| **t != 0).map(|t| t.unsigned_abs() as usize).collect();
    let (all, seen) = (sizes.iter().sum::<usize>(), totals.iter().sum::<i64>().unsigned_abs() as usize);
    let mut ways = vec![0.0f64; 2 * all + 1]; // The chance of each sum, from -all to all.
    ways[all] = 1.0;
    let mut reach = 0;
    for size in sizes {
        let mut next = vec![0.0; ways.len()];
        for at in all - reach..=all + reach { let half = ways[at] / 2.0; if half > 0.0 { next[at - size] += half; next[at + size] += half } }
        (ways, reach) = (next, reach + size);
    }
    ways.iter().enumerate().filter(|(at, _)| at.abs_diff(all) >= seen).map(|(_, p)| p).sum::<f64>().min(1.0)
}

/// Planning a comparison (Miller, "Adding Error Bars to Evals", 2024, equations 9 and 10): `spread` is the variance of the difference
/// on one question. The first gives the smallest gap that `n` questions show in 4 of 5 tries, at a level of 5%. The second gives how
/// many questions show a gap.
pub fn visible(spread: f64, n: f64) -> f64 { (Z95 + Z80) * (spread / n).sqrt() }
pub fn enough(spread: f64, gap: f64) -> f64 { ((Z95 + Z80) / gap).powi(2) * spread }

/// Which test rows count as separate evidence.
pub struct Units {
    pub sizes: Vec<usize>, // Rows that follow each other and belong together, such as one batch's.
}

pub struct Estimate {
    pub mean: f64,
    pub low: f64,
    pub high: f64,
    pub p: f64, // For a mean of 0.
    flat: bool,
}

impl Units {
    pub fn alone(rows: usize) -> Units {
        Units { sizes: vec![1; rows] }
    }
    /// Rows in order of time are alike when they are close. So up to ten stretches of time count, not the rows in them (the method of
    /// batch means). Newey and West's variance claimed too much on simulated series of this length.
    pub fn in_time(rows: usize) -> Units {
        let parts = (rows / 4).clamp(2, 10);
        Units { sizes: (0..parts).map(|i| rows * (i + 1) / parts - rows * i / parts).collect() }
    }
    pub fn independent(&self) -> bool {
        self.sizes.iter().all(|s| *s == 1)
    }

    /// The mean of a value of each row, with a 95% interval and a two-sided test against 0.
    ///
    /// Alone, this is the one-sample t test. For groups, the variance is that of a ratio of group totals (linearized, with one degree of
    /// freedom for each group but one).
    pub fn mean(&self, values: &[f64]) -> Estimate {
        let n = values.len() as f64;
        let mean = values.iter().sum::<f64>() / n;
        let mut at = 0;
        let off: Vec<f64> = self.sizes.iter().map(|size| { let sum: f64 = values[at..at + size].iter().map(|v| v - mean).sum(); at += size; sum }).collect();
        let count = off.len() as f64;
        let sum: f64 = off.iter().map(|u| u * u).sum();
        if off.len() < 2 { return Estimate { mean, low: f64::NEG_INFINITY, high: f64::INFINITY, p: 1.0, flat: true } }
        let error = (count / (count - 1.0) * sum).sqrt() / n;
        if error <= 1e-12 * mean.abs().max(1e-300) {
            // All the same, so there is no spread to go by. What is left is the sign test.
            return Estimate { mean, low: mean, high: mean, p: if mean == 0.0 { 1.0 } else { 2f64.powf(1.0 - count).min(1.0) }, flat: true };
        }
        let half = within95(count - 1.0) * error;
        Estimate { mean, low: mean - half, high: mean + half, p: beyond(mean / error, count - 1.0), flat: false }
    }

    /// A share of yes-or-no results, with its 95% interval.
    pub fn share(&self, values: &[f64]) -> (f64, f64, f64) {
        let said = self.mean(values);
        let (low, high) = if self.independent() { wilson(values.iter().sum(), values.len() as f64) }
            else if said.flat { wilson(said.mean * self.sizes.len() as f64, self.sizes.len() as f64) }
            else { (said.low.max(0.0), said.high.min(1.0)) };
        (said.mean, low, high)
    }
}

/// Holm's correction: with several tests at once, the chance of even one false alarm stays below the level.
pub fn holm(p: &[f64]) -> Vec<f64> {
    let mut order: Vec<usize> = (0..p.len()).collect();
    order.sort_by(|&a, &b| p[a].total_cmp(&p[b]));
    let (mut out, mut top) = (vec![0.0; p.len()], 0.0f64);
    for (i, &at) in order.iter().enumerate() {
        top = top.max((p[at] * (p.len() - i) as f64).min(1.0));
        out[at] = top;
    }
    out
}

/// Split conformal prediction: how far off a guess may be, so that a new row from the same source falls inside in at least 90 of 100
/// cases, whatever the shape of the errors. None if there are too few rows to promise that.
pub fn conformal90(mut errors: Vec<f64>) -> Option<f64> {
    errors.sort_by(f64::total_cmp);
    let place = ((errors.len() + 1) as f64 * 0.9 - 1e-9).ceil() as usize;
    errors.get(place - 1).copied()
}

/// Temperature scaling (Guo and others, 2017): the number to divide scores by, so that the stated chances fit rows that weren't learned from.
pub fn heat(scores: &[Vec<f64>], truth: &[usize]) -> f64 {
    let loss = |cold: f64| -> f64 {
        scores.iter().zip(truth).map(|(s, &t)| {
            let top = s.iter().copied().fold(f64::MIN, f64::max);
            s.iter().map(|x| ((x - top) * cold).exp()).sum::<f64>().ln() - (s[t] - top) * cold
        }).sum()
    };
    // The loss is convex in 1/temperature, so a golden section finds its lowest point.
    let (mut a, mut b) = (0.02f64, 10.0f64);
    let golden = (5f64.sqrt() - 1.0) / 2.0;
    for _ in 0..80 {
        let (c, d) = (b - golden * (b - a), a + golden * (b - a));
        if loss(c) < loss(d) { b = d } else { a = c }
    }
    2.0 / (a + b)
}

/// Spiegelhalter's test of whether stated chances fit what happened. A small value says that they don't.
pub fn fits(sure: &[f64], right: &[f64]) -> f64 {
    let (top, bottom) = sure.iter().zip(right).fold((0.0, 0.0), |(t, b), (p, o)| (t + (o - p) * (1.0 - 2.0 * p), b + (1.0 - 2.0 * p).powi(2) * p * (1.0 - p)));
    if bottom <= 0.0 { 1.0 } else { beyond(top / bottom.sqrt(), 1e7) }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn near(a: f64, b: f64) {
        assert!((a - b).abs() <= 1e-9 * b.abs().max(1e-3), "{a} isn't {b}");
    }

    #[test]
    fn sign_flips_are_mcnemars_test_and_more() {
        for (a, b) in [(3usize, 14usize), (5, 5), (0, 8), (1, 0), (40, 21)] {
            let one: Vec<i64> = std::iter::repeat_n(1, a).chain(std::iter::repeat_n(-1, b)).chain([0; 7]).collect();
            assert!((flips(&one) - mcnemar(a, b)).abs() < 1e-12, "{a} and {b}");
        }
        // Counted by hand, over all 8 ways: 1+3+9 = 13 and -13. With one sign turned, only 9+3-1 = 11 reaches 11.
        assert_eq!((flips(&[1, 3, 9]), flips(&[-1, 3, 9]), flips(&[]), flips(&[0, 0])), (0.25, 0.5, 1.0, 1.0));
        // If there is no difference, it cries wolf at most 5 times in 100, also when questions of one document go together.
        let mut seed = 7u64;
        let mut roll = || { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; seed >> 40 };
        let (mut apart, mut together) = (0, 0);
        for _ in 0..2000 {
            let totals: Vec<i64> = (0..12).map(|_| [0, 1, -1, 3, -3][(roll() % 5) as usize] * 4).collect(); // Four questions each, all alike.
            together += usize::from(flips(&totals) < 0.05);
            apart += usize::from(flips(&totals.iter().flat_map(|t| [t / 4; 4]).collect::<Vec<_>>()) < 0.05);
        }
        assert!(together <= 100 && apart > 400, "{together} and {apart} of 2,000");
    }

    #[test]
    fn a_comparison_is_planned_as_in_the_paper() {
        // Miller's own examples in section 5: 969 questions, and gaps of 13.2% and 7.5% (rounded there).
        assert_eq!(enough(1.0 / 9.0, 0.03).round(), 969.0);
        let gap = |k: f64| visible(1.0 / 9.0 + 2.0 / (6.0 * k), 198.0);
        assert!((gap(1.0) - 0.132).abs() < 0.001 && (gap(10.0) - 0.075).abs() < 0.001, "{} {}", gap(1.0), gap(10.0));
        assert!((visible(0.2, enough(0.2, 0.1)) - 0.1).abs() < 1e-12);
    }

    #[test]
    fn the_distributions_agree_with_scipy() {
        for (share, at) in [(0.5, 0.0), (0.975, 1.959963984540054), (0.999, 3.090232306167813), (0.02, -2.053748910631823), (1e-6, -4.753424308822899)] { assert!((normal(share) - at).abs() < 5e-8, "{share}") }
        for (t, free, cdf) in [(-2.5, 3.0, 0.043_853_323_504_032_78), (-6.0, 147.0, 7.346_280_375_886_009e-9)] { near(beyond(t, free) / 2.0, cdf) }
        for (t, free, cdf) in [(0.7, 12.0, 0.751_362_923_104_646_3), (1.2, 1.0, 0.778_857_938_376_304_5)] { near(1.0 - beyond(t, free) / 2.0, cdf) }
        for (free, q) in [(1.0, 12.706_204_736_174_694), (4.0, 2.776_445_105_197_793_4), (9.0, 2.262_157_162_798_205), (147.0, 1.976_233_308_895_327)] { near(within95(free), q) }
        for (k, n, low, high) in [(0.0, 12.0, 0.0, 0.242_494_006_655_240_85), (130.0, 148.0, 0.815_944_230_439_177_4, 0.921_667_228_709_526_3), (148.0, 148.0, 0.974_700_856_732_215_5, 1.0)] {
            near(wilson(k, n).0, low);
            near(wilson(k, n).1, high);
        }
        // By exact fractions, over all tables with the same totals.
        for (t, p) in [((3, 1, 1, 3), 0.485_714_285_714_285_7), ((8, 2, 1, 5), 0.034_965_034_965_034_97), ((36, 4, 20, 21), 7.943_612_039_669_712e-5), ((0, 5, 0, 7), 1.0)] { near(fisher(t.0, t.1, t.2, t.3), p) }
        for (a, b, p) in [(3, 14, 0.012_725_830_078_125), (5, 5, 1.0), (0, 40, 1.818_989_403_545_856_5e-12), (210, 160, 0.010_755_092_334_491_208)] { near(mcnemar(a, b), p) }
    }

    #[test]
    fn a_mean_alone_is_the_t_test() {
        let x = [-0.5, -1.02, 0.05, 0.72, 1.44, 0.41, -0.25, -0.48, 1.05, 1.93, 0.57, -0.93];
        let said = Units::alone(12).mean(&x);
        near(said.p, 0.375_776_661_107_675_05);
        near(said.low, -0.344_953_924_766_149_17);
        near(said.high, 0.843_287_258_099_482_5);
        // Twice the same rows are no more evidence, once it is known that they belong together.
        let twice: Vec<f64> = x.iter().flat_map(|v| [*v, *v]).collect();
        near(Units { sizes: vec![2; 12] }.mean(&twice).p, said.p);
        assert!(Units::alone(24).mean(&twice).p < said.p);
    }

    #[test]
    fn corrections_and_ranges() {
        // Worked by hand: 0.01 x 4, 0.02 x 3, 0.03 x 2, and none below the one before it.
        assert_eq!(holm(&[0.02, 0.01, 0.5, 0.03]).iter().map(|p| (p * 1e6).round() / 1e6).collect::<Vec<_>>(), [0.06, 0.04, 0.5, 0.06]);
        assert_eq!(conformal90((1..=9).map(f64::from).collect()), Some(9.0));
        assert_eq!(conformal90((1..=8).map(f64::from).collect()), None);
        assert_eq!(conformal90((1..=99).map(f64::from).collect()), Some(90.0));
        assert_eq!(Units::alone(5).mean(&[1.0; 5]).p, 0.0625);
        // Right 3 times of 4 at a score gap of 4: the chances fit once that gap is ln 3.
        let scores = vec![vec![4.0, 0.0]; 4];
        assert!((4.0 / heat(&scores, &[0, 0, 0, 1]) - 3f64.ln()).abs() < 1e-6);
    }
}

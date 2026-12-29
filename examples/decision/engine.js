'use strict';

// Supply one observed total for each consecutive day, oldest first. Callers
// validate calendar continuity. Missing days must never silently become zero.
function forecastDemand(history) {
  if (!Array.isArray(history) || history.length < 40 || history.length > 2500) {
    throw new RangeError('Use 40 to 2,500 consecutive days of demand.');
  }
  for (const value of history) {
    if (!Number.isFinite(value) || value < 0) throw new TypeError('Each day needs a finite, nonnegative number.');
  }
  const n = history.length, a = Math.floor(3 * n / 5), b = Math.floor(4 * n / 5);
  const names = ['Previous day', 'Same day last week', 'Seven-day mean', 'Ridge regression'];

  // Nonnegative online mean avoids overflowing a sum of large observations.
  function mean(values) {
    let m = 0;
    for (let i = 0; i < values.length; i++) m += (values[i] - m) / (i + 1);
    return m;
  }

  // Fit only on [0, end). Scale both lag inputs and the target by that
  // prefix's maximum. Centering leaves the intercept unpenalized. Minimize
  // mean squared error plus 0.001 times the sum of squared slopes.
  function fit(end) {
    const scale = Math.max(...history.slice(0, end)) || 1;
    const y = history.slice(7, end).map(v => v / scale);
    const x = history.slice(6, end - 1).map(v => v / scale);
    const z = history.slice(0, end - 7).map(v => v / scale);
    const mx = mean(x), mz = mean(z), my = mean(y);
    let xx = 0.001 * y.length, zz = xx, xz = 0, xy = 0, zy = 0;
    for (let i = 0; i < y.length; i++) {
      const u = x[i] - mx, v = z[i] - mz, t = y[i] - my;
      xx += u * u; zz += v * v; xz += u * v;
      xy += u * t; zy += v * t;
    }
    const det = xx * zz - xz * xz;
    const p = (xy * zz - zy * xz) / det, q = (zy * xx - xy * xz) / det;
    return (last, weekly) => {
      // A new observation can dwarf the calibration scale. Normalize the
      // prediction as a whole, keeping its original fitted coefficients.
      const unit = Math.max(scale, last, weekly);
      const value = (my - p * mx - q * mz) * (scale / unit) + p * (last / unit) + q * (weekly / unit);
      return Math.max(0, Math.min(Number.MAX_VALUE, value * unit));
    };
  }

  function predict(i, model) {
    const last = history[i - 1], weekly = history[i - 7];
    return [last, weekly, mean(history.slice(i - 7, i)), model(last, weekly)];
  }

  // Freeze coefficients for each window. At each step only earlier
  // observations become available as lags, including earlier days in it.
  function evaluate(start, end) {
    const model = fit(start);
    const errors = names.map(() => []);
    for (let i = start; i < end; i++) {
      predict(i, model).forEach((estimate, j) => errors[j].push(history[i] - estimate));
    }
    return { errors, mae: errors.map(e => mean(e.map(Math.abs))) };
  }

  const validation = evaluate(a, b);
  const selected = validation.mae.indexOf(Math.min(...validation.mae));
  const test = evaluate(b, n);
  // The final window can veto the selection. Never optimize a second time.
  const used = test.mae[selected] < test.mae[0] ? selected : 0;
  const warning = used === 0
    ? 'No improvement demonstrated. Showing the previous day for review.'
    : 'The selected method beat the previous day on this test. Future results can differ.';
  return {
    estimate: predict(n, fit(n))[used],
    method: names[used], baseline: names[0], selected: names[selected],
    methods: names.map((name, i) => ({ name, validation: validation.mae[i], test: test.mae[i] })),
    trainRows: a, validationRows: b - a, testRows: n - b,
    errors: test.errors[used],
    warning: warning + (n - b < 20 ? ' Fewer than 20 test days. Check more history.' : '')
  };
}

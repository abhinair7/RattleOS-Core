'use strict';

// Exact thousandths keep a borderline stop from rounding down to a shorter distance.
function motionBound(scenario, values) {
  function read(name, label, max, zero = false) {
    const value = values[name];
    if (typeof value !== 'string' || !/^(?:0|[1-9][0-9]{0,3})(?:\.[0-9]{1,3})?$/.test(value) ||
        Number(value) > max || (!zero && Number(value) === 0)) {
      throw Error(label + ' requires ' + (zero ? '0' : '0.001') + ' to ' + max + ' with up to three decimal places.');
    }
    const [whole, fraction = ''] = value.split('.');
    return BigInt(whole) * 1000n + BigInt(fraction.padEnd(3, '0'));
  }
  if (!['cart', 'space'].includes(scenario)) throw Error('Choose a scenario.');
  const space = scenario === 'space';
  const v = read('speed', 'Speed in m/s', space ? 0.5 : 3, true);
  const delay = read('delay', 'Delay in seconds', 30, true);
  const clearance = read('clearance', 'Clearance in metres', 500);
  const a = space ? read('force', 'Force in newtons', 10) * 1000n : read('decel', 'Deceleration in m/s²', 5);
  const divisor = space ? read('mass', 'Mass in kilograms', 500) : 1n;
  // v is mm/s, delay is ms and a/divisor is mm/s². Round the sum up once to a whole mm.
  const denominator = 2000n * a;
  const distance = (2n * v * delay * a + 1000n * v * v * divisor + denominator - 1n) / denominator;
  return { distance, margin: clearance - distance };
}

function motionLab() {
  const result = h('div', { role: 'status', 'aria-live': 'polite', 'aria-atomic': 'true' });
  const fields = h('div', { class: 'pilot-fields' }), assumptions = h('p', { class: 'dim' });
  const select = h('select', { 'aria-label': 'Scenario', onchange: setup },
    h('option', { value: 'cart' }, 'Indoor robot cart'),
    h('option', { value: 'space' }, 'Microgravity research platform'));
  const clear = () => result.replaceChildren();
  let inputs;
  function setup() {
    clear();
    inputs = {};
    const space = select.value === 'space';
    function field(key, label, value, max, min = '0.001') {
      inputs[key] = h('input', { type: 'number', min, max, step: '0.001', value, oninput: clear });
      return h('label', {}, label, inputs[key]);
    }
    fields.replaceChildren(field('speed', 'Maximum initial speed (m/s)', space ? '0.1' : '1.5', space ? '0.5' : '3', '0'),
      field('delay', 'Maximum control delay (s)', space ? '2' : '0.5', '30', '0'),
      ...(space ? [field('force', 'Minimum braking force (N)', '0.2', '10'), field('mass', 'Maximum mass (kg)', '100', '500')]
        : [field('decel', 'Minimum deceleration (m/s²)', '1', '5')]),
      field('clearance', 'Available clearance (m)', '2.5', '500'));
    assumptions.textContent = space ?
      'An unforced coast, then constant opposing force. Deceleration equals force divided by mass. Rotation, gravity gradients and actuator faults are omitted.' :
      'A straight, level path with constant speed during the delay, then constant deceleration. Slopes, wheel slip and brake faults are omitted.';
  }
  function run() {
    clear();
    try {
      const values = Object.fromEntries(Object.entries(inputs).map(([key, input]) => [key, input.value]));
      const { distance, margin } = motionBound(select.value, values);
      const metres = mm => (Number(mm) / 1000).toFixed(3) + ' m';
      const verdict = margin > 0n ? 'Room remains in this model' : margin < 0n ? 'Clearance exceeded' : 'No margin left';
      result.replaceChildren(h('h3', {}, verdict), h('p', {}, 'Stopping distance ' + metres(distance) + ' · Margin ' + metres(margin)),
        h('p', {}, 'Clearance must exceed ' + metres(distance) + ' for a positive margin at this precision.'));
    } catch (error) { result.replaceChildren(h('p', {}, error.message)); }
  }
  setup();
  return h('details', {}, h('summary', {}, 'Simulate a robot or spacecraft stop'),
    h('p', {}, 'Fictional examples. One-dimensional worst case under the stated bounds. No equipment is connected or controlled.'),
    h('label', {}, 'Scenario', select), assumptions, fields, h('button', { type: 'button', class: 'do', onclick: run }, 'Run simulation'), result,
    h('details', {}, h('summary', {}, 'How do we know?'),
      h('p', {}, 'Stopping distance = speed × delay + speed² / (2 × deceleration), rounded up to the next millimetre. Margin = clearance minus that distance.'),
      h('p', {}, 'Verify measured limits, uncertainty, control response and required safety buffers independently. This calculation cannot certify a real stop.')));
}

function mineralYield(values) {
  const [feed, throughput, hours, energy, intensity, grade, recovery] = values;
  if (values.length !== 7 || values.some(x => !Number.isFinite(x) || x < 0 || x > 1e9) ||
      intensity <= 0 || grade > 100 || recovery > 100) throw Error('Use nonnegative measurements up to one billion, positive energy per kg and percentages up to 100.');
  const limits = [feed, throughput * hours, energy / intensity];
  const kg = Math.min(...limits);
  return { kg, recovered: kg * (grade / 100) * (recovery / 100),
    limiting: ['sample supply', 'processing time', 'energy'].filter((_, i) => limits[i] === kg).join(' and ') };
}

function mineralLab() {
  const output = h('p', { role: 'status' });
  const params = [['Sample mass (kg)', 100], ['Processing rate (kg/h)', 8], ['Operating hours', 10],
    ['Available process energy (kWh)', 30], ['Energy per kg (kWh/kg)', .5], ['Mineral grade (%)', 5], ['Recovery (%)', 80]];
  const inputs = params.map(([, value]) => h('input', { type: 'number', min: 0, step: 'any', value, oninput: run }));
  function run() {
    try {
      const r = mineralYield(inputs.map(x => x.valueAsNumber));
      output.textContent = 'Limited by ' + r.limiting + ' · ' + r.kg.toPrecision(4) + ' kg processed · ' + r.recovered.toPrecision(4) + ' kg recovered.';
    } catch (e) { output.textContent = e.message; }
  }
  run();
  return h('details', {}, h('summary', {}, 'What limits mineral recovery in space?'),
    h('p', {}, 'Fictional lab run. Compare measured sample mass, equipment throughput and usable energy for one operating window.'),
    h('div', { class: 'pilot-fields' }, params.map(([label], i) => h('label', {}, label, inputs[i]))), output,
    h('p', {}, 'Recovered mass = processed mass × grade fraction × recovery fraction. Verify assay results and power logs. This estimate omits transport, heat rejection, downtime and microgravity effects.'));
}

//! Circuit boards: from a list of what a board has to do, to a two-layer board that a factory can make.
//!
//! The circuit comes from tested building blocks, with pins and limits from the makers' datasheets, and never from a model's
//! memory. The parts are placed by simulated annealing and joined by a router that lets wires compete for room. Then `check`
//! measures the finished copper from scratch. It knows nothing of the router, so a mistake there can't hide itself.
//! `trial` builds many boards on paper, each with its parts somewhere inside their tolerances.

use crate::stats::wilson;
use serde_json::{Map, Value, json};
use std::collections::{BTreeMap, BinaryHeap, HashMap};

const STEP: f64 = 0.2; // The router's grid
const CLEAR: f64 = 0.2; // Copper to other copper. Usual factories do half of this.
const EDGE: f64 = 0.5; // What KiCad asks for by default
const VIA: f64 = 0.6;
const DRILL: f64 = 0.3;
const RELIEF: f64 = 0.3; // The gap around a ground pin that thin bridges cross, so that it can be soldered
const BRIDGE: f64 = 0.5;
const WIDE: [f64; 3] = [0.25, 0.5, VIA]; // A signal, power, and a via
const GND: usize = 0;

#[derive(Clone, Copy, PartialEq, Debug)]
enum Kind { Small, Medium, Large, Led, Diode, Coil, So8, Tssop20, Sot6, Screw(usize), Pins(usize), Hole }

struct Place { pin: usize, x: f64, y: f64, w: f64, h: f64, drill: f64 }

/// Where the pads are, seen from above with y up, and the size of the body.
fn package(k: Kind) -> (Vec<Place>, [f64; 3], &'static str) {
    let two = |x: f64, w: f64, h: f64| [-1.0, 1.0].iter().enumerate().map(|(i, s)| Place { pin: i + 1, x: s * x, y: 0.0, w, h, drill: 0.0 }).collect::<Vec<_>>();
    let sides = |n: usize, pitch: f64, x: f64, w: f64, h: f64| (0..n).map(|i| {
        let half = n / 2;
        let (row, s) = if i < half { (i, -1.0) } else { (n - 1 - i, 1.0) };
        Place { pin: i + 1, x: s * x, y: ((half - 1) as f64 / 2.0 - row as f64) * pitch, w, h, drill: 0.0 }
    }).collect::<Vec<_>>();
    let row = |n: usize, pitch: f64, size: f64, drill: f64| (0..n).map(|i| Place { pin: i + 1, x: 0.0, y: ((n - 1) as f64 / 2.0 - i as f64) * pitch, w: size, h: size, drill }).collect::<Vec<_>>();
    match k {
        Kind::Small => (two(0.8, 0.85, 0.95), [1.6, 0.8, 0.5], "0603"),
        Kind::Medium => (two(0.95, 1.0, 1.45), [2.0, 1.25, 0.9], "0805"),
        Kind::Large => (two(1.5, 1.15, 1.8), [3.2, 1.6, 1.6], "1206"),
        Kind::Led => (two(0.8, 0.85, 0.95), [1.6, 0.8, 0.6], "0603"),
        Kind::Diode => (two(2.0, 2.0, 1.8), [4.3, 2.6, 2.2], "SMA"),
        Kind::Coil => (two(2.45, 1.9, 5.4), [6.3, 6.3, 3.0], "6.3 mm coil"),
        Kind::So8 => (sides(8, 1.27, 2.475, 1.95, 0.6), [3.9, 4.9, 1.5], "SOIC-8"),
        Kind::Tssop20 => (sides(20, 0.65, 2.8625, 1.475, 0.4), [4.4, 6.5, 1.0], "TSSOP-20"),
        Kind::Sot6 => (sides(6, 0.95, 1.2, 1.2, 0.6), [1.6, 2.9, 1.1], "SOT-23-6"),
        Kind::Screw(n) => (row(n, 5.08, 2.6, 1.3), [10.0, n as f64 * 5.08, 10.0], "screw terminal, 5.08 mm"),
        Kind::Pins(n) => (row(n, 2.54, 1.7, 1.0), [2.5, n as f64 * 2.54, 8.5], "pin header, 2.54 mm"),
        Kind::Hole => (vec![], [6.0, 6.0, 0.0], "3.2 mm hole"),
    }
}

struct Part { name: String, what: String, value: String, kind: Kind, nets: Vec<Option<usize>>, near: Option<(usize, usize)>, group: &'static str, source: &'static str, x: f64, y: f64, turn: u8, edge: u8 }
struct Circuit { parts: Vec<Part>, nets: Vec<String>, count: HashMap<char, usize> }

impl Circuit {
    fn net(&mut self, name: &str) -> usize { self.nets.iter().position(|n| n == name).unwrap_or_else(|| { self.nets.push(name.into()); self.nets.len() - 1 }) }
    /// `pins` gives the net of each pin, in order. "" is a pin that stays open.
    fn add(&mut self, letter: char, kind: Kind, what: &str, value: &str, group: &'static str, pins: &[&str]) -> usize {
        let n = self.count.entry(letter).or_default();
        *n += 1;
        let name = format!("{letter}{n}");
        let nets = pins.iter().map(|p| (!p.is_empty()).then(|| self.net(p))).collect();
        self.parts.push(Part { name, what: what.into(), value: value.into(), kind, nets, near: None, group, source: "", x: 0.0, y: 0.0, turn: 0, edge: 0 });
        self.parts.len() - 1
    }
    /// A small part that belongs next to one pin of a chip.
    fn by(&mut self, at: (usize, usize), letter: char, kind: Kind, what: &str, value: &str, group: &'static str, pins: &[&str]) -> usize { let p = self.add(letter, kind, what, value, group, pins); self.parts[p].near = Some(at); p }
}

pub struct Wish { temperature: usize, loops: usize, inputs: usize, lamps: usize, bus: bool, volts: f64, ambient: f64 }

impl Wish {
    fn read(v: &Value) -> Result<Wish, String> {
        let some = |k: &str, most: u64| match &v[k] { Value::Null => Ok(0), n => n.as_u64().filter(|n| *n <= most).map(|n| n as usize).ok_or(format!("This board can have at most {most} of: {}.", match k { "temperature" => "temperature sensors", "loops" => "4 to 20 mA inputs", "inputs" => "24 V inputs", _ => "lamps" })) };
        let w = Wish { temperature: some("temperature", 4)?, loops: some("loops", 5)?, inputs: some("inputs", 6)?, lamps: some("lamps", 4)?, bus: v["bus"] == json!(true), volts: v["volts"].as_f64().unwrap_or(24.0), ambient: v["ambient"].as_f64().unwrap_or(50.0) };
        if !(12.0..=24.0).contains(&w.volts) { return Err("The supply has to be between 12 and 24 V.".into()) }
        if w.inputs > 0 && (w.volts - 24.0).abs() > 0.01 { return Err("24 V inputs need a 24 V supply here.".into()) }
        if !(-20.0..=70.0).contains(&w.ambient) { return Err("The air around it has to be between -20 and 70 °C.".into()) }
        if w.temperature + w.loops + w.inputs + w.lamps == 0 && !w.bus { return Err("Say at least one thing that the board has to do.".into()) }
        if w.loops + w.inputs + w.lamps > 10 { return Err("The microcontroller has too few pins for all of this. Split it over two boards.".into()) }
        Ok(w)
    }
}

/// Lay out the circuit: a supply, a microcontroller, and a block for each thing that was asked.
fn circuit(w: &Wish) -> Circuit {
    let mut c = Circuit { parts: vec![], nets: vec!["GND".into()], count: HashMap::new() };
    // The supply, as in TI's datasheet for the TPS54202: figure 7-1, with the values of table 7-2 for 3.3 V.
    let j = c.add('J', Kind::Screw(2), "Supply, plus and minus", &format!("{} V", w.volts), "power", &["SUPPLY", "GND"]); c.parts[j].edge = 1;
    c.add('D', Kind::Diode, "Schottky diode, against a supply that is the wrong way round", "60 V, 2 A", "power", &["VIN", "SUPPLY"]);
    let u = c.add('U', Kind::Sot6, "Step-down converter", "TPS54202", "power", &["GND", "SW", "VIN", "FB", "EN", "BOOT"]); c.parts[u].source = "https://www.ti.com/lit/ds/symlink/tps54202.pdf";
    c.by((u, 3), 'C', Kind::Large, "Capacitor", "10 µF, 50 V", "power", &["VIN", "GND"]);
    c.by((u, 3), 'C', Kind::Small, "Capacitor", "100 nF, 50 V", "power", &["VIN", "GND"]);
    c.by((u, 6), 'C', Kind::Small, "Capacitor", "100 nF, 50 V", "power", &["BOOT", "SW"]);
    let l = c.by((u, 2), 'L', Kind::Coil, "Coil", "10 µH, 2 A", "power", &["SW", "3V3"]);
    for _ in 0..2 { c.by((l, 2), 'C', Kind::Large, "Capacitor", "22 µF, 10 V", "power", &["3V3", "GND"]); }
    c.by((u, 4), 'R', Kind::Small, "Resistor, 1%", "100 kΩ", "power", &["3V3", "FB"]);
    c.by((u, 4), 'R', Kind::Small, "Resistor, 1%", "22.1 kΩ", "power", &["FB", "GND"]);
    c.by((u, 4), 'C', Kind::Small, "Capacitor", "56 pF", "power", &["3V3", "FB"]);
    c.by((u, 5), 'R', Kind::Small, "Resistor, 1%", "511 kΩ", "power", &["VIN", "EN"]);
    c.by((u, 5), 'R', Kind::Small, "Resistor, 1%", "105 kΩ", "power", &["EN", "GND"]);

    // The microcontroller. Pins as in ST's DS12991, table 12.
    let (mut adc, mut any) = (vec![(7usize, "PA0"), (11, "PA4"), (12, "PA5"), (13, "PA6"), (14, "PA7")], vec![(15usize, "PB0"), (16, "PA11"), (17, "PA12"), (2, "PB9"), (3, "PC15")]);
    let mut legs: Vec<String> = vec![String::new(); 20];
    for (pin, net) in [(4, "3V3"), (5, "GND"), (6, "NRST"), (18, "SWDIO"), (19, "SWCLK")] { legs[pin - 1] = net.into() }
    if w.temperature > 0 { legs[19] = "SCL".into(); legs[0] = "SDA".into(); }
    if w.bus { legs[7] = "DE".into(); legs[8] = "TX".into(); legs[9] = "RX".into(); }
    for i in 1..=w.loops { let (p, _) = adc.remove(0); legs[p - 1] = format!("LOOP{i}") }
    any.extend(adc);
    for i in 1..=w.inputs { let (p, _) = any.remove(0); legs[p - 1] = format!("IN{i}") }
    for i in 1..=w.lamps { let (p, _) = any.remove(0); legs[p - 1] = format!("LAMP{i}") }
    let m = c.add('U', Kind::Tssop20, "Microcontroller", "STM32G030F6P6", "brain", &legs.iter().map(String::as_str).collect::<Vec<_>>()); c.parts[m].source = "https://www.st.com/resource/en/datasheet/stm32g030f6.pdf";
    c.by((m, 4), 'C', Kind::Small, "Capacitor", "100 nF, 50 V", "brain", &["3V3", "GND"]);
    c.by((m, 4), 'C', Kind::Medium, "Capacitor", "4.7 µF, 10 V", "brain", &["3V3", "GND"]);
    c.by((m, 6), 'C', Kind::Small, "Capacitor", "100 nF, 50 V", "brain", &["NRST", "GND"]);
    let j = c.add('J', Kind::Pins(5), "Debug pins: 3.3 V, SWDIO, ground, SWCLK, reset", "1 × 5", "brain", &["3V3", "SWDIO", "GND", "SWCLK", "NRST"]); c.parts[j].edge = 3;
    if w.temperature > 0 { for n in ["SCL", "SDA"] { c.add('R', Kind::Small, "Resistor, 1%", "4.7 kΩ", "temperature", &["3V3", n]); } }
    for i in 0..w.temperature {
        let a = |b: usize| if i >> b & 1 == 1 { "3V3" } else { "GND" };
        let t = c.add('U', Kind::So8, "Temperature sensor", "LM75B", "temperature", &["SDA", "SCL", "", "GND", a(2), a(1), a(0), "3V3"]); c.parts[t].source = "https://www.nxp.com/docs/en/data-sheet/LM75B.pdf";
        c.by((t, 8), 'C', Kind::Small, "Capacitor", "100 nF, 50 V", "temperature", &["3V3", "GND"]);
    }
    if w.bus {
        let u = c.add('U', Kind::So8, "RS-485 driver", "SN65HVD72", "bus", &["RX", "DE", "DE", "TX", "GND", "BUS_A", "BUS_B", "3V3"]); c.parts[u].source = "https://www.ti.com/lit/ds/symlink/sn65hvd72.pdf";
        c.by((u, 8), 'C', Kind::Small, "Capacitor", "100 nF, 50 V", "bus", &["3V3", "GND"]);
        c.by((u, 2), 'R', Kind::Small, "Resistor, 1%", "10 kΩ", "bus", &["DE", "GND"]); // Stays off the bus until the program says so
        let j = c.add('J', Kind::Screw(3), "RS-485: A, B and ground", "3 pins", "bus", &["BUS_A", "BUS_B", "GND"]); c.parts[j].edge = 2;
        c.by((j, 1), 'R', Kind::Large, "Resistor, 1%, 0.25 W. Leave it out unless the board is at an end of the cable", "120 Ω", "bus", &["BUS_A", "BUS_B"]);
    }
    for i in 1..=w.loops {
        let (raw, pin) = (format!("CURRENT{i}"), format!("LOOP{i}"));
        let j = c.add('J', Kind::Screw(2), &format!("4 to 20 mA input {i}, and ground"), "2 pins", "loops", &[&raw, "GND"]); c.parts[j].edge = 2;
        c.by((j, 1), 'R', Kind::Large, "Resistor, 0.1%, 0.25 W", "120 Ω", "loops", &[&raw, "GND"]);
        let r = c.add('R', Kind::Small, "Resistor, 1%", "10 kΩ", "loops", &[&raw, &pin]);
        c.by((r, 2), 'C', Kind::Small, "Capacitor", "100 nF, 50 V", "loops", &[&pin, "GND"]);
    }
    for i in 1..=w.inputs {
        let (raw, pin) = (format!("SIGNAL{i}"), format!("IN{i}"));
        let j = c.add('J', Kind::Screw(2), &format!("24 V input {i}, and ground"), "2 pins", "inputs", &[&raw, "GND"]); c.parts[j].edge = 2;
        let r = c.add('R', Kind::Small, "Resistor, 1%", "10 kΩ", "inputs", &[&raw, &pin]);
        c.by((r, 2), 'R', Kind::Small, "Resistor, 1%", "1.8 kΩ", "inputs", &[&pin, "GND"]);
        c.by((r, 2), 'C', Kind::Small, "Capacitor", "100 nF, 50 V", "inputs", &[&pin, "GND"]);
    }
    for i in 1..=w.lamps {
        let (pin, mid) = (format!("LAMP{i}"), format!("GLOW{i}"));
        let r = c.add('R', Kind::Small, "Resistor, 1%", "680 Ω", "lamps", &[&pin, &mid]);
        c.by((r, 2), 'D', Kind::Led, &format!("Lamp {i}, green"), "2 mA", "lamps", &["GND", &mid]);
    }
    c
}

fn turned(x: f64, y: f64, turn: u8) -> (f64, f64) { match turn % 4 { 0 => (x, y), 1 => (-y, x), 2 => (-x, -y), _ => (y, -x) } }

struct Dice(u64);
impl Dice { fn roll(&mut self) -> f64 { self.0 ^= self.0 << 13; self.0 ^= self.0 >> 7; self.0 ^= self.0 << 17; (self.0 >> 11) as f64 / (1u64 << 53) as f64 } fn pick(&mut self, n: usize) -> usize { ((self.roll() * n as f64) as usize).min(n - 1) } }

/// The room that a part needs, as half its width and height, with space for soldering.
fn room(p: &Part) -> (f64, f64) {
    let (pads, body, _) = package(p.kind);
    let (mut x, mut y) = (body[0] / 2.0, body[1] / 2.0);
    for q in &pads { x = x.max(q.x.abs() + q.w / 2.0); y = y.max(q.y.abs() + q.h / 2.0) }
    let more = if matches!(p.kind, Kind::So8 | Kind::Tssop20 | Kind::Sot6 | Kind::Coil) { 0.55 } else { 0.3 };
    if p.turn % 2 == 0 { (x + more, y + more) } else { (y + more, x + more) }
}

/// Put the parts down: short wires, nothing on top of anything else, and each small part by the pin that it serves.
fn place(c: &mut Circuit, w: f64, h: f64, dice: &mut Dice) -> f64 {
    let n = c.parts.len();
    // Connectors go along the edges, in the order in which they were asked for.
    for edge in 1..=3u8 {
        let on: Vec<usize> = (0..n).filter(|&i| c.parts[i].edge == edge).collect();
        let long: Vec<f64> = c.parts.iter().map(|p| match p.kind { Kind::Screw(k) => k as f64 * 5.08 + 0.7, Kind::Pins(k) => k as f64 * 2.54 + 0.7, _ => 0.0 }).collect();
        let total: f64 = on.iter().map(|&i| long[i]).sum();
        let mut at = -total / 2.0;
        for i in on.iter().copied() { let half = long[i] / 2.0; let p = at + half; at += half * 2.0; let q = &mut c.parts[i]; match edge { 1 => { q.x = -w / 2.0 + 5.3; q.y = -p; q.turn = 0 } 2 => { q.x = w / 2.0 - 5.3; q.y = -p; q.turn = 2 } _ => { q.x = p; q.y = h / 2.0 - 2.4; q.turn = 1 } } }
    }
    let free: Vec<usize> = (0..n).filter(|&i| c.parts[i].edge == 0 && c.parts[i].kind != Kind::Hole).collect();
    for &i in &free { c.parts[i].x = (dice.roll() - 0.5) * (w - 24.0).max(4.0); c.parts[i].y = (dice.roll() - 0.5) * (h - 8.0).max(4.0); }
    let pads: Vec<Vec<Place>> = c.parts.iter().map(|p| package(p.kind).0).collect();
    let mut on: Vec<Vec<usize>> = vec![vec![]; c.nets.len()];
    for (i, p) in c.parts.iter().enumerate() { for q in p.nets.iter().flatten() { if !on[*q].contains(&i) { on[*q].push(i) } } }
    let spot = |p: &Part, q: &Place| { let (x, y) = turned(q.x, q.y, p.turn); (p.x + x, p.y + y) };
    let wire = |c: &Circuit, net: usize| -> f64 {
        if net == GND { return 0.0 } // The ground is a plane, so it is near everywhere.
        let (mut a, mut b, mut d, mut e) = (f64::MAX, f64::MIN, f64::MAX, f64::MIN);
        for &i in &on[net] { let p = &c.parts[i]; for q in &pads[i] { if p.nets[q.pin - 1] == Some(net) { let (x, y) = spot(p, q); a = a.min(x); b = b.max(x); d = d.min(y); e = e.max(y); } } }
        (b - a + e - d) * match c.nets[net].as_str() { "SW" | "FB" | "BOOT" => 3.0, "3V3" => 0.3, _ => 1.0 }
    };
    let own = |c: &Circuit, i: usize, hot: f64| -> f64 {
        let p = &c.parts[i];
        let (rx, ry) = room(p);
        let mut bad = (p.x.abs() + rx - w / 2.0 + 0.5).max(0.0) + (p.y.abs() + ry - h / 2.0 + 0.5).max(0.0);
        for (k, q) in c.parts.iter().enumerate() { if k != i { let (sx, sy) = room(q); let (ox, oy) = (rx + sx - (p.x - q.x).abs(), ry + sy - (p.y - q.y).abs()); if ox > 1e-9 && oy > 1e-9 { bad += ox.min(oy) + 0.3 } } }
        let mut close = 0.0;
        let mut pull = |i: usize| if let Some((k, pin)) = c.parts[i].near { let q = &pads[k][pin - 1]; let (x, y) = spot(&c.parts[k], q); let net = c.parts[k].nets[pin - 1]; let me = pads[i].iter().find(|q| c.parts[i].nets[q.pin - 1] == net).unwrap_or(&pads[i][0]); let (u, v) = spot(&c.parts[i], me); close += ((x - u).powi(2) + (y - v).powi(2)).sqrt() * 2.2; };
        pull(i);
        for k in 0..n { if c.parts[k].near.is_some_and(|x| x.0 == i) { pull(k) } }
        bad * hot + close
    };
    let rounds = 9000 * free.len();
    let mut heat = 12.0;
    let cool = (0.02f64 / heat).powf(1.0 / rounds as f64);
    for k in 0..rounds {
        let hot = 4.0 + 60.0 * k as f64 / rounds as f64;
        let i = free[dice.pick(free.len())];
        let swap = (dice.roll() < 0.12).then(|| free[dice.pick(free.len())]).filter(|&j| j != i);
        let nets: Vec<usize> = { let mut v: Vec<usize> = c.parts[i].nets.iter().chain(swap.iter().flat_map(|&j| c.parts[j].nets.iter())).flatten().copied().collect(); v.sort_unstable(); v.dedup(); v };
        let sum = |c: &Circuit| nets.iter().map(|&x| wire(c, x)).sum::<f64>() + own(c, i, hot) + swap.map_or(0.0, |j| own(c, j, hot));
        let was = (c.parts[i].x, c.parts[i].y, c.parts[i].turn);
        let before = sum(c);
        if let Some(j) = swap { let (x, y) = (c.parts[j].x, c.parts[j].y); (c.parts[j].x, c.parts[j].y) = (was.0, was.1); (c.parts[i].x, c.parts[i].y) = (x, y) }
        else if dice.roll() < 0.2 { c.parts[i].turn = dice.pick(4) as u8 }
        else { let reach = (w.max(h) * heat / 12.0).max(0.4); let snap = |v: f64| (v / 0.1).round() * 0.1; c.parts[i].x = snap((was.0 + (dice.roll() - 0.5) * reach).clamp(-w / 2.0, w / 2.0)); c.parts[i].y = snap((was.1 + (dice.roll() - 0.5) * reach).clamp(-h / 2.0, h / 2.0)); }
        let after = sum(c);
        if after > before && dice.roll() >= ((before - after) / heat).exp() {
            if let Some(j) = swap { (c.parts[j].x, c.parts[j].y) = (c.parts[i].x, c.parts[i].y) }
            (c.parts[i].x, c.parts[i].y, c.parts[i].turn) = was;
        }
        heat *= cool;
    }
    let mut over = 0.0;
    for i in 0..n { let (rx, ry) = room(&c.parts[i]); let p = &c.parts[i]; if p.edge == 0 { over += (p.x.abs() + rx - w / 2.0 + 0.3).max(0.0) + (p.y.abs() + ry - h / 2.0 + 0.3).max(0.0) } for q in &c.parts[i + 1..] { let (sx, sy) = room(q); let (ox, oy) = (rx + sx - (p.x - q.x).abs(), ry + sy - (p.y - q.y).abs()); if ox > 1e-6 && oy > 1e-6 { over += ox.min(oy) } } }
    over
}

#[derive(Clone, Copy, Debug)]
struct Pad { x: f64, y: f64, w: f64, h: f64, drill: f64, net: Option<usize>, part: usize, pin: usize }
#[derive(Clone, Copy, Debug)]
struct Track { a: [f64; 2], b: [f64; 2], wide: f64, layer: usize, net: usize }
#[derive(Clone, Copy, Debug)]
struct Hole { x: f64, y: f64, net: usize }
struct Copper { w: f64, h: f64, pads: Vec<Pad>, tracks: Vec<Track>, vias: Vec<Hole> }

fn pads(c: &Circuit) -> Vec<Pad> {
    let mut out = vec![];
    for (i, p) in c.parts.iter().enumerate() { for q in package(p.kind).0 { let (x, y) = turned(q.x, q.y, p.turn); let (w, h) = if p.turn % 2 == 0 { (q.w, q.h) } else { (q.h, q.w) }; out.push(Pad { x: p.x + x, y: p.y + y, w, h, drill: q.drill, net: p.nets[q.pin - 1], part: i, pin: q.pin }) } }
    out
}

fn to_pad(p: &Pad, x: f64, y: f64) -> f64 { ((p.x - x).abs() - p.w / 2.0).max(0.0).hypot(((p.y - y).abs() - p.h / 2.0).max(0.0)) }

/// Join the pads. Wires may cross at first, and pay more for it each round, until each has room of its own.
fn route(c: &Circuit, w: f64, h: f64) -> Result<Copper, String> {
    let pads = pads(c);
    let (nx, ny) = ((w / STEP) as usize + 1, (h / STEP) as usize + 1);
    let size = nx * ny;
    let at = |k: usize| ((k % nx) as f64 * STEP - w / 2.0, (k / nx % ny) as f64 * STEP - h / 2.0);
    let corners = corners(w, h);
    // Where the middle of a wire of each width may be: `None` nowhere, or whose pad is near.
    const FREE: u32 = u32::MAX; const SHUT: u32 = u32::MAX - 1;
    let mut owner = vec![vec![FREE; size * 2]; 3];
    for (class, map) in owner.iter_mut().enumerate() { let half = WIDE[class] / 2.0; for layer in 0..2 { for k in 0..size {
        let (x, y) = at(k);
        let cell = &mut map[layer * size + k];
        if x.abs() > w / 2.0 - EDGE - half || y.abs() > h / 2.0 - EDGE - half || corners.iter().any(|q| (q.0 - x).hypot(q.1 - y) < 3.2 + half) { *cell = SHUT; continue }
        for (i, p) in pads.iter().enumerate() {
            if layer == 1 && p.drill == 0.0 && class != 2 { continue }
            let d = to_pad(p, x, y);
            // A via needs bare board around it, also next to its own pad, or the solder runs away through it.
            if class == 2 && d < half + 0.1 { *cell = SHUT; break }
            if d < half + CLEAR { let me = p.net.map_or(SHUT, |n| n as u32); let me = if p.net.is_none() { SHUT - 1 - i as u32 } else { me }; if *cell == FREE { *cell = me } else if *cell != me { *cell = SHUT } }
        }
    } } }
    let class = |net: usize| match c.nets[net].as_str() { "SUPPLY" | "VIN" | "SW" | "3V3" => 1, _ => 0 };
    let mut nets: Vec<Vec<usize>> = vec![vec![]; c.nets.len()];
    for (i, p) in pads.iter().enumerate() { if let Some(n) = p.net { nets[n].push(i) } }
    let mut jobs: Vec<(usize, Vec<usize>)> = (1..nets.len()).filter(|&n| nets[n].len() > 1).map(|n| (n, nets[n].clone())).collect();
    jobs.sort_by(|a, b| { let long = |j: &(usize, Vec<usize>)| { let (mut a, mut b) = ([f64::MAX; 2], [f64::MIN; 2]); for &i in &j.1 { a = [a[0].min(pads[i].x), a[1].min(pads[i].y)]; b = [b[0].max(pads[i].x), b[1].max(pads[i].y)] } b[0] - a[0] + b[1] - a[1] }; long(a).total_cmp(&long(b)) });
    // Each ground pad on top goes straight down to the plane below.
    jobs.extend(nets[GND].iter().filter(|&&i| pads[i].drill == 0.0).map(|&i| (GND, vec![i])));
    let stamp: Vec<Vec<Vec<isize>>> = (0..3).map(|mine| (0..3).map(|other| { let r = WIDE[mine] / 2.0 + WIDE[other] / 2.0 + CLEAR - 1e-6; let s = (r / STEP) as isize; (-s..=s).flat_map(|y| (-s..=s).map(move |x| (x, y))).filter(|(x, y)| (*x as f64).hypot(*y as f64) * STEP < r).map(|(x, y)| y * nx as isize + x).collect() }).collect()).collect();
    let mut used = vec![vec![0u16; size * 2]; 3]; // How many other wires are too near for a wire of each width
    let mut past = vec![0f32; size * 2];
    let mut marks: Vec<Vec<Vec<usize>>> = vec![vec![vec![]; 3]; jobs.len()];
    let mut paths: Vec<Vec<(usize, usize, bool)>> = vec![vec![]; jobs.len()]; // from, to, and whether it goes through the board
    let mut price = 0.6f32;
    let (mut best, mut seen, mut stamp_no) = (vec![0f32; size * 2], vec![0u32; size * 2], 0u32);
    let mut from = vec![0u32; size * 2];
    let mut dirty: Vec<bool> = vec![true; jobs.len()];
    for round in 0..90 {
        for (j, (net, ends)) in jobs.iter().enumerate() {
            if !dirty[j] { continue }
            for m in 0..3 { for &k in &marks[j][m] { used[m][k] -= 1 } marks[j][m].clear() }
            paths[j].clear();
            let me = if *net == GND { 0 } else { class(*net) };
            let may = |m: usize, k: usize| owner[m][k] == FREE || owner[m][k] == *net as u32;
            // A power wire gets thinner where it has to reach between the pins of a chip.
            let fit = |k: usize| if me == 1 && !may(1, k) { 0 } else { me };
            let inside = |i: usize| -> Vec<usize> { let p = &pads[i]; let mut v = vec![]; let (a, b) = (((p.x - p.w / 2.0 + w / 2.0) / STEP).ceil() as usize, ((p.x + p.w / 2.0 + w / 2.0) / STEP) as usize); let (d, e) = (((p.y - p.h / 2.0 + h / 2.0) / STEP).ceil() as usize, ((p.y + p.h / 2.0 + h / 2.0) / STEP) as usize); for y in d..=e.min(ny - 1) { for x in a..=b.min(nx - 1) { let k = y * nx + x; for layer in 0..if p.drill > 0.0 { 2 } else { 1 } { if may(0, layer * size + k) { v.push(layer * size + k) } } } } v };
            let mut tree: Vec<usize> = inside(ends[0]);
            let mut left: Vec<usize> = ends[1..].to_vec();
            if tree.is_empty() { return Err(format!("{} pin {} can't be reached.", c.parts[pads[ends[0]].part].name, pads[ends[0]].pin)) }
            loop {
                if left.is_empty() && *net != GND { break }
                stamp_no += 1;
                let goal: HashMap<usize, usize> = left.iter().flat_map(|&i| inside(i).into_iter().map(move |k| (k, i))).collect();
                let mut heap: BinaryHeap<(std::cmp::Reverse<u32>, usize)> = BinaryHeap::new();
                let boxes: Vec<&Pad> = left.iter().map(|&i| &pads[i]).collect();
                let guess = |k: usize| -> f32 { if *net == GND { return 0.0 } let (x, y) = at(k % size); boxes.iter().map(|p| ((p.x - x).abs() - p.w / 2.0).max(0.0) + ((p.y - y).abs() - p.h / 2.0).max(0.0)).fold(f64::MAX, f64::min) as f32 / STEP as f32 * 0.7 };
                for &k in &tree { best[k] = 0.0; seen[k] = stamp_no; from[k] = u32::MAX; heap.push((std::cmp::Reverse((guess(k) * 64.0) as u32), k)); }
                let mut end = None;
                while let Some((std::cmp::Reverse(f), k)) = heap.pop() {
                    if f as f32 > (best[k] + guess(k)) * 64.0 + 64.0 { continue }
                    let (layer, flat) = (k / size, k % size);
                    if *net == GND { if may(2, flat) && may(2, size + flat) && used[2][flat] == 0 && used[2][size + flat] == 0 && !tree.contains(&k) { end = Some((k, 0)); break } } else if let Some(&i) = goal.get(&k) { end = Some((k, i)); break }
                    let (x, y) = (flat % nx, flat / nx);
                    let mut step = |to: usize, cost: f32, m: usize| {
                        if !may(m, to) || (m == 2 && !may(2, (to + size) % (2 * size))) { return }
                        let over = f32::from(used[m][to]) + if m == 2 { f32::from(used[2][(to + size) % (2 * size)]) } else { 0.0 };
                        let g = best[k] + cost * (1.0 + past[to]) + over * price * 6.0 + if to >= size { cost * 0.9 } else { 0.0 };
                        if seen[to] != stamp_no || g < best[to] - 1e-5 { seen[to] = stamp_no; best[to] = g; from[to] = k as u32; heap.push((std::cmp::Reverse(((g + guess(to)) * 64.0) as u32), to)); }
                    };
                    for (dx, dy) in [(1isize, 0isize), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)] {
                        let (u, v) = (x as isize + dx, y as isize + dy);
                        if u < 0 || v < 0 || u >= nx as isize || v >= ny as isize { continue }
                        let to = layer * size + v as usize * nx + u as usize;
                        step(to, (if dx != 0 && dy != 0 { 1.414 } else { 1.0 }) * if fit(to) == me { 1.0 } else { 2.5 }, fit(to));
                    }
                    if *net != GND { step((k + size) % (2 * size), 9.0, 2); }
                }
                let Some((stop, i)) = end else { return Err(format!("There is no room for the wire {}.", c.nets[*net])) };
                let mut k = stop;
                if *net == GND { paths[j].push((k, k + size, true)); }
                while from[k] != u32::MAX { let p = from[k] as usize; paths[j].push((p, k, p % size == k % size)); tree.push(k); k = p; }
                if *net == GND { break }
                tree.extend(inside(i)); left.retain(|&x| x != i);
            }
            let mut mine: Vec<std::collections::HashSet<usize>> = vec![Default::default(); 3];
            for &(a, b, down) in &paths[j] { for m in 0..3 { for (k, other) in if down { vec![(a, 2), (b, 2)] } else { vec![(a, fit(a)), (b, fit(b))] } { for d in &stamp[m][other] { let q = (k % size) as isize + d; if q >= 0 && q < size as isize && ((q as usize % nx) as isize - (k % size % nx) as isize).abs() < 12 { mine[m].insert(k / size * size + q as usize); } } } } }
            for m in 0..3 { for &k in &mine[m] { used[m][k] += 1 } marks[j][m] = mine[m].iter().copied().collect(); }
        }
        let mut clash = false;
        for (j, (net, _)) in jobs.iter().enumerate() {
            let me = if *net == GND { 0 } else { class(*net) };
            let fit = |k: usize| if me == 1 && owner[1][k] != FREE && owner[1][k] != *net as u32 { 0 } else { me };
            dirty[j] = false;
            // Its own marks count once. Two pieces of the same net may touch.
            for &(a, b, down) in &paths[j] { for (k, m) in if down { [(a, 2), (b, 2)] } else { [(a, fit(a)), (b, fit(b))] } { let same = marks.iter().enumerate().filter(|(i, _)| *i == j || jobs[*i].0 == *net).filter(|(_, x)| x[m].contains(&k)).count(); if usize::from(used[m][k]) > same { dirty[j] = true; past[k] += 0.35 } } }
            clash |= dirty[j];
        }
        if !clash {
            let mut out = Copper { w, h, pads, tracks: vec![], vias: vec![] };
            for (j, (net, _)) in jobs.iter().enumerate() {
                let me = if *net == GND { 0 } else { class(*net) };
                let fit = |k: usize| if me == 1 && owner[1][k] != FREE && owner[1][k] != *net as u32 { 0 } else { me };
                for &(a, b, down) in &paths[j] {
                    let ((x, y), (u, v)) = (at(a % size), at(b % size));
                    if down { if !out.vias.iter().any(|q| q.net == *net && (q.x - x).hypot(q.y - y) < 1e-6) { out.vias.push(Hole { x, y, net: *net }) } continue }
                    out.tracks.push(Track { a: [x, y], b: [u, v], wide: WIDE[fit(a).min(fit(b))], layer: a / size, net: *net });
                }
            }
            out.tracks = straight(out.tracks);
            return Ok(out);
        }
        price = (price * 1.35).min(400.0);
        if round > 60 { dirty.fill(true) }
    }
    Err("The wires don't all fit.".into())
}

/// Many short steps in one direction become one line.
fn straight(mut t: Vec<Track>) -> Vec<Track> {
    let key = |p: [f64; 2]| ((p[0] * 1000.0).round() as i64, (p[1] * 1000.0).round() as i64);
    loop {
        let mut ends: BTreeMap<(usize, usize, (i64, i64)), Vec<usize>> = BTreeMap::new();
        for (i, s) in t.iter().enumerate() { for p in [s.a, s.b] { ends.entry((s.net, s.layer, key(p))).or_default().push(i) } }
        let mut gone = vec![false; t.len()];
        let mut any = false;
        for ((_, _, p), on) in &ends {
            let [i, j] = on[..] else { continue };
            if i == j || gone[i] || gone[j] { continue }
            let far = |s: &Track| if key(s.a) == *p { s.b } else { s.a };
            let (a, b, mid) = (far(&t[i]), far(&t[j]), [p.0 as f64 / 1000.0, p.1 as f64 / 1000.0]);
            if (t[i].wide - t[j].wide).abs() > 1e-9 { continue }
            let (u, v) = ([mid[0] - a[0], mid[1] - a[1]], [b[0] - mid[0], b[1] - mid[1]]);
            if (u[0] * v[1] - u[1] * v[0]).abs() < 1e-6 && u[0] * v[0] + u[1] * v[1] > 0.0 { t[i].a = a; t[i].b = b; gone[j] = true; any = true; }
        }
        let mut k = 0;
        t.retain(|_| { k += 1; !gone[k - 1] });
        if !any { return t }
    }
}

fn corners(w: f64, h: f64) -> [(f64, f64); 4] { [(-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0), (1.0, 1.0)].map(|(a, b)| (a * (w / 2.0 - 3.6), b * (h / 2.0 - 3.6))) }

/// Copper as a checker sees it: a line with round ends, or a rectangle.
#[derive(Clone, Copy)]
enum Shape { Line([f64; 2], [f64; 2], f64), Box(f64, f64, f64, f64) }
fn dot_line(p: [f64; 2], a: [f64; 2], b: [f64; 2]) -> f64 { let d = [b[0] - a[0], b[1] - a[1]]; let l = d[0] * d[0] + d[1] * d[1]; let k = if l > 0.0 { (((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / l).clamp(0.0, 1.0) } else { 0.0 }; (p[0] - a[0] - d[0] * k).hypot(p[1] - a[1] - d[1] * k) }
fn cross(a: [f64; 2], b: [f64; 2], c: [f64; 2], d: [f64; 2]) -> bool { let s = |p: [f64; 2], q: [f64; 2], r: [f64; 2]| (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]); s(a, b, c) * s(a, b, d) < 0.0 && s(c, d, a) * s(c, d, b) < 0.0 }
fn line_line(a: [f64; 2], b: [f64; 2], c: [f64; 2], d: [f64; 2]) -> f64 { if cross(a, b, c, d) { 0.0 } else { dot_line(a, c, d).min(dot_line(b, c, d)).min(dot_line(c, a, b)).min(dot_line(d, a, b)) } }
/// The bare board between two pieces of copper. Zero or less means that they touch.
fn gap(p: Shape, q: Shape) -> f64 {
    let sides = |x: f64, y: f64, w: f64, h: f64| { let c = [[x - w / 2.0, y - h / 2.0], [x + w / 2.0, y - h / 2.0], [x + w / 2.0, y + h / 2.0], [x - w / 2.0, y + h / 2.0]]; [(c[0], c[1]), (c[1], c[2]), (c[2], c[3]), (c[3], c[0])] };
    match (p, q) {
        (Shape::Line(a, b, w), Shape::Line(c, d, v)) => line_line(a, b, c, d) - (w + v) / 2.0,
        (Shape::Box(..), Shape::Line(..)) => gap(q, p),
        (Shape::Line(a, b, w), Shape::Box(x, y, u, v)) => { let inside = |p: [f64; 2]| (p[0] - x).abs() <= u / 2.0 && (p[1] - y).abs() <= v / 2.0; (if inside(a) || inside(b) { 0.0 } else { sides(x, y, u, v).iter().map(|(c, d)| line_line(a, b, *c, *d)).fold(f64::MAX, f64::min) }) - w / 2.0 }
        (Shape::Box(x, y, w, h), Shape::Box(u, v, a, b)) => { let (dx, dy) = ((x - u).abs() - (w + a) / 2.0, (y - v).abs() - (h + b) / 2.0); if dx < 0.0 && dy < 0.0 { dx.max(dy) } else { dx.max(0.0).hypot(dy.max(0.0)) } }
    }
}

struct Report { wrong: Vec<String>, nearest: f64, joined: usize, pieces: usize, compared: usize, plane: f64, edge: f64 }

/// Measure the finished board from nothing but its copper.
fn check(c: &Circuit, k: &Copper) -> Report {
    let mut wrong = vec![];
    // (shape, net, on top, below, name)
    let mut all: Vec<(Shape, Option<usize>, [bool; 2], String)> = vec![];
    for p in &k.pads { all.push((Shape::Box(p.x, p.y, p.w, p.h), p.net, [true, p.drill > 0.0], format!("{} pin {}", c.parts[p.part].name, p.pin))) }
    let pads = all.len();
    for t in &k.tracks { all.push((Shape::Line(t.a, t.b, t.wide), Some(t.net), [t.layer == 0, t.layer == 1], format!("the wire {}", c.nets[t.net]))) }
    for v in &k.vias { all.push((Shape::Line([v.x, v.y], [v.x, v.y], VIA), Some(v.net), [true, true], format!("a via of {}", c.nets[v.net]))) }
    let mut root: Vec<usize> = (0..all.len()).collect();
    fn top(r: &mut [usize], mut i: usize) -> usize { while r[i] != i { r[i] = r[r[i]]; i = r[i] } i }
    let (mut nearest, mut compared) = (f64::MAX, 0);
    for i in 0..all.len() { for j in i + 1..all.len() {
        if !(0..2).any(|l| all[i].2[l] && all[j].2[l]) { continue }
        compared += 1;
        let d = gap(all[i].0, all[j].0);
        if all[i].1.is_some() && all[i].1 == all[j].1 { if d <= 1e-9 { let (a, b) = (top(&mut root, i), top(&mut root, j)); root[a] = b } }
        else { nearest = nearest.min(d); if d < CLEAR - 1e-6 && !(i < pads && j < pads && k.pads[i].part == k.pads[j].part) { wrong.push(format!("{} is only {d:.3} mm from {}.", all[i].3, all[j].3)) } }
    } }
    // The plane below: every square that is far enough from other copper. Pieces that hang together only by a hair don't count.
    let fine = 0.1;
    let (nx, ny) = ((k.w / fine) as usize, (k.h / fine) as usize);
    let below: Vec<Shape> = all.iter().filter(|a| a.2[1] && a.1 != Some(GND)).map(|a| a.0).collect();
    let mut open = vec![true; nx * ny];
    let holes = corners(k.w, k.h);
    let at = |i: usize| ((i % nx) as f64 * fine - k.w / 2.0 + fine / 2.0, (i / nx) as f64 * fine - k.h / 2.0 + fine / 2.0);
    let need = CLEAR + 0.1; // Half of the thinnest bridge that counts, 0.2 mm, on top of the gap
    for s in &below { let (a, b) = match s { Shape::Line(a, b, w) => ([a[0].min(b[0]) - w, a[1].min(b[1]) - w], [a[0].max(b[0]) + w, a[1].max(b[1]) + w]), Shape::Box(x, y, w, h) => ([x - w, y - h], [x + w, y + h]) }; let cell = |v: f64, half: f64, n: usize| (((v + half) / fine).max(0.0) as usize).min(n - 1); for y in cell(a[1] - 0.5, k.h / 2.0, ny)..=cell(b[1] + 0.5, k.h / 2.0, ny) { for x in cell(a[0] - 0.5, k.w / 2.0, nx)..=cell(b[0] + 0.5, k.w / 2.0, nx) { let i = y * nx + x; let (u, v) = at(i); if open[i] && gap(*s, Shape::Line([u, v], [u, v], 0.0)) < need { open[i] = false } } } }
    for (i, o) in open.iter_mut().enumerate() { let (x, y) = at(i); if x.abs() > k.w / 2.0 - EDGE || y.abs() > k.h / 2.0 - EDGE || holes.iter().any(|q| (q.0 - x).hypot(q.1 - y) < 3.2) { *o = false } }
    let mut part = vec![0u32; nx * ny];
    let mut parts = 0;
    for s in 0..nx * ny { if open[s] && part[s] == 0 { parts += 1; let mut todo = vec![s]; part[s] = parts; while let Some(i) = todo.pop() { let (x, y) = (i % nx, i / nx); for (ok, j) in [(x > 0, i.wrapping_sub(1)), (x + 1 < nx, i + 1), (y > 0, i.wrapping_sub(nx)), (y + 1 < ny, i + nx)] { if ok && open[j] && part[j] == 0 { part[j] = parts; todo.push(j) } } } } }
    let mut on: HashMap<u32, usize> = HashMap::new();
    for i in 0..all.len() { if all[i].1 == Some(GND) && all[i].2[1] {
        let (x, y, r) = match all[i].0 { Shape::Box(x, y, w, _) => (x, y, w / 2.0), Shape::Line(a, _, w) => (a[0], a[1], w / 2.0) };
        let reach = ((r + 0.15) / fine) as isize;
        let (cx, cy) = (((x + k.w / 2.0) / fine) as isize, ((y + k.h / 2.0) / fine) as isize);
        for dy in -reach..=reach { for dx in -reach..=reach { let (u, v) = (cx + dx, cy + dy); if u >= 0 && v >= 0 && (u as usize) < nx && (v as usize) < ny { let q = part[v as usize * nx + u as usize]; if q > 0 { if let Some(&o) = on.get(&q) { let (a, b) = (top(&mut root, i), top(&mut root, o)); root[a] = b } else { on.insert(q, i); } } } } }
    } }
    let mut joined = 0;
    for net in 0..c.nets.len() {
        let mine: Vec<usize> = (0..pads).filter(|&i| k.pads[i].net == Some(net)).collect();
        let first = mine.first().map(|&i| top(&mut root, i));
        for &i in mine.iter().skip(1) { if Some(top(&mut root, i)) == first { joined += 1 } else { wrong.push(format!("{} isn't joined to {}.", all[i].3, c.nets[net])) } }
    }
    let mut edge = f64::MAX;
    for a in &all { let (x, y) = match a.0 { Shape::Line(a, b, w) => (a[0].abs().max(b[0].abs()) + w / 2.0, a[1].abs().max(b[1].abs()) + w / 2.0), Shape::Box(x, y, w, h) => (x.abs() + w / 2.0, y.abs() + h / 2.0) }; edge = edge.min(k.w / 2.0 - x).min(k.h / 2.0 - y) }
    if edge < 0.3 - 1e-6 { wrong.push(format!("Copper is only {edge:.2} mm from the edge.")) }
    let drills: Vec<(f64, f64, f64)> = k.pads.iter().filter(|p| p.drill > 0.0).map(|p| (p.x, p.y, p.drill)).chain(k.vias.iter().map(|v| (v.x, v.y, DRILL))).collect();
    for (i, a) in drills.iter().enumerate() { for b in &drills[i + 1..] { let d = (a.0 - b.0).hypot(a.1 - b.1) - (a.2 + b.2) / 2.0; if d < 0.25 { wrong.push(format!("Two holes are only {d:.2} mm apart.")) } } }
    for i in 0..c.parts.len() { for j in i + 1..c.parts.len() { let (p, q) = (&c.parts[i], &c.parts[j]); let size = |p: &Part| { let b = package(p.kind).1; if p.turn % 2 == 0 { (b[0], b[1]) } else { (b[1], b[0]) } }; let (a, b) = (size(p), size(q)); if (p.x - q.x).abs() < (a.0 + b.0) / 2.0 - 1e-6 && (p.y - q.y).abs() < (a.1 + b.1) / 2.0 - 1e-6 { wrong.push(format!("{} and {} are on top of each other.", p.name, q.name)) } } }
    Report { wrong, nearest, joined, pieces: all.len(), compared, plane: open.iter().filter(|o| **o).count() as f64 / open.len() as f64, edge }
}

/// Build many boards on paper. Limits and spreads are the datasheets' own; what isn't in one is marked as assumed in the answer.
fn trial(w: &Wish, boards: usize, dice: &mut Dice) -> Value {
    let mut worst: BTreeMap<&str, (f64, f64, f64, f64, usize, &str)> = BTreeMap::new(); // lowest, highest, allowed from, allowed to, outside
    let mut good = 0;
    let (mut used, mut heat) = (0.0, 0.0);
    for _ in 0..boards {
        let mut near = |v: f64, part: f64| v * (1.0 + (dice.roll() * 2.0 - 1.0) * part);
        let volts = near(w.volts, 0.15); // IEC 61131-2 allows 24 V to be 15% lower and 20% higher; the diode's drop is taken off below
        let air = w.ambient;
        let (r2, r3) = (near(100.0, 0.01), near(22.1, 0.01));
        let v = near(0.596, 0.015 / 0.596) * (1.0 + r2 / r3);
        let vin = volts - near(0.45, 0.2);
        let bus = if w.bus { near(2.2, 0.3) / 54.0 + 0.00095 } else { 0.0 };
        let lamp = (v - near(2.0, 0.1)) / near(680.0, 0.01);
        let load = near(0.0083, 0.1) + bus + w.temperature as f64 * 0.001 + if w.temperature > 0 { 2.0 * v / 4700.0 } else { 0.0 } + w.lamps as f64 * lamp;
        let (coil, far) = (near(10e-6, 0.2), near(500e3, 0.2));
        let ripple = v * (vin - v) / (vin * coil * far);
        let wave = ripple / (8.0 * far * near(44e-6, 0.2) * 0.7); // Ceramic capacitors lose some of their value under voltage.
        let duty = v / vin;
        let square = load * load + ripple * ripple / 12.0;
        let lost = square * (duty * 0.148 + (1.0 - duty) * 0.078) * 1.4 + vin * 45e-6 + vin * (load + ripple / 2.0) * 20e-9 * far;
        let hot = air + lost * 118.6;
        let (peak, brain) = (load + ripple / 2.0, air + v * 0.0083 * 88.0);
        let mut ok = true;
        let mut see = |name: &'static str, x: f64, a: f64, b: f64, unit: &'static str| { let e = worst.entry(name).or_insert((f64::MAX, f64::MIN, a, b, 0, unit)); e.0 = e.0.min(x); e.1 = e.1.max(x); if x < a || x > b { e.4 += 1; ok = false } };
        see("The 3.3 V supply", v, if w.bus { 3.0 } else if w.temperature > 0 { 2.8 } else { 2.0 }, 3.6, "V");
        see("Supply at the converter", vin, 8.0, 28.0, "V");
        see("Ripple on 3.3 V", wave * 1000.0, 0.0, 50.0, "mV");
        see("Current in the coil", peak, 0.0, 2.0, "A");
        see("Heat of the converter", hot, -40.0, 125.0, "°C");
        see("Heat of the microcontroller", brain, -40.0, 85.0, "°C");
        if w.lamps > 0 { see("Current of a lamp", lamp * 1000.0, 1.0, 10.0, "mA") }
        if w.loops > 0 { let r = near(120.0, 0.001); see("A 4 to 20 mA input at 22 mA, as part of what can be measured", 0.022 * r / v, 0.0, 1.0, "") }
        if w.inputs > 0 { let (a, b) = (near(10.0, 0.01), near(1.8, 0.01)); let k = b / (a + b); see("A 24 V input that is on, at the lowest 20.4 V, as part of 3.3 V", 20.4 * k / v, 0.7, 9.0, ""); see("A 24 V input that is off, at up to 5 V, as part of 3.3 V", 5.0 * k / v, 0.0, 0.3, ""); see("The highest a 24 V input puts on a pin", 28.8 * k, 0.0, 5.5, "V") }
        if ok { good += 1 }
        used += (load * v + lost) / boards as f64; heat += hot / boards as f64;
    }
    let (low, high) = wilson(good as f64, boards as f64);
    json!({"boards": boards, "good": good, "low": low, "high": high, "watts": used, "heat": heat, "ambient": w.ambient,
        "limits": worst.iter().map(|(k, v)| json!({"what": k, "low": v.0, "high": v.1, "from": v.2, "to": v.3, "outside": v.4, "unit": v.5})).collect::<Vec<_>>(),
        "assumed": ["the diode's drop of 0.45 V", "a lamp's 2.0 V", "10 ns for each switching edge", "a bus with 54 Ω on it"]})
}

/// Up to four bridges from a ground pin to the plane: only those that end on the plane and stay clear of everything else.
fn bridges(k: &Copper, q: &Pad) -> Vec<([f64; 2], [f64; 2])> {
    let r = q.w / 2.0 + RELIEF + 0.1;
    [(1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)].iter().map(|(x, y)| ([q.x, q.y], [q.x + x * r, q.y + y * r])).filter(|(a, b)| {
        let me = Shape::Line(*a, *b, BRIDGE);
        b[0].abs() + BRIDGE / 2.0 < k.w / 2.0 - EDGE && b[1].abs() + BRIDGE / 2.0 < k.h / 2.0 - EDGE
            && k.pads.iter().filter(|p| p.drill > 0.0 && p.net != q.net).all(|p| gap(me, Shape::Box(p.x, p.y, p.w, p.h)) >= CLEAR + 0.1)
            && k.tracks.iter().filter(|t| t.layer == 1 && Some(t.net) != q.net).all(|t| gap(me, Shape::Line(t.a, t.b, t.wide)) >= CLEAR + 0.1)
            && k.vias.iter().filter(|v| Some(v.net) != q.net).all(|v| gap(me, Shape::Line([v.x, v.y], [v.x, v.y], VIA)) >= CLEAR + 0.1)
    }).collect()
}

/// Read the finished factory files back, as a factory would, and see which pins hang together. This knows nothing but the files:
/// it paints both copper layers from the Gerber text, drills the holes, and follows the copper.
fn read_back(c: &Circuit, k: &Copper, files: &Map<String, Value>) -> Vec<String> {
    const FINE: f64 = 0.05;
    let (nx, ny) = ((k.w / FINE).round() as usize, (k.h / FINE).round() as usize);
    let paint = |text: &str| -> Option<Vec<bool>> {
        let (mut on, mut dark, mut region) = (vec![false; nx * ny], true, false);
        let mut tools: HashMap<usize, Vec<f64>> = HashMap::new(); // One number is round, two are a rectangle.
        let (mut tool, mut at, mut edge) = (vec![], [0.0f64; 2], Vec::<[f64; 2]>::new());
        let mut fill = |lo: [f64; 2], hi: [f64; 2], dark: bool, inside: &dyn Fn(f64, f64) -> bool| {
            let cell = |v: f64, half: f64, n: usize| (((v + half) / FINE).max(0.0) as usize).min(n - 1);
            for y in cell(lo[1], k.h / 2.0, ny)..=cell(hi[1], k.h / 2.0, ny) { for x in cell(lo[0], k.w / 2.0, nx)..=cell(hi[0], k.w / 2.0, nx) { if inside((x as f64 + 0.5) * FINE - k.w / 2.0, (y as f64 + 0.5) * FINE - k.h / 2.0) { on[y * nx + x] = dark } } }
        };
        for line in text.lines() {
            let line = line.trim().trim_matches('%').trim_end_matches('*');
            if let Some(d) = line.strip_prefix("ADD") { let split = d.find(|c: char| !c.is_ascii_digit())?; tools.insert(d[..split].parse().ok()?, d[split + 2..].split('X').map(|v| v.parse().ok()).collect::<Option<_>>()?); }
            else if line == "LPD" || line == "LPC" { dark = line == "LPD" }
            else if line == "G36" { region = true; edge.clear() }
            else if line == "G37" { region = false; let (mut lo, mut hi) = ([f64::MAX; 2], [f64::MIN; 2]); for p in &edge { for i in 0..2 { lo[i] = lo[i].min(p[i]); hi[i] = hi[i].max(p[i]) } } let e = edge.clone(); fill(lo, hi, dark, &|x, y| { let mut odd = false; for i in 0..e.len() { let (a, b) = (e[i], e[(i + 1) % e.len()]); if (a[1] > y) != (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0] { odd = !odd } } odd }) }
            else if let Some(d) = line.strip_prefix('D') { tool = tools.get(&d.parse().ok()?)?.clone() }
            else if let Some(rest) = line.strip_prefix('X') {
                let (x, rest) = rest.split_once('Y')?; let (y, how) = rest.split_once('D')?;
                let to = [x.parse::<f64>().ok()? / 1e6, y.parse::<f64>().ok()? / 1e6];
                if region { edge.push(to) }
                else if how == "01" { let r = *tool.first()? / 2.0; let from = at; fill([from[0].min(to[0]) - r, from[1].min(to[1]) - r], [from[0].max(to[0]) + r, from[1].max(to[1]) + r], dark, &|x, y| dot_line([x, y], from, to) <= r) }
                else if how == "03" { let (w, h) = (tool.first()? / 2.0, tool.last()? / 2.0); let round = tool.len() == 1; fill([to[0] - w, to[1] - h], [to[0] + w, to[1] + h], dark, &|x, y| if round { (x - to[0]).hypot(y - to[1]) <= w } else { (x - to[0]).abs() <= w && (y - to[1]).abs() <= h }) }
                at = to;
            }
        }
        Some(on)
    };
    let text = |name: &str| files.get(name).and_then(Value::as_str).unwrap_or("");
    let (Some(top), Some(low)) = (paint(text("top.gtl")), paint(text("bottom.gbl"))) else { return vec!["The factory files can't be read back.".into()] };
    let on = [top, low].concat();
    let cell = |x: f64, y: f64| ((((y + k.h / 2.0) / FINE) as usize).min(ny - 1)) * nx + (((x + k.w / 2.0) / FINE) as usize).min(nx - 1);
    let mut through = std::collections::HashSet::new();
    for line in text("holes.drl").lines() { if let Some((x, y)) = line.strip_prefix('X').and_then(|l| l.split_once('Y')) { if let (Ok(x), Ok(y)) = (x.parse(), y.parse()) { through.insert(cell(x, y)); } } }
    let size = nx * ny;
    let mut piece = vec![0u32; size * 2];
    let mut count = 0;
    for s in 0..size * 2 { if on[s] && piece[s] == 0 { count += 1; piece[s] = count; let mut todo = vec![s]; while let Some(i) = todo.pop() {
        let (x, y, other) = (i % size % nx, i % size / nx, (i + size) % (size * 2));
        for (ok, j) in [(x > 0, i.wrapping_sub(1)), (x + 1 < nx, i + 1), (y > 0, i.wrapping_sub(nx)), (y + 1 < ny, i + nx), (through.contains(&(i % size)), other)] { if ok && on[j] && piece[j] == 0 { piece[j] = count; todo.push(j) } }
    } } }
    let (mut wrong, mut of_net, mut of_piece) = (vec![], HashMap::new(), HashMap::new());
    for (i, p) in k.pads.iter().enumerate() {
        // Beside the hole, where there is copper.
        let here = piece[cell(p.x + if p.drill > 0.0 { p.w / 2.0 - 0.1 } else { 0.0 }, p.y)];
        let name = format!("{} pin {}", c.parts[p.part].name, p.pin);
        if here == 0 { wrong.push(format!("In the factory files, {name} has no copper.")); continue }
        let net = p.net.map_or(c.nets.len() + i, |n| n);
        if *of_net.entry(net).or_insert(here) != here { wrong.push(format!("In the factory files, {name} isn't joined to {}.", c.nets.get(net).map_or("its wire", |n| n))) }
        if *of_piece.entry(here).or_insert(net) != net { wrong.push(format!("In the factory files, {name} touches another wire.")) }
    }
    wrong
}

fn files(c: &Circuit, k: &Copper) -> Map<String, Value> {
    let mut out = Map::new();
    let n = |v: f64| format!("{}", (v * 1e6).round() as i64);
    let head = |what: &str, polarity: &str| format!("%TF.GenerationSoftware,RattleOS,Boards,1*%\n%TF.FileFunction,{what}*%\n%TF.FilePolarity,{polarity}*%\n%FSLAX46Y46*%\n%MOMM*%\nG01*\nG75*\n%LPD*%\n");
    struct Pen { defs: BTreeMap<String, usize>, body: String, on: usize }
    impl Pen { fn take(&mut self, shape: String) { let next = 10 + self.defs.len(); let d = *self.defs.entry(shape).or_insert(next); if d != self.on { self.body += &format!("D{d}*\n"); self.on = d } } fn done(self) -> String { let mut v: Vec<_> = self.defs.into_iter().collect(); v.sort_by_key(|x| x.1); v.iter().map(|(s, d)| format!("%ADD{d}{s}*%\n")).collect::<String>() + &self.body + "M02*\n" } }
    let pen = || Pen { defs: BTreeMap::new(), body: String::new(), on: 0 };
    let round = |d: f64| format!("C,{d:.4}"); let rect = |w: f64, h: f64| format!("R,{w:.4}X{h:.4}");
    for layer in 0..2 {
        let mut p = pen();
        let flash = |p: &mut Pen, s: String, x: f64, y: f64| { p.take(s); p.body += &format!("X{}Y{}D03*\n", n(x), n(y)); };
        let draw = |p: &mut Pen, wide: f64, a: [f64; 2], b: [f64; 2]| { p.take(round(wide)); p.body += &format!("X{}Y{}D02*\nX{}Y{}D01*\n", n(a[0]), n(a[1]), n(b[0]), n(b[1])); };
        if layer == 1 {
            // The ground plane, then what is cut out of it, then the rest of the copper.
            let (x, y) = (k.w / 2.0 - EDGE, k.h / 2.0 - EDGE);
            p.body += &format!("G36*\nX{}Y{}D02*\nX{}Y{}D01*\nX{}Y{}D01*\nX{}Y{}D01*\nX{}Y{}D01*\nG37*\n%LPC*%\n", n(-x), n(-y), n(x), n(-y), n(x), n(y), n(-x), n(y), n(-x), n(-y));
            for t in k.tracks.iter().filter(|t| t.layer == 1 && t.net != GND) { draw(&mut p, t.wide + 2.0 * CLEAR, t.a, t.b) }
            for v in k.vias.iter().filter(|v| v.net != GND) { flash(&mut p, round(VIA + 2.0 * CLEAR), v.x, v.y) }
            for q in k.pads.iter().filter(|q| q.drill > 0.0) { let more = if q.net == Some(GND) { RELIEF } else { CLEAR }; flash(&mut p, rect(q.w + 2.0 * more, q.h + 2.0 * more), q.x, q.y) }
            for (x, y) in corners(k.w, k.h) { flash(&mut p, round(6.4), x, y) }
            p.body += "%LPD*%\n";
            // Thin bridges join a ground pin to the plane.
            for q in k.pads.iter().filter(|q| q.drill > 0.0 && q.net == Some(GND)) { for (a, b) in bridges(k, q) { draw(&mut p, BRIDGE, a, b) } }
        }
        for t in k.tracks.iter().filter(|t| t.layer == layer) { draw(&mut p, t.wide, t.a, t.b) }
        for v in &k.vias { flash(&mut p, round(VIA), v.x, v.y) }
        for q in k.pads.iter().filter(|q| layer == 0 || q.drill > 0.0) { flash(&mut p, rect(q.w, q.h), q.x, q.y) }
        out.insert(["top.gtl", "bottom.gbl"][layer].into(), json!(head(["Copper,L1,Top", "Copper,L2,Bot"][layer], "Positive") + &p.done()));
        let mut m = pen();
        for q in k.pads.iter().filter(|q| layer == 0 || q.drill > 0.0) { flash(&mut m, rect(q.w + 0.1, q.h + 0.1), q.x, q.y) }
        for (x, y) in corners(k.w, k.h) { flash(&mut m, round(3.4), x, y) }
        out.insert(["top-mask.gts", "bottom-mask.gbs"][layer].into(), json!(head(["Soldermask,Top", "Soldermask,Bot"][layer], "Negative") + &m.done()));
    }
    let mut paste = pen();
    for q in k.pads.iter().filter(|q| q.drill == 0.0) { paste.take(rect(q.w, q.h)); paste.body += &format!("X{}Y{}D03*\n", n(q.x), n(q.y)); }
    out.insert("top-paste.gtp".into(), json!(head("Paste,Top", "Positive") + &paste.done()));
    let mut silk = pen();
    silk.take(round(0.15));
    for p in &c.parts { let b = package(p.kind).1; let (w, h) = if p.turn % 2 == 0 { (b[0], b[1]) } else { (b[1], b[0]) }; if p.kind == Kind::Hole || b[0] < 3.0 && matches!(p.kind, Kind::Small | Kind::Led | Kind::Medium) { continue } let mine: Vec<&Pad> = k.pads.iter().filter(|q| c.parts[q.part].name == p.name).collect();
        for (a, z) in [([-1.0, -1.0], [1.0, -1.0]), ([1.0, -1.0], [1.0, 1.0]), ([1.0, 1.0], [-1.0, 1.0]), ([-1.0, 1.0], [-1.0, -1.0])] { let (a, z) = ([p.x + a[0] * w / 2.0, p.y + a[1] * h / 2.0], [p.x + z[0] * w / 2.0, p.y + z[1] * h / 2.0]); if mine.iter().all(|q| gap(Shape::Line(a, z, 0.15), Shape::Box(q.x, q.y, q.w, q.h)) > 0.1) { silk.body += &format!("X{}Y{}D02*\nX{}Y{}D01*\n", n(a[0]), n(a[1]), n(z[0]), n(z[1])) } } }
    out.insert("top-print.gto".into(), json!(head("Legend,Top", "Positive") + &silk.done()));
    let mut rim = pen(); rim.take(round(0.1)); let (x, y) = (k.w / 2.0, k.h / 2.0);
    rim.body += &format!("X{}Y{}D02*\nX{}Y{}D01*\nX{}Y{}D01*\nX{}Y{}D01*\nX{}Y{}D01*\n", n(-x), n(-y), n(x), n(-y), n(x), n(y), n(-x), n(y), n(-x), n(-y));
    out.insert("outline.gm1".into(), json!(head("Profile,NP", "Positive") + &rim.done()));
    let mut sizes: BTreeMap<i64, Vec<(f64, f64)>> = BTreeMap::new();
    for v in &k.vias { sizes.entry(300).or_default().push((v.x, v.y)) }
    for q in k.pads.iter().filter(|q| q.drill > 0.0) { sizes.entry((q.drill * 1000.0) as i64).or_default().push((q.x, q.y)) }
    let excellon = |s: &BTreeMap<i64, Vec<(f64, f64)>>| format!("M48\nMETRIC,TZ\n{}%\nG90\nG05\n{}M30\n", s.keys().enumerate().map(|(i, d)| format!("T{:02}C{:.3}\n", i + 1, *d as f64 / 1000.0)).collect::<String>(), s.values().enumerate().map(|(i, at)| format!("T{:02}\n{}", i + 1, at.iter().map(|p| format!("X{:.3}Y{:.3}\n", p.0, p.1)).collect::<String>())).collect::<String>());
    out.insert("holes.drl".into(), json!(excellon(&sizes)));
    out.insert("holes-bare.drl".into(), json!(excellon(&BTreeMap::from([(3200, corners(k.w, k.h).to_vec())]))));
    let clean = |s: &str| s.replace('"', "'");
    let mut lists: BTreeMap<(String, String, &str), Vec<String>> = BTreeMap::new();
    for p in c.parts.iter().filter(|p| p.kind != Kind::Hole) { lists.entry((p.value.clone(), if p.source.is_empty() { p.what.clone() } else { p.what.clone() }, package(p.kind).2)).or_default().push(p.name.clone()) }
    out.insert("parts.csv".into(), json!(format!("Parts,Quantity,Value,Package,What it is\n{}", lists.iter().map(|((v, w, k), names)| format!("\"{}\",{},\"{}\",\"{k}\",\"{}\"\n", names.join(" "), names.len(), clean(v), clean(w))).collect::<String>())));
    out.insert("placement.csv".into(), json!(format!("Designator,Mid X,Mid Y,Rotation,Layer\n{}", c.parts.iter().filter(|p| p.kind != Kind::Hole).map(|p| format!("{},{:.3}mm,{:.3}mm,{},Top\n", p.name, p.x + k.w / 2.0, p.y + k.h / 2.0, u32::from(p.turn) * 90)).collect::<String>())));
    // For KiCad, which Altium reads too. There y points down.
    let mut id = 0u64;
    let mut uuid = || { id += 1; format!("\"52415454-4c45-4f53-8000-{id:012x}\"") };
    let (ox, oy) = (100.0, 100.0);
    let mut s = String::from("(kicad_pcb (version 20221018) (generator rattleos)\n  (general (thickness 1.6))\n  (paper \"A4\")\n  (layers (0 \"F.Cu\" signal) (31 \"B.Cu\" signal) (34 \"B.Paste\" user) (35 \"F.Paste\" user) (36 \"B.SilkS\" user) (37 \"F.SilkS\" user) (38 \"B.Mask\" user) (39 \"F.Mask\" user) (44 \"Edge.Cuts\" user) (46 \"B.CrtYd\" user) (47 \"F.CrtYd\" user) (48 \"B.Fab\" user) (49 \"F.Fab\" user))\n  (setup (pad_to_mask_clearance 0.05))\n  (net 0 \"\")\n");
    for (i, x) in c.nets.iter().enumerate() { s += &format!("  (net {} \"{x}\")\n", i + 1) }
    for (i, p) in c.parts.iter().enumerate() {
        s += &format!("  (footprint \"RattleOS:{}\" (layer \"F.Cu\") (tstamp {}) (at {:.4} {:.4})\n    (fp_text reference \"{}\" (at 0 0) (layer \"F.Fab\") (tstamp {}) (effects (font (size 0.8 0.8) (thickness 0.12))))\n    (fp_text value \"{}\" (at 0 1.2) (layer \"F.Fab\") hide (tstamp {}) (effects (font (size 0.8 0.8) (thickness 0.12))))\n", package(p.kind).2, uuid(), ox + p.x, oy - p.y, p.name, uuid(), clean(&p.value), uuid());
        for q in k.pads.iter().filter(|q| q.part == i) { let net = q.net.map_or(String::new(), |m| format!(" (net {} \"{}\")", m + 1, c.nets[m])); let (kind, layers) = if q.drill > 0.0 { (format!("thru_hole rect (at {:.4} {:.4}) (size {} {}) (drill {})", q.x - p.x, p.y - q.y, q.w, q.h, q.drill), "\"*.Cu\" \"*.Mask\"") } else { (format!("smd rect (at {:.4} {:.4}) (size {} {})", q.x - p.x, p.y - q.y, q.w, q.h), "\"F.Cu\" \"F.Paste\" \"F.Mask\"") }; s += &format!("    (pad \"{}\" {kind} (layers {layers}){net} (tstamp {}))\n", q.pin, uuid()) }
        if p.kind == Kind::Hole { s += &format!("    (pad \"\" np_thru_hole circle (at 0 0) (size 3.2 3.2) (drill 3.2) (layers \"*.Cu\" \"*.Mask\") (tstamp {}))\n", uuid()) }
        s += "  )\n";
    }
    for t in &k.tracks { s += &format!("  (segment (start {:.4} {:.4}) (end {:.4} {:.4}) (width {}) (layer \"{}\") (net {}) (tstamp {}))\n", ox + t.a[0], oy - t.a[1], ox + t.b[0], oy - t.b[1], t.wide, ["F.Cu", "B.Cu"][t.layer], t.net + 1, uuid()) }
    for v in &k.vias { s += &format!("  (via (at {:.4} {:.4}) (size {VIA}) (drill {DRILL}) (layers \"F.Cu\" \"B.Cu\") (net {}) (tstamp {}))\n", ox + v.x, oy - v.y, v.net + 1, uuid()) }
    let box4 = |x: f64, y: f64| [(-x, -y), (x, -y), (x, y), (-x, y)];
    let b = box4(k.w / 2.0, k.h / 2.0);
    for i in 0..4 { let (p, q) = (b[i], b[(i + 1) % 4]); s += &format!("  (gr_line (start {:.4} {:.4}) (end {:.4} {:.4}) (stroke (width 0.1) (type solid)) (layer \"Edge.Cuts\") (tstamp {}))\n", ox + p.0, oy + p.1, ox + q.0, oy + q.1, uuid()) }
    s += &format!("  (zone (net 1) (net_name \"GND\") (layer \"B.Cu\") (tstamp {}) (hatch edge 0.5) (connect_pads (clearance {CLEAR})) (min_thickness 0.2) (fill yes (thermal_gap {RELIEF}) (thermal_bridge_width {BRIDGE})) (polygon (pts {})))\n)\n", uuid(), box4(k.w / 2.0 - EDGE, k.h / 2.0 - EDGE).iter().map(|p| format!("(xy {:.4} {:.4})", ox + p.0, oy + p.1)).collect::<Vec<_>>().join(" "));
    out.insert("board.kicad_pcb".into(), json!(s));
    out
}

pub fn run(given: &Value) -> Result<Value, String> {
    let wish = Wish::read(&given["wish"])?;
    let mut dice = Dice(given["seed"].as_u64().unwrap_or(1).wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1);
    let base = circuit(&wish);
    let area: f64 = base.parts.iter().map(|p| { let (x, y) = room(p); 4.0 * x * y }).sum();
    let side = |edge: u8| base.parts.iter().filter(|p| p.edge == edge).map(|p| match p.kind { Kind::Screw(k) => k as f64 * 5.08 + 0.7, Kind::Pins(k) => k as f64 * 2.54 + 0.7, _ => 0.0 }).sum::<f64>();
    let high = (side(1).max(side(2)) + 15.0).max((area * 2.0 / 1.5).sqrt());
    let (mut why, mut tried, mut found) = (String::new(), 0, None);
    // From small to large, until every part and every wire fits. The first that passes is the smallest of those tried.
    for size in 0..9 {
        let grow = 1.0 + size as f64 * 0.08;
        let h = (high * if side(2) > 60.0 { 1.0 } else { grow }).ceil(); let w = ((area * 1.75 * grow * grow / h).max(side(3) + 15.0).max(42.0)).ceil();
        for _ in 0..2 {
            tried += 1;
            let mut c = circuit(&wish);
            for (x, y) in corners(w, h) { let p = c.add('H', Kind::Hole, "Hole for an M3 screw", "3.2 mm", "holes", &[]); c.parts[p].x = x; c.parts[p].y = y; }
            if place(&mut c, w, h, &mut dice) > 0.0 { why = "The parts don't fit.".into(); continue }
            let k = match route(&c, w, h) { Ok(k) => k, Err(e) => { why = e; continue } };
            let r = check(&c, &k);
            if let Some(x) = r.wrong.first() { why = x.clone(); continue }
            if k.pads.iter().any(|q| q.drill > 0.0 && q.net == Some(GND) && bridges(&k, q).len() < 2) { why = "A ground pin has too little copper.".into(); continue }
            let out = files(&c, &k);
            if let Some(x) = read_back(&c, &k, &out).first() { why = x.clone(); continue }
            found = Some((c, k, r, out)); break;
        }
        if found.is_some() { break }
    }
    let Some((c, k, r, out)) = found else { return Err(format!("No layout passed after {tried} tries. {why}")) };
    let far = |p: &Part| p.near.filter(|_| p.name.starts_with('C')).map(|(i, pin)| { let (a, net) = (k.pads.iter().find(|q| q.part == i && q.pin == pin).unwrap(), c.parts[i].nets[pin - 1]); k.pads.iter().filter(|q| c.parts[q.part].name == p.name && q.net == net).map(|q| (q.x - a.x).hypot(q.y - a.y)).fold(f64::MAX, f64::min) });
    let long: f64 = k.tracks.iter().map(|t| (t.a[0] - t.b[0]).hypot(t.a[1] - t.b[1])).sum();
    let trial = trial(&wish, given["boards"].as_u64().unwrap_or(10_000).clamp(100, 200_000) as usize, &mut dice);
    Ok(json!({"width": k.w, "height": k.h, "tried": tried, "trial": trial, "files": out, "nets": c.nets,
        "parts": c.parts.iter().map(|p| { let (_, b, name) = package(p.kind); json!({"name": p.name, "what": p.what, "value": p.value, "package": name, "body": b, "x": p.x, "y": p.y, "turn": p.turn, "group": p.group, "source": p.source, "far": far(p), "nets": p.nets.iter().map(|n| n.map(|n| &c.nets[n])).collect::<Vec<_>>()}) }).collect::<Vec<_>>(),
        "pads": k.pads.iter().map(|p| json!([p.x, p.y, p.w, p.h, p.drill, p.net, p.part, p.pin])).collect::<Vec<_>>(), "tracks": k.tracks.iter().map(|t| json!([t.a[0], t.a[1], t.b[0], t.b[1], t.wide, t.layer, t.net])).collect::<Vec<_>>(), "vias": k.vias.iter().map(|v| json!([v.x, v.y, v.net])).collect::<Vec<_>>(), "holes": corners(k.w, k.h),
        "check": {"wrong": r.wrong, "nearest": r.nearest, "allowed": CLEAR, "joined": r.joined, "pieces": r.pieces, "compared": r.compared, "plane": r.plane, "edge": r.edge, "copper": long}}))
}

#[cfg(test)]
mod tests {
    use super::*;

    // Three boards, each a test of its own so that they run side by side.
    fn passes(wish: Value, seed: u64) {
        let v = run(&json!({"wish": wish, "seed": seed, "boards": 2000})).unwrap();
        assert_eq!(v["check"]["wrong"], json!([]), "{wish}");
        assert!(v["check"]["nearest"].as_f64().unwrap() >= CLEAR - 1e-6);
        assert_eq!(v["trial"]["good"], v["trial"]["boards"], "{}", v["trial"]["limits"]);
        assert!(v["parts"].as_array().unwrap().iter().all(|p| p["far"].as_f64().is_none_or(|d| d < 9.0)), "a capacitor is far from the pin that it serves");
    }
    #[test]
    fn a_lamp_board_passes() { passes(json!({"lamps": 1}), 3) }
    #[test]
    fn a_sensor_board_passes() { passes(json!({"temperature": 2, "bus": true, "lamps": 2}), 4) }
    #[test]
    fn an_input_board_passes() { passes(json!({"loops": 3, "inputs": 2, "bus": true, "lamps": 1}), 5) }

    /// The checker has to notice each kind of damage.
    #[test]
    fn the_checker_finds_what_is_broken() {
        let wish = Wish::read(&json!({"temperature": 1, "lamps": 1})).unwrap();
        let mut dice = Dice(77);
        let (c, k) = (0..12).find_map(|_| { let mut c = circuit(&wish); if place(&mut c, 62.0, 42.0, &mut dice) > 0.0 { return None } let k = route(&c, 62.0, 42.0).ok()?; check(&c, &k).wrong.is_empty().then_some((c, k)) }).expect("a layout");
        let same = |f: &dyn Fn(&mut Copper)| { let mut n = Copper { w: k.w, h: k.h, pads: k.pads.clone(), tracks: k.tracks.clone(), vias: k.vias.clone() }; f(&mut n); check(&c, &n).wrong };
        assert_eq!(same(&|_| {}), Vec::<String>::new());
        // A wire that is taken out leaves a hole, unless the copper on both sides of it still touches.
        for (i, t) in k.tracks.iter().enumerate().step_by(3) {
            let near = |p: [f64; 2]| k.tracks.iter().enumerate().filter(|(j, o)| *j != i && o.net == t.net && o.layer == t.layer).any(|(_, o)| gap(Shape::Line(o.a, o.b, o.wide), Shape::Line(p, p, 0.0)) <= 0.0);
            let mid = [(t.a[0] + t.b[0]) / 2.0, (t.a[1] + t.b[1]) / 2.0];
            let covered = near(mid) || k.pads.iter().any(|p| p.net == Some(t.net) && to_pad(p, mid[0], mid[1]) <= 0.0) || k.vias.iter().any(|v| v.net == t.net && (v.x - mid[0]).hypot(v.y - mid[1]) <= VIA / 2.0);
            let seen = same(&|n| { n.tracks.remove(i); }).iter().any(|w| w.contains("isn't joined"));
            assert!(seen || covered, "taking out wire {i}, {t:?} of {}, went unnoticed", c.nets[t.net]);
        }
        assert!(same(&|n| n.vias.retain(|v| v.net != GND)).iter().any(|w| w.contains("GND")));
        assert!(same(&|n| { let t = n.tracks[0]; n.tracks.push(Track { net: 1 + t.net % (c.nets.len() - 1), ..t }) }).iter().any(|w| w.contains("only")));
        assert!(same(&|n| { let y = n.h / 2.0 - 0.1; n.tracks.push(Track { a: [-5.0, y], b: [5.0, y], wide: 0.25, layer: 0, net: 1 }) }).iter().any(|w| w.contains("edge")));
        // A wire right across the back cuts the ground plane in two.
        assert!(same(&|n| { let h = n.h; n.pads.retain(|p| p.x.abs() > 2.0 || p.drill == 0.0); n.tracks.push(Track { a: [0.0, -h / 2.0], b: [0.0, h / 2.0], wide: 0.25, layer: 1, net: 1 }) }).iter().any(|w| w.contains("GND")));
    }
    /// Damage in the files themselves has to be seen too, also when the drawing behind them is right.
    #[test]
    fn reading_the_factory_files_back_finds_damage() {
        let wish = Wish::read(&json!({"temperature": 1, "bus": true})).unwrap();
        let mut dice = Dice(41);
        let (c, k) = (0..12).find_map(|_| { let mut c = circuit(&wish); if place(&mut c, 62.0, 44.0, &mut dice) > 0.0 { return None } let k = route(&c, 62.0, 44.0).ok()?; check(&c, &k).wrong.is_empty().then_some((c, k)) }).expect("a layout");
        let good = files(&c, &k);
        assert_eq!(read_back(&c, &k, &good), Vec::<String>::new());
        let hurt = |name: &str, f: &dyn Fn(&str) -> String| { let mut n = good.clone(); let text = f(good[name].as_str().unwrap()); n.insert(name.into(), json!(text)); read_back(&c, &k, &n) };
        assert!(hurt("holes.drl", &|t| t.lines().filter(|l| !l.starts_with('X')).collect::<Vec<_>>().join("\n")).iter().any(|w| w.contains("isn't joined")));
        assert!(hurt("bottom.gbl", &|t| t.replace("%LPC*%\n", "")).iter().any(|w| w.contains("touches")), "a plane without gaps joins everything");
        assert!(!hurt("top.gtl", &|t| t[..t.len() / 2].to_string()).is_empty());
        assert!(!hurt("top.gtl", &|_| "nonsense".into()).is_empty());
        // The very fault that was here: a bridge that reaches the pin beside it.
        let q = k.pads.iter().find(|q| q.net == Some(GND) && c.parts[q.part].name == "J2").unwrap();
        let n = |v: f64| (v * 1e6).round() as i64;
        assert!(hurt("bottom.gbl", &|t| t.replace("M02*", &format!("X{}Y{}D02*\nX{}Y{}D01*\nM02*", n(q.x - 2.0), n(q.y), n(q.x + 2.0), n(q.y)))).iter().any(|w| w.contains("touches")));
    }
    #[test]
    fn distances_are_right() {
        let line = |a, b, w| Shape::Line(a, b, w);
        assert!((gap(line([0.0, 0.0], [4.0, 0.0], 0.2), line([2.0, 1.0], [2.0, 3.0], 0.4)) - 0.7).abs() < 1e-12);
        assert!(gap(line([0.0, 0.0], [4.0, 0.0], 0.2), line([2.0, -1.0], [2.0, 3.0], 0.4)) < 0.0);
        assert!((gap(Shape::Box(0.0, 0.0, 2.0, 2.0), Shape::Box(4.0, 5.0, 2.0, 2.0)) - 13f64.sqrt()).abs() < 1e-12);
        assert!((gap(line([3.0, 0.0], [5.0, 0.0], 1.0), Shape::Box(0.0, 0.0, 2.0, 2.0)) - 1.5).abs() < 1e-12);
        assert!(gap(line([0.0, 0.0], [0.1, 0.0], 0.1), Shape::Box(0.0, 0.0, 2.0, 2.0)) < 0.0);
    }
}

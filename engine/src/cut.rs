//! Cutting, before it happens. Reads a milling program (G-code), moves the tool through the block, and says how long it takes,
//! how much power it needs and where it would crash. It only reads and works out: nothing here can move a machine.
//!
//! The block is a field of heights, one for each small square. A move lowers every square that the tool passes over to the
//! lowest point the tool has there, which is worked out exactly, not by stamping the tool along the way. Undercuts can't be
//! shown like that, so the third axis has to stay upright. Speed follows a planner that slows down for corners.

use serde_json::{Map, Value, json};
use std::collections::BTreeMap;

const CELLS: f64 = 64_000.0; // Two bytes number them
const FRAMES: usize = 420;
const MOVES: usize = 400_000;

#[derive(Clone, Copy, Debug, PartialEq)]
struct Tool { wide: f64, ball: bool, known: bool }

#[derive(Clone, Copy, Debug)]
struct Move { to: [f64; 3], fast: bool, feed: f64, line: usize, tool: u32, turns: f64, wait: f64 }

struct Program { moves: Vec<Move>, start: [f64; 3], tools: BTreeMap<u32, Tool>, wrong: Vec<(usize, String)>, unread: BTreeMap<String, usize> }

/// Letters with their numbers, without comments. Controllers read odd lines in different ways, so a line that could mean two
/// things is refused here and never guessed.
fn words(line: &str) -> Result<Vec<(char, f64)>, String> {
    let (mut out, mut inside, mut rest) = (Vec::new(), false, String::new());
    for c in line.chars() { match c {
        '(' if inside => return Err("A comment starts inside another one. Machines read that in different ways.".into()),
        ')' if !inside => return Err("A comment ends here but never started.".into()),
        '(' => inside = true, ')' => inside = false,
        ';' if !inside => break,
        c if !inside && !c.is_whitespace() => rest.push(c.to_ascii_uppercase()),
        _ => {}
    } }
    if inside { return Err("A comment starts here and never ends.".into()) }
    if rest.is_empty() || rest == "%" { return Ok(out) }
    if rest.starts_with('/') { return Err("A switch on the machine decides whether this line runs. Take out the / or the line.".into()) }
    if let Some(name) = rest.strip_prefix(['O', ':']) { return if !name.is_empty() && name.chars().all(|c| c.is_ascii_digit()) { Ok(out) } else { Err("Only a program number can follow the O here.".into()) } }
    let c: Vec<char> = rest.chars().collect();
    let mut i = 0;
    while i < c.len() {
        let letter = c[i];
        if !letter.is_ascii_alphabetic() { return Err(format!("“{letter}” can't be read here. Variables and formulas aren't supported.")) }
        let from = i + 1;
        i = from;
        while i < c.len() && (c[i].is_ascii_digit() || matches!(c[i], '.' | '-' | '+')) { i += 1 }
        let number: String = c[from..i].iter().collect();
        if letter != 'G' && letter != 'M' && out.iter().any(|x: &(char, f64)| x.0 == letter) { return Err(format!("{letter} is given twice. Machines read that in different ways.")) }
        out.push((letter, number.parse().ok().filter(|n: &f64| n.is_finite() && n.abs() < 1e7).ok_or_else(|| format!("{letter}{number} has no number that can be read."))?));
    }
    Ok(out)
}

/// Programs often name their tools in a comment, such as (T1 D=10. CR=0. - flat end mill).
fn named(line: &str) -> Option<(u32, Tool)> {
    let up = line.to_uppercase();
    let note = up.split_once('(').map(|x| x.1).or_else(|| up.split_once(';').map(|x| x.1))?;
    let after = |key: &str| note.match_indices(key).find(|(i, _)| !note[..*i].ends_with(|c: char| c.is_ascii_alphanumeric())).and_then(|(i, _)| {
        let t: String = note[i + key.len()..].trim_start_matches(['=', ' ', ':']).chars().take_while(|c| c.is_ascii_digit() || *c == '.').collect();
        t.parse::<f64>().ok()
    });
    let (n, wide) = (after("T")?, after("D")?);
    (n >= 0.0 && n < 1000.0 && wide > 0.05 && wide < 200.0).then(|| (n as u32, Tool { wide, ball: note.contains("BALL") || after("CR").is_some_and(|r| (r * 2.0 - wide).abs() < 0.01), known: true }))
}

fn read(text: &str, given: &Value) -> Result<Program, String> {
    let mut p = Program { moves: Vec::new(), start: [0.0, 0.0, 50.0], tools: BTreeMap::new(), wrong: Vec::new(), unread: BTreeMap::new() };
    let (mut at, mut unit, mut far, mut mode, mut feed, mut turns, mut spins, mut tool, mut next) = (p.start, 1.0, true, 0u32, 0.0, 0.0, false, 0u32, 0u32);
    let (mut deep, mut plane, mut back, mut top, mut wait, mut ended) = ((0.0, 0.0, 0.0), 17, true, 50.0, 0.0, false);
    let (mut offset, strange) = (None, |p: &mut Program, line: usize, name: String| {
        let seen = p.unread.entry(name.clone()).or_default();
        *seen += 1;
        if *seen == 1 { p.wrong.push((line, format!("{name} isn't known here, so what the machine would do can't be checked."))) }
    });
    for (n, raw) in text.lines().enumerate() {
        let line = n + 1;
        if let Some((n, t)) = named(raw) { p.tools.entry(n).or_insert(t); }
        if ended { continue }
        let w = match words(raw) { Ok(w) => w, Err(why) => { p.wrong.push((line, why)); continue } };
        let get = |l: char| w.iter().find(|x| x.0 == l).map(|x| x.1);
        if w.iter().filter(|x| x.0 == 'G' && (x.1 <= 3.0 || (73.0..90.0).contains(&x.1))).count() > 1 { p.wrong.push((line, "It asks for two kinds of move at once.".into())) }
        let (mut moves, mut home, mut own) = (w.iter().any(|x| "XYZ".contains(x.0)), false, false);
        for (l, v) in &w {
            match (l, (v * 10.0).round() as i64) {
                ('G', 0 | 10 | 20 | 30) => mode = *v as u32,
                ('G', 810 | 820 | 830) => { mode = *v as u32; top = at[2]; }
                ('G', 800) => mode = 0,
                ('G', 170 | 180 | 190) => plane = *v as u32,
                ('G', 200) => unit = 25.4, ('G', 210) => unit = 1.0,
                ('G', 900) => far = true, ('G', 910) => far = false,
                ('G', 980) => back = true, ('G', 990) => back = false,
                ('G', 280 | 300) => home = true, ('G', 530) => own = true,
                ('G', 40) => { wait = get('P').map(|p| if raw.contains('.') { p } else { p / 1000.0 }).or(get('X')).unwrap_or(0.0).clamp(0.0, 3600.0); moves = false; }
                ('G', 400 | 430 | 490 | 610 | 640 | 940 | 170..=175 | 921 | 500 | 690 | 800..=809) => {}
                ('G', 410 | 420) => p.wrong.push((line, "The program lets the machine correct for the tool's width (G41 or G42). That isn't worked out here, so the shape would be wrong.".into())),
                ('G', x @ 540..=590) => {
                    if offset.is_some_and(|o| o != x) { p.wrong.push((line, "It works from a second zero point, and the program doesn't say where that is.".into())) }
                    offset = Some(x);
                }
                ('G', x) => strange(&mut p, line, if x % 10 == 0 { format!("G{}", x / 10) } else { format!("G{v}") }),
                ('M', 30 | 40) => spins = true, ('M', 50) => spins = false,
                ('M', 60) => { tool = next; spins = false; wait += 6.0; }
                ('M', 20 | 300) => ended = true,
                ('M', 0 | 10 | 70 | 80 | 90 | 190) => {}
                ('M', 980 | 990) => p.wrong.push((line, "It calls another program. Join them into one file first.".into())),
                ('M', x) => strange(&mut p, line, if x % 10 == 0 { format!("M{}", x / 10) } else { format!("M{v}") }),
                ('S', _) => turns = *v, ('F', _) => feed = v * unit, ('T', _) => { next = *v as u32; if p.moves.is_empty() { tool = next } }
                ('A' | 'B' | 'C', _) => p.wrong.push((line, "It turns the part while it works. Only upright cutting can be shown.".into())),
                ('N' | 'X' | 'Y' | 'Z' | 'I' | 'J' | 'R' | 'P' | 'Q' | 'H' | 'D', _) => {}
                ('K', _) if mode < 80 => {}
                (l, _) => strange(&mut p, line, l.to_string()),
            }
        }
        if moves && !home && !own && mode != 0 && feed <= 0.0 { p.wrong.push((line, "It cuts without a speed (F).".into())); feed = 100.0; }
        let spin = if spins { turns } else { 0.0 };
        let go = |p: &mut Program, at: &mut [f64; 3], to: [f64; 3], fast: bool, wait: f64| { if to != *at || wait > 0.0 { p.moves.push(Move { to, fast, feed, line, tool, turns: spin, wait }); *at = to; } };
        if home || own { let z = at[2].max(50.0); let up = [at[0], at[1], z]; go(&mut p, &mut at, up, true, wait); wait = 0.0; continue }
        if !moves { continue }
        let to: [f64; 3] = std::array::from_fn(|i| get(['X', 'Y', 'Z'][i]).map_or(at[i], |v| if far { v * unit } else { at[i] + v * unit }));
        match mode {
            0 | 1 => go(&mut p, &mut at, to, mode == 0, wait),
            2 | 3 if plane != 17 => { p.wrong.push((line, "It cuts an upright arc (G18 or G19). That is shown as a straight line.".into())); go(&mut p, &mut at, to, false, wait) }
            2 | 3 => {
                let (dx, dy) = (to[0] - at[0], to[1] - at[1]);
                let centre = if let Some(r) = get('R') {
                    let (r, d) = (r * unit, dx.hypot(dy));
                    let h = r * r - d * d / 4.0;
                    if d < 1e-9 || h < -1e-3 * r.abs().max(1.0) { None } else { let k = h.max(0.0).sqrt() / d * if (mode == 2) == (r > 0.0) { 1.0 } else { -1.0 }; Some([at[0] + dx / 2.0 + dy * k, at[1] + dy / 2.0 - dx * k]) }
                } else { Some([at[0] + get('I').unwrap_or(0.0) * unit, at[1] + get('J').unwrap_or(0.0) * unit]) };
                let Some(c) = centre else { p.wrong.push((line, "The arc doesn't reach its end.".into())); continue };
                let (r, end) = ((at[0] - c[0]).hypot(at[1] - c[1]), (to[0] - c[0]).hypot(to[1] - c[1]));
                if r < 1e-9 || (r - end).abs() > 0.02_f64.max(r * 0.002) { p.wrong.push((line, format!("The arc starts {r:.3} mm from its centre and ends {end:.3} mm from it."))) }
                let a = (at[1] - c[1]).atan2(at[0] - c[0]);
                let mut turn = (to[1] - c[1]).atan2(to[0] - c[0]) - a;
                let full = std::f64::consts::TAU;
                if mode == 2 { while turn > -1e-9 { turn -= full } } else { while turn < 1e-9 { turn += full } }
                let steps = (turn.abs() / (2.0 * (1.0 - 0.004 / r.max(0.01)).clamp(-1.0, 1.0).acos()).max(0.02)).ceil().clamp(2.0, 720.0) as usize;
                let z = at[2];
                for i in 1..=steps { let k = i as f64 / steps as f64; let now = if i == steps { to } else { let (r, q) = (r + (end - r) * k, a + turn * k); [c[0] + r * q.cos(), c[1] + r * q.sin(), z + (to[2] - z) * k] }; go(&mut p, &mut at, now, false, if i == 1 { wait } else { 0.0 }); }
            }
            _ => {
                let from = at[2];
                if let Some(z) = get('Z') { deep.0 = if far { z * unit } else { from + z * unit } }
                if let Some(r) = get('R') { deep.1 = if far { r * unit } else { from + r * unit } }
                if let Some(q) = get('Q') { deep.2 = q.abs() * unit }
                let (z, r, q) = deep;
                let up = [to[0], to[1], from.max(r)];
                go(&mut p, &mut at, up, true, wait); go(&mut p, &mut at, [to[0], to[1], r], true, 0.0);
                if mode == 83 && q > 0.01 { let mut d = r; while d - q > z + 1e-9 && p.moves.len() < MOVES { d -= q; go(&mut p, &mut at, [to[0], to[1], d], false, 0.0); go(&mut p, &mut at, [to[0], to[1], r], true, 0.0); go(&mut p, &mut at, [to[0], to[1], d + 0.5_f64.min(q / 2.0)], true, 0.0); } }
                go(&mut p, &mut at, [to[0], to[1], z], false, 0.0);
                if mode == 82 { let stay = get('P').unwrap_or(0.0) / 1000.0; let here = at; go(&mut p, &mut at, here, false, stay); }
                go(&mut p, &mut at, [to[0], to[1], if back { top.max(r) } else { r }], true, 0.0);
            }
        }
        wait = 0.0;
        if p.moves.len() > MOVES { return Err(format!("This program has more than {MOVES} moves. Split it into parts.")) }
    }
    for (k, v) in given.as_object().into_iter().flatten() { if let (Ok(n), Some(wide)) = (k.parse(), v["wide"].as_f64().filter(|w| *w > 0.05 && *w < 200.0)) { p.tools.insert(n, Tool { wide, ball: v["ball"] == json!(true), known: true }); } }
    for m in &p.moves { p.tools.entry(m.tool).or_insert(Tool { wide: 10.0, ball: false, known: false }); }
    Ok(p)
}

/// How long each move takes. The machine speeds up and slows down at a limited rate, and takes a corner at the speed at which
/// it stays within a hundredth of a millimetre of it.
fn times(p: &Program, fast: f64, push: f64) -> Vec<f64> {
    let n = p.moves.len();
    let (mut long, mut dir, mut top) = (vec![0.0; n], vec![[0.0; 3]; n], vec![0.0; n]);
    let mut at = p.start;
    for (i, m) in p.moves.iter().enumerate() {
        let d: [f64; 3] = std::array::from_fn(|k| m.to[k] - at[k]);
        long[i] = d.iter().map(|x| x * x).sum::<f64>().sqrt();
        if long[i] > 0.0 { dir[i] = d.map(|x| x / long[i]) }
        top[i] = if m.fast { fast } else { m.feed.min(fast) } / 60.0;
        at = m.to;
    }
    let mut meet = vec![0.0; n + 1]; // The speed at the start of each move
    for i in 1..n {
        if long[i] == 0.0 || long[i - 1] == 0.0 || p.moves[i].wait > 0.0 { continue }
        let cos = -(0..3).map(|k| dir[i - 1][k] * dir[i][k]).sum::<f64>();
        let half = ((1.0 - cos.clamp(-1.0, 1.0)) / 2.0).sqrt();
        let turn = if half > 0.99999 { f64::MAX } else { (push * 0.01 * half / (1.0 - half)).sqrt() };
        meet[i] = turn.min(top[i - 1]).min(top[i]);
    }
    for i in (0..n).rev() { meet[i] = meet[i].min((meet[i + 1] * meet[i + 1] + 2.0 * push * long[i]).sqrt()) }
    for i in 0..n { meet[i + 1] = meet[i + 1].min((meet[i] * meet[i] + 2.0 * push * long[i]).sqrt()) }
    (0..n).map(|i| {
        if long[i] == 0.0 { return p.moves[i].wait }
        let (a, b, v) = (meet[i], meet[i + 1], top[i]);
        let peak = ((2.0 * push * long[i] + a * a + b * b) / 2.0).sqrt().min(v).max(a).max(b);
        let ramps = (2.0 * peak * peak - a * a - b * b) / (2.0 * push);
        p.moves[i].wait + (2.0 * peak - a - b) / push + (long[i] - ramps).max(0.0) / peak.max(1e-9)
    }).collect()
}

struct Block { x: f64, y: f64, high: f64, cell: f64, nx: usize, ny: usize, top: Vec<f64> }

impl Block {
    /// Take away what a tool sweeps from a to b. Gives the volume and the deepest bite, and calls back for each square that changed.
    fn sweep(&mut self, a: [f64; 3], b: [f64; 3], tool: Tool, mut changed: impl FnMut(usize)) -> (f64, f64) {
        let r = tool.wide / 2.0;
        let (dx, dy, dz) = (b[0] - a[0], b[1] - a[1], b[2] - a[2]);
        let long = dx.hypot(dy);
        if a[2].min(b[2]) >= 0.0 { return (0.0, 0.0) }
        let from = |lo: f64, o: f64| ((lo - r - o) / self.cell).floor().max(0.0) as usize;
        let to = |hi: f64, o: f64, n: usize| (((hi + r - o) / self.cell).ceil().max(0.0) as usize).min(n);
        let (x0, x1, y0, y1) = (from(a[0].min(b[0]), self.x), to(a[0].max(b[0]), self.x, self.nx), from(a[1].min(b[1]), self.y), to(a[1].max(b[1]), self.y, self.ny));
        let (mut volume, mut bite) = (0.0, 0.0f64);
        for j in y0..y1 {
            for i in x0..x1 {
                let (px, py) = (self.x + (i as f64 + 0.5) * self.cell - a[0], self.y + (j as f64 + 0.5) * self.cell - a[1]);
                // s is how far along the move, and w how far beside it.
                let (s, w) = if long < 1e-9 { (0.0, px.hypot(py)) } else { ((px * dx + py * dy) / long, (px * dy - py * dx) / long) };
                let half = r * r - w * w;
                if half <= 0.0 { continue }
                let half = half.sqrt();
                let z = if long < 1e-9 { let z = a[2].min(b[2]); if tool.ball { z + r - half } else { z } } else {
                    let (lo, hi) = ((s - half).max(0.0), (s + half).min(long));
                    if lo > hi { continue }
                    let slope = dz / long;
                    if tool.ball { let q = (s - slope * half / (1.0 + slope * slope).sqrt()).clamp(lo, hi); a[2] + slope * q + r - (half * half - (s - q).powi(2)).max(0.0).sqrt() } else { a[2] + slope * if slope < 0.0 { hi } else { lo } }
                }.max(-self.high);
                let k = j * self.nx + i;
                let less = self.top[k] - z;
                if less > 1e-6 { self.top[k] = z; volume += less; bite = bite.max(less); changed(k); }
            }
        }
        (volume * self.cell * self.cell, bite)
    }
}

fn packed(bytes: &[u8]) -> String {
    const L: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len() * 4 / 3 + 4);
    for c in bytes.chunks(3) { let n = (c[0] as u32) << 16 | (*c.get(1).unwrap_or(&0) as u32) << 8 | *c.get(2).unwrap_or(&0) as u32; for i in 0..4 { out.push(if i <= c.len() { L[(n >> (18 - 6 * i) & 63) as usize] as char } else { '=' }) } }
    out
}

pub fn run(job: &Value) -> Result<Value, String> {
    let text = job["text"].as_str().ok_or("There is no program to read.")?;
    let num = |v: &Value, usual: f64, lo: f64, hi: f64| v.as_f64().unwrap_or(usual).clamp(lo, hi);
    let (fast, push) = (num(&job["fast"], 15_000.0, 100.0, 200_000.0), num(&job["push"], 2_000.0, 50.0, 50_000.0));
    let force = num(&job["force"], 800.0, 100.0, 6000.0); // N/mm², what it takes to cut the metal
    let limit = num(&job["power"], 15_000.0, 50.0, 500_000.0);
    let p = read(text, &job["tools"])?;
    if !p.moves.iter().any(|m| !m.fast) { return Err("Nothing is cut in this file. Is it a milling program?".into()) }
    // The block: given, or just big enough for what is cut, with its top at zero.
    let (mut lo, mut hi, mut at) = ([f64::MAX; 3], [f64::MIN; 3], p.start);
    let (mut all_lo, mut all_hi) = ([f64::MAX; 3], [f64::MIN; 3]);
    for (n, m) in p.moves.iter().enumerate() {
        for k in 0..3 { if n > 0 { all_lo[k] = all_lo[k].min(m.to[k]); all_hi[k] = all_hi[k].max(m.to[k]); } }
        if !m.fast && m.to[2].min(at[2]) < 0.0 { for q in [at, m.to] { for k in 0..3 { lo[k] = lo[k].min(q[k]); hi[k] = hi[k].max(q[k]); } } }
        at = m.to;
    }
    let given = &job["block"];
    let size = |k: usize| given[k].as_f64().filter(|v| *v > 0.0 && *v < 5000.0);
    let whole = lo[0] <= hi[0];
    let (x, y, wide, long, high) = match (size(2), size(3), size(4)) {
        (Some(w), Some(l), Some(h)) => (given[0].as_f64().unwrap_or(0.0), given[1].as_f64().unwrap_or(0.0), w, l, h),
        _ if whole => (lo[0], lo[1], (hi[0] - lo[0]).max(5.0), (hi[1] - lo[1]).max(5.0), (-lo[2] + 5.0).max(5.0)),
        _ => return Err("The program never goes below zero, where the top of the block is.".into()),
    };
    let cell = (wide * long / CELLS).sqrt().max(wide.max(long) / 1000.0).max(0.02);
    let (nx, ny) = (((wide / cell).ceil() as usize).max(2), ((long / cell).ceil() as usize).max(2));
    let mut block = Block { x, y, high, cell, nx, ny, top: vec![0.0; nx * ny] };
    let took = times(&p, fast, push);
    let total: f64 = took.iter().sum();
    let slice = (total / FRAMES as f64).max(0.02);
    let (mut frames, mut now, mut due) = (Vec::new(), 0.0, slice);
    let mut fresh: Vec<usize> = Vec::new();
    let mut seen = vec![false; nx * ny];
    let mut found: BTreeMap<(usize, &str), (String, f64, f64)> = BTreeMap::new();
    let (mut removed, mut peak, mut peak_at, mut peak_line, mut cutting, mut air, mut bucket) = (0.0, 0.0f64, 0.0, 0, 0.0, 0.0, 0.0);
    let mut recent: std::collections::VecDeque<(f64, f64)> = Default::default(); // Power is taken over a tenth of a second, as a spindle feels it.
    let mut at = p.start;
    let mut tell = |line: usize, kind: &'static str, says: String, bad: f64, t: f64| { let e = found.entry((line, kind)).or_insert((says.clone(), bad, t)); if bad > e.1 { *e = (says, bad, t) } };
    for (m, took) in p.moves.iter().zip(&took) {
        let tool = p.tools[&m.tool];
        let far = (0..3).map(|k| (m.to[k] - at[k]).powi(2)).sum::<f64>().sqrt();
        let parts = ((took - m.wait) / slice).ceil().clamp(1.0, FRAMES as f64) as usize;
        let from = at;
        now += m.wait;
        for n in 1..=parts {
            let to: [f64; 3] = std::array::from_fn(|k| from[k] + (m.to[k] - from[k]) * n as f64 / parts as f64);
            let (volume, bite) = block.sweep(at, to, tool, |k| if !seen[k] { seen[k] = true; fresh.push(k) });
            let dt = (took - m.wait) / parts as f64;
            now += dt; removed += volume; bucket += volume;
            if volume > 0.0 && !m.fast { cutting += dt } else if !m.fast { air += dt }
            recent.push_back((now, volume)); while recent.len() > 1 && recent[0].0 < now - 0.1 { recent.pop_front(); }
            let watts = recent.iter().map(|r| r.1).sum::<f64>() / dt.max(0.1) * force / 1000.0;
            if watts > peak && !m.fast { (peak, peak_line, peak_at) = (watts, m.line, now) }
            if m.fast && bite > 0.05 { tell(m.line, "fast", format!("A fast move goes through the material, {bite:.1} mm deep. The tool would break."), bite, now) }
            else if volume > 0.0 && m.turns <= 0.0 { tell(m.line, "still", "It cuts while the spindle stands still.".into(), 1.0, now) }
            if to[2] < -high - 0.01 && far > 0.0 { let (px, py) = (to[0], to[1]); if px > x - 1.0 && px < x + wide + 1.0 && py > y - 1.0 && py < y + long + 1.0 { tell(m.line, "table", format!("It goes {:.1} mm below the block, into what holds it.", -high - to[2]), -high - to[2], now) } }
            at = to;
            if now >= due || (n == parts && std::ptr::eq(m, p.moves.last().unwrap_or(m))) {
                let mut bytes = Vec::with_capacity(fresh.len() * 4);
                for k in fresh.drain(..) { seen[k] = false; bytes.extend((k as u16).to_le_bytes()); bytes.extend(((-block.top[k] / high * 65535.0).round() as u16).to_le_bytes()); }
                frames.push(json!({"t": (now * 100.0).round() / 100.0, "at": at.map(|v| (v * 1000.0).round() / 1000.0), "line": m.line, "tool": m.tool, "fast": m.fast, "turns": m.turns, "watts": (bucket / slice * force / 1000.0).round(), "cut": packed(&bytes)}));
                bucket = 0.0;
                while due <= now { due += slice }
            }
        }
        at = m.to;
    }
    if peak > limit { tell(peak_line, "power", format!("It needs about {:.1} kW, and the spindle has {:.1} kW.", peak / 1000.0, limit / 1000.0), peak, peak_at) }
    if let Some(t) = job["travel"].as_array() { for k in 0..3 { if let Some(t) = t.get(k).and_then(Value::as_f64) { let span = all_hi[k] - all_lo[k]; if span > t { tell(0, ["x", "y", "z"][k], format!("It moves {span:.0} mm along {}, and the machine only reaches {t:.0} mm.", ["X", "Y", "Z"][k]), span, 0.0) } } } }
    for (line, why) in &p.wrong { tell(*line, "read", why.clone(), 0.0, 0.0) }
    let mut wrong: Vec<Value> = found.iter().map(|((line, kind), (says, _, t))| json!({"line": line, "kind": kind, "says": says, "t": t})).collect();
    let count = wrong.len();
    wrong.truncate(200);
    let mut tools = Map::new();
    for (n, t) in &p.tools { if p.moves.iter().any(|m| m.tool == *n) { tools.insert(n.to_string(), json!({"wide": t.wide, "ball": t.ball, "known": t.known})); } }
    Ok(json!({"block": [x, y, wide, long, high], "guessed": size(2).is_none(), "cell": cell, "nx": nx, "ny": ny, "frames": frames, "seconds": total, "cutting": cutting, "air": air, "moves": p.moves.len(), "lines": text.lines().count(), "removed": removed / 1000.0, "peak": peak, "peak_line": peak_line, "power": limit, "tools": tools, "wrong": wrong, "found": count, "unread": p.unread, "gap": (slice * 1e6) as u64}))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn cut(text: &str, more: Value) -> Value { let mut j = json!({"text": text, "block": [0, 0, 100, 50, 20], "tools": {"1": {"wide": 10}}}); for (k, v) in more.as_object().into_iter().flatten() { j[k] = v.clone() } run(&j).unwrap() }
    fn near(a: &Value, b: f64, by: f64) { let a = a.as_f64().unwrap(); assert!((a - b).abs() <= by, "{a} isn't {b}") }
    fn kinds(v: &Value) -> Vec<String> { v["wrong"].as_array().unwrap().iter().map(|w| format!("{}{}", w["kind"].as_str().unwrap(), w["line"])).collect() }

    #[test]
    fn a_slot_takes_away_its_own_volume() {
        // 60 mm long, 10 wide with round ends, 4 deep
        let v = cut("G21 G90 T1 M6\nS8000 M3\nG0 X20 Y25 Z5\nG1 Z-4 F200\nG1 X80 F1000\nG0 Z5\nM30", json!({}));
        near(&v["removed"], (600.0 + std::f64::consts::PI * 25.0) * 4.0 / 1000.0, 0.28 * 70.0 * 4.0 / 1000.0); // Right to within one row of squares
        assert_eq!(kinds(&v), Vec::<String>::new());
    }
    #[test]
    fn a_line_that_could_mean_two_things_is_never_accepted() {
        for (odd, why) in [("G0 X20 (up (well) Z5) Z-9", "nested comment"), ("G0 X20 (up", "open comment"), ("G0 X20) Z5", "stray end"), ("/G0 Z50", "skipped line"), ("G0 X20 X90", "twice"), ("G65 P9000", "macro"), ("G10 L2 P1 Z-20", "moves the zero"),
            ("G52 Z-20", "shifts the zero"), ("G55", "second zero"), ("M6000", "unknown M"), ("G0 W-30", "unknown axis"), ("O100 CALL", "subroutine"), ("%A G0 Z-9", "text after %"), ("G0 G1 X9", "two moves"), ("G81 X9 Z-2 R2 L4 F100", "repeats"), ("#1=5", "variable")] {
            let v = cut(&format!("G21 G90 G54 T1 M6\nS8000 M3\nG0 X20 Y25 Z5\n{odd}\nG1 Z-4 F200\nM30"), json!({}));
            assert!(v["found"].as_u64().unwrap() > 0 && v["wrong"][0]["line"] == 4, "{why}: {}", v["wrong"]);
        }
        let v = cut("%\nO1000 (SLOT)\nN10 G21 G90 G17 G40 G49 G80 G54 (setup; still)\nT1 M6 ; tool\nM19\nS8000 M3\nM8\nG43 H1 G0 X20 Y25 Z5\nG1 Z-4 F200\nG1 X80 F1000\nG0 Z5\nM9\nM5\nG28 G91 Z0\nM30\n%", json!({}));
        assert_eq!(v["found"], 0, "{}", v["wrong"]);
    }
    #[test]
    fn a_ball_leaves_a_round_floor() {
        let v = cut("T1 M6 S8000 M3\nG0 X-20 Y25 Z5\nG1 Z-5 F1000\nX120", json!({"tools": {"1": {"wide": 10, "ball": true}}}));
        near(&v["removed"], std::f64::consts::PI * 25.0 / 2.0 * 100.0 / 1000.0, 0.05);
    }
    #[test]
    fn both_ways_to_write_an_arc_agree() {
        let (a, b) = (cut("T1 M6 S1 M3\nG0 X30 Y25 Z1\nG1 Z-2 F500\nG2 X70 Y25 R20", json!({})), cut("T1 M6 S1 M3\nG0 X30 Y25 Z1\nG1 Z-2 F500\nG2 X70 Y25 I20 J0", json!({})));
        near(&a["removed"], b["removed"].as_f64().unwrap(), 1e-6);
        near(&a["removed"], (std::f64::consts::PI * 20.0 * 10.0 + std::f64::consts::PI * 25.0) * 2.0 / 1000.0, 0.02);
    }
    #[test]
    fn what_would_break_something_is_found_on_its_line() {
        let v = cut("T1 M6 S8000 M3\nG0 X20 Y25 Z5\nG1 Z-4 F200\nG0 X60\nG0 Z5\nM5\nG1 X70 Z-2 F100\nM3\nG1 Z-25 F100", json!({}));
        assert_eq!(kinds(&v), ["fast4", "still7", "table9"]);
        assert_eq!(kinds(&cut("T1 M6 S1 M3\nG0 X0 Y25 Z5\nG1 Z-10 F9000\nX100", json!({"power": 1000}))), ["power4"]);
        assert_eq!(kinds(&cut("T1 M6 S1 M3\nG0 X0 Y25 Z5\nG1 Z-1 F900\nG41 X100", json!({}))), ["read4"]);
    }
    #[test]
    fn the_time_counts_speeding_up_and_slowing_down() {
        // 100 mm at 100 mm/s with 1000 mm/s²: a tenth of a second to start, a tenth to stop, 90 mm between.
        let p = Program { moves: vec![Move { to: [100.0, 0.0, 0.0], fast: false, feed: 6000.0, line: 1, tool: 1, turns: 1.0, wait: 0.0 }], start: [0.0; 3], tools: BTreeMap::new(), wrong: vec![], unread: BTreeMap::new() };
        assert!((times(&p, 6000.0, 1000.0)[0] - 1.1).abs() < 1e-9);
        // Two halves of a straight line take as long as the whole.
        let half = |x| Move { to: [x, 0.0, 0.0], ..p.moves[0] };
        let q = Program { moves: vec![half(50.0), half(100.0)], ..p };
        assert!((times(&q, 6000.0, 1000.0).iter().sum::<f64>() - 1.1).abs() < 1e-6);
    }
    #[test]
    fn inches_steps_and_drilling_are_understood() {
        let v = cut("G20 G91 T1 M6 S1 M3\nG0 X1 Y1 Z-1.9\nG90 G81 X1 Y1 Z-0.1 R0.1 F10\nX2\nG80", json!({}));
        near(&v["removed"], 2.0 * std::f64::consts::PI * 25.0 * 2.54 / 1000.0, 0.02);
        assert_eq!(named("(T12 D=6.35 CR=0. - FLAT END MILL)").unwrap(), (12, Tool { wide: 6.35, ball: false, known: true }));
    }
    #[test]
    fn nonsense_is_refused_and_never_hangs() {
        for t in ["", "hello", "G1", "#1=5\nG0 X#1", "G1 X1 F0", "G83 Z-1 R0 Q0 F1\nX1", "G2 X1 Y1 R0.1 F5", "G1 X1e9 F1"] { let _ = run(&json!({"text": t})); }
        assert!(run(&json!({"text": "G0 X1"})).is_err());
    }
}

//! What is in a chip's program, and why it crashed.
//!
//! Reads the ELF file that a compiler leaves: how much flash and memory it takes, what takes the most, and which function and
//! line an address belongs to. For a crash on an Arm Cortex-M it reads the fault registers as the ARMv7-M manual defines them
//! (B3.2.15 to B3.2.18) and finds the frame that the processor put on the stack. Every read is checked, since the file may be
//! damaged.

use serde_json::{Value, json};
use std::collections::HashSet;

const SHORT: &str = "This program file is damaged.";
const LARGEST: u64 = 256 << 20;

struct Bytes<'a> { all: &'a [u8], at: usize }

impl<'a> Bytes<'a> {
    fn new(all: &'a [u8], at: usize) -> Self { Bytes { all, at } }
    fn take(&mut self, n: usize) -> Result<&'a [u8], String> {
        let end = self.at.checked_add(n).ok_or(SHORT)?;
        let out = self.all.get(self.at..end).ok_or(SHORT)?;
        self.at = end;
        Ok(out)
    }
    fn number(&mut self, n: usize) -> Result<u64, String> {
        Ok(self.take(n)?.iter().rev().fold(0, |all, b| all << 8 | u64::from(*b)))
    }
    fn u8(&mut self) -> Result<u8, String> { Ok(self.take(1)?[0]) }
    fn u16(&mut self) -> Result<u16, String> { Ok(self.number(2)? as u16) }
    fn u32(&mut self) -> Result<u32, String> { Ok(self.number(4)? as u32) }
    /// A name, as a part of the file itself. A file can point at one long name a million times, so copies are made only of what is shown.
    fn text(&mut self) -> Result<&'a [u8], String> {
        let rest = self.all.get(self.at..).ok_or(SHORT)?;
        let end = rest.iter().position(|b| *b == 0).ok_or(SHORT)?;
        self.at += end + 1;
        Ok(&rest[..end])
    }
    /// LEB128, unsigned.
    fn count(&mut self) -> Result<u64, String> {
        let mut out = 0u64;
        for shift in (0..64).step_by(7) {
            let b = self.u8()?;
            out |= u64::from(b & 0x7f) << shift;
            if b & 0x80 == 0 { return Ok(out); }
        }
        Err(SHORT.into())
    }
    /// LEB128, signed.
    fn signed(&mut self) -> Result<i64, String> {
        let mut out = 0i64;
        for shift in (0..64).step_by(7) {
            let b = self.u8()?;
            out |= i64::from(b & 0x7f) << shift;
            if b & 0x80 == 0 {
                return Ok(if b & 0x40 != 0 && shift + 7 < 64 { out | -1i64 << (shift + 7) } else { out });
            }
        }
        Err(SHORT.into())
    }
}

/// A name to show. C++ names can be very long.
fn shown(name: &[u8]) -> String { String::from_utf8_lossy(&name[..name.len().min(400)]).into_owned() }

struct Section<'a> { name: &'a [u8], kind: u32, flags: u32, address: u32, start: u32, size: u32, link: u32 }
struct Symbol<'a> { name: &'a [u8], address: u32, size: u32, function: bool }

pub struct Program<'a> { all: &'a [u8], arm: bool, sections: Vec<Section<'a>>, symbols: Vec<Symbol<'a>>, loads: Vec<(u32, u32, u32)> }

impl<'a> Program<'a> {
    pub fn read(all: &'a [u8]) -> Result<Self, String> {
        if all.get(..4) != Some(b"\x7fELF") { return Err("This isn't a program for a chip. Pick the .elf file that the build leaves.".into()); }
        if all.get(4..6) != Some(&[1, 1]) { return Err("This program is for a 64-bit or big-endian processor. Boards reads 32-bit chips.".into()); }
        let mut head = Bytes::new(all, 18);
        let machine = head.u16()?;
        if machine != 40 && machine != 243 { return Err("This program is for another kind of processor. Boards reads Arm and RISC-V chips.".into()); }
        head.at = 28;
        let (programs, sections) = (head.u32()?, head.u32()?);
        head.at = 42;
        let (program_size, program_count, size, count, names) = (head.u16()?, head.u16()?, head.u16()?, head.u16()?, head.u16()?);
        let mut loads = Vec::new();
        for i in 0..usize::from(program_count) {
            let mut p = Bytes::new(all, programs as usize + i * usize::from(program_size));
            let kind = p.u32()?;
            let (offset, _, physical, length) = (p.u32()?, p.u32()?, p.u32()?, p.u32()?);
            if kind == 1 && length > 0 { loads.push((offset, physical, length)); }
        }
        let mut found = Vec::new();
        for i in 0..usize::from(count) {
            let mut s = Bytes::new(all, sections as usize + i * usize::from(size));
            let name = s.u32()?;
            found.push((name, Section { name: &[], kind: s.u32()?, flags: s.u32()?, address: s.u32()?, start: s.u32()?, size: s.u32()?, link: s.u32()? }));
        }
        let table = found.get(usize::from(names)).map_or(0, |(_, s)| s.start as usize);
        let sections = found.into_iter().map(|(name, s)| Ok(Section { name: Bytes::new(all, table + name as usize).text()?, ..s })).collect::<Result<Vec<_>, String>>()?;
        let mut out = Program { all, arm: machine == 40, sections, symbols: Vec::new(), loads };
        out.symbols = out.names()?;
        Ok(out)
    }

    fn names(&self) -> Result<Vec<Symbol<'a>>, String> {
        let mut out = Vec::new();
        for table in self.sections.iter().filter(|s| s.kind == 2) {
            let text = self.sections.get(table.link as usize).ok_or(SHORT)?.start as usize;
            for i in 0..table.size as usize / 16 {
                let mut s = Bytes::new(self.all, table.start as usize + i * 16);
                let (name, address, size, info) = (s.u32()?, s.u32()?, s.u32()?, s.u8()?);
                let function = info & 15 == 2;
                if (function || info & 15 == 1) && size > 0 {
                    // The lowest bit of an Arm function says "Thumb". It isn't part of the address.
                    let address = if function && self.arm { address & !1 } else { address };
                    out.push(Symbol { name: Bytes::new(self.all, text + name as usize).text()?, address, size, function });
                }
            }
        }
        out.sort_by_key(|s| (s.address, u32::MAX - s.size));
        Ok(out)
    }

    fn section(&self, name: &str) -> Option<&'a [u8]> {
        let s = self.sections.iter().find(|s| s.name == name.as_bytes() && s.kind != 8)?;
        self.all.get(s.start as usize..(s.start as usize).checked_add(s.size as usize)?)
    }

    /// Code that is really in the program, so that an address can be told from noise.
    fn code(&self, address: u32) -> bool {
        self.sections.iter().any(|s| s.flags & 6 == 6 && address >= s.address && address - s.address < s.size)
    }

    fn place(&self, address: u32) -> Value {
        let address = if self.arm { address & !1 } else { address };
        let inside = self.symbols.iter().rev().find(|s| s.function && s.address <= address && address - s.address < s.size);
        // A damaged line table costs only the line.
        let line = self.line(address).ok().flatten();
        json!({"address": format!("0x{address:08x}"), "function": inside.map(|s| shown(s.name)), "offset": inside.map(|s| address - s.address),
               "file": line.as_ref().map(|(f, _)| f), "line": line.map(|(_, n)| n)})
    }

    /// What gets written to the chip, as addresses and sizes. A section may run at one address and be stored at another.
    fn stored(&self) -> Vec<(u32, u32)> {
        let mut out: Vec<(u32, u32)> = self.sections.iter().filter(|s| s.flags & 2 != 0 && s.kind != 8 && s.size > 0).filter_map(|s| {
            let (offset, physical, _) = self.loads.iter().find(|(offset, _, length)| s.start >= *offset && s.start - offset < *length)?;
            Some((physical.checked_add(s.start - offset)?, s.size))
        }).collect();
        out.sort_unstable();
        out
    }

    /// How much it takes, and what takes the most.
    pub fn view(&self) -> Value {
        let mut parts = Vec::new();
        let (mut flash, mut ram) = (0u64, 0u64);
        for s in self.sections.iter().filter(|s| s.flags & 2 != 0 && s.size > 0) {
            let stored = s.kind != 8;
            // Values that a program changes are kept in flash and copied to memory at the start, so they count twice.
            let held = s.flags & 1 != 0 || s.address >= 0x2000_0000 && self.arm;
            if stored { flash += u64::from(s.size); }
            if held { ram += u64::from(s.size); }
            parts.push(json!({"name": shown(s.name), "address": format!("0x{:08x}", s.address), "size": s.size, "flash": stored, "ram": held}));
        }
        let mut seen = HashSet::new();
        let mut largest: Vec<&Symbol> = self.symbols.iter().filter(|s| seen.insert(s.address)).collect();
        largest.sort_by_key(|s| u32::MAX - s.size);
        let largest: Vec<Value> = largest.iter().take(15).map(|s| json!({"name": shown(s.name), "size": s.size, "kind": if s.function { "Code" } else { "Data" }})).collect();
        json!({"processor": if self.arm { "Arm" } else { "RISC-V" }, "flash": flash, "ram": ram, "parts": parts, "largest": largest,
               "loads": self.stored(), "lines": self.section(".debug_line").is_some()})
    }

    /// The file and line of an address, from the table that the compiler left (DWARF 2 to 5).
    fn line(&self, address: u32) -> Result<Option<(String, u64)>, String> {
        let Some(table) = self.section(".debug_line") else { return Ok(None) };
        let mut at = 0;
        while at < table.len() {
            let mut b = Bytes::new(table, at);
            let length = b.u32()?;
            if length >= 0xffff_fff0 { return Err(SHORT.into()); }
            let end = b.at.checked_add(length as usize).filter(|e| *e <= table.len()).ok_or(SHORT)?;
            if let Some(found) = self.unit(Bytes::new(&table[..end], b.at), address)? { return Ok(Some(found)); }
            at = end;
        }
        Ok(None)
    }

    fn unit(&self, mut b: Bytes<'a>, address: u32) -> Result<Option<(String, u64)>, String> {
        let version = b.u16()?;
        if !(2..=5).contains(&version) { return Ok(None); }
        if version == 5 { b.take(2)?; }
        let skip = b.u32()? as usize;
        let rows = b.at.checked_add(skip).ok_or(SHORT)?;
        let step = u64::from(b.u8()?);
        if version >= 4 { b.u8()?; }
        b.u8()?;
        let (base, range, first) = (i64::from(b.u8()? as i8), b.u8()?, b.u8()?);
        if range == 0 || first == 0 { return Err(SHORT.into()); }
        let operands = b.take(usize::from(first) - 1)?.to_vec();
        let mut files: Vec<&[u8]> = Vec::new();
        if version == 5 {
            self.entries(&mut b)?;
            files = self.entries(&mut b)?;
        } else {
            while !b.text()?.is_empty() {}
            files.push(&[]);  // Files count from 1 before DWARF 5.
            loop {
                let name = b.text()?;
                if name.is_empty() { break; }
                for _ in 0..3 { b.count()?; }
                files.push(name);
            }
        }
        b.at = rows;
        let (mut here, mut file, mut line) = (0u64, 1u64, 1i64);
        let mut before: Option<(u64, u64, i64)> = None;
        let wanted = u64::from(address);
        let name = |(_, file, line): (u64, u64, i64)| files.get(file as usize).map(|f| (shown(f), line.max(0) as u64));
        while b.at < b.all.len() {
            let op = b.u8()?;
            let mut row = false;
            let mut last = false;
            if op >= first {
                let n = op - first;
                here = here.wrapping_add(step * u64::from(n / range));
                line = line.wrapping_add(base + i64::from(n % range));
                row = true;
            } else {
                match op {
                    0 => {
                        let size = b.count()? as usize;
                        let next = b.at.checked_add(size).ok_or(SHORT)?;
                        if size > 0 {
                            match b.u8()? { 1 => (row, last) = (true, true), 2 => here = b.number((size - 1).min(8))?, _ => {} }
                        }
                        b.at = next;
                    }
                    1 => row = true,
                    2 => here = here.wrapping_add(step.wrapping_mul(b.count()?)),
                    3 => line = line.wrapping_add(b.signed()?),
                    4 => file = b.count()?,
                    8 => here = here.wrapping_add(step * u64::from((255 - first) / range)),
                    9 => here = here.wrapping_add(u64::from(b.u16()?)),
                    _ => for _ in 0..operands[usize::from(op) - 1] { b.count()?; },
                }
            }
            if row {
                if let Some(held) = before.filter(|held| held.0 <= wanted && wanted < here) { return Ok(name(held)); }
                before = Some((here, file, line));
            }
            if last { (here, file, line, before) = (0, 1, 1, None); }
        }
        Ok(None)
    }

    /// The names in a DWARF 5 list of folders or files.
    fn entries(&self, b: &mut Bytes<'a>) -> Result<Vec<&'a [u8]>, String> {
        let forms = (0..b.u8()?).map(|_| Ok((b.count()?, b.count()?))).collect::<Result<Vec<_>, String>>()?;
        let count = b.count()?;
        let mut out = Vec::new();
        if forms.is_empty() { return Ok(out); }
        for _ in 0..count {
            let mut name: &[u8] = &[];
            for &(what, form) in &forms {
                let mut text: &[u8] = &[];
                match form {
                    0x08 => text = b.text()?,
                    0x0e | 0x1f => {
                        let at = b.u32()? as usize;
                        let from = self.section(if form == 0x1f { ".debug_line_str" } else { ".debug_str" }).ok_or(SHORT)?;
                        text = Bytes::new(from, at).text()?;
                    }
                    0x0b => { b.u8()?; }
                    0x05 => { b.u16()?; }
                    0x06 => { b.u32()?; }
                    0x0f => { b.count()?; }
                    0x1e => { b.take(16)?; }
                    0x09 => { let n = b.count()? as usize; b.take(n)?; }
                    _ => return Err(SHORT.into()),
                }
                if what == 1 { name = text; }
            }
            out.push(name);
        }
        Ok(out)
    }

    /// Why it crashed, from registers in whatever text they were printed.
    pub fn crash(&self, text: &str) -> Result<Value, String> {
        if !self.arm { return Err("A crash can be explained for Arm Cortex-M chips only.".into()); }
        let named = |names: &[&str]| names.iter().find_map(|n| register(text, n));
        let faults = named(&["CFSR"]).or_else(|| memory(text, 0xe000_ed28));
        let hard = named(&["HFSR"]).or_else(|| memory(text, 0xe000_ed2c));
        let bad = |v: Option<u32>, bit: u32| faults.filter(|f| f >> bit & 1 == 1).and(v);
        let at = bad(named(&["MMFAR", "MMAR"]).or_else(|| memory(text, 0xe000_ed34)), 7).or_else(|| bad(named(&["BFAR"]).or_else(|| memory(text, 0xe000_ed38)), 15));
        let frame = self.frame(text);
        // Without the frame, the registers count only if they aren't those of the fault handler itself.
        let returning = |v: u32| v >= 0xffff_ff00;
        let lr = named(&["LR", "R14(LR)", "R14"]);
        let own = named(&["PC", "R15(PC)", "R15"]).filter(|_| !lr.is_some_and(returning));
        let pc = frame.map(|f| f.0).or(own);
        let from = frame.map(|f| f.1).or(lr).filter(|v| !returning(*v));
        if faults.is_none() && pc.is_none() { return Err("No CFSR or PC register was found in this text. Print them in your fault handler, or let J-Link read them.".into()); }
        let causes: Vec<Value> = CAUSES.iter().filter(|(bit, ..)| faults.unwrap_or(0) >> bit & 1 == 1).map(|(_, name, says, fix)| json!({"name": name, "says": says, "fix": fix})).collect();
        // A jump to nothing leaves no code at the PC. The return address then says who jumped.
        Ok(json!({
            "causes": causes, "pc": pc.map(|v| self.place(v)), "inside": pc.is_some_and(|v| self.code(v & !1)), "from": from.map(|v| self.place((v & !1).saturating_sub(2))),
            "address": at.map(|v| format!("0x{v:08x}")), "near_zero": at.is_some_and(|v| v < 0x1000), "vector": hard.is_some_and(|v| v & 2 != 0), "escalated": hard.is_some_and(|v| v >> 30 & 1 == 1),
            "faults": faults.map(|v| format!("0x{v:08x}")), "frame": frame.is_some(),
        }))
    }

    /// R0 to R3, R12, LR, PC and xPSR, as the processor puts them on the stack. A handler may have put more on top, so look down.
    fn frame(&self, text: &str) -> Option<(u32, u32)> {
        let start = text.find("STACK")?;
        let words: Vec<u32> = dump(&text[start..]).into_iter().map(|(_, v)| v).collect();
        words.windows(8).find(|w| w[7] >> 24 & 1 == 1 && w[7] & 0x00f0_0000 == 0 && w[7] & 0x1ff < 256 && (w[5] >= 0xffff_ff00 || self.code(w[5] & !1) && w[5] & 1 == 1) && self.code(w[6] & !1)).map(|w| (w[6], w[5]))
    }
}

/// Bits of the Configurable Fault Status Register: what it means and where to look first.
const CAUSES: [(u32, &str, &str, &str); 17] = [
    (0, "IACCVIOL", "It tried to run code from memory where that isn't allowed.", "Look for a function pointer that is wrong, or an array written past its end."),
    (1, "DACCVIOL", "It read or wrote memory it may not touch.", "Look at the pointer on this line. It may be empty or already freed."),
    (3, "MUNSTKERR", "The stack was damaged when an interrupt returned.", "Give the task or the main stack more room, and look for arrays written past their end."),
    (4, "MSTKERR", "The stack ran into memory it may not touch.", "The stack is too small. Make it larger, or move large arrays out of functions."),
    (5, "MLSPERR", "The stack ran out while saving floating point registers.", "Give the stack more room. Floating point in an interrupt takes 136 bytes more."),
    (8, "IBUSERR", "It jumped to an address where there is no memory.", "Look for a function pointer that was never set."),
    (9, "PRECISERR", "It read or wrote an address where nothing answers.", "Look at the pointer on this line, or turn on the peripheral's clock before you use it."),
    (10, "IMPRECISERR", "An earlier write went to an address where nothing answers.", "The place shown is a little too late. Set DISDEFWBUF in ACTLR for a test and run it again to find the exact line."),
    (11, "UNSTKERR", "The stack pointed at no memory when an interrupt returned.", "The stack pointer was overwritten. Look for arrays in functions written past their end."),
    (12, "STKERR", "The stack ran past the end of memory.", "The stack is too small. Make it larger, or look for a function that calls itself."),
    (13, "LSPERR", "The stack ran out while saving floating point registers.", "Give the stack more room."),
    (16, "UNDEFINSTR", "It came to bytes that aren't an instruction.", "The program may be built for another core, or the code was overwritten."),
    (17, "INVSTATE", "It jumped to an address that isn't Thumb code.", "Look for a function pointer that is empty, or an interrupt without a handler."),
    (18, "INVPC", "It returned from an interrupt with a wrong value.", "Look for a stack that was overwritten, or a task switch that went wrong."),
    (19, "NOCP", "It used the floating point unit while that was off.", "Turn it on at the start: set CP10 and CP11 in CPACR."),
    (24, "UNALIGNED", "It read a number from an address that isn't aligned.", "Look for a cast from a byte pointer. Use memcpy instead."),
    (25, "DIVBYZERO", "It divided by zero.", "Check the divisor before this line."),
];

fn hex(text: &str) -> Option<u32> {
    let text = text.strip_prefix("0x").or(text.strip_prefix("0X")).unwrap_or(text);
    let digits: String = text.chars().take_while(char::is_ascii_hexdigit).collect();
    if digits.is_empty() || digits.len() > 8 { None } else { u32::from_str_radix(&digits, 16).ok() }
}

/// "CFSR = 0x00000400", "PC: 080001A4" and "R14(LR) = FFFFFFF9" all count.
fn register(text: &str, name: &str) -> Option<u32> {
    let upper = text.to_ascii_uppercase();
    upper.match_indices(name).find_map(|(at, _)| {
        if upper[..at].chars().next_back().is_some_and(|c| c.is_ascii_alphanumeric() || c == '_') { return None; }
        let rest = upper[at + name.len()..].trim_start();
        let rest = rest.strip_prefix(['=', ':'])?.trim_start();
        hex(rest)
    })
}

/// Lines such as "E000ED28 = 00000400 40000000", which J-Link prints for mem32.
fn dump(text: &str) -> Vec<(u32, u32)> {
    text.lines().filter_map(|line| line.split_once('=')).filter_map(|(at, words)| Some((hex(at.trim()).filter(|_| at.trim().len() == 8)?, words)))
        .flat_map(|(at, words)| words.split_whitespace().map_while(|w| if w.len() == 8 { hex(w) } else { None }).zip(0u32..).map(move |(v, i)| (at.wrapping_add(4 * i), v)).collect::<Vec<_>>()).collect()
}

fn memory(text: &str, address: u32) -> Option<u32> { dump(text).into_iter().find(|(at, _)| *at == address).map(|(_, v)| v) }

pub fn look(given: &Value) -> Result<Value, String> {
    let path = given["file"].as_str().ok_or("Pick a program file.")?;
    if std::fs::metadata(path).map_err(|_| "The program file isn't there.")?.len() > LARGEST { return Err("This program file is over 256 MB.".into()); }
    let all = std::fs::read(path).map_err(|e| format!("The program file can't be read: {e}"))?;
    let program = Program::read(&all)?;
    match given["crash"].as_str() {
        Some(text) => program.crash(text),
        None => Ok(program.view()),
    }
}

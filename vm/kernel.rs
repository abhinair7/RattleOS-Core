#![no_std]
#![no_main]
use core::{
    arch::asm,
    mem::transmute,
    panic::PanicInfo,
    ptr::{null_mut, write_volatile},
};
include!("../.build/vm/sys_gate.rs");
include!("../.build/vm/mmu.rs");

#[panic_handler]
fn panic(_: &PanicInfo) -> ! {
    log(b"PANIC\n");
    loop {
        core::hint::spin_loop()
    }
}
fn log(bytes: &[u8]) {
    for &c in bytes {
        unsafe { asm!("out dx, al",in("dx") 0xe9u16,in("al") c) }
    }
}
unsafe fn input(port: u16) -> u8 {
    let v: u8;
    asm!("in al, dx",in("dx") port,out("al") v);
    v
}

#[repr(C)]
struct Info {
    version: u32,
    w: u32,
    h: u32,
    format: u32,
    mask: [u32; 4],
    stride: u32,
}
#[repr(C)]
struct Mode {
    max: u32,
    id: u32,
    info: *const Info,
    size: usize,
    base: usize,
    bytes: usize,
}
#[repr(C)]
struct Gop {
    functions: [usize; 3],
    mode: *const Mode,
}
#[repr(C, align(8))]
struct Buffer([u8; 131072]);
static mut MAP: Buffer = Buffer([0; 131072]);
const SCREEN: usize = 1024 * 768;
static mut BACK: [u32; SCREEN] = [0; SCREEN];
struct Display {
    base: *mut u32,
    stride: usize,
    w: usize,
    h: usize,
    rgb: bool,
}
type Locate = unsafe extern "efiapi" fn(*const u32, usize, *mut *mut Gop) -> usize;
type GetMap =
    unsafe extern "efiapi" fn(*mut usize, *mut Buffer, *mut usize, *mut usize, *mut u32) -> usize;
type Exit = unsafe extern "efiapi" fn(usize, usize) -> usize;
#[no_mangle]
pub unsafe extern "efiapi" fn efi_main(handle: usize, table: *const usize) -> usize {
    log(b"RattleOS UEFI\n");
    let bs = *table.add(12) as *const usize;
    let locate: Locate = transmute(*bs.add(3 + 37));
    let get: GetMap = transmute(*bs.add(3 + 4));
    let exit: Exit = transmute(*bs.add(3 + 26));
    let mut gop = null_mut();
    let guid = [0x9042a9deu32, 0x4a3823dc, 0xde7afb96, 0x6a5180d0];
    if locate(guid.as_ptr(), 0, &mut gop) != 0 {
        log(b"GOP missing\n");
        return 3;
    }
    let m = &*(*gop).mode;
    let i = &*m.info;
    let (w, h, stride) = (i.w as usize, i.h as usize, i.stride as usize);
    if i.format > 1
        || m.base == 0
        || w < 640
        || h < 480
        || stride < w
        || stride > 16384
        || h > 16384
        || stride * h > m.bytes / 4
    {
        log(b"GOP invalid\n");
        return 3;
    }
    let display = Display {
        base: m.base as *mut u32,
        w,
        h,
        stride,
        rgb: i.format == 0,
    };
    for _ in 0..2 {
        let (mut size, mut key, mut desc, mut ver) = (131072, 0, 0, 0);
        if get(&mut size, &raw mut MAP, &mut key, &mut desc, &mut ver) != 0 {
            return 2;
        }
        if exit(handle, key) == 0 {
            asm!("cli");
            log(b"EXIT_BOOT_SERVICES OK\n");
            desktop(display)
        }
    }
    2
}
const FG: u32 = 0xf0f6ff;
const SUB: u32 = 0x9eafc6;
const TEAL: u32 = 0x64e9cf;
const RED: u32 = 0xff8c9a;
const BLUE: u32 = 0x92afff;
const PANEL: u32 = 0x111b31;
fn blend(a: u32, b: u32, k: u32) -> u32 {
    let mut v = 0;
    for shift in [0, 8, 16] {
        v |= ((((a >> shift) & 255) * (255 - k) + ((b >> shift) & 255) * k) / 255) << shift
    }
    v
}
struct Canvas(&'static mut [u32; SCREEN]);
impl Canvas {
    fn rect(&mut self, x: usize, y: usize, w: usize, h: usize, c: u32) {
        for j in y..(y + h).min(768) {
            self.0[j * 1024 + x..j * 1024 + (x + w).min(1024)].fill(c)
        }
    }
    fn tile(&mut self, x: usize, y: usize, w: usize, h: usize, c: u32) {
        for j in 0..h {
            let d = match j.min(h - j - 1) {
                0 => 8,
                1 => 5,
                2 => 4,
                3 => 3,
                4 => 2,
                5..=7 => 1,
                _ => 0,
            };
            self.rect(x + d, y + j, w - 2 * d, 1, c)
        }
    }
    fn text(&mut self, x: usize, y: usize, s: &str, c: u32, big: bool) {
        let (w, h, f): (usize, usize, &[u8]) = if big {
            (18, 39, include_bytes!("../.build/vm/font29"))
        } else {
            (10, 22, include_bytes!("../.build/vm/font16"))
        };
        for (n, ch) in s.bytes().enumerate() {
            if !(32..127).contains(&ch) || x + (n + 1) * w > 1024 || y + h > 768 {
                continue;
            }
            for j in 0..h {
                for k in 0..w {
                    let alpha = f[((ch - 32) as usize * h + j) * w + k] as u32;
                    let pos = (y + j) * 1024 + x + n * w + k;
                    self.0[pos] = blend(self.0[pos], c, alpha)
                }
            }
        }
    }
    fn label(&mut self, x: usize, y: usize, s: &str, c: u32) {
        self.text(x, y, s, c, false)
    }
    fn paint(&self, d: &Display) {
        for y in 0..d.h {
            for x in 0..d.w {
                let mut v = self.0[(y * 768 / d.h) * 1024 + x * 1024 / d.w];
                if d.rgb {
                    v = (v & 0xff00) | ((v & 255) << 16) | (v >> 16)
                }
                unsafe { write_volatile(d.base.add(y * d.stride + x), v) }
            }
        }
    }
}
struct State {
    page: usize,
    bits: [u64; 3],
    calls: usize,
    result: u64,
    slot: usize,
    resident: [bool; 16],
    frames: [[u8; 4096]; 16],
    swap: [[u8; 4096]; 16],
}
impl State {
    fn key(&mut self, code: u8) {
        match code {
            2..=4 => self.page = (code - 2) as usize,
            0xf => self.page = (self.page + 1) % 3,
            0x13 | 0x1e | 0x19 if self.page == 0 => {
                let i = match code {
                    0x13 => 0,
                    0x1e => 1,
                    _ => 2,
                };
                self.bits[i] ^= 1;
                self.result = 0
            }
            0x1c if self.page == 0 => {
                let [right, active, human] = self.bits;
                let grant = approve_call(human, 1, 1, 1, 1, 2);
                self.bits[2] = 0;
                let allow = sys_mcp_call(3, 1, 1, right, active, grant, 128, 4096);
                self.calls = self.calls.saturating_add(1);
                self.result = if allow == 1 {
                    log(b"GATE ALLOW\n");
                    1
                } else {
                    log(b"GATE DENY\n");
                    2
                };
            }
            0x4b if self.page == 1 => self.slot = (self.slot + 15) % 16,
            0x4d if self.page == 1 => self.slot = (self.slot + 1) % 16,
            0x39 if self.page == 1 => {
                let k = self.slot;
                if self.resident[k] {
                    if evict_context_page(1, 0, 1, 1, 1, 1, 1) == 2 {
                        self.swap[k].copy_from_slice(&self.frames[k]);
                        self.frames[k].fill(0);
                        self.resident[k] = finish_page_transfer(2, 1, 1, 1, 1, 1) != 3;
                        log(b"PAGE EVICT\n");
                    }
                } else if sys_context_page(k as u64, 16, 3, 1, 1, 1, 1, 1) == 4 {
                    self.frames[k].copy_from_slice(&self.swap[k]);
                    self.resident[k] = finish_page_transfer(4, 1, 1, 1, 1, 1) == 1;
                    assert!(self.frames[k].iter().all(|b| *b == k as u8 + 1));
                    self.swap[k].fill(0);
                    log(b"PAGE RESTORE OK\n");
                }
            }
            _ => {}
        }
    }
    fn render(&self, b: &mut Canvas, d: &Display) {
        for y in 0..768 {
            b.rect(0, y, 1024, 1, blend(0x061121, 0x204078, (y / 4) as u32));
        }
        for k in 0..90 {
            for x in 0..1024 {
                let t = (x + k * 5) % 640;
                let z = t.min(640 - t) as i32 - 160;
                let y = 30 + k * 8 + ((z * z) / 220) as usize;
                if y < 768 {
                    b.0[y * 1024 + x] = blend(0x12435d, 0x655bbe, k as u32 * 2)
                }
            }
        }
        b.rect(0, 0, 1024, 62, 0x0a1022);
        b.text(40, 10, "RattleOS", FG, true);
        b.label(238, 20, "CORE   /   x86-64", SUB);
        b.label(732, 20, "OFFLINE  /  NO AI SERVICE", TEAL);
        b.tile(38, 124, 948, 526, PANEL);
        b.tile(52, 138, 225, 498, 0x182640);
        b.label(74, 169, "WORKSPACE", SUB);
        for (n, name) in ["1  Syscall gate", "2  Context MMU", "3  Machine"]
            .iter()
            .enumerate()
        {
            if n == self.page {
                b.tile(64, 213 + n * 63, 201, 49, 0x334b77)
            }
            b.label(
                78,
                226 + n * 63,
                name,
                if n == self.page { FG } else { SUB },
            );
        }
        b.label(75, 532, "RATTLE SOURCE", TEAL);
        b.label(75, 564, "Rust projection", FG);
        b.label(75, 590, "Bare metal VM", SUB);
        match self.page {
            0 => {
                b.text(316, 163, "Capability gate", FG, true);
                b.label(317, 218, "sys_gate.rt   /   sys_mcp_call", BLUE);
                for (i, name) in [
                    "R    Tool right",
                    "A    Live capability",
                    "P    One-use approval",
                ]
                .iter()
                .enumerate()
                {
                    b.label(318, 281 + i * 57, name, FG);
                    let yes = self.bits[i] == 1;
                    b.tile(
                        823,
                        273 + i * 57,
                        95,
                        36,
                        if yes { 0x155248 } else { 0x442636 },
                    );
                    b.label(
                        855,
                        280 + i * 57,
                        if yes { "ON" } else { "OFF" },
                        if yes { TEAL } else { RED },
                    );
                }
                b.rect(316, 461, 601, 1, 0x3c506b);
                b.text(
                    317,
                    486,
                    match self.result {
                        1 => "Allowed once",
                        2 => "Denied",
                        _ => "Ready",
                    },
                    match self.result {
                        1 => TEAL,
                        2 => RED,
                        _ => FG,
                    },
                    true,
                );
                b.label(
                    317,
                    547,
                    "Enter   Check local request and consume approval",
                    SUB,
                );
                b.label(317, 580, "No external tool is attached to this guest.", SUB);
            }
            1 => {
                b.text(316, 163, "Context memory", FG, true);
                b.label(
                    317,
                    219,
                    "16 frames  /  4 KiB each  /  RAM backing store",
                    BLUE,
                );
                for i in 0..16 {
                    let x = 317 + i % 8 * 76;
                    let y = 282 + i / 8 * 92;
                    if i == self.slot {
                        b.tile(x - 3, y - 3, 68, 76, FG)
                    }
                    b.tile(
                        x,
                        y,
                        62,
                        70,
                        if self.resident[i] { 0x157766 } else { 0x553b89 },
                    );
                    b.label(
                        x + 25,
                        y + 24,
                        [
                            "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "A", "B", "C", "D",
                            "E", "F",
                        ][i],
                        FG,
                    )
                }
                b.label(317, 495, "Resident", TEAL);
                b.label(485, 495, "Swapped", 0xc8a8ff);
                b.label(317, 548, "Left / Right   Select page", FG);
                b.label(317, 581, "Space          Evict or restore page", FG);
            }
            _ => {
                b.text(316, 163, "Machine", FG, true);
                b.label(317, 220, "Boot services exited", TEAL);
                let cpu = core::arch::x86_64::__cpuid_count(7, 0);
                for (j, (k, v)) in [
                    ("Processor", "x86-64"),
                    (
                        "AVX2 feature bit",
                        if cpu.ebx & 32 != 0 {
                            "Present"
                        } else {
                            "Absent"
                        },
                    ),
                    ("Display", "GOP framebuffer"),
                    ("Keyboard", "PS/2 polling"),
                    ("Network", "Disabled"),
                    ("Linux proof scope", "Guest excluded"),
                ]
                .iter()
                .enumerate()
                {
                    b.label(317, 280 + j * 51, k, SUB);
                    b.label(642, 280 + j * 51, v, FG)
                }
            }
        }
        b.tile(266, 694, 492, 44, 0x0a1022);
        b.label(292, 705, "1 / 2 / 3   Switch views     Tab   Cycle", FG);
        b.paint(d);
    }
}
fn desktop(d: Display) -> ! {
    let mut buffer = Canvas(unsafe { &mut *(&raw mut BACK) });
    let mut s = State {
        page: 0,
        bits: [1, 1, 0],
        calls: 0,
        result: 0,
        slot: 0,
        resident: [true; 16],
        frames: [[0; 4096]; 16],
        swap: [[0; 4096]; 16],
    };
    for (i, frame) in s.frames.iter_mut().enumerate() {
        frame.fill(i as u8 + 1)
    }
    // Exercise the actual transitions on startup, then clear the local test state.
    s.key(0x1c);
    assert!(s.result == 2);
    s.key(0x19);
    s.key(0x1c);
    assert!(s.result == 1 && s.bits[2] == 0);
    s.key(0x1c);
    assert!(s.result == 2);
    s.key(3);
    for k in 0..16 {
        s.slot = k;
        s.key(0x39);
        assert!(!s.resident[k] && s.frames[k] == [0; 4096]);
        s.key(0x39);
        assert!(s.resident[k]);
    }
    s.slot = 0;
    s.key(2);
    s.calls = 0;
    s.result = 0;
    log(b"SELFTEST PASS gate=deny,allow,deny frames=16\n");
    s.render(&mut buffer, &d);
    log(b"DESKTOP READY\n");
    loop {
        let status = unsafe { input(0x64) };
        if status & 1 != 0 {
            let code = unsafe { input(0x60) };
            if status & 32 == 0 && code < 128 {
                s.key(code);
                s.render(&mut buffer, &d);
                log(b"FRAME\n")
            }
        }
        for _ in 0..1024 {
            core::hint::spin_loop()
        }
    }
}

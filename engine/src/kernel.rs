//! Asks the Rattle kernel, over its private pipe. No answer counts as no. docs/ABI.md describes the frames.

use std::io::{Read, Write};
use std::path::Path;
use std::process::{Child, Command, Stdio};

const MAGIC: u32 = 0x3153_4F52;
const MAY: u64 = 26; // sys_mcp_call

pub struct Kernel {
    child: Child,
    boot: u64,
    count: u128,
}

impl Kernel {
    pub fn start(program: &Path) -> Result<Kernel, String> {
        let mut seed = [0; 8];
        std::fs::File::open("/dev/urandom").and_then(|mut f| f.read_exact(&mut seed)).map_err(|e| e.to_string())?;
        let child = Command::new(program).env_clear().stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().map_err(|e| format!("The Rattle kernel didn't start: {e}"))?;
        let mut kernel = Kernel { child, boot: (u64::from_le_bytes(seed) >> 1) + 1, count: 0 };
        let boot = kernel.boot;
        if kernel.call(64, &[boot, 0]) == Some(1) { Ok(kernel) } else { Err("The Rattle kernel didn't answer.".into()) }
    }

    fn call(&mut self, opcode: u64, given: &[u64]) -> Option<u64> {
        self.count += 1;
        let mut frame = Vec::with_capacity(112);
        frame.extend(MAGIC.to_le_bytes());
        frame.extend([1, 0, 1, 0]);
        frame.extend(self.count.to_le_bytes());
        frame.extend(self.boot.to_le_bytes());
        frame.extend(72u32.to_le_bytes());
        frame.extend([0; 4]);
        for n in std::iter::once(opcode).chain((0..8).map(|i| given.get(i).copied().unwrap_or(0))) {
            frame.extend(n.to_le_bytes());
        }
        self.child.stdin.as_mut()?.write_all(&frame).ok()?;
        let mut reply = [0; 48];
        self.child.stdout.as_mut()?.read_exact(&mut reply).ok()?;
        let ours = reply[..4] == MAGIC.to_le_bytes() && reply[8..24] == self.count.to_le_bytes() && reply[24..32] == self.boot.to_le_bytes();
        ours.then(|| u64::from_le_bytes(reply[40..].try_into().expect("eight bytes")))
    }

    /// May the holder of key `subject` do this? `owner` is the key that the server knows, or 0.
    pub fn may(&mut self, subject: u64, owner: u64, allowed: bool, length: u64, limit: u64) -> bool {
        self.call(MAY, &[3, subject, owner, 1, 1, allowed.into(), length, limit]) == Some(1)
    }
}

impl Drop for Kernel {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

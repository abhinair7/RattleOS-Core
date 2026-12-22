//! Private, framed supervisor port. A transport error permanently poisons a session.
use std::io::{self, Read, Write};
use std::path::Path;
use std::process::{Child, Command, Stdio};

pub fn header(kind: u16, id: u128, generation: u64, size: u32) -> [u8; 40] {
    let mut h = [0; 40];
    h[..4].copy_from_slice(b"ROS1");
    h[4..6].copy_from_slice(&1u16.to_le_bytes());
    h[6..8].copy_from_slice(&kind.to_le_bytes());
    h[8..24].copy_from_slice(&id.to_le_bytes());
    h[24..32].copy_from_slice(&generation.to_le_bytes());
    h[32..36].copy_from_slice(&size.to_le_bytes());
    h
}

pub struct Kernel {
    child: Child,
    generation: u64,
    sequence: u64,
    failed: bool,
}

impl Drop for Kernel {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
impl Kernel {
    pub fn new(program: &Path, generation: u64, budget: u64) -> io::Result<Self> {
        if generation == 0 || !program.is_absolute() {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        let child = Command::new(program)
            .env_clear()
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()?;
        let mut k = Self {
            child,
            generation,
            sequence: 0,
            failed: false,
        };
        if k.call(64, &[generation, budget])? != 1 {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        Ok(k)
    }
    pub fn call(&mut self, op: u64, args: &[u64]) -> io::Result<u64> {
        if self.failed || args.len() > 8 {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        self.failed = true;
        self.sequence = self
            .sequence
            .checked_add(1)
            .ok_or(io::ErrorKind::InvalidData)?;
        let id = self.sequence as u128;
        let mut packet = [0; 112];
        packet[..40].copy_from_slice(&header(1, id, self.generation, 72));
        packet[40..48].copy_from_slice(&op.to_le_bytes());
        for (word, arg) in packet[48..].chunks_exact_mut(8).zip(args) {
            word.copy_from_slice(&arg.to_le_bytes());
        }
        let input = self.child.stdin.as_mut().ok_or(io::ErrorKind::BrokenPipe)?;
        input.write_all(&packet)?;
        input.flush()?;
        let mut reply = [0; 48];
        self.child
            .stdout
            .as_mut()
            .ok_or(io::ErrorKind::BrokenPipe)?
            .read_exact(&mut reply)?;
        if reply[..40] != header(4, id, self.generation, 8) {
            return Err(io::ErrorKind::InvalidData.into());
        }
        self.failed = false;
        Ok(u64::from_le_bytes(reply[40..].try_into().unwrap()))
    }
}
#[test]
fn little_endian() {
    let h = header(1, 42, 7, 72);
    assert_eq!(&h[..9], b"ROS1\x01\x00\x01\x00\x2a");
    assert_eq!(h[24], 7);
    assert_eq!(h[32], 72);
    assert_eq!(&h[36..], &[0; 4]);
}
#[test]
fn host_round_trip() {
    if let Some(path) = std::env::var_os("RATTLEOS_TEST_BINARY") {
        let mut kernel = Kernel::new(Path::new(&path), 9, 10).unwrap();
        assert_eq!(kernel.call(65, &[0, 1, 4]).unwrap(), 1);
        assert_eq!(kernel.call(65, &[1, 0, 0]).unwrap(), 6);
    }
}

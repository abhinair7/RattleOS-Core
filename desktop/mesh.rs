// Binary STL worker. No paths, plug-ins, material references or network APIs.
#[cfg(not(portable_test))]
use std::io::{self, Read, Write};
const MAX: usize = 100_000;
fn decode(buf: &[u8]) -> Option<Vec<u8>> {
    let n = u32::from_le_bytes(buf.get(80..84)?.try_into().ok()?) as usize;
    if n == 0 || n > MAX || buf.len() != 84 + 50 * n {
        return None;
    }
    let mut out = Vec::with_capacity(n * 48);
    for face in buf[84..].chunks_exact(50) {
        let mut v = [0f64; 9];
        for (i, b) in face[12..48].chunks_exact(4).enumerate() {
            let x = f32::from_le_bytes(b.try_into().ok()?);
            if !x.is_finite() || x.abs() > 100_000. {
                return None;
            }
            v[i] = x as f64;
        }
        let cross = |i: usize, j: usize| {
            (v[i + 3] - v[i]) * (v[j + 6] - v[j]) - (v[j + 3] - v[j]) * (v[i + 6] - v[i])
        };
        let normal = [cross(1, 2), cross(2, 0), cross(0, 1)];
        let len = normal.iter().map(|x| x * x).sum::<f64>().sqrt();
        if len < 1e-12 {
            return None;
        }
        for c in normal {
            out.extend_from_slice(&((c / len) as f32).to_le_bytes());
        }
        out.extend_from_slice(&face[12..48]);
    }
    Some(out)
}
#[cfg(portable_test)]
fn main() {
    let input = std::fs::read("/sample").unwrap();
    let data = decode(&input).unwrap();
    assert!(decode(&input[1..]).is_none());
    let mut corrupt = input.clone();
    corrupt[96..100].copy_from_slice(&f32::NAN.to_le_bytes());
    assert!(decode(&corrupt).is_none());
    corrupt[80..84].copy_from_slice(&u32::MAX.to_le_bytes());
    assert!(decode(&corrupt).is_none());
    assert_eq!(decode(&input).unwrap(), data);
    println!("MESH_OK {} {}", data.len() / 48, checksum(&data));
    // PID 1 waits for the harness to shut down its disposable VM.
    loop {
        std::thread::park();
    }
}
fn checksum(data: &[u8]) -> u64 {
    data.iter()
        .fold(0u64, |a, &b| a.wrapping_mul(31).wrapping_add(u64::from(b)))
}
#[cfg(not(portable_test))]
fn main() -> io::Result<()> {
    let mut bytes = Vec::new();
    io::stdin()
        .take((85 + 50 * MAX) as u64)
        .read_to_end(&mut bytes)?;
    let data = decode(&bytes).ok_or_else(|| io::Error::other("Invalid or excessive binary STL"))?;
    if std::env::args().nth(1).as_deref() == Some("--test") {
        println!("MESH_OK {} {}", data.len() / 48, checksum(&data));
    } else {
        io::stdout().write_all(&data)?;
    }
    Ok(())
}

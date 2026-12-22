//! One fixed-purpose MCP endpoint. The parent launches it over private pipes.
use serde::Deserialize;
use serde_json::{Value, json};
use std::io;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    jsonrpc: String,
    id: Option<u64>,
    method: String,
    params: Option<Value>,
}
fn serve(phase: &mut u8, raw: &[u8], text: &str) -> io::Result<Option<Value>> {
    let invalid = || io::Error::from(io::ErrorKind::InvalidData);
    if raw.len() > 16384 || text.len() > 8192 {
        return Err(invalid());
    }
    let req: Request = serde_json::from_slice(raw).map_err(|_| invalid())?;
    if req.jsonrpc != "2.0" {
        return Err(invalid());
    }
    if *phase == 1
        && req.method == "notifications/initialized"
        && req.id.is_none()
        && (req.params.is_none() || req.params == Some(json!({})))
    {
        *phase = 2;
        return Ok(None);
    }
    let id = req.id.ok_or_else(invalid)?;
    let result = match (*phase, req.method.as_str()) {
        (0, "initialize")
            if req.params.as_ref().and_then(|v| v.get("protocolVersion"))
                == Some(&json!("2025-11-25")) =>
        {
            *phase = 1;
            json!({"protocolVersion":"2025-11-25","serverInfo":{"name":"rattleos-snapshot","version":"1.0.0"},"capabilities":{"tools":{}}})
        }
        (2, "tools/list") => {
            json!({"tools":[{"name":"read_snapshot","description":"Read the authorized immutable UTF-8 snapshot","inputSchema":{"type":"object","properties":{},"additionalProperties":false}}]})
        }
        (2, "tools/call") if req.params == Some(json!({"name":"read_snapshot","arguments":{}})) => {
            *phase = 3;
            json!({"content":[{"type":"text","text":text}],"isError":false})
        }
        _ => return Err(invalid()),
    };
    Ok(Some(json!({"jsonrpc":"2.0","id":id,"result":result})))
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod linux {
    use super::*;
    use sha2::{Digest, Sha256};
    use std::fs::{self, File};
    use std::io::{BufRead, Read, Write};
    use std::os::unix::fs::OpenOptionsExt;
    use std::os::unix::process::CommandExt;
    use std::path::Path;
    use std::process::Command;

    // Only stdin/stdout, memory management, signal return, time and process exit.
    fn restrict() -> io::Result<()> {
        let stmt = |code, jt, jf, k| libc::sock_filter { code, jt, jf, k };
        let mut program = vec![
            stmt(0x20, 0, 0, 4),
            stmt(0x15, 1, 0, 0xc000003e),
            stmt(6, 0, 0, libc::SECCOMP_RET_KILL_PROCESS),
            stmt(0x20, 0, 0, 0),
        ];
        for n in [
            libc::SYS_read,
            libc::SYS_write,
            libc::SYS_close,
            libc::SYS_fstat,
            libc::SYS_brk,
            libc::SYS_mmap,
            libc::SYS_munmap,
            libc::SYS_mremap,
            libc::SYS_madvise,
            libc::SYS_clock_gettime,
            libc::SYS_futex,
            libc::SYS_rt_sigreturn,
            libc::SYS_rt_sigprocmask,
            libc::SYS_sigaltstack,
            libc::SYS_exit,
            libc::SYS_exit_group,
        ] {
            program.push(stmt(0x15, 0, 1, n as u32));
            program.push(stmt(6, 0, 0, libc::SECCOMP_RET_ALLOW));
        }
        program.push(stmt(6, 0, 0, libc::SECCOMP_RET_KILL_PROCESS));
        let filter = libc::sock_fprog {
            len: program.len() as u16,
            filter: program.as_mut_ptr(),
        };
        // The kernel copies this immutable instruction array before prctl returns.
        unsafe {
            if libc::prctl(libc::PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0
                || libc::prctl(libc::PR_SET_SECCOMP, libc::SECCOMP_MODE_FILTER, &filter) != 0
            {
                return Err(io::Error::last_os_error());
            }
        }
        Ok(())
    }

    fn worker(expected: &str) -> io::Result<()> {
        let mut text = String::new();
        File::options()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW)
            .open("/snapshot")?
            .take(8193)
            .read_to_string(&mut text)?;
        if text.len() > 8192 || format!("{:x}", Sha256::digest(text.as_bytes())) != expected {
            return Err(io::ErrorKind::InvalidData.into());
        }
        let mut input = io::stdin().lock();
        let mut output = io::stdout().lock();
        let mut phase = 0;
        restrict()?;
        for _ in 0..4 {
            let mut line = Vec::new();
            (&mut input).take(16385).read_until(b'\n', &mut line)?;
            if line.last() != Some(&b'\n') {
                return Err(io::ErrorKind::InvalidData.into());
            }
            if let Some(value) = serve(&mut phase, &line, &text)? {
                let bytes = serde_json::to_vec(&value)?;
                if bytes.len() > 65536 {
                    return Err(io::ErrorKind::InvalidData.into());
                }
                output.write_all(&bytes)?;
                output.write_all(b"\n")?;
                output.flush()?;
            }
            if phase == 3 {
                return Ok(());
            }
        }
        Err(io::ErrorKind::InvalidData.into())
    }

    pub fn run() -> io::Result<()> {
        let args: Vec<String> = std::env::args().collect();
        if args.len() == 3 && args[1] == "--worker" {
            return worker(&args[2]);
        }
        if args.len() != 3 || args[2].len() != 64 || !args[2].bytes().all(|x| x.is_ascii_hexdigit())
        {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        let snapshot = Path::new(&args[1]).canonicalize()?;
        let exe = std::env::current_exe()?;
        if !fs::metadata(&snapshot)?.is_file() || unsafe { libc::geteuid() } == 0 {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        let mut cmd = Command::new("/usr/bin/systemd-run");
        cmd.args([
            "--user",
            "--scope",
            "--quiet",
            "-p",
            "MemoryMax=128M",
            "-p",
            "TasksMax=12",
            "-p",
            "CPUQuota=50%",
            "-p",
            "RuntimeMaxSec=15s",
            "/usr/bin/bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--disable-userns",
            "--new-session",
            "--clearenv",
            "--cap-drop",
            "ALL",
            "--ro-bind",
            "/usr",
            "/usr",
        ]);
        for dir in ["/lib", "/lib64"] {
            if Path::new(dir).exists() {
                cmd.args(["--ro-bind", dir, dir]);
            }
        }
        cmd.arg("--ro-bind")
            .arg(&exe)
            .arg("/worker")
            .arg("--ro-bind")
            .arg(snapshot)
            .args([
                "/snapshot",
                "--remount-ro",
                "/",
                "--",
                "/worker",
                "--worker",
                &args[2],
            ]);
        // Only fixed stdio is inherited by the launcher. No shell or tool-provided argv.
        unsafe {
            if libc::syscall(libc::SYS_close_range, 3u32, u32::MAX, 0u32) != 0 {
                return Err(io::Error::last_os_error());
            }
        }
        Err(cmd.exec())
    }
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
fn main() -> io::Result<()> {
    linux::run()
}
#[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
fn main() -> io::Result<()> {
    Err(io::Error::new(
        io::ErrorKind::Unsupported,
        "requires Linux x86-64 isolation",
    ))
}

#[test]
fn one_shot() {
    let mut phase = 0;
    let call=br#"{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"read_snapshot","arguments":{}}}"#;
    assert!(serve(&mut phase, call, "text").is_err());
    serve(&mut phase,br#"{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}"#,"text").unwrap();
    serve(
        &mut phase,
        br#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#,
        "text",
    )
    .unwrap();
    assert!(serve(&mut phase,br#"{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"shell","arguments":{}}}"#,"text").is_err());
    assert_eq!(
        serve(&mut phase, call, "text").unwrap().unwrap()["result"]["content"][0]["text"],
        "text"
    );
    assert!(serve(&mut phase, call, "text").is_err());
}

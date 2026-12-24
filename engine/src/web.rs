//! Requests to other computers, made by the curl that every Mac and Linux has. Keys go in through a pipe, so no other program sees them.

use serde_json::Value;
use sha2::{Digest, Sha256};
use std::fmt::Write as _;
use std::io::{BufRead, BufReader, Read, Write};
use std::process::{Child, Command, Stdio};

const MOST: u64 = 32 << 20;

pub struct Answer {
    pub status: u16,
    pub to: String, // Where it was sent on to. Nothing follows that by itself.
    pub body: String,
}

fn quoted(text: &str) -> String {
    let mut out = String::with_capacity(text.len() + 2);
    out.push('"');
    for c in text.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '"' => out.push_str("\\\""),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

/// The name of the computer in an address, in small letters and without a port.
pub fn host(url: &str) -> Option<String> {
    let (_, rest) = url.split_once("://")?;
    let place = rest.split(['/', '?', '#']).next()?;
    if place.contains('@') || place.contains('\\') {
        return None;
    }
    let name = if place.starts_with('[') { place.split_inclusive(']').next()? } else { place.split(':').next()? };
    (!name.is_empty()).then(|| name.to_ascii_lowercase())
}

pub fn here(url: &str) -> bool {
    host(url).is_some_and(|h| ["127.0.0.1", "localhost", "[::1]"].contains(&h.as_str()))
}

pub fn request(method: &str, url: &str, headers: &[(&str, String)], body: Option<&str>, seconds: u64) -> Result<Answer, String> {
    listen(method, url, headers, body, seconds, 0, &mut |_| {})
}

/// How curl is told what to ask for. An address elsewhere has to be an encrypted one.
fn config(method: &str, url: &str, headers: &[(&str, String)], body: Option<&str>, seconds: u64, more: &str) -> Result<String, String> {
    let local = here(url);
    if !url.starts_with("https://") && !local {
        return Err("An address on another computer has to start with https://.".into());
    }
    if url.chars().any(|c| c.is_control() || c == ' ') {
        return Err("That address can't be read.".into());
    }
    let mut config = format!("url = {}\nrequest = \"{method}\"\nmax-time = {seconds}\nconnect-timeout = 15\nproto = \"{}\"\nmax-filesize = {MOST}\ngloboff\n", quoted(url), if local { "=http,https" } else { "=https" });
    config += more;
    config += "silent\nshow-error\ncompressed\n";
    if local {
        config += "noproxy = \"*\"\n";
    }
    for (name, value) in headers {
        if value.contains(['\n', '\r']) {
            return Err("A header can't hold a line break.".into());
        }
        let _ = writeln!(config, "header = {}", quoted(&format!("{name}: {value}")));
    }
    if let Some(body) = body {
        if !headers.iter().any(|(n, _)| n.eq_ignore_ascii_case("content-type")) {
            config += "header = \"Content-Type: application/json\"\n";
        }
        let _ = writeln!(config, "data-binary = {}", quoted(body));
    }
    Ok(config)
}

fn curl(config: &str) -> Result<Child, String> {
    let mut child = Command::new("curl").args(["-q", "-K", "-"]).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().map_err(|e| format!("curl didn't start: {e}"))?;
    child.stdin.take().expect("piped").write_all(config.as_bytes()).map_err(|e| e.to_string())?;
    Ok(child)
}

/// A request whose whole answer, first its head and then its body, is read by the caller as it comes.
pub fn start(url: &str, headers: &[(&str, String)], body: &str, seconds: u64) -> Result<Child, String> {
    curl(&config("POST", url, headers, Some(body), seconds, "include\nsuppress-connect-headers\nno-buffer\n")?)
}

/// The same as `request`, and each line is given to `each` as it comes. If nothing comes for `patience` seconds, it ends. 0 waits as long as `seconds`.
pub fn listen(method: &str, url: &str, headers: &[(&str, String)], body: Option<&str>, seconds: u64, patience: u64, each: &mut dyn FnMut(&str)) -> Result<Answer, String> {
    let quick = if patience > 0 { format!("speed-limit = 1\nspeed-time = {patience}\nno-buffer\n") } else { String::new() };
    let mut child = curl(&config(method, url, headers, body, seconds, &format!("{quick}write-out = \"\\n%{{http_code}} %{{redirect_url}}\"\n"))?)?;
    let mut held = Vec::new();
    let mut from = BufReader::new(child.stdout.take().expect("piped").take(MOST + 4096));
    loop {
        let begins = held.len();
        if from.read_until(b'\n', &mut held).map_err(|e| e.to_string())? == 0 { break }
        each(&String::from_utf8_lossy(&held[begins..]));
    }
    let mut said = String::new();
    let _ = child.stderr.take().expect("piped").take(4096).read_to_string(&mut said);
    if !child.wait().map_err(|e| e.to_string())?.success() {
        return Err(format!("{} didn't answer. {}", host(url).unwrap_or_default(), said.trim().trim_start_matches("curl: ")));
    }
    let text = String::from_utf8_lossy(&held);
    let (body, end) = text.rsplit_once('\n').ok_or("The answer can't be read.")?;
    let (status, to) = end.split_once(' ').unwrap_or((end, ""));
    Ok(Answer { status: status.parse().map_err(|_| "The answer can't be read.")?, to: to.into(), body: body.into() })
}

/// The text of a web page, without its code and marks.
pub fn plain(html: &str) -> String {
    let small = html.to_ascii_lowercase(); // Keeps every byte's place.
    let (mut out, mut at) = (String::new(), 0);
    while let Some(start) = html[at..].find('<').map(|i| i + at) {
        out.push_str(&html[at..start]);
        let tag = &small[start..];
        let hidden = ["script", "style", "noscript", "svg", "template"].iter().find(|t| tag[1..].starts_with(**t));
        let end = match hidden {
            _ if tag.starts_with("<!--") => tag.find("-->").map(|i| i + 3),
            Some(t) => tag.find(&format!("</{t}")).and_then(|i| tag[i..].find('>').map(|j| i + j + 1)),
            None => tag.find('>').map(|i| i + 1),
        };
        if ["<p", "<br", "<div", "<li", "<tr", "<h", "</p", "</h", "</tr", "</li"].iter().any(|t| tag.starts_with(t)) {
            out.push('\n');
        } else {
            out.push(' ');
        }
        match end {
            Some(n) => at = start + n,
            None => { at = html.len(); break }
        }
    }
    out.push_str(&html[at..]);
    for (code, c) in [("&nbsp;", " "), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", "\""), ("&#39;", "'"), ("&amp;", "&")] {
        out = out.replace(code, c);
    }
    let lines: Vec<String> = out.lines().map(|l| l.split_whitespace().collect::<Vec<_>>().join(" ")).filter(|l| !l.is_empty()).collect();
    lines.join("\n")
}

pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn hmac(key: &[u8], text: &str) -> Vec<u8> {
    let mut block = [0; 64];
    if key.len() > 64 { block[..32].copy_from_slice(&Sha256::digest(key)) } else { block[..key.len()].copy_from_slice(key) }
    let inner = Sha256::new().chain_update(block.map(|b| b ^ 0x36)).chain_update(text).finalize();
    Sha256::new().chain_update(block.map(|b| b ^ 0x5c)).chain_update(inner).finalize().to_vec()
}

/// A name as it may stand in an address.
pub fn escaped(text: &str) -> String {
    text.bytes().map(|b| if b.is_ascii_alphanumeric() || b"-_.~".contains(&b) { (b as char).to_string() } else { format!("%{b:02X}") }).collect()
}

/// The headers that sign a request to AWS (Signature Version 4). `time` is like 20261222T101500Z.
pub fn signed(method: &str, url: &str, body: &str, region: &str, service: &str, keys: &Value, time: &str) -> Result<Vec<(&'static str, String)>, String> {
    let get = |k: &str| keys[k].as_str().filter(|s| !s.is_empty()).ok_or("Sign in to AWS again.");
    let (id, secret) = (get("AccessKeyId")?, get("SecretAccessKey")?);
    let place = host(url).ok_or("That address can't be read.")?;
    let rest = url.split_once("://").and_then(|(_, r)| r.find('/').map(|i| &r[i..])).unwrap_or("/");
    let (path, query) = rest.split_once('?').unwrap_or((rest, ""));
    let path: Vec<String> = path.split('/').map(escaped).collect(); // Escaped once more, as AWS asks for.
    let token = keys["SessionToken"].as_str().filter(|s| !s.is_empty());
    let mut head = format!("host:{place}\nx-amz-date:{time}\n");
    let mut names = String::from("host;x-amz-date");
    if let Some(token) = token {
        let _ = writeln!(head, "x-amz-security-token:{token}");
        names += ";x-amz-security-token";
    }
    let whole = format!("{method}\n{}\n{query}\n{head}\n{names}\n{}", path.join("/"), hex(&Sha256::digest(body)));
    let scope = format!("{}/{region}/{service}/aws4_request", &time[..8]);
    let text = format!("AWS4-HMAC-SHA256\n{time}\n{scope}\n{}", hex(&Sha256::digest(whole)));
    let key = [region, service, "aws4_request"].iter().fold(hmac(format!("AWS4{secret}").as_bytes(), &time[..8]), |k, part| hmac(&k, part));
    let mut out = vec![("X-Amz-Date", time.to_string()), ("Authorization", format!("AWS4-HMAC-SHA256 Credential={id}/{scope}, SignedHeaders={names}, Signature={}", hex(&hmac(&key, &text))))];
    out.extend(token.map(|t| ("X-Amz-Security-Token", t.to_string())));
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    /// "get-vanilla" from the test suite that AWS publishes for Signature Version 4.
    #[test]
    fn a_signature_is_the_one_that_aws_expects() {
        let keys = json!({"AccessKeyId": "AKIDEXAMPLE", "SecretAccessKey": "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY"});
        let said = signed("GET", "https://example.amazonaws.com/", "", "us-east-1", "service", &keys, "20150830T123600Z").unwrap();
        assert!(said[1].1.ends_with("Signature=5fa00fa31553b73ebf1942676e86291e8372ff2a2260956d9b8aae1d763fbf31"), "{}", said[1].1);
    }

    #[test]
    fn a_page_loses_its_code_and_marks() {
        assert_eq!(plain("<style>x{}</style><h1>Hi &amp; bye</h1><script>if (1<2) alert()</script><p>Two <b>words</b>"), "Hi & bye\nTwo words");
        assert_eq!(plain("a <!-- <p>no --> b<script>never closed"), "a b");
    }

    #[test]
    fn a_name_before_an_at_sign_isnt_a_host() {
        assert_eq!(host("https://good.example@evil.example/"), None);
        assert_eq!(host("https://Good.Example:443/x").as_deref(), Some("good.example"));
    }
}

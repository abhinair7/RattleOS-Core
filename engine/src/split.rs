//! Splits the company's files over three places, so that any two of them open the files and one alone says nothing.
//!
//! Two parts, a and b, are random. The third is the file mixed with both. The computer holds a and b, the stick b and c, the spare c and a.
//! kernel/proofs/Split.antt proves both halves of this. The proof takes a and b as truly random. Here they come from the operating system.
//!
//! A place holds a list of messages that only grows. A save is one or more messages, and it counts once its last one is on every place.
//! Every message gets random parts of its own, so none is ever used twice. What a place does show is how much was saved and when.
//!
//! `rattleos-engine split` reads one JSON request on each line, and remembers what it opened until its input ends.

use crate::base::word;
use crate::sqlite::Db;
use serde_json::{Map, Value, json};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashMap};
use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, Read, Seek, SeekFrom, Write};
use std::os::unix::fs::{DirBuilderExt, FileExt, MetadataExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

const BLOCK: usize = 65_536;
const MOST: usize = 1 << 24; // New bytes in one message.
const HEAD: usize = 32;
const SEAL: usize = 64; // A message starts with its own key and the seal that was made with it.
const SQLITE: &[u8] = b"SQLite format 3\0";

type Hash = [u8; 32];

fn random(out: &mut [u8]) -> Result<(), String> {
    File::open("/dev/urandom").and_then(|mut f| f.read_exact(out)).map_err(|e| format!("This computer gives no random numbers: {e}"))
}

fn mixed(into: &mut [u8], with: &[u8]) {
    into.iter_mut().zip(with).for_each(|(x, y)| *x ^= y);
}

fn sum(parts: &[&[u8]]) -> Hash {
    let mut hash = Sha256::new();
    parts.iter().for_each(|p| hash.update(p));
    hash.finalize().into()
}

/// HMAC-SHA-256, RFC 2104.
fn sealed(key: &[u8], parts: &[&[u8]]) -> Hash {
    let pad = |with: u8| -> Vec<u8> { (0..64).map(|i| key.get(i).unwrap_or(&0) ^ with).collect() };
    let (first, second) = (pad(0x36), pad(0x5c));
    let mut all = vec![&first[..]];
    all.extend(parts);
    sum(&[&second, &sum(&all)])
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// Folders that nobody else can open, whatever the computer's usual setting is.
fn private(dir: impl AsRef<Path>) -> std::io::Result<()> {
    fs::DirBuilder::new().recursive(true).mode(0o700).create(dir)
}

fn trouble(path: &Path) -> impl Fn(std::io::Error) -> String {
    let path = path.display().to_string();
    move |e| if e.kind() == std::io::ErrorKind::StorageFull { format!("There is no room left at {path}.") } else { format!("{path} can't be used: {e}") }
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct Head {
    last: bool,
    save: u64,
    number: u64,
    len: u64,
}

impl Head {
    fn bytes(&self, holds: [u8; 2]) -> [u8; HEAD] {
        let mut out = [0; HEAD];
        out[..4].copy_from_slice(b"RSp1");
        out[4] = u8::from(self.last);
        out[5..7].copy_from_slice(&holds);
        for (i, n) in [self.save, self.number, self.len].iter().enumerate() {
            out[8 + i * 8..16 + i * 8].copy_from_slice(&n.to_le_bytes());
        }
        out
    }

    fn read(raw: &[u8; HEAD]) -> Option<(Head, [u8; 2])> {
        let n = |at: usize| u64::from_le_bytes(raw[at..at + 8].try_into().unwrap());
        (raw[..4] == *b"RSp1" && raw[4] < 2 && [*b"ab", *b"bc", *b"ca"].contains(&[raw[5], raw[6]])).then(|| (Head { last: raw[4] == 1, save: n(8), number: n(16), len: n(24) }, [raw[5], raw[6]]))
    }

    fn size(&self) -> u64 {
        HEAD as u64 + 2 * self.len + 32
    }
}

fn log(place: &Path, set: &str, epoch: u32) -> PathBuf {
    place.join(set).join(format!("{epoch:08}.parts"))
}

/// The messages of a list whose length fits the file, and where each begins. Whether they are whole is only known once they are read.
fn heads(path: &Path) -> Result<(Vec<(Head, u64)>, [u8; 2]), String> {
    let (mut out, mut at, mut holds) = (Vec::new(), 0, [0; 2]);
    let mut file = File::open(path).map_err(trouble(path))?;
    let end = file.metadata().map_err(trouble(path))?.len();
    let mut raw = [0; HEAD];
    while at + HEAD as u64 <= end {
        file.seek(SeekFrom::Start(at)).and_then(|_| file.read_exact(&mut raw)).map_err(trouble(path))?;
        let Some((head, held)) = Head::read(&raw) else { break };
        let in_order = out.last().is_none_or(|(h, _): &(Head, u64)| head.number == h.number + 1 && head.save == h.save + u64::from(h.last));
        if head.len > (MOST * 8) as u64 || at + head.size() > end || !in_order || (!out.is_empty() && held != holds) {
            break;
        }
        holds = held;
        out.push((head, at));
        at += head.size();
    }
    Ok((out, holds))
}

/// Both parts of one message at one place, or nothing if it isn't whole.
fn parts(file: &mut File, head: &Head, holds: [u8; 2], at: u64) -> Option<[Vec<u8>; 2]> {
    let n = usize::try_from(head.len).ok()?;
    let (mut first, mut second, mut raw, mut check) = (vec![0; n], vec![0; n], [0; HEAD], [0; 32]);
    file.seek(SeekFrom::Start(at)).ok()?;
    file.read_exact(&mut raw).ok()?;
    file.read_exact(&mut first).ok()?;
    file.read_exact(&mut second).ok()?;
    file.read_exact(&mut check).ok()?;
    (raw == head.bytes(holds) && check == sum(&[&raw, &first, &second])).then_some([first, second])
}

struct Place {
    dir: PathBuf,
    holds: [u8; 2],
    file: File,
    end: u64,
    path: PathBuf,
}

impl Place {
    fn new(dir: &Path, holds: [u8; 2], set: &str, epoch: u32) -> Result<Place, String> {
        let path = log(dir, set, epoch);
        let folder = path.parent().unwrap();
        private(folder).map_err(trouble(folder))?;
        let _ = fs::set_permissions(dir, fs::Permissions::from_mode(0o700)); // A stick without permissions still works.
        let file = OpenOptions::new().read(true).append(true).create(true).mode(0o600).open(&path).map_err(trouble(&path))?;
        let end = file.metadata().map_err(trouble(&path))?.len();
        Ok(Place { dir: dir.into(), holds, file, end, path })
    }

    fn add(&mut self, head: &Head, abc: [&[u8]; 3]) -> Result<(), String> {
        let raw = head.bytes(self.holds);
        let [x, y] = self.holds.map(|p| abc[usize::from(p - b'a')]);
        let check = sum(&[&raw, x, y]);
        for piece in [&raw[..], x, y, &check] {
            self.file.write_all(piece).map_err(trouble(&self.path))?;
        }
        self.end += head.size();
        Ok(())
    }

    fn settle(&self) -> Result<(), String> {
        self.file.sync_all().map_err(trouble(&self.path))?;
        let _ = File::open(self.path.parent().unwrap()).and_then(|f| f.sync_all());
        Ok(())
    }

    fn cut(&mut self, at: u64) -> Result<(), String> {
        self.file.set_len(at).and_then(|()| self.file.sync_all()).map_err(trouble(&self.path))?;
        self.end = at;
        Ok(())
    }
}

#[derive(Clone, Default)]
struct Known {
    seen: (i64, i64, u64, u64), // When it changed, its number on the disk and its size, as they were before it was read.
    size: u64,
    mode: u32,
    blocks: Vec<u64>,
}

#[derive(Clone, Default)]
struct Held {
    files: BTreeMap<String, Known>,
    ids: HashMap<Hash, u64>,
    next: u64,
}

struct Vault {
    set: String,
    epoch: u32,
    save: u64,
    number: u64,
    places: Vec<Place>,
    held: Held,
    take: BTreeMap<String, PathBuf>,
    leave: Vec<String>,
    only: Vec<String>,
    broken: bool,
    cut: bool, // The power went during the last save, so it doesn't count.
    _lock: Option<File>,
}

/// What one save collects before it becomes a message.
#[derive(Default)]
struct Fresh {
    blocks: Vec<(u64, usize)>,
    data: Vec<u8>,
    files: Map<String, Value>,
}

/// Which folders to take, what to leave out of them, and for some of them the only names that count.
fn asked(given: &Value) -> Result<(BTreeMap<String, PathBuf>, Vec<String>, Vec<String>), String> {
    let take = given["take"].as_object().ok_or("Say which folders to take.")?;
    let take = take.iter().map(|(k, v)| (k.clone(), PathBuf::from(v.as_str().unwrap_or("")))).collect();
    let list = |name: &str| given[name].as_array().into_iter().flatten().filter_map(|v| v.as_str().map(String::from)).collect();
    Ok((take, list("leave"), list("only")))
}

fn locked(place: &Path) -> Result<Option<File>, String> {
    let path = place.join("in-use");
    let file = OpenOptions::new().write(true).create(true).truncate(false).mode(0o600).open(&path).map_err(trouble(&path))?;
    match file.try_lock() {
        Ok(()) => Ok(Some(file)),
        Err(fs::TryLockError::WouldBlock) => Err("Another Rattle OS on this computer has the records open.".into()),
        Err(_) => Ok(None), // Not every kind of disk can say so.
    }
}

fn holds(given: &Value) -> Result<[u8; 2], String> {
    match given.as_str() {
        Some("ab") => Ok(*b"ab"),
        Some("bc") => Ok(*b"bc"),
        Some("ca") => Ok(*b"ca"),
        _ => Err("A place holds ab, bc or ca.".into()),
    }
}

/// The name of a file as it is kept: with the name of its folder, and never one that leads out of it.
fn inside<'a>(take: &'a BTreeMap<String, PathBuf>, name: &str) -> Option<(&'a Path, PathBuf)> {
    let (top, rest) = name.split_once('/')?;
    let rest = Path::new(rest);
    rest.components().all(|c| matches!(c, std::path::Component::Normal(_))).then(|| take.get(top).map(|p| (p.as_path(), rest.to_path_buf())))?
}

impl Vault {
    /// Split the folders for the first time, or again with new parts, which makes every older part worthless.
    fn begin(given: &Value) -> Result<Vault, String> {
        let (take, leave, only) = asked(given)?;
        let mut set = [0; 16];
        random(&mut set)?;
        let now = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_millis() as u64);
        set[..6].copy_from_slice(&now.to_be_bytes()[2..]); // So that the newest one sorts last.
        let set = hex(&set);
        let asked = given["places"].as_array().filter(|p| p.len() > 1).ok_or("Two places are needed.")?;
        let mut places: Vec<Place> = Vec::new();
        for p in asked {
            let (dir, holds) = (Path::new(word(p, "path")?), holds(&p["holds"])?);
            if places.iter().any(|q| q.holds == holds || q.dir == dir) {
                return Err("Each place has to be another one.".into());
            }
            private(dir).map_err(trouble(dir))?;
            places.push(Place::new(dir, holds, &set, 1)?);
        }
        let lock = locked(&places[0].dir)?;
        let mut vault = Vault { set, epoch: 1, save: 0, number: 0, places, held: Held::default(), take, leave, only, broken: false, cut: false, _lock: lock };
        vault.save(true)?;
        for p in &vault.places {
            vault.only_this(&p.dir);
        }
        Ok(vault)
    }

    /// Older sets are gone once the new one is whole at this place.
    fn only_this(&self, dir: &Path) {
        for entry in fs::read_dir(dir).into_iter().flatten().flatten() {
            let name = entry.file_name().to_string_lossy().into_owned();
            if name.len() == 32 && name != self.set && name.bytes().all(|b| b.is_ascii_hexdigit()) {
                let _ = fs::remove_dir_all(entry.path());
            }
        }
    }

    fn names(&self) -> Result<Vec<(String, PathBuf)>, String> {
        let mut out = Vec::new();
        let own: Vec<PathBuf> = self.places.iter().filter_map(|p| p.dir.canonicalize().ok()).collect();
        let mut open: Vec<(String, PathBuf)> = self.take.iter().filter(|(_, p)| p.is_dir()).map(|(n, p)| (n.clone(), p.clone())).collect();
        while let Some((name, dir)) = open.pop() {
            if dir.canonicalize().is_ok_and(|d| own.contains(&d)) {
                continue; // The parts themselves are never taken, or every save would be about the one before.
            }
            let few = self.only.iter().any(|o| o.rsplit_once('/').is_some_and(|(top, _)| top == name));
            for entry in fs::read_dir(&dir).into_iter().flatten() { // It may be gone by now.
                let entry = entry.map_err(trouble(&dir))?;
                let Ok(own) = entry.file_name().into_string() else { continue };
                let full = format!("{name}/{own}");
                let Ok(kind) = entry.file_type() else { continue };
                if self.leave.contains(&full) || few && !self.only.contains(&full) || own == ".DS_Store" || own.ends_with("-shm") || own.ends_with("-journal") {
                    continue;
                }
                if kind.is_dir() {
                    open.push((full, entry.path()));
                } else if kind.is_file() {
                    out.push((full, entry.path()));
                }
            }
        }
        out.sort();
        Ok(out)
    }

    /// Write what changed since the last save to every place. It counts once the last message is on all of them.
    fn save(&mut self, all: bool) -> Result<Value, String> {
        if self.broken {
            return Err("The stick has to be plugged in again.".into());
        }
        let ends: Vec<u64> = self.places.iter().map(|p| p.end).collect();
        let before = (self.save, self.number, self.held.clone());
        let done = self.write(all);
        if done.is_err() {
            (self.save, self.number, self.held) = before;
            self.broken = self.places.iter_mut().zip(ends).map(|(p, end)| p.cut(end)).filter(Result::is_err).count() > 0;
        }
        done
    }

    fn write(&mut self, all: bool) -> Result<Value, String> {
        let names = self.names()?;
        #[cfg(test)]
        meanwhile("", 0);
        let mut gone: Vec<String> = self.held.files.keys().filter(|k| names.binary_search_by(|(n, _)| n.cmp(k)).is_err()).cloned().collect();
        let mut fresh = Fresh::default();
        let mut bytes = 0;
        for (name, path) in &names {
            if name.ends_with("-wal") && names.binary_search_by(|(n, _)| n.as_str().cmp(&name[..name.len() - 4])).is_ok() {
                continue; // Goes with its database.
            }
            let log = names.iter().find(|(n, _)| n.strip_suffix("-wal") == Some(name));
            let mut group: Vec<&(String, PathBuf)> = log.into_iter().chain([names.iter().find(|(n, _)| n == name).unwrap()]).collect();
            if group.iter().all(|(n, p)| self.held.files.get(n).is_some_and(|k| k.seen.1 >= 0 && fs::metadata(p).is_ok_and(|m| seen(&m) == k.seen))) {
                continue;
            }
            // While a reader has a database open, its file only changes in ways that its log repeats. So its log is read first.
            let mut first = [0; 16];
            let base = File::open(path).and_then(|mut f| f.read_exact(&mut first)).is_ok() && first == SQLITE;
            let db = if base { Db::open(path, false).ok() } else { None };
            if let Some(Err(why)) = db.as_ref().map(|db| db.run("BEGIN", &[]).and_then(|()| db.all("SELECT count(*) FROM sqlite_master", &[]))) {
                if why.contains("locked") {
                    return Err("The records are being written to by another program.".into());
                } // A damaged database is kept as it is, like any other file.
            }
            let late = (format!("{name}-wal"), PathBuf::from(format!("{}-wal", path.display())));
            if base && log.is_none() && late.1.is_file() {
                group.insert(0, &late); // It came after the files were listed.
            }
            let mut handles = Vec::new(); // Closing a file ends every lock that this program has on it, so all stay open until the end.
            for (name, path) in group {
                let Ok(mut file) = File::open(path) else { continue };
                let old = self.held.files.get(name).cloned();
                let top = |file: &File| { let mut top = [0; 32]; file.read_at(&mut top, 0).map(|_| top).ok() };
                for _ in 0..3 {
                    let before = top(&file);
                    bytes += self.look(name, &mut file, &mut fresh)?;
                    if !name.ends_with("-wal") || top(&file) == before {
                        break;
                    }
                    // The log began anew while it was read, so the beginning is old and the rest isn't. That can happen once while a reader has the database open.
                    fresh.files.remove(name);
                    match &old { Some(old) => self.held.files.insert(name.clone(), old.clone()), None => self.held.files.remove(name) };
                    file.rewind().map_err(trouble(path))?;
                }
                handles.push(file);
            }
            drop(db);
        }
        gone.retain(|g| !fresh.files.contains_key(g));
        if fresh.files.is_empty() && gone.is_empty() && !all {
            return Ok(json!({"same": true, "save": self.save}));
        }
        gone.iter().for_each(|g| { self.held.files.remove(g); });
        let at = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0.0, |d| d.as_secs_f64());
        let files = std::mem::take(&mut fresh.files);
        self.say(&mut fresh, json!({"files": files, "gone": gone, "at": at, "all": all}), true)?;
        std::thread::scope(|s| {
            let waits: Vec<_> = self.places.iter().map(|p| s.spawn(|| p.settle())).collect();
            waits.into_iter().try_for_each(|w| w.join().map_err(|_| "A place couldn't be written.".to_string())?)
        })?;
        Ok(json!({"save": self.save, "bytes": bytes, "files": files.len(), "at": at}))
    }

    /// Compare one file with what is held, and collect the blocks that are new.
    fn look(&mut self, name: &str, file: &mut File, fresh: &mut Fresh) -> Result<u64, String> {
        let path = PathBuf::from(name);
        let facts = file.metadata().map_err(trouble(&path))?;
        let old = self.held.files.get(name).cloned();
        let mut now = Known { seen: seen(&facts), size: 0, mode: facts.mode() & 0o777, blocks: Vec::new() };
        let (mut put, mut bytes, mut block) = (Vec::new(), 0, vec![0; BLOCK]);
        let mut file = file.take(facts.len()); // As long as it is now. One that somebody goes on writing to would never end.
        loop {
            let mut n = 0;
            while n < BLOCK {
                match file.read(&mut block[n..]).map_err(trouble(&path))? {
                    0 => break,
                    more => n += more,
                }
            }
            if n == 0 {
                break;
            }
            let hash = sum(&[&block[..n]]);
            let id = match self.held.ids.get(&hash) {
                Some(id) => *id,
                None => {
                    if fresh.data.len() + n > MOST {
                        self.say(fresh, json!({}), false)?;
                    }
                    let id = self.held.next;
                    self.held.next += 1;
                    self.held.ids.insert(hash, id);
                    fresh.blocks.push((id, n));
                    fresh.data.extend(&block[..n]);
                    bytes += n as u64;
                    id
                }
            };
            if old.as_ref().and_then(|o| o.blocks.get(now.blocks.len())) != Some(&id) {
                put.push(json!([now.blocks.len(), id]));
            }
            now.blocks.push(id);
            #[cfg(test)]
            meanwhile(name, now.blocks.len());
            now.size += n as u64;
            if n < BLOCK {
                break;
            }
        }
        if !put.is_empty() || old.is_none_or(|o| o.size != now.size || o.mode != now.mode) {
            fresh.files.insert(name.into(), json!({"size": now.size, "mode": now.mode, "put": put}));
        }
        self.held.files.insert(name.into(), now);
        Ok(bytes)
    }

    /// One message, with random parts of its own, to every place.
    fn say(&mut self, fresh: &mut Fresh, mut index: Value, last: bool) -> Result<(), String> {
        index["new"] = json!(fresh.blocks);
        let index = index.to_string().into_bytes();
        let size = u32::try_from(index.len()).map_err(|_| "There are too many files.")?.to_le_bytes();
        let mut key = [0; 32];
        random(&mut key)?;
        let len = (SEAL + 4 + index.len() + fresh.data.len()) as u64;
        // A save's messages all carry its number, and only the last one says that it is whole.
        let head = Head { last, save: self.save + 1, number: self.number + 1, len };
        let seal = sealed(&key, &[self.set.as_bytes(), &self.epoch.to_le_bytes(), &head.bytes(*b"  "), &size, &index, &fresh.data]);
        let mut c = Vec::with_capacity(len as usize);
        for piece in [&key[..], &seal, &size, &index, &fresh.data] {
            c.extend(piece);
        }
        let (mut a, mut b) = (vec![0; c.len()], vec![0; c.len()]);
        random(&mut a)?;
        random(&mut b)?;
        mixed(&mut c, &a);
        mixed(&mut c, &b);
        for place in &mut self.places {
            place.add(&head, [&a, &b, &c])?;
        }
        self.number += 1;
        if last {
            self.save = head.save;
        }
        (fresh.blocks, fresh.data) = (Vec::new(), Vec::new());
        Ok(())
    }

    /// Open the files from any two places, and put them where they are worked with.
    fn open(given: &Value) -> Result<Result<Vault, Value>, String> {
        let (take, leave, only) = asked(given)?;
        let dirs: Vec<PathBuf> = given["places"].as_array().filter(|p| p.len() == 2).ok_or("Two places are needed.")?.iter().map(|p| PathBuf::from(p.as_str().unwrap_or(""))).collect();
        let lock = locked(&dirs[0])?;
        let sets = |dir: &Path| -> Result<Vec<String>, String> {
            let mut out: Vec<String> = fs::read_dir(dir).map_err(trouble(dir))?.flatten().filter_map(|e| e.file_name().into_string().ok()).filter(|n| n.len() == 32 && n.bytes().all(|b| b.is_ascii_hexdigit())).collect();
            out.sort();
            Ok(out)
        };
        let (here, there) = (sets(&dirs[0])?, sets(&dirs[1])?);
        let epochs = |dir: &Path, set: &str| -> Vec<u32> { fs::read_dir(dir.join(set)).into_iter().flatten().flatten().filter_map(|e| e.file_name().to_str()?.strip_suffix(".parts")?.parse().ok()).collect() };
        let whole = |dir: &Path, set: &str, epoch: u32| heads(&log(dir, set, epoch)).map(|(h, held)| (h, held));
        let mut best = None;
        let mut newest = [0, 0]; // The last whole save that each place says it has.
        for set in here.iter().rev().filter(|s| there.contains(s)) {
            let (mine, theirs) = (epochs(&dirs[0], set), epochs(&dirs[1], set));
            for (i, (dir, all)) in [(&dirs[0], &mine), (&dirs[1], &theirs)].into_iter().enumerate() {
                for e in all {
                    newest[i] = whole(dir, set, *e)?.0.iter().filter(|(h, _)| h.last).map(|(h, _)| h.save).max().unwrap_or(0).max(newest[i]);
                }
            }
            let mut both: Vec<u32> = mine.into_iter().filter(|e| theirs.contains(e)).collect();
            both.sort_unstable();
            for epoch in both.into_iter().rev() {
                if let Some(found) = Opened::new(&dirs, set, epoch)? {
                    best = Some(found);
                    break;
                }
            }
            if best.is_some() {
                break;
            }
            newest = [0, 0];
        }
        let Some(read) = best else { return Err("These two don't belong together.".into()) };
        let missed = newest[0].max(newest[1]).saturating_sub(read.save);
        // If the power went during a save, both places have the beginning of it. An older copy ends where a save ended.
        let ends: Vec<u64> = dirs.iter().map(|d| fs::metadata(log(d, &read.set, read.epoch)).map_or(0, |m| m.len())).collect();
        let cut = missed < 2 && ends.iter().zip(&read.ends).any(|(is, was)| is > was);
        let older = missed > 0 && !ends.iter().zip(&read.ends).all(|(is, was)| is > was);
        if (older || missed > 1) && given["accept"].as_u64() != Some(read.save) {
            return Ok(Err(json!({"old": {"save": read.save, "at": read.at, "missed": missed, "behind": if newest[0] < newest[1] { 0 } else { 1 }}})));
        }
        let mut vault = Vault { set: read.set.clone(), epoch: read.epoch, save: read.save, number: read.number, places: Vec::new(), held: Held::default(), take, leave, only, broken: false, cut: cut && !older, _lock: lock };
        vault.lay(&read)?;
        for (i, dir) in dirs.iter().enumerate() {
            for later in epochs(dir, &read.set).into_iter().filter(|e| *e > read.epoch) {
                fs::remove_file(log(dir, &read.set, later)).map_err(trouble(dir))?;
            }
            let mut place = Place::new(dir, read.holds[i], &read.set, read.epoch)?;
            if place.end != read.ends[i] {
                place.cut(read.ends[i])?;
            }
            vault.places.push(place);
        }
        if older || missed > 1 {
            vault.shorten()?; // What follows is another history than the one that a spare may know.
        }
        Ok(Ok(vault))
    }

    /// Write every file that was open at the last save.
    fn lay(&mut self, read: &Opened) -> Result<(), String> {
        for (name, known) in &read.files {
            let (top, rest) = inside(&self.take, name).ok_or("These parts name a file that can't be right.")?;
            let path = top.join(rest);
            private(path.parent().unwrap()).map_err(trouble(&path))?;
            let mut out = OpenOptions::new().write(true).create(true).truncate(true).mode(known.mode).open(&path).map_err(trouble(&path))?;
            let mut size = 0;
            for id in &known.blocks {
                let block = read.block(*id)?;
                size += block.len() as u64;
                out.write_all(&block).map_err(trouble(&path))?;
            }
            if size != known.size {
                return Err("A file is not as long as it was. The parts are damaged.".into());
            }
            let facts = out.metadata().map_err(trouble(&path))?;
            self.held.files.insert(name.clone(), Known { seen: seen(&facts), ..known.clone() });
        }
        self.held.ids = read.blocks.iter().map(|(id, b)| (b.hash, *id)).collect();
        self.held.next = read.blocks.keys().max().map_or(0, |n| n + 1);
        Ok(())
    }

    /// Bring a third place up to date. Its parts are copied from the two others, so nothing is opened for it.
    fn spare(&mut self, given: &Value) -> Result<Value, String> {
        let dir = Path::new(word(given, "path")?);
        let holds = [*b"ab", *b"bc", *b"ca"].into_iter().find(|w| !self.places.iter().any(|p| p.holds == *w)).ok_or("All three places are there already.")?;
        if self.places.iter().any(|p| p.dir == dir) {
            return Err("Each place has to be another one.".into());
        }
        private(dir).map_err(trouble(dir))?;
        let mut place = Place::new(dir, holds, &self.set, self.epoch)?;
        let (own, _) = heads(&place.path)?;
        let (first, _) = heads(&self.places[0].path)?;
        let (second, _) = heads(&self.places[1].path)?;
        // Of a list that isn't the beginning of the present one, nothing is kept.
        let mut same = 0;
        if let Some((head, at)) = own.last().filter(|_| own.len() <= first.len() && own.iter().zip(&first).all(|(x, y)| x.0 == y.0)) {
            let held = File::open(&place.path).ok().and_then(|mut f| parts(&mut f, head, holds, *at));
            let there = self.places[0].holds;
            let letter = there.iter().find(|l| holds.contains(l)).unwrap(); // Any two places share one part.
            let mine = File::open(&self.places[0].path).ok().and_then(|mut f| parts(&mut f, head, there, *at));
            let part = |both: Option<[Vec<u8>; 2]>, holds: [u8; 2]| both.map(|[x, y]| if holds[0] == *letter { x } else { y });
            if held.is_some() && part(held, holds) == part(mine, there) {
                same = own.len();
            }
        }
        place.cut(own[..same].last().map_or(0, |(h, at)| at + h.size()))?;
        for (one, two) in first.iter().zip(&second).skip(same) {
            let mut abc: [Vec<u8>; 3] = Default::default();
            for (place, (head, at)) in self.places.iter_mut().zip([one, two]) {
                let mut file = File::open(&place.path).map_err(trouble(&place.path))?;
                let held = parts(&mut file, head, place.holds, *at).ok_or("A part can't be read, so the spare wasn't brought up to date.")?;
                for (letter, part) in place.holds.iter().zip(held) {
                    abc[usize::from(letter - b'a')] = part;
                }
            }
            place.add(&one.0, [&abc[0], &abc[1], &abc[2]])?;
        }
        place.settle()?;
        self.only_this(dir);
        let at = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0.0, |d| d.as_secs_f64());
        let note = json!({"set": self.set, "epoch": self.epoch, "save": self.save, "at": at});
        for p in self.places.iter().map(|p| &p.dir) {
            let (draft, name) = (p.join("spare.part"), p.join("spare.json"));
            fs::write(&draft, note.to_string()).and_then(|()| fs::rename(&draft, &name)).map_err(trouble(&name))?;
        }
        self.tidy(self.epoch);
        for old in 1..self.epoch {
            let _ = fs::remove_file(log(dir, &self.set, old));
        }
        Ok(note)
    }

    /// Lists that no place needs any more.
    fn tidy(&self, needed: u32) {
        for p in &self.places {
            for e in 1..self.epoch {
                if e != needed {
                    let _ = fs::remove_file(log(&p.dir, &self.set, e));
                }
            }
        }
    }

    /// Whether the list is mostly history by now.
    fn long(&self) -> bool {
        self.places[0].end / 2 > 3 * self.held.files.values().map(|k| k.size).sum::<u64>() + (MOST as u64) * 2
    }

    /// Start a new list that begins with every file as it is now. The old one stays while the spare still needs it.
    fn shorten(&mut self) -> Result<(), String> {
        let next = self.epoch + 1;
        let fresh = self.places.iter().map(|p| Place::new(&p.dir, p.holds, &self.set, next)).collect::<Result<Vec<_>, _>>()?;
        let old = std::mem::replace(&mut self.places, fresh);
        let held = std::mem::take(&mut self.held);
        self.epoch = next;
        if let Err(why) = self.save(true) {
            for p in std::mem::replace(&mut self.places, old) {
                let _ = fs::remove_file(&p.path);
            }
            (self.epoch, self.held) = (next - 1, held);
            return Err(why);
        }
        let spare = fs::read(self.places[0].dir.join("spare.json")).ok().and_then(|raw| serde_json::from_slice::<Value>(&raw).ok());
        self.tidy(spare.filter(|s| s["set"] == json!(self.set)).and_then(|s| s["epoch"].as_u64()).map_or(0, |e| e as u32));
        Ok(())
    }

    /// The same few bytes at both places, and what they say together, so that a person can see what each one holds.
    fn peek(&self) -> Result<Value, String> {
        let gone = "Nothing was saved yet.";
        let (all, _) = heads(&self.places[0].path)?;
        let (head, at) = all.iter().rev().find(|(h, _)| h.last).ok_or(gone)?;
        let mut abc: [Option<Vec<u8>>; 3] = Default::default();
        for place in &self.places {
            let mut file = File::open(&place.path).map_err(trouble(&place.path))?;
            for (letter, part) in place.holds.iter().zip(parts(&mut file, head, place.holds, *at).ok_or(gone)?) {
                abc[usize::from(letter - b'a')] = Some(part);
            }
        }
        let [Some(a), Some(b), Some(c)] = abc else { return Err(gone.into()) };
        let from = SEAL + 4;
        let few = from..a.len().min(from + 96);
        let mut both = a[few.clone()].to_vec();
        mixed(&mut both, &b[few.clone()]);
        mixed(&mut both, &c[few.clone()]);
        let name = |holds: [u8; 2]| holds.map(|l| hex(&[&a, &b, &c][usize::from(l - b'a')][few.clone()]));
        Ok(json!({"places": self.places.iter().map(|p| name(p.holds)).collect::<Vec<_>>(), "together": String::from_utf8_lossy(&both)}))
    }

    fn view(&self) -> Value {
        json!({"save": self.save, "cut": self.cut, "epoch": self.epoch, "files": self.held.files.len(), "size": self.held.files.values().map(|k| k.size).sum::<u64>(), "kept": self.places[0].end})
    }
}

/// A file that changed just now can change again without its time showing it, since some disks only count seconds. It is always read again.
fn seen(facts: &fs::Metadata) -> (i64, i64, u64, u64) {
    let now = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs() as i64);
    if now - facts.mtime() < 3 { (now, -1, 0, 0) } else { (facts.mtime(), facts.mtime_nsec(), facts.ino(), facts.len()) }
}

struct Block {
    message: usize,
    at: usize,
    len: usize,
    hash: Hash,
}

/// What two places say together, checked message by message.
struct Opened {
    dirs: Vec<PathBuf>,
    set: String,
    epoch: u32,
    save: u64,
    number: u64,
    at: f64,
    holds: Vec<[u8; 2]>,
    ends: Vec<u64>,
    heads: Vec<[(Head, u64); 2]>,
    files: BTreeMap<String, Known>,
    blocks: HashMap<u64, Block>,
}

impl Opened {
    fn new(dirs: &[PathBuf], set: &str, epoch: u32) -> Result<Option<Opened>, String> {
        let (one, first) = heads(&log(&dirs[0], set, epoch))?;
        let (two, second) = heads(&log(&dirs[1], set, epoch))?;
        if one.is_empty() || two.is_empty() {
            return Ok(None);
        }
        if first == second {
            return Err("Both of these are the same part. Plug in the other one.".into());
        }
        let mut read = Opened { dirs: dirs.to_vec(), set: set.into(), epoch, save: 0, number: 0, at: 0.0, holds: vec![first, second], ends: vec![0, 0], heads: Vec::new(), files: BTreeMap::new(), blocks: HashMap::new() };
        let mut files = read.handles()?;
        let mut blocks = HashMap::new();
        for (x, y) in one.into_iter().zip(two) {
            if x.0 != y.0 {
                break;
            }
            let Some(plain) = plain(&mut files, &read.holds, &[x, y])? else { break }; // Cut off while it was written.
            let head = x.0;
            let (key, rest) = plain.split_at(32);
            let (seal, body) = rest.split_at(32);
            if sealed(key, &[set.as_bytes(), &epoch.to_le_bytes(), &head.bytes(*b"  "), body]) != *seal {
                return Err("Someone changed one of these two. Nothing was opened.".into());
            }
            read.heads.push([x, y]);
            let bad = "These parts can't be read by this Rattle OS.";
            let size = u32::from_le_bytes(body.get(..4).ok_or(bad)?.try_into().unwrap()) as usize;
            let index: Value = body.get(4..4 + size).and_then(|raw| serde_json::from_slice(raw).ok()).ok_or(bad)?;
            let mut at = 4 + size;
            for new in index["new"].as_array().into_iter().flatten() {
                let (id, len) = (new[0].as_u64().ok_or(bad)?, new[1].as_u64().ok_or(bad)? as usize);
                let data = body.get(at..at + len).ok_or(bad)?;
                blocks.insert(id, Block { message: read.heads.len() - 1, at: SEAL + at, len, hash: sum(&[data]) });
                at += len;
            }
            if !head.last {
                continue;
            }
            for name in index["gone"].as_array().into_iter().flatten().filter_map(Value::as_str) {
                read.files.remove(name);
            }
            for (name, f) in index["files"].as_object().into_iter().flatten() {
                let known = read.files.entry(name.clone()).or_default();
                known.size = f["size"].as_u64().ok_or(bad)?;
                known.mode = f["mode"].as_u64().ok_or(bad)? as u32;
                known.blocks.resize(known.size.div_ceil(BLOCK as u64) as usize, u64::MAX);
                for put in f["put"].as_array().into_iter().flatten() {
                    *known.blocks.get_mut(put[0].as_u64().ok_or(bad)? as usize).ok_or(bad)? = put[1].as_u64().ok_or(bad)?;
                }
            }
            read.blocks.extend(blocks.drain());
            (read.save, read.number, read.at) = (head.save, head.number, index["at"].as_f64().unwrap_or(0.0));
            read.ends = vec![x.1 + head.size(), y.1 + head.size()];
        }
        Ok((read.save > 0).then_some(read))
    }
}

/// What a message says, or nothing if it isn't whole at one of the places.
fn plain(files: &mut [File], holds: &[[u8; 2]], at: &[(Head, u64); 2]) -> Result<Option<Vec<u8>>, String> {
    let mut abc: [Option<Vec<u8>>; 3] = Default::default();
    for ((file, held), (head, at)) in files.iter_mut().zip(holds).zip(at) {
        let Some(both) = parts(file, head, *held, *at) else { return Ok(None) };
        for (letter, part) in held.iter().zip(both) {
            let slot = &mut abc[usize::from(letter - b'a')];
            // Two places share one part. If it isn't the same at both, one of them was changed.
            if slot.as_ref().is_some_and(|old| *old != part) {
                return Err("Someone changed one of these two. Nothing was opened.".into());
            }
            *slot = Some(part);
        }
    }
    let [Some(mut a), Some(b), Some(c)] = abc else { return Err("Both of these are the same part. Plug in the other one.".into()) };
    mixed(&mut a, &b);
    mixed(&mut a, &c);
    Ok((a.len() >= SEAL + 4).then_some(a))
}

impl Opened {
    fn handles(&self) -> Result<Vec<File>, String> {
        self.dirs.iter().map(|d| log(d, &self.set, self.epoch)).map(|p| File::open(&p).map_err(trouble(&p))).collect()
    }

    /// One block, read again and compared with what was checked before, since a stick could answer differently the second time.
    fn block(&self, id: u64) -> Result<Vec<u8>, String> {
        let gone = "A part of a file is missing. The parts are damaged.";
        let b = self.blocks.get(&id).ok_or(gone)?;
        let mut out = vec![0; b.len];
        let mut seen: [Option<Vec<u8>>; 3] = Default::default();
        for ((mut file, held), (head, at)) in self.handles()?.into_iter().zip(&self.holds).zip(self.heads[b.message]) {
            for (i, letter) in held.iter().enumerate() {
                let mut part = vec![0; b.len];
                let from = at + HEAD as u64 + i as u64 * head.len + b.at as u64;
                file.seek(SeekFrom::Start(from)).and_then(|_| file.read_exact(&mut part)).map_err(|_| gone)?;
                seen[usize::from(letter - b'a')] = Some(part);
            }
        }
        seen.iter().flatten().for_each(|part| mixed(&mut out, part));
        (sum(&[&out]) == b.hash).then_some(out).ok_or_else(|| "Someone changed one of these two while it was read.".into())
    }
}

pub fn run() -> Result<Value, String> {
    let (stdin, mut stdout, mut vault) = (std::io::stdin(), std::io::stdout(), None);
    for line in stdin.lock().lines() {
        let line = line.map_err(|e| e.to_string())?;
        let said = serde_json::from_str(&line).map_err(|e| format!("The request can't be read: {e}")).and_then(|given: Value| answer(&mut vault, &given));
        writeln!(stdout, "{}", said.unwrap_or_else(|why| json!({"error": why}))).and_then(|()| stdout.flush()).map_err(|e| e.to_string())?;
    }
    Ok(Value::Null)
}

fn answer(vault: &mut Option<Vault>, given: &Value) -> Result<Value, String> {
    let what = word(given, "do")?;
    match what {
        "begin" => {
            *vault = None; // Ends the lock of the one before.
            Ok(vault.insert(Vault::begin(given)?).view())
        }
        "open" => {
            *vault = None;
            Ok(match Vault::open(given)? {
                Ok(opened) => vault.insert(opened).view(),
                Err(old) => old,
            })
        }
        _ => {
            let vault = vault.as_mut().ok_or("Nothing is open.")?;
            match what {
                "save" => {
                    let said = vault.save(false)?;
                    if vault.long() {
                        vault.shorten()?;
                    }
                    Ok(said)
                }
                "spare" => vault.spare(given),
                "peek" => vault.peek(),
                "view" => Ok(vault.view()),
                _ => Err("Unknown request".into()),
            }
        }
    }
}

#[cfg(test)]
thread_local!(static MEANWHILE: std::cell::Cell<Option<Box<dyn FnMut(&str, usize)>>> = const { std::cell::Cell::new(None) }); // What another program does during a save.
#[cfg(test)]
fn meanwhile(file: &str, blocks: usize) {
    if let Some(mut does) = MEANWHILE.take() {
        does(file, blocks);
        MEANWHILE.set(Some(does));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::sqlite::Cell;

    struct Room(PathBuf);

    impl Room {
        fn new(name: &str) -> Room {
            let dir = std::env::temp_dir().join(format!("rattleos-split-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(dir.join("work")).unwrap();
            Room(dir)
        }

        fn at(&self, name: &str) -> PathBuf {
            self.0.join(name)
        }

        fn write(&self, name: &str, data: &[u8]) {
            let path = self.at("work").join(name);
            fs::create_dir_all(path.parent().unwrap()).unwrap();
            fs::write(path, data).unwrap();
        }

        fn begin(&self) -> Vault {
            Vault::begin(&json!({"take": {"records": self.at("work")}, "leave": ["records/tools"], "places": [{"path": self.at("computer"), "holds": "ab"}, {"path": self.at("stick"), "holds": "bc"}]})).unwrap()
        }

        fn open(&self, one: &str, two: &str, to: &str, accept: Option<u64>) -> Result<Result<Vault, Value>, String> {
            let _ = fs::remove_dir_all(self.at(to));
            fs::create_dir_all(self.at(to)).unwrap();
            Vault::open(&json!({"take": {"records": self.at(to)}, "places": [self.at(one), self.at(two)], "accept": accept}))
        }

        fn list(&self, place: &str) -> PathBuf {
            let mut all: Vec<PathBuf> = fs::read_dir(self.at(place)).unwrap().flatten().map(|e| e.path()).filter(|p| p.is_dir()).flat_map(|p| fs::read_dir(p).unwrap().flatten().map(|e| e.path())).collect();
            all.sort();
            all.pop().unwrap()
        }

        fn copy(&self, from: &str, to: &str) {
            let _ = fs::remove_dir_all(self.at(to));
            for set in fs::read_dir(self.at(from)).unwrap().flatten().filter(|e| e.path().is_dir()) {
                let there = self.at(to).join(set.file_name());
                fs::create_dir_all(&there).unwrap();
                for f in fs::read_dir(set.path()).unwrap().flatten() {
                    fs::copy(f.path(), there.join(f.file_name())).unwrap();
                }
            }
        }
    }

    impl Drop for Room {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn all(dir: &Path) -> BTreeMap<String, Vec<u8>> {
        let (mut out, mut open) = (BTreeMap::new(), vec![dir.to_path_buf()]);
        while let Some(at) = open.pop() {
            for e in fs::read_dir(at).unwrap().flatten() {
                if e.path().is_dir() { open.push(e.path()) } else { out.insert(e.path().strip_prefix(dir).unwrap().display().to_string(), fs::read(e.path()).unwrap()); }
            }
        }
        out
    }

    fn opened(found: Result<Result<Vault, Value>, String>) -> Vault {
        found.unwrap().unwrap_or_else(|old| panic!("{old}"))
    }

    #[test]
    fn the_seal_is_the_one_of_rfc_4231() {
        assert_eq!(hex(&sealed(b"Jefe", &[b"what do ya want ", b"for nothing?"])), "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843");
    }

    #[test]
    fn any_two_places_open_it_and_one_says_nothing() {
        let room = Room::new("two");
        let secret = "The price is 41.20 and nobody may know. ".repeat(5000);
        room.write("a/prices.txt", secret.as_bytes());
        room.write("empty", b"");
        room.write("tools/program", b"not taken");
        let mut vault = room.begin();
        assert!(vault.peek().unwrap()["together"].as_str().unwrap().contains(r#"{"all":true"#));
        room.write("late.txt", secret[..70_001].as_bytes());
        fs::remove_file(room.at("work/empty")).unwrap();
        vault.save(false).unwrap();
        vault.spare(&json!({"path": room.at("spare")})).unwrap();
        drop(vault);
        fs::remove_dir_all(room.at("work/tools")).unwrap();
        for (one, two) in [("computer", "stick"), ("stick", "spare"), ("spare", "computer"), ("stick", "computer")] {
            drop(opened(room.open(one, two, "out", None)));
            assert_eq!(all(&room.at("out")), all(&room.at("work")), "{one} {two}");
        }
        for place in ["computer", "stick", "spare"] {
            let raw = fs::read(room.list(place)).unwrap();
            let (head, holds) = Head::read(raw[..HEAD].try_into().unwrap()).unwrap();
            let [x, y] = parts(&mut File::open(room.list(place)).unwrap(), &head, holds, 0).unwrap();
            let mut both = x.clone();
            mixed(&mut both, &y);
            for part in [&x, &y, &both] {
                assert!(!part.windows(9).any(|w| w == b"The price"));
                // Every value of a byte is about as frequent as any other: chi-square with 255 degrees, beyond 6 deviations.
                let mut counts = [0f64; 256];
                part.iter().for_each(|b| counts[usize::from(*b)] += 1.0);
                let each = part.len() as f64 / 256.0;
                let chi: f64 = counts.iter().map(|c| (c - each).powi(2) / each).sum();
                assert!((chi - 255.0).abs() < 6.0 * 510f64.sqrt(), "{place} {chi}");
            }
            assert!(room.open(place, place, "out", None).is_err());
        }
    }

    #[test]
    fn a_change_to_one_place_is_noticed_wherever_it_is() {
        let room = Room::new("change");
        room.write("a.txt", &[7; 3000]);
        drop(room.begin());
        let good = fs::read(room.list("stick")).unwrap();
        for at in (HEAD..good.len() - 32).step_by(97) {
            let mut bad = good.clone();
            bad[at] ^= 1;
            let end = bad.len() - 32;
            let check = sum(&[&bad[..end]]); // Whoever changes it can also make the list look whole.
            bad[end..].copy_from_slice(&check);
            fs::write(room.list("stick"), &bad).unwrap();
            let why = room.open("computer", "stick", "out", None).err().unwrap();
            assert!(why.contains("Someone changed"), "{at}: {why}");
            assert!(all(&room.at("out")).is_empty());
        }
    }

    #[test]
    fn a_save_that_was_cut_off_never_counts() {
        let room = Room::new("cut");
        room.write("a.txt", b"first");
        let mut vault = room.begin();
        let before = fs::metadata(room.list("stick")).unwrap().len();
        room.write("a.txt", b"second");
        vault.save(false).unwrap();
        drop(vault);
        let whole = fs::read(room.list("stick")).unwrap();
        let here = fs::read(room.list("computer")).unwrap();
        // Nothing of the last save on one of them could also mean an older copy, so a person decides.
        fs::write(room.list("stick"), &whole[..before as usize]).unwrap();
        assert!(room.open("computer", "stick", "out", None).unwrap().is_err());
        for end in (before as usize + 1..whole.len()).step_by(13) {
            fs::write(room.list("stick"), &whole[..end]).unwrap();
            fs::write(room.list("computer"), &here).unwrap();
            let mut vault = opened(room.open("computer", "stick", "out", None));
            assert_eq!(fs::read(room.at("out/a.txt")).unwrap(), b"first", "{end}");
            assert!(vault.cut);
            fs::write(room.at("out/a.txt"), b"third").unwrap();
            vault.save(false).unwrap();
            drop(vault);
            drop(opened(room.open("computer", "stick", "out", None)));
            assert_eq!(fs::read(room.at("out/a.txt")).unwrap(), b"third", "{end}");
        }
    }

    #[test]
    fn an_older_stick_is_never_opened_unasked() {
        let room = Room::new("old");
        room.write("a.txt", b"one");
        let mut vault = room.begin();
        room.copy("stick", "older");
        for text in ["two", "three", "four"] {
            room.write("a.txt", text.as_bytes());
            vault.save(false).unwrap();
        }
        vault.spare(&json!({"path": room.at("spare")})).unwrap();
        drop(vault);
        let Ok(Err(old)) = room.open("computer", "older", "out", None) else { panic!("It opened an older one") };
        assert_eq!((old["old"]["missed"].as_u64(), old["old"]["save"].as_u64()), (Some(3), Some(1)));
        assert!(all(&room.at("out")).is_empty());
        // Someone who means it can. What follows is a history of its own, which a spare of the other one doesn't get mixed into.
        let mut vault = opened(room.open("computer", "older", "out", Some(1)));
        assert_eq!(fs::read(room.at("out/a.txt")).unwrap(), b"one");
        for n in 0..3 {
            fs::write(room.at("out/a.txt"), format!("new {n}")).unwrap();
            vault.save(false).unwrap();
        }
        vault.spare(&json!({"path": room.at("spare")})).unwrap();
        drop(vault);
        drop(opened(room.open("older", "spare", "out", None)));
        assert_eq!(fs::read(room.at("out/a.txt")).unwrap(), b"new 2");
    }

    #[test]
    fn a_spare_that_is_one_save_behind_is_asked_about() {
        let room = Room::new("one");
        room.write("a.txt", b"one");
        let mut vault = room.begin();
        vault.spare(&json!({"path": room.at("spare")})).unwrap();
        room.write("a.txt", b"two"); // A person did this, and was told that it was kept.
        vault.save(false).unwrap();
        drop(vault);
        for (one, two) in [("computer", "spare"), ("stick", "spare")] {
            let Ok(Err(old)) = room.open(one, two, "out", None) else { panic!("It opened an older one") };
            assert_eq!((old["old"]["missed"].as_u64(), old["old"]["behind"].as_u64()), (Some(1), Some(1)));
        }
        let vault = opened(room.open("computer", "stick", "out", None));
        assert_eq!((fs::read(room.at("out/a.txt")).unwrap(), vault.cut), (b"two".to_vec(), false));
    }

    #[test]
    fn a_long_history_is_shortened_and_the_spare_still_opens() {
        let room = Room::new("long");
        room.write("a.bin", &vec![1; 300_000]);
        let mut vault = room.begin();
        vault.spare(&json!({"path": room.at("spare")})).unwrap();
        room.write("a.bin", &vec![2; 300_000]);
        vault.save(false).unwrap();
        vault.shorten().unwrap();
        vault.shorten().unwrap();
        room.write("b.txt", b"later");
        vault.save(false).unwrap();
        // The spare is behind, and still opens with either of the others.
        for with in ["computer", "stick"] {
            room.copy(with, "with");
            room.copy("spare", "saved");
            let Ok(Err(old)) = room.open("with", "saved", "out", None) else { panic!() };
            drop(opened(room.open("with", "saved", "out", old["old"]["save"].as_u64())));
            assert_eq!(fs::read(room.at("out/a.bin")).unwrap(), vec![1; 300_000]);
        }
        vault.spare(&json!({"path": room.at("spare")})).unwrap();
        for place in ["computer", "stick", "spare"] {
            assert_eq!(fs::read_dir(room.list(place).parent().unwrap()).unwrap().count(), 1, "{place}");
        }
        drop(vault);
        drop(opened(room.open("stick", "spare", "out", None)));
        assert_eq!(all(&room.at("out")), all(&room.at("work")));
    }

    #[test]
    fn a_lost_stick_opens_nothing_after_a_new_one_was_made() {
        let room = Room::new("lost");
        room.write("a.txt", b"one");
        drop(room.begin());
        room.copy("stick", "lost");
        drop(room.begin());
        assert!(room.open("computer", "lost", "out", None).err().unwrap().contains("don't belong"));
        drop(opened(room.open("computer", "stick", "out", None)));
        assert_eq!(fs::read_dir(room.at("stick")).unwrap().count(), 1);
    }

    #[test]
    fn the_parts_are_never_part_of_what_is_split() {
        let room = Room::new("inside");
        room.write("company/a.txt", b"mine");
        room.write("other/b.txt", b"not mine");
        let take = |to: &str| json!({"records": room.at(to)});
        let places = [room.at("work/parts"), room.at("stick")];
        let mut vault = Vault::begin(&json!({"take": take("work"), "places": [{"path": places[0], "holds": "ab"}, {"path": places[1], "holds": "bc"}]})).unwrap();
        assert_eq!(vault.held.files.len(), 2);
        for _ in 0..3 {
            vault.save(false).unwrap();
        }
        assert!(vault.places[0].end < 5000);
        drop(vault);
        let mut vault = Vault::begin(&json!({"take": take("work"), "only": ["records/company"], "places": [{"path": places[0], "holds": "ab"}, {"path": places[1], "holds": "bc"}]})).unwrap();
        vault.save(false).unwrap();
        drop(vault);
        fs::create_dir_all(room.at("out")).unwrap();
        drop(opened(Vault::open(&json!({"take": take("out"), "places": places}))));
        assert_eq!(all(&room.at("out")).into_keys().collect::<Vec<_>>(), ["company/a.txt"]);
    }

    /// Stops the writers, also when a check fails. Otherwise they go on, and nobody learns what failed.
    struct Stops<'a>(&'a std::sync::atomic::AtomicBool);
    impl Drop for Stops<'_> {
        fn drop(&mut self) {
            self.0.store(true, std::sync::atomic::Ordering::Relaxed);
        }
    }

    #[test]
    fn a_database_is_whole_while_it_is_written_to() {
        let room = Room::new("base");
        for (file, mode) in [("undo.sqlite", "DELETE"), ("log.sqlite", "WAL")] {
            let db = Db::open(&room.at("work").join(file), true).unwrap();
            db.run(&format!("PRAGMA journal_mode={mode}"), &[]).unwrap();
            db.run("CREATE TABLE t(a INTEGER, b TEXT)", &[]).unwrap();
        }
        let mut vault = room.begin();
        let stop = std::sync::atomic::AtomicBool::new(false);
        std::thread::scope(|s| {
            let _stops = Stops(&stop);
            for file in ["undo.sqlite", "log.sqlite"] {
                let (path, stop) = (room.at("work").join(file), &stop);
                s.spawn(move || {
                    let db = Db::open(&path, false).unwrap();
                    db.run("PRAGMA fullfsync=OFF", &[]).unwrap();
                    db.run("PRAGMA synchronous=OFF", &[]).unwrap();
                    let mut n = 0;
                    while !stop.load(std::sync::atomic::Ordering::Relaxed) {
                        // Two rows at a time that cancel each other, spread over many pages.
                        db.whole(|| { for sign in [1, -1] { db.run("INSERT INTO t VALUES(?, ?)", &[Cell::Int(sign * n), Cell::Text("x".repeat(3000))])?; } if n % 300 == 299 { db.run("DELETE FROM t", &[])?; } Ok(()) }).unwrap();
                        n += 1; // Emptied now and then, or a slow disk would never catch up with a file that only grows.
                        std::thread::sleep(std::time::Duration::from_millis(1));
                    }
                });
            }
            for round in 0..12 {
                std::thread::sleep(std::time::Duration::from_millis(20));
                vault.save(false).unwrap();
                room.copy("computer", "c");
                room.copy("stick", "s");
                drop(opened(room.open("c", "s", "out", None)));
                for file in ["undo.sqlite", "log.sqlite"] {
                    let db = Db::open(&room.at("out").join(file), false).unwrap();
                    assert_eq!(db.all("PRAGMA integrity_check", &[]), Ok(vec![vec![Cell::Text("ok".into())]]), "{file} {round}");
                    let row = &db.all("SELECT coalesce(sum(a), 0), count(*) % 2 FROM t", &[]).unwrap()[0];
                    assert_eq!(row, &[Cell::Int(0), Cell::Int(0)], "{file} {round}");
                }
            }
        });
    }

    /// What the copy of `file` holds, after a save during which `meanwhile` is called with each file and the number of blocks read so far.
    fn saved(room: &Room, vault: &mut Vault, file: &str, meanwhile: impl FnMut(&str, usize) + 'static) -> PathBuf {
        MEANWHILE.set(Some(Box::new(meanwhile)));
        let done = vault.save(false);
        MEANWHILE.set(None);
        done.unwrap();
        room.copy("computer", "c");
        room.copy("stick", "s");
        drop(opened(room.open("c", "s", "out", None)));
        room.at("out").join(file)
    }

    fn logged(room: &Room) -> PathBuf {
        let path = room.at("work").join("log.sqlite");
        let db = Db::open(&path, true).unwrap();
        db.run("PRAGMA journal_mode=WAL", &[]).unwrap();
        db.run("CREATE TABLE t(a INTEGER PRIMARY KEY, b TEXT)", &[]).unwrap();
        drop(db);
        ["wal", "shm"].iter().for_each(|end| drop(fs::remove_file(format!("{}-{end}", path.display())))); // Some systems leave them there.
        path
    }

    fn fill(db: &Db, word: &str) {
        db.run("PRAGMA synchronous=OFF", &[]).unwrap();
        for n in 0..90 { // One at a time, for a log counts up to the last write that was finished.
            db.run("INSERT OR REPLACE INTO t VALUES(?, ? || hex(zeroblob(1500)))", &[Cell::Int(n), Cell::Text(word.into())]).unwrap();
        }
    }

    #[test]
    fn a_log_that_begins_anew_while_it_is_read() {
        let room = Room::new("anew");
        let mut vault = room.begin(); // It saves once by itself, so what matters comes after that.
        let path = logged(&room);
        let db = Db::open(&path, false).unwrap();
        for word in ["one", "two", "three"] {
            fill(&db, word); // The log holds three versions of each page,
        }
        db.all("PRAGMA wal_checkpoint(PASSIVE)", &[]).unwrap(); // and the database the last one. So the next writer begins the log anew.
        let mut once = true;
        let copy = saved(&room, &mut vault, "log.sqlite", move |file, blocks| if file.ends_with("-wal") && blocks == 1 && std::mem::take(&mut once) { fill(&db, "four"); });
        let copy = Db::open(&copy, false).unwrap();
        assert_eq!(copy.all("PRAGMA integrity_check", &[]), Ok(vec![vec![Cell::Text("ok".into())]]));
        let words = copy.all("SELECT DISTINCT substr(b, 1, 3) FROM t", &[]).unwrap();
        assert!(words == [[Cell::Text("thr".into())]] || words == [[Cell::Text("fou".into())]], "{words:?}"); // One moment, and never a mix of two.
    }

    #[test]
    fn a_log_that_comes_after_the_files_were_listed() {
        let room = Room::new("late");
        let mut vault = room.begin(); // It saves once by itself, so what matters comes after that.
        let path = logged(&room);
        let copy = saved(&room, &mut vault, "log.sqlite", { let mut held = Vec::new(); move |file, _| if file.is_empty() { held.push(Db::open(&path, false).unwrap()); fill(&held[0], "one"); } });
        assert_eq!(Db::open(&copy, false).unwrap().all("SELECT count(*) FROM t", &[]), Ok(vec![vec![Cell::Int(90)]]));
    }

    #[test]
    fn a_file_that_never_stops_growing_ends() {
        let room = Room::new("grows");
        let mut vault = room.begin(); // It saves once by itself, so what matters comes after that.
        room.write("grows.txt", &[b'x'; BLOCK + 5]);
        let path = room.at("work").join("grows.txt");
        let mut file = OpenOptions::new().append(true).open(path).unwrap();
        let copy = saved(&room, &mut vault, "grows.txt", move |_, blocks| if blocks < 500 { file.write_all(&[b'y'; BLOCK]).unwrap(); });
        assert!(fs::metadata(copy).unwrap().len() <= 3 * BLOCK as u64);
    }

    #[test]
    fn whatever_is_done_comes_back_the_same() {
        let room = Room::new("any");
        room.write("start", b"x");
        let mut vault = room.begin();
        let mut seed = 7u64;
        let mut next = |most: u64| { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; seed % most };
        for round in 0..120 {
            let name = format!("d{}/f{}", next(3), next(5));
            let path = room.at("work").join(&name);
            match next(4) {
                0 => { let _ = fs::remove_file(&path); }
                1 if path.is_file() => {
                    let mut data = fs::read(&path).unwrap();
                    if !data.is_empty() { let at = next(data.len() as u64) as usize; data[at] ^= 255; }
                    data.extend(vec![next(256) as u8; next(9000) as usize]);
                    room.write(&name, &data);
                }
                _ => room.write(&name, &(0..next(200_000)).map(|i| (i / 5000) as u8).collect::<Vec<_>>()),
            }
            vault.save(false).unwrap();
            match round % 30 {
                9 => { vault.spare(&json!({"path": room.at("spare")})).unwrap(); }
                19 => vault.shorten().unwrap(),
                29 => {
                    drop(vault);
                    vault = opened(room.open("computer", "stick", "out", None));
                    assert_eq!(all(&room.at("out")), all(&room.at("work")), "{round}");
                    vault.take.insert("records".into(), room.at("work"));
                }
                _ => {}
            }
        }
        vault.spare(&json!({"path": room.at("spare")})).unwrap();
        drop(vault);
        drop(opened(room.open("spare", "stick", "out", None)));
        assert_eq!(all(&room.at("out")), all(&room.at("work")));
    }
}

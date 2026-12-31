//! What people told Rattle OS to remember, in their own words. No model reads any of it here.
//!
//!   {"do": "read", "text", "today"}                    ->  {"way": "keep" | "forget" | "todo" | "maybe" | "", "text", "until", "changes"}
//!   {"do": "near", "question", "today", "facts"}       ->  {"facts": [{"id", "share", "past"}], "unknown": [...]}
//!   {"do": "clash", "text", "facts"}                   ->  {"facts": [{"id", "share"}]}
//!
//! A sentence is kept as it was said. What is worked out beside it is until when it holds, and which older sentence it may replace. Whether
//! it does, a person decides: "Hartwell wants boxes" and "Hartwell wants its invoice by email" look alike and are both true.

use crate::{ask::{span, split}, base::days, dated, own, supply::date};
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};

const KEEP: [&str; 34] = ["please remember that", "please remember", "can you remember that", "remember that", "remember this", "remember", "please note that", "please note", "note that", "note to self", "note", "make a note that", "make a note", "take a note that", "take a note", "write down that", "write down", "keep in mind that", "keep in mind",
    "bear in mind that", "bear in mind", "don't forget that", "don't forget", "dont forget that", "dont forget", "for the record", "fyi", "just so you know", "so you know", "heads up", "by the way", "btw", "save this", "for next time"];
const TODO: [&str; 6] = ["remember to", "don't forget to", "dont forget to", "remind me", "make a note to", "please remember to"];
const FORGET: [&str; 15] = ["forget what i said about", "forget what i told you about", "forget everything about", "forget all about", "forget about", "forget that", "forget the part about", "forget", "delete what i said about", "delete the note about", "delete the note that", "remove the note about", "erase what i said about", "drop what i said about", "stop remembering"];
/// Before the sentence itself, and saying nothing that lasts.
const LEAD: [&str; 26] = ["actually", "ok", "okay", "oh", "also", "and", "so", "hey", "hi", "please", "one more thing", "another thing", "one more", "update", "correction", "scratch that", "quick note", "from now on", "as of now", "as of today", "just", "well", "um", "uh", "right", "that"];
/// Words that say that something else was true before.
const CHANGED: &str = "actually now starting starts bumped retired quit mind anymore longer instead changed change changes switched switch moved moves new update updated correction corrected no_longer since used replaced replaces replacing instead";
/// What people say for the same thing. The first word of each line stands for all of it.
const SAME: [&str; 47] = [
    "piece pieces each apiece",
    "call phone telephone ring dial reach contact speak talk", "open opens opening hours close closes closed closing shut lock", "away off out vacation holiday leave pto absent sick gone", "code pin password combination passcode login", "boss owner manager chief lead leads leader charge runs responsible head",
    "pay payment pays paid terms net checks", "invoice bill billing invoices statement", "deliver delivery deliveries ship shipping shipment drop drops truck freight unload unloads haul driver drivers", "want wants like likes prefer prefers preferred need needs insist insists ask asks require requires has must", "discount percent % markdown special deal",
    "kept keep store stored live lives lies sits located stands hang hangs find shelf", "email emailed mail", "start starts begin begins", "end ends finish finishes stop stops", "minimum least min smallest", "maximum most max limit cap up", "price cost costs charge charges charging fee rate $",
    "person contact who guy lady rep representative", "allergic allergy allergies intolerant", "meeting meet meets meetings session", "repair fix fixes service technician mechanic maintenance trouble broken breaks acts start", "backup substitute cover covers covering stand fill fills instead", "pallet pallets skid skids", "box boxes carton cartons case cases",
    "return returns returned refund restocking", "lunch break noon", "car van vehicle parking park parks", "wifi network internet wireless", "order orders ordering buy purchase po", "before ahead advance earlier notice early inside within", "approve approval approves sign signs signature signoff initials initial authorize authorized okay", "quote quotes estimate offer",
    "birthday born", "teach train training trains trained", "allowed certified permitted allow may", "supplier vendor vendors suppliers", "customer client account customers accounts", "inventory count stocktake counting", "number numbers figure figures sheet report", "late overdue behind", "guest visitor visitors guests", "forklift lift", "form format paperwork copy document", "swap swaps swapped change changes changed replace replaces replaced",
    "daily everyday", "staged stage aside staging",
];
/// Words of a question that a fact doesn't have to answer to.
const SMALL: &str = "remember remind told tell said say know again thing things stuff way right still use uses used supposed usually currently current today now anything something someone somebody anyone anybody people guy they them their he she his her him us our we my me i you your it its that this there here one ones get got go goes going have has had do does did done be is are was were been will would can could should may might must let lets make makes made take takes took put look check see let give gave handle handles deal work works case about for of on in at to from with by as and or if than then so but not no any all some each every other what which who whom whose when where why how much many long often kind sort type name called please";

fn begins<'a>(text: &'a str, low: &str, with: &[&str]) -> Option<&'a str> {
    let mut all: Vec<&&str> = with.iter().filter(|p| low.strip_prefix(**p).is_some_and(|r| r.is_empty() || r.starts_with(|c: char| !c.is_alphanumeric() && c != '\''))).collect();
    all.sort_by_key(|p| std::cmp::Reverse(p.len()));
    all.first().map(|p| text[p.len()..].trim_start_matches(|c: char| c.is_whitespace() || ":,.-–—!".contains(c)))
}

/// "The cookie card, forget it" and "scratch the thing about Marisol, don't keep that": what should be forgotten, without the words that ask for it.
fn undone(text: &str, low: &str) -> Option<String> {
    const LAST: [&str; 17] = ["forget it", "forget that", "forget about it", "forget about that", "forget this", "don't keep that", "don't keep it", "don't hang on to it", "don't hang on to that", "don't save that", "don't write that down", "no need to keep that", "no need to remember that", "no need to remember it", "not writing that down", "you can forget it", "you can forget that"];
    const FIRST: [&str; 13] = ["scratch the thing about", "scratch the part about", "scratch what i said about", "scratch the", "forget the thing about", "never mind what i said about", "never mind about", "never mind the", "you can forget", "drop the thing about", "drop the", "delete the", "the thing about"];
    let end = low.trim_end_matches(['.', '!', ' ']);
    let last = LAST.iter().filter(|l| end.ends_with(*l) && end.len() > l.len() + 3).max_by_key(|l| l.len());
    let first = begins(text, low, &FIRST[..10]);
    if last.is_none() && first.is_none() { return None }
    let kept = text.get(..last.map_or(text.len(), |l| end.len() - l.len()))?.trim_end_matches(|c: char| !c.is_alphanumeric());
    let kept = begins(kept, &kept.to_lowercase(), &FIRST).unwrap_or(kept);
    Some(kept.trim_end_matches(" and").trim_end_matches(',').to_string()).filter(|k| !k.is_empty())
}

/// The sentence without what only leads up to it.
fn bare(text: &str) -> String {
    let mut text = text.trim();
    loop {
        let low = text.to_lowercase().replace('’', "'");
        if low.len() != text.len() { break }
        match begins(text, &low, &KEEP).or_else(|| begins(text, &low, &LEAD)) { Some(rest) if !rest.is_empty() => text = rest, _ => break }
    }
    let mut letters = text.trim_end_matches(['.', ' ']).chars();
    letters.next().map_or(String::new(), |c| c.to_uppercase().collect::<String>() + letters.as_str())
}

/// Whether it says how something is, and neither asks nor orders: "Hartwell wants paper invoices". Such a sentence can be worth keeping.
fn states(text: &str) -> bool {
    const ASKS: &str = "who whom whose what which when where why how is are was were do does did has have can could may must should will would shall am if";
    const ORDERS: &str = "add book bring build buy call cancel change check close compare compute create delete draft email export fill find finish fix get give go halt help i i'd i'll i'm let list look make mark move new open order pay plan please print put record remove reorder repair restart run schedule search sell send set ship show start stop summarize switch take tell text turn undo update use wait work write";
    const VERBS: &str = "is are was isn't aren't has have hasn't can can't cannot must may needs need wants want likes like prefers prefer gets get goes go comes come pays pay takes take uses use lives live runs run does do doesn't don't won't will wants closes close opens open handles handle covers cover works work starts ends stays picks drops needs gives give charges charge expects lets keeps keep belongs sits hangs lies costs cost retired left moved changed switched went quit joined";
    let low = text.to_lowercase().replace('’', "'");
    let words: Vec<&str> = low.split(|c: char| c.is_whitespace() || ",.;:!?".contains(c)).filter(|w| !w.is_empty()).collect();
    let is = |list: &str, w: &str| list.split(' ').any(|x| x == w);
    // "Nobody knows where the tools are" and "It takes too long" ask for help. Remembering them wouldn't give any.
    const TROUBLE: &str = "nobody always constantly wrong slow slowly manually mess messy errors mistakes ages forever lose loses losing missing struggle struggling hate problem problems why";
    let trouble = words.iter().enumerate().any(|(i, w)| is(TROUBLE, w) || *w == "never" && i > 0 && ["we", "they", "i", "you", "it"].contains(&words[i - 1]) || *w == "too" && words.get(i + 1).is_some_and(|n| ["long", "many", "much", "slow", "late", "often", "few", "high", "expensive"].contains(n)) || ["keeps", "keep"].contains(w) && words.get(i + 1).is_some_and(|n| n.len() > 5 && n.ends_with("ing")))
        || ["on paper", "by hand"].iter().any(|p| low.trim_end_matches('.').ends_with(p) && !low.contains("want"));
    if trouble || crate::front::job(text) { return false }
    let Some(first) = words.first() else { return false };
    // "Mark is out until Monday" begins with a name that is also an order.
    let verb = words.iter().skip(1).take(9).position(|w| is(VERBS, w) || w.ends_with("'s") || w.ends_with("'re"));
    let named = is(ORDERS, first) && words.get(1).is_some_and(|w| ["is", "has", "wants", "needs", "likes", "was", "isn't", "will"].contains(w)) && !first.starts_with('i');
    words.len() > 3 && !low.trim_end().ends_with('?') && !is(ASKS, first) && (!is(ORDERS, first) || named) && !(["we", "you"].contains(first) && words.get(1).is_some_and(|w| ["need", "should", "must", "want", "have", "could"].contains(w))) && (verb.is_some() || first.ends_with("'s"))
}

/// The last day on which it holds, if the sentence says so.
fn until(text: &str, today: i64) -> Option<i64> {
    let low = text.to_lowercase();
    let after = |words: &[&str]| words.iter().filter_map(|w| low.match_indices(w).find(|(i, _)| *i == 0 || !low[..*i].ends_with(char::is_alphanumeric)).map(|(i, _)| &low[i + w.len()..])).min_by_key(|r| std::cmp::Reverse(r.len()));
    if let Some(rest) = after(&["until ", "till ", "til "]) && let Some(day) = near_day(&format!("until {rest}"), today) {
        // "Away until January" is back in January, and "until March 5" counts that day.
        return Some(if day.from == day.to { day.to } else { day.from - 1 }).filter(|d| *d >= today - 1);
    }
    if let Some(rest) = after(&["through ", "thru ", "up to and including "]) && let Some(day) = near_day(&format!("until {rest}"), today) { return Some(day.to) }
    let only = low.contains("only") || low.contains("just for") || low.contains("just this");
    for (words, bound) in [("this week", only), ("this month", only), ("next week", true), ("next month", true), ("for the next ", true), ("the rest of the week", true), ("the rest of the month", true), ("the rest of the year", true), ("today", only), ("tomorrow", only), ("tonight", true), ("this year", only)] {
        if !bound || !low.contains(words) { continue }
        let words = match words { "the rest of the week" => "this week", "the rest of the month" => "this month", "the rest of the year" => "this year", "tonight" => "today", w => w };
        if words == "for the next " { let rest = &low[low.find(words)? + 8..]; if let Some((s, _)) = span(&split(rest), today) { return Some(s.to) } continue }
        if let Some((s, _)) = span(&split(words), today) { return Some(s.ahead.map_or(s.to, |a| a.1)) }
    }
    // "Closed December 24 to January 2"
    let found = dated::find(text, today);
    for two in found.windows(2) { if two[1].from > two[0].from && [" to ", " through ", " - ", "-", " – ", "–", " and "].iter().any(|j| low.contains(&format!("{}{j}{}", two[0].said, two[1].said))) { return Some(two[1].to) } }
    None
}
fn near_day(text: &str, today: i64) -> Option<dated::Day> {
    let first = text.split([',', ';', '(', ')']).next()?;
    let word = first.split_whitespace().nth(1)?.trim_end_matches('.');
    if word.contains('/') && let Some(day) = dated::numeric(word, today).into_iter().filter(|d| *d >= today - 31).min_by_key(|d| (*d - today).abs()) { return Some(dated::Day { said: word.into(), from: day, to: day, or: None, open: false }) }
    let words: Vec<&str> = first.split_whitespace().take(6).collect();
    // Only what stands right behind the word: "until the new forklift comes" has no day, even if one is named later.
    let day = dated::find(&words.join(" "), today).into_iter().next()?;
    let at = words.join(" ").to_lowercase().find(day.said.split(' ').next()?)?;
    (words.join(" ")[..at].split_whitespace().count() <= 3).then_some(day)
}

fn same(word: &str) -> String {
    thread_local! { static ALL: HashMap<String, String> = {
        let mut out = HashMap::new();
        for line in SAME { let head = line.split(' ').next().unwrap_or(""); for w in line.split(' ') { for r in own::roots(w) { out.entry(r).or_insert_with(|| head.to_string()); } } }
        out
    } }
    ALL.with(|a| a.get(word).cloned().unwrap_or_else(|| word.to_string()))
}

const TIMES: &str = "noon midnight morning afternoon evening night tonight tomorrow weekend week month quarter year daily weekly monthly yearly summer winter spring autumn lunch lunchtime christmas thanksgiving easter";
/// What kinds of thing a text holds, or a question asks for.
fn holds(text: &str) -> HashSet<&'static str> {
    let low = text.to_lowercase();
    let w = split(text);
    let mut out = HashSet::new();
    let digits = |p: &str| p.chars().filter(char::is_ascii_digit).count();
    for piece in low.split_whitespace() {
        let piece = piece.trim_matches(|c: char| ",.;!?()".contains(c));
        if digits(piece) >= 7 || piece.contains('-') && digits(piece) == 7 { out.insert("phone"); }
        if piece.starts_with(['$', '€', '£']) { out.insert("money"); }
        if piece.ends_with('%') { out.insert("share"); }
        if piece.starts_with(|c: char| c.is_ascii_digit()) { out.insert("number"); if piece.contains(':') || piece.ends_with("am") || piece.ends_with("pm") { out.insert("time"); } }
        if piece == "percent" { out.insert("share"); }
    }
    if w.iter().any(|x| crate::ask::number(std::slice::from_ref(x)).is_some()) { out.insert("number"); }
    if low.split(|c: char| !c.is_alphanumeric()).any(|p| dated::names(p) || p.strip_suffix('s').is_some_and(dated::names) || p.starts_with("weekday") || TIMES.split(' ').any(|t| t == p.strip_suffix('s').unwrap_or(p))) { out.insert("time"); }
    if ["grand", "bucks", "dollars", "a piece", " each"].iter().any(|m| low.contains(m)) { out.insert("money"); }
    out
}
fn wants(question: &str) -> Option<(&'static [&'static str], bool)> {
    let q = format!(" {} ", question.to_lowercase().replace(['?', ',', '\'', '’'], " "));
    let has = |all: &[&str]| all.iter().any(|p| q.contains(&format!(" {p} ")));
    if has(&["phone number", "number to call", "their number", "his number", "her number", "extension"]) { return Some((&["phone"], true)) }
    if has(&["how much", "price", "what amount", "dollar amount", "cost", "charging", "charge"]) { return Some((&["money", "number", "share"], true)) }
    if has(&["what percent", "percentage", "discount"]) { return Some((&["share", "money"], false)) }
    if has(&["how many", "what level", "how big", "how long", "how far"]) || q.contains(" level ") { return Some((&["number", "time"], true)) }
    if has(&["what time", "when", "what day", "what days", "which day", "which days", "hours", "how often"]) { return Some((&["time", "number"], true)) }
    None
}
/// The days that a text names, as one word each: monday, march.
fn days_named(text: &str) -> HashSet<String> {
    const WORK: &str = "monday tuesday wednesday thursday friday";
    text.to_lowercase().split(|c: char| !c.is_alphanumeric()).map(|p| p.strip_suffix('s').filter(|p| p.ends_with("day") || *p == "weekend").unwrap_or(p)).flat_map(|p| match p {
        "weekday" => WORK.split(' ').collect(),
        "weekend" => vec!["saturday", "sunday"],
        p if WORK.contains(p) && p.len() > 5 || ["saturday", "sunday"].contains(&p) => vec![p],
        _ => vec![],
    }).map(String::from).collect()
}

struct Said { words: Vec<String>, names: HashSet<String>, holds: HashSet<&'static str>, days: HashSet<String> }
fn read(text: &str) -> Said {
    thread_local! { static SMALL_ONES: HashSet<String> = own::roots(SMALL).into_iter().collect(); }
    let words: Vec<String> = own::roots(text).into_iter().filter(|r| SMALL_ONES.with(|s| !s.contains(r))).collect();
    // A word with a capital inside a sentence is somebody's or something's name.
    let mut names = HashSet::new();
    for (i, w) in text.split_whitespace().enumerate() {
        let clean = w.trim_matches(|c: char| !c.is_alphanumeric());
        let clean = clean.strip_suffix("'s").or_else(|| clean.strip_suffix("’s")).unwrap_or(clean);
        if i > 0 && clean.len() > 1 && clean.starts_with(char::is_uppercase) && !dated::names(&clean.to_lowercase()) { names.extend(own::roots(clean)) }
    }
    Said { words, names, holds: holds(text), days: days_named(text) }
}

struct Fact { id: Value, said: Said, past: bool }
fn all(given: &Value, today: Option<i64>) -> Result<Vec<Fact>, String> {
    let records = names(given);
    given["facts"].as_array().ok_or("Say which facts there are.")?.iter().map(|f| Ok(Fact {
        id: f["id"].clone(), said: whole(read(f["text"].as_str().ok_or("A fact has no text.")?), &records), past: f["until"].as_str().and_then(days).zip(today).is_some_and(|(u, t)| u < t),
    })).collect()
}
/// "Lumen" is the supplier Lumen Heater Works in the records, so "the heater supplier" means it as well.
fn whole(mut said: Said, records: &[(String, String)]) -> Said {
    for (kind, name) in records.iter().filter(|r| ["customer", "supplier"].contains(&r.0.as_str())) {
        let name = own::roots(name);
        if name.first().is_some_and(|n| n.len() > 3 && said.words.contains(n)) { for w in name.into_iter().chain(own::roots(kind)) { if !said.words.contains(&w) { said.words.push(w) } } }
    }
    said
}
/// How much a word tells: the fewer facts have it, the more.
fn rare(facts: &[Fact]) -> impl Fn(&str) -> f64 {
    let mut count: HashMap<String, f64> = HashMap::new();
    for f in facts { for w in f.said.words.iter().map(|w| same(w)).collect::<HashSet<_>>() { *count.entry(w).or_default() += 1.0 } }
    let n = facts.len() as f64;
    move |w: &str| (1.0 + (n + 1.0) / (1.0 + count.get(&same(w)).copied().unwrap_or(0.0))).ln()
}
/// Names that somebody in these facts or records has, whichever way they are written in the question.
fn known(facts: &[Fact], records: &[(String, String)]) -> HashSet<String> {
    facts.iter().flat_map(|f| f.said.names.iter().cloned()).chain(records.iter().filter(|r| ["customer", "supplier"].contains(&r.0.as_str())).filter_map(|r| own::roots(&r.1).into_iter().next())).collect()
}

fn near(given: &Value) -> Result<Value, String> {
    let today = given["today"].as_str().and_then(days).ok_or("Say what day it is.")?;
    let facts = all(given, Some(today))?;
    let records = names(given);
    let asked = read(given["question"].as_str().ok_or("Say what is asked.")?);
    let (worth, someone) = (rare(&facts), known(&facts, &records));
    let about: Vec<&String> = asked.words.iter().filter(|w| asked.names.contains(*w) || someone.contains(*w)).collect();
    let vague: HashSet<String> = own::roots(VAGUE).into_iter().collect();
    let wanted = wants(given["question"].as_str().unwrap_or(""));
    // How near two words are in meaning, where this computer has a table of it. Both as their roots, and only the clearly near ones.
    let mut alike: HashMap<(String, String), f64> = HashMap::new();
    for row in given["alike"].as_array().into_iter().flatten() {
        let (Some(a), Some(b), Some(s)) = (row[0].as_str(), row[1].as_str(), row[2].as_f64()) else { continue };
        if s < ALIKE { continue }
        for a in own::roots(a) { for b in own::roots(b) { let had = alike.entry((a.clone(), b)).or_insert(0.0); *had = had.max(s) } }
    }
    let close = |w: &String, f: &Fact| -> f64 {
        if f.said.words.iter().any(|x| own::same(x, w)) { return 1.0 }
        let by_group = if f.said.words.iter().any(|x| same(x) == same(w)) { 0.7 } else { 0.0 };
        f.said.words.iter().filter(|x| !f.said.names.contains(*x) && !asked.names.contains(w)).filter_map(|x| alike.get(&(w.clone(), x.clone()))).fold(by_group, |m, s| m.max(*s))
    };
    // A word that no fact has can't tell them apart. It counts half, so that a question about something else still finds little.
    let there = |w: &String| facts.iter().any(|f| close(w, f) > 0.0);
    let total: f64 = asked.words.iter().map(|w| if there(w) { worth(w) } else { worth(w) * 0.6 }).sum();
    // A model gets more than a person, the closest first and then the newest: it can tell which of them answers.
    let many = given["many"].as_u64().map(|n| n as usize);
    let mut out: Vec<(f64, usize)> = vec![];
    for (i, f) in facts.iter().enumerate() {
        // What is asked of Keller isn't answered by what Hartwell wants.
        let mut off = !about.is_empty() && !about.iter().any(|n| f.said.words.iter().any(|w| own::same(w, n)));
        // Hours on Sunday aren't those of a weekday, and somebody's phone number isn't in a sentence without one.
        off |= !asked.days.is_empty() && !f.said.days.is_empty() && asked.days.is_disjoint(&f.said.days);
        let kind = wanted.map(|(k, must)| (k.iter().any(|x| f.said.holds.contains(x)), must));
        off |= kind == Some((false, true));
        // A model may still be told it, behind the others: "the lawyers" can be a name that only it connects.
        if off && many.is_none() { continue }
        let mut got = if kind.is_some_and(|k| k.0) { 0.12 * total } else { 0.0 };
        let plain = got;
        let mut telling = false;
        for w in &asked.words {
            let near = close(w, f);
            if near == 0.0 { continue }
            got += near * worth(w);
            telling |= !vague.contains(w);
        }
        // "What did that cost us?" shares only a word that fits everywhere.
        if !telling { got *= 0.4 }
        // Both speak of the same person or company. That is more than any other word tells.
        if got > plain && about.iter().any(|w| f.said.words.iter().any(|x| own::same(x, w))) { got += 0.15 * total }
        if off { got *= 0.3 }
        if got > plain || many.is_some() { out.push(((got / total.max(1e-9)).min(1.0), i)) }
    }
    out.sort_by(|a, b| b.0.total_cmp(&a.0).then(b.1.cmp(&a.1)));
    let best = out.first().map_or(0.0, |x| x.0);
    if many.is_none() { out.retain(|x| x.0 >= NEAR && x.0 >= best * CLOSE) }
    let missing: Vec<&String> = asked.words.iter().filter(|w| !there(w)).collect();
    Ok(json!({"facts": out.iter().take(many.unwrap_or(MOST)).map(|(s, i)| json!({"id": facts[*i].id, "share": (s * 100.0).round() / 100.0, "past": facts[*i].past})).collect::<Vec<_>>(), "unknown": missing}))
}
/// Words that are in too many questions to say by themselves what one is about.
const VAGUE: &str = "want wants need needs like cost costs price customer customers client supplier suppliers vendor give gives get gets take takes go goes make makes people person thing things say says said tell time day days week month number name way order orders work works use uses piece pieces company money";
const NEAR: f64 = 0.34;
const ALIKE: f64 = 0.55;
const CLOSE: f64 = 0.7;
const MOST: usize = 4;

/// Older sentences on the same matter, the closest first. `likely` is the one that the new sentence replaces, as far as words tell.
fn clash(given: &Value) -> Result<Value, String> {
    let facts: Vec<Fact> = all(&json!({"facts": given["facts"]}), None)?; // By what was said alone, without what the records add.
    let text = given["text"].as_str().ok_or("Say what is new.")?;
    let new = read(text);
    let moved: HashSet<String> = own::roots(CHANGED).into_iter().collect();
    let changes = crate::ask::stems(text).iter().any(|w| moved.contains(own::root(w)));
    let worth = rare(&facts);
    let words = |s: &Said| s.words.iter().filter(|w| !moved.contains(*w) && !w.starts_with(|c: char| c.is_ascii_digit())).cloned().collect::<Vec<_>>();
    let mine = words(&new);
    let sum = |w: &[String]| w.iter().map(|w| worth(w)).sum::<f64>().max(1e-9);
    let first = |s: &Said| s.words.first().cloned().unwrap_or_default();
    let mut out: Vec<(f64, usize)> = vec![];
    for (i, f) in facts.iter().enumerate() {
        let theirs = words(&f.said);
        // The same word tells more than one that only means the same.
        let mut got = 0.0;
        let mut shared = 0;
        for w in &mine {
            if theirs.iter().any(|x| own::same(x, w)) { got += worth(w); shared += 1 } else if theirs.iter().any(|x| same(x) == same(w)) { got += 0.8 * worth(w); shared += 1 }
        }
        if shared == 0 { continue }
        let mut share = got / (sum(&mine) * sum(&theirs)).sqrt();
        // Both begin with the same word: they speak of the same one.
        if own::same(&first(&new), &first(&f.said)) { share += 0.08 }
        // A number or a day in both, in the same kind of sentence, is what usually changes.
        if ["money", "share", "phone", "number"].iter().any(|k| new.holds.contains(k) && f.said.holds.contains(k)) { share += 0.06 }
        if !new.days.is_empty() && !f.said.days.is_empty() && new.days.is_disjoint(&f.said.days) && !changes { share -= 0.1 }
        // "Kestrel now wants" and an older sentence about Kestrel.
        if changes && f.said.names.iter().any(|n| new.names.contains(n)) { share += 0.08 }
        if share >= SEEN { out.push((share.min(1.0), i)) }
    }
    out.sort_by(|a, b| b.0.total_cmp(&a.0).then(b.1.cmp(&a.1)));
    let likely = out.first().filter(|x| x.0 >= if changes { LIKELY_SAID } else { LIKELY }).map(|x| facts[x.1].id.clone());
    Ok(json!({"facts": out.iter().take(3).map(|(s, i)| json!({"id": facts[*i].id, "share": (s * 100.0).round() / 100.0})).collect::<Vec<_>>(), "likely": likely, "changes": changes}))
}
const SEEN: f64 = 0.18;
const LIKELY: f64 = 0.45;
const LIKELY_SAID: f64 = 0.3;

fn names(given: &Value) -> Vec<(String, String)> { given["names"].as_array().into_iter().flatten().filter_map(|n| Some((n[0].as_str()?.to_string(), n[1].as_str()?.to_string()))).collect() }

pub fn run(given: &Value) -> Result<Value, String> {
    match given["do"].as_str().unwrap_or("") {
        "read" => {
            let (text, today) = (given["text"].as_str().ok_or("Say what to remember.")?.trim(), given["today"].as_str().and_then(days).ok_or("Say what day it is.")?);
            let low = text.to_lowercase().replace('’', "'");
            let mut start = if low.len() == text.len() { text } else { low.as_str() };
            while let Some(rest) = begins(start, &start.to_lowercase(), &["ok", "okay", "hey", "please", "you can", "actually", "oh", "and", "also"]).filter(|r| !r.is_empty()) { start = rest }
            let low = start.to_lowercase();
            let (way, words) = if begins(start, &low, &TODO).is_some() { ("todo", start.to_string()) }
                else if let Some(rest) = begins(start, &low, &FORGET).or_else(|| start.split_once(", ").and_then(|(_, r)| begins(r, &r.to_lowercase(), &FORGET))).filter(|r| !r.is_empty() && !["it", "that", "this", "about it", "about that"].contains(&r.trim_end_matches(['.', '!']).to_lowercase().as_str())) { ("forget", rest.to_string()) }
                else if let Some(rest) = undone(start, &low) { ("forget", rest) }
                else { (if begins(start, &low, &KEEP).is_some() { "keep" } else if states(start) { "maybe" } else { "" }, bare(text)) };
            let moved: HashSet<String> = own::roots(CHANGED).into_iter().collect();
            Ok(json!({"way": way, "text": words, "until": until(text, today).map(date), "changes": crate::ask::stems(text).iter().any(|w| moved.contains(own::root(w)))}))
        }
        "near" => near(given),
        "clash" => clash(given),
        _ => Err("Say what to do: read, near or clash.".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(text: &str) -> Value { run(&json!({"do": "read", "text": text, "today": "2026-12-24"})).unwrap() }
    fn near(facts: &[&str], question: &str) -> Vec<i64> {
        let facts: Vec<Value> = facts.iter().enumerate().map(|(i, t)| json!({"id": i, "text": t, "until": null})).collect();
        run(&json!({"do": "near", "question": question, "today": "2026-12-24", "facts": facts, "names": [["customer", "Hartwell Plumbing"], ["supplier", "Ashgrove Valve"]]})).unwrap()["facts"].as_array().unwrap().iter().filter_map(|f| f["id"].as_i64()).collect()
    }
    fn likely(facts: &[&str], text: &str) -> Value {
        let facts: Vec<Value> = facts.iter().enumerate().map(|(i, t)| json!({"id": i, "text": t})).collect();
        run(&json!({"do": "clash", "text": text, "facts": facts})).unwrap()["likely"].clone()
    }

    #[test]
    fn what_a_sentence_wants() {
        for (text, way, kept) in [
            ("Remember that Hartwell wants paper invoices", "keep", "Hartwell wants paper invoices"),
            ("please note: the side gate is locked after 6", "keep", "The side gate is locked after 6"),
            ("Remember to call Hartwell", "todo", ""), ("Remind me to order screws", "todo", ""),
            ("Forget what I said about the lockbox", "forget", "the lockbox"), ("the cookie card, forget it", "forget", "the cookie card"),
            ("Scratch the thing about Marisol and texting, don't keep that", "forget", "Marisol and texting"),
            ("Hartwell's new bookkeeper wants every bill on paper", "maybe", "Hartwell's new bookkeeper wants every bill on paper"),
            ("How does Hartwell want its invoices?", "", ""), ("Nobody knows where the measuring tools are", "", ""), ("Explain why our stock is so high", "", ""),
            ("It takes too long to answer customer emails", "", ""), ("New order for Hartwell, six valves", "", ""),
        ] {
            let said = read(text);
            assert_eq!(said["way"], way, "{text}");
            if !kept.is_empty() { assert_eq!(said["text"].as_str().unwrap().to_lowercase(), kept.to_lowercase(), "{text}") }
        }
    }

    #[test]
    fn until_when_it_holds() {
        for (text, until) in [
            ("Remember that Luis is out until January 10", json!("2027-01-10")), ("Remember: till 1/15 the heaters are $389", json!("2027-01-15")),
            ("Remember that Marcy signs returns through January", json!("2027-01-31")), ("Remember that the ramp stays closed until the new forklift comes", Value::Null),
            ("Remember that the audit is on January 8", Value::Null),
        ] { assert_eq!(read(text)["until"], until, "{text}") }
    }

    #[test]
    fn a_question_finds_its_fact_and_nothing_else() {
        let facts = ["Hartwell wants paper invoices in the box", "Ashgrove's rep is Teo, he only answers texts, 555-0177", "The counter opens at 7 on weekdays", "Forklift trouble goes to Hank, 555-0119"];
        assert_eq!(near(&facts, "How does Hartwell get their bill?"), [0]);
        assert_eq!(near(&facts, "Who do I call when the forklift breaks?"), [3]);
        assert_eq!(near(&facts, "When does the counter open on Monday?"), [2]);
        for nothing in ["When does the counter open on Sunday?", "What is Hartwell's phone number?", "What did that cost us?", "How does Keller want its invoices?", "Where are the brooms?"] {
            assert!(near(&facts, nothing).is_empty(), "{nothing}: {:?}", near(&facts, nothing));
        }
    }

    #[test]
    fn what_a_new_one_replaces() {
        let facts = ["Hartwell wants their invoices emailed", "Kestrel wants deliveries at the side gate", "Ovando pays net 30"];
        assert_eq!(likely(&facts, "Hartwell wants paper invoices now"), 0);
        assert_eq!(likely(&facts, "Kestrel wants deliveries at the front dock from now on"), 1);
        assert_eq!(likely(&facts, "Ovando is on net 45 as of today"), 2);
        assert_eq!(likely(&facts, "The audit is on January 8"), Value::Null);
    }

    #[test]
    fn words_of_near_meaning_help_where_there_is_a_table() {
        let ask = |alike: Value| run(&json!({"do": "near", "question": "What fuel goes in the van?", "today": "2026-12-24", "alike": alike, "names": [],
            "facts": [{"id": 1, "text": "The box truck takes diesel", "until": null}, {"id": 2, "text": "Tastings are on Wednesdays", "until": null}]})).unwrap()["facts"].clone();
        assert!(ask(json!([["fuel", "diesel", 0.62], ["van", "truck", 0.66]]))[0]["id"] == 1);
        assert!(ask(json!([])).as_array().unwrap().is_empty());
        assert!(ask(json!([["fuel", "diesel", 0.3]])).as_array().unwrap().is_empty()); // Too far apart to count.
    }
}

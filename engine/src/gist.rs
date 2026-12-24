//! What a recording holds, without a model: where a new subject begins and what it is called, and what somebody promised, asked for or
//! decided, with its day. Every line keeps its place and its second, so one click leads to it.
//!
//! Subjects are cut where the words change, by the most likely division of all (Utiyama and Isahara 2001), which needs no examples, and
//! where somebody says so ("Next, the titanium.") or a video shows another slide. `python3 ci/recordings.py` measures both.
//! Picking the sentences that say most was tried as well. On recordings that the rules hadn't seen it was no better than chance, so a
//! summary is written by a model and checked against what was said (launcher/recordings.py).

use crate::base::days;
use crate::supply::date;
use crate::words::{stem, terms};
use crate::{dated, heard};
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};
use std::sync::OnceLock;

/// One sentence: where it stands, when it was said, and its words in small letters between spaces.
#[derive(Debug)]
pub struct Line { pub part: usize, whole: usize, start: usize, end: usize, pub text: String, at: f64, to: f64, timed: bool, pub said: String, terms: Vec<String>, gap: f64 }

const LEADING: &str = "if when before after because while since although once unless until as whenever though in on at for from with by during instead";
const SHORT: &str = "mr mrs ms dr no st vs etc approx inc ltd co fig al jr sr dept ext min max e.g i.e";
/// Words that say little about a subject, whatever it is.
const PLAIN: &str = "thing good people week time make take get know think come look want give use find tell ask work seem feel try leave call say see go put keep let begin start show help talk turn move run bring happen write sit stand lose pay meet include continue set learn change lead understand watch follow stop speak read spend grow open walk offer remember consider appear buy wait serve send expect build stay fall reach kill remain day hour minute month year today tomorrow yesterday morning afternoon evening way lot kind bit part side place point number case fact end right long small large big new old high low great little own same different next last few many much more most early late only still also just even back well really actually maybe probably enough almost already again always never often around everybody everyone nobody somebody someone anybody one two three four five six seven eight nine ten first second third okay yes hello thank thanks please sorry sure hi dear each every both either neither another other such between over under above below across behind beside near along without within through during against toward towards everything something anything nothing percent dollar list quick note question answer topic problem reason idea soon fine nice moment couple half quarter video minute";
const VERBS: &str = "is are was were be been am has have had do does did will would can could should must may might need needs want wants get gets got go goes went make makes made take takes took come comes came say says said think thinks thought know knows see sees saw look looks give gives gave let put puts keep keeps begin start starts went works work means mean seems like likes liked ordered order";
const SAYING: &str = "say says said tell tells told think thinks thought believe believes know knows knew want wants wanted like likes liked mean means meant hope hopes love loves see sees ask asks asked talk talks talked mention mentions mentioned feel feels felt";
const FACES: &str = "it they he she that this these those them there him her its their both";
/// What announces a subject. Behind the first ones it is named even in a longer sentence.
const OPENERS: [&str; 30] = ["let me start with", "let me begin with", "let's start with", "let's begin with", "i'll start with", "i want to start with", "starting with", "starting on", "let's move on to", "let me move on to", "moving on to",
    "let's go on to", "let's talk about", "let me talk about", "let's turn to", "turning to", "coming to", "that brings me to", "that brings us to", "let's look at", "one more thing about", "another thing about", "a word about", "one more word about",
    "the next point is", "the next topic is", "the next thing is", "the last point is", "the last thing is", "next up is"];
const ORDER: &str = "next|now|then|first|first of all|firstly|second|secondly|third|thirdly|finally|lastly|last thing|last point|one last thing|next up|next point|last|also|and now|and then|as for|number one|number two|number three|to begin";
const NOTHING: &str = "good morning|good afternoon|good evening|hello|hi|welcome|thanks for|thank you for|thank you|thanks|have a good|have a nice|see you|talk to you|happy to answer|any questions|your questions|goodbye|bye|that was all|that's all|that's it|that is it|can everybody hear|can you hear";
const STAGE: &str = "i show you|i'll show|i will show|we'll look|let me show|i'll go through|to go through|i'll take|let me start|let me begin|i'll start|i'll begin|i will explain|i'll explain|i'll talk|let me explain|i would say|i will say|you'll see|you will see|as i said";
const PROMISE: &str = "i will|i'll|we will|we'll|i am going to|i'm going to|we are going to|we're going to|i need to|we need to|i have to|we have to|i must|we must|i promise|i promised|we promised|you'll have it|you will have it|you'll get|you will get|you get|then we|so we|let's";
const DECIDED: &str = "is decided|we decided|we agreed|is agreed|we go with|we'll go with|we have a deal|is approved|is settled";
const ASKED: &str = "please|somebody has to|someone has to|somebody must|someone must|somebody needs to|someone needs to|somebody should|someone should|somebody from us|nobody should|make sure|don't forget|remember to|can you|could you|would you|send me|let me know|tell me when";
const DUTY: &str = "has to|have to|must|needs to|need to|gets|get|will|is going to|are going to|should|due";
/// Headings under which everything is to be done.
const AGENDA: &str = "what i promised|what we promised|what i promise|what we agreed|what was agreed|what we decided|next steps|the next steps|action items|to do|to dos|my to dos|open points|who does what";
const PAST: &str = "was|were|did|had|went|came|said|told|took|sent|got|made|talked|finished|asked|signed|paid|won";

fn has(said: &str, list: &str) -> bool { list.split('|').any(|p| said.match_indices(p).any(|(i, _)| said.as_bytes().get(i.wrapping_sub(1)) == Some(&b' ') && said.as_bytes().get(i + p.len()) == Some(&b' '))) }
fn among(list: &str, word: &str) -> bool { list.split(' ').any(|w| w == word) }
/// Whether a word or its stem says little by itself.
pub fn plain(word: &str) -> bool {
    static KNOWN: OnceLock<HashSet<String>> = OnceLock::new();
    KNOWN.get_or_init(|| [PLAIN, VERBS, SAYING].iter().flat_map(|l| l.split(' ')).flat_map(|w| [w.to_string(), stem(w)]).collect()).contains(word)
}
fn bare(word: &str) -> String { word.trim_matches(|c: char| !c.is_alphanumeric() && c != '$' && c != '€' && c != '£' && c != '%').to_lowercase().replace('’', "'") }
pub fn words(text: &str) -> Vec<String> { text.split_whitespace().map(bare).filter(|w| !w.is_empty()).collect() }
fn spaced(text: &str) -> String { format!(" {} ", words(text).join(" ")) }
fn upper(word: &str) -> bool { word.chars().find(|c| c.is_alphabetic()).is_some_and(char::is_uppercase) }
fn figure(word: &str) -> bool { word.chars().any(|c| c.is_ascii_digit()) || heard::spelled(word).is_some_and(|n| n > 1.0) }
fn capital(text: &str) -> String { let mut c = text.chars(); c.next().map_or(String::new(), |f| f.to_uppercase().collect::<String>() + c.as_str()) }

/// Where the sentences of a part begin and end, in letters.
pub fn cut(c: &[char]) -> Vec<(usize, usize)> {
    let (mut out, mut from) = (vec![], 0);
    let mut close = |from: usize, to: usize| {
        let (mut a, mut b) = (from, to);
        while a < b && c[a].is_whitespace() { a += 1 }
        while b > a && c[b - 1].is_whitespace() { b -= 1 }
        if b > a { out.push((a, b)) }
    };
    for i in 0..c.len() {
        let next = c[i + 1..].iter().position(|c| !c.is_whitespace()).map(|n| i + 1 + n);
        let ends = match c[i] {
            '.' | '?' | '!' => {
                let after = c[i + 1..].iter().position(|c| !"\"”’')]".contains(*c)).map_or(c.len(), |n| i + 1 + n);
                let word: String = c[from..i].iter().rev().take_while(|c| !c.is_whitespace()).collect::<Vec<_>>().into_iter().rev().collect();
                let named = c[i] == '.' && (among(SHORT, &word.to_lowercase()) && next.is_some_and(|n| !c[n].is_uppercase() || word.len() < 3) || word.chars().count() == 1 && word.chars().all(char::is_uppercase) && word != "I");
                (after >= c.len() || c[after].is_whitespace()) && !named && !(c[i] == '.' && next.is_some_and(|n| c[n].is_lowercase()))
            }
            '\n' => {
                let line: String = c[from..i].iter().collect();
                let last = line.rsplit('\n').next().unwrap_or("").trim();
                c.get(i + 1..).and_then(|r| r.iter().take_while(|c| c.is_whitespace()).find(|c| **c == '\n')).is_some()
                    || next.is_some_and(|n| "•-*–".contains(c[n]) || c[n].is_uppercase() && last.chars().count() < 60 && !last.ends_with([',', '-', ':']) && last.split_whitespace().last().is_some_and(|w| !among("the a an of and or to for in on with by at", w)))
            }
            _ => false,
        };
        if ends {
            let to = c[i + 1..].iter().position(|c| !"\"”’')]".contains(*c)).map_or(c.len(), |n| i + 1 + n);
            close(from, if c[i] == '\n' { i } else { to });
            from = if c[i] == '\n' { i + 1 } else { to };
        }
    }
    if from < c.len() { close(from, c.len()) }
    out
}

/// A speech model writes a comma where somebody only took a breath. Where such a comma ends a whole thought, a new line begins.
fn breaths(c: &[char], start: usize, end: usize) -> Vec<(usize, usize)> {
    let of = |from: usize, to: usize| words(&c[from..to].iter().collect::<String>());
    let all = of(start, end);
    let mut out = vec![];
    let mut from = start;
    // "If it is more than one inch, something is in the way" is one thought.
    let mut waits = all.first().is_some_and(|w| among(LEADING, w)) || all.len() > 1 && among("so and but then now", &all[0]) && among(LEADING, &all[1]);
    for i in start..end {
        if c[i] != ',' || !c.get(i + 1).is_some_and(|c| c.is_whitespace()) { continue }
        if std::mem::take(&mut waits) { continue }
        let (before, after) = (of(from, i), of(i + 1, end));
        if before.len() < 5 || after.len() < 5 { continue }
        let skip = usize::from(among("and but so then", &after[0]));
        let next = after.get(skip).map_or("", String::as_str);
        // Up to the next comma it has to say something by itself: somebody or something, and what it does.
        let near: Vec<String> = of(i + 1, (i + 1..end).find(|j| c[*j] == ',').unwrap_or(end));
        let whole = near.len() > 3 && near.iter().skip(skip + 1).any(|w| among(VERBS, w) || acting(w) || w.ends_with("ed"));
        if whole && (among("i we you they he she it that this there somebody nobody everybody the a an our your my their his her its", next)) || told_to(&format!(" {} ", after[..after.len().min(4)].join(" "))) && near.len() > 3 {
            out.push((from, i));
            from = i + 1;
            while from < end && c[from].is_whitespace() { from += 1 }
            waits = among(LEADING, next);
        }
    }
    out.push((from, end));
    out
}

pub fn lines(parts: &[Value]) -> Vec<Line> {
    let mut out: Vec<Line> = vec![];
    for (part, given) in parts.iter().enumerate() {
        let c: Vec<char> = given["text"].as_str().unwrap_or("").chars().collect();
        let places: Vec<[f64; 4]> = given["places"].as_array().map_or(vec![], |all| all.iter().filter_map(|p| {
            let n: Vec<f64> = p.as_array()?.iter().take(4).filter_map(Value::as_f64).collect();
            n.try_into().ok()
        }).collect());
        let whole = cut(&c);
        for (first_of, (start, end)) in whole.into_iter().flat_map(|(a, b)| if places.is_empty() { vec![(a, (a, b))] } else { breaths(&c, a, b).into_iter().map(|l| (a, l)).collect() }) {
            let mut text = c[start..end].iter().collect::<String>().split_whitespace().collect::<Vec<_>>().join(" ");
            if !places.is_empty() { text = capital(&text); if !text.ends_with(['.', '?', '!', '…', ':']) { text.push('.') } }
            let first = places.partition_point(|p| p[1] <= start as f64);
            let last = places.partition_point(|p| p[0] < end as f64);
            let timed = first < last;
            let (at, to) = if timed { (places[first][2], places[last - 1][3]) } else { (0.0, 0.0) };
            let gap = out.last().filter(|l| timed && l.timed).map_or(0.0, |l| (at - l.to).max(0.0));
            out.push(Line { part, whole: first_of, start, end, said: spaced(&text), terms: terms(&text), text, at, to, timed, gap });
        }
    }
    out
}

/// Where a line stands, and when it was said.
pub fn place(l: &Line) -> Value {
    let mut out = json!({"part": l.part, "start": l.start, "end": l.end, "text": l.text});
    if l.timed { (out["at"], out["to"]) = (json!(l.at), json!(l.to)) }
    out
}

/// "Next, the titanium." Whether this line names a new subject, and which.
fn announced(line: &Line, before: Option<&Line>) -> Option<String> {
    if line.text.ends_with('?') { return None }
    let raw: Vec<&str> = line.text.split_whitespace().collect();
    if raw.len() <= 7 && has(&line.said, "one other thing|one more thing|another thing|one last thing|something else|one more point|another point") && !has(&line.said, "about") { return Some(String::new()) }
    if raw.len() <= 5 && has(&line.said, AGENDA) { return Some(capital(line.text.trim_end_matches(['.', ':', ',']))) }
    let named = |from: usize, to: usize| {
        let mut w = &raw[from.min(to)..to];
        while w.first().is_some_and(|w| among("the our a an about to on with for your my this", &bare(w))) { w = &w[1..] }
        let title = w.join(" ").trim_matches(|c: char| !c.is_alphanumeric() && c != '%' && c != ')').to_string();
        (!title.is_empty() && title.chars().count() <= 48).then(|| if words(&title).iter().all(|w| plain(w) || among("another", w)) { String::new() } else { capital(&title) })
    };
    let small: Vec<String> = raw.iter().map(|w| bare(w)).collect();
    let starts = |p: &str| { let p: Vec<&str> = p.split(' ').collect(); (small.len() > p.len() && p.iter().zip(&small).all(|(a, b)| a == b)).then_some(p.len()) };
    // What comes before a comma or the end.
    let stop = |from: usize| raw[from..].iter().position(|w| w.ends_with([',', '.', ':', ';', '!'])).map_or(raw.len(), |n| from + n + 1);
    let lead = small.iter().take(2).take_while(|w| among("okay ok so and but well right alright good", w)).count();
    let small = &small[lead..];
    let raw_at = |n: usize| n + lead;
    if let Some(n) = OPENERS.iter().find_map(|p| { let p: Vec<&str> = p.split(' ').collect(); (small.len() > p.len() && p.iter().zip(small).all(|(a, b)| a == b)).then_some(p.len()) }) {
        let end = stop(raw_at(n));
        return (end - raw_at(n) <= 8).then(|| named(raw_at(n), end)).flatten();
    }
    // "Discount: she asked for ten percent."
    if let Some(n) = raw.iter().take(4).position(|w| w.ends_with(':')) && raw.len() > n + 1 && !figure(raw[0]) { return named(0, n + 1) }
    let acts = |w: &[String]| w.iter().any(|w| among(VERBS, w) || among("it's that's there's here's what's who's he's she's let's", w) || w.contains('\'') && !w.ends_with("'s"));
    let order = ORDER.split('|').filter_map(starts).max().or_else(|| ORDER.split('|').filter_map(|p| { let p: Vec<&str> = p.split(' ').collect(); (small.len() > p.len() && p.iter().zip(small).all(|(a, b)| a == b)).then_some(p.len() + lead) }).max());
    if let Some(n) = order && raw.len() - n <= 7 && !acts(&small[(n - lead).min(small.len())..]) { return named(n, raw.len()) }
    let answer = before.is_some_and(|b| b.text.ends_with('?'));
    let open = small.first().is_some_and(|w| among("about around yes no good great sure okay right thanks thank sorry maybe exactly hello hi fine only at in for not and but or because both i we you they he she it that this these those who why how when where", w))
        || small.iter().any(|w| w.len() > 4 && w.ends_with("ed") || w.ends_with("ly"));
    if !answer && !open && lead == 0 && raw.len() <= 4 && !acts(small) && !raw.iter().any(|w| figure(w) && !among("first second third", &bare(w))) && !line.terms.is_empty() && !has(&line.said, NOTHING) { return named(0, raw.len()) }
    None
}

/// Where subjects begin: the division under which the words of each part are the least surprising.
fn subjects(lines: &[Line], bonus: &[f64]) -> Vec<usize> {
    let n = lines.len();
    let all: HashSet<&str> = lines.iter().flat_map(|l| l.terms.iter().map(String::as_str)).collect();
    let (kinds, total) = (all.len() as f64, lines.iter().map(|l| l.terms.len()).sum::<usize>() as f64);
    let each = total.max(2.0).ln();
    let (mut best, mut from) = (vec![f64::INFINITY; n + 1], vec![0; n + 1]);
    best[0] = 0.0;
    for i in 0..n {
        if !best[i].is_finite() { continue }
        let (mut seen, mut count, mut kept): (HashMap<&str, f64>, f64, f64) = (HashMap::new(), 0.0, 0.0);
        for j in i..n.min(i + 240) {
            for t in &lines[j].terms {
                let f = seen.entry(t).or_insert(0.0);
                kept -= *f * (*f + 1.0).ln();
                *f += 1.0;
                kept += *f * (*f + 1.0).ln();
                count += 1.0;
            }
            if j + 1 - i < 3 && i > 0 && bonus[i] < 3.0 && j + 1 < n { continue }
            let cost = best[i] + count * (count + kinds).ln() - kept + each - if i > 0 { bonus[i] } else { each };
            if cost < best[j + 1] { (best[j + 1], from[j + 1]) = (cost, i) }
        }
    }
    let (mut at, mut out) = (n, vec![]);
    while at > 0 { at = from[at]; out.push(at) }
    out.reverse();
    out
}

/// What a subject is called when nobody said it: the word that comes up here and hardly anywhere else, with the one that belongs to it.
fn label(lines: &[Line], here: std::ops::Range<usize>, cuts: usize, spread: &HashMap<String, usize>, nouns: &HashSet<String>, people: &HashSet<String>) -> String {
    let (mut score, mut shown, mut pairs): (HashMap<String, f64>, HashMap<String, String>, HashMap<(String, String), (usize, String)>) = Default::default();
    for (n, line) in lines[here].iter().enumerate() {
        let raw: Vec<&str> = line.text.split_whitespace().map(|w| w.trim_matches(|c: char| !c.is_alphanumeric())).collect();
        for (i, w) in raw.iter().enumerate() {
            let key = stem(&bare(w));
            if key.chars().count() < 3 || figure(w) || !spread.contains_key(&key) || plain(&key) || plain(&bare(w)) || dated::names(&bare(w)) || people.contains(&bare(w)) || !(nouns.contains(&key) || i > 0 && upper(w)) { continue }
            // The first sentence of a subject mostly names it.
            *score.entry(key.clone()).or_default() += (1.0 + cuts as f64 / spread[&key] as f64).ln() * if i > 0 && upper(w) { 1.5 } else { 1.0 } * if n == 0 { 1.6 } else { 1.0 } - 0.001 * i as f64;
            shown.entry(key.clone()).or_insert_with(|| w.to_string());
            if i > 0 && !line.text.contains(&format!("{},", raw[i - 1])) && !line.text.contains(&format!("{}.", raw[i - 1])) {
                let (before, small) = (raw[i - 1], bare(raw[i - 1]));
                let other = stem(&small);
                if spread.contains_key(&other) && !figure(before) && !plain(&other) && !plain(&small) && !small.ends_with("ly") && !dated::names(&small) { let p = pairs.entry((other, key)).or_insert((0, format!("{before} {w}"))); p.0 += 1 }
            }
        }
    }
    let Some((top, _)) = score.iter().max_by(|a, b| a.1.total_cmp(b.1).then(b.0.cmp(a.0))) else { return String::new() };
    let pair = pairs.iter().filter(|((_, b), _)| b == top).max_by_key(|(k, (n, _))| (*n, std::cmp::Reverse((*k).clone())));
    capital(&pair.map_or_else(|| shown[top].clone(), |(_, (_, text))| text.clone()))
}

/// Something that is to be done: who, by when, and how sure that is. A sentence can hold two.
fn duties(lines: &[Line], at: usize, today: i64, people: &HashSet<String>, agenda: bool) -> Vec<(String, Option<String>, Option<(i64, i64)>, f64)> {
    let line = &lines[at];
    let mut clauses: Vec<String> = vec![String::new()];
    let raw: Vec<&str> = line.text.split_whitespace().collect();
    for (i, w) in raw.iter().enumerate() {
        if (*w == "and" || *w == "but" && raw[i - 1].ends_with(',')) && i > 2 && raw.get(i + 1).is_some_and(|n| people.contains(&bare(n)) && raw.get(i + 2).is_some_and(|v| acting(&bare(v))) || among("i we you i'll we'll somebody someone", &bare(n))) {
            clauses.push(String::new());
            continue;
        }
        let last = clauses.last_mut().unwrap();
        if !last.is_empty() { last.push(' ') }
        last.push_str(w);
    }
    let many = clauses.len() > 1;
    clauses.into_iter().filter_map(|text| {
        let (said, small) = (spaced(&text), words(&text));
        if has(&said, NOTHING) || has(&said, STAGE) || has(&said, "what we have to|what i have to|what you have to|what we need to|what i need to") { return None }
        let mut found = dated::find(&text, today);
        // "I want to pour tomorrow, so somebody has to order the concrete."
        if found.is_empty() && let Some(b) = at.checked_sub(1).map(|b| &lines[b]).filter(|b| b.part == line.part && b.whole == line.whole && has(&b.said, "want|wants|will|i'll|we'll|has to|have to|must|need|needs|going to")) { found = dated::find(&b.text, today) }
        let day = found.iter().filter(|d| d.to >= today).map(|d| (d.from.max(today), d.to)).next();
        let limit = found.iter().any(|d| d.to >= today && ["by", "until", "before", "than"].iter().any(|w| said.contains(&format!(" {w} {}", d.said))));
        let who = small.iter().enumerate().find(|(i, w)| *i < 3 && people.contains(*w) && small.get(i + 1).is_some_and(|v| acting(v) && !among(SAYING, v)) && (day.is_some() || has(&said, "will|has to|must|needs to|is going to"))).map(|(i, _)| capital(&small[i]));
        let own = small.iter().take(3).any(|w| among("i we", w)) && day.is_some_and(|d| d.0 > today || has(&said, "today|tonight|this morning|this afternoon|this evening"));
        let asks = text.ends_with('?');
        let past = has(&said, PAST) && !has(&said, "i promised|we promised") && !limit;
        let mut sure = 0.0;
        if has(&said, PROMISE) || own || agenda { sure += 2.0 }
        if has(&said, DECIDED) && terms(&text).iter().any(|t| !plain(t) && t != "decid") { sure += 2.0 }
        if has(&said, ASKED) { sure += 2.0 }
        if limit { sure += 2.0 }
        if who.is_some() { sure += 1.5 }
        if day.is_some_and(|d| d.0 > today || has(&said, "today|tonight|this morning|this afternoon|this evening")) { sure += if has(&said, DUTY) || has(&said, "then|so") { 2.0 } else { 0.5 } }
        if past { sure -= 1.5 }
        if asks && !has(&said, "can you|could you|would you") { sure -= 2.5 }
        if has(&said, "if|would|could|might|think|either") && !limit && !has(&said, "i promise|please") { sure -= 1.5 }
        // "So we need to be quick" and "That is decided" ask for nothing. "I'll call them" does, with the sentence before.
        let back = if points(&text) { before(lines, at).unwrap_or_default() } else { String::new() };
        if day.is_none() && terms(&format!("{text} {back}")).iter().filter(|t| !plain(t)).count() < 2 { return None }
        (sure >= 2.0).then(|| (if many { capital(text.trim_end_matches([',', ';'])) } else { text }, who, day, sure))
    }).collect()
}

/// What a line points back to, as far as it takes to understand it.
fn before(lines: &[Line], at: usize) -> Option<String> {
    let mut first = at;
    let little = |l: &Line| l.terms.iter().filter(|t| !plain(t)).count() < 3;
    while first > 0 && at - first < 2 && lines[first - 1].part == lines[at].part && (first == at || little(&lines[first])) && !has(&lines[first - 1].said, NOTHING) { first -= 1 }
    (first < at).then(|| lines[first..at].iter().map(|l| l.text.as_str()).collect::<Vec<_>>().join(" "))
}

/// "Switch the unit off": what somebody is told to do.
fn told_to(said: &str) -> bool {
    let w: Vec<&str> = said.split_whitespace().skip_while(|w| among("now then so and first next also before", w)).take(2).collect();
    let [a, b] = w[..] else { return false };
    matches!(a, "don't" | "never" | "always") || !a.contains('\'') && !figure(a) && !among(FACES, a) && !among("the a an our your my i we you is are was all each some many most no not in on at of for with to from by as but or if when because every any how what why who that", a)
        && among("the a an your it them all each off on until", b)
}

/// "Checks", "calls": what a person does, in the present.
fn acting(w: &str) -> bool { w.len() > 3 && w.ends_with('s') && !w.ends_with("ss") && !w.ends_with("'s") || among("has gets does will is goes must should needs", w) }

pub fn run(given: &Value) -> Result<Value, String> {
    let parts = given["parts"].as_array().ok_or("There is no text.")?;
    let spoken = given["spoken"].as_u64().map_or(parts.len(), |n| (n as usize).min(parts.len()));
    let today = given["day"].as_str().or(given["at"].as_str().and_then(|s| s.get(..10))).and_then(days).or_else(|| days(&crate::serve::today())).unwrap_or(0);
    let lines = lines(&parts[..spoken]);
    if lines.is_empty() { return Ok(json!({"todo": [], "chapters": [], "lines": 0})) }

    // People: written large inside a sentence, and doing something.
    let mut people: HashSet<String> = given["people"].as_array().map_or(HashSet::new(), |all| all.iter().filter_map(Value::as_str).map(str::to_lowercase).collect());
    let mut large: HashMap<String, usize> = HashMap::new();
    let mut nouns: HashSet<String> = HashSet::new();
    for line in &lines {
        let raw: Vec<&str> = line.text.split_whitespace().collect();
        for (i, w) in raw.iter().enumerate() {
            let small = bare(w);
            if i > 0 && upper(w) && small != "i" && !small.contains('\'') && !dated::names(&small) { *large.entry(small.clone()).or_default() += 1 }
            if among("the a an our their his her its your my this these those of about with more no any some every each", &small) || figure(w) {
                // "The weekly production meeting," is about a meeting.
                let run = raw[i + 1..].iter().scan(false, |ended, w| { if *ended { return None } *ended = w.ends_with([',', '.', '?', '!', ':', ';']); Some(bare(w)) }).take_while(|w| !among(VERBS, w) && !among("of for with to from in on at by and or but that which who where when as than because until so not is", w)).last();
                if let Some(head) = run.filter(|h| !figure(h) && !h.ends_with("ed")) { nouns.insert(stem(&head)); }
            }
        }
    }
    for line in &lines {
        let raw: Vec<&str> = line.text.split_whitespace().collect();
        for (i, w) in raw.iter().enumerate() {
            if upper(w) && large.contains_key(&bare(w)) && raw.get(i + 1).is_some_and(|v| acting(&bare(v)) && !upper(v)) && !w.ends_with([',', '.']) { people.insert(bare(w)); }
        }
    }

    // Subjects. A video's own slides say best what they are about.
    let slides: Vec<(f64, String)> = parts[spoken..].iter().filter_map(|p| {
        let title = p["text"].as_str()?.lines().map(str::trim).find(|l| l.chars().filter(|c| c.is_alphabetic()).count() > 2 && !l.starts_with("Shows "))?.trim_end_matches(['.', ':', ',']).to_string();
        Some((p["places"][0][2].as_f64()?, title))
    }).filter(|(_, t)| t.chars().count() <= 60).collect();
    let titles: Vec<Option<String>> = lines.iter().enumerate().map(|(i, l)| announced(l, i.checked_sub(1).map(|b| &lines[b]))).collect();
    let mut bonus: Vec<f64> = lines.iter().zip(&titles).map(|(l, t)| if t.is_some() { 7.0 } else if l.gap >= 2.0 { 1.5 } else { 0.0 }).collect();
    let mut shown: HashMap<usize, String> = HashMap::new();
    if slides.len() > 1 {
        for (at, title) in &slides {
            // The sentence that begins nearest to the change: people turn the page a moment before or after they say it.
            if let Some(i) = (0..lines.len()).filter(|i| lines[*i].timed).min_by(|a, b| (lines[*a].at - at).abs().total_cmp(&(lines[*b].at - at).abs())) && (lines[i].at - at).abs() < 12.0 {
                bonus[i] += 9.0;
                shown.entry(i).or_insert_with(|| title.clone());
            }
        }
    }
    // A document has headings of its own, so its pages do.
    let begins = if lines.iter().any(|l| l.timed) { subjects(&lines, &bonus) } else { (0..lines.len()).filter(|i| *i == 0 || lines[*i].part != lines[i - 1].part).collect() };
    let of = |i: usize| begins.partition_point(|b| *b <= i) - 1;
    let mut spread: HashMap<String, usize> = HashMap::new();
    for (k, b) in begins.iter().enumerate() {
        let end = begins.get(k + 1).copied().unwrap_or(lines.len());
        for t in lines[*b..end].iter().flat_map(|l| &l.terms).collect::<HashSet<_>>() { *spread.entry(t.clone()).or_default() += 1 }
    }
    let mut chapters: Vec<(usize, String)> = vec![];
    for (k, b) in begins.iter().enumerate() {
        let end = begins.get(k + 1).copied().unwrap_or(lines.len());
        let near = (*b..end.min(b + 2)).find_map(|i| shown.get(&i).cloned().or_else(|| titles[i].clone().filter(|t| !t.is_empty())));
        let title = near.unwrap_or_else(|| label(&lines, *b..end, begins.len(), &spread, &nouns, &people));
        // Two in a row with the same name are one.
        if !title.is_empty() && chapters.last().is_none_or(|(_, t)| !t.eq_ignore_ascii_case(&title)) { chapters.push((*b, title)) }
    }

    // What is to be done.
    let mut todo: Vec<(usize, String, Option<String>, Option<(i64, i64)>, f64)> = vec![];
    let mut agenda = false;
    for (i, line) in lines.iter().enumerate() {
        if titles[i].is_some() { agenda = has(&line.said, AGENDA) }
        for (text, who, day, sure) in duties(&lines, i, today, &people, agenda) {
            // The same thing said again a few sentences on, with the same day: the fuller one stays.
            let mine: HashSet<String> = terms(&text).into_iter().filter(|t| !plain(t)).collect();
            let twin = todo.iter().rposition(|(j, other, w, d, _)| i - j <= 8 && (d.is_none() || day.is_none() || *d == day) && (w.is_none() || who.is_none() || *w == who) && {
                let its: HashSet<String> = terms(other).into_iter().filter(|t| !plain(t)).collect();
                let both = mine.iter().filter(|t| its.contains(*t) && !dated::names(t)).count();
                both > 0 && 2 * both >= mine.len().min(its.len()) || *d == day && day.is_some() && (points(&text) || points(other)) && of(i) == of(*j)
            });
            match twin {
                Some(at) => {
                    let fuller = mine.len() + 2 * usize::from(day.is_some()) + usize::from(who.is_some()) >= terms(&todo[at].1).iter().filter(|t| !plain(t)).count() + 2 * usize::from(todo[at].3.is_some()) + usize::from(todo[at].2.is_some());
                    if fuller { todo[at] = (i, text, who, day, sure) }
                }
                None => todo.push((i, text, who, day, sure)),
            }
        }
    }

    let place = |i: usize| { let mut out = place(&lines[i]); out["chapter"] = json!(of(i)); out };
    let todo: Vec<Value> = todo.into_iter().map(|(i, text, who, day, _)| {
        let mut t = place(i);
        t["text"] = json!(text);
        t["who"] = json!(who);
        t["day"] = json!(day.map(|d| date(d.1)));
        if points(&text) { t["before"] = json!(before(&lines, i)) }
        t
    }).collect();
    let chapters: Vec<Value> = chapters.into_iter().map(|(b, title)| { let mut c = place(b); c["title"] = json!(title); c.as_object_mut().unwrap().remove("text"); c }).collect();
    Ok(json!({"todo": todo, "chapters": chapters, "lines": lines.len()}))
}

/// Whether a sentence points back to the one before: it has "it" or "them" early on, and nothing before that they could mean.
fn points(text: &str) -> bool {
    let w = words(text);
    let w = &w[w.iter().take(2).take_while(|w| among("and so but then well okay also", w)).count()..];
    w.first().is_some_and(|f| { let f = f.split('\'').next().unwrap_or(""); among(FACES, f) && !(f == "there" || f == "this" && w.get(1).is_some_and(|n| !among(VERBS, n)) || f == "that" && w.get(1).is_some_and(|n| !among(VERBS, n) && !n.contains('\''))) })
        || w.iter().take(6).any(|w| among("it them him her there", w)) && terms(text).iter().filter(|t| !plain(t)).count() < 2
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sentences_are_cut_where_they_end() {
        let of = |text: &str| { let c: Vec<char> = text.chars().collect(); cut(&c).into_iter().map(|(a, b)| c[a..b].iter().collect::<String>()).collect::<Vec<_>>() };
        assert_eq!(of("It costs $3.50. Mr. Berg called. Why? \"Because.\" Done"), ["It costs $3.50.", "Mr. Berg called.", "Why?", "\"Because.\"", "Done"]);
        assert_eq!(of("A line that a file broke\nin the middle. Next.\n\nHeading\n\n• One\n• Two"), ["A line that a file broke\nin the middle.", "Next.", "Heading", "• One", "• Two"]);
        assert!(of(" \n ").is_empty());
    }

    #[test]
    fn a_new_subject_is_heard() {
        let of = |text: &str| announced(&lines(&[json!({"text": text})])[0], None);
        for (text, title) in [("Next, the titanium.", "Titanium"), ("Let me start with the oven.", "Oven"), ("One more thing about quality.", "Quality"), ("First, safety.", "Safety"), ("Okay, now the new building.", "New building"), ("Discount: she asked for 10 percent.", "Discount")] {
            assert_eq!(of(text).as_deref(), Some(title), "{text}");
        }
        for text in ["Next we order the titanium.", "About four hours.", "Thank you.", "What about the oven?", "It tripped twice last week, both times above 240 degrees."] { assert_eq!(of(text), None, "{text}") }
    }

    #[test]
    fn what_was_agreed_comes_with_its_day() {
        let said = "Good morning, everybody. The oven tripped twice last week. The seal is worn. I would do it on Saturday morning, because nobody works that shift. \
            Good, the oven gets its new seal on Saturday. Then we order 200 bars from Norrholm today. So Daniel checks the torque by Wednesday, and Karen calls Kestrel tomorrow. Have a good week.";
        let got = run(&json!({"day": "2026-12-17", "parts": [{"text": said}]})).unwrap();
        let todo: Vec<(String, String)> = got["todo"].as_array().unwrap().iter().map(|t| (t["text"].as_str().unwrap().into(), t["day"].as_str().unwrap_or("").into())).collect();
        assert_eq!(todo.iter().map(|t| t.1.as_str()).collect::<Vec<_>>(), ["2026-12-19", "2026-12-17", "2026-12-23", "2026-12-18"], "{todo:?}");
        assert_eq!((got["todo"][2]["who"].as_str(), got["todo"][3]["who"].as_str()), (Some("Daniel"), Some("Karen")));
    }

    #[test]
    fn nothing_and_one_word_are_no_reason_to_fail() {
        for text in ["", "Hello.", "?", "240", "你好。"] { assert!(run(&json!({"parts": [{"text": text, "places": [[0, 1, 0.0, 0.5]]}]})).is_ok(), "{text}") }
        assert!(run(&json!({})).is_err());
    }
}

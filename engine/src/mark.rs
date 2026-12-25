//! Whether a model's reply is right, without asking another model.
//!
//! A test of a prompt is only as good as what marks its replies. "Contains the answer" passes "it wasn't Dana" for Dana and "unpaid" for
//! paid, and a second model as the judge has moods of its own. So there are four ways, each with its reason in words:
//!
//! - label: a program reads the reply, so it has to be the label and nothing else.
//! - number: the figure that the reply gives as its answer, not just any that it mentions.
//! - words: the reply gives this as its answer, doesn't deny it and doesn't waver.
//! - fields: a JSON object with these values.
//!
//! What every reply has to keep to (a length, words that must never be there) comes on top. `python3 ci/prompts.py marks` says how often this agrees with people.

use serde_json::{Value, json};

#[derive(Debug)]
pub struct Mark { pub right: bool, pub why: String, pub parts: Vec<(String, bool)> }
fn right() -> Mark { Mark { right: true, why: String::new(), parts: vec![] } }
fn wrong(why: impl Into<String>) -> Mark { Mark { right: false, why: why.into(), parts: vec![] } }

/// What a model thought aloud isn't its reply.
fn aloud(text: &str) -> String {
    let mut out = text.to_string();
    while let (Some(a), Some(b)) = (out.find("<think>"), out.find("</think>")) { if a >= b { break } out.replace_range(a..b + 8, "") }
    out
}
/// One way to write quotes, dashes and spaces.
fn plain(text: &str) -> String {
    let same: String = text.chars().map(|c| match c { '‘' | '’' | '`' => '\'', '“' | '”' | '„' => '"', '‐' | '‑' | '–' | '—' | '−' => '-', '\u{a0}' | '\u{202f}' | '\u{2009}' => ' ', c => c }).collect();
    same.split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase()
}
/// A label without what stands around it: "**Billing**." is Billing.
fn bare(text: &str) -> String {
    let mut t = text.trim();
    if t.starts_with("```") && t.ends_with("```") && t.len() > 6 {
        t = t[3..t.len() - 3].trim();
        if let Some((first, rest)) = t.split_once('\n') && first.chars().all(char::is_alphanumeric) && !rest.trim().is_empty() { t = rest }
    }
    plain(t).trim_matches(|c: char| c.is_whitespace() || "\"'*_.!`".contains(c)).to_string()
}
/// The words of a text. "Next-day" is written "next day" too, but a part number keeps its dash.
fn words(text: &str) -> Vec<String> {
    let t: Vec<char> = plain(text).chars().collect();
    let t: String = t.iter().enumerate().map(|(i, c)| if *c == '-' && i > 0 && t[i - 1].is_alphabetic() && t.get(i + 1).is_some_and(|n| n.is_alphabetic()) { ' ' } else { *c }).collect();
    t.split(|c: char| !(c.is_alphanumeric() || "'$%.,-/:&+#".contains(c))).map(|w| w.trim_matches(|c: char| ".,:'-/".contains(c)).to_string()).filter(|w| !w.is_empty()).collect()
}
fn short(text: &str) -> String { let t = text.split_whitespace().collect::<Vec<_>>().join(" "); if t.chars().count() > 60 { format!("{}…", t.chars().take(59).collect::<String>().trim_end()) } else { t } }

/// What comes after a model has put itself right: "So 40. Wait, that's wrong. It is 45."
const TURNS: [&str; 15] = ["correction", "wait", "actually", "sorry", "scratch that", "my mistake", "let me correct", "let me redo", "let me recheck", "on second thought", "i misread", "i meant", "i mean", "to correct", "apologies"];
fn last_word(text: &str) -> &str {
    let low = text.to_ascii_lowercase();
    let at = TURNS.iter().filter_map(|t| low.match_indices(t).filter(|(i, _)| { let before = low[..*i].chars().next_back(); let after = low[i + t.len()..].chars().next(); !before.is_some_and(char::is_alphanumeric) && !after.is_some_and(char::is_alphanumeric) }).last().map(|(i, _)| i + t.len())).max();
    // "Billing. Sorry for the confusion!" takes nothing back. What does names something else: a figure, a day, a name.
    match at { Some(i) if { let rest = text[i..].trim_start_matches(|c: char| !c.is_alphanumeric()); rest.contains(|c: char| c.is_ascii_digit()) || rest.split_whitespace().skip(1).any(|w| w.starts_with(char::is_uppercase) && w != "I") || rest.split_whitespace().count() == 1 && rest.starts_with(char::is_uppercase) } => &text[i..], _ => text }
}

/// A figure in a text: what it is worth, where it stands, and whether it is marked as bold.
#[derive(Clone, Copy, Debug)]
struct Figure { worth: f64, from: usize, to: usize, bold: bool }

fn figures(text: &str) -> Vec<Figure> {
    let b = text.as_bytes();
    let digit = |i: usize| b.get(i).is_some_and(u8::is_ascii_digit);
    let (mut out, mut i, mut bold) = (vec![], 0, false);
    while i < b.len() {
        if text[i..].starts_with("**") { bold = !bold; i += 2; continue }
        if !(digit(i) || b[i] == b'.' && digit(i + 1) && !(i > 0 && digit(i - 1))) { i += text[i..].chars().next().map_or(1, char::len_utf8); continue }
        let from = i;
        while digit(i) || (b.get(i) == Some(&b',') || b.get(i) == Some(&b'.')) && digit(i + 1) || b.get(i) == Some(&b'\'') && (1..=3).all(|k| digit(i + k)) && !digit(i + 4) || b.get(i) == Some(&b' ') && i > from && (1..=3).contains(&(i - from)) && (1..=3).all(|k| digit(i + k)) && !digit(i + 4) { i += 1 }
        let raw = &text[from..i];
        let next = &text[i..];
        // Days, times, phone numbers and the names of things aren't figures: 2026-12-24, 10:30, INV-1042, A4.
        let before = text[..from].chars().next_back();
        let joined = |c: Option<char>| matches!(c, Some('-' | '/' | ':'));
        let named = before.is_some_and(|c| c.is_alphabetic() || c == '#') || joined(before) && text[..from - 1].chars().next_back().is_some_and(char::is_alphanumeric) || joined(next.chars().next()) && next[1..].starts_with(|c: char| c.is_ascii_digit()) && !next.starts_with('/');
        let listed = (next.starts_with(". ") || next.starts_with(") ")) && raw.len() < 3 && text[..from].trim_end_matches(' ').chars().next_back().is_none_or(|c| c == '\n');
        if named { while b.get(i).is_some_and(|c| c.is_ascii_alphanumeric() || b"-/:.".contains(c)) { i += 1 } continue }
        if listed { continue }
        let Some(mut worth) = value(raw) else { continue };
        let after = next.trim_start().to_ascii_lowercase();
        let scale = if after.starts_with("million") || next.starts_with(['m', 'M']) && !next[1..].starts_with(char::is_alphanumeric) && text[..from].ends_with(['$', '€', '£']) { 1e6 } else if after.starts_with("thousand") || next.starts_with(['k', 'K']) && !next[1..].starts_with(char::is_alphanumeric) { 1e3 } else { 1.0 };
        worth *= scale;
        // "-4.5" is below zero, and "100 - 4.5" is a sum.
        if text[..from].trim_end_matches(['$', '€', '£']).strip_suffix(['-', '−']).is_some_and(|b| b.chars().next_back().is_none_or(|c| c.is_whitespace() || "(*=:".contains(c))) { worth = -worth }
        out.push(Figure { worth, from, to: i, bold });
    }
    // Small numbers are often written out.
    let mut at = 0;
    for w in text.split(|c: char| !c.is_alphabetic() && c != '-') {
        let from = w.as_ptr() as usize - text.as_ptr() as usize;
        if from >= at && w.len() > 2 && !["one", "zero", "none"].contains(&w.to_ascii_lowercase().as_str()) && let Some(n) = crate::heard::spelled(&w.to_ascii_lowercase()) { out.push(Figure { worth: n, from, to: from + w.len(), bold: false }); at = from + w.len() }
    }
    out.sort_by_key(|f| f.from);
    out
}
/// "1,250.00", "1 250" and "1.250,00" are the same amount.
fn value(raw: &str) -> Option<f64> {
    let t: String = raw.chars().filter(|c| *c != ' ' && *c != '\'').collect();
    let (dot, comma) = (t.rfind('.'), t.rfind(','));
    let clean = match (dot, comma) {
        (Some(d), Some(c)) if c > d => t.replace('.', "").replace(',', "."),
        (None, Some(c)) if t.len() - c != 4 && t.matches(',').count() == 1 => t.replace(',', "."),
        (Some(_), None) if t.matches('.').count() > 1 => t.replace('.', ""),
        _ => t.replace(',', ""),
    };
    clean.parse().ok()
}
fn close(a: f64, b: f64) -> bool { (a - b).abs() <= 1e-9 * a.abs().max(b.abs()).max(1.0) }

/// The figure that a reply gives as its answer, or two if it wavers between them.
fn given(said: &str, input: &str) -> Vec<f64> {
    let text = last_word(said);
    let low = text.to_ascii_lowercase();
    // "No longer 14 days, but 30": the first one is denied.
    let denied = |f: &Figure| { let before: Vec<&str> = low[..f.from].rsplit(['.', ';', '\n', ',']).next().unwrap_or("").split_whitespace().collect(); let near = &before[before.len().saturating_sub(4)..]; near.iter().any(|w| negates(w)) && !near.iter().any(|w| ["but", "more", "less", "over", "under", "exceed", "above"].contains(w)) };
    let every = figures(text);
    let all: Vec<Figure> = every.iter().copied().filter(|f| !denied(f)).collect();
    if all.is_empty() && !every.is_empty() { return vec![] }
    let mut kinds: Vec<f64> = vec![];
    for f in &all { if !kinds.iter().any(|k| close(*k, f.worth)) { kinds.push(f.worth) } }
    if kinds.len() < 2 { return kinds }
    let between = |a: &Figure, b: &Figure| low[a.to..b.from].trim_matches(|c: char| !c.is_alphanumeric() && c != '-').to_string();
    let wavers = |f: &Figure| all.windows(2).find(|p| (close(p[0].worth, f.worth) || close(p[1].worth, f.worth)) && !close(p[0].worth, p[1].worth) && {
        let joint = between(&p[0], &p[1]);
        let joint = joint.trim_start_matches(|c: char| !c.is_alphabetic());
        joint == "or" || joint.starts_with("or ") && joint.split_whitespace().count() < 5 || joint == "to" && low[..p[0].from].trim_end().ends_with("between")
            || joint == "and" && low[..p[0].from].trim_end_matches(['$', '€', '£', ' ']).ends_with("between")
    }).map(|p| vec![p[0].worth, p[1].worth]);
    // Bold is what a model wants to be read. The last bold figure is its answer, unless bold marks a whole list.
    let bold: Vec<&Figure> = all.iter().filter(|f| f.bold).collect();
    let mut picks: Vec<&Figure> = vec![];
    if let Some(last) = bold.last() && (bold.iter().all(|f| close(f.worth, last.worth)) || low[..last.from].rfind(['.', '\n']).is_some_and(|i| low[i..last.from].contains("total") || low[i..last.from].contains("answer") || low[i..last.from].contains("final"))) { picks.push(last) }
    // Then what follows "=", "total" or "the answer is", and then what follows "is" in a sentence.
    let strong = ["=", "total", "answer", "result", "final", "equals", "comes to", "come to", "amounts to", "works out", "sum", "therefore", "altogether", "in all", "leaves", "makes", "average", "gives", "that is", "which is"];
    let cue = |f: &Figure, cues: &[&str]| { let from = low[..f.from].rfind(['\n', ';']).map_or(0, |i| i + 1).max(low[..f.from].rfind(". ").map_or(0, |i| i + 2)).max(all.iter().filter(|g| g.to <= f.from).map(|g| g.to).next_back().unwrap_or(0)); let part = &low[from..f.from]; cues.iter().any(|c| if c.len() < 4 { part.split(|x: char| x.is_whitespace() || x == ':').any(|w| w == *c) } else { part.contains(c) }) };
    if picks.is_empty() && let Some(f) = all.iter().rev().find(|f| cue(f, &strong)) { picks.push(f) }
    let read: Vec<f64> = figures(input).iter().map(|f| f.worth).collect();
    if picks.is_empty() { let new: Vec<&Figure> = all.iter().filter(|f| !read.iter().any(|r| close(*r, f.worth))).collect(); if let Some(last) = new.last() && new.iter().all(|f| close(f.worth, last.worth)) { picks.push(last) } }
    if picks.is_empty() && let Some(f) = all.iter().find(|f| cue(f, &["is", "are", "was", "be", "costs", "cost", "'s", "need", "needs", "owe", "owes", "pay", "price", "amount"])) { picks.push(f) }
    let pick = picks.first().copied().unwrap_or(&all[0]);
    wavers(pick).unwrap_or_else(|| vec![pick.worth])
}

fn number(said: &str, answers: &[String], input: &str) -> Mark {
    let want: Vec<f64> = answers.iter().filter_map(|a| figures(a).first().map(|f| f.worth)).collect();
    if want.is_empty() { return wrong("The right answer has no figure in it.") }
    let got = given(said, input);
    let tell = |n: f64| { let s = format!("{n:.4}"); s.trim_end_matches('0').trim_end_matches('.').to_string() };
    match got[..] {
        [] => wrong("It gives no figure."),
        [n] if want.iter().any(|w| close(*w, n)) => right(),
        [n] => wrong(format!("It gives {}.", tell(n))),
        [a, b, ..] => wrong(format!("It wavers between {} and {}.", tell(a), tell(b))),
    }
}

/// The words that count in an answer: "the landlord" is "landlord", and "with the neighbour" is "neighbour".
fn meant(text: &str) -> Vec<String> {
    let all = bared(words(text));
    let skip = all.iter().take_while(|w| ["with", "at", "in", "on", "by", "to", "from", "of", "for"].contains(&w.as_str())).count();
    if skip < all.len() { all[skip..].to_vec() } else { all }
}
fn bared(all: Vec<String>) -> Vec<String> { let less: Vec<String> = all.iter().filter(|w| !["the", "a", "an"].contains(&w.as_str())).cloned().collect(); if less.is_empty() { all } else { less } }
/// A full stop after "Dr" ends no sentence.
fn titled(text: &str) -> String {
    let mut out = text.replace("**", "");
    for t in ["Mr", "Mrs", "Ms", "Dr", "Prof", "St", "No", "Inc", "Ltd", "Co", "Jr", "Sr", "approx"] { out = out.replace(&format!(" {t}. "), &format!(" {t} ")); if let Some(rest) = out.strip_prefix(&format!("{t}. ")) { out = format!("{t} {rest}") } }
    out
}
/// Where a phrase stands in a text, word by word.
fn places(text: &[String], phrase: &[String]) -> Vec<usize> { beside(text, phrase, None) }
/// One letter off is the same word, such as tyre and tire, unless what was read has the other one too.
fn beside(text: &[String], phrase: &[String], read: Option<&[String]>) -> Vec<usize> {
    if phrase.is_empty() || text.len() < phrase.len() { return vec![] }
    let near = |a: &str, b: &str| read.is_some_and(|r| a.len() > 3 && b.len() > 3 && a.chars().chain(b.chars()).all(char::is_alphabetic) && !r.iter().any(|x| x == a) && {
        let (a, b): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
        let front = a.iter().zip(&b).take_while(|(x, y)| x == y).count();
        let back = a[front..].iter().rev().zip(b[front..].iter().rev()).take_while(|(x, y)| x == y).count();
        front > 0 && a.len().max(b.len()) - front - back == 1
    });
    let alike = |a: &str, b: &str| a == b || a.strip_suffix("'s") == Some(b) || a.strip_suffix('s') == Some(b) && b.len() > 3 && b.chars().all(char::is_alphabetic) || value(a).is_some_and(|x| value(b).is_some_and(|y| close(x, y))) || near(a, b);
    let exact: Vec<usize> = (0..=text.len() - phrase.len()).filter(|&i| phrase.iter().enumerate().all(|(k, p)| alike(&text[i + k], p))).collect();
    if !exact.is_empty() || read.is_none() || phrase.len() < 2 { return exact }
    // "Prints a label" is printing a label, and "the front brake pads" are the front pads.
    let stem = |a: &str, b: &str| alike(a, b) || a.len() > 3 && b.len() > 3 && crate::own::roots(a).first().is_some_and(|x| crate::own::roots(b).first().is_some_and(|y| crate::own::same(x, y)));
    (0..text.len()).filter(|&i| {
        let (mut at, mut spare) = (i, 1);
        phrase.iter().enumerate().all(|(k, p)| {
            if k > 0 && spare > 0 && text.get(at).is_some_and(|w| !stem(w, p) && !["and", "or", "but", "not"].contains(&w.as_str())) { at += 1; spare -= 1 }
            at += 1;
            text.get(at - 1).is_some_and(|w| stem(w, p))
        })
    }).collect()
}
const NO: [&str; 10] = ["not", "never", "isn't", "wasn't", "aren't", "cannot", "neither", "nor", "no", "without"];
fn negates(w: &str) -> bool { NO.contains(&w) || w.ends_with("n't") }

/// "Two days later would be Saturday, but we are closed, so it is Monday": what counts comes after "so", if a name or a day stands there.
fn concluded<'a>(text: &'a str, answers: &[String], input: &str) -> &'a str {
    let low = text.to_ascii_lowercase();
    let Some(i) = [", so ", ". so ", "therefore", "thus", "that means", "which means", "in the end"].iter().filter_map(|c| low.rfind(c).map(|i| i + c.len())).max() else { return text };
    let names = |t: &str| -> Vec<String> { t.split(|c: char| !(c.is_alphanumeric() || c == '-')).filter(|w| w.len() > 2 && w.starts_with(char::is_uppercase)).map(str::to_lowercase).collect() };
    let (there, mine) = (names(&text[i..]), answers.iter().flat_map(|a| words(a)).collect::<Vec<_>>());
    if there.iter().any(|n| names(input).contains(n) || mine.contains(n)) { &text[i..] } else { text }
}
fn own_roots(text: &str) -> Vec<String> { crate::own::roots(text).into_iter().filter(|r| !["is", "are", "was", "were", "on", "in", "of", "the", "at", "s"].contains(&r.as_str())).collect() }
/// Whether a reply begins with something else that was read, and the answer only comes in a later part of it: "The landlord pays. The
/// tenant has to report it" says the landlord.
fn passing(text: &str, wants: &[Vec<String>], input: &str) -> bool {
    let Some(end) = input.rfind('?') else { return false };
    let from = input[..end].rfind(['.', '!', '?', '\n']).map_or(0, |i| i + 1);
    let (asked, read) = (words(&input[from..end]), words(&input[..from]));
    let parts: Vec<Vec<String>> = text.split(['\n', ';', ',']).flat_map(|s| s.split(". ")).flat_map(|s| s.split(" and ")).flat_map(|s| s.split(" but ")).flat_map(|s| s.split(" because ")).flat_map(|s| s.split(" after ")).flat_map(|s| s.split(" before ")).flat_map(|s| s.split(" while ")).map(|s| bared(words(s))).filter(|p| !p.is_empty()).collect();
    let small = ["the", "a", "an", "in", "at", "on", "by", "to", "from", "with", "it", "is", "was", "that", "this", "its", "your", "our", "my", "his", "her", "their", "for", "of", "yes", "no", "not", "answer", "here", "sure", "well", "based", "according"];
    let Some(first) = parts.first().and_then(|p| p.iter().find(|w| !small.contains(&w.as_str()))) else { return false };
    parts.len() > 1 && read.contains(first) && !asked.contains(first) && wants.iter().all(|w| !w.contains(first) && beside(&parts[0], w, Some(&read)).is_empty()) && !parts[0].iter().any(|w| negates(w) && !asked.iter().any(|a| negates(a)) || w == "after" || w == "if" || w == "since")
}

fn phrase(said: &str, answers: &[String], input: &str) -> Mark {
    let read = words(input);
    let whole = titled(last_word(said));
    let text = concluded(&whole, answers, input);
    let sentences: Vec<Vec<String>> = text.split(['\n', ';', '?', '!']).flat_map(|s| s.split(". ")).flat_map(|s| s.split(": ")).map(|s| bared(words(s))).collect();
    let wants: Vec<Vec<String>> = answers.iter().map(|a| meant(a)).collect();
    let (mut found, mut denied, mut wavers) = (false, false, false);
    for a in answers {
        let want = meant(a);
        for w in &sentences { for i in beside(w, &want, Some(&read)) {
            let (before, after) = (&w[..i], &w[i + want.len()..]);
            let near = &before[before.len().saturating_sub(4)..];
            let own = want.iter().any(|x| negates(x));
            let from = near.iter().rposition(|x| ["but", "so", "and", "because", "is"].contains(&x.as_str())).map_or(0, |k| k + 1);
            let near = near.join(" ");
            if !own && (before[before.len().saturating_sub(4)..][from..].iter().any(|x| negates(x)) || ["instead of", "rather than", "other than", "unlike", "except", "formerly", "previously"].iter().any(|n| near.ends_with(n)) || (0..3).any(|k| after.get(k).is_some_and(|x| x.ends_with("n't") || ["is", "was", "are", "were", "has", "did", "does", "will"].contains(&x.as_str()) && after.get(k + 1).is_some_and(|y| y == "not")))) { denied = true; continue }
            // "Monday or Tuesday" is no answer, and neither is "either Dana or Priya".
            let or = |x: Option<&String>| x.is_some_and(|x| x == "or");
            let other = |part: &[String]| !answers.iter().any(|b| !places(part, &meant(b)).is_empty());
            if (or(after.first()) && after.len() > 1 && !["so", "later", "earlier", "before", "after", "more", "less"].contains(&after[1].as_str()) && other(&after[1..]) || or(before.last()) && before.len() > 1 && other(&before[..before.len() - 1])) && !own { wavers = true; continue }
            // "Either in Hamburg or in Bremen", "it could be blue".
            if !own && w.iter().any(|x| x == "either") && w.iter().any(|x| x == "or") || before[before.len().saturating_sub(3)..].iter().any(|x| ["could", "might", "possibly", "perhaps", "maybe", "may"].contains(&x.as_str())) { wavers = true; continue }
            found = true;
        } }
        // One of a whole list is no answer: "the order had screws, hinges, brackets and handles".
        if found && passing(text, &wants, input) { return wrong("It gives something else, and names this only in passing.") }
        if found && listed(text, &want) { return wrong("It lists several, and doesn't say which.") }
    }
    // "The hoist's wire rope was frayed" says that the wire rope on the hoist is frayed.
    if !found && !wavers && !denied {
        let roots = |w: &[String]| -> Vec<String> { own_roots(&w.join(" ")) };
        found = wants.iter().any(|want| { let is = roots(want); let near = is.len() + if is.len() > 2 { 5 } else { 1 };
            is.len() > 1 && !(want.len() == 2 && answers.iter().any(|a| a.split_whitespace().last().is_some_and(|l| l.starts_with(char::is_uppercase)))) && !want.iter().any(|x| negates(x)) && sentences.iter().any(|w| (0..w.len()).any(|i| { let part = &w[i..w.len().min(i + near)]; let has = roots(part); let coded = |x: &String| x.contains('-') || x.chars().any(|c| c.is_ascii_digit()); if want.iter().any(|x| coded(x) && !part.contains(x)) { return false } is.iter().all(|r| has.iter().any(|h| crate::own::same(h, r))) && !part.iter().chain(&w[i.saturating_sub(3)..i]).any(|x| negates(x) || x == "or") })) });
    }
    // "Ferreira, João" is João Ferreira.
    if !found && !wavers && !denied { found = answers.iter().any(|a| matches!(words(a).as_slice(), [first, last] if text.contains(',') && sentences.iter().any(|w| places(w, &[last.clone(), first.clone()]).first() == Some(&0)))) }
    if !found && !wavers && !denied {
        // "Friday, 14 August" and "August 14th" are one day.
        let days = |t: &str| crate::dated::find(t, 20_000).into_iter().filter(|d| d.from == d.to && !d.open).map(|d| d.from).collect::<Vec<_>>();
        let (want, got): (Vec<_>, Vec<_>) = (answers.iter().flat_map(|a| days(a)).collect(), days(text));
        if !want.is_empty() && got.iter().any(|g| want.contains(g)) && got.iter().all(|g| want.contains(g)) { found = true }
    }
    if found && !wavers { right() } else if wavers { wrong("It wavers between two answers.") } else if denied { wrong(format!("It says that it isn't {}.", short(&answers[0]))) }
        else if said.trim().is_empty() { wrong("It says nothing.") } else { wrong("The answer isn't in it.") }
}

/// Whether a text only counts it up among others.
fn listed(text: &str, want: &[String]) -> bool {
    text.split(['\n', '.', ';']).any(|s| {
        let parts: Vec<&str> = s.split(", ").collect();
        if parts.len() < 3 || !["and ", "or "].iter().any(|j| parts[parts.len() - 1].contains(j)) { return false }
        let items: Vec<Vec<String>> = parts.iter().flat_map(|p| p.split(" and ").flat_map(|q| q.split(" or "))).map(words).collect();
        items.len() > 3 && items[1..].iter().all(|i| i.len() < 5) && items.iter().enumerate().any(|(i, x)| if i == 0 { x.ends_with(want) } else { x == want })
    })
}

fn label(said: &str, answers: &[String], input: &str) -> Mark {
    let got = bare(said);
    if answers.iter().any(|a| bare(a) == got) { return right() }
    if got.is_empty() { return wrong("It says nothing.") }
    if phrase(said, answers, input).right { return wrong("The right word, but not by itself.") }
    wrong(format!("It says “{}”.", short(said)))
}

/// The JSON objects in a text, in their order.
fn objects(text: &str) -> Vec<Value> {
    let (mut out, mut at) = (vec![], 0);
    while let Some(i) = text[at..].find('{').map(|i| at + i) {
        let mut read = serde_json::Deserializer::from_str(&text[i..]).into_iter::<Value>();
        match read.next() { Some(Ok(v)) => { at = i + read.byte_offset(); out.push(v) } _ => at = i + 1 }
    }
    out
}
fn nothing(v: &Value) -> bool { match v { Value::Null => true, Value::String(s) => ["", "null", "none", "n/a", "na", "-", "unknown", "not given", "not stated"].contains(&plain(s).as_str()), _ => false } }
fn equal(want: &Value, got: &Value) -> bool {
    match (want, got) {
        (Value::Null, g) => nothing(g),
        (Value::Number(a), Value::Number(b)) => close(a.as_f64().unwrap_or(f64::NAN), b.as_f64().unwrap_or(f64::NAN)),
        (Value::Number(a), Value::String(s)) => { let f = figures(s); f.len() == 1 && close(f[0].worth, a.as_f64().unwrap_or(f64::NAN)) }
        (Value::String(s), Value::Number(_)) => { let f = figures(s); f.len() == 1 && s.trim().parse::<f64>().is_ok() && equal(&json!(f[0].worth), got) }
        (Value::Bool(a), Value::String(s)) => match plain(s).as_str() { "true" | "yes" => *a, "false" | "no" => !*a, _ => false },
        (Value::String(a), Value::String(b)) => bare(a) == bare(b),
        (Value::Array(a), Value::Array(b)) => a.len() == b.len() && a.iter().zip(b).all(|(a, b)| equal(a, b)),
        (Value::Object(a), Value::Object(b)) => a.iter().all(|(k, v)| equal(v, b.get(k).unwrap_or(&Value::Null))),
        (a, b) => a == b,
    }
}
fn fields(said: &str, want: &Value) -> Mark {
    let Some(want) = want.as_object() else { return wrong("The right answer has no fields.") };
    let all = objects(said);
    // An object that only holds the one that is meant, such as {"result": {…}}, is no other answer.
    let Some(got) = all.iter().rev().find(|o| want.keys().any(|k| !o[k].is_null())).or(all.last()) else { return wrong(if said.contains('{') { "Its JSON can't be read." } else { "It gives no JSON." }) };
    let parts: Vec<(String, bool)> = want.iter().map(|(k, v)| (k.clone(), equal(v, &got[k]))).collect();
    let off: Vec<String> = want.iter().zip(&parts).filter(|(_, p)| !p.1).map(|((k, _), _)| if got.get(k).is_none() { format!("{k} is missing") } else { format!("{k} is {}", short(&got[k].to_string())) }).collect();
    Mark { right: off.is_empty(), why: if off.is_empty() { String::new() } else { format!("{}.", off.join(", ")) }, parts }
}

/// What every reply has to keep to.
fn limits(said: &str, rules: &Value) -> Option<String> {
    let text = words(said);
    if let Some(most) = rules["words"].as_u64() && text.len() as u64 > most { return Some(format!("It has {} words, and {most} are the most.", text.len())) }
    for never in rules["never"].as_array().into_iter().flatten().filter_map(Value::as_str) { if !places(&text, &words(never)).is_empty() { return Some(format!("It says “{never}”.")) } }
    for must in rules["always"].as_array().into_iter().flatten().filter_map(Value::as_str) { if places(&text, &words(must)).is_empty() { return Some(format!("“{must}” is missing.")) } }
    None
}

/// The way that fits a list of right answers, one list for each case.
pub fn way(all: &[Vec<Value>]) -> &'static str {
    let one: Vec<&Value> = all.iter().filter_map(|a| a.first()).collect();
    if one.is_empty() { return "none" }
    if one.iter().all(|v| v.is_object()) { return "fields" }
    let text: Vec<String> = one.iter().map(|v| v.as_str().map_or_else(|| v.to_string(), String::from)).collect();
    if text.iter().all(|t| { let f = figures(t); f.len() == 1 && t.chars().filter(|c| c.is_alphabetic()).count() < 4 }) { return "number" }
    // A few words that come again and again are the names of heaps to sort into.
    let mut kinds: Vec<String> = text.iter().map(|t| bare(t)).collect();
    kinds.sort();
    kinds.dedup();
    if text.len() >= 6 && kinds.len() * 3 <= text.len() && kinds.iter().all(|k| k.split(' ').count() < 5) { "label" } else { "words" }
}

/// `given` holds "way" and "items" [{"said", "answers", "input"?}], and "rules" for all. Without a way it is found, and told.
pub fn run(given: &Value) -> Result<Value, String> {
    let items = given["items"].as_array().ok_or("There is nothing to mark.")?;
    let answers = |i: &Value| -> Vec<Value> { i["answers"].as_array().cloned().unwrap_or_default() };
    let all: Vec<Vec<Value>> = items.iter().map(answers).collect();
    let way = match given["way"].as_str() { Some(w @ ("label" | "number" | "words" | "fields" | "none")) => w, Some(w) => return Err(format!("There is no way called {w} to mark a reply.")), None => way(&all) };
    let marks: Vec<Value> = items.iter().zip(&all).filter(|(i, _)| i["said"].is_string()).map(|(item, answers)| {
        let said = aloud(item["said"].as_str().unwrap_or(""));
        let text: Vec<String> = answers.iter().map(|v| v.as_str().map_or_else(|| v.to_string(), String::from)).collect();
        let mut mark = match way {
            "none" => if said.trim().is_empty() { wrong("It says nothing.") } else { right() },
            _ if answers.is_empty() => wrong("Nobody has said what is right here."),
            "label" => label(&said, &text, item["input"].as_str().unwrap_or("")),
            "number" => number(&said, &text, item["input"].as_str().unwrap_or("")),
            "words" => phrase(&said, &text, item["input"].as_str().unwrap_or("")),
            _ => answers.iter().map(|a| fields(&said, a)).reduce(|a, b| if a.right { a } else { b }).unwrap(),
        };
        if let Some(why) = limits(&said, &given["rules"]) { mark.right = false; mark.why = if mark.why.is_empty() { why } else { format!("{} {why}", mark.why) } }
        json!({"right": mark.right, "why": mark.why, "parts": mark.parts.iter().map(|(k, ok)| json!([k, ok])).collect::<Vec<_>>()})
    }).collect();
    Ok(json!({"way": way, "marks": marks}))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mark(way: &str, input: &str, answer: Value, said: &str) -> (bool, String) {
        let m = run(&json!({"way": way, "items": [{"input": input, "answers": [answer], "said": said}]})).unwrap()["marks"][0].clone();
        (m["right"] == json!(true), m["why"].as_str().unwrap().to_string())
    }

    #[test]
    fn a_label_stands_by_itself() {
        for said in ["Billing", " **billing**. ", "\"Billing\"", "```\nBilling\n```", "<think>Is it returns? No.</think>\nBilling"] { assert!(mark("label", "", json!("Billing"), said).0, "{said}") }
        for (said, why) in [("The category is Billing.", "The right word, but not by itself."), ("Returns", "It says “Returns”."), ("", "It says nothing."), ("Unbilling", "It says “Unbilling”.")] { assert_eq!(mark("label", "", json!("Billing"), said), (false, why.into())) }
    }

    #[test]
    fn the_figure_that_is_the_answer() {
        let input = "25 units at $50 each, delivery in 30 days";
        for said in ["1250", "$1,250.00", "The total is $1,250 for 25 units at $50 each.", "25 × $50 = **$1,250**, delivered in 30 days", "1.250,00 €", "25 * 50 = 1,200. Wait, that's wrong. It is 1,250.", "That comes to 1 250 dollars", "1. Units: 25\n2. Price: 50\nTotal: 1250"] { assert!(mark("number", input, json!("1250"), said).0, "{said}: {:?}", mark("number", input, json!("1250"), said)) }
        for (said, why) in [("$1,205", "It gives 1205."), ("Either 1,250 or 1,300.", "It wavers between 1250 and 1300."), ("I can't tell.", "It gives no figure."), ("The total is 1,300 and not 1,250.", "It gives 1300."), ("25 units", "It gives 25.")] { assert_eq!(mark("number", input, json!("1250"), said), (false, why.into()), "{said}") }
        assert!(mark("number", "", json!("12"), "Twelve days.").0 && mark("number", "", json!("-4.5"), "The change is -4.5%").0 && mark("number", "", json!("2500000"), "about $2.5 million").0);
        assert!(!mark("number", "", json!("1042"), "See INV-1042 of 2026-12-24.").0);
    }

    #[test]
    fn words_that_are_the_answer_and_not_denied() {
        for (answer, said) in [("Dana", "It was Dana who signed."), ("Thursday", "Delivery is on **Thursday**."), ("not covered", "This is not covered by the warranty."), ("Keller Pump", "Keller Pump's order is the late one."), ("Dana", "It wasn't Priya but Dana.")] { assert!(mark("words", "", json!(answer), said).0, "{said}") }
        for (answer, said, why) in [("Dana", "It wasn't Dana.", "It says that it isn't Dana."), ("paid", "The invoice is unpaid.", "The answer isn't in it."), ("Monday", "Either Monday or Tuesday.", "It wavers between two answers."), ("Dana", "Priya signed it instead of Dana.", "It says that it isn't Dana.")] { assert_eq!(mark("words", "", json!(answer), said), (false, why.into()), "{said}") }
    }

    #[test]
    fn fields_one_by_one() {
        let want = json!({"supplier": "Keller", "amount": 1250, "paid": false, "due": "2027-01-15", "note": null});
        for said in [r#"{"supplier":"KELLER","amount":"$1,250.00","paid":"no","due":"2027-01-15"}"#, "Sure! Here it is:\n```json\n{\"supplier\": \"Keller\", \"amount\": 1250.0, \"paid\": false, \"due\": \"2027-01-15\", \"note\": \"\", \"more\": 1}\n```"] { assert!(mark("fields", "", want.clone(), said).0, "{said}: {:?}", mark("fields", "", want.clone(), said)) }
        assert_eq!(mark("fields", "", want.clone(), r#"{"supplier":"Keller","amount":1205,"paid":false}"#), (false, "amount is 1205, due is missing.".into()));
        assert_eq!(mark("fields", "", want, "Keller, 1250").1, "It gives no JSON.");
    }

    #[test]
    fn what_every_reply_keeps_to_and_the_way_that_fits() {
        let rules = json!({"words": 8, "never": ["guarantee"], "always": ["regards"]});
        let marks = run(&json!({"way": "none", "rules": rules, "items": [{"said": "We will look into it. Regards"}, {"said": "We guarantee it. Regards"}, {"said": "We will look into it."}, {"said": "We will look into it as soon as we can. Regards"}]})).unwrap();
        assert_eq!(marks["marks"].as_array().unwrap().iter().map(|m| m["why"].as_str().unwrap()).collect::<Vec<_>>(), ["", "It says “guarantee”.", "“regards” is missing.", "It has 11 words, and 8 are the most."]);
        let of = |v: Vec<Value>| way(&v.into_iter().map(|x| vec![x]).collect::<Vec<_>>());
        assert_eq!(of(["Billing", "Returns", "Billing", "Billing", "Returns", "Billing"].map(Value::from).to_vec()), "label");
        assert_eq!((of(vec![json!("$12.50"), json!(7)]), of(vec![json!({"a": 1})]), of(vec![json!("Dana Whitlock"), json!("Thursday")]), of(vec![])), ("number", "fields", "words", "none"));
    }
}

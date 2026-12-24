//! Which day people mean by "Friday", "in two weeks", "the 15th" or "end of next month". The calendar says it, not a model: one that had
//! been told that today is Thursday, December 24, 2026 made "by Friday" December 29. So a model gets the day together with the question,
//! and a change that holds another day than the one that was said goes back to it (heard.rs).

use crate::ask::{MONTHS, Word, civil, date, first, nth, number, span, split};
use crate::base::days;
use crate::supply::date as date_of;
use crate::words::stem;

/// Words about time and the days they mean, both ends included. A change looks ahead, so this is the next such time.
/// `or` is what the same words can also mean: the last Friday, or the one after the next. `open` is a day of the week that nothing puts ahead.
#[derive(Debug, PartialEq)]
pub struct Day { pub said: String, pub from: i64, pub to: i64, pub or: Option<(i64, i64)>, pub open: bool }

const WEEK: [&str; 7] = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
/// After these, "may" is a month and "15th" is a day.
const BEFORE: [&str; 17] = ["around", "in", "on", "by", "until", "till", "before", "after", "since", "from", "to", "for", "of", "due", "is", "between", "starting"];

fn raw(w: &[Word], i: usize) -> &str { w.get(i).map_or("", |w| w.raw.as_str()) }
fn weekday(day: i64) -> i64 { (day + 3).rem_euclid(7) }

/// The same day some months later, or the last one of a month that is shorter.
fn later(day: i64, months: i64) -> i64 {
    let (y, m, d) = civil(day);
    (first(y, m + months) + d - 1).min(first(y, m + months + 1) - 1)
}

/// "Weeks" or "working days", counted from today.
fn ahead(n: i64, w: &[Word], today: i64) -> Option<(i64, usize)> {
    let work = usize::from(matches!(raw(w, 0), "working" | "business" | "work"));
    let day = match raw(w, work) {
        "day" | "days" if work == 1 => {
            let (mut day, mut left) = (today, n);
            while left > 0 { day += 1; left -= i64::from(weekday(day) < 5) }
            day
        }
        _ if work == 1 => return None,
        "day" | "days" => today + n,
        "week" | "weeks" => today + 7 * n,
        "month" | "months" => later(today, n),
        "year" | "years" => later(today, 12 * n),
        _ => return None,
    };
    Some((day, work + 1))
}

/// A week, a month, a quarter or a year: "next month", "week", "January 2027".
fn stretch(w: &[Word], today: i64) -> Option<(i64, i64, usize)> {
    let bare = |unit: &str, n: usize| span(&split(&format!("this {unit}")), today).map(|(s, _)| (s.from, s.to, n));
    match raw(w, 0) {
        "week" | "month" | "quarter" | "year" => bare(raw(w, 0), 1),
        "this" | "next" | "last" => span(w, today).filter(|(s, n)| *n == 2 && s.from != s.to).map(|(s, n)| (s.from, s.to, n)),
        _ => date(w, today).map(|(s, n)| { let (from, to) = s.ahead.unwrap_or((s.from, s.to)); (from, to, n) }).filter(|d| d.1 - d.0 >= 27),
    }
}

/// What the first of these words mean, and how many of them it takes. `before` is the word in front of them.
fn one(w: &[Word], before: &str, today: i64) -> Option<(i64, i64, Option<(i64, i64)>, usize)> {
    let exact = |day: i64, n: usize| Some((day, day, None, n));
    let monday = today - weekday(today);
    let named = |i: usize| WEEK.iter().position(|d| *d == raw(w, i)).map(|n| n as i64);
    // "We work on Saturdays" and "every Friday" mean no single day.
    if raw(w, 0).strip_suffix('s').is_some_and(|d| WEEK.contains(&d)) || matches!(before, "every" | "each") && !raw(w, 0).starts_with(|c: char| c.is_ascii_digit()) { return None }
    let many = |i: usize| number(&w[i.min(w.len())..]).filter(|(n, _)| n.fract() == 0.0 && (1.0..=3660.0).contains(n)).map(|(n, used)| (n as i64, used));
    match raw(w, 0) {
        "today" | "tonight" => return exact(today, 1),
        "tomorrow" => return exact(today + 1, 1),
        "yesterday" => return exact(today - 1, 1),
        "day" if raw(w, 1) == "after" && raw(w, 2) == "tomorrow" => return exact(today + 2, 3),
        // "In the week of December 7th."
        "in" if raw(w, 1) == "week" && raw(w, 2) == "of" => return None,
        "week" if raw(w, 1) == "of" => {
            let (from, to, _, n) = one(&w[2..], "of", today)?;
            return (from == to).then(|| (from - weekday(from), from - weekday(from) + 6, None, n + 2));
        }
        "in" | "within" => {
            let (n, used) = many(1).unwrap_or((1, 0)); // "In a week."
            if used > 0 || !raw(w, 1).ends_with('s') {
                if let Some((day, more)) = ahead(n, &w[(1 + used).min(w.len())..], today) { return Some((if raw(w, 0) == "within" { today } else { day }, day, None, 1 + used + more)) }
            }
            return None;
        }
        "end" | "start" | "beginning" | "middle" | "mid" => {
            let of = 1 + usize::from(raw(w, 1) == "of");
            if raw(w, of) == "day" { return exact(today, of + 1) }
            let part = |(from, to, n): (i64, i64, usize)| match raw(w, 0) {
                "end" if to - from == 6 => (to - 2, to, n),
                "end" => (to, to, n),
                "middle" | "mid" => ((from + to) / 2 - (to - from) / 6, (from + to) / 2 + (to - from) / 6, n),
                _ => (from, from, n),
            };
            let whole = stretch(&w[of.min(w.len())..], today)?;
            let mut found = part(whole);
            // The middle of the year is the next one once this one's is over, and so is the middle of January.
            if found.1 < today && whole.2 == 1 {
                found = match raw(w, of) {
                    unit @ ("week" | "month" | "quarter" | "year") => part(span(&split(&format!("next {unit}")), today).map(|(s, _)| (s.from, s.to, 1))?),
                    _ => part((later(whole.0, 12), later(whole.1 + 1, 12) - 1, 1)),
                };
            }
            return Some((found.0, found.1, None, of + found.2));
        }
        "weekend" => return Some((monday + 5, monday + 6, None, 1)),
        "this" if matches!(raw(w, 1), "morning" | "afternoon" | "evening") => return exact(today, 2),
        "this" | "next" if raw(w, 1) == "weekend" => { let at = monday + 5 + if raw(w, 0) == "next" { 7 } else { 0 }; return Some((at, at + 1, None, 2)) }
        "next" if raw(w, 1) == "week" && named(2).is_some() => return exact(monday + 7 + named(2)?, 3),
        // Some mean the coming one, others the one in the week after.
        "next" if named(1).is_some() => { let (s, n) = span(w, today)?; return Some((s.from, s.to, Some((s.from + 7, s.to + 7)), n)) }
        "this" | "next" | "last" | "coming" | "past" | "previous" => return span(w, today).map(|(s, n)| (s.from, s.to, None, n)),
        _ => {}
    }
    if let Some((n, used)) = many(0) && let Some((day, more)) = ahead(n, &w[used..], today) && raw(w, used + more) == "from" && matches!(raw(w, used + more + 1), "" | "today") {
        return exact(day, (used + more + 2).min(w.len())); // "Ten days from now."
    }
    if named(0).is_some() {
        if raw(w, 1) == "next" && raw(w, 2) == "week" { return exact(monday + 7 + named(0)?, 3) }
        if let Some((from, to, or, n)) = w.get(1).and_then(|_| one(&w[1..], "on", today)).filter(|d| d.0 == d.1 && raw(w, 1).starts_with(|c: char| c.is_ascii_digit()) || raw(w, 2).starts_with(|c: char| c.is_ascii_digit()) && d.3 > 1) { return Some((from, to, or, n + 1)) } // "Friday, January 15."
    }
    let said = BEFORE.contains(&before);
    // "On the 15th" is the next one, and "the 2nd shift" is no day.
    if let Some(d) = nth(raw(w, 0)).filter(|_| !matches!(raw(w, 0), "first" | "second" | "third")) && days(raw(w, 0)).is_none() && date(w, today).is_none() {
        let of = |n: i64| { let (y, m, _) = civil(today); (first(y, m + n + 1) - first(y, m + n) >= d).then(|| first(y, m + n) + d - 1) };
        let next = (0..3).filter_map(of).find(|day| *day >= today)?;
        return (said && matches!(raw(w, 1), "" | "and" | "for" | "from" | "to" | "until" | "till" | "through" | "at" | "please" | "if" | "with" | "because")).then_some((next, next, (-2..1).rev().filter_map(of).find(|day| *day < today).map(|day| (day, day)), 1));
    }
    let (s, n) = date(w, today)?;
    let word = raw(w, 0);
    if n == 1 && (word.len() == 4 && word.starts_with(|c: char| c.is_ascii_digit()) || !said && (matches!(word, "may" | "march" | "mar") || word.starts_with('q'))) { return None }
    let (from, to) = s.ahead.unwrap_or((s.from, s.to));
    Some((from, to, s.ahead.map(|_| (s.from, s.to)), n))
}

pub fn find(text: &str, today: i64) -> Vec<Day> {
    let w = split(text);
    let (mut out, mut at) = (Vec::new(), 0);
    while at < w.len() {
        let before = if at > 0 { raw(&w, at - 1) } else { "" };
        let Some((from, to, or, n)) = one(&w[at..], before, today) else { at += 1; continue };
        let open = n == 1 && WEEK.iter().any(|d| d.starts_with(raw(&w, at))) && !matches!(before, "by" | "until" | "till" | "before" | "due" | "starting" | "from" | "to");
        out.push(Day { said: w[at..at + n].iter().map(|w| w.raw.as_str()).collect::<Vec<_>>().join(" "), from, to, or, open });
        at += n;
    }
    out
}

/// Whether a word, or its stem, names a time: a day of the week, a month, today.
pub fn names(word: &str) -> bool { WEEK.iter().chain(&MONTHS).chain(&["today", "tomorrow", "yesterday", "tonight"]).any(|n| *n == word || stem(n) == word) }

/// 1/15, 15.1.2027 and the like: every day that they can mean, because half the world writes the month first.
pub fn numeric(text: &str, today: i64) -> Vec<i64> {
    let mut out = Vec::new();
    for piece in text.split(|c: char| c.is_whitespace() || "()?!;:,\"“”".contains(c)) {
        let Some(sign) = piece.chars().find(|c| "/.-".contains(*c)) else { continue };
        let parts: Vec<&str> = piece.split(sign).collect();
        let n: Vec<i64> = parts.iter().take(2).filter(|p| p.len() <= 2).filter_map(|p| p.parse().ok()).collect();
        let year = parts.get(2).map(|y| if y.len() == 2 { format!("20{y}") } else { y.to_string() }).filter(|y| y.len() == 4).and_then(|y| y.parse::<i64>().ok());
        // 3.20 is a price.
        if n.len() != 2 || parts.len() > 3 || year.is_none() && (sign == '-' || sign == '.' && parts.len() != 3) { continue }
        for (d, m) in [(n[0], n[1]), (n[1], n[0])] {
            let now = civil(today).0;
            out.extend(year.map_or(vec![now - 1, now, now + 1], |y| vec![y]).into_iter().filter_map(|y| days(&format!("{y:04}-{m:02}-{d:02}"))));
        }
    }
    out
}

/// The same as a sentence for a model: “friday” is 2026-12-25. Empty if no day was named, or only as a date that it can copy.
pub fn told(found: &[Day]) -> String {
    let mut out: Vec<String> = Vec::new();
    for d in found.iter().filter(|d| days(&d.said).is_none()) {
        let of = |a: i64, b: i64| if a == b { date_of(a) } else { format!("{} to {}", date_of(a), date_of(b)) };
        let last = d.or.filter(|_| d.open).map_or(String::new(), |(a, b)| format!(", and the last one was {}", of(a, b)));
        let one = format!("“{}” is {}{last}", d.said, of(d.from, d.to));
        if !out.contains(&one) { out.push(one) }
    }
    out.truncate(6);
    out.join(". ")
}

#[cfg(test)]
mod tests {
    use super::{date_of as text, *};

    #[test]
    fn the_calendar_says_which_day_is_meant() {
        let today = days("2026-12-24").unwrap(); // A Thursday.
        let of = |said: &str| find(said, today).iter().map(|d| if d.from == d.to { text(d.from) } else { format!("{} to {}", text(d.from), text(d.to)) }).collect::<Vec<_>>().join(", ");
        for (said, day) in [
            ("We need to manufacture 25 sun sensors by Friday", "2026-12-25"), ("by Thursday", "2026-12-24"), ("due on Wednesday", "2026-12-30"), ("next Friday", "2026-12-25"), ("Friday next week", "2027-01-01"), ("next week Friday", "2027-01-01"),
            ("tomorrow", "2026-12-25"), ("the day after tomorrow", "2026-12-26"), ("in ten days", "2027-01-03"), ("in two weeks", "2027-01-07"), ("in a week", "2026-12-31"), ("in 3 months", "2027-03-24"), ("in 5 working days", "2026-12-31"),
            ("two weeks from now", "2027-01-07"), ("within 30 days", "2026-12-24 to 2027-01-23"), ("on the 15th", "2027-01-15"), ("by the 31st, please", "2026-12-31"), ("by the 31st and then", "2026-12-31"),
            ("We are shut on January 2", "2027-01-02"), ("before the 20th of March", "2027-03-20"), ("on the ninth of January", "2027-01-09"), ("by the thirtieth", "2026-12-30"), ("on the second machine", ""), ("the third of our mills", ""), ("from the 24th until the 2nd of January 2027", "2026-12-24, 2027-01-02"), ("15 january", "2027-01-15"), ("Jan. 15, 2028", "2028-01-15"), ("on Friday, January 15", "2027-01-15"), ("in February", "2027-02-01 to 2027-02-28"), ("due 2027-04-10", "2027-04-10"),
            ("by the end of the month", "2026-12-31"), ("end of next month", "2027-01-31"), ("end of January", "2027-01-31"), ("by the end of the week", "2026-12-25 to 2026-12-27"), ("at the start of next year", "2027-01-01"), ("next week", "2026-12-28 to 2027-01-03"),
            ("this weekend", "2026-12-26 to 2026-12-27"), ("in the week of January 7th", "2027-01-04 to 2027-01-10"), ("this afternoon", "2026-12-24"), ("by May", "2027-05-01 to 2027-05-31"), ("last Friday", "2026-12-18"), ("from Monday to Wednesday", "2026-12-28, 2026-12-30"),
        ] { assert_eq!(of(said), day, "{said}") }
        // None of these is a day.
        for said in ["We work from 6 to 14 on Saturdays now", "every Friday at 9", "we may ship 5", "2000 screws", "sun sensors", "the 2nd shift", "on the 3rd shift", "Q2 valve", "they need 12 days", "ten days from delivery", "in 40 minutes", "at 3.20 a piece", "in stock", "in days", "I mean the end", "a second one", "march on"] { assert_eq!(of(said), "", "{said}") }
        assert_eq!(find("by Friday", today)[0].or, Some((today - 6, today - 6)));
        assert_eq!(told(&find("20 more by Friday, order 5 due 2027-01-08", today)), "“friday” is 2026-12-25");
        assert_eq!(told(&find("the oven went down on Monday and we are shut next week", today)), "“monday” is 2026-12-28, and the last one was 2026-12-21. “next week” is 2026-12-28 to 2027-01-03");
        // At the end of a month, and on every day of some years, nothing breaks, and the next Friday is a Friday.
        assert_eq!(text(later(days("2027-01-31").unwrap(), 1)), "2027-02-28");
        for day in today..today + 1500 {
            for said in ["by friday", "on the 31st", "end of next month", "in a month", "next week friday", "in 7 working days", "mid january", "in the middle of the year"] {
                let found = &find(said, day)[0];
                assert!(found.from <= found.to && found.to >= day, "{said} on {}", text(day));
                if said.ends_with("friday") { assert_eq!((found.from + 3).rem_euclid(7), 4) }
            }
        }
    }

    #[test]
    fn a_date_in_figures_is_read_both_ways() {
        let today = days("2026-12-24").unwrap();
        let of = |said: &str| numeric(said, today).into_iter().map(text).collect::<Vec<_>>();
        assert!(of("due 1/15").contains(&"2027-01-15".to_string()) && of("bis 15.1.").contains(&"2027-01-15".to_string()));
        assert_eq!(of("on 03/04/2027"), ["2027-04-03", "2027-03-04"]);
        assert!(of("3.20 for a blank, 555-0199, 24-7, version 1.2.3.4").is_empty());
    }
}

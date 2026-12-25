//! Tables that belong together, and questions that reach across them. No AI model takes part.
//!
//! A column is tied to another table when its values stand in one column there that has no value twice. Nobody has to say so. A row
//! then takes along what is known about the one thing that it names: a visit its unit, the unit its site, the site its customer. Tables
//! are only ever joined this way, from many to one. So a row never appears twice and no sum counts anything twice, which is what goes
//! wrong most in queries that are written by hand or by a model. The other way round, "customers without a contract", is asked with
//! IN and a query of its own, and that can't double a row either.

use crate::ask::{Word, number, span, split};
use crate::base::{Base, Column, Table, quote};
use crate::own;
use crate::sqlite::Cell;
use serde_json::{Value, json};

const NEAR: usize = 3; // Tables in a row that a question may reach through.

/// Column `by` of table `from` names a row of table `to`, by its column `key`.
#[derive(Clone)]
pub struct Tie { pub from: usize, pub by: usize, pub to: usize, pub key: usize, pub cast: bool, pub lost: i64 }

#[derive(Clone)]
pub struct Join { pub alias: String, pub to: String, on: (String, String), key: String, cast: bool, before: Option<String>, pub lost: i64 }

/// A table with everything that its rows lead to. `ways` says which column names the rows of which other table, by which key.
pub struct Wide { pub table: Table, ways: Vec<(String, (String, String), String, bool)>, title: String }

impl Join {
    fn sql(&self) -> String {
        let (a, b) = (format!("{}.{}", quote(&self.on.0), quote(&self.on.1)), format!("{}.{}", quote(&self.alias), quote(&self.key)));
        format!(" LEFT JOIN {} AS {} ON {}", quote(&self.to), quote(&self.alias), equal(&a, &b, self.cast))
    }
}
fn equal(a: &str, b: &str, cast: bool) -> String { if cast { format!("lower(CAST({a} AS TEXT)) = lower(CAST({b} AS TEXT))") } else { format!("{a} = {b}") } }

/// Whether the values are written out, like "Ann Reyes", so that two of them say more than "Yes" and "No".
fn spelled_out(db: &crate::db::Db, t: &Table, c: &Column) -> Result<bool, String> {
    let c = quote(&c.name);
    Ok(db.count(&format!("SELECT count(*) FROM {} WHERE {c} IS NOT NULL AND length({c}) < 7", quote(&t.name)), &[])? == 0)
}

impl Table {
    /// The table with only those joins that these columns need.
    pub fn only(&self, names: &[String], also: Option<&str>) -> Table {
        let mut need: Vec<String> = self.columns.iter().filter(|c| names.contains(&c.name)).filter_map(|c| c.tied.as_ref().map(|t| t.0.clone())).chain(also.map(String::from)).collect();
        let mut i = 0;
        while i < need.len() { if let Some(j) = self.joins.iter().find(|j| j.alias == need[i]) { need.extend(j.before.clone()) } i += 1 }
        let joins: Vec<Join> = self.joins.iter().filter(|j| need.contains(&j.alias)).cloned().collect();
        let own = |c: &&Column| c.tied.as_ref().is_none_or(|t| t.0 == self.name) || names.contains(&c.name);
        // A table that stands alone needs no name before its columns.
        let columns = self.columns.iter().filter(own).map(|c| Column { tied: if joins.is_empty() && also.is_none() { None } else { c.tied.clone() }, ..c.clone() }).collect();
        Table { name: self.name.clone(), columns, joins }
    }
    pub fn from(&self) -> String { quote(&self.name) + &self.joins.iter().map(Join::sql).collect::<String>() }
    /// Where the rows' own numbers stand.
    pub fn id(&self) -> String { if self.joins.is_empty() { "id".into() } else { format!("{}.id", quote(&self.name)) } }
    pub fn list(&self) -> String { std::iter::once(self.id()).chain(self.columns.iter().map(Column::at)).collect::<Vec<_>>().join(", ") }
}

/// What a column calls the thing that it names: "Customer ID" names a customer.
fn thing(name: &str) -> String {
    let words: Vec<&str> = name.split_whitespace().collect();
    match words.split_last() { Some((last, rest)) if !rest.is_empty() && ["id", "no", "no.", "nr", "number", "code", "name", "#"].contains(&last.to_lowercase().as_str()) => rest.join(" "), _ => name.into() }
}

/// The words of a column's name that say what it names. "Name" alone says nothing about that.
fn says(name: &str) -> Vec<String> { own::roots(&thing(name)).into_iter().filter(|s| !own::roots("name").contains(s)).collect() }

impl Base {
    /// Which columns name a row of another table. Found in the data itself, so it holds as long as the data does.
    pub fn ties(&self) -> Result<Vec<Tie>, String> {
        let usable = |c: &Column| ["text", "choice", "whole"].contains(&c.kind.as_str());
        // Columns that have a value in every row and none twice.
        let mut keys: Vec<Vec<usize>> = vec![];
        for t in &self.tables {
            let of: Vec<usize> = (0..t.columns.len()).filter(|&i| usable(&t.columns[i])).collect();
            let asked: Vec<String> = of.iter().map(|&i| { let c = quote(&t.columns[i].name); format!("count({c}), count(DISTINCT lower(CAST({c} AS TEXT)))") }).collect();
            if of.is_empty() || self.tables.len() < 2 { keys.push(vec![]); continue }
            let row = self.db.all(&format!("SELECT count(*), {} FROM {}", asked.join(", "), quote(&t.name)), &[])?.into_iter().next().unwrap_or_default();
            let n = |i: usize| match row.get(i) { Some(Cell::Int(n)) => *n, _ => 0 };
            keys.push(of.iter().enumerate().filter(|(k, _)| n(0) > 1 && n(1 + 2 * k) == n(0) && n(2 + 2 * k) == n(0)).map(|(_, &i)| i).collect());
        }
        let mut out: Vec<Tie> = vec![];
        for (from, t) in self.tables.iter().enumerate() { for (by, c) in t.columns.iter().enumerate().filter(|(_, c)| usable(c)) {
            let mine: Vec<String> = own::roots(&thing(&c.name));
            let mut best: Option<(bool, i64, Tie)> = None;
            for (to, u) in self.tables.iter().enumerate().filter(|(to, _)| *to != from) { for &key in &keys[to] {
                let k = &u.columns[key];
                let named = own::roots(&u.name).iter().chain(says(&k.name).iter()).any(|s| mine.iter().any(|m| own::same(m, s)));
                // Numbers from 1 on stand in every list. Without a name that fits, they say nothing.
                if !named && (c.kind == "whole" || k.kind == "whole") { continue }
                let (a, b, cast) = (quote(&c.name), quote(&k.name), (c.kind == "whole") != (k.kind == "whole"));
                let fold = |x: &str| format!("lower(CAST({x} AS TEXT))");
                let inside = |x: &str, y: &str| format!("sum(CASE WHEN {x} IN (SELECT {y} FROM {}) THEN 1 ELSE 0 END)", quote(&u.name));
                let folded = inside(&fold(&a), &fold(&b));
                let exact = if cast { folded.clone() } else { inside(&a, &b) };
                let there = |from: &str| self.db.all(&format!("SELECT count(DISTINCT {a}), count(*), {exact}, {folded} FROM {from}"), &[]);
                // A look at a few values first, since most columns have nothing to do with each other.
                let few = there(&format!("(SELECT DISTINCT {a} FROM {} WHERE {a} IS NOT NULL LIMIT 30) AS few", quote(&t.name)))?;
                let n = |row: &Vec<Vec<Cell>>, i: usize| match row.first().and_then(|r| r.get(i)) { Some(Cell::Int(n)) => *n, Some(Cell::Real(n)) => *n as i64, _ => 0 };
                if n(&few, 1) == 0 || n(&few, 3) * 10 < n(&few, 1) * if named { 7 } else { 10 } { continue }
                let all = there(&format!("(SELECT {a} FROM {} WHERE {a} IS NOT NULL) AS every", quote(&t.name)))?;
                let (kinds, rows, exact, folded) = (n(&all, 0), n(&all, 1), n(&all, 2), n(&all, 3));
                if folded * 10 < rows * 9 || !named && (folded < rows || kinds < if c.kind == "text" && spelled_out(&self.db, t, c)? { 2 } else { 3 }) { continue }
                let tie = Tie { from, by, to, key, cast: cast || folded > exact, lost: rows - folded };
                if best.as_ref().is_none_or(|b| (named, folded) > (b.0, b.1)) { best = Some((named, folded, tie)) }
            } }
            if let Some((_, _, tie)) = best { out.push(tie) }
        } }
        // Two lists of the same things point at each other. The smaller one is a part of the larger.
        let both: Vec<(usize, usize)> = out.iter().map(|t| (t.from, t.to)).collect();
        let keyed = |t: &Tie| keys[t.from].contains(&t.by);
        let count: Vec<i64> = self.tables.iter().map(|t| self.db.count(&format!("SELECT count(*) FROM {}", quote(&t.name)), &[]).unwrap_or(0)).collect();
        out.retain(|t| !(keyed(t) && both.contains(&(t.to, t.from)) && (count[t.from], t.from) > (count[t.to], t.to)));
        Ok(out)
    }

    /// The same for a person to look at.
    pub fn led(&self) -> Result<Value, String> {
        Ok(json!({"ties": self.ties()?.iter().map(|t| json!([self.tables[t.from].name, self.tables[t.from].columns[t.by].name, self.tables[t.to].name, self.tables[t.to].columns[t.key].name, t.lost])).collect::<Vec<_>>()}))
    }

    /// Everything that a row of this table leads to.
    pub fn wide(&self, at: usize, ties: &[Tie]) -> Wide {
        let t = &self.tables[at];
        let mut table = Table { name: t.name.clone(), columns: t.columns.iter().map(|c| Column { tied: Some((t.name.clone(), c.name.clone())), ..c.clone() }).collect(), joins: vec![] };
        let (mut ways, mut next, mut seen) = (vec![], vec![(at, t.name.clone(), 0)], vec![at]);
        let mut i = 0;
        while i < next.len() {
            let (from, alias, far) = next[i].clone();
            i += 1;
            for tie in ties.iter().filter(|x| x.from == from) {
                let (by, to) = (&self.tables[from].columns[tie.by].name, &self.tables[tie.to]);
                ways.push((to.name.clone(), (alias.clone(), by.clone()), to.columns[tie.key].name.clone(), tie.cast));
                if far >= NEAR || seen.contains(&tie.to) && far > 0 { continue }
                seen.push(tie.to);
                // Where a number stands for a customer, a person still means the customer by the name.
                let key = &to.columns[tie.key].name;
                let numbered = to.columns[tie.key].kind == "whole" || thing(key) != *key && !key.to_lowercase().ends_with("name");
                let title = own::roots(&to.name);
                let named = to.columns.iter().position(|c| numbered && c.kind == "text" && c.name != *key && (c.name.eq_ignore_ascii_case("name") || !says(&c.name).is_empty() && says(&c.name).iter().all(|s| title.iter().any(|t| own::same(t, s)))));
                let mut name = named.map(|k| thing(&to.columns[k].name)).filter(|n| !n.eq_ignore_ascii_case("name")).unwrap_or_else(|| thing(by));
                if table.joins.iter().any(|j| j.alias == name) { name = format!("{} {name}", thing(&alias)) }
                while self.tables.iter().any(|t| t.name.eq_ignore_ascii_case(&name)) || table.joins.iter().any(|j| j.alias == name) { name += " 2" }
                table.joins.push(Join { alias: name.clone(), to: to.name.clone(), on: (alias.clone(), by.clone()), key: to.columns[tie.key].name.clone(), cast: tie.cast, before: (far > 0).then(|| alias.clone()), lost: tie.lost });
                for (k, c) in to.columns.iter().enumerate().filter(|(k, _)| *k != tie.key) {
                    if named == Some(k) {
                        ways.push((to.name.clone(), (name.clone(), c.name.clone()), c.name.clone(), false));
                        if !table.columns.iter().any(|x| x.name == name) { table.columns.push(Column { name: name.clone(), tied: Some((name.clone(), c.name.clone())), ..c.clone() }); continue }
                    }
                    // A column that leads on is called what it is, "Customer". Any other says whose it is, "Customer City".
                    let leads = ties.iter().any(|x| x.from == tie.to && x.by == k);
                    let mut label = if leads || own::roots(&c.name).iter().any(|s| own::roots(&name).contains(s)) { c.name.clone() } else { format!("{} {}", name.trim_end_matches(" 2"), c.name) };
                    if table.columns.iter().any(|x| x.name == label) { label = format!("{} {}", name, c.name) }
                    if table.columns.iter().any(|x| x.name == label) { continue }
                    table.columns.push(Column { name: label, tied: Some((name.clone(), c.name.clone())), ..c.clone() });
                }
                next.push((tie.to, name, far + 1));
            }
        }
        Wide { title: format!("{} {}", t.name, deeds(&t.name)), table, ways }
    }

    /// Two tables whose rows name the same thing: a driver's truck and the truck of a shop ticket. The column of each, and whether one is text.
    pub fn meets(&self, other: &str, t: &str, ties: &[Tie]) -> Option<(String, String, bool)> {
        let of = |name: &str| ties.iter().filter(|x| self.tables[x.from].name == name).collect::<Vec<_>>();
        let both: Vec<(String, String, bool)> = of(other).iter().flat_map(|a| of(t).into_iter().filter(|b| b.to == a.to && b.key == a.key).map(|b| (self.tables[a.from].columns[a.by].name.clone(), self.tables[b.from].columns[b.by].name.clone(), a.cast || b.cast)).collect::<Vec<_>>()).collect();
        // Where they share two things, nobody can say which one was meant.
        if let [one] = &both[..] { Some(one.clone()) } else { None }
    }

    /// "Has a contract", "has no visit since October", "has more than 2 sites": a condition on the rows that name this one.
    pub fn beside(&self, t: &Table, cond: &Value) -> Result<(String, Vec<Cell>), String> {
        let ties = self.ties()?;
        let at = self.tables.iter().position(|x| cond["table"] == json!(x.name)).ok_or("That table isn't there any more.")?;
        let w = self.wide(at, &ties);
        let way = w.ways.iter().find(|x| x.0 == t.name).cloned().or_else(|| self.meets(&self.tables[at].name, &t.name, &ties).map(|(a, b, cast)| (t.name.clone(), (self.tables[at].name.clone(), a), b, cast)));
        let (_, by, key, cast) = &way.ok_or("Those tables don't belong together any more.")?;
        let names = about(&cond["where"]);
        let table = w.table.only(&names, Some(&by.0));
        let (filter, mut values) = self.filter(&table, &json!({"where": cond["where"]}))?;
        // The rows are gone through once and make a list of names, so that 100,000 of them take no longer than the question itself.
        let one = |a: &str, b: &str| { let c = format!("{}.{}", quote(a), quote(b)); if *cast { format!("lower(CAST({c} AS TEXT))") } else { c } };
        let (named, own) = (one(&by.0, &by.1), one(&t.name, key));
        let rows = format!("SELECT {named} FROM {} WHERE {named} IS NOT NULL{}", table.from(), filter.replacen(" WHERE ", " AND ", 1));
        let n = cond["value"].as_i64().unwrap_or(0);
        let (within, more) = match cond["is"].as_str().unwrap_or("") {
            "any" => (true, ""), "none" => (false, ""),
            "over" if n < 0 => return Ok(("1 = 1".into(), vec![])), "least" if n < 1 => return Ok(("1 = 1".into(), vec![])),
            "under" if n < 1 => return Ok(("1 = 0".into(), vec![])), "most" if n < 0 => return Ok(("1 = 0".into(), vec![])),
            "equals" if n < 1 => (false, ""),
            // Whoever isn't on the list has none, which is fewer, too.
            "over" => (true, ">"), "least" => (true, ">="), "equals" => (true, "="), "under" => (false, ">="), "most" => (false, ">"),
            _ => return Err("That can't be asked of the rows of another table.".into()),
        };
        let list = if more.is_empty() { rows } else { values.push(Cell::Int(n)); format!("{rows} GROUP BY {named} HAVING count(*) {more} ?") };
        Ok((if within { format!("{own} IN ({list})") } else { format!("({own} IS NULL OR {own} NOT IN ({list}))") }, values))
    }

    /// Which columns lead from table to table in an answer: [table, column, table, column].
    pub fn path(&self, t: &Table, conds: &Value) -> Result<Vec<[String; 4]>, String> {
        let steps = |t: &Table| -> Vec<[String; 4]> { t.joins.iter().map(|j| [t.joins.iter().find(|x| x.alias == j.on.0).map_or(t.name.clone(), |x| x.to.clone()), j.on.1.clone(), j.to.clone(), j.key.clone()]).collect() };
        let mut out = steps(t);
        for cond in conds.as_array().into_iter().flatten().filter(|c| c["table"].is_string()) {
            let Some(at) = self.tables.iter().position(|x| cond["table"] == json!(x.name)) else { continue };
            let w = self.wide(at, &self.ties()?);
            let way = w.ways.iter().find(|x| x.0 == t.name).cloned().or_else(|| self.meets(&self.tables[at].name, &t.name, &self.ties().ok()?).map(|(a, b, cast)| (t.name.clone(), (self.tables[at].name.clone(), a), b, cast)));
            let Some((_, by, key, _)) = &way else { continue };
            let table = w.table.only(&about(&cond["where"]), Some(&by.0));
            out.extend(steps(&table));
            out.push([table.joins.iter().find(|j| j.alias == by.0).map_or(table.name.clone(), |j| j.to.clone()), by.1.clone(), t.name.clone(), key.clone()]);
        }
        out.sort();
        out.dedup();
        Ok(out)
    }

    /// The table that these conditions are about, with what they reach.
    pub fn meant(&self, given: &Value) -> Result<Table, String> {
        let t = self.table(given)?;
        let mut names = about(&given["where"]);
        names.extend([&given["sort"], &given["by"]].into_iter().filter_map(|c| c.as_str().map(String::from)));
        names.extend(given["shown"].as_array().into_iter().flatten().filter_map(Value::as_str).map(String::from));
        if names.iter().all(|n| t.columns.iter().any(|c| c.name == *n)) { return Ok(t.clone()) }
        let at = self.tables.iter().position(|x| x.name == t.name).unwrap_or(0);
        Ok(self.wide(at, &self.ties()?).table.only(&names, None))
    }
}

/// What people do with the rows of a table that has such a name: products are sold, and that is a row in Sales.
fn deeds(title: &str) -> String {
    const SAID: [&str; 8] = ["sale sell sold buy bought", "order buy bought sell sold", "purchase buy bought", "invoice bill charge", "payment pay paid", "visit visited", "return returned", "staff employee people person"];
    let mine = own::roots(title);
    SAID.iter().filter(|line| own::roots(line).first().is_some_and(|s| mine.iter().any(|m| own::same(m, s)))).copied().collect::<Vec<_>>().join(" ")
}

/// Words that only tie one thing to another and say nothing about either.
pub const LINKS: &str = "with have get do does did done make made place placed work worked look after run own use hold keep offer sell sold deliver supply bring brought belong take took come came go went serve served provide whose who which that where ever be person thing";
const NOT: [&str; 7] = ["no", "not", "never", "without", "none", "nothing", "nobody"];

/// "Fewer visits in November than in October": the question without the two times, and the times.
pub fn versus(question: &str, today: i64) -> Option<(String, Value)> {
    let w = split(question);
    // "October vs November": the same figure for both.
    if let Some(at) = w.iter().position(|x| ["vs", "versus", "compared"].contains(&x.raw.as_str())) {
        let next = at + 1 + usize::from(w.get(at + 1).is_some_and(|x| ["to", "with"].contains(&x.raw.as_str())));
        let a = (0..at).find_map(|i| span(&w[i..], today).filter(|(_, long)| i + long == at).map(|(s, _)| (i, s)));
        let b = span(w.get(next..).unwrap_or(&[]), today);
        if let (Some((i, a)), Some((b, long))) = (a, b) {
            let from = i - usize::from(i > 0 && ["in", "for", "during"].contains(&w[i - 1].raw.as_str()));
            let day = |s: &crate::ask::Span| json!([crate::supply::date(s.from), crate::supply::date(s.to)]);
            let both = ["show", "me", "both", "month", "months", "week", "weeks", "year", "years", "quarter", "quarters", "please", "each"];
            let rest: Vec<&str> = w[..from].iter().chain(w[next + long..].iter().skip_while(|x| both.contains(&x.raw.as_str()))).map(|x| x.raw.as_str()).collect();
            let said = |r: &[Word]| r.iter().map(|x| x.raw.as_str()).filter(|x| !["in", "during", "the"].contains(x)).collect::<Vec<_>>().join(" ");
            return Some((format!("how much {}", rest.join(" ")), json!({"first": day(&a), "then": day(&b), "more": null, "said": [said(&w[i..at]), said(&w[next..next + long])]})));
        }
    }
    let than = w.iter().position(|x| x.raw == "than")?;
    let at = (0..than).rev().find(|&i| ["fewer", "less", "more", "lower", "higher", "worse", "better"].contains(&w[i].raw.as_str()))?;
    let time = |from: usize, to: usize| (from..to).find_map(|i| span(&w[i..], today).filter(|(_, long)| i + long <= to).map(|(s, long)| (i, i + long, s)));
    let (a, b) = (time(at + 1, than)?, time(than + 1, w.len())?);
    let day = |s: &crate::ask::Span| json!([crate::supply::date(s.from), crate::supply::date(s.to)]);
    let kept: Vec<&str> = (0..than).filter(|i| !(a.0..a.1).contains(i)).map(|i| if i == at { "most" } else { w[i].raw.as_str() }).chain(w[b.1..].iter().map(|x| x.raw.as_str())).collect();
    let up = ["more", "higher", "better"].contains(&w[at].raw.as_str());
    let said = |from: usize, to: usize| w[from..to].iter().map(|x| x.raw.as_str()).filter(|x| !["in", "during", "the"].contains(x)).collect::<Vec<_>>().join(" ");
    Some((kept.join(" "), json!({"first": day(&a.2), "then": day(&b.2), "more": up, "said": [said(a.0, a.1), said(b.0, b.1)]})))
}

/// What the question wants to have: "which customers", "how many visits", "list the contracts". The word itself, and the table of that name.
pub fn subject(w: &[Word], base: &Base) -> Option<(usize, Option<usize>)> {
    const ASKS: &str = "which what how many much list show give find me us all the number of count total be is are our was were newest latest oldest biggest largest smallest highest lowest cheapest every each average different distinct top";
    const ENDS: &str = "with without have has had of in at for from by that who whose do does did on per not";
    let from = w.iter().position(|x| !ASKS.split(' ').any(|a| a == x.raw) && x.raw.parse::<f64>().is_err())?;
    // "Unpaid visits", "garden products": the thing itself stands a little later, before anything is said about it.
    let table = (from..w.len().min(from + 3)).take_while(|&i| i == from || !ENDS.split(' ').any(|e| e == w[i].raw))
        .find_map(|i| base.tables.iter().position(|t| own::roots(&t.name).last().is_some_and(|s| own::same(s, own::root(&w[i].stem)))));
    Some((from, table))
}

pub struct Read { pub table: Table, pub said: Value }
/// How many columns were named by a part of their name only, and how many tables are on the way. The less the better.
type Score = (usize, usize);

struct Asker<'a> { base: &'a Base, wides: Vec<Wide>, cols: Vec<Vec<own::Col>>, today: i64 }

impl Asker<'_> {
    fn title(&self, at: usize, w: &[Word]) -> bool { let title = own::roots(&self.wides[at].title); w.iter().any(|x| title.iter().any(|s| own::same(s, own::root(&x.stem)))) }
    /// Whether this column is what the rows are called themselves, or names what they lead to.
    fn names(&self, at: usize, column: &str) -> bool {
        let (wide, title) = (&self.wides[at], own::roots(&self.base.tables[at].name));
        wide.table.columns.iter().find(|c| c.name == column).and_then(|c| c.tied.as_ref()).is_some_and(|t| wide.ways.iter().any(|x| x.1 == *t) || t.0 == self.base.tables[at].name && says(&t.1).iter().all(|s| title.iter().any(|x| own::same(x, s))))
    }
    /// What these words ask of the rows of one table, if every one of them means something there.
    fn read(&self, at: usize, w: &[Word], of: &[Word]) -> Option<(Value, Score)> {
        let mut said = own::read(&words(w), &self.wides[at].title, &self.cols[at], self.today);
        let table = self.wides[at].table.only(&named(&said), None);
        for left in said["unknown"].as_array()?.iter().filter_map(Value::as_str) {
            let one = split(left);
            if !one.iter().all(|x| LINKS.split(' ').any(|l| l == x.raw || l == x.stem)) { return None }
            // "Have sold nothing" is about sales, wherever else the other words fit.
            if !self.title(at, &one) && (0..self.wides.len()).any(|o| o != at && self.title(o, &one) && !table.joins.iter().any(|j| j.to == self.base.tables[o].name)) { return None }
        }
        if !said["rows"].is_null() { return None }
        // What belongs to the one thing that many rows name would be added up once for each of them.
        if ["sum", "average"].contains(&said["what"].as_str().unwrap_or("")) && table.columns.iter().any(|c| said["amount"] == json!(c.name) && c.tied.as_ref().is_some_and(|t| t.0 != table.name)) { return None }
        said["unknown"] = json!([]);
        let uses = |name: &str| ["by", "amount", "sort", "distinct"].iter().any(|k| said[*k] == json!(name)) || said["also"].as_array().is_some_and(|a| a.contains(&json!(name))) || said["where"].as_array().into_iter().flatten().any(|c| c["column"] == json!(name) || c["other"] == json!(name));
        // What is named has to count for something, unless it is only shown.
        if said["what"] != json!("rows") && !said["seen"].as_array()?.iter().filter_map(Value::as_str).all(|name| uses(name) || self.names(at, name)) { return None }
        // "Hours" is the column Hours before it is the Hourly rate.
        let loose = named(&said).iter().filter(|name| uses(name)).filter(|name| {
            let Some(c) = self.wides[at].table.columns.iter().find(|c| c.name == **name) else { return false };
            let by_value = said["where"].as_array().into_iter().flatten().any(|x| x["column"] == json!(c.name) && ["equals", "not", "has"].contains(&x["is"].as_str().unwrap_or("")) || x["blank"] == json!(true) && [&x["column"], &x["other"]].contains(&&json!(c.name)));
            !by_value && ![&c.name, &c.tied.as_ref().map_or(c.name.clone(), |t| t.1.clone())].into_iter().any(|name| { let name = own::roots(name); of.windows(name.len().max(1)).any(|p| p.iter().zip(&name).all(|(x, s)| own::same(own::root(&x.stem), s))) })
        }).count();
        Some((said, (loose, table.joins.len())))
    }
    /// The same, or the first part of it about these rows and the rest about the rows of another table that name them.
    fn rows(&self, at: usize, w: &[Word], deep: usize) -> Option<(Value, Score)> {
        let mut best = self.read(at, w, w);
        if deep == 0 { return best }
        for k in 1..w.len() {
            let raw = w[k].raw.as_str();
            if !(NOT.contains(&raw) || LINKS.split(' ').any(|l| l == raw || l == w[k].stem) || ["be", "have", "do"].contains(&w[k].stem.as_str())) { continue }
            let mut first = k;
            while first > 1 && ["and", "but", "that", "which", "who", "also"].contains(&w[first - 1].raw.as_str()) { first -= 1 }
            let others: Vec<usize> = (0..self.wides.len()).filter(|&o| o != at && self.wides[o].ways.iter().any(|x| x.0 == self.base.tables[at].name)).collect();
            let parts: Vec<(usize, Value, Value, Score)> = others.iter().filter_map(|&o| self.part(at, o, &w[k..]).map(|(cond, said, score)| (o, cond, said, score))).collect();
            if parts.is_empty() { continue }
            let Some((left, before)) = self.rows(at, &w[..first], deep - 1) else { continue };
            if !left["by"].is_null() || !left["sort"].is_null() || !["rows", "count"].contains(&left["what"].as_str().unwrap_or("")) || !left["distinct"].is_null() { continue }
            for (_, cond, told, score) in parts {
                let score = (before.0 + score.0, before.1 + score.1);
                if best.as_ref().is_some_and(|b| b.1 <= score) { continue }
                let mut said = left.clone();
                push(&mut said, "where", cond);
                push(&mut said, "said", told);
                best = Some((said, score));
            }
        }
        best
    }
    /// "Have a contract", "had no visit since October", "more than 2 sites", as a condition on the rows that are named there.
    fn part(&self, at: usize, other: usize, w: &[Word]) -> Option<(Value, Value, Score)> {
        let (table, mut part) = (&self.base.tables[other].name, w.to_vec());
        let called = self.title(other, &part);
        let much = many(&mut part, |x| ["times", "time"].contains(&x.raw.as_str()) || own::roots(table).iter().any(|s| own::same(s, own::root(&x.stem))));
        let nots = part.iter().filter(|x| NOT.contains(&x.raw.as_str())).count();
        // "A filing that hasn't been completed" is there. "No filing" isn't.
        let small = |x: &Word| LINKS.split(' ').any(|l| l == x.raw || l == x.stem) || ["be", "have", "do", "a", "any", "yet"].contains(&x.stem.as_str());
        let inside = nots == 1 && part.iter().take_while(|x| !NOT.contains(&x.raw.as_str())).any(|x| !small(x));
        // "Paid all their visits" is about the ones that don't exist, and "not more than 2" can be read in two ways.
        if nots > 1 || nots == 1 && much.is_some() || part.iter().any(|x| ["all", "every", "each", "only", "always", "both"].contains(&x.raw.as_str())) { return None }
        if !inside { part.retain(|x| !NOT.contains(&x.raw.as_str())) }
        let (clause, (loose, far)) = self.read(other, &part, &part)?;
        let conds = clause["where"].as_array()?.clone();
        // What is said of the rows themselves, or of others that name them outright, isn't reached by way of a third table.
        let wide = &self.wides[other].table;
        let home = |name: &str| wide.columns.iter().find(|c| c.name == name).and_then(|c| c.tied.as_ref()).and_then(|t| wide.joins.iter().find(|j| j.alias == t.0)).map(|j| j.to.clone());
        let near = |to: &str| to == self.base.tables[at].name || self.wides.iter().any(|w| w.table.name == to && w.ways.iter().any(|x| x.0 == self.base.tables[at].name && x.1.0 == to));
        if about(&clause["where"]).iter().filter_map(|name| home(name)).any(|to| near(&to)) { return None }
        let used = |name: &str| conds.iter().any(|c| c["column"] == json!(name) || c["other"] == json!(name)) || self.names(other, name);
        if !clause["seen"].as_array()?.iter().filter_map(Value::as_str).all(used) || !clause["by"].is_null() || !clause["sort"].is_null() || !["rows", "count"].contains(&clause["what"].as_str()?) { return None }
        // Something has to say that it is about this table: its name, or a value or column of it. A day alone fits every list.
        if !called && !conds.iter().any(|c| c["is"] != json!("between") || c["column"].as_str().is_some_and(|name| own::full(name).iter().any(|s| s != "date" && s != "day" && part.iter().any(|x| own::same(s, own::root(&x.stem)))))) { return None }
        let (is, value) = much.unwrap_or((if nots == 1 && !inside { "none" } else { "any" }.into(), 0));
        let whose: Vec<String> = clause["said"].as_array()?.iter().filter_map(Value::as_str).map(String::from).collect();
        let told = spelled(table, &is, value, &whose);
        let way = self.wides[other].ways.iter().position(|x| x.0 == self.base.tables[at].name)?;
        Some((json!({"table": table, "is": is, "value": value, "where": conds}), json!(told), (loose, 1 + far + way + 2 * usize::from(!called))))
    }
}

impl Base {
    /// How a question can be understood across tables that belong together. The best way, if no word is left over.
    pub fn across(&self, question: &str, today: i64, one: Option<&str>, ties: &[Tie], cols: &mut dyn FnMut(&Table) -> Result<Vec<own::Col>, String>) -> Result<Option<Read>, String> {
        if ties.is_empty() { return Ok(None) }
        let wides: Vec<Wide> = (0..self.tables.len()).map(|i| self.wide(i, ties)).collect();
        let cols = wides.iter().map(|x| cols(&x.table)).collect::<Result<Vec<_>, _>>()?;
        // "Per driver" means the column "Assigned to", if that is what names a driver. Its name goes before its number.
        let mut cols = cols;
        for (wide, cols) in wides.iter().zip(&mut cols) { for (n, way) in wide.ways.iter().enumerate() {
            if wide.ways[n + 1..].iter().any(|x| x.0 == way.0 && x.1.0 != way.1.0 && wide.table.joins.iter().any(|j| j.alias == x.1.0 && j.on == way.1)) { continue }
            if let Some(i) = wide.table.columns.iter().position(|c| c.tied.as_ref() == Some(&way.1)) { cols[i].also = says(&way.0) }
        } }
        let w = split(question);
        let Some((from, wants)) = subject(&w, self) else { return Ok(None) };
        // "Spent in shop bills" is about the Shop Tickets, and not about trucks that are In Shop.
        for (at, cols) in cols.iter_mut().enumerate() { if wants != Some(at) { for c in cols { c.values.retain(|v| {
            let v = own::roots(v);
            !(v.len() > 1 && ["in", "on", "at"].contains(&v[0].as_str()) && self.tables.iter().any(|t| { let title = own::roots(&t.name); v[1..].iter().all(|s| title.iter().any(|x| own::same(x, s))) }))
        }) } } }
        let ask = Asker { base: self, wides, cols, today };
        let mut best: Option<(bool, Score, usize, Value)> = None;
        for (at, t) in self.tables.iter().enumerate() {
            if one.is_some_and(|name| t.name != name) { continue }
            let mut mine = one.is_some() || wants == Some(at);
            if wants.is_none() {
                // "How many cashiers": a value of the table itself says what is meant as well as its name does.
                let own_value = ask.cols[at].iter().filter(|c| c.core.is_none()).any(|c| c.values.iter().any(|v| { let v = own::roots(v); !v.is_empty() && from + v.len() <= w.len() && v.iter().enumerate().all(|(i, s)| own::same(own::root(&w[from + i].stem), s)) }));
                mine |= ask.title(at, &w) || own_value;
            }
            let Some((said, score)) = (if mine { ask.rows(at, &w, 2) } else { ask.read(at, &w, &w) }) else { continue };
            if !mine {
                // The rows are of another kind than what was asked for, unless they are put together for each of those.
                let wide = &ask.wides[at];
                let is_own = |name: &Value| wide.table.columns.iter().any(|c| *name == json!(c.name) && c.tied.as_ref().is_some_and(|x| x.0 == t.name));
                let fits = match wants {
                    Some(s) => wide.table.columns.iter().find(|c| said["by"] == json!(c.name)).and_then(|c| c.tied.as_ref()).is_some_and(|b| wide.ways.iter().any(|x| x.0 == self.tables[s].name && x.1 == *b)),
                    None => is_own(&said["amount"]) || said["where"].as_array().into_iter().flatten().any(|c| is_own(&c["column"])),
                };
                if !fits { continue }
            }
            let new = (!mine, score, at, said);
            if best.as_ref().is_none_or(|b| (new.0, new.1) < (b.0, b.1)) { best = Some(new) }
        }
        Ok(best.map(|(_, _, at, said)| Read { table: ask.wides[at].table.clone(), said }))
    }
}

/// "Has no row in Visits where Day is after …"
pub fn spelled(table: &str, is: &str, value: i64, whose: &[String]) -> String {
    let what = match is { "none" => format!("no row in {table}"), "any" => format!("a row in {table}"), is => format!("{} {value} row{} in {table}", match is { "over" => "more than", "under" => "fewer than", "least" => "at least", "most" => "at most", _ => "exactly" }, if value == 1 { "" } else { "s" }) };
    format!("has {what}{}", if whose.is_empty() { String::new() } else { format!(" where {}", whose.join(" and ")) })
}

/// The columns that conditions are about.
fn about(conds: &Value) -> Vec<String> { conds.as_array().into_iter().flatten().flat_map(|c| [&c["column"], &c["other"]]).filter_map(|c| c.as_str().map(String::from)).collect() }

/// The columns that an understood question needs.
pub fn named(said: &Value) -> Vec<String> {
    let mut out = about(&said["where"]);
    for key in ["a", "b"] { out.extend(said["amount"][key].as_str().map(String::from)) }
    for key in ["day"] { if said["versus"].is_object() || said["read"] == json!(true) { out.extend(said[key].as_str().map(String::from)) } }
    for key in ["by", "amount", "money", "sort", "distinct"] { out.extend(said[key].as_str().map(String::from)) }
    out.extend(said["also"].as_array().into_iter().flatten().filter_map(Value::as_str).map(String::from));
    out
}
pub fn push(said: &mut Value, key: &str, one: Value) { if let Some(a) = said[key].as_array_mut() { a.push(one) } }
fn words(w: &[Word]) -> String { w.iter().map(|x| x.raw.as_str()).collect::<Vec<_>>().join(" ") }

/// "More than 2 sites", "at least one contract": how many rows, taken out of the words, if the thing itself follows.
fn many(part: &mut Vec<Word>, is: impl Fn(&Word) -> bool) -> Option<(String, i64)> {
    for i in 0..part.len() {
        let (way, long) = match (part[i].raw.as_str(), part.get(i + 1).map_or("", |x| x.raw.as_str())) {
            ("more", "than") => ("over", 2), ("over", _) => ("over", 1), ("fewer" | "less", "than") => ("under", 2), ("at", "least") => ("least", 2), ("least", _) => ("least", 1), ("at", "most") => ("most", 2),
            ("exactly" | "only", _) => ("equals", 1), _ => continue,
        };
        let Some((n, m)) = number(&part[i + long..]) else { continue };
        if n.fract() != 0.0 || !part.get(i + long + m).is_some_and(&is) && !part.get(i + long + m + 1).is_some_and(&is) { continue }
        part.drain(i..i + long + m);
        return Some((way.into(), n as i64));
    }
    None
}

/// The query as a person reads it and could run it: with the values in their places.
pub fn spoken(sql: &str, values: &[Cell]) -> String {
    let (mut out, mut next, mut inside) = (String::new(), values.iter(), false);
    for c in sql.chars() {
        if c == '"' { inside = !inside }
        match (c, inside) {
            ('?', false) => out += &match next.next() { Some(Cell::Text(s)) => format!("'{}'", s.replace('\'', "''")), Some(Cell::Int(n)) => n.to_string(), Some(Cell::Real(n)) => n.to_string(), _ => "NULL".into() },
            _ => out.push(c),
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn made(name: &str, tables: &[(&str, &str, &str)]) -> (std::path::PathBuf, Base) {
        let file = std::env::temp_dir().join(format!("rattleos-tied-{name}-{}.sqlite", std::process::id()));
        let _ = std::fs::remove_file(&file);
        let shape: Vec<Value> = tables.iter().map(|(table, columns, _)| json!({"name": table, "columns": columns.split(',').map(|c| { let (n, k) = c.split_once(':').unwrap(); json!({"name": n, "kind": k}) }).collect::<Vec<_>>()})).collect();
        let mut base = Base::create(&file, &json!({"name": name, "at": "2026-12-24T09:00:00Z", "tables": shape})).unwrap();
        for (table, columns, rows) in tables {
            let head = columns.split(',').map(|c| c.split(':').next().unwrap()).collect::<Vec<_>>().join(",");
            base.change(&json!({"do": "import", "table": table, "csv": format!("{head}\n{rows}\n"), "who": "person", "day": "2026-12-24", "at": "2026-12-24T09:00:00Z"})).unwrap();
        }
        (file, base)
    }
    fn ties(base: &Base) -> Vec<String> {
        base.ties().unwrap().iter().map(|t| format!("{}.{} {}.{} {}", base.tables[t.from].name, base.tables[t.from].columns[t.by].name, base.tables[t.to].name, base.tables[t.to].columns[t.key].name, t.lost)).collect()
    }

    #[test]
    fn a_column_leads_to_the_table_whose_rows_it_names() {
        let (file, base) = made("names", &[("Trucks", "Truck #:text,Make:text", "101,Volvo\n102,Mack\n103,Volvo"), ("Loads", "Load #:whole,Truck:whole,Pieces:whole", "1,101,3\n2,103,2\n3,101,1\n4,102,3")]);
        // Written as a number here and as text there. "Pieces" holds 1 to 3, which are also numbers of loads, and leads nowhere.
        assert_eq!(ties(&base), ["Loads.Truck Trucks.Truck # 0"]);
        assert!(base.ties().unwrap()[0].cast);
        let _ = std::fs::remove_file(file);
    }

    #[test]
    fn a_few_names_that_fit_nothing_are_counted_and_many_break_the_link() {
        let sites = ("Sites", "Site:text,Town:text", "North Yard,Dover\nMill House,Leeds\nOld Pier,Hull");
        let visits = |odd: usize| (0..20).map(|i| format!("{},{}", if i < odd { "Somewhere" } else { ["north yard", "Mill House", "Old Pier"][i % 3] }, i + 40)).collect::<Vec<_>>().join("\n");
        for (odd, found) in [(1, vec!["Visits.Site Sites.Site 1"]), (9, vec![])] {
            let rows = visits(odd);
            let (file, base) = made(&format!("lost{odd}"), &[sites, ("Visits", "Site:text,Minutes:whole", &rows)]);
            assert_eq!(ties(&base), found);
            let _ = std::fs::remove_file(file);
        }
    }

    #[test]
    fn a_name_that_stands_twice_leads_nowhere() {
        // Two people called Kim. A row with "Kim" could mean either, and would count twice.
        let (file, base) = made("twice", &[("Staff", "Name:text,Team:text", "Kim,Day\nKim,Night\nLee,Day"), ("Shifts", "Name:text,Hours:number", "Kim,8\nLee,6\nKim,4")]);
        assert!(ties(&base).is_empty());
        let _ = std::fs::remove_file(file);
    }

    #[test]
    fn a_row_takes_along_what_it_leads_to_and_stands_only_once() {
        let (file, base) = made("wide", &[("Customers", "Customer:text,City:text", "Ardent,Dover\nBrill,Leeds"), ("Sites", "Site:text,Customer:text", "S1,Ardent\nS2,Ardent\nS3,Brill"), ("Visits", "Site:text,Hours:number", "S1,2\nS1,3\nS3,4\nS2,1")]);
        let ties = base.ties().unwrap();
        let at = base.tables.iter().position(|t| t.name == "Visits").unwrap();
        let wide = base.wide(at, &ties);
        let city = wide.table.columns.iter().find(|c| c.tied.as_ref().is_some_and(|t| t.1 == "City")).unwrap();
        let rows = base.db.all(&format!("SELECT {}, sum({}.\"Hours\") FROM {} GROUP BY 1 ORDER BY 1", city.at(), quote("Visits"), wide.table.from()), &[]).unwrap();
        assert_eq!(rows.iter().map(|r| match &r[..] { [Cell::Text(t), Cell::Real(n)] => format!("{t} {n}"), r => format!("{r:?}") }).collect::<Vec<_>>(), ["Dover 6", "Leeds 4"]);
        let _ = std::fs::remove_file(file);
    }
}

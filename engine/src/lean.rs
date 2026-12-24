//! A list of records, written for a model: the names of its fields once at the top, then one line for each record. Nothing is left out
//! but the repeated names. A model reads less than half as much for it, and finds the same answers in it (docs/LAUNCHER.md says how that
//! was measured). A text that isn't such a list stays as it is, and so does one that wouldn't get shorter.

use serde_json::Value;

const MARK: &str = "Each line is one record: ";
const EMPTY: &str = "Empty in all of them: ";
const LONG: usize = 240; // Characters. A longer text is no cell of a table.

/// A field, and the fields of the records inside it: `lines [product, quantity]`.
struct Field { name: String, inside: Vec<Field> }

pub fn lean(text: &str) -> String {
    let Ok(value) = serde_json::from_str::<Value>(text) else { return text.into() };
    match written(&value) { Some(said) if said.len() < text.len() => said, _ => text.into() }
}

fn written(value: &Value) -> Option<String> {
    if let Some(rows) = value.as_array() { return table(rows) }
    // A result of several parts: each list of records in it gets its own table.
    let (mut out, mut any) = (Vec::new(), false);
    for (name, part) in value.as_object()? {
        match part.as_array().and_then(|rows| table(rows)) {
            Some(rows) => { any = true; out.push(format!("{name}. {rows}")) }
            None => out.push(format!("{name}: {}", part.as_str().map_or_else(|| part.to_string(), String::from))),
        }
    }
    any.then(|| out.join("\n"))
}

fn table(rows: &[Value]) -> Option<String> {
    if rows.len() < 2 || !rows.iter().all(|r| r.is_object() && short(r)) { return None }
    let all: Vec<&Value> = rows.iter().collect();
    let fields = fields(&all);
    let (kept, empty): (Vec<&Field>, Vec<&Field>) = fields.iter().partition(|f| rows.iter().any(|r| !nothing(&r[&f.name])));
    if kept.is_empty() { return None }
    let mut out = format!("{MARK}{}", names(&kept));
    for r in rows { out += "\n"; out += &kept.iter().map(|f| cell(&r[&f.name], &f.inside)).collect::<Vec<_>>().join(", ") }
    // That nothing is entered there says something too.
    if !empty.is_empty() { out += &format!("\n{EMPTY}{}", names(&empty)) }
    Some(out)
}

fn short(v: &Value) -> bool {
    match v { Value::String(s) => s.chars().count() <= LONG, Value::Array(all) => all.iter().all(short), Value::Object(all) => all.values().all(short), _ => true }
}

fn nothing(v: &Value) -> bool { v.is_null() || v.as_str() == Some("") || v.as_array().is_some_and(Vec::is_empty) }

/// Every field that one of the records has, what they go by first.
fn fields(rows: &[&Value]) -> Vec<Field> {
    let mut found: Vec<&String> = Vec::new();
    for r in rows { for k in r.as_object().into_iter().flat_map(|o| o.keys()) { if !found.contains(&k) { found.push(k) } } }
    found.sort_by_key(|k| ["id", "name", "title", "product", "material"].iter().position(|n| n == k).unwrap_or(9));
    found.into_iter().map(|k| {
        let inner: Vec<&Value> = rows.iter().flat_map(|r| match &r[k] { Value::Array(all) => all.iter().collect(), one => vec![one] }).filter(|v| v.is_object()).collect();
        Field { name: k.clone(), inside: fields(&inner) }
    }).collect()
}

fn names(fields: &[&Field]) -> String {
    fields.iter().map(|f| if f.inside.is_empty() { f.name.clone() } else { format!("{} [{}]", f.name, names(&f.inside.iter().collect::<Vec<_>>())) }).collect::<Vec<_>>().join(", ")
}

fn cell(v: &Value, inside: &[Field]) -> String {
    match v {
        _ if nothing(v) => "-".into(),
        Value::Bool(yes) => if *yes { "yes" } else { "no" }.into(),
        Value::String(s) => if s == "-" || s.contains([',', ';', '[', ']', '"', '\n']) { v.to_string() } else { s.clone() },
        Value::Array(all) => format!("[{}]", all.iter().map(|x| inner(x, inside)).collect::<Vec<_>>().join("; ")),
        Value::Object(_) => format!("[{}]", inner(v, inside)),
        other => other.to_string(),
    }
}

fn inner(v: &Value, inside: &[Field]) -> String {
    if v.is_object() { inside.iter().map(|f| cell(&v[&f.name], &f.inside)).collect::<Vec<_>>().join(", ") } else { cell(v, &[]) }
}

/// The line that names the fields of the table around this place in a text, if there is one.
pub fn head(text: &str, at: usize) -> Option<&str> {
    let start = text[..at].rfind(MARK)?;
    let line = text[text[..start].rfind('\n').map_or(0, |n| n + 1)..].lines().next()?;
    // A table ends where the next part of the result begins.
    (!text[start..at].contains(&format!("\n{EMPTY}"))).then_some(line)
}

/// Only the lines of a table that hold one of these words, each table with its first line. Nothing if the text has no table.
pub fn only(text: &str, words: &[String]) -> Option<String> {
    if !text.contains(MARK) { return None }
    let (mut out, mut top): (Vec<&str>, Option<&str>) = (Vec::new(), None);
    for line in text.lines() {
        if line.contains(MARK) { top = Some(line); continue }
        let low = line.to_lowercase();
        if words.iter().any(|w| low.contains(w.as_str())) { out.extend(top.take()); out.push(line) }
    }
    Some(if out.is_empty() { "Those words aren't in it.".into() } else { out.join("\n") })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn names_stand_once_and_nothing_is_lost() {
        let orders = json!([
            {"id": 50, "customer": "Cobalt Space Labs", "day": "2026-12-24", "due": null, "reference": "", "paid": false, "total": "161093.00", "lines": [{"product": "Thermal blanket", "quantity": 2}, {"product": "Plate, 7075", "quantity": 6}]},
            {"id": 49, "customer": "Lumen \"Optics\"", "day": "2026-12-23", "due": null, "reference": "", "paid": true, "total": "51000.00", "lines": [{"product": "Reaction wheel", "quantity": 4}], "note": "-"},
        ]);
        let said = lean(&orders.to_string());
        assert_eq!(said, "Each line is one record: id, customer, day, lines [product, quantity], paid, total, note\n50, Cobalt Space Labs, 2026-12-24, [Thermal blanket, 2; \"Plate, 7075\", 6], no, 161093.00, -\n49, \"Lumen \\\"Optics\\\"\", 2026-12-23, [Reaction wheel, 4], yes, 51000.00, \"-\"\nEmpty in all of them: due, reference");
    }

    #[test]
    fn a_result_of_several_parts_keeps_them_apart() {
        let sums = json!({"unpaid": "1265.50", "left": {"now": 82}, "needs": [{"kind": "ship", "orders": [47, 48]}, {"kind": "owed", "orders": []}], "low_stock": []});
        assert_eq!(lean(&sums.to_string()), "left: {\"now\":82}\nlow_stock: []\nneeds. Each line is one record: kind, orders\nship, [47; 48]\nowed, -\nunpaid: 1265.50");
        let read = json!([{"measure": "Seat", "last": {"at": "16:25", "found": [40.0009, 39.9998]}}, {"measure": "Ring", "last": null}]);
        assert_eq!(lean(&read.to_string()), "Each line is one record: last [at, found], measure\n[16:25, [40.0009; 39.9998]], Seat\n-, Ring");
    }

    #[test]
    fn what_is_no_list_of_records_stays() {
        let long = json!([{"text": "a ".repeat(200)}, {"text": "b"}]).to_string();
        for text in ["No customer called that.", "{\"done\":\"Added it.\",\"id\":4}", "[1,2,3]", "[{\"id\":1}]", "{\"columns\":[\"a\"],\"rows\":[[1],[2]],\"total\":2}", long.as_str()] { assert_eq!(lean(text), text) }
    }

    #[test]
    fn a_part_of_a_long_list_comes_with_the_names() {
        let rows: Vec<Value> = (0..300).map(|i| json!({"id": i, "customer": format!("Company {i}"), "total": i * 7})).collect();
        let text = lean(&json!(rows).to_string());
        let at = text.find("Company 200").unwrap();
        assert_eq!(head(&text, at), Some("Each line is one record: id, customer, total"));
        assert_eq!(only(&text, &["company 17,".into(), "company 299".into()]).unwrap(), "Each line is one record: id, customer, total\n17, Company 17, 119\n299, Company 299, 2093");
        assert_eq!(only("Plain text", &["text".into()]), None);
    }
}

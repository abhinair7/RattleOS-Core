//! Which tools a question needs. Every tool that a model is offered is read with every question, and the more there are, the longer it
//! takes and the more often it picks a wrong one. So looking things up is always offered, and changing something only when the words of
//! the question fit it. With `find_tools` the model can ask for the others.
//!
//! A model on this computer has a harder time: every other choice of tools makes it read them all anew, at 50 tokens a second on a small
//! Mac. So it gets every tool, one short line for each, in one list that never changes and is read once. It writes its calls into its
//! answer, in the words that it was trained with, and they are read here. Measured in docs/LAUNCHER.md.
//!
//! Where it comes from: https://www.anthropic.com/engineering/advanced-tool-use (tool search), and own measurements in docs/LAUNCHER.md.

use crate::{heard::spelled, words::terms};
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};

pub const FEW: usize = 24; // With fewer than this, all are offered.
const MOST: usize = 8;

fn told(tool: &Value) -> (HashSet<String>, HashSet<String>) {
    let name = tool["name"].as_str().unwrap_or("");
    let mut about = tool["about"].as_str().unwrap_or("").to_string();
    for (field, of) in tool["input"]["properties"].as_object().into_iter().flatten() { about += &format!(" {} {}", field.replace('_', " "), of["description"].as_str().unwrap_or("")) }
    (terms(&name.split_once("__").map_or(name, |x| x.1).replace('_', " ")).into_iter().collect(), terms(&about).into_iter().collect())
}

/// The best few of these for some words. A word that few tools have says more, and one in a name twice as much.
pub fn best(tools: &[Value], words: &str) -> Vec<usize> {
    let held: Vec<_> = tools.iter().map(told).collect();
    let mut seen: HashMap<&String, f64> = HashMap::new();
    for (name, about) in &held { for t in name.union(about) { *seen.entry(t).or_default() += 1.0 } }
    let asked: HashSet<String> = terms(words).into_iter().collect();
    let weight = |t: &String| (tools.len() as f64 / seen[t]).ln() + 0.1;
    let mut score: Vec<(f64, usize)> = held.iter().enumerate().map(|(i, (name, about))| (name.intersection(&asked).map(|t| 2.0 * weight(t)).sum::<f64>() + about.intersection(&asked).map(weight).sum::<f64>(), i)).filter(|s| s.0 > 0.0).collect();
    score.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    let top = score.first().map_or(0.0, |s| s.0);
    score.into_iter().filter(|s| s.0 >= top / 4.0).take(MOST).map(|s| s.1).collect()
}

/// (offered now, kept back). What only reads comes first and never changes, so that a server has read it already.
pub fn split(tools: Vec<Value>, words: &str) -> (Vec<Value>, Vec<Value>) {
    if tools.len() < FEW { return (tools, Vec::new()) }
    let (mut now, rest): (Vec<Value>, Vec<Value>) = tools.into_iter().partition(|t| t["reads"] == json!(true) || !t["name"].as_str().unwrap_or("").contains("__"));
    now.push(tool());
    let picked = best(&rest, words);
    let mut rest: Vec<Option<Value>> = rest.into_iter().map(Some).collect();
    now.extend(picked.into_iter().filter_map(|i| rest[i].take()));
    (now, rest.into_iter().flatten().collect())
}

pub fn tool() -> Value {
    json!({"name": "find_tools", "about": "Get more tools, when none of these does what the person asked for.", "input": {"type": "object", "properties": {"words": {"type": "string", "description": "What it should do, such as: record a payment"}}, "required": ["words"]}})
}

/// More tools for some words. They are offered from now on.
pub fn more(offered: &mut Vec<Value>, back: &mut Vec<Value>, words: &str) -> String {
    let mut picked = best(back, words);
    picked.sort_unstable();
    let found: Vec<Value> = picked.into_iter().rev().map(|i| back.remove(i)).collect();
    if found.is_empty() { return "There is no other tool for that. Use what you have, or say that you can't do it.".into() }
    let said = found.iter().map(|t| format!("{}: {}", t["name"].as_str().unwrap_or(""), t["about"].as_str().unwrap_or(""))).collect::<Vec<_>>().join("\n");
    offered.extend(found);
    format!("You can use these now:\n{said}")
}

pub fn short(name: &str) -> &str { name.split_once("__").map_or(name, |n| n.1) }

/// `orders(search?, status?: open|shipped|cancelled)`: what a tool takes, with a question mark at what can be left out.
pub fn fields(of: &Value) -> String {
    let must = |n: &str| of["required"].as_array().is_some_and(|r| r.contains(&json!(n)));
    let kind = |x: &Value| {
        if let Some(all) = x["enum"].as_array() { return format!(": {}", all.iter().map(|v| v.as_str().map_or_else(|| v.to_string(), String::from)).collect::<Vec<_>>().join("|")) }
        if x["type"] != json!("array") { return String::new() }
        if x["items"]["properties"].is_object() { format!(": [{{{}}}]", fields(&x["items"])) } else { format!(": [{}]", x["items"]["type"].as_str().unwrap_or("string")) }
    };
    of["properties"].as_object().into_iter().flatten().map(|(n, x)| format!("{n}{}{}", if must(n) { "" } else { "?" }, kind(x))).collect::<Vec<_>>().join(", ")
}

/// Every tool in one list, for a model that writes its calls into its answer. What only reads stands apart from what writes, or a small
/// model takes "how many wheels do we have" for a count that it should write down.
pub fn list(tools: &[Value]) -> String {
    let line = |t: &Value| format!("{}({}) {}", short(t["name"].as_str().unwrap_or("")), fields(&t["input"]), t["about"].as_str().unwrap_or("").trim_end_matches('.'));
    let of = |reads: bool| tools.iter().filter(|t| (t["reads"] == json!(true)) == reads).map(line).collect::<Vec<_>>().join("\n");
    format!("\n\n# Tools\n\nYou may call one or more functions to assist with the user query.\n\nYou are provided with function signatures within <tools></tools> XML tags:\n<tools>\nTo look something up:\n{}\n\nTo set, change or write down something, if the person wants that or tells of something that happened:\n{}\n</tools>\nA parameter with ? can be left out. Dates are written like 2027-03-31.\n\nFor each function call, return a json object with function name and arguments within <tool_call></tool_call> XML tags:\n<tool_call>\n{{\"name\": <function-name>, \"arguments\": <args-json-object>}}\n</tool_call>", of(true), of(false))
}

/// How a call is written, so that the model sees its earlier ones as it wrote them.
pub fn written(name: &str, input: &Value) -> String { format!("<tool_call>\n{{\"name\": \"{}\", \"arguments\": {input}}}\n</tool_call>", short(name)) }

/// What a model said, and the calls that it wrote into it. One that can't be read becomes a call of `unreadable`, so that the model
/// hears of it. What it only claims to have done is no call.
pub fn calls(text: &str, tools: &[Value]) -> (String, Vec<Value>) {
    let (mut said, mut out, mut rest) = (String::new(), Vec::new(), text);
    while let Some((before, after)) = rest.split_once("<tool_call>") {
        said += before;
        let (call, next) = after.split_once("</tool_call>").unwrap_or((after, ""));
        let found = one(call, tools);
        if found.is_empty() { out.push(json!({"name": "unreadable", "input": {}})) } else { out.extend(found) }
        rest = next;
    }
    said += rest;
    let alone = said.trim().trim_start_matches("```json").trim_matches('`').trim();
    if out.is_empty() && alone.starts_with('{') && alone.contains("\"arguments\"") { let found = one(alone, tools); if !found.is_empty() { return (String::new(), found) } }
    (said.trim().to_string(), out)
}

fn one(call: &str, tools: &[Value]) -> Vec<Value> {
    let call = call.trim();
    let made = |v: &Value| v["name"].as_str().map(|n| json!({"name": whole(n, tools), "input": if v["arguments"].is_object() { v["arguments"].clone() } else if v["parameters"].is_object() { v["parameters"].clone() } else { json!({}) }}));
    // A small model loses count of its braces.
    for end in ["", "}", "}}", "]}}", "\"}}"] { if let Ok(v) = serde_json::from_str::<Value>(&format!("{call}{end}")) { return made(&v).into_iter().collect() } }
    let lines: Vec<Value> = call.lines().filter_map(|l| serde_json::from_str::<Value>(l.trim()).ok()).filter_map(|v| made(&v)).collect();
    if !lines.is_empty() { return lines }
    // The other form, which newer models of the same family write: <function=orders><parameter=status>open</parameter></function>
    let Some((name, mut rest)) = call.split_once("<function=").and_then(|(_, r)| r.split_once('>')) else { return Vec::new() };
    let mut input = serde_json::Map::new();
    while let Some((field, after)) = rest.split_once("<parameter=").and_then(|(_, r)| r.split_once('>')) {
        let (value, next) = after.split_once("</parameter>").unwrap_or((after, ""));
        input.insert(field.trim().into(), json!(value.trim()));
        rest = next;
    }
    vec![json!({"name": whole(name, tools), "input": input})]
}

/// The whole name of a tool that was called by its short one.
fn whole(name: &str, tools: &[Value]) -> String {
    let all: Vec<&str> = tools.iter().filter_map(|t| t["name"].as_str()).collect();
    if all.contains(&name) { return name.into() }
    match all.iter().filter(|n| short(n).eq_ignore_ascii_case(short(name))).collect::<Vec<_>>()[..] { [one] => one.to_string(), _ => name.into() }
}

/// The values of a call in the kinds that the tool takes: "55" as 55, "true" as yes. Fields that say nothing are left out. What isn't
/// clear stays as it is, and the gate says what is wrong with it.
pub fn fit(input: &Value, of: &Value) -> Value {
    let Some(given) = input.as_object() else { return input.clone() };
    let must = |n: &str| of["required"].as_array().is_some_and(|r| r.contains(&json!(n)));
    let mut out = serde_json::Map::new();
    for (key, value) in given {
        let name = key.trim_end_matches('?');
        let field = &of["properties"][name];
        if !must(name) && (value.is_null() || value == &json!("") || value == &json!(false) && field["type"] != json!("boolean")) { continue }
        out.insert(name.into(), value_of(value, field));
    }
    Value::Object(out)
}

fn value_of(value: &Value, of: &Value) -> Value {
    let plain = value.as_str().map(|s| s.trim().trim_start_matches(['$', '#']).replace(',', ""));
    match (of["type"].as_str().unwrap_or(""), &plain, value) {
        ("integer", Some(s), _) => s.parse::<i64>().ok().or_else(|| spelled(s).filter(|f| f.fract() == 0.0).map(|f| f as i64)).map_or(value.clone(), |n| json!(n)),
        ("integer", _, Value::Number(n)) => n.as_f64().filter(|f| f.fract() == 0.0 && f.abs() < 9e15).map_or(value.clone(), |f| json!(f as i64)),
        ("number", Some(s), _) => s.parse::<f64>().ok().or_else(|| spelled(s)).filter(|f| f.is_finite()).map_or(value.clone(), |n| json!(n)),
        ("boolean", Some(s), _) => match s.to_lowercase().as_str() { "true" | "yes" => json!(true), "false" | "no" => json!(false), _ => value.clone() },
        ("string", _, Value::Number(n)) => json!(n.to_string()),
        ("string", Some(_), _) => { let said = value.as_str().unwrap_or(""); of["enum"].as_array().and_then(|all| all.iter().find(|v| v.as_str().is_some_and(|v| v.eq_ignore_ascii_case(said.trim())))).cloned().unwrap_or_else(|| value.clone()) }
        ("array", Some(_), _) => serde_json::from_str::<Value>(value.as_str().unwrap_or("")).ok().filter(Value::is_array).map_or(value.clone(), |v| value_of(&v, of)),
        ("array", _, Value::Array(all)) => all.iter().map(|v| if of["items"]["properties"].is_object() { fit(v, &of["items"]) } else { value_of(v, &of["items"]) }).collect(),
        _ => value.clone(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_short_list_says_what_each_tool_takes() {
        let tools = vec![
            json!({"name": "business__orders", "about": "Orders with their lines, newest first.", "reads": true, "input": {"type": "object", "properties": {"search": {"type": "string"}, "status": {"type": "string", "enum": ["open", "shipped"]}}, "required": []}}),
            json!({"name": "business__create_order", "about": "Create an order.", "input": {"type": "object", "properties": {"customer": {"type": "string"}, "lines": {"type": "array", "items": {"type": "object", "properties": {"product": {"type": "string"}, "quantity": {"type": "integer"}}, "required": ["product", "quantity"]}}, "rush": {"type": "boolean"}}, "required": ["customer", "lines"]}}),
        ];
        let said = list(&tools);
        assert!(said.contains("look something up:\norders(search?, status?: open|shipped) Orders with their lines, newest first\n\nTo set") && said.contains("\ncreate_order(customer, lines: [{product, quantity}], rush?) Create an order\n"), "{said}");
        // As models write them, also with a brace too few, in the other form, or without the marks.
        for text in ["<tool_call>\n{\"name\": \"orders\", \"arguments\": {\"status\": \"open\"}}\n</tool_call>", "<tool_call>\n{\"name\": \"orders\", \"arguments\": {\"status\": \"open\"}\n</tool_call>", "<tool_call>\n<function=orders>\n<parameter=status>\nopen\n</parameter>\n</function>\n</tool_call>", "```json\n{\"name\": \"business__orders\", \"arguments\": {\"status\": \"open\"}}\n```"] {
            assert_eq!(calls(text, &tools), (String::new(), vec![json!({"name": "business__orders", "input": {"status": "open"}})]), "{text}");
        }
        assert_eq!(calls("I look.\n<tool_call>\nno idea\n</tool_call>", &tools), ("I look.".into(), vec![json!({"name": "unreadable", "input": {}})]));
        // Saying that something was done does nothing.
        assert_eq!(calls("Marked invoice 17 as paid.", &tools), ("Marked invoice 17 as paid.".into(), vec![]));
        assert_eq!(calls(&written("business__orders", &json!({"status": "open"})), &tools).1[0]["name"], json!("business__orders"));
    }

    #[test]
    fn values_come_in_the_kinds_that_a_tool_takes() {
        let of = json!({"properties": {"stock": {"type": "integer"}, "price": {"type": "number"}, "low_only": {"type": "boolean"}, "search": {"type": "string"}, "status": {"type": "string", "enum": ["open", "paid"]}, "lines": {"type": "array", "items": {"properties": {"product": {"type": "string"}, "quantity": {"type": "integer"}}}}}, "required": ["stock"]});
        assert_eq!(fit(&json!({"stock": "1,250", "price": "$12.50", "low_only?": "true", "search": 77, "status": "Open", "lines": [{"product": "Bracket", "quantity": "30"}]}), &of), json!({"stock": 1250, "price": 12.5, "low_only": true, "search": "77", "status": "open", "lines": [{"product": "Bracket", "quantity": 30}]}));
        assert_eq!(fit(&json!({"stock": 4.0, "search": "", "price": null, "other": false}), &of), json!({"stock": 4}));
        assert_eq!(fit(&json!({"stock": "thirty", "price": "twenty-five"}), &of), json!({"stock": 30, "price": 25.0}));
        // What isn't clear isn't guessed.
        assert_eq!(fit(&json!({"stock": "a few", "price": "12-14", "other": "x"}), &of), json!({"stock": "a few", "price": "12-14", "other": "x"}));
        assert_eq!(fit(&json!({"stock": 4.5}), &of), json!({"stock": 4.5}));
    }

    fn all() -> Vec<Value> {
        let tool = |name: &str, about: &str, reads: bool| json!({"name": format!("business__{name}"), "about": about, "input": {"type": "object", "properties": {}}, "reads": reads});
        let mut out = vec![tool("products", "Products, with price, stock and reorder level.", true), tool("orders", "Orders with their lines, newest first.", true)];
        out.extend([("set_stock", "Set how many of a product there are now."), ("mark_paid", "Record that an invoice was paid. No money moves."), ("ship_order", "Mark an order as shipped and take its products out of stock."),
            ("add_customer", "Add a customer."), ("stop_machine", "Record that a machine stopped, and why. It doesn't control the machine.")].map(|(n, a)| tool(n, a, false)));
        out.extend((0..30).map(|i| tool(&format!("other_{i}"), "Something else entirely.", false)));
        out
    }
    fn names(t: &[Value]) -> Vec<String> { t.iter().map(|t| t["name"].as_str().unwrap().trim_start_matches("business__").to_string()).collect() }

    #[test]
    fn a_question_gets_the_tools_that_it_needs() {
        let of = |words: &str| names(&split(all(), words).0);
        assert_eq!(of("Who are you?"), ["products", "orders", "find_tools"]);
        assert_eq!(of("Set the stock of the bracket to 40")[..4], ["products", "orders", "find_tools", "set_stock"]);
        assert!(of("The invoice of Orion was paid yesterday").contains(&"mark_paid".into()) && of("mill 1 stopped, no coolant").contains(&"stop_machine".into()));
        let few: Vec<Value> = all().into_iter().take(5).collect();
        assert_eq!(split(few.clone(), "x"), (few, Vec::new()));
    }

    #[test]
    fn others_can_be_asked_for() {
        let (mut now, mut back) = split(all(), "hello");
        let (many, held) = (now.len(), back.len());
        assert!(more(&mut now, &mut back, "record a payment").contains("mark_paid"));
        assert!(now.len() > many && now.len() + back.len() == many + held && names(&now).contains(&"mark_paid".into()));
        assert!(more(&mut now, &mut back, "make coffee").contains("no other tool"));
    }
}

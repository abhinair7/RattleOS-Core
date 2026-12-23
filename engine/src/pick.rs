//! Which tools a question needs. Every tool that a model is offered is read with every question, and the more there are, the longer it
//! takes and the more often it picks a wrong one. So looking things up is always offered, and changing something only when the words of
//! the question fit it. With `find_tools` the model can ask for the others.
//!
//! Where it comes from: https://www.anthropic.com/engineering/advanced-tool-use (tool search), and own measurements in docs/LAUNCHER.md.

use crate::words::terms;
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};

const FEW: usize = 24; // With fewer than this, all are offered.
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

#[cfg(test)]
mod tests {
    use super::*;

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

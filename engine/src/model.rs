//! Talks to a language model, wherever it runs: Ollama, any server that speaks OpenAI's API (vLLM, SGLang, Azure),
//! Anthropic, and Amazon Bedrock. The rest of the engine sees one form of message:
//! `{"role": "user" | "assistant" | "tool", "text", "calls": [{"id", "name", "input"}], "id"}`.

use crate::serve::now;
use crate::agent::tell;
use crate::web::{escaped, listen, request, signed};
use serde_json::{Map, Value, json};

pub struct Said {
    pub text: String,
    pub calls: Vec<Value>,
    pub read: u64,
    pub wrote: u64,
    pub cut: bool,
}

pub struct Model<'a> {
    pub set: &'a Value,
    pub plain: bool, // This model sets its own temperature.
    pub list: String, // Its tools in one short list, if it writes its calls into its answer (see pick.rs).
}

fn text<'a>(v: &'a Value, key: &str) -> &'a str {
    v[key].as_str().unwrap_or("")
}

impl Model<'_> {
    pub fn ask(&mut self, rules: &str, talk: &[Value], tools: &[Value], shape: Option<&Value>) -> Result<Said, String> {
        for _ in 0..2 {
            let (url, headers, body) = self.wrap(rules, talk, tools, shape)?;
            let seconds = self.set["seconds"].as_u64().unwrap_or(300);
            let answer = if self.aloud() {
                // What it writes is shown as it comes, and one that is silent for too long is given up.
                listen("POST", &url, &headers, Some(&body), seconds, self.set["patience"].as_u64().unwrap_or(0), &mut |line| {
                    if let Some(more) = serde_json::from_str::<Value>(line).ok().and_then(|v| v["message"]["content"].as_str().map(String::from)).filter(|t| !t.is_empty()) {
                        tell(json!({"more": more}));
                    }
                })?
            } else {
                request("POST", &url, &headers, Some(&body), seconds)?
            };
            if answer.status == 200 && self.aloud() {
                return self.unwrap(&joined(&answer.body), tools);
            }
            if answer.status == 200 {
                let held = serde_json::from_str(&answer.body).map_err(|_| "The model's answer can't be read.")?;
                return self.unwrap(&held, tools);
            }
            // Some newer models take no temperature. Ask again without it.
            if answer.status == 400 && !self.plain && ["temperature", "top_p"].iter().any(|w| answer.body.contains(w)) {
                self.plain = true;
                continue;
            }
            let held: Value = serde_json::from_str(&answer.body).unwrap_or_default();
            let why = [&held["error"]["message"], &held["error"], &held["message"], &held["Message"]].into_iter().find_map(Value::as_str).unwrap_or("It gave no reason.");
            let why: String = why.chars().take(300).collect();
            return Err(match answer.status {
                401 | 403 => format!("{} didn't let us in. Check the sign-in or key. {why}", text(self.set, "model")),
                429 => format!("{} is busy, or your limit there is reached. {why}", text(self.set, "model")),
                n => format!("{} answered with error {n}. {why}", text(self.set, "model")),
            });
        }
        Err("The model refused its settings.".into())
    }

    fn aloud(&self) -> bool {
        self.set["aloud"] == json!(true) && text(self.set, "place") == "ollama"
    }

    fn settings(&self, names: &[(&str, &str)]) -> Map<String, Value> {
        names.iter().filter(|(ours, _)| !self.set[*ours].is_null() && !(self.plain && ["temperature", "top_p"].contains(ours))).map(|(ours, theirs)| (theirs.to_string(), self.set[*ours].clone())).collect()
    }

    fn wrap(&self, rules: &str, talk: &[Value], tools: &[Value], shape: Option<&Value>) -> Result<(String, Vec<(&'static str, String)>, String), String> {
        let (model, address, key) = (text(self.set, "model"), text(self.set, "address").trim_end_matches('/'), text(self.set, "key"));
        let calls = |m: &Value| m["calls"].as_array().cloned().unwrap_or_default();
        match text(self.set, "place") {
            "ollama" => {
                let mut messages = vec![json!({"role": "system", "content": format!("{rules}{}", self.list)})];
                for m in talk {
                    messages.push(match text(m, "role") {
                        "tool" if !self.list.is_empty() => json!({"role": "user", "content": format!("<tool_response>\n{}\n</tool_response>", text(m, "text"))}),
                        "assistant" if !self.list.is_empty() => {
                            let mut said = vec![text(m, "text").to_string()];
                            said.extend(calls(m).iter().map(|c| crate::pick::written(text(c, "name"), &c["input"])));
                            json!({"role": "assistant", "content": said.join("\n").trim()})
                        }
                        "tool" => json!({"role": "tool", "content": m["text"], "tool_name": m["name"]}),
                        "assistant" => json!({"role": "assistant", "content": m["text"], "tool_calls": calls(m).iter().map(|c| json!({"function": {"name": c["name"], "arguments": c["input"]}})).collect::<Vec<_>>()}),
                        role => json!({"role": role, "content": m["text"]}),
                    });
                }
                let options = self.settings(&[("temperature", "temperature"), ("top_p", "top_p"), ("max_tokens", "num_predict"), ("context", "num_ctx")]);
                let mut body = json!({"model": model, "messages": messages, "stream": self.aloud(), "options": options});
                if !tools.is_empty() && self.list.is_empty() {
                    body["tools"] = tools.iter().map(|t| json!({"type": "function", "function": {"name": t["name"], "description": t["about"], "parameters": t["input"]}})).collect();
                }
                if self.set["think"].is_boolean() { body["think"] = self.set["think"].clone() }
                if let Some(shape) = shape { body["format"] = shape.clone() }
                Ok((format!("{address}/api/chat"), if key.is_empty() { Vec::new() } else { vec![("Authorization", format!("Bearer {key}"))] }, body.to_string()))
            }
            "openai" => {
                let mut messages = vec![json!({"role": "system", "content": rules})];
                for m in talk {
                    messages.push(match text(m, "role") {
                        "tool" => json!({"role": "tool", "content": m["text"], "tool_call_id": m["id"]}),
                        "assistant" => {
                            let made: Vec<Value> = calls(m).iter().map(|c| json!({"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["input"].to_string()}})).collect();
                            let mut out = json!({"role": "assistant", "content": m["text"]});
                            if !made.is_empty() { out["tool_calls"] = json!(made) }
                            out
                        }
                        role => json!({"role": role, "content": m["text"]}),
                    });
                }
                let longest = if self.set["newer"] == json!(true) { "max_completion_tokens" } else { "max_tokens" };
                let mut body = json!({"model": model, "messages": messages});
                for (k, v) in self.settings(&[("temperature", "temperature"), ("top_p", "top_p"), ("max_tokens", longest)]) { body[k] = v }
                if !tools.is_empty() {
                    body["tools"] = tools.iter().map(|t| json!({"type": "function", "function": {"name": t["name"], "description": t["about"], "parameters": t["input"]}})).collect();
                }
                if let Some(shape) = shape { body["response_format"] = json!({"type": "json_schema", "json_schema": {"name": "answer", "schema": shape}}) }
                let headers = if key.is_empty() { Vec::new() } else { vec![("Authorization", format!("Bearer {key}"))] };
                Ok((format!("{address}/chat/completions"), headers, body.to_string()))
            }
            place @ ("anthropic" | "bedrock") => {
                let ours = place == "anthropic";
                // Both want turns of the user and the model by turns, with the results of all calls in one turn.
                let mut messages: Vec<Value> = Vec::new();
                for m in talk {
                    let said = text(m, "text");
                    let (role, mut parts) = match text(m, "role") {
                        "tool" if ours => ("user", vec![json!({"type": "tool_result", "tool_use_id": m["id"], "content": said, "is_error": m["failed"] == json!(true)})]),
                        "tool" => ("user", vec![json!({"toolResult": {"toolUseId": m["id"], "content": [{"text": if said.is_empty() { "Nothing" } else { said }}], "status": if m["failed"] == json!(true) { "error" } else { "success" }}})]),
                        role => (if role == "assistant" { "assistant" } else { "user" }, match said { "" => vec![], _ if ours => vec![json!({"type": "text", "text": said})], _ => vec![json!({"text": said})] }),
                    };
                    parts.extend(calls(m).iter().map(|c| if ours { json!({"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["input"]}) } else { json!({"toolUse": {"toolUseId": c["id"], "name": c["name"], "input": c["input"]}}) }));
                    match messages.last_mut() {
                        Some(last) if last["role"] == role => last["content"].as_array_mut().expect("a list").extend(parts),
                        _ => messages.push(json!({"role": role, "content": parts})),
                    }
                }
                let asked = shape.map(|s| format!("{rules}\n\nAnswer only with JSON of this shape: {s}")).unwrap_or_else(|| rules.into());
                if ours {
                    let mut body = json!({"model": model, "system": asked, "messages": messages, "max_tokens": self.set["max_tokens"].as_u64().unwrap_or(4096)});
                    for (k, v) in self.settings(&[("temperature", "temperature")]) { body[k] = v }
                    if !tools.is_empty() { body["tools"] = tools.iter().map(|t| json!({"name": t["name"], "description": t["about"], "input_schema": t["input"]})).collect() }
                    return Ok((format!("{address}/v1/messages"), vec![("x-api-key", key.into()), ("anthropic-version", "2023-06-01".into())], body.to_string()));
                }
                let mut body = json!({"system": [{"text": asked}], "messages": messages, "inferenceConfig": self.settings(&[("temperature", "temperature"), ("top_p", "topP"), ("max_tokens", "maxTokens")])});
                if !tools.is_empty() { body["toolConfig"] = json!({"tools": tools.iter().map(|t| json!({"toolSpec": {"name": t["name"], "description": t["about"], "inputSchema": {"json": t["input"]}}})).collect::<Vec<_>>()}) }
                let region = text(self.set, "region");
                if !region.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-') || region.is_empty() {
                    return Err("Pick an AWS region.".into());
                }
                let base = if address.is_empty() { format!("https://bedrock-runtime.{region}.amazonaws.com") } else { address.to_string() };
                let (url, body) = (format!("{base}/model/{}/converse", escaped(model)), body.to_string());
                let time: String = now()[..19].chars().filter(char::is_ascii_alphanumeric).collect::<String>() + "Z";
                let headers = signed("POST", &url, &body, region, "bedrock", &self.set["aws"], &time)?;
                Ok((url, headers, body))
            }
            _ => Err("Pick where the model runs.".into()),
        }
    }

    fn unwrap(&self, held: &Value, tools: &[Value]) -> Result<Said, String> {
        let list = |v: &Value| v.as_array().cloned().unwrap_or_default();
        let (said, calls, read, wrote, cut): (String, Vec<Value>, _, _, _) = match text(self.set, "place") {
            "ollama" => {
                let m = &held["message"];
                (text(m, "content").into(), list(&m["tool_calls"]).iter().enumerate().map(|(i, c)| json!({"id": format!("call-{i}"), "name": c["function"]["name"], "input": c["function"]["arguments"]})).collect(),
                    &held["prompt_eval_count"], &held["eval_count"], held["done_reason"] == json!("length"))
            }
            "openai" => {
                let m = &held["choices"][0]["message"];
                let calls = list(&m["tool_calls"]).iter().map(|c| json!({"id": c["id"], "name": c["function"]["name"], "input": serde_json::from_str::<Value>(text(&c["function"], "arguments")).unwrap_or(Value::Null)})).collect();
                (text(m, "content").into(), calls, &held["usage"]["prompt_tokens"], &held["usage"]["completion_tokens"], held["choices"][0]["finish_reason"] == json!("length"))
            }
            "anthropic" => {
                let parts = list(&held["content"]);
                (parts.iter().filter(|p| p["type"] == "text").map(|p| text(p, "text")).collect(), parts.iter().filter(|p| p["type"] == "tool_use").map(|p| json!({"id": p["id"], "name": p["name"], "input": p["input"]})).collect(),
                    &held["usage"]["input_tokens"], &held["usage"]["output_tokens"], held["stop_reason"] == json!("max_tokens"))
            }
            _ => {
                let parts = list(&held["output"]["message"]["content"]);
                (parts.iter().map(|p| text(p, "text")).collect(), parts.iter().filter(|p| p["toolUse"].is_object()).map(|p| json!({"id": p["toolUse"]["toolUseId"], "name": p["toolUse"]["name"], "input": p["toolUse"]["input"]})).collect(),
                    &held["usage"]["inputTokens"], &held["usage"]["outputTokens"], held["stopReason"] == json!("max_tokens"))
            }
        };
        // A model that thinks aloud isn't giving its answer yet.
        let said = match said.rsplit_once("</think>") { Some((_, after)) => after.trim().to_string(), None => said.trim().to_string() };
        if !self.list.is_empty() {
            let (said, made) = crate::pick::calls(&said, tools);
            let calls = if tools.is_empty() { Vec::new() } else { made.into_iter().enumerate().map(|(i, mut c)| { c["id"] = json!(format!("call-{i}")); c }).collect() };
            return Ok(Said { text: said, calls, read: read.as_u64().unwrap_or(0), wrote: wrote.as_u64().unwrap_or(0), cut });
        }
        Ok(Said { text: said, calls, read: read.as_u64().unwrap_or(0), wrote: wrote.as_u64().unwrap_or(0), cut })
    }
}

/// The one answer that many lines make: all of the text, every call, and the counts of the last line.
fn joined(lines: &str) -> Value {
    let (mut said, mut calls, mut last) = (String::new(), Vec::new(), Value::Null);
    for part in lines.lines().filter_map(|l| serde_json::from_str::<Value>(l).ok()) {
        said += part["message"]["content"].as_str().unwrap_or("");
        calls.extend(part["message"]["tool_calls"].as_array().into_iter().flatten().cloned());
        last = part;
    }
    last["message"] = json!({"content": said, "tool_calls": calls});
    last
}

/// The meaning of each text as numbers, from an embedding model.
pub fn meanings(set: &Value, texts: &[&str]) -> Result<Vec<Vec<f32>>, String> {
    let (address, key) = (text(set, "address").trim_end_matches('/'), text(set, "key"));
    let ollama = text(set, "place") == "ollama";
    let url = if ollama { format!("{address}/api/embed") } else { format!("{address}/embeddings") };
    let headers = if key.is_empty() { Vec::new() } else { vec![("Authorization", format!("Bearer {key}"))] };
    let answer = request("POST", &url, &headers, Some(&json!({"model": set["model"], "input": texts}).to_string()), 300)?;
    if answer.status != 200 {
        return Err(format!("{} couldn't read the texts (error {}).", text(set, "model"), answer.status));
    }
    let held: Value = serde_json::from_str(&answer.body).map_err(|_| "The embedding model's answer can't be read.")?;
    let rows: Vec<&Value> = if ollama { held["embeddings"].as_array().into_iter().flatten().collect() } else { held["data"].as_array().into_iter().flatten().map(|d| &d["embedding"]).collect() };
    let out: Vec<Vec<f32>> = rows.iter().map(|r| {
        let v: Vec<f32> = r.as_array().into_iter().flatten().filter_map(Value::as_f64).map(|x| x as f32).collect();
        let size = v.iter().map(|x| x * x).sum::<f32>().sqrt().max(1e-12);
        v.iter().map(|x| x / size).collect()
    }).collect();
    if out.len() != texts.len() || out.iter().any(|v| v.is_empty() || v.len() != out[0].len()) {
        return Err(format!("{} isn't an embedding model.", text(set, "model")));
    }
    Ok(out)
}

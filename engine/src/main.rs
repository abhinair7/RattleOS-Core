//! The Rattle OS data engine: databases, their exports and API, models that learn from them, and agents.
//!
//! `rattleos-engine FILE` reads one JSON request from standard input and prints one JSON answer.
//! `rattleos-engine scale` says how many copies of a server hold a load. See queue.rs.
//! `rattleos-engine firmware` reads a chip's program and explains a crash. See firmware.rs.
//! `rattleos-engine tune` finds the settings that answer a person's own questions best. See tune.rs.
//! `rattleos-engine cut` moves a tool through a block as a milling program says, and finds where it would crash. See cut.rs.
//! `rattleos-engine flow KERNEL` runs one workflow, and `flow check` says what is wrong with one. See flow.rs.
//! `rattleos-engine ask` answers a question from the company's records, or says which word it doesn't know. See ask.rs.
//! `rattleos-engine ask stay` keeps the records and answers one question after the other.
//! `rattleos-engine attack` reads what a scanner's attacks on a model did. See attack.rs.
//! `rattleos-engine agent KERNEL` runs one agent. See agent.rs.
//! `rattleos-engine split` keeps a company's files over three places, any two of which open them. See split.rs.
//! `rattleos-engine intake` reads a file from another program and says what it holds for the company's records. See intake.rs.
//! `rattleos-engine wire` reads building and factory equipment over the network, and can't write to it. See wire.rs.
//! `rattleos-engine door PORT` passes on every call to a model and measures it. See door.rs.
//! `rattleos-engine serve FOLDER PORT KERNEL` serves the API of every database in a folder until it is stopped.

mod access;
mod agent;
mod ask;
mod attack;
mod base;
mod called;
mod calls;
mod cut;
mod dated;
mod day;
mod db;
mod door;
mod pcb;
mod plan;
mod postgres;
mod export;
mod facts;
mod fair;
mod find;
mod firmware;
mod clue;
mod query;
mod front;
mod gist;
mod rests;
mod heard;
mod iceberg;
mod intake;
mod flow;
mod kernel;
mod lean;
mod learn;
mod memo;
mod model;
mod moving;
mod orientation;
mod own;
mod net;
mod parquet;
mod pick;
mod quality;
mod queue;
mod mark;
mod meter;
mod reach;
mod recall;
mod room;
mod schedule;
mod serve;
mod shop;
mod signals;
mod skill;
mod split;
mod sqlite;
mod stats;
mod sums;
mod supply;
mod theirs;
mod tied;
mod tune;
mod upkeep;
mod web;
mod wire;
mod words;

use base::{Base, word};
use serde_json::{Value, json};
use std::io::Read;
use std::path::Path;
use std::process::ExitCode;

fn input() -> Result<Value, String> {
    let mut text = String::new();
    std::io::stdin().read_to_string(&mut text).map_err(|e| e.to_string())?;
    serde_json::from_str(&text).map_err(|e| format!("The request can't be read: {e}"))
}

fn work(path: &Path, mut given: Value) -> Result<Value, String> {
    // The time in the log is the one in Greenwich. The day that "today" means is the one where the person is.
    if !given["day"].is_string() {
        given["day"] = json!(given["at"].as_str().and_then(|a| a.get(..10)).map_or_else(serve::today, String::from));
    }
    if !given["at"].is_string() {
        given["at"] = json!(serve::now());
    }
    let what = word(&given, "do")?.to_string();
    if what == "look" {
        return intake::look(word(&given, "csv")?, given["dates"].as_str().unwrap_or("month"));
    }
    if what == "called" {
        return called::run(&given);
    }
    if what == "gist" {
        return gist::run(&given);
    }
    if what == "rests" {
        return rests::run(&given);
    }
    if what == "unsaid" {
        return heard::run(&given);
    }
    if what == "index" {
        return find::index(path, &given);
    }
    if what == "search" {
        return find::Index::open(path)?.find(word(&given, "question")?, &given, None).map(|found| json!({"found": found}));
    }
    if what == "create" {
        return Base::create(path, &given)?.view();
    }
    postgres::know(&given["homes"]);
    if let Some(given) = given.as_object_mut() {
        given.remove("homes"); // Passwords go no further.
    }
    if what == "theirs" {
        return theirs::run(path, &given);
    }
    if let Some(said) = moving::run(path, &what, &given) {
        return said;
    }
    let mut base = Base::open(path)?;
    match what.as_str() {
        "view" => base.view(),
        "rows" => base.rows(&given),
        "asked" => base.asked(&given),
        "sheet" => clue::sheet(&base.veiled(), &given),
        "query" => query::run(&if given["person"] == json!(true) { base } else { base.veiled() }, &given),
        "near" => base.near(&given),
        "ties" => base.led(),
        "daily" => base.daily(&given),
        "used" => calls::used(&base, &given),
        "export" => export::export(&base, word(&given, "format")?, Path::new(word(&given, "folder")?), given["location"].as_str()),
        "code" => export::code(&base, word(&given, "language")?),
        "keys" => serve::change_keys(&base, path, &given),
        "train" => learn::train(&base, &given),
        "predict" => learn::predict(&given["model"], &base, &given),
        _ => base.change(&given),
    }
}

fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let done = match &words[..] {
        [serve, folder, port, kernel] if serve == "serve" => port.parse().map_err(|_| "That isn't a port.".to_string())
            .and_then(|port| serve::serve(Path::new(folder), port, Path::new(kernel))).map(|()| Value::Null),
        [door, port] if door == "door" => port.parse().map_err(|_| "That isn't a port.".to_string()).and_then(door::run),
        [tune] if tune == "tune" => tune::run(),
        [split] if split == "split" => split::run(),
        [flow, check] if flow == "flow" && check == "check" => input().and_then(|given| flow::check(&given)),
        [flow, kernel] if flow == "flow" => flow::run(std::path::Path::new(kernel)),
        [agent, kernel] if agent == "agent" => agent::run(Path::new(kernel)),
        [one] if one == "orientation" => input().and_then(|given| orientation::run(&given)),
        [one] if one == "recall" => input().and_then(|given| recall::run(&given)),
        [one] if one == "schedule" => input().and_then(|given| schedule::run(&given)),
        [one] if one == "shop" => input().and_then(|given| shop::run(&given)),
        [one] if one == "quality" => input().and_then(|given| quality::run(&given)),
        [one] if one == "upkeep" => input().and_then(|given| upkeep::run(&given)),
        [one] if one == "facts" => input().and_then(|given| facts::run(&given)),
        [one] if one == "front" => input().and_then(|given| front::run(&given)),
        [one] if one == "reach" => input().and_then(|given| if given["share"].is_number() { reach::trial(&given) } else if given["hear"].is_string() { reach::hear(&given) } else { reach::run(&given) }),
        [one] if one == "access" => input().and_then(|given| access::run(&given)),
        [one] if one == "intake" => input().and_then(|given| intake::run(&given)),
        [one] if one == "wire" => input().and_then(|given| wire::run(&given)),
        [one] if one == "meter" => input().and_then(|given| meter::run(&given)),
        [one] if one == "memo" => input().and_then(|given| memo::run(&given)),
        [one] if one == "ask" => input().and_then(|given| ask::run(&given)),
        [one, two] if one == "ask" && two == "stay" => ask::stay(),
        [one] if one == "scale" || one == "firmware" || one == "cut" || one == "pcb" || one == "plan" || one == "attack" || one == "supply" || one == "skill" || one == "fair" || one == "mark" => {
            input().and_then(|given| if one == "scale" { queue::plan(&given) } else if one == "attack" { attack::read(&given) } else if one == "skill" { skill::read(&given) } else if one == "mark" { mark::run(&given) } else if one == "fair" { fair::judge(&given) } else if one == "supply" { supply::run(&given) } else if one == "cut" { cut::run(&given) } else if one == "pcb" { pcb::run(&given) } else if one == "plan" { plan::run(&given) } else { firmware::look(&given) })
        }
        [path] => {
            input().and_then(|given| work(Path::new(path), given))
        }
        _ => Err("Usage: rattleos-engine FILE, with a JSON request on standard input".into()),
    };
    match done {
        Ok(said) => {
            println!("{said}");
            ExitCode::SUCCESS
        }
        Err(why) => {
            println!("{}", json!({"error": why}));
            ExitCode::from(2)
        }
    }
}

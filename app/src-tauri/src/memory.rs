//! Personal memory: facts about the user that Nebula keeps between tasks (<home>/memory.json).
//! The agent saves and removes them with the `remember` and `forget` tools; the user can add and
//! delete them in Settings. Every run's system prompt lists them.

use crate::strings;
use reach_core::{config, ActResult};
use serde_json::{json, Map, Value};
use std::sync::Mutex;
use tauri::Emitter;

const MAX_FACTS: usize = 100;
const MAX_LEN: usize = 300;
static LOCK: Mutex<()> = Mutex::new(());

fn path() -> std::path::PathBuf { config::home().join("memory.json") }

pub fn load() -> Vec<String> {
    std::fs::read_to_string(path()).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default()
}

fn save(facts: &[String]) -> Result<(), String> {
    std::fs::write(path(), serde_json::to_string_pretty(facts).unwrap_or_default()).map_err(|e| e.to_string())?;
    if let Some(a) = crate::APP.get() { let _ = a.emit("memory", facts); }
    Ok(())
}

/// Adds a fact (trimmed, deduplicated, capped). Returns false when it was already known.
pub fn add(fact: &str) -> Result<bool, String> {
    let fact: String = fact.split_whitespace().collect::<Vec<_>>().join(" ").chars().take(MAX_LEN).collect();
    if fact.is_empty() { return Err(strings::MEMORY_EMPTY.into()); }
    let _g = LOCK.lock().unwrap_or_else(|e| e.into_inner());
    let mut facts = load();
    if facts.iter().any(|f| f.eq_ignore_ascii_case(&fact)) { return Ok(false); }
    if facts.len() >= MAX_FACTS { return Err(strings::MEMORY_FULL.into()); }
    facts.push(fact);
    save(&facts).map(|_| true)
}

/// Removes every fact containing `text` (any case). Returns how many went.
pub fn forget(text: &str) -> Result<usize, String> {
    let t = text.trim().to_lowercase();
    if t.is_empty() { return Ok(0); }
    let _g = LOCK.lock().unwrap_or_else(|e| e.into_inner());
    let facts = load();
    let kept: Vec<String> = facts.iter().filter(|f| !f.to_lowercase().contains(&t)).cloned().collect();
    let gone = facts.len() - kept.len();
    if gone > 0 { save(&kept)?; }
    Ok(gone)
}

/// The block added to the system prompt, or "" when there's nothing to remember.
pub fn prompt_block() -> String {
    let facts = load();
    if facts.is_empty() { return String::new(); }
    format!("{}\n{}", strings::MEMORY_PROMPT, facts.iter().map(|f| format!("- {f}")).collect::<Vec<_>>().join("\n"))
}

pub fn tools() -> Vec<Value> {
    vec![
        json!({ "name": "remember", "description": "Save a lasting fact about the user so you know it in every future task: when they ask you to remember something, or tell you something worth keeping (their name, people and contacts, preferences, routines, the apps they use). One short fact per call, written in the third person, e.g. \"The user's sister is called Mia\". Never save passwords, card numbers or other secrets.",
            "inputSchema": { "type": "object", "properties": { "fact": { "type": "string", "description": "One short fact" } }, "required": ["fact"] } }),
        json!({ "name": "forget", "description": "Remove saved facts about the user that contain this text, when they ask you to forget something or a fact is out of date.",
            "inputSchema": { "type": "object", "properties": { "text": { "type": "string", "description": "Words that appear in the facts to remove" } }, "required": ["text"] } }),
    ]
}

/// The agent's remember / forget calls (from brain::gate); None for every other tool.
pub fn tool(name: &str, args: &Map<String, Value>) -> Option<ActResult> {
    let arg = |k: &str| args.get(k).and_then(|v| v.as_str()).unwrap_or("").to_string();
    match name {
        "remember" => Some(match add(&arg("fact")) {
            Ok(true) => ActResult::say(strings::MEMORY_SAVED),
            Ok(false) => ActResult::say(strings::MEMORY_KNOWN),
            Err(e) => ActResult::fail(e),
        }),
        "forget" => Some(match forget(&arg("text")) {
            Ok(n) => ActResult::say(strings::memory_forgot(n)),
            Err(e) => ActResult::fail(e),
        }),
        _ => None,
    }
}

#[tauri::command]
pub fn get_memory() -> Vec<String> { load() }

#[tauri::command]
pub fn add_memory(fact: String) -> Result<(), String> { add(&fact).map(|_| ()) }

#[tauri::command]
pub fn delete_memory(index: usize) -> Result<(), String> {
    let _g = LOCK.lock().unwrap_or_else(|e| e.into_inner());
    let mut facts = load();
    if index >= facts.len() { return Ok(()); }
    facts.remove(index);
    save(&facts)
}

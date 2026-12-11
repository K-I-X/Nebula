//! Saved routines: a name and a task, optionally every day at a time (<home>/routines.json).
//! Typing or saying the name ("morning briefing", or "run morning briefing") anywhere a task is
//! accepted (window, HUD, phone) runs the routine's task. A scheduled routine queues itself once a day.

use reach_core::config;
use serde::{Deserialize, Serialize};
use std::sync::Mutex;
use tauri::Emitter;

#[derive(Clone, Debug, Default, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct Routine {
    pub name: String,
    pub task: String,
    /// "HH:MM" (24 h, local time) to run every day, or "" for on demand only
    pub at: String,
    /// The local date (YYYY-MM-DD) it last ran on schedule
    pub last: String,
}

static LOCK: Mutex<()> = Mutex::new(());

fn path() -> std::path::PathBuf { config::home().join("routines.json") }

pub fn load() -> Vec<Routine> {
    std::fs::read_to_string(path()).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default()
}

fn save(r: &[Routine]) -> Result<(), String> {
    std::fs::write(path(), serde_json::to_string_pretty(r).unwrap_or_default()).map_err(|e| e.to_string())?;
    if let Some(a) = crate::APP.get() { let _ = a.emit("routines", r); }
    Ok(())
}

fn key(s: &str) -> String {
    s.to_lowercase().chars().filter(|c| c.is_alphanumeric() || c.is_whitespace()).collect::<String>().split_whitespace().collect::<Vec<_>>().join(" ")
}

/// The task to run for `text`: a routine's task when `text` is its name (optionally after "run",
/// "start" or "do"), else `text` itself.
pub fn resolve(text: &str, routines: &[Routine]) -> String {
    let k = key(text);
    let k = ["run the ", "run ", "start the ", "start ", "do the ", "do "].iter().find_map(|p| k.strip_prefix(p)).unwrap_or(&k).to_string();
    let k = k.strip_suffix(" routine").unwrap_or(&k);
    routines.iter().find(|r| !r.name.trim().is_empty() && key(&r.name) == k).map(|r| r.task.clone()).unwrap_or_else(|| text.to_string())
}

fn valid_time(t: &str) -> bool {
    t.is_empty() || matches!(t.split_once(':'), Some((h, m)) if h.len() == 2 && m.len() == 2 && h.parse::<u8>().is_ok_and(|h| h < 24) && m.parse::<u8>().is_ok_and(|m| m < 60))
}

fn local_now() -> (String, String) {
    let t = unsafe { windows::Win32::System::SystemInformation::GetLocalTime() };
    (format!("{:04}-{:02}-{:02}", t.wYear, t.wMonth, t.wDay), format!("{:02}:{:02}", t.wHour, t.wMinute))
}

/// Every 30 s: a routine whose time has come today, and hasn't run today, goes into the queue.
pub fn start_scheduler() {
    std::thread::Builder::new().name("nebula-routines".into()).spawn(|| loop {
        std::thread::sleep(std::time::Duration::from_secs(30));
        let (today, now) = local_now();
        let due: Vec<Routine> = {
            let _g = LOCK.lock().unwrap_or_else(|e| e.into_inner());
            let mut all = load();
            let due: Vec<Routine> = all.iter().filter(|r| !r.at.is_empty() && r.last != today && r.at.as_str() <= now.as_str()).cloned().collect();
            if due.is_empty() { continue; }
            for r in all.iter_mut().filter(|r| due.iter().any(|d| d.name == r.name)) { r.last = today.clone(); }
            let _ = save(&all);
            due
        };
        for r in due {
            if let Err(e) = crate::queue::add(&r.task) { config::log(&format!("routine {}: {e}", r.name)); }
        }
    }).ok();
}

#[tauri::command]
pub fn get_routines() -> Vec<Routine> { load() }

/// Adds or replaces (by name) a routine.
#[tauri::command]
pub fn save_routine(name: String, task: String, at: String) -> Result<(), String> {
    let (name, task, at) = (name.trim().to_string(), task.trim().to_string(), at.trim().to_string());
    if name.is_empty() || task.is_empty() { return Err(crate::strings::ROUTINE_NEEDS_NAME.into()); }
    if !valid_time(&at) { return Err(crate::strings::ROUTINE_BAD_TIME.into()); }
    let _g = LOCK.lock().unwrap_or_else(|e| e.into_inner());
    let mut all = load();
    // a routine saved after today's time has passed waits for tomorrow, instead of running at once
    let last = if !at.is_empty() && at <= local_now().1 { local_now().0 } else { String::new() };
    let r = Routine { name: name.clone(), task, at, last };
    match all.iter_mut().find(|x| key(&x.name) == key(&name)) { Some(x) => *x = r, None => all.push(r) }
    save(&all)
}

#[tauri::command]
pub fn delete_routine(name: String) -> Result<(), String> {
    let _g = LOCK.lock().unwrap_or_else(|e| e.into_inner());
    let mut all = load();
    all.retain(|r| key(&r.name) != key(&name));
    save(&all)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn names_run_routines() {
        let rs = vec![Routine { name: "Morning briefing".into(), task: "Read me today's calendar".into(), ..Default::default() }];
        for said in ["morning briefing", "Run morning briefing.", "run the Morning Briefing routine", "  start morning   briefing!"] {
            assert_eq!(resolve(said, &rs), "Read me today's calendar", "{said}");
        }
        assert_eq!(resolve("morning briefing on Friday", &rs), "morning briefing on Friday");
        assert!(valid_time("07:30") && valid_time("") && !valid_time("7:30") && !valid_time("24:00") && !valid_time("12:60"));
    }
}

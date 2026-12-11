//! Background tasks: tasks added while one is running wait here (<home>/queue.json) and start one
//! after another. A task that ends (done, waiting for a reply, or failed) starts the next; Stop
//! holds the queue until the user presses Run next.

use crate::{brain, strings};
use reach_core::config;
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::sync::Mutex;
use tauri::Emitter;

static Q: Mutex<Option<Vec<String>>> = Mutex::new(None);
/// One hand-over at a time ("waiting" and "done" can both arrive for the same turn).
static STARTING: AtomicBool = AtomicBool::new(false);

fn path() -> std::path::PathBuf { config::home().join("queue.json") }

fn with<R>(f: impl FnOnce(&mut Vec<String>) -> R) -> R {
    let mut g = Q.lock().unwrap_or_else(|e| e.into_inner());
    let q = g.get_or_insert_with(|| std::fs::read_to_string(path()).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default());
    let before = q.clone();
    let r = f(q);
    if *q != before {
        let _ = std::fs::write(path(), serde_json::to_string_pretty(q).unwrap_or_default());
        if let Some(a) = crate::APP.get() { let _ = a.emit("queue", q.clone()); }
    }
    r
}

pub fn list() -> Vec<String> { with(|q| q.clone()) }

/// Start `text` now if nothing is running, else add it to the queue. Ok("started" | "queued").
pub fn add(text: &str) -> Result<&'static str, String> {
    let text = crate::routines::resolve(text.trim(), &crate::routines::load());
    let text = text.trim();
    if text.is_empty() { return Err(strings::EMPTY_TASK.into()); }
    if !brain::running() && with(|q| q.is_empty()) && !STARTING.load(SeqCst) {
        brain::start(text.to_string())?;
        return Ok("started");
    }
    with(|q| q.push(text.to_string()));
    Ok("queued")
}

/// The next queued task, if nothing is running. Errors put the task back at the front.
pub fn next() {
    if STARTING.swap(true, SeqCst) { return; }
    std::thread::spawn(|| {
        std::thread::sleep(std::time::Duration::from_millis(1500)); // let the finished turn settle and be heard
        if !brain::running() {
            if let Some(t) = with(|q| (!q.is_empty()).then(|| q.remove(0))) {
                if let Err(e) = brain::start(t.clone()) {
                    config::log(&format!("queue: {e}"));
                    with(|q| q.insert(0, t));
                    if let Some(a) = crate::APP.get() { let _ = a.emit("queue-error", e); }
                }
            }
        }
        STARTING.store(false, SeqCst);
    });
}

/// From brain::set_state: a turn that ended on its own hands over to the next task; Stop holds the queue.
pub fn on_state(state: &str) {
    if matches!(state, "waiting" | "done" | "failed") && !list().is_empty() { next(); }
}

#[tauri::command]
pub async fn queue_task(text: String) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || add(&text).map(str::to_string)).await.map_err(|e| e.to_string())?
}

#[tauri::command]
pub fn get_queue() -> Vec<String> { list() }

#[tauri::command]
pub fn remove_queued(index: usize) { with(|q| if index < q.len() { q.remove(index); }); }

#[tauri::command]
pub fn run_next() { next(); }

//! Background tasks: tasks added while one is running wait here (<home>/queue.json) and start one
//! after another. A task that ends (done, waiting for a reply, or failed) starts the next; Stop
//! holds the queue until the user presses Run next.

use crate::{brain, strings};
use reach_core::config;
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::sync::Mutex;
use tauri::Emitter;

/// A queued task: plain text (older queue files) or text with its options.
#[derive(serde::Serialize, serde::Deserialize, Clone, PartialEq)]
#[serde(untagged)]
enum Item { Text(String), Task { text: String, opts: brain::Opts } }
impl Item {
    fn text(&self) -> &str { match self { Item::Text(t) | Item::Task { text: t, .. } => t } }
    fn opts(&self) -> brain::Opts { match self { Item::Text(_) => brain::Opts::default(), Item::Task { opts, .. } => opts.clone() } }
}

static Q: Mutex<Option<Vec<Item>>> = Mutex::new(None);
/// One hand-over at a time ("waiting" and "done" can both arrive for the same turn).
static STARTING: AtomicBool = AtomicBool::new(false);

fn path() -> std::path::PathBuf { config::home().join("queue.json") }

fn with<R>(f: impl FnOnce(&mut Vec<Item>) -> R) -> R {
    let mut g = Q.lock().unwrap_or_else(|e| e.into_inner());
    let q = g.get_or_insert_with(|| std::fs::read_to_string(path()).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default());
    let before = q.clone();
    let r = f(q);
    if *q != before {
        let _ = std::fs::write(path(), serde_json::to_string_pretty(q).unwrap_or_default());
        if let Some(a) = crate::APP.get() { let _ = a.emit("queue", q.iter().map(|i| i.text().to_string()).collect::<Vec<_>>()); }
    }
    r
}

pub fn list() -> Vec<String> { with(|q| q.iter().map(|i| i.text().to_string()).collect()) }

/// Start `text` now if nothing is running, else add it to the queue. Ok("started" | "queued").
pub fn add(text: &str) -> Result<&'static str, String> { add_with(text, brain::Opts::default()) }

pub fn add_with(text: &str, opts: brain::Opts) -> Result<&'static str, String> {
    let text = crate::routines::resolve(text.trim(), &crate::routines::load());
    let text = text.trim();
    if text.is_empty() { return Err(strings::EMPTY_TASK.into()); }
    if !brain::running() && with(|q| q.is_empty()) && !STARTING.load(SeqCst) {
        brain::start_with(text.to_string(), opts)?;
        return Ok("started");
    }
    let item = if opts == brain::Opts::default() { Item::Text(text.to_string()) } else { Item::Task { text: text.to_string(), opts } };
    with(|q| q.push(item));
    Ok("queued")
}

/// The next queued task, if nothing is running. Errors put the task back at the front.
pub fn next() {
    if STARTING.swap(true, SeqCst) { return; }
    std::thread::spawn(|| {
        std::thread::sleep(std::time::Duration::from_millis(1500)); // let the finished turn settle and be heard
        if !brain::running() {
            if let Some(t) = with(|q| (!q.is_empty()).then(|| q.remove(0))) {
                if let Err(e) = brain::start_with(t.text().to_string(), t.opts()) {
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
pub async fn queue_task(text: String, opts: Option<brain::Opts>) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || add_with(&text, opts.unwrap_or_default()).map(str::to_string)).await.map_err(|e| e.to_string())?
}

#[tauri::command]
pub fn get_queue() -> Vec<String> { list() }

#[tauri::command]
pub fn remove_queued(index: usize) { with(|q| if index < q.len() { q.remove(index); }); }

#[cfg(test)]
mod tests {
    #[test]
    fn old_queue_files_still_load() {
        let q: Vec<super::Item> = serde_json::from_str(r#"["plain", {"text": "t", "opts": {"temp": true}}]"#).unwrap();
        assert_eq!(q[0].text(), "plain");
        assert!(q[1].opts().temp && q[1].text() == "t");
    }
}

#[tauri::command]
pub fn run_next() { next(); }

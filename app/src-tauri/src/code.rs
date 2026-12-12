//! Nebula Code: the `claude` CLI (or `codex`) working in a project folder you pick, with its own file and
//! shell tools (read, edit, write, run commands, search) and your Claude Code / Codex settings, shown
//! as a terminal in the window. When Claude needs permission for a tool (an edit, a shell command) it
//! asks through Nebula's `code_permission` tool, which shows Allow / Always / Deny in the window.
//! Codex runs one `codex exec` per message in its own sandbox (edits in the folder, or read-only in
//! plan mode): `exec` can't stop to ask. "Open in terminal" hands the conversation to the real CLI.
//! A line starting with `!` runs in PowerShell in the folder; its output goes to the agent with
//! your next message. Separate from desktop tasks: both can run at once.

use reach_core::{config, ActResult};
use serde_json::{json, Map, Value};
use std::collections::HashSet;
use std::io::{BufRead, BufReader, Read, Write};
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::Mutex;
use std::time::Instant;
use tauri::Emitter;

const NO_WINDOW: u32 = 0x0800_0000;
const NEW_CONSOLE: u32 = 0x0000_0010;
const PERMISSION_WAIT_S: u64 = 600;
const APPEND: &str = "You are running inside Nebula Code, the coding view of the Nebula desktop app, in the user's project folder. \
Work with your file, search and shell tools. Don't use the mcp__reach tools: they drive the desktop, which isn't this job.";

struct Session { pid: u32, stdin: Option<ChildStdin>, key: (PathBuf, String, String), busy: bool }
static SESSION: Mutex<Option<Session>> = Mutex::new(None);
/// The CLI's session id (folder, is Codex, id), to pick the conversation up again after a stop or a mode change.
static RESUME: Mutex<Option<(PathBuf, bool, String)>> = Mutex::new(None);
/// When the current message was sent (Codex doesn't report a turn's duration).
static T0: Mutex<Option<Instant>> = Mutex::new(None);
/// `!` command output not yet seen by the agent.
static SHELL_NOTE: Mutex<String> = Mutex::new(String::new());
static SHELL_PID: AtomicU32 = AtomicU32::new(0);
static PERM: Mutex<Option<(u32, Option<String>)>> = Mutex::new(None);
static PERM_ID: AtomicU32 = AtomicU32::new(1);
/// "Always" answers for this session: a tool name, or `Bash:<command>` for one exact command.
static ALWAYS: Mutex<Option<HashSet<String>>> = Mutex::new(None);

fn emit(v: Value) { if let Some(a) = crate::APP.get() { let _ = a.emit_to("main", "code", v); } }
fn lock<T>(m: &'static Mutex<T>) -> std::sync::MutexGuard<'static, T> { m.lock().unwrap_or_else(|e| e.into_inner()) }
fn set_busy(b: bool) { if let Some(s) = lock(&SESSION).as_mut() { s.busy = b; } emit(json!({ "type": "busy", "busy": b })); }

/// The tool's text from a tool_result block.
pub fn result_text(c: &Value) -> String {
    match c {
        Value::String(s) => s.clone(),
        Value::Array(a) => a.iter().filter_map(|b| b["text"].as_str()).collect::<Vec<_>>().join("\n"),
        _ => String::new(),
    }
}

/// One stream-json line from the CLI to window events.
fn on_line(v: &Value) {
    match v["type"].as_str().unwrap_or("") {
        "system" if v["subtype"] == "init" => {
            if let (Some(id), Some(s)) = (v["session_id"].as_str(), lock(&SESSION).as_ref()) { *lock(&RESUME) = Some((s.key.0.clone(), false, id.to_string())); }
            emit(json!({ "type": "init", "model": v["model"], "cwd": v["cwd"], "session": v["session_id"] }));
        }
        "assistant" => for b in v["message"]["content"].as_array().into_iter().flatten() {
            match b["type"].as_str() {
                Some("text") => { let t = b["text"].as_str().unwrap_or("").trim(); if !t.is_empty() { emit(json!({ "type": "text", "text": t })); } }
                Some("tool_use") => emit(json!({ "type": "tool", "id": b["id"], "name": b["name"], "input": b["input"] })),
                _ => {}
            }
        },
        "user" => for b in v["message"]["content"].as_array().into_iter().flatten().filter(|b| b["type"] == "tool_result") {
            let t = result_text(&b["content"]);
            emit(json!({ "type": "result", "id": b["tool_use_id"], "text": reach_core::util::clip(&t, 20_000), "error": b["is_error"].as_bool().unwrap_or(false) }));
        },
        "result" => {
            emit(json!({ "type": "done", "cost": v["total_cost_usd"], "ms": v["duration_ms"], "turns": v["num_turns"], "error": v["is_error"].as_bool().unwrap_or(false),
                         "text": if v["is_error"].as_bool().unwrap_or(false) { v["result"].clone() } else { Value::Null } }));
            set_busy(false);
        }
        // Codex (`codex exec --json`)
        "thread.started" => {
            if let (Some(id), Some(s)) = (v["thread_id"].as_str(), lock(&SESSION).as_ref()) { *lock(&RESUME) = Some((s.key.0.clone(), true, id.to_string())); }
            emit(json!({ "type": "init", "model": "codex", "session": v["thread_id"] }));
        }
        "turn.completed" | "turn.failed" => {
            let ms = lock(&T0).map(|t| t.elapsed().as_millis() as u64).unwrap_or(0);
            let err = v["error"]["message"].as_str().map(|m| {
                let low = m.to_lowercase();
                if low.contains("401") || low.contains("unauthorized") || low.contains("login") { crate::strings::CODE_CODEX_LOGIN.to_string() } else { m.to_string() }
            });
            emit(json!({ "type": "done", "ms": ms, "cost": Value::Null, "error": v["type"] == "turn.failed", "text": err }));
            set_busy(false);
        }
        _ => for e in codex_events(v) { emit(e) },
    }
}

/// Codex's items as the same window events Claude's tools make: commands as Bash, patches as one
/// Patch line per file, the plan as TodoWrite. Events for one item share its id, so the window
/// updates the line in place as the item goes from started to completed.
pub fn codex_events(v: &Value) -> Vec<Value> {
    let ev = v["type"].as_str().unwrap_or("");
    if !ev.starts_with("item.") { return vec![]; }
    let (it, done) = (&v["item"], ev == "item.completed");
    let id = it["id"].as_str().unwrap_or("").to_string();
    let failed = it["status"] == "failed";
    let tool = |name: &str, input: Value| json!({ "type": "tool", "id": id, "name": name, "input": input });
    let result = |text: String, error: bool| json!({ "type": "result", "id": id, "text": reach_core::util::clip(&text, 20_000), "error": error });
    match it["type"].as_str().unwrap_or("") {
        "agent_message" if done => { let t = it["text"].as_str().unwrap_or("").trim(); if t.is_empty() { vec![] } else { vec![json!({ "type": "text", "text": t })] } }
        "error" if done => vec![json!({ "type": "text", "text": it["message"] })],
        "command_execution" => {
            let mut out = vec![tool("Bash", json!({ "command": it["command"] }))];
            if done { out.push(result(it["aggregated_output"].as_str().unwrap_or("").to_string(), failed || it["exit_code"].as_i64().is_some_and(|c| c != 0))); }
            out
        }
        "file_change" if done => it["changes"].as_array().into_iter().flatten().enumerate().flat_map(|(n, c)| {
            let id = format!("{id}:{n}");
            [json!({ "type": "tool", "id": id, "name": "Patch", "input": { "file_path": c["path"], "kind": c["kind"] } }),
             json!({ "type": "result", "id": id, "text": "", "error": failed })]
        }).collect(),
        "todo_list" => {
            let todos: Vec<Value> = it["items"].as_array().into_iter().flatten()
                .map(|t| json!({ "content": t["text"], "status": if t["completed"].as_bool().unwrap_or(false) { "completed" } else { "pending" } })).collect();
            vec![tool("TodoWrite", json!({ "todos": todos })), result(String::new(), false)]
        }
        "mcp_tool_call" => {
            let mut out = vec![tool(&format!("mcp__{}__{}", it["server"].as_str().unwrap_or(""), it["tool"].as_str().unwrap_or("")), it["arguments"].clone())];
            if done {
                let text = it["error"]["message"].as_str().map(String::from)
                    .unwrap_or_else(|| it["result"]["content"].as_array().into_iter().flatten().filter_map(|c| c["text"].as_str()).collect::<Vec<_>>().join("\n"));
                out.push(result(text, failed));
            }
            out
        }
        "web_search" if done => vec![tool("WebSearch", json!({ "query": it["query"] })), result(String::new(), false)],
        _ => vec![],
    }
}

/// The id to resume in `dir`, if the last conversation there was with this CLI.
fn resume_id(dir: &PathBuf, codex: bool) -> Option<String> {
    lock(&RESUME).clone().filter(|(d, c, _)| d == dir && *c == codex).map(|(_, _, id)| id)
}

fn spawn(key: &(PathBuf, String, String)) -> Result<Session, String> {
    let exe = crate::brain::find_claude().ok_or(crate::strings::CODE_NO_CLAUDE)?;
    let mcp = config::home().join("mcp.json");
    let mut c = Command::new(exe);
    c.args(["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"])
        .arg("--mcp-config").arg(&mcp)
        .args(["--strict-mcp-config", "--permission-prompt-tool", "mcp__reach__code_permission", "--permission-mode", &key.2, "--append-system-prompt", APPEND]);
    if key.1 != "default" { c.args(["--model", &key.1]); }
    if let Some(id) = resume_id(&key.0, false) { c.args(["--resume", &id]); }
    c.env("MCP_TOOL_TIMEOUT", "900000");
    start(c, key, crate::strings::claude_start_failed)
}

/// One Codex turn: `codex exec` in the folder, the message on stdin. Plan mode = read-only sandbox.
fn spawn_codex(key: &(PathBuf, String, String), msg: &str) -> Result<Session, String> {
    let exe = crate::brain::find_codex().ok_or(crate::strings::CODE_NO_CODEX)?;
    let mut c = Command::new(exe);
    c.args(["exec", "--json", "--skip-git-repo-check", "-s", if key.2 == "plan" { "read-only" } else { "workspace-write" }, "-c", "approval_policy=never"])
        .arg("-C").arg(&key.0);
    if let Some(id) = resume_id(&key.0, true) { c.args(["resume", &id]); }
    c.arg("-");
    let mut s = start(c, key, crate::strings::codex_start_failed)?;
    let mut i = s.stdin.take().unwrap();
    if write!(i, "{msg}").and_then(|_| i.flush()).is_err() { crate::brain::kill(s.pid); return Err(crate::strings::CODE_LOST.into()); }
    Ok(s) // stdin dropped: end of the message
}

fn start(mut c: Command, key: &(PathBuf, String, String), failed: fn(std::io::Error) -> String) -> Result<Session, String> {
    let mut child = c.current_dir(&key.0)
        .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).creation_flags(NO_WINDOW)
        .spawn().map_err(failed)?;
    let (out, mut err, pid, stdin) = (child.stdout.take().unwrap(), child.stderr.take().unwrap(), child.id(), child.stdin.take());
    let errs = std::thread::spawn(move || { let mut s = String::new(); let _ = err.read_to_string(&mut s); s });
    std::thread::spawn(move || {
        for line in BufReader::new(out).lines().map_while(Result::ok) {
            if let Ok(v) = serde_json::from_str::<Value>(&line) { on_line(&v); }
        }
        let code = child.wait().ok().and_then(|s| s.code()).unwrap_or(-1);
        let err = errs.join().unwrap_or_default();
        if !err.trim().is_empty() { config::log(&format!("code stderr: {}", reach_core::util::clip(&err, 2000))); }
        let mine = { let mut g = lock(&SESSION); if g.as_ref().is_some_and(|s| s.pid == pid) { *g = None; true } else { false } };
        // the end of stderr says why a CLI quit early (a bad flag, no sign-in)
        let tail: String = { let t = err.trim(); t.chars().rev().take(600).collect::<Vec<_>>().into_iter().rev().collect() };
        if mine { emit(json!({ "type": "exit", "code": code, "text": tail })); emit(json!({ "type": "busy", "busy": false })); }
    });
    Ok(Session { pid, stdin, key: key.clone(), busy: false })
}

/// A message to the agent in `cwd`. A running session with other settings is restarted (the
/// conversation carries on through --resume).
#[tauri::command]
pub async fn code_send(text: String, cwd: String, model: String, mode: String) -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(move || {
        let text = text.trim().to_string();
        if text.is_empty() { return Ok(()); }
        let dir = PathBuf::from(&cwd);
        if !dir.is_dir() { return Err(crate::strings::CODE_NO_FOLDER.into()); }
        check(&model, &mode)?;
        let codex = model == "codex";
        let key = (dir, model, mode);
        let mut g = lock(&SESSION);
        if g.as_ref().is_some_and(|s| s.busy) { return Err(crate::strings::CODE_BUSY.into()); }
        // Codex: a new process per message (the last one has ended or is ending)
        if g.as_ref().is_some_and(|s| codex || s.key != key || s.stdin.is_none()) { if let Some(s) = g.take() { crate::brain::kill(s.pid); } }
        let note = lock(&SHELL_NOTE).clone();
        let msg = if note.is_empty() { text } else { format!("{note}\n\n{text}") };
        if codex { *g = Some(spawn_codex(&key, &msg)?); } else {
            if g.is_none() { *g = Some(spawn(&key)?); }
            let s = g.as_mut().unwrap();
            let line = json!({ "type": "user", "message": { "role": "user", "content": msg } }).to_string();
            let w = s.stdin.as_mut().map(|i| writeln!(i, "{line}").and_then(|_| i.flush()));
            if !matches!(w, Some(Ok(()))) { if let Some(s) = g.take() { crate::brain::kill(s.pid); } return Err(crate::strings::CODE_LOST.into()); }
        }
        lock(&SHELL_NOTE).clear();
        *lock(&T0) = Some(Instant::now());
        // busy while still holding the session, so a turn that ends at once can't be overtaken by this
        g.as_mut().unwrap().busy = true;
        emit(json!({ "type": "busy", "busy": true }));
        Ok(())
    }).await.map_err(|e| e.to_string())?
}

const MODELS: [&str; 5] = ["default", "opus", "sonnet", "haiku", "codex"];
const MODES: [&str; 3] = ["default", "acceptEdits", "plan"];
fn check(model: &str, mode: &str) -> Result<(), String> {
    if MODELS.contains(&model) && MODES.contains(&mode) { Ok(()) } else { Err(crate::strings::VALUE_NOT_ALLOWED.into()) }
}

/// "Open in terminal": the real CLI in a new console window in the folder, carrying on this
/// conversation (Claude --resume / codex resume). The window's session is stopped first.
#[tauri::command]
pub fn code_terminal(cwd: String, model: String, mode: String) -> Result<(), String> {
    let dir = PathBuf::from(&cwd);
    if !dir.is_dir() { return Err(crate::strings::CODE_NO_FOLDER.into()); }
    check(&model, &mode)?;
    let codex = model == "codex";
    let exe = if codex { crate::brain::find_codex().ok_or(crate::strings::CODE_NO_CODEX)? } else { crate::brain::find_claude().ok_or(crate::strings::CODE_NO_CLAUDE)? };
    let line = terminal_line(&exe.display().to_string(), &model, &mode, resume_id(&dir, codex).as_deref());
    code_stop();
    // cmd /k "<line>": cmd drops the outer quotes and runs the line, and the window stays open after the CLI quits
    Command::new("cmd.exe").raw_arg(format!("/k \"{line}\"")).current_dir(&dir).creation_flags(NEW_CONSOLE).spawn().map_err(|e| e.to_string())?;
    Ok(())
}

/// The command line for "Open in terminal". `model` and `mode` are checked values; an id that
/// isn't a plain UUID-like word is left out, as it goes into a cmd line.
pub fn terminal_line(exe: &str, model: &str, mode: &str, resume: Option<&str>) -> String {
    let resume = resume.filter(|id| !id.is_empty() && id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-'));
    let mut l = format!("\"{exe}\"");
    if model == "codex" {
        if let Some(id) = resume { l += &format!(" resume {id}"); }
        if mode == "plan" { l += " -s read-only"; }
    } else {
        if model != "default" { l += &format!(" --model {model}"); }
        if mode != "default" { l += &format!(" --permission-mode {mode}"); }
        if let Some(id) = resume { l += &format!(" --resume {id}"); }
    }
    l
}

/// Esc: stop the agent's turn (the conversation is kept and picked up on the next message) and any `!` command.
#[tauri::command]
pub fn code_stop() {
    if let Some(s) = lock(&SESSION).take() { crate::brain::kill(s.pid); }
    crate::brain::kill(SHELL_PID.swap(0, Ordering::SeqCst));
    if let Some((_, d)) = lock(&PERM).as_mut() { *d = Some("deny".into()); }
    set_busy(false);
}

/// /clear: a new conversation.
#[tauri::command]
pub fn code_clear() {
    code_stop();
    *lock(&RESUME) = None;
    *lock(&ALWAYS) = None;
    lock(&SHELL_NOTE).clear();
}

#[tauri::command]
pub fn code_answer(id: u32, decision: String) -> Result<(), String> {
    let mut g = lock(&PERM);
    match g.as_mut() { Some((i, d)) if *i == id => { *d = Some(decision); Ok(()) } _ => Err(crate::strings::NOTHING_WAITING.into()) }
}

/// The CLI's permission prompt: {tool_name, input} in, {"behavior": "allow"|"deny", ...} out (as text).
pub fn permission(args: &Map<String, Value>) -> ActResult {
    let tool = args.get("tool_name").and_then(Value::as_str).unwrap_or("").to_string();
    let input = args.get("input").cloned().unwrap_or(json!({}));
    let key = if tool == "Bash" { format!("Bash:{}", input["command"].as_str().unwrap_or("")) } else { tool.clone() };
    let allow = json!({ "behavior": "allow", "updatedInput": input }).to_string();
    if lock(&ALWAYS).as_ref().is_some_and(|a| a.contains(&key)) { return ActResult::say(allow); }
    let id = PERM_ID.fetch_add(1, Ordering::SeqCst);
    *lock(&PERM) = Some((id, None));
    emit(json!({ "type": "permission", "id": id, "tool": tool, "input": input }));
    if let Some(w) = crate::APP.get().and_then(|a| tauri::Manager::get_webview_window(a, "main")) { let _ = w.request_user_attention(Some(tauri::UserAttentionType::Informational)); }
    let t0 = Instant::now();
    let d = loop {
        if let Some((_, Some(d))) = lock(&PERM).as_ref() { break d.clone(); }
        if t0.elapsed().as_secs() >= PERMISSION_WAIT_S { break "deny".into(); }
        std::thread::sleep(std::time::Duration::from_millis(100));
    };
    *lock(&PERM) = None;
    emit(json!({ "type": "permission-answer", "id": id, "decision": d }));
    match d.as_str() {
        "always" => { lock(&ALWAYS).get_or_insert_with(HashSet::new).insert(key); ActResult::say(allow) }
        "allow" => ActResult::say(allow),
        _ => ActResult::say(json!({ "behavior": "deny", "message": crate::strings::CODE_DENIED }).to_string()),
    }
}

/// MCP schema of the permission tool (served through brain::gate).
pub fn permission_tool() -> Value {
    json!({ "name": "code_permission", "description": "Nebula Code's permission prompt (used by the CLI, not called directly).",
            "inputSchema": { "type": "object", "properties": { "tool_name": { "type": "string" }, "input": { "type": "object" }, "tool_use_id": { "type": "string" } }, "required": ["tool_name", "input"] } })
}

/// `!command`: PowerShell in the folder, output streamed to the window and kept for the agent.
#[tauri::command]
pub fn code_shell(command: String, cwd: String) -> Result<(), String> {
    let dir = PathBuf::from(&cwd);
    if !dir.is_dir() { return Err(crate::strings::CODE_NO_FOLDER.into()); }
    if SHELL_PID.load(Ordering::SeqCst) != 0 { return Err(crate::strings::CODE_BUSY.into()); }
    let mut child = Command::new("powershell.exe").args(["-NoProfile", "-NonInteractive", "-Command", &format!("[Console]::OutputEncoding = [Text.Encoding]::UTF8; {command} 2>&1 | Out-String -Stream -Width 200")])
        .current_dir(&dir).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped()).creation_flags(NO_WINDOW)
        .spawn().map_err(|e| e.to_string())?;
    SHELL_PID.store(child.id(), Ordering::SeqCst);
    let (out, mut err) = (child.stdout.take().unwrap(), child.stderr.take().unwrap());
    emit(json!({ "type": "shell-start", "command": command }));
    std::thread::spawn(move || {
        let mut all = String::new();
        for line in BufReader::new(out).lines().map_while(Result::ok) {
            if all.len() < 100_000 { all.push_str(&line); all.push('\n'); }
            emit(json!({ "type": "shell-line", "text": line }));
        }
        let mut e = String::new();
        let _ = err.read_to_string(&mut e);
        for line in e.lines() { emit(json!({ "type": "shell-line", "text": line, "error": true })); all.push_str(line); all.push('\n'); }
        let code = child.wait().ok().and_then(|s| s.code()).unwrap_or(-1);
        SHELL_PID.store(0, Ordering::SeqCst);
        let mut note = lock(&SHELL_NOTE);
        if !note.is_empty() { note.push_str("\n\n"); }
        note.push_str(&crate::strings::code_shell_note(&command, code, &reach_core::util::clip(&all, 20_000)));
        emit(json!({ "type": "shell-end", "code": code }));
    });
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn codex_items_become_window_events() {
        let cmd = |ev: &str, extra: Value| { let mut it = json!({ "id": "i1", "type": "command_execution", "command": "npm test" }); it.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone()); codex_events(&json!({ "type": ev, "item": it })) };
        let started = cmd("item.started", json!({ "status": "in_progress" }));
        assert_eq!(started.len(), 1);
        assert_eq!(started[0]["name"], "Bash");
        assert_eq!(started[0]["input"]["command"], "npm test");
        let done = cmd("item.completed", json!({ "aggregated_output": "ok\n", "exit_code": 0, "status": "completed" }));
        assert_eq!(done[1]["type"], "result");
        assert_eq!(done[1]["id"], "i1");
        assert_eq!(done[1]["error"], false);
        assert_eq!(cmd("item.completed", json!({ "aggregated_output": "", "exit_code": 1, "status": "failed" }))[1]["error"], true);

        let patch = codex_events(&json!({ "type": "item.completed", "item": { "id": "p", "type": "file_change", "status": "completed",
            "changes": [{ "path": "C:\\x\\a.ts", "kind": "update" }, { "path": "C:\\x\\b.ts", "kind": "add" }] } }));
        assert_eq!(patch.len(), 4);
        assert_eq!(patch[2]["id"], "p:1");
        assert_eq!(patch[2]["name"], "Patch");
        assert_eq!(patch[2]["input"]["kind"], "add");

        let todo = codex_events(&json!({ "type": "item.updated", "item": { "id": "t", "type": "todo_list", "items": [{ "text": "a", "completed": true }, { "text": "b", "completed": false }] } }));
        assert_eq!(todo[0]["input"]["todos"][0]["status"], "completed");
        assert_eq!(todo[0]["input"]["todos"][1]["status"], "pending");

        let msg = |t: &str| codex_events(&json!({ "type": "item.completed", "item": { "id": "m", "type": "agent_message", "text": t } }));
        assert_eq!(msg(" Done. ")[0]["text"], "Done.");
        assert!(msg("  ").is_empty());
        assert!(codex_events(&json!({ "type": "item.started", "item": { "id": "m", "type": "agent_message", "text": "x" } })).is_empty());
        assert!(codex_events(&json!({ "type": "item.completed", "item": { "id": "r", "type": "reasoning", "text": "x" } })).is_empty());
        assert!(codex_events(&json!({ "type": "turn.started" })).is_empty());

        let mcp = codex_events(&json!({ "type": "item.completed", "item": { "id": "c", "type": "mcp_tool_call", "server": "docs", "tool": "search", "arguments": { "q": 1 }, "status": "completed", "result": { "content": [{ "type": "text", "text": "hit" }] } } }));
        assert_eq!(mcp[0]["name"], "mcp__docs__search");
        assert_eq!(mcp[1]["text"], "hit");
    }

    #[test]
    fn terminal_line_resumes_and_keeps_out_odd_ids() {
        assert_eq!(terminal_line("C:\\b\\claude.exe", "default", "default", None), "\"C:\\b\\claude.exe\"");
        assert_eq!(terminal_line("claude.exe", "opus", "plan", Some("1f2e-AB")), "\"claude.exe\" --model opus --permission-mode plan --resume 1f2e-AB");
        assert_eq!(terminal_line("codex.cmd", "codex", "plan", Some("abc")), "\"codex.cmd\" resume abc -s read-only");
        assert_eq!(terminal_line("codex.cmd", "codex", "acceptEdits", None), "\"codex.cmd\"");
        assert_eq!(terminal_line("claude.exe", "default", "default", Some("a & calc")), "\"claude.exe\"");
        assert!(check("codex", "plan").is_ok() && check("gpt", "plan").is_err() && check("opus", "bypassPermissions").is_err());
    }
}

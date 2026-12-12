//! Knowledge store: folders the user points Nebula at (Settings > Knowledge). The agent gets two
//! tools: `search_knowledge` (keyword search over the text of the files in those folders) and
//! `read_knowledge` (the text of one found file). Text files, Word (.docx) and PDF are read; the
//! extracted text is cached in memory by path and modified time. Nothing leaves the PC except what
//! the agent quotes from the results in its work.

use crate::strings;
use reach_core::{config, ActResult};
use serde_json::{json, Map, Value};
use std::collections::HashMap;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::SystemTime;
use tauri::Emitter;

const TEXT: &[&str] = &["txt", "md", "markdown", "csv", "tsv", "json", "log", "html", "htm", "xml", "rtf", "ini", "yaml", "yml"];
const MAX_FILES: usize = 5000;
const MAX_BYTES: u64 = 25 * 1024 * 1024;
const READ_CHARS: usize = 8000;

static CACHE: Mutex<Option<HashMap<PathBuf, (SystemTime, String)>>> = Mutex::new(None);

fn path() -> PathBuf { config::home().join("knowledge.json") }

pub fn folders() -> Vec<String> {
    std::fs::read_to_string(path()).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default()
}

fn save(f: &[String]) -> Result<(), String> {
    std::fs::write(path(), serde_json::to_string_pretty(f).unwrap_or_default()).map_err(|e| e.to_string())?;
    if let Some(a) = crate::APP.get() { let _ = a.emit("knowledge", f); }
    Ok(())
}

pub fn readable(p: &Path) -> bool {
    let ext = p.extension().map(|e| e.to_string_lossy().to_lowercase()).unwrap_or_default();
    TEXT.contains(&ext.as_str()) || ext == "docx" || ext == "pdf"
}

/// Every readable file in the folders (skipping hidden ones), up to MAX_FILES.
fn files(folders: &[String]) -> Vec<PathBuf> {
    let mut out = Vec::new();
    let mut stack: Vec<PathBuf> = folders.iter().map(PathBuf::from).collect();
    while let Some(d) = stack.pop() {
        let Ok(rd) = std::fs::read_dir(&d) else { continue };
        for e in rd.flatten() {
            let p = e.path();
            if e.file_name().to_string_lossy().starts_with('.') { continue; }
            match e.file_type() {
                Ok(t) if t.is_dir() => stack.push(p),
                Ok(t) if t.is_file() && readable(&p) && e.metadata().map(|m| m.len() <= MAX_BYTES).unwrap_or(false) => {
                    out.push(p);
                    if out.len() >= MAX_FILES { return out; }
                }
                _ => {}
            }
        }
    }
    out
}

/// The words inside a .docx (its document.xml, paragraph breaks kept).
fn docx_text(p: &Path) -> Option<String> {
    let mut z = zip::ZipArchive::new(std::fs::File::open(p).ok()?).ok()?;
    let mut xml = String::new();
    z.by_name("word/document.xml").ok()?.read_to_string(&mut xml).ok()?;
    let xml = xml.replace("</w:p>", "\n").replace("<w:tab/>", "\t");
    Some(strip_tags(&xml))
}

fn strip_tags(s: &str) -> String {
    let mut out = String::with_capacity(s.len() / 2);
    let mut inside = false;
    for c in s.chars() {
        match c { '<' => inside = true, '>' => inside = false, _ if !inside => out.push(c), _ => {} }
    }
    out.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", "\"").replace("&apos;", "'")
}

/// A file's text (cached by modified time). Empty when it can't be read.
pub fn text_of(p: &Path) -> String { text(p) }
fn text(p: &Path) -> String {
    let mtime = std::fs::metadata(p).and_then(|m| m.modified()).unwrap_or(SystemTime::UNIX_EPOCH);
    if let Some((t, s)) = CACHE.lock().unwrap_or_else(|e| e.into_inner()).get_or_insert_with(HashMap::new).get(p) {
        if *t == mtime { return s.clone(); }
    }
    let ext = p.extension().map(|e| e.to_string_lossy().to_lowercase()).unwrap_or_default();
    let s = match ext.as_str() {
        "docx" => docx_text(p).unwrap_or_default(),
        "pdf" => std::panic::catch_unwind(|| pdf_extract::extract_text(p).ok()).ok().flatten().unwrap_or_default(),
        "html" | "htm" | "xml" => std::fs::read(p).map(|b| strip_tags(&String::from_utf8_lossy(&b))).unwrap_or_default(),
        _ => std::fs::read(p).map(|b| String::from_utf8_lossy(&b).into_owned()).unwrap_or_default(),
    };
    CACHE.lock().unwrap_or_else(|e| e.into_inner()).get_or_insert_with(HashMap::new).insert(p.to_path_buf(), (mtime, s.clone()));
    s
}

fn words(q: &str) -> Vec<String> {
    q.to_lowercase().split(|c: char| !c.is_alphanumeric()).filter(|w| w.len() >= 3).map(str::to_string).collect()
}

/// Best matches for `query`: (path, score, snippet around the first hit). Score counts each word's
/// hits (capped) plus a bonus for words in the file name, so a file matching more words ranks higher.
pub fn search(folders: &[String], query: &str, limit: usize) -> Vec<(PathBuf, usize, String)> {
    let ws = words(query);
    if ws.is_empty() { return Vec::new(); }
    let mut hits: Vec<(PathBuf, usize, String)> = files(folders).into_iter().filter_map(|p| {
        let t = text(&p);
        let low = t.to_lowercase();
        let name = p.file_name().map(|n| n.to_string_lossy().to_lowercase()).unwrap_or_default();
        let mut score = 0;
        for w in &ws {
            let n = low.matches(w.as_str()).count().min(20);
            score += if n > 0 { 10 + n } else { 0 } + if name.contains(w.as_str()) { 15 } else { 0 };
        }
        if score == 0 { return None; }
        let at = ws.iter().filter_map(|w| low.find(w.as_str())).min().unwrap_or(0);
        // snippet on char boundaries: the byte offset comes from the lowercase copy, so map by chars
        let start_char = low[..at.min(low.len())].chars().count().saturating_sub(120);
        let snippet: String = t.chars().skip(start_char).take(320).collect::<String>().split_whitespace().collect::<Vec<_>>().join(" ");
        Some((p, score, snippet))
    }).collect();
    hits.sort_by(|a, b| b.1.cmp(&a.1));
    hits.truncate(limit);
    hits
}

/// Only files inside the user's folders may be read.
fn allowed(folders: &[String], p: &Path) -> bool {
    let Ok(p) = p.canonicalize() else { return false };
    folders.iter().filter_map(|f| PathBuf::from(f).canonicalize().ok()).any(|f| p.starts_with(f))
}

pub fn tools() -> Vec<Value> {
    vec![
        json!({ "name": "search_knowledge", "description": "Search the user's own documents (the folders they added in Nebula's Settings > Knowledge: notes, Word files, PDFs, text) by keywords. Use it when the task is about their own information: notes, documents, records, plans, recipes, manuals. Returns the best-matching files with a snippet each; then read_knowledge a file for its full text.",
            "inputSchema": { "type": "object", "properties": { "query": { "type": "string", "description": "Keywords, e.g. invoice northwind march" } }, "required": ["query"] } }),
        json!({ "name": "read_knowledge", "description": "Read the text of one file from search_knowledge's results, 8000 characters at a time.",
            "inputSchema": { "type": "object", "properties": {
                "path": { "type": "string", "description": "The file path exactly as search_knowledge gave it" },
                "offset": { "type": "integer", "description": "Character to start from, for the next part of a long file (default 0)" } }, "required": ["path"] } }),
    ]
}

/// The agent's knowledge calls (from brain::gate); None for every other tool.
pub fn tool(name: &str, args: &Map<String, Value>) -> Option<ActResult> {
    let s = |k: &str| args.get(k).and_then(|v| v.as_str()).unwrap_or("").to_string();
    match name {
        "search_knowledge" => Some({
            let f = folders();
            if f.is_empty() { return Some(ActResult::say(strings::KNOWLEDGE_NONE)); }
            let found = search(&f, &s("query"), 8);
            if found.is_empty() { ActResult::say(strings::KNOWLEDGE_NO_MATCH) } else {
                ActResult::say(found.iter().map(|(p, _, snip)| format!("{}\n  {snip}", p.display())).collect::<Vec<_>>().join("\n\n"))
            }
        }),
        "read_knowledge" => Some({
            let p = PathBuf::from(s("path"));
            if !allowed(&folders(), &p) || !readable(&p) { return Some(ActResult::fail(strings::KNOWLEDGE_NOT_ALLOWED)); }
            let off = args.get("offset").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
            let t = text(&p);
            let total = t.chars().count();
            let part: String = t.chars().skip(off).take(READ_CHARS).collect();
            let more = if off + READ_CHARS < total { format!("\n\n[{} of {total} characters; read_knowledge with offset {} for more]", off + READ_CHARS, off + READ_CHARS) } else { String::new() };
            ActResult::say(format!("{part}{more}"))
        }),
        _ => None,
    }
}

#[tauri::command]
pub fn get_knowledge() -> Value { json!({ "folders": folders() }) }

#[tauri::command]
pub fn add_knowledge(folder: String) -> Result<(), String> {
    let p = PathBuf::from(folder.trim().trim_matches('"'));
    if !p.is_dir() { return Err(strings::KNOWLEDGE_NOT_FOLDER.into()); }
    let p = p.canonicalize().map_err(|e| e.to_string())?.to_string_lossy().trim_start_matches(r"\\?\").to_string();
    let mut f = folders();
    if !f.iter().any(|x| x.eq_ignore_ascii_case(&p)) { f.push(p); }
    save(&f)
}

#[tauri::command]
pub fn remove_knowledge(folder: String) -> Result<(), String> {
    let mut f = folders();
    f.retain(|x| x != &folder);
    save(&f)
}

/// Explorer's folder picker (the classic one PowerShell offers), so nobody has to type a path.
#[tauri::command]
pub async fn pick_folder() -> Option<String> {
    tauri::async_runtime::spawn_blocking(|| {
        use std::os::windows::process::CommandExt;
        let script = "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.FolderBrowserDialog; \
                      $d.Description = 'Choose a folder'; if ($d.ShowDialog() -eq 'OK') { $d.SelectedPath }";
        let out = std::process::Command::new("powershell.exe").args(["-NoProfile", "-STA", "-Command", script])
            .creation_flags(0x0800_0000).output().ok()?;
        let s = String::from_utf8_lossy(&out.stdout).trim().to_string();
        (!s.is_empty()).then_some(s)
    }).await.ok().flatten()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn searches_and_reads_only_inside_folders() {
        let home = std::env::temp_dir().join(format!("nebula-kb-{}", std::process::id()));
        let docs = home.join("docs");
        std::fs::create_dir_all(docs.join("sub")).unwrap();
        std::fs::write(docs.join("invoices.md"), "Northwind invoice 1042: 850 EUR, due March 3.").unwrap();
        std::fs::write(docs.join("sub").join("recipes.txt"), "Pancakes: flour, eggs, milk.").unwrap();
        std::fs::write(home.join("secret.txt"), "not in a knowledge folder").unwrap();
        let f = vec![docs.display().to_string()];
        let r = search(&f, "northwind invoice", 5);
        assert_eq!(r.len(), 1);
        assert!(r[0].0.ends_with("invoices.md") && r[0].2.contains("850 EUR"));
        assert!(search(&f, "pancakes", 5)[0].0.ends_with("recipes.txt"));
        assert!(allowed(&f, &docs.join("invoices.md")));
        assert!(!allowed(&f, &home.join("secret.txt")));
        assert_eq!(strip_tags("<w:p><w:t>Hi &amp; bye</w:t></w:p>"), "Hi & bye");
        let _ = std::fs::remove_dir_all(&home);
    }
}

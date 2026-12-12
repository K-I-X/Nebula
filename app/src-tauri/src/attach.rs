//! Files attached to a message, as in ChatGPT: text, Word and PDF files go into the message as text
//! (the agent has no file tools of its own); pictures go to the agent as images (Claude image blocks,
//! Codex --image). Pasted pictures are saved under <home>\attachments first.

use crate::strings;
use reach_core::{config, util};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};

const IMAGES: [&str; 5] = ["png", "jpg", "jpeg", "gif", "webp"];
const MAX_IMAGE: u64 = 5 * 1024 * 1024; // Claude's limit per picture
const MAX_TEXT: usize = 40_000; // characters per file
const MAX_FILES: usize = 10;

pub fn is_image(p: &Path) -> bool { IMAGES.contains(&ext(p).as_str()) }
fn ext(p: &Path) -> String { p.extension().map(|e| e.to_string_lossy().to_lowercase()).unwrap_or_default() }
fn name(p: &Path) -> String { p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default() }

/// The attached files' text, for the message, and the pictures to send as images.
pub fn read(files: &[String]) -> Result<(String, Vec<PathBuf>), String> {
    if files.len() > MAX_FILES { return Err(strings::attach_too_many(MAX_FILES)); }
    let (mut block, mut images) = (String::new(), Vec::new());
    for f in files {
        let p = PathBuf::from(f);
        let n = name(&p);
        let size = std::fs::metadata(&p).ok().filter(|m| m.is_file()).map(|m| m.len()).ok_or_else(|| strings::attach_missing(&n))?;
        if is_image(&p) {
            if size > MAX_IMAGE { return Err(strings::attach_too_big(&n)); }
            block.push_str(&format!("<image name=\"{n}\"> (sent with this message as a picture)\n"));
            images.push(p);
        } else if crate::knowledge::readable(&p) {
            let t = crate::knowledge::text_of(&p);
            if t.trim().is_empty() { return Err(strings::attach_empty(&n)); }
            block.push_str(&format!("<file name=\"{n}\">\n{}\n</file>\n", util::clip(t.trim(), MAX_TEXT)));
        } else {
            return Err(strings::attach_unreadable(&n));
        }
    }
    Ok((block, images))
}

/// A user message for Claude's stream-json input: the pictures first, then the text.
pub fn claude_content(text: &str, images: &[PathBuf]) -> Value {
    if images.is_empty() { return json!(text); }
    let mut c: Vec<Value> = images.iter().filter_map(|p| {
        let media = match ext(p).as_str() { "jpg" | "jpeg" => "image/jpeg", "gif" => "image/gif", "webp" => "image/webp", _ => "image/png" };
        std::fs::read(p).ok().map(|b| json!({ "type": "image", "source": { "type": "base64", "media_type": media, "data": util::base64(&b) } }))
    }).collect();
    c.push(json!({ "type": "text", "text": text }));
    Value::Array(c)
}

/// What a pasted picture's bytes are: "png" or "jpg", by their first bytes.
pub fn picture_kind(b: &[u8]) -> Option<&'static str> {
    if b.starts_with(b"\x89PNG\r\n\x1a\n") { Some("png") } else if b.starts_with(&[0xFF, 0xD8, 0xFF]) { Some("jpg") } else { None }
}

/// A picture pasted into the task box (raw bytes): saved, and its path returned to attach.
#[tauri::command]
pub fn save_paste(request: tauri::ipc::Request) -> Result<String, String> {
    let tauri::ipc::InvokeBody::Raw(b) = request.body() else { return Err(strings::VALUE_NOT_ALLOWED.into()) };
    let kind = picture_kind(b).ok_or(strings::ATTACH_PASTE_KIND)?;
    if b.len() as u64 > MAX_IMAGE { return Err(strings::attach_too_big("pasted picture")); }
    let dir = config::home().join("attachments");
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let f = dir.join(format!("pasted-{}.{kind}", util::now_iso().replace([':', '-'], "").replace('T', "-").replace('.', "")));
    std::fs::write(&f, b).map_err(|e| e.to_string())?;
    Ok(f.display().to_string())
}

/// The paperclip: Windows' Open dialog, several files at once.
#[tauri::command]
pub async fn pick_files() -> Vec<String> {
    tauri::async_runtime::spawn_blocking(|| {
        use std::os::windows::process::CommandExt;
        let script = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms; \
                      $d = New-Object System.Windows.Forms.OpenFileDialog; $d.Multiselect = $true; $d.Title = 'Attach files'; \
                      $d.Filter = 'Pictures, text, Word and PDF|*.png;*.jpg;*.jpeg;*.gif;*.webp;*.txt;*.md;*.csv;*.json;*.log;*.docx;*.pdf;*.html;*.xml;*.py;*.js;*.ts;*.rs;*.cs;*.ps1|All files|*.*'; \
                      if ($d.ShowDialog() -eq 'OK') { $d.FileNames }";
        let out = std::process::Command::new("powershell.exe").args(["-NoProfile", "-STA", "-Command", script]).creation_flags(0x0800_0000).output().ok();
        out.map(|o| String::from_utf8_lossy(&o.stdout).lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty()).collect()).unwrap_or_default()
    }).await.unwrap_or_default()
}

#[cfg(test)]
mod tests {
    #[test]
    fn pasted_pictures_are_known_by_their_bytes() {
        assert_eq!(super::picture_kind(b"\x89PNG\r\n\x1a\nrest"), Some("png"));
        assert_eq!(super::picture_kind(&[0xFF, 0xD8, 0xFF, 0xE0]), Some("jpg"));
        assert_eq!(super::picture_kind(b"MZ\x90\x00"), None);
    }

    #[test]
    fn claude_gets_pictures_before_the_text() {
        assert_eq!(super::claude_content("hi", &[]), serde_json::json!("hi"));
    }
}

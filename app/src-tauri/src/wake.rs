//! Wake word: "Hey Nebula" (or "OK Nebula") starts listening, like Ctrl+Alt+Space. Windows' own
//! offline speech recognizer (System.Speech, through PowerShell) listens for only those phrases;
//! no audio is recorded or sent anywhere. Off by default (Settings > Jarvis), because it keeps the
//! microphone open. Ignored while Nebula itself is speaking.

use reach_core::config;
use serde_json::{json, Value};
use std::io::BufRead;
use std::os::windows::process::CommandExt;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::Emitter;

static CHILD: Mutex<Option<Child>> = Mutex::new(None);
static ERROR: Mutex<String> = Mutex::new(String::new());

/// An English recognizer, three phrases, and a line on stdout for each confident match.
const SCRIPT: &str = r#"
$ErrorActionPreference = 'Stop'
try {
Add-Type -AssemblyName System.Speech
$info = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object { $_.Culture.TwoLetterISOLanguageName -eq 'en' } | Select-Object -First 1
if (-not $info) { [Console]::Out.WriteLine('NORECOGNIZER'); exit 2 }
$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($info)
$r.SetInputToDefaultAudioDevice()
$c = New-Object System.Speech.Recognition.Choices
$c.Add([string[]]@('hey nebula', 'okay nebula', 'ok nebula'))
$gb = New-Object System.Speech.Recognition.GrammarBuilder
$gb.Culture = $info.Culture
$gb.Append($c)
$r.LoadGrammar((New-Object System.Speech.Recognition.Grammar($gb)))
[Console]::Out.WriteLine('READY'); [Console]::Out.Flush()
while ($true) {
  $res = $r.Recognize([TimeSpan]::FromSeconds(30))
  if ($res -and $res.Confidence -ge 0.7) { [Console]::Out.WriteLine('WAKE'); [Console]::Out.Flush() }
}
} catch { [Console]::Out.WriteLine('ERROR ' + ($_.Exception.Message -replace '\s+', ' ')); [Console]::Out.Flush(); exit 1 }
"#;

/// PowerShell's -EncodedCommand form (Base64 of UTF-16LE): a multi-line script passed as one
/// argument can be mangled on its way through the command line; this can't, and execution
/// policy doesn't apply to it.
fn encoded(script: &str) -> String {
    const B: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let bytes: Vec<u8> = script.encode_utf16().flat_map(u16::to_le_bytes).collect();
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for c in bytes.chunks(3) {
        let n = (c[0] as u32) << 16 | (*c.get(1).unwrap_or(&0) as u32) << 8 | *c.get(2).unwrap_or(&0) as u32;
        for i in 0..4 { out.push(if i <= c.len() { B[(n >> (18 - 6 * i) & 63) as usize] as char } else { '=' }); }
    }
    out
}

fn set_error(e: &str) {
    *ERROR.lock().unwrap() = e.to_string();
    if let Some(a) = crate::APP.get() { let _ = a.emit("wake", state()); }
}

fn spawn() -> Result<(), String> {
    let mut child = Command::new("powershell.exe").args(["-NoProfile", "-NonInteractive", "-EncodedCommand", &encoded(SCRIPT)])
        .stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null()).creation_flags(0x0800_0000)
        .spawn().map_err(|e| e.to_string())?;
    let out = child.stdout.take().ok_or("no stdout")?;
    let pid = child.id();
    *CHILD.lock().unwrap() = Some(child);
    set_error("");
    std::thread::Builder::new().name("nebula-wake".into()).spawn(move || {
        for line in std::io::BufReader::new(out).lines().map_while(Result::ok) {
            match line.trim() {
                "WAKE" if !crate::voice::speaking() => crate::jarvis_listen(),
                "NORECOGNIZER" => set_error(crate::strings::WAKE_NO_RECOGNIZER),
                l if l.starts_with("ERROR ") => {
                    config::log(&format!("wake: {l}"));
                    let m = l.to_ascii_lowercase();
                    set_error(&if m.contains("audio") || m.contains("microphone") || m.contains("device") { crate::strings::WAKE_NO_MIC.to_string() }
                        else { format!("{}{}", crate::strings::WAKE_FAILED, &l[6..]) });
                }
                _ => {}
            }
        }
        // the listener ended: by Stop (nothing to do), or on its own (say so, unless it already did)
        let mine = CHILD.lock().unwrap().as_ref().is_some_and(|c| c.id() == pid);
        if mine {
            *CHILD.lock().unwrap() = None;
            if ERROR.lock().unwrap().is_empty() { set_error(crate::strings::WAKE_STOPPED); }
        }
    }).map_err(|e| e.to_string())?;
    Ok(())
}

fn stop() {
    if let Some(mut c) = CHILD.lock().unwrap().take() { let _ = c.kill(); }
}

fn state() -> Value {
    json!({ "on": config::get().wake, "listening": CHILD.lock().unwrap().is_some(), "error": ERROR.lock().unwrap().clone() })
}

/// At app start: back on if it was on.
pub fn init() { if config::get().wake { if let Err(e) = spawn() { set_error(&e); } } }

#[tauri::command]
pub fn wake_state() -> Value { state() }

#[tauri::command]
pub fn set_wake(on: bool) -> Result<Value, String> {
    stop();
    config::update(|c| c.wake = on);
    if on { spawn()?; } else { *ERROR.lock().unwrap() = String::new(); }
    Ok(state())
}

#[cfg(test)]
mod tests {
    #[test]
    fn encodes_like_powershell_expects() {
        // [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes('a')) etc.
        assert_eq!(super::encoded("a"), "YQA=");
        assert_eq!(super::encoded("ab"), "YQBiAA==");
        assert_eq!(super::encoded("abc"), "YQBiAGMA");
        assert_eq!(super::encoded("é\n"), "6QAKAA==");
    }
}

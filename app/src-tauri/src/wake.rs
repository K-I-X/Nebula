//! Nebula's microphone, inside the app: Unmute and Windows' own offline speech recognizer
//! (System.Speech, through PowerShell) listens; each sentence it hears becomes a command, as if
//! typed into the Jarvis command bar ("Hey Nebula" in front is optional). Mute closes the
//! microphone. No audio is recorded or sent anywhere. Muted by default; what it hears while Nebula
//! itself is speaking is ignored. (The setting is still called `wake` in the config.)

use reach_core::config;
use serde_json::{json, Value};
use std::io::BufRead;
use std::os::windows::process::CommandExt;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::Emitter;

static CHILD: Mutex<Option<Child>> = Mutex::new(None);
static ERROR: Mutex<String> = Mutex::new(String::new());

/// An English recognizer with free dictation plus the wake phrases; a line on stdout for each
/// confident result: WAKE for a bare "Hey Nebula", HEARD <text> for anything else.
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
$g = New-Object System.Speech.Recognition.Grammar($gb)
$g.Name = 'wake'
$r.LoadGrammar($g)
$d = New-Object System.Speech.Recognition.DictationGrammar
$d.Name = 'say'
$r.LoadGrammar($d)
[Console]::Out.WriteLine('READY'); [Console]::Out.Flush()
while ($true) {
  $res = $r.Recognize([TimeSpan]::FromSeconds(30))
  if (-not $res) { continue }
  if ($res.Grammar.Name -eq 'wake') { if ($res.Confidence -ge 0.7) { [Console]::Out.WriteLine('WAKE') } }
  elseif ($res.Confidence -ge 0.4) { [Console]::Out.WriteLine('HEARD ' + ($res.Text -replace '\s+', ' ')) }
  [Console]::Out.Flush()
}
} catch { [Console]::Out.WriteLine('ERROR ' + ($_.Exception.Message -replace '\s+', ' ')); [Console]::Out.Flush(); exit 1 }
"#;

/// PowerShell's -EncodedCommand form (Base64 of UTF-16LE): a multi-line script passed as one
/// argument can be mangled on its way through the command line; this can't, and execution
/// policy doesn't apply to it.
fn encoded(script: &str) -> String {
    b64(&script.encode_utf16().flat_map(u16::to_le_bytes).collect::<Vec<u8>>())
}

/// Standard Base64 with padding.
pub fn b64(bytes: &[u8]) -> String {
    const B: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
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
                _ if crate::voice::echo() => {} // Nebula hearing itself
                "WAKE" => crate::jarvis_listen(),
                l if l.starts_with("HEARD ") => if let Some(c) = command(&l[6..]) {
                    if let Some(a) = crate::APP.get() { let _ = a.emit("heard", c); } // main acts on it; the Dot shows it
                },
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

/// A heard sentence as a command: "Hey Nebula" / "Nebula" in front dropped, trailing punctuation
/// too. Fewer than two words is noise the recognizer guessed at, except a few answers ("stop", "yes", "no").
pub fn command(heard: &str) -> Option<String> {
    let t = heard.trim().trim_end_matches(|c: char| c.is_ascii_punctuation());
    let low = t.to_ascii_lowercase(); // same byte length as t, so its prefix lengths index t
    let mut rest = t;
    for p in ["hey nebula", "okay nebula", "ok nebula", "nebula"] {
        if low.starts_with(p) && !low[p.len()..].starts_with(|c: char| c.is_alphanumeric()) {
            rest = t[p.len()..].trim_start_matches(|c: char| c == ',' || c.is_whitespace());
            break;
        }
    }
    // single words: the ones that answer something (stop a task, yes / no to an approval, hang up)
    const WORDS: [&str; 9] = ["stop", "yes", "yeah", "yep", "no", "nope", "approve", "deny", "goodbye"];
    (rest.split_whitespace().count() >= 2 || WORDS.iter().any(|w| rest.eq_ignore_ascii_case(w))).then(|| rest.to_string())
}

/// Ctrl+Alt+Space: mute or unmute.
pub fn toggle() {
    let on = !config::get().wake;
    if let Err(e) = set_wake(on) { set_error(&e); }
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
    if let Some(a) = crate::APP.get() { let _ = a.emit("wake", state()); }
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

    #[test]
    fn heard_sentences_become_commands() {
        use super::command;
        assert_eq!(command("Hey Nebula, open notepad."), Some("open notepad".into()));
        assert_eq!(command("nebula what time is it?"), Some("what time is it".into()));
        assert_eq!(command("open the downloads folder"), Some("open the downloads folder".into()));
        assert_eq!(command("Stop"), Some("Stop".into()));
        assert_eq!(command("Yes."), Some("Yes".into()));
        assert_eq!(command("nebula no"), Some("no".into()));
        assert_eq!(command("the"), None);
        assert_eq!(command("Hey Nebula"), None);
        assert_eq!(command("nebulas are clouds of gas"), Some("nebulas are clouds of gas".into()));
        assert_eq!(command("é ö"), Some("é ö".into()));
    }
}

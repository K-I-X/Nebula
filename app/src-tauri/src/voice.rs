//! Jarvis mode's voice: Piper (open-source text to speech, runs on this PC) with the British
//! "Alan" voice, instead of Windows' own voices. Both are downloaded once from Piper's GitHub
//! releases into <home>/voice, checked against the SHA-256 below, then everything runs offline.
//! Speech plays through PlaySound, so nothing else is installed.

use crate::strings;
use reach_core::config;
use sha2::{Digest, Sha256};
use std::io::{Read, Write};
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::Mutex;

/// (url, sha256, file name). Pinned: a different file is refused.
const ENGINE: (&str, &str, &str) = ("https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip",
    "f3c58906402b24f3a96d92145f58acba6d86c9b5db896d207f78dc80811efcea", "piper_windows_amd64.zip");
const VOICE: (&str, &str, &str) = ("https://github.com/rhasspy/piper/releases/download/v0.0.2/voice-en-gb-alan-low.tar.gz",
    "526eeeeccb26206dc92de5965615803b5bf88df059f46372caa4a9fa12d76a32", "voice-en-gb-alan-low.tar.gz");
const MODEL: &str = "en-gb-alan-low.onnx";
const NO_WINDOW: u32 = 0x0800_0000;

/// One download or synthesis at a time; the WAV that is playing stays alive here.
static BUSY: Mutex<()> = Mutex::new(());
static PLAYING: Mutex<Vec<u8>> = Mutex::new(Vec::new());

fn dir() -> PathBuf { config::path("voice") }
fn exe() -> PathBuf { dir().join("piper").join("piper.exe") }
fn model() -> PathBuf { dir().join(MODEL) }
fn ready() -> bool { exe().is_file() && model().is_file() && dir().join(format!("{MODEL}.json")).is_file() }

/// Download `url` to `to`, hashing as it goes; a wrong hash deletes the file.
fn fetch((url, sha, _): (&str, &str, &str), to: &Path) -> Result<(), String> {
    let r = crate::update::agent(url).get(url).call().map_err(|e| format!("{}{e}", strings::VOICE_DOWNLOAD_FAILED))?;
    let (mut body, mut f, mut h) = (r.into_reader(), std::fs::File::create(to).map_err(|e| e.to_string())?, Sha256::new());
    let mut buf = vec![0u8; 64 * 1024];
    loop {
        let n = body.read(&mut buf).map_err(|e| format!("{}{e}", strings::VOICE_DOWNLOAD_FAILED))?;
        if n == 0 { break; }
        h.update(&buf[..n]);
        f.write_all(&buf[..n]).map_err(|e| e.to_string())?;
    }
    drop(f);
    if format!("{:x}", h.finalize()) != sha {
        let _ = std::fs::remove_file(to);
        return Err(strings::VOICE_BAD_FILE.into());
    }
    Ok(())
}

fn run(cmd: &mut Command) -> Result<(), String> {
    let out = cmd.creation_flags(NO_WINDOW).output().map_err(|e| e.to_string())?;
    if out.status.success() { Ok(()) } else { Err(String::from_utf8_lossy(&out.stderr).trim().to_string()) }
}

/// First use: fetch the engine and the voice, check them, unpack with Windows' own tools.
fn install() -> Result<(), String> {
    let d = dir();
    std::fs::create_dir_all(&d).map_err(|e| e.to_string())?;
    let sys = PathBuf::from(std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into())).join("System32");
    let (zip, tgz) = (d.join(ENGINE.2), d.join(VOICE.2));
    fetch(ENGINE, &zip)?;
    run(Command::new(sys.join(r"WindowsPowerShell\v1.0\powershell.exe")).args(["-NoProfile", "-NonInteractive", "-Command",
        "Expand-Archive -LiteralPath $args[0] -DestinationPath $args[1] -Force"]).arg(&zip).arg(&d))?;
    fetch(VOICE, &tgz)?;
    run(Command::new(sys.join("tar.exe")).arg("-xzf").arg(&tgz).arg("-C").arg(&d))?;
    let _ = std::fs::remove_file(zip);
    let _ = std::fs::remove_file(tgz);
    if ready() { Ok(()) } else { Err(strings::VOICE_BAD_FILE.into()) }
}

/// Text to a WAV with Piper.
fn synth(text: &str) -> Result<Vec<u8>, String> {
    let wav = dir().join("say.wav");
    let mut child = Command::new(exe()).current_dir(dir().join("piper")).creation_flags(NO_WINDOW)
        .arg("--model").arg(model()).arg("--output_file").arg(&wav)
        .stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::null()).spawn().map_err(|e| e.to_string())?;
    child.stdin.take().ok_or("no stdin")?.write_all(text.as_bytes()).map_err(|e| e.to_string())?;
    if !child.wait().map_err(|e| e.to_string())?.success() { return Err(strings::VOICE_FAILED.into()); }
    std::fs::read(&wav).map_err(|e| e.to_string())
}

fn stop() {
    use windows::Win32::Media::Audio::{PlaySoundW, SND_PURGE};
    unsafe { let _ = PlaySoundW(windows::core::PCWSTR::null(), None, SND_PURGE); }
}

fn play(wav: Vec<u8>) {
    use windows::Win32::Media::Audio::{PlaySoundW, SND_ASYNC, SND_MEMORY, SND_NODEFAULT};
    let mut cur = PLAYING.lock().unwrap_or_else(|e| e.into_inner());
    stop(); // the old buffer must not be freed while it plays
    *cur = wav;
    unsafe { let _ = PlaySoundW(windows::core::PCWSTR(cur.as_ptr() as _), None, SND_MEMORY | SND_ASYNC | SND_NODEFAULT); }
}

/// Say `text` in the Jarvis voice (downloads it the first time). Cuts off what was playing.
#[tauri::command]
pub async fn speak(text: String) -> Result<(), String> {
    let text = text.replace(['\r', '\n'], " ").trim().chars().take(600).collect::<String>();
    if text.is_empty() { return Ok(()); }
    tauri::async_runtime::spawn_blocking(move || {
        let _one = BUSY.lock().unwrap_or_else(|e| e.into_inner());
        if !ready() { install().map_err(|e| { config::log(&format!("voice install: {e}")); e })?; }
        let wav = synth(&text).map_err(|e| { config::log(&format!("voice: {e}")); e })?;
        play(wav);
        Ok(())
    }).await.map_err(|e| e.to_string())?
}

#[tauri::command]
pub fn hush() { stop(); }

/// "ready" once the voice is on this PC, else "missing" (the first speak downloads it).
#[tauri::command]
pub fn voice_state() -> &'static str { if ready() { "ready" } else { "missing" } }

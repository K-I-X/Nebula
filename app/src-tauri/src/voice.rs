//! Jarvis mode's voice: Piper (open-source text to speech, runs on this PC) with the British
//! "Alan" voice (medium quality), instead of Windows' own voices. The engine comes from Piper's
//! GitHub release and the voice from Piper's Hugging Face repo, once, into <home>/voice; each file
//! is checked against the SHA-256 below, then everything runs offline.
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
const VOICE: [(&str, &str, &str); 2] = [
    ("https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/alan/medium/en_GB-alan-medium.onnx",
     "0a309668932205e762801f1efc2736cd4b0120329622adf62be09e56339d3330", "en_GB-alan-medium.onnx"),
    ("https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/alan/medium/en_GB-alan-medium.onnx.json",
     "c0f0d124e5895c00e7c03b35dcc8287f319a6998a365b182deb5c8e752ee8c1e", "en_GB-alan-medium.onnx.json"),
];
const MODEL: &str = "en_GB-alan-medium.onnx";
const NO_WINDOW: u32 = 0x0800_0000;

/// One download or synthesis at a time; the WAV that is playing stays alive here.
static BUSY: Mutex<()> = Mutex::new(());
static PLAYING: Mutex<Vec<u8>> = Mutex::new(Vec::new());
static SPEAKING_UNTIL: Mutex<Option<std::time::Instant>> = Mutex::new(None);

/// Nebula's voice is playing or just stopped: the microphone may still be hearing it.
pub fn echo() -> bool {
    SPEAKING_UNTIL.lock().unwrap_or_else(|e| e.into_inner()).is_some_and(|t| t + std::time::Duration::from_millis(1500) > std::time::Instant::now())
}

/// A 16-bit PCM WAV's length from its header (Piper writes plain 44-byte headers).
fn wav_secs(wav: &[u8]) -> f64 {
    if wav.len() < 44 { return 0.0; }
    let n = |i: usize, k: usize| wav[i..i + k].iter().rev().fold(0u64, |a, b| a << 8 | *b as u64);
    let bytes_per_sec = n(28, 4).max(1);
    (wav.len() as f64 - 44.0) / bytes_per_sec as f64
}

fn dir() -> PathBuf { config::path("voice") }
fn exe() -> PathBuf { dir().join("piper").join("piper.exe") }
fn model() -> PathBuf { dir().join(MODEL) }
fn ready() -> bool { exe().is_file() && model().is_file() && dir().join(format!("{MODEL}.json")).is_file() }

/// Download `url` to `to`, hashing as it goes. It lands in `to.part` and only becomes `to` when the
/// hash matches, so an interrupted or wrong download is never taken for the real file.
pub(crate) fn fetch((url, sha, _): (&str, &str, &str), to: &Path) -> Result<(), String> { fetch_as((url, sha, ""), to, (strings::VOICE_DOWNLOAD_FAILED, strings::VOICE_BAD_FILE)) }

/// `fetch`, with the messages for a failed download and a wrong file.
pub(crate) fn fetch_as((url, sha, _): (&str, &str, &str), to: &Path, (failed, bad): (&str, &str)) -> Result<(), String> {
    let part = PathBuf::from(format!("{}.part", to.display()));
    let got = (|| {
        let r = crate::update::agent(url).get(url).call().map_err(|e| format!("{failed}{e}"))?;
        let (mut body, mut f, mut h) = (r.into_reader(), std::fs::File::create(&part).map_err(|e| e.to_string())?, Sha256::new());
        let mut buf = vec![0u8; 64 * 1024];
        loop {
            let n = body.read(&mut buf).map_err(|e| format!("{failed}{e}"))?;
            if n == 0 { break; }
            h.update(&buf[..n]);
            f.write_all(&buf[..n]).map_err(|e| e.to_string())?;
        }
        if format!("{:x}", h.finalize()) != sha { return Err(bad.to_string()); }
        Ok(())
    })();
    match got {
        Ok(()) => std::fs::rename(&part, to).map_err(|e| e.to_string()),
        Err(e) => { let _ = std::fs::remove_file(&part); Err(e) }
    }
}

/// Microsoft's C++ runtime, carried in the app (see build.rs), for piper.exe's folder. Without it
/// Piper can't start on a PC that never installed the Visual C++ Redistributable.
#[cfg(vcrt)]
const VCRT: [(&str, &[u8]); 3] = [
    ("msvcp140.dll", include_bytes!(concat!(env!("OUT_DIR"), "/msvcp140.dll"))),
    ("vcruntime140.dll", include_bytes!(concat!(env!("OUT_DIR"), "/vcruntime140.dll"))),
    ("vcruntime140_1.dll", include_bytes!(concat!(env!("OUT_DIR"), "/vcruntime140_1.dll"))),
];
#[cfg(not(vcrt))]
const VCRT: [(&str, &[u8]); 0] = [];

/// Put the runtime DLLs next to piper.exe (also for voices downloaded by an earlier build).
fn runtime() -> Result<(), String> {
    let d = dir().join("piper");
    for (name, bytes) in VCRT {
        let p = d.join(name);
        if std::fs::metadata(&p).map(|m| m.len()).ok() != Some(bytes.len() as u64) { std::fs::write(&p, bytes).map_err(|e| e.to_string())?; }
    }
    Ok(())
}

/// First use: fetch the engine and the voice, check them, unpack the engine.
fn install() -> Result<(), String> {
    let d = dir();
    std::fs::create_dir_all(&d).map_err(|e| e.to_string())?;
    if !exe().is_file() {
        let zip = d.join(ENGINE.2);
        fetch(ENGINE, &zip)?;
        // the zip crate refuses entries that would land outside `d`
        zip::ZipArchive::new(std::fs::File::open(&zip).map_err(|e| e.to_string())?)
            .and_then(|mut z| z.extract(&d)).map_err(|e| format!("{}{e}", strings::VOICE_UNPACK_FAILED))?;
        let _ = std::fs::remove_file(zip);
    }
    for f in VOICE { if !d.join(f.2).is_file() { fetch(f, &d.join(f.2))?; } }
    if ready() { Ok(()) } else { Err(strings::VOICE_BAD_FILE.into()) }
}

/// Text to a WAV with Piper. Paths are relative to the voice folder, so a user name with letters
/// outside the system code page can't break Piper's file opening.
fn synth(text: &str) -> Result<Vec<u8>, String> {
    let wav = dir().join("say.wav");
    let _ = std::fs::remove_file(&wav);
    let mut child = Command::new(exe()).current_dir(dir()).creation_flags(NO_WINDOW)
        .args(["--model", MODEL, "--espeak_data", r"piper\espeak-ng-data", "--output_file", "say.wav"])
        .stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::piped()).spawn().map_err(|e| format!("{}{e}", strings::VOICE_START_FAILED))?;
    let mut input = child.stdin.take().ok_or("no stdin")?;
    input.write_all(format!("{text}\n").as_bytes()).map_err(|e| e.to_string())?;
    drop(input);
    let out = child.wait_with_output().map_err(|e| e.to_string())?;
    if !out.status.success() || !wav.is_file() {
        let err = String::from_utf8_lossy(&out.stderr);
        config::log(&format!("piper exit {:?}: {}", out.status.code(), err.lines().rev().take(3).collect::<Vec<_>>().join(" | ")));
        // 0xC0000135: a DLL it needs is missing; 0xC000007B: a DLL of the wrong kind
        return Err(match out.status.code().map(|c| c as u32) {
            Some(0xC000_0135) | Some(0xC000_007B) => strings::VOICE_RUNTIME.into(),
            Some(c) => format!("{} (Piper exit code {c:#x})", strings::VOICE_FAILED),
            None => strings::VOICE_FAILED.into(),
        });
    }
    std::fs::read(&wav).map_err(|e| e.to_string())
}

fn stop() {
    use windows::Win32::Media::Audio::{PlaySoundW, SND_PURGE};
    let was = SPEAKING_UNTIL.lock().unwrap_or_else(|e| e.into_inner()).take();
    unsafe { let _ = PlaySoundW(windows::core::PCWSTR::null(), None, SND_PURGE); }
    if was.is_some() { speaking_event(0); }
}

/// Tell the windows how long the voice will now be heard (0: it stopped), so the Jarvis core can
/// move while Nebula talks.
fn speaking_event(ms: u64) {
    use tauri::Emitter;
    if let Some(a) = crate::APP.get() { let _ = a.emit("jarvis-speaking", ms); }
}

fn play(wav: Vec<u8>) {
    use windows::Win32::Media::Audio::{PlaySoundW, SND_ASYNC, SND_MEMORY, SND_NODEFAULT};
    let mut cur = PLAYING.lock().unwrap_or_else(|e| e.into_inner());
    stop(); // the old buffer must not be freed while it plays
    let secs = wav_secs(&wav);
    *SPEAKING_UNTIL.lock().unwrap_or_else(|e| e.into_inner()) = Some(std::time::Instant::now() + std::time::Duration::from_secs_f64(secs + 0.7));
    *cur = wav;
    unsafe { let _ = PlaySoundW(windows::core::PCWSTR(cur.as_ptr() as _), None, SND_MEMORY | SND_ASYNC | SND_NODEFAULT); }
    speaking_event((secs * 1000.0) as u64);
}

/// The Dot's ringtone, looping until `hush` (or a reply) stops it. It isn't Nebula's voice, so
/// the microphone doesn't treat it as an echo.
pub fn ring() {
    use windows::Win32::Media::Audio::{PlaySoundW, SND_ASYNC, SND_LOOP, SND_MEMORY, SND_NODEFAULT};
    let mut cur = PLAYING.lock().unwrap_or_else(|e| e.into_inner());
    stop();
    *cur = ring_wav();
    unsafe { let _ = PlaySoundW(windows::core::PCWSTR(cur.as_ptr() as _), None, SND_MEMORY | SND_ASYNC | SND_LOOP | SND_NODEFAULT); }
}

/// 2.4 s of ringtone: two rising chimes (A5 then E6, twice) and a rest, as a 22 kHz mono WAV.
fn ring_wav() -> Vec<u8> {
    const RATE: u32 = 22_050;
    let n = (RATE as f64 * 2.4) as usize;
    let mut pcm = vec![0f64; n];
    for (start, f) in [(0.0, 880.0), (0.16, 1318.5), (0.42, 880.0), (0.58, 1318.5)] {
        let s0 = (start * RATE as f64) as usize;
        for i in 0..(RATE as usize * 6 / 10) {
            let t = i as f64 / RATE as f64;
            let env = (t * 400.0).min(1.0) * (-t * 7.0).exp();
            if let Some(p) = pcm.get_mut(s0 + i) { *p += env * ((std::f64::consts::TAU * f * t).sin() + 0.3 * (std::f64::consts::TAU * f * 2.0 * t).sin()); }
        }
    }
    let data: Vec<u8> = pcm.iter().map(|v| ((v * 0.35).clamp(-1.0, 1.0) * i16::MAX as f64) as i16).flat_map(i16::to_le_bytes).collect();
    let mut w = Vec::with_capacity(44 + data.len());
    w.extend_from_slice(b"RIFF"); w.extend_from_slice(&(36 + data.len() as u32).to_le_bytes()); w.extend_from_slice(b"WAVEfmt ");
    w.extend_from_slice(&16u32.to_le_bytes()); w.extend_from_slice(&1u16.to_le_bytes()); w.extend_from_slice(&1u16.to_le_bytes());
    w.extend_from_slice(&RATE.to_le_bytes()); w.extend_from_slice(&(RATE * 2).to_le_bytes()); w.extend_from_slice(&2u16.to_le_bytes()); w.extend_from_slice(&16u16.to_le_bytes());
    w.extend_from_slice(b"data"); w.extend_from_slice(&(data.len() as u32).to_le_bytes()); w.extend_from_slice(&data);
    w
}

/// Say `text` in the Jarvis voice (downloads it the first time). Cuts off what was playing.
#[tauri::command]
pub async fn speak(text: String) -> Result<(), String> {
    let text = text.replace(['\r', '\n'], " ").trim().chars().take(600).collect::<String>();
    if text.is_empty() { return Ok(()); }
    if crate::tel::say(&text) { return Ok(()); } // on an iPhone call, Nebula talks down the phone instead
    tauri::async_runtime::spawn_blocking(move || {
        let _one = BUSY.lock().unwrap_or_else(|e| e.into_inner());
        if !ready() { install().map_err(|e| { config::log(&format!("voice install: {e}")); e })?; }
        runtime().map_err(|e| { config::log(&format!("voice runtime: {e}")); e })?;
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

#[cfg(test)]
mod ring_tests {
    #[test]
    fn ringtone_is_a_plain_wav_of_the_right_length() {
        let w = super::ring_wav();
        assert_eq!(&w[..4], b"RIFF");
        assert!((super::wav_secs(&w) - 2.4).abs() < 0.01);
    }
}

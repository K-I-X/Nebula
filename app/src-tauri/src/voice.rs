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
        // the Jarvis voice speaks a little slower, with longer pauses between sentences
        .args(if config::get().voice_fx { &["--length_scale", "1.1", "--sentence_silence", "0.35"][..] } else { &[] })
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
    wav(&pcm.iter().map(|v| ((v * 0.35).clamp(-1.0, 1.0) * i16::MAX as f64) as i16).flat_map(i16::to_le_bytes).collect::<Vec<u8>>(), RATE)
}

/// 16-bit mono PCM to a WAV file.
fn wav(pcm: &[u8], rate: u32) -> Vec<u8> {
    let mut w = Vec::with_capacity(44 + pcm.len());
    w.extend_from_slice(b"RIFF"); w.extend_from_slice(&(36 + pcm.len() as u32).to_le_bytes()); w.extend_from_slice(b"WAVEfmt ");
    w.extend_from_slice(&16u32.to_le_bytes()); w.extend_from_slice(&1u16.to_le_bytes()); w.extend_from_slice(&1u16.to_le_bytes());
    w.extend_from_slice(&rate.to_le_bytes()); w.extend_from_slice(&(rate * 2).to_le_bytes()); w.extend_from_slice(&2u16.to_le_bytes()); w.extend_from_slice(&16u16.to_le_bytes());
    w.extend_from_slice(b"data"); w.extend_from_slice(&(pcm.len() as u32).to_le_bytes()); w.extend_from_slice(pcm);
    w
}

/// The Gemini voices Nebula offers; Charon is the default, the voice FatihMakes's Mark-LVIII uses.
pub const GEMINI_VOICES: [&str; 5] = ["Charon", "Fenrir", "Puck", "Kore", "Aoede"];
/// Newest first: an account or region without the newer model gets 404 and falls back.
const GEMINI_MODELS: [&str; 2] = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"];

pub fn valid_gemini_key(k: &str) -> bool { (20..=100).contains(&k.len()) && k.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_') }

/// The PCM in a Gemini audio reply, as a WAV (its mimeType names the rate, e.g. audio/L16;codec=pcm;rate=24000).
pub fn gemini_wav(reply: &serde_json::Value) -> Option<Vec<u8>> {
    use base64::Engine;
    let part = reply["candidates"][0]["content"]["parts"].as_array()?.iter().find(|p| p["inlineData"]["data"].is_string())?;
    let rate = part["inlineData"]["mimeType"].as_str().and_then(|m| m.split("rate=").nth(1)).and_then(|r| r.split(';').next()?.trim().parse().ok()).unwrap_or(24_000);
    let pcm = base64::engine::general_purpose::STANDARD.decode(part["inlineData"]["data"].as_str()?).ok()?;
    (!pcm.is_empty()).then(|| wav(&pcm, rate))
}

/// `text` in a Gemini voice, through the user's own key.
fn gemini(text: &str, key: &str, voice: &str) -> Result<Vec<u8>, String> {
    let body = serde_json::json!({
        "contents": [{ "parts": [{ "text": format!("{}{text}", strings::GEMINI_STYLE) }] }],
        "generationConfig": { "responseModalities": ["AUDIO"], "speechConfig": { "voiceConfig": { "prebuiltVoiceConfig": { "voiceName": voice } } } },
    }).to_string();
    let mut last = String::new();
    for m in GEMINI_MODELS {
        let r = ureq::post(&format!("https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"))
            .set("x-goog-api-key", key).set("Content-Type", "application/json")
            .timeout(std::time::Duration::from_secs(40)).send_string(&body);
        match r {
            Ok(resp) => {
                let v: serde_json::Value = serde_json::from_str(&resp.into_string().map_err(|e| e.to_string())?).map_err(|e| e.to_string())?;
                return gemini_wav(&v).ok_or_else(|| strings::gemini_failed(200, "no audio in the reply"));
            }
            Err(ureq::Error::Status(404, resp)) => { last = resp.into_string().unwrap_or_default(); }
            Err(ureq::Error::Status(code, resp)) => {
                let t = resp.into_string().unwrap_or_default();
                let msg: serde_json::Value = serde_json::from_str(&t).unwrap_or_default();
                return Err(strings::gemini_failed(code, msg["error"]["message"].as_str().map(String::from).unwrap_or_else(|| reach_core::util::clip(&t, 200)).as_str()));
            }
            Err(e) => return Err(strings::gemini_failed(0, &e.to_string())),
        }
    }
    Err(strings::gemini_failed(404, &reach_core::util::clip(&last, 200)))
}

/// Nebula's own Jarvis voice: Piper's Alan, slowed a touch, through a small effects chain that gives it
/// the sound of an AI system speaking through good speakers in a room. Rumble out (high-pass 110 Hz),
/// clarity up (+4 dB at 3.2 kHz), hiss down (low-pass 7.5 kHz), a slowly moving 7 ms echo plus a
/// 1.6 ms comb for a faint synthetic shimmer, a short room reverb, then gently compressed. Takes and
/// returns a 16-bit mono WAV; anything else comes back unchanged.
pub fn jarvis_fx(wav: &[u8]) -> Vec<u8> {
    let u16_at = |i: usize| wav.get(i..i + 2).map(|b| u16::from_le_bytes([b[0], b[1]]));
    let u32_at = |i: usize| wav.get(i..i + 4).map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]));
    if wav.get(..4) != Some(b"RIFF") || wav.get(8..12) != Some(b"WAVE") { return wav.to_vec(); }
    let (mut i, mut fmt, mut data) = (12, None, None);
    while let (Some(id), Some(len)) = (wav.get(i..i + 4), u32_at(i + 4)) {
        let body = i + 8;
        if id == b"fmt " { fmt = Some((u16_at(body), u16_at(body + 2), u32_at(body + 4), u16_at(body + 14))); }
        if id == b"data" { data = Some(&wav[body..(body + len as usize).min(wav.len())]); break; }
        i = body + len as usize + (len as usize & 1);
    }
    let (Some((Some(1), Some(1), Some(rate), Some(16))), Some(data)) = (fmt, data) else { return wav.to_vec(); };
    let sr = rate as f32;
    let tail = (sr * 0.45) as usize;
    let mut x: Vec<f32> = data.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]]) as f32 / 32768.0).collect();
    x.resize(x.len() + tail, 0.0);

    // RBJ biquads: (b0, b1, b2, a1, a2), normalised
    let biquad = |x: &mut [f32], (b0, b1, b2, a1, a2): (f32, f32, f32, f32, f32)| {
        let (mut x1, mut x2, mut y1, mut y2) = (0.0, 0.0, 0.0, 0.0);
        for v in x.iter_mut() { let y = b0 * *v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2; x2 = x1; x1 = *v; y2 = y1; y1 = y; *v = y; }
    };
    let w = |f: f32| std::f32::consts::TAU * f / sr;
    let pass = |f: f32, high: bool| {
        let (c, al) = (w(f).cos(), w(f).sin() / (2.0 * std::f32::consts::FRAC_1_SQRT_2));
        let a0 = 1.0 + al;
        let (b0, b1) = if high { ((1.0 + c) / 2.0, -(1.0 + c)) } else { ((1.0 - c) / 2.0, 1.0 - c) };
        (b0 / a0, b1 / a0, b0 / a0, -2.0 * c / a0, (1.0 - al) / a0)
    };
    let peak = |f: f32, db: f32, q: f32| {
        let (a, c, al) = (10f32.powf(db / 40.0), w(f).cos(), w(f).sin() / (2.0 * q));
        let a0 = 1.0 + al / a;
        ((1.0 + al * a) / a0, -2.0 * c / a0, (1.0 - al * a) / a0, -2.0 * c / a0, (1.0 - al / a) / a0)
    };
    biquad(&mut x, pass(110.0, true));
    biquad(&mut x, peak(3200.0, 4.0, 1.0));
    biquad(&mut x, pass(7500.0, false));

    // shimmer: a 7 ms echo that drifts ±1.2 ms at 0.35 Hz, and a fixed 1.6 ms comb
    let dry = x.clone();
    let at = |n: f32| { let i = n.floor(); let f = n - i; let i = i as isize; let g = |k: isize| if k >= 0 { dry.get(k as usize).copied().unwrap_or(0.0) } else { 0.0 }; g(i) * (1.0 - f) + g(i + 1) * f };
    let comb = (0.0016 * sr) as usize;
    for (n, v) in x.iter_mut().enumerate() {
        let d = (0.007 + 0.0012 * (std::f32::consts::TAU * 0.35 * n as f32 / sr).sin()) * sr;
        *v += 0.22 * at(n as f32 - d) + if n >= comb { 0.12 * dry[n - comb] } else { 0.0 };
    }

    // room: four damped combs into two all-passes (Schroeder), mixed in quietly
    let mut wet = vec![0f32; x.len()];
    for ms in [29.7f32, 37.1, 41.1, 43.7] {
        let d = (ms / 1000.0 * sr) as usize;
        let (mut buf, mut lp) = (vec![0f32; d], 0f32);
        for (n, o) in wet.iter_mut().enumerate() {
            let y = buf[n % d];
            lp = y * 0.6 + lp * 0.4;
            buf[n % d] = x[n] + lp * 0.72;
            *o += y * 0.25;
        }
    }
    for ms in [5.0f32, 1.7] {
        let d = (ms / 1000.0 * sr) as usize;
        let mut buf = vec![0f32; d];
        for (n, v) in wet.iter_mut().enumerate() { let b = buf[n % d]; let y = b - 0.7 * *v; buf[n % d] = *v + 0.7 * y; *v = y; }
    }
    for (v, r) in x.iter_mut().zip(&wet) { *v += 0.14 * r; }

    // every voice to the same loudness (-15 dBFS RMS), with soft saturation as a gentle compressor for the peaks
    let rms = (x.iter().map(|v| v * v).sum::<f32>() / x.len().max(1) as f32).sqrt().max(1e-6);
    let g = 0.178 / rms;
    let pcm: Vec<u8> = x.iter().map(|v| ((v * g).tanh() * 0.97 * 32767.0) as i16).flat_map(i16::to_le_bytes).collect();
    crate::voice::wav(&pcm, rate) // `wav` is this function's input here
}

/// Say `text` in the Jarvis voice (downloads it the first time). Cuts off what was playing.
#[tauri::command]
pub async fn speak(text: String) -> Result<(), String> {
    let text = text.replace(['\r', '\n'], " ").trim().chars().take(600).collect::<String>();
    if text.is_empty() { return Ok(()); }
    if crate::tel::say(&text) { return Ok(()); } // on an iPhone call, Nebula talks down the phone instead
    tauri::async_runtime::spawn_blocking(move || {
        let _one = BUSY.lock().unwrap_or_else(|e| e.into_inner());
        let c = config::get();
        if c.voice == "gemini" {
            if c.gemini_key.is_empty() { return Err(strings::GEMINI_NO_KEY.to_string()); }
            let wav = gemini(&text, &c.gemini_key, &c.gemini_voice).map_err(|e| { config::log(&format!("gemini voice: {e}")); e })?;
            play(wav); // as Gemini made it, like Mark-LVIII
            return Ok(());
        }
        if !ready() { install().map_err(|e| { config::log(&format!("voice install: {e}")); e })?; }
        runtime().map_err(|e| { config::log(&format!("voice runtime: {e}")); e })?;
        let wav = synth(&text).map_err(|e| { config::log(&format!("voice: {e}")); e })?;
        play(if c.voice_fx { jarvis_fx(&wav) } else { wav });
        Ok(())
    }).await.map_err(|e| e.to_string())?
}

#[tauri::command]
pub fn hush() { stop(); }

/// "ready" once the voice is on this PC, else "missing" (the first speak downloads it).
#[tauri::command]
pub fn voice_state() -> &'static str { if ready() || config::get().voice == "gemini" { "ready" } else { "missing" } }

#[cfg(test)]
mod ring_tests {
    #[test]
    fn gemini_audio_becomes_a_wav() {
        let reply = serde_json::json!({ "candidates": [{ "content": { "parts": [{ "inlineData": { "mimeType": "audio/L16;codec=pcm;rate=24000", "data": "AAABAAIA" } }] } }] });
        let w = super::gemini_wav(&reply).unwrap();
        assert_eq!(&w[..4], b"RIFF");
        assert_eq!(u32::from_le_bytes([w[24], w[25], w[26], w[27]]), 24_000);
        assert_eq!(&w[44..], &[0, 0, 1, 0, 2, 0]);
        assert!(super::gemini_wav(&serde_json::json!({ "candidates": [] })).is_none());
        assert!(super::valid_gemini_key("AIzaSyA-1234567890abcdefghijklmno_pq") && !super::valid_gemini_key("short") && !super::valid_gemini_key("AIza key with spaces 1234567890"));
    }
    #[test]
    fn jarvis_fx_keeps_the_format_and_adds_a_tail() {
        let w = super::ring_wav();
        let fx = super::jarvis_fx(&w);
        assert_eq!(fx[..44].iter().enumerate().filter(|(i, _)| !(4..8).contains(i) && !(40..44).contains(i)).map(|(_, b)| *b).collect::<Vec<_>>(),
                   w[..44].iter().enumerate().filter(|(i, _)| !(4..8).contains(i) && !(40..44).contains(i)).map(|(_, b)| *b).collect::<Vec<_>>());
        assert!((super::wav_secs(&fx) - 2.85).abs() < 0.01);
        assert_eq!(super::jarvis_fx(b"not a wav"), b"not a wav".to_vec());
    }
    #[test]
    fn ringtone_is_a_plain_wav_of_the_right_length() {
        let w = super::ring_wav();
        assert_eq!(&w[..4], b"RIFF");
        assert!((super::wav_secs(&w) - 2.4).abs() < 0.01);
    }
}

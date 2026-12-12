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

/// Mark-LVIII's way: Google's Gemini Live models speak the line (their native audio sounds more
/// alive than the speech model). Newest first; the next one is tried if it fails.
const LIVE_MODELS: [&str; 2] = ["gemini-3.1-flash-live-preview", "gemini-2.5-flash-native-audio-preview-12-2025"];
const LIVE_HOST: &str = "generativelanguage.googleapis.com";

/// The setup message: audio out in `voice`, told to read, not to chat, plus a transcript of what it says.
pub fn live_setup(model: &str, voice: &str) -> String {
    serde_json::json!({ "setup": {
        "model": format!("models/{model}"),
        "generationConfig": { "responseModalities": ["AUDIO"], "speechConfig": { "voiceConfig": { "prebuiltVoiceConfig": { "voiceName": voice } } } },
        "systemInstruction": { "parts": [{ "text": strings::GEMINI_LIVE_ROLE }] },
        "outputAudioTranscription": {},
    } }).to_string()
}

/// What one message from the Live session means for the line being spoken.
#[derive(Debug, PartialEq)]
pub enum Live { Ready, More, Done }

/// Reads one server message into the audio and transcript so far.
pub fn live_message(v: &serde_json::Value, pcm: &mut Vec<u8>, said: &mut String, rate: &mut u32) -> Result<Live, String> {
    use base64::Engine;
    if v.get("setupComplete").is_some() { return Ok(Live::Ready); }
    if let Some(e) = v.get("error") { return Err(e["message"].as_str().unwrap_or("error").to_string()); }
    let sc = &v["serverContent"];
    for p in sc["modelTurn"]["parts"].as_array().into_iter().flatten() {
        let Some(d) = p["inlineData"]["data"].as_str() else { continue };
        if let Some(r) = p["inlineData"]["mimeType"].as_str().and_then(|m| m.split("rate=").nth(1)).and_then(|r| r.split(';').next()?.trim().parse().ok()) { *rate = r; }
        pcm.extend(base64::engine::general_purpose::STANDARD.decode(d).map_err(|e| e.to_string())?);
    }
    if let Some(t) = sc["outputTranscription"]["text"].as_str() { said.push_str(t); }
    Ok(if sc["turnComplete"].as_bool() == Some(true) { Live::Done } else { Live::More })
}

/// Did the voice say (nearly) the line it was given, not an answer to it? Most of the line's
/// words must be in what it said, and it mustn't have said a lot more.
pub fn said_the_line(line: &str, said: &str) -> bool {
    let words = |t: &str| t.split(|c: char| !c.is_alphanumeric() && c != '\'').filter(|w| !w.is_empty()).map(str::to_lowercase).collect::<Vec<_>>();
    let (want, got) = (words(line), words(said));
    if want.is_empty() { return true; }
    let hit = want.iter().filter(|w| got.contains(w)).count();
    hit * 10 >= want.len() * 7 && got.len() <= want.len() * 3 / 2 + 3
}

/// One Live session over any websocket: setup, the line, the audio back until the turn ends.
pub fn live_session<S: std::io::Read + std::io::Write>(ws: &mut tungstenite::WebSocket<S>, model: &str, text: &str, voice: &str) -> Result<(Vec<u8>, String, u32), String> {
    use tungstenite::Message;
    let fail = |e: tungstenite::Error| e.to_string();
    ws.send(Message::Text(live_setup(model, voice).into())).map_err(fail)?;
    let (mut pcm, mut said, mut rate) = (Vec::new(), String::new(), 24_000u32);
    loop {
        let v: serde_json::Value = match ws.read().map_err(fail)? {
            Message::Text(t) => serde_json::from_str(t.as_str()).map_err(|e| e.to_string())?,
            Message::Binary(b) => serde_json::from_slice(&b).map_err(|e| e.to_string())?,
            Message::Close(f) => return Err(f.map(|f| format!("{} {}", u16::from(f.code), f.reason.as_str())).unwrap_or_else(|| "closed".into())),
            _ => continue,
        };
        match live_message(&v, &mut pcm, &mut said, &mut rate)? {
            Live::Ready => {
                let turn = serde_json::json!({ "clientContent": { "turns": [{ "role": "user", "parts": [{ "text": text }] }], "turnComplete": true } });
                ws.send(Message::Text(turn.to_string().into())).map_err(fail)?;
            }
            Live::More => {}
            Live::Done => break,
        }
    }
    let _ = ws.close(None);
    Ok((pcm, said, rate))
}

/// `text` in a Gemini voice through the Live models, as a WAV. Errs if none would speak it or the
/// voice said something else (the caller then uses the speech model).
fn gemini_live(text: &str, key: &str, voice: &str) -> Result<Vec<u8>, String> {
    use std::net::ToSocketAddrs;
    let mut last = String::new();
    for m in LIVE_MODELS {
        let run = || -> Result<Vec<u8>, String> {
            let addr = (LIVE_HOST, 443).to_socket_addrs().map_err(|e| e.to_string())?.next().ok_or("no address")?;
            let tcp = std::net::TcpStream::connect_timeout(&addr, std::time::Duration::from_secs(10)).map_err(|e| e.to_string())?;
            tcp.set_read_timeout(Some(std::time::Duration::from_secs(30))).map_err(|e| e.to_string())?;
            tcp.set_write_timeout(Some(std::time::Duration::from_secs(10))).map_err(|e| e.to_string())?;
            let url = format!("wss://{LIVE_HOST}/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={key}");
            let (mut ws, _) = tungstenite::client_tls(url, tcp).map_err(|e| e.to_string())?;
            let (pcm, said, rate) = live_session(&mut ws, m, text, voice)?;
            if pcm.is_empty() { return Err("no audio in the reply".into()); }
            if !said_the_line(text, &said) { return Err(format!("it said something else: {}", reach_core::util::clip(&said, 120))); }
            Ok(wav(&pcm, rate))
        };
        match run() {
            Ok(w) => return Ok(w),
            Err(e) => { config::log(&format!("gemini live {m}: {}", e.replace(key, "<key>"))); last = e.replace(key, "<key>"); }
        }
    }
    Err(last)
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

/// Microsoft's neural voices (the ones OpenUltron uses), through the user's own Azure Speech key.
/// Ryan is British; Christopher gets OpenUltron's settings: a little slower and deeper.
pub const AZURE_VOICES: [&str; 3] = ["en-GB-RyanNeural", "en-GB-ThomasNeural", "en-US-ChristopherNeural"];

/// Azure keys are 32 hex characters (older) or 84 letters and digits (newer).
pub fn valid_azure_key(k: &str) -> bool { (20..=100).contains(&k.len()) && k.chars().all(|c| c.is_ascii_alphanumeric()) }
/// A region name such as "uksouth" or "eastus": it becomes part of the host name.
pub fn valid_azure_region(r: &str) -> bool { (2..=30).contains(&r.len()) && r.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit()) }

/// The SSML Azure reads: the text escaped, in the voice's own language.
pub fn azure_ssml(text: &str, voice: &str) -> String {
    let esc = text.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;").replace('"', "&quot;").replace('\'', "&apos;");
    let lang = voice.get(..5).unwrap_or("en-GB");
    let (rate, pitch) = if voice.contains("Christopher") { ("-6%", "-12Hz") } else { ("+0%", "+0Hz") };
    format!("<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='{lang}'><voice name='{voice}'><prosody rate='{rate}' pitch='{pitch}'>{esc}</prosody></voice></speak>")
}

/// `text` in a Microsoft neural voice, as a 24 kHz WAV.
fn azure(text: &str, key: &str, region: &str, voice: &str) -> Result<Vec<u8>, String> {
    use std::io::Read;
    let r = ureq::post(&format!("https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"))
        .set("Ocp-Apim-Subscription-Key", key).set("Content-Type", "application/ssml+xml")
        .set("X-Microsoft-OutputFormat", "riff-24khz-16bit-mono-pcm").set("User-Agent", "Nebula")
        .timeout(std::time::Duration::from_secs(30)).send_string(&azure_ssml(text, voice));
    match r {
        Ok(resp) => {
            let mut wav = Vec::new();
            resp.into_reader().take(20_000_000).read_to_end(&mut wav).map_err(|e| e.to_string())?;
            if wav.starts_with(b"RIFF") { Ok(wav) } else { Err(strings::azure_failed(200, "no audio in the reply")) }
        }
        Err(ureq::Error::Status(code, resp)) => Err(strings::azure_failed(code, &reach_core::util::clip(&resp.into_string().unwrap_or_default(), 200))),
        Err(e) => Err(strings::azure_failed(0, &e.to_string())),
    }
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
            // Live first, as Mark-LVIII speaks; the speech model if Live fails or strays from the line
            let wav = gemini_live(&text, &c.gemini_key, &c.gemini_voice)
                .or_else(|_| gemini(&text, &c.gemini_key, &c.gemini_voice)).map_err(|e| { config::log(&format!("gemini voice: {e}")); e })?;
            play(wav);
            return Ok(());
        }
        if c.voice == "azure" {
            if c.azure_key.is_empty() || c.azure_region.is_empty() { return Err(strings::AZURE_NO_KEY.to_string()); }
            let wav = azure(&text, &c.azure_key, &c.azure_region, &c.azure_voice).map_err(|e| { config::log(&format!("azure voice: {e}")); e })?;
            play(wav);
            return Ok(());
        }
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
pub fn voice_state() -> &'static str { if ready() || config::get().voice != "alan" { "ready" } else { "missing" } }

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
    fn live_messages_become_audio_and_a_transcript() {
        use super::{live_message, Live};
        let (mut pcm, mut said, mut rate) = (Vec::new(), String::new(), 24_000);
        assert_eq!(live_message(&serde_json::json!({ "setupComplete": {} }), &mut pcm, &mut said, &mut rate), Ok(Live::Ready));
        let part = serde_json::json!({ "serverContent": { "modelTurn": { "parts": [{ "inlineData": { "mimeType": "audio/pcm;rate=24000", "data": "AAABAA==" } }] }, "outputTranscription": { "text": "Good evening, " } } });
        assert_eq!(live_message(&part, &mut pcm, &mut said, &mut rate), Ok(Live::More));
        let end = serde_json::json!({ "serverContent": { "outputTranscription": { "text": "sir." }, "turnComplete": true } });
        assert_eq!(live_message(&end, &mut pcm, &mut said, &mut rate), Ok(Live::Done));
        assert_eq!((pcm, said.as_str(), rate), (vec![0, 0, 1, 0], "Good evening, sir.", 24_000));
        assert!(live_message(&serde_json::json!({ "error": { "message": "bad key" } }), &mut Vec::new(), &mut String::new(), &mut 0).is_err());
        let setup: serde_json::Value = serde_json::from_str(&super::live_setup("gemini-3.1-flash-live-preview", "Charon")).unwrap();
        assert_eq!(setup["setup"]["model"], "models/gemini-3.1-flash-live-preview");
        assert_eq!(setup["setup"]["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], "Charon");
    }
    #[test]
    fn the_voice_must_say_the_line_not_answer_it() {
        use super::said_the_line;
        let line = "I've opened Notepad and typed hello, sir.";
        assert!(said_the_line(line, "I've opened Notepad and typed hello, sir."));
        assert!(said_the_line(line, "I have opened notepad and typed hello sir"));
        assert!(!said_the_line(line, "Certainly! Is there anything else you would like me to do with Notepad today, perhaps save the file?"));
        assert!(!said_the_line(line, ""));
        assert!(said_the_line("", "anything"));
    }
    #[test]
    fn azure_gets_escaped_ssml_and_checked_settings() {
        let x = super::azure_ssml("Fish & chips <now>, it's \"done\"", "en-GB-RyanNeural");
        assert!(x.contains("xml:lang='en-GB'") && x.contains("<voice name='en-GB-RyanNeural'>") && x.contains("rate='+0%'"));
        assert!(x.contains("Fish &amp; chips &lt;now&gt;, it&apos;s &quot;done&quot;"));
        assert!(super::azure_ssml("hi", "en-US-ChristopherNeural").contains("xml:lang='en-US'") && super::azure_ssml("hi", "en-US-ChristopherNeural").contains("pitch='-12Hz'"));
        assert!(super::valid_azure_key("0123456789abcdef0123456789abcdef") && !super::valid_azure_key("short") && !super::valid_azure_key("0123456789abcdef 123456789abcdef"));
        assert!(super::valid_azure_region("uksouth") && super::valid_azure_region("eastus2") && !super::valid_azure_region("evil.com/x") && !super::valid_azure_region("UK South"));
    }
    #[test]
    fn ringtone_is_a_plain_wav_of_the_right_length() {
        let w = super::ring_wav();
        assert_eq!(&w[..4], b"RIFF");
        assert!((super::wav_secs(&w) - 2.4).abs() < 0.01);
    }
}

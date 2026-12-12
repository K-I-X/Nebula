//! iPhone calls through Twilio. With it on, Nebula opens a Cloudflare quick tunnel to a small web
//! server on this PC and points the user's Twilio number at it. Then:
//! - Nebula calls you: where the Jarvis Dot would ring, Twilio rings your phone instead; pick up and
//!   Nebula says why it called and keeps listening.
//! - You call Nebula: from your own number only, and only after the keypad PIN.
//! On a call, what you say (Twilio's speech recognition) goes to the main window as if heard by the
//! microphone, and everything Nebula would say aloud goes down the phone (Twilio's British voice).
//! Every request must carry Twilio's signature (HMAC-SHA1 with the auth token) or gets a 403.

use crate::strings;
use axum::body::Bytes;
use axum::extract::{Path, RawQuery};
use axum::http::{HeaderMap, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::post;
use axum::Router;
use hmac::{Hmac, Mac};
use reach_core::config;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::BufRead;
use std::os::windows::process::CommandExt;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::Emitter;

/// Cloudflare's tunnel client, pinned (SHA-256 of the release file).
const CLOUDFLARED: (&str, &str, &str) = ("https://github.com/cloudflare/cloudflared/releases/download/2026.11.2/cloudflared-windows-amd64.exe",
    "555b46c85582461d189cac30d14ad05480d612613801be9f110b8ce08c5b2113", "cloudflared.exe");
const VOICE: &str = "Polly.Brian";
const TWILIO: &str = "https://api.twilio.com/2010-04-01";
/// A call nothing has been heard from for this long is over (a hang-up Twilio didn't report).
const STALE: Duration = Duration::from_secs(180);

struct Call { authed: bool, out: Vec<String>, last: Instant, tries: u32 }
#[derive(Default)]
struct Line {
    port: u16,
    base: Option<String>,
    child: Option<Child>,
    status: &'static str,
    error: String,
    calls: HashMap<String, Call>,
    /// rings placed but not answered yet: id -> (why, what to say)
    rings: HashMap<u64, (String, String)>,
    /// outbound call SIDs -> why they rang, for a missed call
    dialled: HashMap<String, String>,
}
static LINE: Mutex<Option<Line>> = Mutex::new(None);
static SEQ: AtomicU64 = AtomicU64::new(0);

fn with<T>(f: impl FnOnce(&mut Line) -> T) -> T {
    let mut g = LINE.lock().unwrap_or_else(|e| e.into_inner());
    f(g.get_or_insert_with(|| Line { status: "off", ..Default::default() }))
}

// ---------- pure helpers (tested) ----------

/// application/x-www-form-urlencoded, as Twilio posts it.
pub fn form(body: &str) -> HashMap<String, String> {
    body.split('&').filter(|p| !p.is_empty()).map(|p| { let (k, v) = p.split_once('=').unwrap_or((p, "")); (unescape(k), unescape(v)) }).collect()
}
fn unescape(s: &str) -> String {
    let b = s.as_bytes();
    let (mut out, mut i) = (Vec::with_capacity(b.len()), 0);
    while i < b.len() {
        match b[i] {
            b'+' => out.push(b' '),
            b'%' if i + 2 < b.len() && b[i + 1].is_ascii_hexdigit() && b[i + 2].is_ascii_hexdigit() => {
                let h = |c: u8| (c as char).to_digit(16).unwrap_or(0) as u8;
                out.push(h(b[i + 1]) << 4 | h(b[i + 2]));
                i += 2;
            }
            c => out.push(c),
        }
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}
fn escape(s: &str) -> String {
    s.bytes().map(|c| if c.is_ascii_alphanumeric() || b"-_.~".contains(&c) { (c as char).to_string() } else { format!("%{c:02X}") }).collect()
}
/// Twilio's request signature: Base64(HMAC-SHA1(token, url + each POST param sorted, key then value)).
pub fn signature(token: &str, url: &str, params: &HashMap<String, String>) -> String {
    let mut keys: Vec<&String> = params.keys().collect();
    keys.sort();
    let mut m = Hmac::<sha1::Sha1>::new_from_slice(token.as_bytes()).expect("any key length");
    m.update(url.as_bytes());
    for k in keys { m.update(k.as_bytes()); m.update(params[k].as_bytes()); }
    crate::wake::b64(&m.finalize().into_bytes())
}
fn same(a: &str, b: &str) -> bool { a.len() == b.len() && a.bytes().zip(b.bytes()).fold(0u8, |d, (x, y)| d | (x ^ y)) == 0 }
fn digits(s: &str) -> String { s.chars().filter(char::is_ascii_digit).collect() }
pub fn xml(s: &str) -> String { s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;").replace('"', "&quot;").replace('\'', "&apos;") }
/// The cloudflared log line that announces the tunnel's address.
pub fn tunnel_url(line: &str) -> Option<String> {
    let i = line.find("https://")?;
    let u: String = line[i..].chars().take_while(|c| !c.is_whitespace() && *c != '|').collect();
    u.trim_end_matches('/').ends_with(".trycloudflare.com").then_some(u.trim_end_matches('/').to_string())
}
pub fn valid_sid(v: &str) -> bool { v.len() == 34 && v.starts_with("AC") && v[2..].bytes().all(|c| c.is_ascii_hexdigit()) }
pub fn valid_token(v: &str) -> bool { v.len() == 32 && v.bytes().all(|c| c.is_ascii_hexdigit()) }
pub fn valid_number(v: &str) -> bool { v.starts_with('+') && (8..=16).contains(&v.len()) && v[1..].bytes().all(|c| c.is_ascii_digit()) && !v[1..].starts_with('0') }
pub fn valid_pin(v: &str) -> bool { v.is_empty() || ((4..=8).contains(&v.len()) && v.bytes().all(|c| c.is_ascii_digit())) }
fn bye(s: &str) -> bool {
    let t = s.trim().trim_end_matches(|c: char| c.is_ascii_punctuation()).to_ascii_lowercase();
    ["hang up", "end call", "end the call", "goodbye", "bye", "bye bye", "that's all", "that is all"].contains(&t.as_str())
}

// ---------- TwiML ----------

fn base() -> String { with(|l| l.base.clone()).unwrap_or_default() }
fn gather(say: &str, timeout: u32) -> String {
    let b = base();
    let inner = if say.is_empty() { String::new() } else { format!(r#"<Say voice="{VOICE}">{}</Say>"#, xml(say)) };
    format!(r#"<?xml version="1.0" encoding="UTF-8"?><Response><Gather input="speech" action="{b}/tel/heard" method="POST" speechTimeout="auto" timeout="{timeout}" language="en-GB" actionOnEmptyResult="false">{inner}</Gather><Redirect method="POST">{b}/tel/wait</Redirect></Response>"#)
}
fn pin_gather(say: &str, n: usize) -> String {
    format!(r#"<?xml version="1.0" encoding="UTF-8"?><Response><Gather input="dtmf" numDigits="{n}" timeout="10" action="{}/tel/pin" method="POST"><Say voice="{VOICE}">{}</Say></Gather><Hangup/></Response>"#, base(), xml(say))
}
fn hang(say: &str) -> String {
    let s = if say.is_empty() { String::new() } else { format!(r#"<Say voice="{VOICE}">{}</Say>"#, xml(say)) };
    format!(r#"<?xml version="1.0" encoding="UTF-8"?><Response>{s}<Hangup/></Response>"#)
}
const REJECT: &str = r#"<?xml version="1.0" encoding="UTF-8"?><Response><Reject/></Response>"#;

/// The call's next lines: anything queued is said (and can be talked over); otherwise it listens.
/// Waits a moment for a reply that's on its way, so it isn't held back by a listening turn.
fn next(sid: &str) -> String {
    for i in 0..15 {
        let out = with(|l| l.calls.get_mut(sid).map(|c| { c.last = Instant::now(); std::mem::take(&mut c.out) }));
        match out {
            None => return hang(""),
            Some(o) if !o.is_empty() => return gather(&o.join(" "), 5),
            _ if i < 14 => std::thread::sleep(Duration::from_millis(100)),
            _ => {}
        }
    }
    gather("", 4)
}

fn authed(sid: &str) -> bool { with(|l| l.calls.get(sid).is_some_and(|c| c.authed)) }

/// One request from Twilio (already signature-checked) to the TwiML that answers it.
fn respond(what: &str, query: &HashMap<String, String>, f: &HashMap<String, String>) -> String {
    let sid = f.get("CallSid").cloned().unwrap_or_default();
    if sid.is_empty() { return hang(""); }
    let c = config::get();
    match what {
        "voice" => {
            // Nebula's own call, picked up: say why it rang
            if let Some(id) = query.get("r").and_then(|r| r.parse::<u64>().ok()) {
                let Some((_, say)) = with(|l| l.rings.remove(&id)) else { return hang("") };
                with(|l| { l.dialled.remove(&sid); l.calls.insert(sid.clone(), Call { authed: true, out: vec![say], last: Instant::now(), tries: 0 }); });
                crate::dot::emit();
                return next(&sid);
            }
            // a call in: your number only, then the PIN
            if digits(f.get("From").map(String::as_str).unwrap_or("")) != digits(&c.tel_to) || c.tel_to.is_empty() { return REJECT.into(); }
            if c.tel_pin.is_empty() { return hang(strings::TEL_NO_PIN); }
            with(|l| l.calls.insert(sid, Call { authed: false, out: vec![], last: Instant::now(), tries: 0 }));
            pin_gather(strings::TEL_PIN, c.tel_pin.len())
        }
        "pin" => {
            let ok = !c.tel_pin.is_empty() && same(f.get("Digits").map(String::as_str).unwrap_or(""), &c.tel_pin);
            let tries = with(|l| l.calls.get_mut(&sid).map(|k| { if ok { k.authed = true; k.out.push(strings::TEL_HELLO.into()); } else { k.tries += 1; } k.tries }));
            match tries {
                None => hang(""),
                Some(_) if ok => { crate::dot::emit(); next(&sid) }
                Some(t) if t >= 3 => { with(|l| l.calls.remove(&sid)); hang("") }
                Some(_) => pin_gather(strings::TEL_PIN_AGAIN, c.tel_pin.len()),
            }
        }
        "heard" if authed(&sid) => {
            let said = f.get("SpeechResult").cloned().unwrap_or_default();
            if bye(&said) { with(|l| l.calls.remove(&sid)); crate::dot::emit(); return hang(strings::TEL_BYE); }
            if let Some(cmd) = crate::wake::command(&said) {
                if let Some(a) = crate::APP.get() { let _ = a.emit_to("main", "heard", cmd.clone()); let _ = a.emit_to("dot", "heard", cmd); }
            }
            next(&sid)
        }
        "wait" if authed(&sid) => next(&sid),
        "status" => {
            let st = f.get("CallStatus").map(String::as_str).unwrap_or("");
            if ["completed", "busy", "failed", "no-answer", "canceled"].contains(&st) {
                let (was, why) = with(|l| (l.calls.remove(&sid).is_some(), l.dialled.remove(&sid)));
                if let Some(why) = why.filter(|_| st != "completed") { crate::dot::missed(why); }
                if was { crate::dot::emit(); }
            }
            String::new()
        }
        _ => hang(""),
    }
}

async fn hook(Path(what): Path<String>, RawQuery(q): RawQuery, h: HeaderMap, body: Bytes) -> Response {
    let params = form(&String::from_utf8_lossy(&body));
    let url = format!("{}/tel/{what}{}", base(), q.as_ref().map(|q| format!("?{q}")).unwrap_or_default());
    let token = config::get().tel_token;
    let sig = h.get("x-twilio-signature").and_then(|v| v.to_str().ok()).unwrap_or("");
    if token.is_empty() || base().is_empty() || !same(sig, &signature(&token, &url, &params)) { return StatusCode::FORBIDDEN.into_response(); }
    let query = form(q.as_deref().unwrap_or(""));
    let twiml = tokio::task::spawn_blocking(move || respond(&what, &query, &params)).await.unwrap_or_default();
    ([("content-type", "text/xml")], twiml).into_response()
}

// ---------- the line: server, tunnel, number ----------

fn server() -> Result<u16, String> {
    if let p @ 1.. = with(|l| l.port) { return Ok(p); }
    let l = std::net::TcpListener::bind(("127.0.0.1", 0)).map_err(|e| e.to_string())?;
    l.set_nonblocking(true).map_err(|e| e.to_string())?;
    let port = l.local_addr().map_err(|e| e.to_string())?.port();
    std::thread::Builder::new().name("nebula-tel".into()).spawn(move || {
        let rt = tokio::runtime::Builder::new_multi_thread().worker_threads(2).enable_all().build().expect("tel runtime");
        rt.block_on(async move {
            let Ok(l) = tokio::net::TcpListener::from_std(l) else { return };
            let _ = axum::serve(l, Router::new().route("/tel/{what}", post(hook))).await;
        });
    }).map_err(|e| e.to_string())?;
    with(|l| l.port = port);
    Ok(port)
}

fn emit() { if let Some(a) = crate::APP.get() { let _ = a.emit("tel", state()); } }
fn fail(e: String) { config::log(&format!("tel: {e}")); with(|l| { l.status = "error"; l.error = e; }); emit(); }

fn twilio(method: &str, path: &str, form: &[(&str, &str)]) -> Result<Value, String> {
    let c = config::get();
    let url = format!("{TWILIO}/Accounts/{}/{path}", c.tel_sid);
    let req = crate::update::agent(&url).request(method, &url).set("Authorization", &format!("Basic {}", crate::wake::b64(format!("{}:{}", c.tel_sid, c.tel_token).as_bytes())));
    let r = if method == "GET" { req.call() } else { req.send_form(form) };
    match r {
        Ok(r) => r.into_string().ok().and_then(|t| serde_json::from_str(&t).ok()).ok_or_else(|| strings::tel_twilio("an unreadable answer")),
        Err(ureq::Error::Status(_, r)) => Err(strings::tel_twilio(r.into_string().ok().and_then(|t| serde_json::from_str::<Value>(&t).ok()).and_then(|v| v["message"].as_str().map(String::from)).as_deref().unwrap_or("request refused"))),
        Err(e) => Err(strings::tel_twilio(&e.to_string())),
    }
}

/// Point the Twilio number's incoming calls at this tunnel.
fn claim_number(base: &str) -> Result<(), String> {
    let from = config::get().tel_from;
    let list = twilio("GET", &format!("IncomingPhoneNumbers.json?PhoneNumber={}", escape(&from)), &[])?;
    let pn = list["incoming_phone_numbers"][0]["sid"].as_str().ok_or(strings::TEL_NUMBER_NOT_FOUND)?.to_string();
    let (voice, status) = (format!("{base}/tel/voice"), format!("{base}/tel/status"));
    twilio("POST", &format!("IncomingPhoneNumbers/{pn}.json"), &[("VoiceUrl", &voice), ("VoiceMethod", "POST"), ("StatusCallback", &status), ("StatusCallbackMethod", "POST")])?;
    Ok(())
}

fn ready_conf() -> bool { let c = config::get(); valid_sid(&c.tel_sid) && valid_token(&c.tel_token) && valid_number(&c.tel_from) && valid_number(&c.tel_to) }

/// Switch the line on: the server, cloudflared (downloaded once), then the number.
pub fn start() {
    stop();
    if !ready_conf() { return fail(strings::TEL_NOT_SET_UP.into()); }
    with(|l| { l.status = "starting"; l.error.clear(); });
    emit();
    std::thread::spawn(|| {
        let run = || -> Result<(), String> {
            let port = server()?;
            let exe = config::path("cloudflared").join(CLOUDFLARED.2);
            if !exe.is_file() {
                std::fs::create_dir_all(exe.parent().unwrap()).map_err(|e| e.to_string())?;
                crate::voice::fetch_as(CLOUDFLARED, &exe, (strings::TEL_DOWNLOAD_FAILED, strings::TEL_BAD_FILE))?;
            }
            let mut child = Command::new(&exe).args(["tunnel", "--no-autoupdate", "--url", &format!("http://127.0.0.1:{port}")])
                .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::piped()).creation_flags(0x0800_0000).spawn().map_err(|e| e.to_string())?;
            let err = child.stderr.take().ok_or("no stderr")?;
            let pid = child.id();
            with(|l| l.child = Some(child));
            for line in std::io::BufReader::new(err).lines().map_while(Result::ok) {
                if with(|l| l.base.is_some()) { continue; }
                if let Some(u) = tunnel_url(&line) {
                    with(|l| l.base = Some(u.clone()));
                    match claim_number(&u) {
                        Ok(()) => { with(|l| l.status = "ready"); emit(); }
                        Err(e) => fail(e),
                    }
                }
            }
            // cloudflared ended: switched off (nothing to say), or on its own
            if with(|l| l.child.as_ref().is_some_and(|c| c.id() == pid)) { with(|l| { l.child = None; l.base = None; }); fail(strings::TEL_TUNNEL_STOPPED.into()); }
            Ok(())
        };
        if let Err(e) = run() { fail(e); }
    });
}

pub fn stop() {
    let child = with(|l| { l.base = None; l.status = "off"; l.error.clear(); l.calls.clear(); l.child.take() });
    if let Some(mut c) = child { let _ = c.kill(); }
    emit();
}

pub fn init() { if config::get().tel { start(); } }

/// A phone call is on (picked up, and past the PIN).
pub fn active() -> bool {
    with(|l| { l.calls.retain(|_, c| c.last.elapsed() < STALE); l.calls.values().any(|c| c.authed) })
}

/// Queue `text` on the phone call, if there is one. True if it went down the phone.
pub fn say(text: &str) -> bool {
    with(|l| match l.calls.values_mut().find(|c| c.authed && c.last.elapsed() < STALE) { Some(c) => { c.out.push(text.to_string()); true } None => false })
}

/// Ring the phone instead of the Dot. False if the line isn't on.
pub fn ring(why: String, say: String) -> bool {
    let Some(b) = with(|l| l.base.clone().filter(|_| l.status == "ready")) else { return false };
    let id = SEQ.fetch_add(1, Ordering::Relaxed) + 1;
    with(|l| l.rings.insert(id, (why.clone(), say)));
    std::thread::spawn(move || {
        let c = config::get();
        let (url, status) = (format!("{b}/tel/voice?r={id}"), format!("{b}/tel/status"));
        match twilio("POST", "Calls.json", &[("To", &c.tel_to), ("From", &c.tel_from), ("Url", &url), ("Method", "POST"), ("StatusCallback", &status), ("StatusCallbackMethod", "POST"), ("Timeout", "25")]) {
            Ok(v) => if let Some(sid) = v["sid"].as_str() { with(|l| l.dialled.insert(sid.to_string(), why)); },
            Err(e) => { with(|l| l.rings.remove(&id)); fail(e); crate::dot::missed(why); }
        }
    });
    true
}

fn state() -> Value {
    let c = config::get();
    let (status, error) = with(|l| (l.status, l.error.clone()));
    json!({ "on": c.tel, "status": status, "error": error, "call": active() })
}

#[tauri::command]
pub fn tel_state() -> Value { state() }

/// Settings' Test call button.
#[tauri::command]
pub fn tel_test() -> Result<(), String> {
    if !ready_conf() { return Err(strings::TEL_NOT_SET_UP.into()); }
    if ring(String::new(), strings::TEL_TEST.into()) { Ok(()) } else { Err(strings::TEL_NOT_READY.into()) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_twilio_forms() {
        let f = form("CallSid=CA1&From=%2B15551234567&SpeechResult=open+notepad%2C+please.&Empty=");
        assert_eq!(f["From"], "+15551234567");
        assert_eq!(f["SpeechResult"], "open notepad, please.");
        assert_eq!(f["Empty"], "");
        assert_eq!(form("a=%zz%"), HashMap::from([("a".to_string(), "%zz%".to_string())]));
    }

    #[test]
    fn signs_like_twilio() {
        // computed independently (Python hmac/sha1/base64) for this URL, token and form
        let p = form("CallSid=CA1234567890ABCDE&Caller=%2B12349013030&Digits=1234&From=%2B12349013030&To=%2B18005551212");
        assert_eq!(signature("12345", "https://mycompany.com/myapp.php?foo=1&bar=2", &p), SIG);
    }
    const SIG: &str = "0/KCTR6DLpKmkAf8muzZqo1nDgQ=";

    #[test]
    fn checks_settings_and_text() {
        assert!(valid_sid(&format!("AC{}", "a".repeat(32))) && !valid_sid("AC123"));
        assert!(valid_token(&"0f".repeat(16)) && !valid_token("secret"));
        assert!(valid_number("+447700900123") && !valid_number("07700900123") && !valid_number("+0123456789"));
        assert!(valid_pin("") && valid_pin("2468") && !valid_pin("12") && !valid_pin("12a4"));
        assert_eq!(xml("Tom & \"Jerry\" <3"), "Tom &amp; &quot;Jerry&quot; &lt;3");
        assert_eq!(escape("+1 555"), "%2B1%20555");
        assert!(bye("Hang up.") && bye("goodbye") && !bye("hang up the washing"));
        assert_eq!(tunnel_url("2026-01-01 INF |  https://quiet-river-1234.trycloudflare.com                 |"), Some("https://quiet-river-1234.trycloudflare.com".into()));
        assert_eq!(tunnel_url("INF Requesting new quick Tunnel on trycloudflare.com..."), None);
        assert_eq!(tunnel_url("see https://github.com/cloudflare/cloudflared"), None);
    }
}

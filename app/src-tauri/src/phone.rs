//! Phone dashboard: a small web page on the local network (http://<this PC>:7431) where a paired
//! phone can send tasks (they queue like background tasks), reply, answer approvals and stop.
//! Off by default (Settings > Phone). A 6-digit pairing code, new each time it's switched on, gives
//! the phone a token; 5 wrong codes lock pairing for a minute. Only private-network addresses are
//! answered. Plain HTTP on the LAN: anyone who can watch that network's traffic could see the token.

use crate::{brain, queue};
use axum::extract::{ConnectInfo, Json};
use axum::http::{HeaderMap, StatusCode};
use axum::response::{Html, IntoResponse, Response};
use axum::routing::{get, post};
use axum::Router;
use reach_core::config;
use serde_json::{json, Value};
use std::net::{IpAddr, SocketAddr};
use std::sync::Mutex;
use std::time::{Duration, Instant};

pub const PORT: u16 = 7431;
const PAGE: &str = include_str!("phone.html");

struct Pairing { code: String, tokens: Vec<String>, fails: u32, locked: Option<Instant> }
static PAIR: Mutex<Option<Pairing>> = Mutex::new(None);
static SHUTDOWN: Mutex<Option<tokio::sync::oneshot::Sender<()>>> = Mutex::new(None);

/// Home and office networks only: loopback, 10/8, 172.16/12, 192.168/16, link-local, IPv6 ULA and link-local.
pub fn private(ip: IpAddr) -> bool {
    match ip {
        IpAddr::V4(v) => v.is_loopback() || v.is_private() || v.is_link_local(),
        IpAddr::V6(v) => match v.to_ipv4_mapped() {
            Some(v4) => private(IpAddr::V4(v4)),
            None => v.is_loopback() || (v.segments()[0] & 0xfe00) == 0xfc00 || (v.segments()[0] & 0xffc0) == 0xfe80,
        },
    }
}

/// This PC's address on the network (no packet is sent: the OS just picks the interface).
fn lan_ip() -> Option<IpAddr> {
    let s = std::net::UdpSocket::bind("0.0.0.0:0").ok()?;
    s.connect("8.8.8.8:80").ok()?;
    s.local_addr().ok().map(|a| a.ip())
}

fn code() -> String {
    let n = u32::from_str_radix(&reach_core::util::random_hex(8), 16).unwrap_or(0) % 1_000_000;
    format!("{n:06}")
}

fn authed(h: &HeaderMap) -> bool {
    let Some(t) = h.get("x-nebula-token").and_then(|v| v.to_str().ok()) else { return false };
    PAIR.lock().unwrap().as_ref().is_some_and(|p| p.tokens.iter().any(|k| k.len() == t.len() && k.bytes().zip(t.bytes()).fold(0u8, |d, (a, b)| d | (a ^ b)) == 0))
}

fn err(code: StatusCode, text: &str) -> Response { (code, Json(json!({ "error": text }))).into_response() }

/// Runs blocking app work (starting a CLI, writing files) off the server's threads.
async fn blocking<T: Send + 'static>(f: impl FnOnce() -> T + Send + 'static) -> T {
    tokio::task::spawn_blocking(f).await.expect("phone worker")
}

async fn pair(ConnectInfo(from): ConnectInfo<SocketAddr>, Json(b): Json<Value>) -> Response {
    if !private(from.ip()) { return err(StatusCode::FORBIDDEN, "local network only"); }
    let mut g = PAIR.lock().unwrap();
    let Some(p) = g.as_mut() else { return err(StatusCode::SERVICE_UNAVAILABLE, "off") };
    if p.locked.is_some_and(|t| t > Instant::now()) { return err(StatusCode::TOO_MANY_REQUESTS, "Too many tries. Wait a minute."); }
    if b["code"].as_str().map(str::trim) == Some(p.code.as_str()) {
        let token = reach_core::util::random_hex(32);
        p.tokens.push(token.clone());
        p.fails = 0;
        config::log(&format!("phone paired from {}", from.ip()));
        return Json(json!({ "token": token })).into_response();
    }
    p.fails += 1;
    if p.fails >= 5 { p.fails = 0; p.locked = Some(Instant::now() + Duration::from_secs(60)); }
    err(StatusCode::UNAUTHORIZED, "Wrong code")
}

/// What the page shows: the open run, its recent messages, an approval waiting, the queue.
fn state() -> Value {
    let run = brain::current();
    let mut items = Vec::new();
    let mut approval = Value::Null;
    if let Some((id, _, _)) = &run {
        let waiting = brain::pending_approval();
        for e in brain::load_run(id.clone()).unwrap_or_default() {
            let s = |k: &str| e[k].as_str().unwrap_or("").to_string();
            match e["type"].as_str().unwrap_or("") {
                "start" => items.push(json!({ "role": "user", "text": s("task") })),
                "user" => items.push(json!({ "role": "user", "text": s("text") })),
                "text" => items.push(json!({ "role": "agent", "text": s("text") })),
                "status" => items.push(json!({ "role": "info", "text": s("text") })),
                "approval" => {
                    items.push(json!({ "role": "info", "text": format!("Asked to approve: {}", s("action")) }));
                    if e["id"].as_u64().map(|i| i as u32) == waiting {
                        approval = json!({ "id": e["id"], "action": s("action"), "where": s("where"), "content": s("content") });
                    }
                }
                _ => {}
            }
        }
    }
    let skip = items.len().saturating_sub(30);
    json!({
        "run": run.map(|(id, task, state)| json!({ "id": id, "task": task, "state": state })),
        "items": items.split_off(skip), "approval": approval, "queue": queue::list(),
    })
}

async fn api(ConnectInfo(from): ConnectInfo<SocketAddr>, h: HeaderMap, axum::extract::Path(what): axum::extract::Path<String>, body: axum::body::Bytes) -> Response {
    if !private(from.ip()) { return err(StatusCode::FORBIDDEN, "local network only"); }
    if !authed(&h) { return err(StatusCode::UNAUTHORIZED, "Pair again"); }
    let b: Value = serde_json::from_slice(&body).unwrap_or(Value::Null);
    let text = b["text"].as_str().unwrap_or("").to_string();
    let r: Result<Value, String> = match what.as_str() {
        "state" => Ok(blocking(state).await),
        "task" => blocking(move || queue::add(&text)).await.map(|r| json!({ "result": r })),
        "reply" => blocking(move || brain::send_message(text, None)).await.map(|_| json!({})),
        "stop" => { blocking(|| brain::stop("phone")).await; Ok(json!({})) }
        "approve" => {
            let (id, d) = (b["id"].as_u64().unwrap_or(0) as u32, b["decision"].as_str().unwrap_or("deny").to_string());
            if d != "approve" && d != "deny" { Err("decision must be approve or deny".into()) } else { brain::answer_approval(id, d, None).map(|_| json!({})) }
        }
        _ => return err(StatusCode::NOT_FOUND, "no such thing"),
    };
    match r { Ok(v) => Json(v).into_response(), Err(e) => err(StatusCode::BAD_REQUEST, &e) }
}

fn start() -> Result<(), String> {
    let l = std::net::TcpListener::bind(("0.0.0.0", PORT)).map_err(|e| format!("Port {PORT} is busy: {e}"))?;
    l.set_nonblocking(true).map_err(|e| e.to_string())?;
    *PAIR.lock().unwrap() = Some(Pairing { code: code(), tokens: Vec::new(), fails: 0, locked: None });
    let (tx, rx) = tokio::sync::oneshot::channel::<()>();
    *SHUTDOWN.lock().unwrap() = Some(tx);
    std::thread::Builder::new().name("nebula-phone".into()).spawn(move || {
        let rt = tokio::runtime::Builder::new_multi_thread().worker_threads(2).enable_io().enable_time().build().expect("tokio");
        rt.block_on(async move {
            let l = tokio::net::TcpListener::from_std(l).expect("listener");
            let app = Router::new()
                .route("/", get(|ConnectInfo(from): ConnectInfo<SocketAddr>| async move {
                    if private(from.ip()) { Html(PAGE).into_response() } else { err(StatusCode::FORBIDDEN, "local network only") }
                }))
                .route("/api/pair", post(pair))
                .route("/api/{what}", post(api));
            let _ = axum::serve(l, app.into_make_service_with_connect_info::<SocketAddr>())
                .with_graceful_shutdown(async { let _ = rx.await; }).await;
        });
    }).map_err(|e| e.to_string())?;
    config::log(&format!("phone dashboard on port {PORT}"));
    Ok(())
}

fn stop() {
    if let Some(tx) = SHUTDOWN.lock().unwrap().take() { let _ = tx.send(()); }
    *PAIR.lock().unwrap() = None;
}

/// At app start: back on if it was on.
pub fn init() { if config::get().phone { if let Err(e) = start() { config::log(&format!("phone: {e}")); } } }

#[tauri::command]
pub fn phone_state() -> Value {
    let p = PAIR.lock().unwrap();
    json!({
        "on": p.is_some(),
        "url": p.as_ref().and(lan_ip()).map(|ip| format!("http://{ip}:{PORT}")),
        "code": p.as_ref().map(|p| p.code.clone()),
    })
}

#[tauri::command]
pub fn set_phone(on: bool) -> Result<Value, String> {
    stop();
    if on { start()?; }
    config::update(|c| c.phone = on);
    Ok(phone_state())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_private_networks() {
        for ok in ["127.0.0.1", "10.0.0.5", "172.20.1.1", "192.168.1.20", "169.254.3.3", "::1", "fd12::1", "fe80::1", "::ffff:192.168.0.9"] {
            assert!(private(ok.parse().unwrap()), "{ok}");
        }
        for bad in ["8.8.8.8", "172.32.0.1", "100.64.0.1", "2001:db8::1", "::ffff:1.1.1.1"] {
            assert!(!private(bad.parse().unwrap()), "{bad}");
        }
        assert_eq!(code().len(), 6);
    }
}

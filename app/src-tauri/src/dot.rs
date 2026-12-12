//! The Jarvis Dot: a floating orb (window "dot", the same page) on top of everything. Click it, or
//! press Ctrl+Alt+J anywhere, to call Nebula: the microphone opens and every reply is spoken until
//! you hang up. Nebula can call you too: the main window asks it to ring when a task ends, needs
//! you or a timer goes off while you aren't looking; answer and Nebula says why it called.

use reach_core::config;
use serde_json::{json, Value};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use tauri::{Emitter, Manager};

struct Ring { id: u64, text: String, say: String }
struct Call { on: bool, since: u64, mic_was: bool, ring: Option<Ring>, missed: Option<String> }
static CALL: Mutex<Call> = Mutex::new(Call { on: false, since: 0, mic_was: false, ring: None, missed: None });
static SEQ: AtomicU64 = AtomicU64::new(0);

/// The orb alone, and the open card (logical px).
const SMALL: f64 = 92.0;
const BIG: (f64, f64) = (340.0, 480.0);
/// An unanswered call becomes a missed call after this long.
const RING_SECS: u64 = 30;

fn now_ms() -> u64 { std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis() as u64).unwrap_or(0) }
fn lock() -> std::sync::MutexGuard<'static, Call> { CALL.lock().unwrap_or_else(|e| e.into_inner()) }

pub fn state() -> Value {
    let c = lock();
    let missed = c.missed.clone();
    let v = json!({ "on": c.on, "since": c.since, "ringing": c.ring.as_ref().map(|r| r.text.clone()), "missed": missed });
    drop(c);
    let mut v = v;
    v["phone"] = crate::tel::active().into();
    v
}
/// An unanswered phone call shows on the Dot like an unanswered ring.
pub fn missed(why: String) { if !why.is_empty() { lock().missed = Some(why); emit(); } }
pub fn emit() { if let Some(a) = crate::APP.get() { let _ = a.emit("call", state()); } }
fn speak(text: String) { if !text.is_empty() { tauri::async_runtime::spawn(async move { let _ = crate::voice::speak(text).await; }); } }

/// Bottom right of the main screen, above the taskbar.
pub fn open(app: &tauri::AppHandle) -> Result<(), String> {
    if let Some(w) = app.get_webview_window("dot") { let _ = w.show(); return Ok(()); }
    let mut b = tauri::WebviewWindowBuilder::new(app, "dot", tauri::WebviewUrl::App("index.html".into()))
        .title("Jarvis Dot").inner_size(SMALL, SMALL).resizable(false).decorations(false).transparent(true).shadow(false)
        .always_on_top(true).skip_taskbar(true).focused(false);
    if let Ok(Some(m)) = app.primary_monitor() {
        let s = m.scale_factor();
        b = b.position(m.size().width as f64 / s - SMALL - 24.0, m.size().height as f64 / s - SMALL - 72.0);
    }
    b.build().map(|_| ()).map_err(|e| e.to_string())
}

/// Grow into the card or shrink back to the orb, keeping the bottom-right corner where it is
/// (and the whole window on its screen).
fn size(big: bool) {
    let Some(w) = crate::APP.get().and_then(|a| a.get_webview_window("dot")) else { return };
    let (Ok(pos), Ok(cur), Ok(s)) = (w.outer_position(), w.outer_size(), w.scale_factor()) else { return };
    let (lw, lh) = if big { BIG } else { (SMALL, SMALL) };
    let (nw, nh) = ((lw * s) as i32, (lh * s) as i32);
    let (mut x, mut y) = (pos.x + cur.width as i32 - nw, pos.y + cur.height as i32 - nh);
    if let Ok(Some(m)) = w.current_monitor() {
        let (mx, my, mw, mh) = (m.position().x, m.position().y, m.size().width as i32, m.size().height as i32);
        x = x.clamp(mx, (mx + mw - nw).max(mx));
        y = y.clamp(my, (my + mh - nh).max(my));
    }
    let _ = w.set_size(tauri::PhysicalSize::new(nw, nh));
    let _ = w.set_position(tauri::PhysicalPosition::new(x, y));
    let _ = w.show();
}

fn start(say: String) {
    {
        let mut c = lock();
        if !c.on { c.mic_was = config::get().wake; c.since = now_ms(); }
        c.on = true; c.ring = None; c.missed = None;
    }
    crate::voice::hush();
    if !config::get().wake { if let Err(e) = crate::wake::set_wake(true) { config::log(&format!("dot call mic: {e}")); } }
    size(true);
    emit();
    speak(say);
}

fn end() {
    let mic_was = { let mut c = lock(); let was = c.mic_was; let on = std::mem::replace(&mut c.on, false); c.ring = None; on.then_some(was) };
    crate::voice::hush();
    if mic_was == Some(false) { let _ = crate::wake::set_wake(false); }
    size(false);
    emit();
}

/// Ctrl+Alt+J: answer a ringing call, hang up a call, or start one.
pub fn toggle() {
    let (ringing, on) = { let c = lock(); (c.ring.is_some(), c.on) };
    if ringing { call_answer() } else if on { end() } else {
        if let Some(a) = crate::APP.get() { let _ = open(a); }
        start(String::new());
    }
}

#[tauri::command]
pub fn dot_show(app: tauri::AppHandle, on: bool) -> Result<(), String> {
    config::update(|c| c.dot = on);
    if on { open(&app) } else { end(); if let Some(w) = app.get_webview_window("dot") { let _ = w.close(); } Ok(()) }
}

/// The orb clicked open, or the card closed (which also clears a missed call).
#[tauri::command]
pub fn dot_expand(big: bool) {
    if !big { lock().missed = None; }
    size(big);
    if !big { emit(); }
}

#[tauri::command]
pub fn call_state() -> Value { state() }

#[tauri::command]
pub fn call_start() { start(String::new()) }

#[tauri::command]
pub fn call_end() { end() }

/// Nebula calls you: ring the Dot with `text` on it, and say `say` once you answer. Already on a
/// call, it just says it. False when the Dot or its calls are switched off.
#[tauri::command]
pub fn call_ring(app: tauri::AppHandle, text: String, say: String) -> Result<bool, String> {
    let c = config::get();
    if !c.dot_calls { return Ok(false); }
    if lock().on || crate::tel::active() { speak(say); return Ok(true); } // already talking: just say it
    if c.tel && crate::tel::ring(text.clone(), say.clone()) { return Ok(true); } // ring the iPhone instead
    if !c.dot { return Ok(false); }
    open(&app)?;
    let id = SEQ.fetch_add(1, Ordering::Relaxed) + 1;
    { let mut c = lock(); c.ring = Some(Ring { id, text, say }); c.missed = None; }
    crate::voice::ring();
    size(true);
    emit();
    std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_secs(RING_SECS));
        let missed = { let mut c = lock(); if c.ring.as_ref().is_some_and(|r| r.id == id) { c.ring.take().map(|r| r.text) } else { None } };
        if let Some(t) = missed { lock().missed = Some(t); crate::voice::hush(); size(false); emit(); }
    });
    Ok(true)
}

#[tauri::command]
pub fn call_answer() {
    let Some(r) = lock().ring.take() else { return };
    start(r.say);
}

#[tauri::command]
pub fn call_decline() {
    if lock().ring.take().is_none() { return; }
    crate::voice::hush();
    size(false);
    emit();
}

//! Nebula app: Tauri window + reach-core engine and MCP server in-process. The brain
//! (claude CLI) gets this process's server on a random loopback port with a fresh token.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod brain;
mod code;
mod desk;
mod dot;
mod knowledge;
mod attach;
mod projects;
mod memory;
mod phone;
mod queue;
mod routines;
mod wake;
mod prompts;
mod settings;
mod strings;
mod tel;
mod update;
mod voice;

use reach_core::{config, server, Engine};
use std::path::PathBuf;
use std::sync::{Arc, OnceLock};
use tauri::Emitter;
use windows::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_CONTROL, VK_ESCAPE, VK_MENU, VK_SPACE};

pub static APP: OnceLock<tauri::AppHandle> = OnceLock::new();
/// (port, token) of the in-process MCP server.
pub static MCP: OnceLock<(u16, String)> = OnceLock::new();

/// From the physical keyboard, wherever focus is: Ctrl+Alt+Esc stops the run; Ctrl+Alt+Space
/// (Jarvis mode) mutes or unmutes Nebula's microphone; Ctrl+Alt+J calls Nebula through the Dot.
fn hotkey(vk: u32, down: bool) -> bool {
    const VK_J: u32 = 0x4A;
    if !down || (vk != VK_ESCAPE.0 as u32 && vk != VK_SPACE.0 as u32 && vk != VK_J) { return false; }
    let held = |k: i32| unsafe { GetAsyncKeyState(k) } < 0;
    if !(held(VK_CONTROL.0 as i32) && held(VK_MENU.0 as i32)) { return false; }
    if vk == VK_J {
        if !config::get().dot { return false; }
        std::thread::spawn(dot::toggle);
        return true;
    }
    if vk == VK_SPACE.0 as u32 {
        if !config::get().jarvis { return false; }
        std::thread::spawn(wake::toggle);
        return true;
    }
    reach_core::stop(); // instant; the rest runs off the hook thread
    std::thread::spawn(|| {
        brain::stop("hotkey");
        if let Some(a) = APP.get() { let _ = a.emit("hotkey-stop", ()); }
    });
    true
}

/// "Hey Nebula": bring Nebula forward (the HUD when it's open, otherwise the main window's Jarvis screen).
pub fn jarvis_listen() {
    use tauri::Manager;
    let Some(a) = APP.get() else { return };
    if let Some(h) = a.get_webview_window("hud") { let _ = h.show(); let _ = h.set_focus(); return; }
    if let Some(w) = a.get_webview_window("main") { let _ = w.unminimize(); let _ = w.show(); let _ = w.set_focus(); }
    let _ = a.emit("jarvis-listen", ());
}

/// The HUD: a small always-on-top window at the top right of the main screen (the same page, label "hud").
fn open_hud(app: &tauri::AppHandle) -> Result<(), String> {
    use tauri::Manager;
    if let Some(w) = app.get_webview_window("hud") { let _ = w.show(); return Ok(()); }
    let (w, h) = (380.0, 156.0);
    let mut b = tauri::WebviewWindowBuilder::new(app, "hud", tauri::WebviewUrl::App("index.html".into()))
        .title("Nebula HUD").inner_size(w, h).resizable(false).decorations(false).always_on_top(true)
        .skip_taskbar(true).focused(false);
    if let Ok(Some(m)) = app.primary_monitor() {
        let s = m.scale_factor();
        b = b.position(m.size().width as f64 / s - w - 24.0, 24.0);
    }
    b.build().map(|_| ()).map_err(|e| e.to_string())
}

#[tauri::command]
fn hud_show(app: tauri::AppHandle, on: bool) -> Result<(), String> {
    use tauri::Manager;
    config::update(|c| c.hud = on);
    if on { open_hud(&app) } else { if let Some(w) = app.get_webview_window("hud") { let _ = w.close(); } Ok(()) }
}

/// The HUD's Open button: the main window to the front.
#[tauri::command]
fn show_main(app: tauri::AppHandle) {
    use tauri::Manager;
    if let Some(w) = app.get_webview_window("main") { let _ = w.unminimize(); let _ = w.show(); let _ = w.set_focus(); }
}

fn main() {
    reach_core::dpi::make_aware();
    // The app keeps its own Nebula home, so it never fights a CLI server over ~/.nebula.
    if std::env::var("REACH_HOME").map(|h| h.is_empty()).unwrap_or(true) {
        let base = std::env::var("LOCALAPPDATA").unwrap_or_else(|_| ".".into());
        std::env::set_var("REACH_HOME", PathBuf::from(base).join("Nebula"));
    }
    let fresh = !config::path("config.json").exists();
    config::load();
    if fresh { config::update(|c| { c.motion = "fast".into(); c.auto_path = false; }); }
    config::update(|c| c.paused = false);

    let _ = reach_core::yield_::KEY_LISTENER.set(hotkey);
    if std::env::var("REACH_TEST_HOTKEY").as_deref() == Ok("1") { reach_core::yield_::LISTEN_INJECTED.store(true, std::sync::atomic::Ordering::Relaxed); }
    reach_core::yield_::start();
    let _ = reach_core::overlay::ANSWER.set(brain::answer_from_pill);
    reach_core::overlay::start();
    let engine = Engine::start();
    reach_core::events::subscribe(brain::on_event);
    let _ = reach_core::guard::HOOK.set(brain::guard);
    let token = reach_core::util::random_hex(32);
    let port = std::net::TcpListener::bind(("127.0.0.1", 0)).map_err(|e| e.to_string())
        .and_then(|l| server::start(engine, l, server::Opts { token: Some(token.clone()), hook: Some(Arc::new(brain::gate)), extra_tools: [vec![brain::approval_tool(), code::permission_tool()], memory::tools(), knowledge::tools()].concat(), after: Some(Arc::new(brain::flag_injection)) }))
        .unwrap_or_else(|e| { config::log(&format!("app server: {e}")); 0 });
    let _ = brain::write_mcp_config(port, &token);
    brain::drop_temp_runs(); // temporary chats from the last session
    let _ = MCP.set((port, token));
    config::log(&format!("app started, MCP on 127.0.0.1:{port}"));

    tauri::Builder::default()
        .setup(|app| {
            use tauri::Manager;
            let _ = APP.set(app.handle().clone());
            if let Some(w) = app.get_webview_window("main") {
                settings::apply_theme(&w);
                // title bar and taskbar icon follow Windows' taskbar theme (#111 on light, white on dark)
                if let Ok(h) = w.hwnd() { let h = h.0 as isize; reach_core::brand::watch(move |light| reach_core::brand::set_window_icons(h, light)); }
                // tests only: open at "x,y" (physical px), so a test window never shows up on the user's screen first
                if let Some((x, y)) = std::env::var("REACH_WINDOW_POS").ok().and_then(|v| { let (x, y) = v.split_once(',')?; Some((x.trim().parse::<i32>().ok()?, y.trim().parse::<i32>().ok()?)) }) {
                    let _ = w.set_position(tauri::PhysicalPosition::new(x, y));
                }
                let _ = w.show();
            }
            update::start();
            phone::init();
            wake::init();
            routines::start_scheduler();
            if config::get().hud { if let Err(e) = open_hud(app.handle()) { config::log(&format!("hud: {e}")); } }
            if config::get().dot { if let Err(e) = dot::open(app.handle()) { config::log(&format!("dot: {e}")); } }
            tel::init();
            Ok(())
        })
        // closing the main window quits Nebula, HUD included
        .on_window_event(|w, e| if w.label() == "main" { if let tauri::WindowEvent::CloseRequested { .. } = e { tauri::Manager::app_handle(w).exit(0); } })
        .invoke_handler(tauri::generate_handler![
            brain::check_brain, brain::start_task, brain::send_message, brain::stop_task, brain::take_over, brain::resume, brain::get_speed, brain::set_speed, brain::list_runs, brain::load_run, brain::rename_run, brain::delete_run, brain::open_run_folder, brain::answer_approval, brain::get_brain, brain::set_brain,
            desk::app_icon, desk::list_screens, desk::screen_thumb,
            settings::get_settings, settings::set_setting, settings::open_home, settings::set_titlebar, settings::system_stats, settings::media_key, settings::lock_pc, voice::speak, voice::hush, voice::voice_state,
            memory::get_memory, memory::add_memory, memory::delete_memory,
            queue::queue_task, queue::get_queue, queue::remove_queued, queue::run_next,
            phone::phone_state, phone::set_phone, hud_show, show_main,
            dot::dot_show, dot::dot_expand, dot::call_state, dot::call_start, dot::call_end, dot::call_ring, dot::call_answer, dot::call_decline, tel::tel_state, tel::tel_test,
            code::code_send, code::code_stop, code::code_clear, code::code_answer, code::code_shell, code::code_terminal,
            routines::get_routines, routines::save_routine, routines::delete_routine,
            knowledge::get_knowledge, knowledge::add_knowledge, knowledge::remove_knowledge, knowledge::pick_folder, attach::save_paste, attach::pick_files, projects::list_projects, projects::save_project, projects::delete_project,
            wake::wake_state, wake::set_wake,
            update::update_state, update::update_check, update::update_install, update::update_cancel, update::update_run, update::update_skip, update::update_later, update::update_open
        ])
        .run(tauri::generate_context!())
        .expect("error while running Nebula");
}

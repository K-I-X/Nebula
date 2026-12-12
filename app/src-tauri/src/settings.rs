//! Settings screen commands, and the native title bar coloured to match the app theme.
use crate::strings;
use reach_core::config;
use serde_json::{json, Value};

#[tauri::command]
pub fn get_settings() -> Value {
    let c = config::get();
    json!({
        "speed": c.motion, "pauseOnUser": c.pause_on_user, "pauseIdleMs": c.user_pause_idle_ms,
        "agentCursor": c.agent_cursor, "cursorRipple": c.cursor_ripple, "maxDim": c.max_dim, "theme": c.theme,
        "updateAuto": c.update_auto, "updateBeta": c.update_beta, "jarvis": c.jarvis, "hud": c.hud, "localModel": c.local_model,
        "dot": c.dot, "dotCalls": c.dot_calls, "azureVoice": c.azure_voice, "azureRegion": c.azure_region, "azureKeySet": !c.azure_key.is_empty(), "voice": c.voice, "geminiVoice": c.gemini_voice, "geminiKeySet": !c.gemini_key.is_empty(),
        "aboutMe": c.about_me, "answerStyle": c.answer_style, "personality": c.personality,
        // the auth token and PIN never go back to the window, only whether they're set
        "tel": c.tel, "telSid": c.tel_sid, "telFrom": c.tel_from, "telTo": c.tel_to, "telTokenSet": !c.tel_token.is_empty(), "telPinSet": !c.tel_pin.is_empty(),
        "home": config::path("").display().to_string(), "version": env!("CARGO_PKG_VERSION"),
    })
}

/// One setting from the Settings screen. Only these keys can be changed from the UI.
#[tauri::command]
pub fn set_setting(window: tauri::WebviewWindow, key: String, value: Value) -> Result<(), String> {
    let bad = || strings::VALUE_NOT_ALLOWED.to_string();
    match key.as_str() {
        "pauseOnUser" => { let v = value.as_bool().ok_or_else(bad)?; config::update(|c| c.pause_on_user = v) }
        "agentCursor" => { let v = value.as_bool().ok_or_else(bad)?; config::update(|c| c.agent_cursor = v) }
        "cursorRipple" => { let v = value.as_bool().ok_or_else(bad)?; config::update(|c| c.cursor_ripple = v) }
        "updateAuto" => { let v = value.as_bool().ok_or_else(bad)?; config::update(|c| c.update_auto = v) }
        "jarvis" => { let v = value.as_bool().ok_or_else(bad)?; config::update(|c| c.jarvis = v) }
        "aboutMe" | "answerStyle" => {
            let v = value.as_str().ok_or_else(bad)?.trim().to_string();
            if v.chars().count() > 1500 { return Err(strings::PERSONAL_TOO_LONG.into()); }
            config::update(|c| if key == "aboutMe" { c.about_me = v } else { c.answer_style = v })
        }
        "personality" => {
            let v = value.as_str().filter(|v| strings::PERSONALITIES.contains(v)).ok_or_else(bad)?.to_string();
            config::update(|c| c.personality = v)
        }
        "voice" => { let v = value.as_str().filter(|v| ["alan", "azure", "gemini"].contains(v)).ok_or_else(bad)?.to_string(); config::update(|c| c.voice = v) }
        "geminiVoice" => { let v = value.as_str().filter(|v| crate::voice::GEMINI_VOICES.contains(v)).ok_or_else(bad)?.to_string(); config::update(|c| c.gemini_voice = v) }
        "geminiKey" => {
            let v = value.as_str().ok_or_else(bad)?.trim().to_string();
            if !v.is_empty() && !crate::voice::valid_gemini_key(&v) { return Err(strings::GEMINI_BAD_KEY.into()); }
            config::update(|c| c.gemini_key = v)
        }
        "azureVoice" => { let v = value.as_str().filter(|v| crate::voice::AZURE_VOICES.contains(v)).ok_or_else(bad)?.to_string(); config::update(|c| c.azure_voice = v) }
        "azureKey" => {
            let v = value.as_str().ok_or_else(bad)?.trim().to_string();
            if !v.is_empty() && !crate::voice::valid_azure_key(&v) { return Err(strings::AZURE_BAD_KEY.into()); }
            config::update(|c| c.azure_key = v)
        }
        "azureRegion" => {
            let v = value.as_str().ok_or_else(bad)?.trim().to_ascii_lowercase().replace(' ', "");
            if !v.is_empty() && !crate::voice::valid_azure_region(&v) { return Err(strings::AZURE_BAD_REGION.into()); }
            config::update(|c| c.azure_region = v)
        }
        "dotCalls" => { let v = value.as_bool().ok_or_else(bad)?; config::update(|c| c.dot_calls = v) }
        "tel" => {
            let v = value.as_bool().ok_or_else(bad)?;
            config::update(|c| c.tel = v);
            if v { crate::tel::start() } else { crate::tel::stop() }
        }
        "telSid" | "telToken" | "telFrom" | "telTo" | "telPin" => {
            let v = value.as_str().map(str::trim).ok_or_else(bad)?.to_string();
            let ok = match key.as_str() { "telSid" => crate::tel::valid_sid(&v), "telToken" => crate::tel::valid_token(&v), "telPin" => crate::tel::valid_pin(&v), _ => crate::tel::valid_number(&v) };
            if !ok { return Err(bad()); }
            config::update(|c| match key.as_str() { "telSid" => c.tel_sid = v, "telToken" => c.tel_token = v, "telFrom" => c.tel_from = v, "telTo" => c.tel_to = v, _ => c.tel_pin = v });
            // new details take effect at once if the line is on
            if config::get().tel && key != "telPin" { crate::tel::start(); }
        }
        "localModel" => {
            // an Ollama model name: letters, digits and . _ - : / only (it's passed to Codex on the command line)
            let v = value.as_str().map(str::trim).filter(|v| !v.is_empty() && v.len() <= 80 && v.chars().all(|c| c.is_ascii_alphanumeric() || "._-:/".contains(c))).ok_or_else(bad)?.to_string();
            config::update(|c| c.local_model = v)
        }
        "updateBeta" => {
            let v = value.as_bool().ok_or_else(bad)?;
            config::update(|c| c.update_beta = v);
            std::thread::spawn(|| crate::update::check(false, false));
        }
        "pauseIdleMs" => {
            let v = value.as_i64().filter(|v| (500..=10_000).contains(v)).ok_or_else(bad)?;
            config::update(|c| c.user_pause_idle_ms = v)
        }
        "maxDim" => {
            let v = value.as_i64().filter(|v| [1024, 1280, 1600, 1920].contains(v)).ok_or_else(bad)? as i32;
            config::update(|c| c.max_dim = v)
        }
        "theme" => {
            let v = value.as_str().filter(|v| ["system", "light", "dark", "space"].contains(v)).ok_or_else(bad)?.to_string();
            config::update(|c| c.theme = v);
            apply_theme(&window);
        }
        _ => return Err(strings::UNKNOWN_SETTING.into()),
    }
    Ok(())
}

/// Light or dark for this window only, from the Theme setting ("system" follows Windows).
/// The page follows through prefers-color-scheme, and the title bar through set_titlebar.
pub fn apply_theme(window: &tauri::WebviewWindow) {
    let t = match config::get().theme.as_str() { "light" => Some(tauri::Theme::Light), "dark" | "space" => Some(tauri::Theme::Dark), _ => None };
    let _ = window.set_theme(t);
}

/// The Jarvis screen's system readout: CPU load since the last call, memory in use, drive C: and uptime (seconds).
#[tauri::command]
pub fn system_stats() -> Value {
    use windows::Win32::Foundation::FILETIME;
    use windows::Win32::System::SystemInformation::{GlobalMemoryStatusEx, MEMORYSTATUSEX};
    use windows::Win32::System::Threading::GetSystemTimes;
    static PREV: std::sync::Mutex<Option<(u64, u64)>> = std::sync::Mutex::new(None);
    let n = |f: FILETIME| (f.dwHighDateTime as u64) << 32 | f.dwLowDateTime as u64;
    let (mut idle, mut kernel, mut user) = (FILETIME::default(), FILETIME::default(), FILETIME::default());
    let mut cpu = Value::Null;
    if unsafe { GetSystemTimes(Some(&mut idle), Some(&mut kernel), Some(&mut user)) }.is_ok() {
        let (i, t) = (n(idle), n(kernel) + n(user)); // kernel time includes idle time
        let mut p = PREV.lock().unwrap_or_else(|e| e.into_inner());
        if let Some((pi, pt)) = *p { if t > pt { cpu = json!((100.0 * (1.0 - (i - pi) as f64 / (t - pt) as f64)).clamp(0.0, 100.0).round()); } }
        *p = Some((i, t));
    }
    let gb = |b: u64| (b as f64 / 1_073_741_824.0 * 10.0).round() / 10.0;
    let mut m = MEMORYSTATUSEX { dwLength: std::mem::size_of::<MEMORYSTATUSEX>() as u32, ..Default::default() };
    let mem = if unsafe { GlobalMemoryStatusEx(&mut m) }.is_ok() {
        json!({ "pct": m.dwMemoryLoad, "used": gb(m.ullTotalPhys - m.ullAvailPhys), "total": gb(m.ullTotalPhys) })
    } else { Value::Null };
    let (mut free, mut total) = (0u64, 0u64);
    let disk = if unsafe { windows::Win32::Storage::FileSystem::GetDiskFreeSpaceExW(windows::core::w!("C:\\"), None, Some(&mut total), Some(&mut free)) }.is_ok() && total > 0 {
        json!({ "pct": (100 * (total - free) / total), "free": gb(free), "total": gb(total) })
    } else { Value::Null };
    let up = unsafe { windows::Win32::System::SystemInformation::GetTickCount64() } / 1000;
    json!({ "cpu": cpu, "mem": mem, "disk": disk, "up": up, "net": net(), "bat": battery(), "procs": processes() })
}

/// Presses a media or volume key for the Jarvis screen's media controls and voice commands
/// ("next song", "volume up"): the same keys as on a media keyboard, so they work with any player.
#[tauri::command]
pub fn media_key(key: String) -> Result<(), String> {
    use windows::Win32::UI::Input::KeyboardAndMouse::*;
    let (vk, times) = match key.as_str() {
        "play" => (VK_MEDIA_PLAY_PAUSE, 1),
        "next" => (VK_MEDIA_NEXT_TRACK, 1),
        "prev" => (VK_MEDIA_PREV_TRACK, 1),
        "stop" => (VK_MEDIA_STOP, 1),
        "up" => (VK_VOLUME_UP, 5), // each press is 2%
        "down" => (VK_VOLUME_DOWN, 5),
        "mute" => (VK_VOLUME_MUTE, 1),
        _ => return Err(format!("Unknown media key: {key}")),
    };
    let ki = |up: bool| INPUT { r#type: INPUT_KEYBOARD, Anonymous: INPUT_0 { ki: KEYBDINPUT {
        wVk: vk, wScan: 0, dwFlags: if up { KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP } else { KEYEVENTF_EXTENDEDKEY }, time: 0, dwExtraInfo: 0 } } };
    let inputs: Vec<INPUT> = (0..times).flat_map(|_| [ki(false), ki(true)]).collect();
    if unsafe { SendInput(&inputs, std::mem::size_of::<INPUT>() as i32) } as usize != inputs.len() { return Err("Windows didn't take the key press.".into()); }
    Ok(())
}

/// Locks the PC (like Windows+L), for "lock my computer".
#[tauri::command]
pub fn lock_pc() -> Result<(), String> {
    unsafe { windows::Win32::System::Shutdown::LockWorkStation() }.map_err(|e| e.to_string())
}

/// Bytes per second down and up across the physical network adapters, since the last call.
fn net() -> Value {
    use windows::Win32::NetworkManagement::IpHelper::{FreeMibTable, GetIfTable2, MIB_IF_TABLE2};
    static PREV: std::sync::Mutex<Option<(u64, u64, std::time::Instant)>> = std::sync::Mutex::new(None);
    let mut t: *mut MIB_IF_TABLE2 = std::ptr::null_mut();
    if unsafe { GetIfTable2(&mut t) }.is_err() || t.is_null() { return Value::Null; }
    let (mut down, mut upb) = (0u64, 0u64);
    unsafe {
        let rows = std::slice::from_raw_parts((*t).Table.as_ptr(), (*t).NumEntries as usize);
        // hardware adapters only, not the filter drivers stacked on them (which repeat the same bytes)
        for r in rows.iter().filter(|r| { let f = r.InterfaceAndOperStatusFlags._bitfield; f & 1 != 0 && f & 2 == 0 }) {
            down += r.InOctets;
            upb += r.OutOctets;
        }
        FreeMibTable(t as _);
    }
    let now = std::time::Instant::now();
    let mut p = PREV.lock().unwrap_or_else(|e| e.into_inner());
    let out = match *p {
        Some((d, u, at)) if now > at => {
            let s = now.duration_since(at).as_secs_f64().max(0.1);
            json!({ "down": (down.saturating_sub(d) as f64 / s).round(), "up": (upb.saturating_sub(u) as f64 / s).round() })
        }
        _ => Value::Null,
    };
    *p = Some((down, upb, now));
    out
}

/// The battery's charge and whether it's charging; null on a PC without one.
fn battery() -> Value {
    use windows::Win32::System::Power::{GetSystemPowerStatus, SYSTEM_POWER_STATUS};
    let mut s = SYSTEM_POWER_STATUS::default();
    if unsafe { GetSystemPowerStatus(&mut s) }.is_err() || s.BatteryFlag & 128 != 0 || s.BatteryLifePercent > 100 { return Value::Null; }
    // BatteryLifeTime is seconds left on battery, u32::MAX when Windows doesn't know (or it's plugged in)
    let left = if s.BatteryLifeTime == u32::MAX { Value::Null } else { json!(s.BatteryLifeTime) };
    json!({ "pct": s.BatteryLifePercent, "charging": s.ACLineStatus == 1, "saver": s.SystemStatusFlag == 1, "left": left })
}

/// How many processes are running.
fn processes() -> Value {
    let mut ids = vec![0u32; 8192];
    let mut got = 0u32;
    if unsafe { windows::Win32::System::ProcessStatus::EnumProcesses(ids.as_mut_ptr(), (ids.len() * 4) as u32, &mut got) }.is_err() { return Value::Null; }
    json!(got / 4)
}

/// Opens the folder with run history and settings in Explorer.
#[tauri::command]
pub fn open_home() -> Result<(), String> {
    std::process::Command::new("explorer.exe").arg(config::path("")).spawn().map(|_| ()).map_err(|e| e.to_string())
}

/// Paints the Windows 11 title bar in the app's own background colour (light or dark), so the
/// native frame keeps snap layouts and still matches the page. `bg` and `fg` are "#rrggbb".
#[tauri::command]
pub fn set_titlebar(window: tauri::WebviewWindow, bg: String, fg: String) -> Result<(), String> {
    use windows::Win32::Foundation::{COLORREF, HWND};
    use windows::Win32::Graphics::Dwm::{DwmSetWindowAttribute, DWMWA_BORDER_COLOR, DWMWA_CAPTION_COLOR, DWMWA_TEXT_COLOR, DWMWA_USE_IMMERSIVE_DARK_MODE};
    let rgb = |h: &str| -> Result<COLORREF, String> {
        let v = u32::from_str_radix(h.trim_start_matches('#'), 16).map_err(|_| strings::BAD_COLOUR.to_string())?;
        Ok(COLORREF(((v & 0xff) << 16) | (v & 0xff00) | ((v >> 16) & 0xff)))
    };
    let (b, f) = (rgb(&bg)?, rgb(&fg)?);
    let dark: i32 = if (b.0 & 0xff) + ((b.0 >> 8) & 0xff) + ((b.0 >> 16) & 0xff) < 384 { 1 } else { 0 };
    let hwnd = HWND(window.hwnd().map_err(|e| e.to_string())?.0 as _);
    unsafe {
        let sz = std::mem::size_of::<u32>() as u32;
        let _ = DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, &dark as *const _ as _, sz);
        let _ = DwmSetWindowAttribute(hwnd, DWMWA_CAPTION_COLOR, &b as *const _ as _, sz);
        let _ = DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, &b as *const _ as _, sz);
        let _ = DwmSetWindowAttribute(hwnd, DWMWA_TEXT_COLOR, &f as *const _ as _, sz);
    }
    Ok(())
}

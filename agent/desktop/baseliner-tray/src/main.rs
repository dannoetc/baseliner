#![windows_subsystem = "windows"]

mod broker;
mod icons;
mod snapshot;
mod startup;
mod window;

use crate::snapshot::Snapshot;
use std::ffi::c_void;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::os::windows::process::CommandExt;
use std::mem::size_of;
use std::time::{Duration, Instant};
use windows::core::PCWSTR;
use windows::Win32::Foundation::{
    CloseHandle, GetLastError, HINSTANCE, HWND, LPARAM, LRESULT, POINT, WPARAM,
    ERROR_ALREADY_EXISTS, HANDLE,
};
use windows::Win32::System::Threading::CreateMutexW;
use windows::Win32::UI::Shell::{
    Shell_NotifyIconW, NIF_ICON, NIF_INFO, NIF_MESSAGE, NIF_TIP, NIIF_ERROR, NIIF_INFO,
    NIM_ADD, NIM_DELETE, NIM_MODIFY, NIM_SETVERSION, NOTIFYICON_VERSION_4, NOTIFYICONDATAW,
};
use windows::Win32::UI::WindowsAndMessaging::{
    AppendMenuW, CreatePopupMenu, CreateWindowExW, DefWindowProcW, DestroyMenu, DestroyWindow,
    DispatchMessageW, GetCursorPos, GetMessageW, GetWindowLongPtrW, KillTimer, LoadCursorW,
    PostMessageW, PostQuitMessage, RegisterClassExW, SetForegroundWindow, SetTimer,
    SetWindowLongPtrW, ShowWindow, TrackPopupMenu, TranslateMessage, CREATESTRUCTW, CS_HREDRAW,
    CS_VREDRAW, CW_USEDEFAULT, GWLP_USERDATA, IDC_ARROW, MF_CHECKED, MF_SEPARATOR, MF_STRING,
    MSG, SW_SHOW, TPM_BOTTOMALIGN, TPM_LEFTALIGN, TPM_RIGHTBUTTON,
    WINDOW_EX_STYLE, WINDOW_STYLE, WM_APP, WM_COMMAND, WM_CONTEXTMENU, WM_CREATE, WM_DESTROY,
    WM_LBUTTONDBLCLK, WM_RBUTTONUP, WM_TIMER, WNDCLASSEXW,
};
use windows::Win32::UI::WindowsAndMessaging::DestroyIcon;

const APP_CLASS_NAME: &str = "BaselinerTrayAppWindow.v1";
const SINGLE_INSTANCE_MUTEX_NAME: &str = "Local\\BaselinerAgentTraySingleton.v1";
const DEFAULT_PIPE_NAME: &str = r"\\.\pipe\BaselinerAgent.Ui.v1";
const DEFAULT_REFRESH_SECONDS: u32 = 5;
const FALLBACK_RETRY_SECONDS: u64 = 60;
const CREATE_NO_WINDOW: u32 = 0x08000000;

const TRAY_ICON_ID: u32 = 1;
const TIMER_ID: usize = 1;
const WM_TRAYICON: u32 = WM_APP + 1;
pub const WM_DO_REFRESH: u32 = WM_APP + 2;

const ID_OPEN_STATUS: usize = 1001;
const ID_REFRESH: usize = 1002;
const ID_OPEN_LOGS: usize = 1003;
const ID_SUPPORT_BUNDLE: usize = 1004;
const ID_START_AT_LOGIN: usize = 1005;
const ID_EXIT: usize = 1006;

struct RuntimeOptions {
    config_path: String,
    state_dir: String,
    pipe_name: String,
    refresh_seconds: u32,
}

struct AppState {
    options: RuntimeOptions,
    mutex: HANDLE,
    healthy_icon: windows::Win32::UI::WindowsAndMessaging::HICON,
    offline_icon: windows::Win32::UI::WindowsAndMessaging::HICON,
    latest_snapshot: Option<Snapshot>,
    last_fallback_attempt: Option<Instant>,
    status_hwnd: HWND,
    exiting: bool,
}

impl RuntimeOptions {
    fn parse() -> Self {
        let program_data =
            std::env::var("ProgramData").unwrap_or_else(|_| String::from(r"C:\ProgramData"));
        let default_state_dir = PathBuf::from(program_data).join("Baseliner");
        let default_config_path = default_state_dir.join("agent.toml");

        let mut config_path = default_config_path.to_string_lossy().to_string();
        let mut state_dir = default_state_dir.to_string_lossy().to_string();
        let mut pipe_name = DEFAULT_PIPE_NAME.to_string();
        let mut refresh_seconds = DEFAULT_REFRESH_SECONDS;

        let args: Vec<String> = std::env::args().skip(1).collect();
        let mut index = 0usize;
        while index < args.len() {
            match args[index].as_str() {
                "--config" if index + 1 < args.len() => {
                    index += 1;
                    config_path = args[index].clone();
                }
                "--state-dir" if index + 1 < args.len() => {
                    index += 1;
                    state_dir = args[index].clone();
                }
                "--pipe-name" if index + 1 < args.len() => {
                    index += 1;
                    pipe_name = args[index].clone();
                }
                "--refresh-seconds" if index + 1 < args.len() => {
                    index += 1;
                    if let Ok(parsed) = args[index].parse::<u32>() {
                        refresh_seconds = parsed.max(2);
                    }
                }
                _ => {}
            }
            index += 1;
        }

        Self {
            config_path,
            state_dir,
            pipe_name,
            refresh_seconds,
        }
    }
}

fn main() -> Result<(), String> {
    let options = RuntimeOptions::parse();
    let mutex = acquire_single_instance()?;
    let exe_dir = current_exe_dir()?;
    let (healthy_icon, offline_icon) = icons::load_tray_icons(&exe_dir);

    unsafe {
        let instance = HINSTANCE::default();
        register_app_class(instance);
        window::register(instance.into());

        let state = Box::new(AppState {
            options,
            mutex,
            healthy_icon,
            offline_icon,
            latest_snapshot: None,
            last_fallback_attempt: None,
            status_hwnd: HWND::default(),
            exiting: false,
        });

        let class_name = wide(APP_CLASS_NAME);
        let title = wide("Baseliner Tray");
        let hwnd = CreateWindowExW(
            WINDOW_EX_STYLE::default(),
            PCWSTR(class_name.as_ptr()),
            PCWSTR(title.as_ptr()),
            WINDOW_STYLE(0),
            CW_USEDEFAULT,
            CW_USEDEFAULT,
            CW_USEDEFAULT,
            CW_USEDEFAULT,
            None,
            None,
            instance,
            Some(Box::into_raw(state) as *const c_void),
        )
        .map_err(|e| format!("create tray window: {e}"))?;

        if hwnd.is_invalid() {
            return Err(String::from("create tray window returned invalid handle"));
        }

        let mut msg = MSG::default();
        while GetMessageW(&mut msg, None, 0, 0).into() {
            let _ = TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
    }

    Ok(())
}

unsafe fn register_app_class(instance: HINSTANCE) {
    let class_name = wide(APP_CLASS_NAME);
    let wc = WNDCLASSEXW {
        cbSize: size_of::<WNDCLASSEXW>() as u32,
        style: CS_HREDRAW | CS_VREDRAW,
        lpfnWndProc: Some(app_wnd_proc),
        hInstance: instance,
        hCursor: LoadCursorW(None, IDC_ARROW).unwrap_or_default(),
        lpszClassName: PCWSTR(class_name.as_ptr()),
        ..Default::default()
    };
    let _ = RegisterClassExW(&wc);
}

unsafe fn state_ptr(hwnd: HWND) -> *mut AppState {
    GetWindowLongPtrW(hwnd, GWLP_USERDATA) as *mut AppState
}

unsafe fn state_mut(hwnd: HWND) -> Option<&'static mut AppState> {
    let ptr = state_ptr(hwnd);
    if ptr.is_null() {
        None
    } else {
        Some(&mut *ptr)
    }
}

unsafe fn add_tray_icon(hwnd: HWND, icon: windows::Win32::UI::WindowsAndMessaging::HICON) {
    let mut nid = NOTIFYICONDATAW::default();
    nid.cbSize = size_of::<NOTIFYICONDATAW>() as u32;
    nid.hWnd = hwnd;
    nid.uID = TRAY_ICON_ID;
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
    nid.uCallbackMessage = WM_TRAYICON;
    nid.hIcon = icon;
    copy_wide_into(&mut nid.szTip, "Baseliner Agent");

    let _ = Shell_NotifyIconW(NIM_ADD, &nid);
    nid.Anonymous.uVersion = NOTIFYICON_VERSION_4;
    let _ = Shell_NotifyIconW(NIM_SETVERSION, &nid);
}

unsafe fn remove_tray_icon(hwnd: HWND) {
    let mut nid = NOTIFYICONDATAW::default();
    nid.cbSize = size_of::<NOTIFYICONDATAW>() as u32;
    nid.hWnd = hwnd;
    nid.uID = TRAY_ICON_ID;
    let _ = Shell_NotifyIconW(NIM_DELETE, &nid);
}

unsafe fn update_tray_icon(hwnd: HWND, snapshot: &Snapshot, icon: windows::Win32::UI::WindowsAndMessaging::HICON) {
    let mut nid = NOTIFYICONDATAW::default();
    nid.cbSize = size_of::<NOTIFYICONDATAW>() as u32;
    nid.hWnd = hwnd;
    nid.uID = TRAY_ICON_ID;
    nid.uFlags = NIF_ICON | NIF_TIP;
    nid.hIcon = icon;
    copy_wide_into(&mut nid.szTip, &snapshot.tooltip());
    let _ = Shell_NotifyIconW(NIM_MODIFY, &nid);
}

unsafe fn show_balloon(hwnd: HWND, title: &str, message: &str, error: bool) {
    let mut nid = NOTIFYICONDATAW::default();
    nid.cbSize = size_of::<NOTIFYICONDATAW>() as u32;
    nid.hWnd = hwnd;
    nid.uID = TRAY_ICON_ID;
    nid.uFlags = NIF_INFO;
    nid.dwInfoFlags = if error { NIIF_ERROR } else { NIIF_INFO };
    copy_wide_into(&mut nid.szInfoTitle, title);
    copy_wide_into(&mut nid.szInfo, message);
    let _ = Shell_NotifyIconW(NIM_MODIFY, &nid);
}

unsafe fn refresh_snapshot(hwnd: HWND, show_success_balloon: bool) {
    let Some(state) = state_mut(hwnd) else {
        return;
    };

    match fetch_snapshot(state) {
        Ok(snapshot) => {
            let icon = if snapshot.is_offline {
                state.offline_icon
            } else {
                state.healthy_icon
            };
            update_tray_icon(hwnd, &snapshot, icon);

            if !state.status_hwnd.is_invalid() {
                window::update(state.status_hwnd, &snapshot);
            }

            state.latest_snapshot = Some(snapshot);
            if show_success_balloon {
                show_balloon(hwnd, "Baseliner Agent", "Status refreshed.", false);
            }
        }
        Err(err) => {
            let message = format!("Status refresh failed: {err}");
            show_balloon(hwnd, "Baseliner Agent", &message, true);
        }
    }
}

unsafe fn show_status_window(hwnd: HWND) {
    let Some(state) = state_mut(hwnd) else {
        return;
    };

    if state.status_hwnd.is_invalid() {
        state.status_hwnd = window::create(hwnd, state.latest_snapshot.as_ref(), state.healthy_icon);
    } else {
        if let Some(snapshot) = state.latest_snapshot.as_ref() {
            window::update(state.status_hwnd, snapshot);
        }
        let _ = ShowWindow(state.status_hwnd, SW_SHOW);
        let _ = SetForegroundWindow(state.status_hwnd);
    }
}

unsafe fn show_context_menu(hwnd: HWND) {
    let Some(state) = state_mut(hwnd) else {
        return;
    };

    let menu = CreatePopupMenu().unwrap_or_default();
    if menu.is_invalid() {
        return;
    }

    let _ = AppendMenuW(
        menu,
        MF_STRING,
        ID_OPEN_STATUS,
        PCWSTR(wide("Open Status").as_ptr()),
    );
    let _ = AppendMenuW(
        menu,
        MF_STRING,
        ID_REFRESH,
        PCWSTR(wide("Refresh").as_ptr()),
    );
    let _ = AppendMenuW(
        menu,
        MF_STRING,
        ID_OPEN_LOGS,
        PCWSTR(wide("Open Logs Folder").as_ptr()),
    );
    let _ = AppendMenuW(
        menu,
        MF_STRING,
        ID_SUPPORT_BUNDLE,
        PCWSTR(wide("Create Support Bundle").as_ptr()),
    );
    let startup_flags = if startup::is_enabled() {
        MF_STRING | MF_CHECKED
    } else {
        MF_STRING
    };
    let _ = AppendMenuW(
        menu,
        startup_flags,
        ID_START_AT_LOGIN,
        PCWSTR(wide("Start at Login").as_ptr()),
    );
    let _ = AppendMenuW(menu, MF_SEPARATOR, 0, PCWSTR::null());
    let _ = AppendMenuW(
        menu,
        MF_STRING,
        ID_EXIT,
        PCWSTR(wide("Exit").as_ptr()),
    );

    let mut pt = POINT::default();
    let _ = GetCursorPos(&mut pt);
    let _ = SetForegroundWindow(hwnd);
    let _ = TrackPopupMenu(
        menu,
        TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RIGHTBUTTON,
        pt.x,
        pt.y,
        0,
        hwnd,
        None,
    );
    let _ = DestroyMenu(menu);

    let _ = state;
}

unsafe fn handle_command(hwnd: HWND, command_id: usize) {
    let Some(state) = state_mut(hwnd) else {
        return;
    };

    match command_id {
        ID_OPEN_STATUS => show_status_window(hwnd),
        ID_REFRESH => refresh_snapshot(hwnd, true),
        ID_OPEN_LOGS => {
            let logs_dir = PathBuf::from(&state.options.state_dir).join("logs");
            let _ = open_path(&logs_dir);
        }
        ID_SUPPORT_BUNDLE => match create_support_bundle(&state.options) {
            Ok(path) => {
                let file_name = Path::new(&path)
                    .file_name()
                    .and_then(|x| x.to_str())
                    .unwrap_or(&path);
                show_balloon(
                    hwnd,
                    "Baseliner Agent",
                    &format!("Support bundle created: {file_name}"),
                    false,
                );
                let _ = open_path(Path::new(&path));
            }
            Err(err) => show_balloon(
                hwnd,
                "Baseliner Agent",
                &format!("Support bundle failed: {err}"),
                true,
            ),
        },
        ID_START_AT_LOGIN => {
            let enable = !startup::is_enabled();
            startup::set_enabled(
                enable,
                &current_exe_string().unwrap_or_default(),
                &state.options.config_path,
                &state.options.state_dir,
                &state.options.pipe_name,
                state.options.refresh_seconds,
            );
            let msg = if enable {
                "Tray autostart enabled."
            } else {
                "Tray autostart disabled."
            };
            show_balloon(hwnd, "Baseliner Agent", msg, false);
        }
        ID_EXIT => {
            state.exiting = true;
            DestroyWindow(hwnd).ok();
        }
        _ => {}
    }
}

unsafe extern "system" fn app_wnd_proc(
    hwnd: HWND,
    msg: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    match msg {
        WM_CREATE => {
            let cs = &*(lparam.0 as *const CREATESTRUCTW);
            let ptr = cs.lpCreateParams as *mut AppState;
            SetWindowLongPtrW(hwnd, GWLP_USERDATA, ptr as isize);
            if let Some(state) = state_mut(hwnd) {
                add_tray_icon(hwnd, state.healthy_icon);
                let interval_ms = state.options.refresh_seconds.saturating_mul(1000);
                let _ = SetTimer(hwnd, TIMER_ID, interval_ms, None);
                let _ = PostMessageW(hwnd, WM_DO_REFRESH, WPARAM(0), LPARAM(0));
            }
            LRESULT(0)
        }
        WM_TIMER => {
            if wparam.0 == TIMER_ID {
                refresh_snapshot(hwnd, false);
            }
            LRESULT(0)
        }
        WM_DO_REFRESH => {
            refresh_snapshot(hwnd, wparam.0 != 0);
            LRESULT(0)
        }
        WM_TRAYICON => {
            match tray_notification_code(lparam) {
                WM_LBUTTONDBLCLK => show_status_window(hwnd),
                WM_CONTEXTMENU | WM_RBUTTONUP => show_context_menu(hwnd),
                _ => {}
            }
            LRESULT(0)
        }
        WM_COMMAND => {
            handle_command(hwnd, wparam.0 & 0xFFFF);
            LRESULT(0)
        }
        window::WM_STATUS_CLOSED => {
            if let Some(state) = state_mut(hwnd) {
                state.status_hwnd = HWND::default();
            }
            LRESULT(0)
        }
        WM_DESTROY => {
            if let Some(ptr) = Some(state_ptr(hwnd)).filter(|p| !p.is_null()) {
                let mut state = Box::from_raw(ptr);
                let _ = KillTimer(hwnd, TIMER_ID);
                if !state.status_hwnd.is_invalid() {
                    let _ = DestroyWindow(state.status_hwnd);
                    state.status_hwnd = HWND::default();
                }
                remove_tray_icon(hwnd);
                let _ = CloseHandle(state.mutex);
                let _ = DestroyIcon(state.healthy_icon);
                if state.offline_icon != state.healthy_icon {
                    let _ = DestroyIcon(state.offline_icon);
                }
                SetWindowLongPtrW(hwnd, GWLP_USERDATA, 0);
                drop(state);
            }
            PostQuitMessage(0);
            LRESULT(0)
        }
        _ => DefWindowProcW(hwnd, msg, wparam, lparam),
    }
}

fn fallback_retry_due(last_attempt: Option<Instant>, now: Instant) -> bool {
    last_attempt.map_or(true, |last| {
        now.saturating_duration_since(last) >= Duration::from_secs(FALLBACK_RETRY_SECONDS)
    })
}

fn fetch_snapshot(state: &mut AppState) -> Result<Snapshot, String> {
    match broker::get_snapshot(&state.options.pipe_name) {
        Ok(snapshot) => {
            state.last_fallback_attempt = None;
            Ok(snapshot)
        }
        Err(err) => {
            let now = Instant::now();
            if !fallback_retry_due(state.last_fallback_attempt, now) {
                if let Some(cached) = state.latest_snapshot.clone() {
                    return Ok(cached.with_broker_failure(format!(
                        "cached status (broker unavailable: {err})"
                    )));
                }
            }
            state.last_fallback_attempt = Some(now);
            match invoke_agent_command(&state.options, "tray-status", &[]) {
                Ok(raw) => {
                    Ok(Snapshot::from_json(&raw, "local fallback").with_broker_failure(
                        format!("local fallback (broker unavailable: {err})"),
                    ))
                }
                Err(cli_err) => Ok(Snapshot::broker_unavailable(&err, &cli_err)),
            }
        }
    }
}

fn create_support_bundle(options: &RuntimeOptions) -> Result<String, String> {
    match broker::create_support_bundle(&options.pipe_name) {
        Ok(path) => Ok(path),
        Err(_) => {
            let output = invoke_agent_command(options, "support-bundle", &[])?;
            output
                .lines()
                .rev()
                .find(|line| !line.trim().is_empty())
                .map(|line| line.trim().to_string())
                .ok_or_else(|| String::from("support bundle command returned no output path"))
        }
    }
}

fn invoke_agent_command(
    options: &RuntimeOptions,
    command: &str,
    extra_args: &[&str],
) -> Result<String, String> {
    let agent_exe = resolve_agent_exe_path()?;
    let output = Command::new(&agent_exe)
        .creation_flags(CREATE_NO_WINDOW)
        .arg("--config")
        .arg(&options.config_path)
        .arg("--state-dir")
        .arg(&options.state_dir)
        .arg(command)
        .args(extra_args)
        .output()
        .map_err(|e| format!("start baseliner-agent.exe: {e}"))?;

    if output.status.success() {
        Ok(String::from_utf8_lossy(&output.stdout).trim().to_string())
    } else {
        let stderr = String::from_utf8_lossy(&output.stderr).trim().to_string();
        let stdout = String::from_utf8_lossy(&output.stdout).trim().to_string();
        Err(if stderr.is_empty() { stdout } else { stderr })
    }
}

fn resolve_agent_exe_path() -> Result<PathBuf, String> {
    let exe_dir = current_exe_dir()?;
    let agent_exe = exe_dir.join("baseliner-agent.exe");
    if agent_exe.exists() {
        Ok(agent_exe)
    } else {
        Err(format!(
            "baseliner-agent.exe was not found next to the tray executable: {}",
            agent_exe.display()
        ))
    }
}

fn open_path(path: &Path) -> Result<(), String> {
    if path.is_dir() {
        Command::new("explorer.exe")
            .arg(path)
            .spawn()
            .map_err(|e| format!("open path: {e}"))?;
        return Ok(());
    }

    if path.is_file() {
        let argument = format!(r#"/select,"{}""#, path.display());
        Command::new("explorer.exe")
            .arg(argument)
            .spawn()
            .map_err(|e| format!("open path: {e}"))?;
    }

    Ok(())
}

fn acquire_single_instance() -> Result<HANDLE, String> {
    let name = wide(SINGLE_INSTANCE_MUTEX_NAME);
    unsafe {
        let handle = CreateMutexW(None, false, PCWSTR(name.as_ptr()))
            .map_err(|e| format!("create mutex: {e}"))?;
        if GetLastError() == ERROR_ALREADY_EXISTS {
            let _ = CloseHandle(handle);
            std::process::exit(0);
        }
        Ok(handle)
    }
}

fn current_exe_dir() -> Result<PathBuf, String> {
    current_exe_string().and_then(|exe| {
        PathBuf::from(exe)
            .parent()
            .map(Path::to_path_buf)
            .ok_or_else(|| String::from("could not resolve install directory"))
    })
}

fn current_exe_string() -> Result<String, String> {
    std::env::current_exe()
        .map_err(|e| format!("resolve current executable: {e}"))
        .map(|path| path.to_string_lossy().to_string())
}

fn wide(value: &str) -> Vec<u16> {
    value.encode_utf16().chain(std::iter::once(0)).collect()
}

fn copy_wide_into<const N: usize>(dst: &mut [u16; N], value: &str) {
    dst.fill(0);
    for (idx, code_unit) in value.encode_utf16().take(N.saturating_sub(1)).enumerate() {
        dst[idx] = code_unit;
    }
}

fn tray_notification_code(lparam: LPARAM) -> u32 {
    (lparam.0 as u32) & 0xFFFF
}

#[cfg(test)]
mod tests {
    use super::{fallback_retry_due, tray_notification_code};
    use std::time::{Duration, Instant};
    use windows::Win32::Foundation::LPARAM;
    use windows::Win32::UI::WindowsAndMessaging::{WM_CONTEXTMENU, WM_LBUTTONDBLCLK};

    #[test]
    fn tray_notification_code_uses_low_word_for_notifyicon_v4() {
        let dbl_click = LPARAM(((7u32 << 16) | WM_LBUTTONDBLCLK) as isize);
        let context_menu = LPARAM(((99u32 << 16) | WM_CONTEXTMENU) as isize);

        assert_eq!(tray_notification_code(dbl_click), WM_LBUTTONDBLCLK);
        assert_eq!(tray_notification_code(context_menu), WM_CONTEXTMENU);
    }

    #[test]
    fn offline_fallback_process_is_throttled_while_broker_is_missing() {
        let now = Instant::now();
        assert!(fallback_retry_due(None, now));
        assert!(!fallback_retry_due(Some(now), now + Duration::from_secs(5)));
        assert!(fallback_retry_due(Some(now), now + Duration::from_secs(60)));
    }
}

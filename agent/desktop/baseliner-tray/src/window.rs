/// Status window — matches the WPF layout:
///   Headline label (large)
///   Source/generated line
///   [Status GroupBox]  [Issues GroupBox]   <- fixed height
///   [Raw Snapshot GroupBox]                <- fills remaining height
///   [Refresh]  [Copy JSON]  [Close]        <- right-aligned
use crate::snapshot::Snapshot;
use std::ffi::c_void;
use std::mem::size_of;
use windows::core::PCWSTR;
use windows::Win32::Foundation::{COLORREF, HWND, LPARAM, LRESULT, RECT, WPARAM};
use windows::Win32::Graphics::Gdi::{
    CreateFontW, CreateSolidBrush, DeleteObject, GetSysColor, SetBkMode, SetTextColor,
    COLOR_WINDOW, COLOR_WINDOWTEXT, HBRUSH, HDC, HFONT, HGDIOBJ, TRANSPARENT,
    CLIP_DEFAULT_PRECIS, DEFAULT_CHARSET, DEFAULT_PITCH, FF_DONTCARE, FW_NORMAL, FW_SEMIBOLD,
    OUT_DEFAULT_PRECIS, CLEARTYPE_QUALITY,
};
use windows::Win32::System::DataExchange::{
    CloseClipboard, EmptyClipboard, OpenClipboard, SetClipboardData,
};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::System::Memory::{GlobalAlloc, GlobalLock, GlobalUnlock, GMEM_MOVEABLE};
use windows::Win32::UI::HiDpi::GetDpiForWindow;
use windows::Win32::UI::WindowsAndMessaging::{
    CreateWindowExW, DefWindowProcW, GetClientRect, GetDlgItem, GetWindowLongPtrW,
    GetWindowTextLengthW, GetWindowTextW, LoadCursorW, PostMessageW, RegisterClassExW,
    SendMessageW, SetWindowLongPtrW, SetWindowPos, ShowWindow, BS_GROUPBOX, BS_PUSHBUTTON,
    CS_HREDRAW, CS_VREDRAW, CW_USEDEFAULT, ES_AUTOHSCROLL, ES_AUTOVSCROLL, ES_MULTILINE,
    ES_NOHIDESEL, ES_READONLY, GWLP_USERDATA, HMENU, IDC_ARROW, SW_HIDE,
    ICON_BIG, ICON_SMALL, SWP_NOZORDER, WM_CLOSE, WM_COMMAND, WM_CREATE, WM_CTLCOLOREDIT,
    WM_CTLCOLORSTATIC, WM_DESTROY, WM_SETFONT, WM_SETICON, WM_SETTEXT, WM_SIZE,
    WINDOW_EX_STYLE, WINDOW_STYLE,
    WNDCLASSEXW, WS_CHILD, WS_EX_APPWINDOW, WS_HSCROLL, WS_OVERLAPPEDWINDOW, WS_VISIBLE,
    WS_VSCROLL, CREATESTRUCTW, HICON,
};

pub const WM_STATUS_CLOSED: u32 = windows::Win32::UI::WindowsAndMessaging::WM_APP + 3;
const CLASS_NAME: &str = "BaselinerStatusWindow.v1";

// Control IDs
const IDC_HEADLINE: i32    = 100;
const IDC_SOURCE: i32      = 101;
const IDC_GRP_STATUS: i32  = 102;
const IDC_EDIT_STATUS: i32 = 103;
const IDC_GRP_ISSUES: i32  = 104;
const IDC_EDIT_ISSUES: i32 = 105;
const IDC_GRP_RAW: i32     = 106;
const IDC_EDIT_RAW: i32    = 107;
const IDC_BTN_REFRESH: i32 = 200;
const IDC_BTN_COPY: i32    = 201;
const IDC_BTN_CLOSE: i32   = 202;

// Layout constants (logical pixels at 96 DPI, scaled by DPI at runtime)
const MARGIN: i32       = 12;
const HEADER_H: i32     = 30;
const SOURCE_H: i32     = 18;
const TOP_GROUPS_H: i32 = 150;
const BTN_H: i32        = 26;
const BTN_W: i32        = 92;
const BTN_GAP: i32      = 6;
const CF_UNICODETEXT: u32 = 13;

struct State {
    parent_hwnd: HWND,
    font: HFONT,
    font_headline: HFONT,
    font_monospace: HFONT,
    bg_brush: HBRUSH,
    // Cached control HWNDs
    headline:     HWND,
    source:       HWND,
    edit_status:  HWND,
    edit_issues:  HWND,
    edit_raw:     HWND,
    btn_refresh:  HWND,
    btn_copy:     HWND,
    btn_close:    HWND,
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

/// Register the status window class. Call once at startup.
pub fn register(hinstance: windows::Win32::Foundation::HMODULE) {
    unsafe {
        let cw = wide(CLASS_NAME);
        let wc = WNDCLASSEXW {
            cbSize: size_of::<WNDCLASSEXW>() as u32,
            style: CS_HREDRAW | CS_VREDRAW,
            lpfnWndProc: Some(wnd_proc),
            hInstance: hinstance.into(),
            hbrBackground: HBRUSH((COLOR_WINDOW.0 as isize + 1) as *mut _),
            hCursor: LoadCursorW(None, IDC_ARROW).unwrap_or_default(),
            lpszClassName: PCWSTR(cw.as_ptr()),
            ..Default::default()
        };
        RegisterClassExW(&wc);
    }
}

/// Create and show the status window. Returns the HWND.
pub fn create(parent: HWND, snap: Option<&Snapshot>, app_icon: HICON) -> HWND {
    unsafe {
        let hinstance = GetModuleHandleW(None).unwrap_or_default();
        let cw = wide(CLASS_NAME);
        let title = wide("Baseliner Agent Status");

        let hwnd = CreateWindowExW(
            WS_EX_APPWINDOW,
            PCWSTR(cw.as_ptr()),
            PCWSTR(title.as_ptr()),
            WS_OVERLAPPEDWINDOW | WS_VISIBLE,
            CW_USEDEFAULT, CW_USEDEFAULT,
            780, 640,
            None,                               // no owner — appears in taskbar
            None,
            hinstance,
            Some(parent.0 as *const _),         // pass parent as lpCreateParams
        )
        .unwrap_or_default();

        if !hwnd.is_invalid() {
            let _ = SendMessageW(hwnd, WM_SETICON, WPARAM(ICON_BIG as usize), LPARAM(app_icon.0 as isize));
            let _ = SendMessageW(hwnd, WM_SETICON, WPARAM(ICON_SMALL as usize), LPARAM(app_icon.0 as isize));
            if let Some(s) = snap {
                update(hwnd, s);
            }
        }
        hwnd
    }
}

/// Push fresh snapshot content into the window controls.
pub fn update(hwnd: HWND, snap: &Snapshot) {
    unsafe {
        let st = state(hwnd);
        if st.is_null() { return; }
        let st = &*st;
        set_text(st.headline,    &snap.headline());
        set_text(st.source,      &snap.source_line());
        set_text(st.edit_status, &snap.status_text);
        set_text(st.edit_issues, &snap.issues_text);
        set_text(st.edit_raw,    &snap.raw_json);
    }
}

// ── helpers ─────────────────────────────────────────────────────────────────

unsafe fn state(hwnd: HWND) -> *mut State {
    GetWindowLongPtrW(hwnd, GWLP_USERDATA) as *mut State
}

unsafe fn set_text(hwnd: HWND, text: &str) {
    if hwnd.is_invalid() { return; }
    let w = wide(text);
    SendMessageW(hwnd, WM_SETTEXT, WPARAM(0), LPARAM(w.as_ptr() as isize));
}

unsafe fn make_font_named(dpi: u32, pt: i32, weight: i32, face_name: &str) -> HFONT {
    let h = -((pt * dpi as i32) / 96);
    let face = wide(face_name);
    CreateFontW(
        h, 0, 0, 0,
        weight,
        0, 0, 0,
        DEFAULT_CHARSET.0 as u32,
        OUT_DEFAULT_PRECIS.0 as u32,
        CLIP_DEFAULT_PRECIS.0 as u32,
        CLEARTYPE_QUALITY.0 as u32,
        (FF_DONTCARE.0 | DEFAULT_PITCH.0) as u32,
        PCWSTR(face.as_ptr()),
    )
}

unsafe fn make_font(dpi: u32, pt: i32, weight: i32) -> HFONT {
    make_font_named(dpi, pt, weight, "Segoe UI")
}

unsafe fn set_font(hwnd: HWND, hfont: HFONT) {
    SendMessageW(hwnd, WM_SETFONT, WPARAM(hfont.0 as usize), LPARAM(1));
}

unsafe fn child(class: &str, text: &str, style: WINDOW_STYLE, parent: HWND, id: i32) -> HWND {
    let hinstance = GetModuleHandleW(None).unwrap_or_default();
    let cw = wide(class);
    let tw = wide(text);
    CreateWindowExW(
        WINDOW_EX_STYLE::default(),
        PCWSTR(cw.as_ptr()),
        PCWSTR(tw.as_ptr()),
        WS_CHILD | WS_VISIBLE | style,
        0, 0, 0, 0,
        parent,
        HMENU(id as *mut _),
        hinstance,
        None,
    )
    .unwrap_or_default()
}

unsafe fn reflow(hwnd: HWND) {
    let st = state(hwnd);
    if st.is_null() { return; }
    let st = &*st;

    let mut rc = RECT::default();
    let _ = GetClientRect(hwnd, &mut rc);
    let w = rc.right;
    let h = rc.bottom;
    let uw = w - 2 * MARGIN; // usable width

    // Row 0: headline
    let _ = SetWindowPos(st.headline, HWND::default(), MARGIN, MARGIN, uw, HEADER_H, SWP_NOZORDER);

    // Row 1: source line
    let row1_y = MARGIN + HEADER_H + 4;
    let _ = SetWindowPos(st.source, HWND::default(), MARGIN, row1_y, uw, SOURCE_H, SWP_NOZORDER);

    // Row 2: Status + Issues GroupBoxes
    let row2_y = row1_y + SOURCE_H + 10;
    let half = (uw - MARGIN) / 2;

    let grp_status = GetDlgItem(hwnd, IDC_GRP_STATUS).unwrap_or_default();
    let _ = SetWindowPos(grp_status, HWND::default(), MARGIN, row2_y, half, TOP_GROUPS_H, SWP_NOZORDER);
    let _ = SetWindowPos(st.edit_status, HWND::default(), MARGIN + 8, row2_y + 20, half - 16, TOP_GROUPS_H - 30, SWP_NOZORDER);

    let issues_x = MARGIN + half + MARGIN;
    let grp_issues = GetDlgItem(hwnd, IDC_GRP_ISSUES).unwrap_or_default();
    let _ = SetWindowPos(grp_issues, HWND::default(), issues_x, row2_y, half, TOP_GROUPS_H, SWP_NOZORDER);
    let _ = SetWindowPos(st.edit_issues, HWND::default(), issues_x + 8, row2_y + 20, half - 16, TOP_GROUPS_H - 30, SWP_NOZORDER);

    // Row 4 (bottom): buttons
    let btn_y = h - MARGIN - BTN_H;
    let close_x   = w - MARGIN - BTN_W;
    let copy_x    = close_x - BTN_GAP - BTN_W;
    let refresh_x = copy_x  - BTN_GAP - BTN_W;
    let _ = SetWindowPos(st.btn_close,   HWND::default(), close_x,   btn_y, BTN_W, BTN_H, SWP_NOZORDER);
    let _ = SetWindowPos(st.btn_copy,    HWND::default(), copy_x,    btn_y, BTN_W, BTN_H, SWP_NOZORDER);
    let _ = SetWindowPos(st.btn_refresh, HWND::default(), refresh_x, btn_y, BTN_W, BTN_H, SWP_NOZORDER);

    // Row 3: Raw Snapshot GroupBox — fills between rows 2 and 4
    let raw_y = row2_y + TOP_GROUPS_H + MARGIN;
    let raw_h = btn_y - MARGIN - raw_y;
    let grp_raw = GetDlgItem(hwnd, IDC_GRP_RAW).unwrap_or_default();
    let _ = SetWindowPos(grp_raw,        HWND::default(), MARGIN,     raw_y, uw,        raw_h,      SWP_NOZORDER);
    let _ = SetWindowPos(st.edit_raw,    HWND::default(), MARGIN + 8, raw_y + 20, uw - 16, raw_h - 30, SWP_NOZORDER);
}

unsafe fn copy_to_clipboard(hwnd: HWND) {
    let st = state(hwnd);
    if st.is_null() { return; }
    let st = &*st;

    let len = GetWindowTextLengthW(st.edit_raw) as usize;
    if len == 0 { return; }

    let mut buf: Vec<u16> = vec![0u16; len + 1];
    GetWindowTextW(st.edit_raw, &mut buf);
    buf.truncate(len);
    let text_w: Vec<u16> = buf.iter().copied().chain(std::iter::once(0)).collect();
    let byte_len = text_w.len() * 2;

    if OpenClipboard(hwnd).is_err() { return; }
    let _ = EmptyClipboard();
    if let Ok(hmem) = GlobalAlloc(GMEM_MOVEABLE, byte_len) {
        let ptr = GlobalLock(hmem) as *mut u16;
        if !ptr.is_null() {
            std::ptr::copy_nonoverlapping(text_w.as_ptr(), ptr, text_w.len());
            let _ = GlobalUnlock(hmem);
            let _ = SetClipboardData(
                CF_UNICODETEXT,
                windows::Win32::Foundation::HANDLE(hmem.0 as *mut _),
            );
        }
    }
    let _ = CloseClipboard();
}

// ── window procedure ─────────────────────────────────────────────────────────

unsafe extern "system" fn wnd_proc(
    hwnd: HWND,
    msg: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    match msg {
        WM_CREATE => {
            let cs = &*(lparam.0 as *const CREATESTRUCTW);
            let parent_hwnd = HWND(cs.lpCreateParams as *mut c_void);

            let dpi = { let d = GetDpiForWindow(hwnd); if d == 0 { 96 } else { d } };
            let font          = make_font(dpi,  9, FW_NORMAL.0 as i32);
            let font_headline = make_font(dpi, 13, FW_SEMIBOLD.0 as i32);
            let font_monospace = make_font_named(dpi, 9, FW_NORMAL.0 as i32, "Consolas");
            let bg_brush = CreateSolidBrush(COLORREF(GetSysColor(COLOR_WINDOW)));

            // Labels
            let headline = child("STATIC", "Baseliner Agent Status",
                WINDOW_STYLE(0), hwnd, IDC_HEADLINE);
            let source   = child("STATIC", "",
                WINDOW_STYLE(0), hwnd, IDC_SOURCE);

            // GroupBoxes
            child("BUTTON", "Status",       WINDOW_STYLE(BS_GROUPBOX as u32), hwnd, IDC_GRP_STATUS);
            child("BUTTON", "Issues",       WINDOW_STYLE(BS_GROUPBOX as u32), hwnd, IDC_GRP_ISSUES);
            child("BUTTON", "Raw Snapshot", WINDOW_STYLE(BS_GROUPBOX as u32), hwnd, IDC_GRP_RAW);

            // Read-only edit controls inside GroupBoxes
            let ro = WINDOW_STYLE((ES_MULTILINE | ES_READONLY | ES_AUTOVSCROLL) as u32);
            let edit_status = child("EDIT", "", ro | WS_VSCROLL, hwnd, IDC_EDIT_STATUS);
            let edit_issues = child("EDIT", "", ro | WS_VSCROLL, hwnd, IDC_EDIT_ISSUES);
            let edit_raw    = child(
                "EDIT", "",
                ro | WS_VSCROLL | WS_HSCROLL
                   | WINDOW_STYLE((ES_AUTOHSCROLL | ES_NOHIDESEL) as u32),
                hwnd, IDC_EDIT_RAW,
            );

            // Buttons
            let btn_refresh = child("BUTTON", "Refresh",  WINDOW_STYLE(BS_PUSHBUTTON as u32), hwnd, IDC_BTN_REFRESH);
            let btn_copy    = child("BUTTON", "Copy JSON", WINDOW_STYLE(BS_PUSHBUTTON as u32), hwnd, IDC_BTN_COPY);
            let btn_close   = child("BUTTON", "Close",     WINDOW_STYLE(BS_PUSHBUTTON as u32), hwnd, IDC_BTN_CLOSE);

            // Apply fonts
            set_font(headline,    font_headline);
            for &ctrl in &[source, edit_status, edit_issues,
                           btn_refresh, btn_copy, btn_close] {
                set_font(ctrl, font);
            }
            set_font(edit_raw, font_monospace);
            for id in &[IDC_GRP_STATUS, IDC_GRP_ISSUES, IDC_GRP_RAW] {
                set_font(GetDlgItem(hwnd, *id).unwrap_or_default(), font);
            }

            let st = Box::new(State {
                parent_hwnd,
                font,
                font_headline,
                font_monospace,
                bg_brush,
                headline,
                source,
                edit_status,
                edit_issues,
                edit_raw,
                btn_refresh,
                btn_copy,
                btn_close,
            });
            SetWindowLongPtrW(hwnd, GWLP_USERDATA, Box::into_raw(st) as isize);
            LRESULT(0)
        }

        WM_SIZE => {
            reflow(hwnd);
            LRESULT(0)
        }

        // Return white brush so read-only EDITs and STATICs blend with the window background
        WM_CTLCOLORSTATIC | WM_CTLCOLOREDIT => {
            let st = state(hwnd);
            if !st.is_null() {
                let st = &*st;
                let hdc = HDC(wparam.0 as *mut _);
                SetBkMode(hdc, TRANSPARENT);
                SetTextColor(hdc, COLORREF(GetSysColor(COLOR_WINDOWTEXT)));
                return LRESULT(st.bg_brush.0 as isize);
            }
            DefWindowProcW(hwnd, msg, wparam, lparam)
        }

        WM_COMMAND => {
            let id = (wparam.0 & 0xFFFF) as i32;
            match id {
                IDC_BTN_REFRESH => {
                    // Ask the parent (tray window) to start a fresh poll
                    let st = state(hwnd);
                    if !st.is_null() {
                        let _ = PostMessageW(
                            (*st).parent_hwnd,
                            crate::WM_DO_REFRESH,
                            WPARAM(0),
                            LPARAM(0),
                        );
                    }
                }
                IDC_BTN_COPY => copy_to_clipboard(hwnd),
                IDC_BTN_CLOSE => {
                    let _ = ShowWindow(hwnd, SW_HIDE);
                }
                _ => {}
            }
            LRESULT(0)
        }

        WM_CLOSE => {
            let _ = ShowWindow(hwnd, SW_HIDE);
            LRESULT(0)
        }

        WM_DESTROY => {
            let st = state(hwnd);
            if !st.is_null() {
                let st = Box::from_raw(st);
                let _ = DeleteObject(HGDIOBJ(st.font.0));
                let _ = DeleteObject(HGDIOBJ(st.font_headline.0));
                let _ = DeleteObject(HGDIOBJ(st.font_monospace.0));
                let _ = DeleteObject(HGDIOBJ(st.bg_brush.0));
                let parent = st.parent_hwnd;
                drop(st);
                SetWindowLongPtrW(hwnd, GWLP_USERDATA, 0);
                let _ = PostMessageW(parent, WM_STATUS_CLOSED, WPARAM(0), LPARAM(0));
            }
            LRESULT(0)
        }

        _ => DefWindowProcW(hwnd, msg, wparam, lparam),
    }
}

use windows::core::PCWSTR;
use windows::Win32::System::Registry::{
    RegCloseKey, RegCreateKeyExW, RegDeleteValueW, RegOpenKeyExW, RegQueryValueExW,
    RegSetValueExW, HKEY_CURRENT_USER, KEY_READ, KEY_WRITE, REG_OPTION_NON_VOLATILE, REG_SZ,
};

const RUN_KEY: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";
const VALUE_NAME: &str = "BaselinerAgentTray";

fn w(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

pub fn is_enabled() -> bool {
    unsafe {
        let key_w = w(RUN_KEY);
        let val_w = w(VALUE_NAME);
        let mut hkey = Default::default();
        if RegOpenKeyExW(HKEY_CURRENT_USER, PCWSTR(key_w.as_ptr()), 0, KEY_READ, &mut hkey)
            .is_err()
        {
            return false;
        }
        let ok = RegQueryValueExW(
            hkey,
            PCWSTR(val_w.as_ptr()),
            None,
            None,
            None,
            None,
        )
        .is_ok();
        let _ = RegCloseKey(hkey);
        ok
    }
}

pub fn set_enabled(
    enable: bool,
    exe_path: &str,
    config_path: &str,
    state_dir: &str,
    pipe_name: &str,
    refresh_secs: u32,
) {
    let key_w = w(RUN_KEY);
    let val_w = w(VALUE_NAME);

    unsafe {
        let mut hkey = Default::default();
        if RegCreateKeyExW(
            HKEY_CURRENT_USER,
            PCWSTR(key_w.as_ptr()),
            0,
            PCWSTR::null(),
            REG_OPTION_NON_VOLATILE,
            KEY_WRITE,
            None,
            &mut hkey,
            None,
        )
        .is_err()
        {
            return;
        }

        if enable {
            let cmd = format!(
                "\"{exe_path}\" --config \"{config_path}\" --state-dir \"{state_dir}\" --pipe-name \"{pipe_name}\" --refresh-seconds {refresh_secs}"
            );
            let cmd_w = w(&cmd);
            let byte_len = cmd_w.len() * 2;
            let _ = RegSetValueExW(
                hkey,
                PCWSTR(val_w.as_ptr()),
                0,
                REG_SZ,
                Some(std::slice::from_raw_parts(
                    cmd_w.as_ptr() as *const u8,
                    byte_len,
                )),
            );
        } else {
            let _ = RegDeleteValueW(hkey, PCWSTR(val_w.as_ptr()));
        }

        let _ = RegCloseKey(hkey);
    }
}

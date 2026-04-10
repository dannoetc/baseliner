use crate::snapshot::Snapshot;
use windows::core::PCWSTR;
use windows::Win32::Foundation::{CloseHandle, GENERIC_READ, GENERIC_WRITE, INVALID_HANDLE_VALUE};
use windows::Win32::Storage::FileSystem::{
    CreateFileW, ReadFile, WriteFile, FILE_ATTRIBUTE_NORMAL, FILE_SHARE_NONE,
    OPEN_EXISTING,
};
use windows::Win32::System::Pipes::WaitNamedPipeW;

fn to_wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

fn normalize_pipe_name(name: &str) -> String {
    const PREFIX: &str = r"\\.\pipe\";
    if name.to_ascii_lowercase().starts_with(PREFIX) {
        format!(r"\\.\pipe\{}", &name[PREFIX.len()..])
    } else {
        format!(r"\\.\pipe\{name}")
    }
}

/// Send a single JSON-line request over the named pipe and return the parsed response.
fn pipe_request(
    pipe_name: &str,
    method: &str,
    params: &str,
) -> Result<serde_json::Value, String> {
    let path = normalize_pipe_name(pipe_name);
    let wide = to_wide(&path);

    unsafe {
        // Wait up to 2 s for a pipe instance to be free
        let _ = WaitNamedPipeW(PCWSTR(wide.as_ptr()), 2000);

        let handle = CreateFileW(
            PCWSTR(wide.as_ptr()),
            (GENERIC_READ | GENERIC_WRITE).0,
            FILE_SHARE_NONE,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )
        .map_err(|e| format!("pipe open: {e}"))?;

        if handle == INVALID_HANDLE_VALUE {
            return Err("invalid pipe handle".into());
        }

        let request = format!(
            r#"{{"request_id":"tray-{method}","method":"{method}","params":{params}}}"#
        );
        let mut req_bytes = request.into_bytes();
        req_bytes.push(b'\n');

        let mut written = 0u32;
        WriteFile(handle, Some(&req_bytes), Some(&mut written), None)
            .map_err(|e| { let _ = CloseHandle(handle); format!("pipe write: {e}") })?;

        // Read response byte-by-byte until newline
        let mut resp: Vec<u8> = Vec::with_capacity(4096);
        let mut byte = [0u8; 1];
        loop {
            let mut nread = 0u32;
            match ReadFile(handle, Some(&mut byte), Some(&mut nread), None) {
                Ok(()) if nread == 1 => {
                    if byte[0] == b'\n' {
                        break;
                    }
                    resp.push(byte[0]);
                }
                _ => break,
            }
        }
        let _ = CloseHandle(handle);

        let response: serde_json::Value = serde_json::from_slice(&resp)
            .map_err(|e| format!("invalid JSON: {e}"))?;

        if response["ok"].as_bool() != Some(true) {
            let err = response
                .pointer("/error/message")
                .and_then(|x| x.as_str())
                .unwrap_or("broker request failed");
            return Err(err.to_string());
        }

        Ok(response["result"].clone())
    }
}

pub fn get_snapshot(pipe_name: &str) -> Result<Snapshot, String> {
    let result = pipe_request(pipe_name, "GetSnapshot", "{}")?;
    let json =
        serde_json::to_string_pretty(&result).map_err(|e| e.to_string())?;
    Ok(Snapshot::from_json(&json, "broker"))
}

pub fn create_support_bundle(pipe_name: &str) -> Result<String, String> {
    let params =
        r#"{"since_hours":24,"max_run_logs":50,"include_queue":true}"#;
    let result = pipe_request(pipe_name, "CreateSupportBundle", params)?;
    result["path"]
        .as_str()
        .filter(|s| !s.is_empty())
        .map(String::from)
        .ok_or_else(|| "broker response missing path".into())
}

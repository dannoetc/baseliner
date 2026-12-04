use std::fmt::Write as FmtWrite;

#[derive(Debug, Clone, Default)]
pub struct Snapshot {
    pub tier: String,
    pub generated_at: String,
    pub source_label: String,
    pub status_text: String,
    pub issues_text: String,
    pub raw_json: String,
    pub is_offline: bool,
}

impl Snapshot {
    pub fn with_broker_failure(mut self, source_label: String) -> Self {
        self.tier = String::from("error");
        self.is_offline = true;
        self.source_label = source_label;
        if !self.issues_text.contains("ui_broker_unavailable") {
            self.issues_text = if self.issues_text == "none" {
                String::from("ui_broker_unavailable")
            } else {
                format!("ui_broker_unavailable\r\n{}", self.issues_text)
            };
        }
        self
    }

    pub fn broker_unavailable(broker_error: &str, fallback_error: &str) -> Self {
        let raw = serde_json::json!({
            "tier": "error",
            "issues": ["ui_broker_unavailable"],
            "broker_error": broker_error,
            "fallback_error": fallback_error,
        })
        .to_string();
        let mut snapshot = Self::from_json(&raw, "local service unavailable");
        snapshot.status_text = normalize_for_windows_edit(
            "The local agent service is unavailable. Status will refresh when it recovers.",
        );
        snapshot.with_broker_failure(String::from("local service unavailable"))
    }

    pub fn from_json(raw: &str, source: &str) -> Self {
        let v: serde_json::Value =
            serde_json::from_str(raw).unwrap_or(serde_json::Value::Object(Default::default()));

        let tier = str_val(&v["tier"]).unwrap_or_else(|| "unknown".into());
        let generated_at = str_val(&v["generated_at"]).unwrap_or_default();

        let agent = &v["agent"];
        let service_state = str_val(&agent["service_state"]).unwrap_or_else(|| "unknown".into());
        let service_name = str_val(&agent["service_name"]).unwrap_or_else(|| "unknown".into());
        let enrolled = agent["enrolled"].as_bool();
        let version = str_val(&agent["version"]).unwrap_or_else(|| "unknown".into());
        let device_id = str_val(&agent["device_id"]).unwrap_or_else(|| "unknown".into());
        let device_key = str_val(&agent["device_key"]).unwrap_or_else(|| "unknown".into());

        let stats = &v["statistics"];
        let queued = stats["queued_reports"].as_i64();
        let runtime_mode =
            str_val(&stats["service_runtime_mode"]).unwrap_or_else(|| "unknown".into());
        let next_apply_due_at =
            str_val(&stats["next_apply_due_at"]).unwrap_or_else(|| "unknown".into());

        let policy = &v["policy"];
        let last_run_at = str_val(&policy["last_run_at"]).unwrap_or_else(|| "unknown".into());
        let last_run_age = policy["last_run_age_seconds"].as_i64();
        let last_full_sweep_at =
            str_val(&policy["last_full_sweep_at"]).unwrap_or_else(|| "unknown".into());
        let last_applied_hash =
            str_val(&policy["last_applied_hash"]).unwrap_or_else(|| "unknown".into());

        let conn = &v["connection"];
        let server_url = str_val(&conn["server_url"]).unwrap_or_else(|| "unknown".into());
        let last_http_ok_at =
            str_val(&conn["last_http_ok_at"]).unwrap_or_else(|| "unknown".into());
        let last_http_ok_age = conn["last_http_ok_age_seconds"].as_i64();

        let issues: Vec<String> = v["issues"]
            .as_array()
            .map(|a| {
                a.iter()
                    .filter_map(|x| x.as_str())
                    .map(String::from)
                    .collect()
            })
            .unwrap_or_default();
        let issues_text = if issues.is_empty() {
            "none".into()
        } else {
            issues.join("\r\n")
        };

        let mut status_text = String::new();
        let _ = writeln!(status_text, "Summary");
        let _ = writeln!(status_text, "Tier:           {tier}");
        let _ = writeln!(status_text, "Service:        {service_state}");
        let _ = writeln!(status_text, "Service name:   {service_name}");
        let _ = writeln!(status_text, "Runtime mode:   {runtime_mode}");
        let _ = writeln!(status_text, "Enrolled:       {}", fmt_bool(enrolled));
        let _ = writeln!(status_text, "Version:        {version}");
        let _ = writeln!(status_text, "Device key:     {device_key}");
        let _ = writeln!(status_text, "Device ID:      {device_id}");
        let _ = writeln!(status_text);
        let _ = writeln!(status_text, "Connection");
        let _ = writeln!(status_text, "Server URL:     {server_url}");
        let _ = writeln!(
            status_text,
            "Last HTTP OK:   {last_http_ok_at} (age={}s)",
            fmt_opt_i(last_http_ok_age)
        );
        let _ = writeln!(status_text);
        let _ = writeln!(status_text, "Policy");
        let _ = writeln!(status_text, "Queued reports: {}", fmt_opt_i(queued));
        let _ = writeln!(
            status_text,
            "Last run:       {last_run_at} (age={}s)",
            fmt_opt_i(last_run_age)
        );
        let _ = writeln!(status_text, "Next apply due: {next_apply_due_at}");
        let _ = writeln!(status_text, "Last sweep:     {last_full_sweep_at}");
        let _ = write!(status_text, "Applied hash:   {}", truncate_hash(&last_applied_hash));

        let is_offline = compute_offline(&issues, &service_state, &conn);
        let pretty_json =
            serde_json::to_string_pretty(&v).unwrap_or_else(|_| raw.to_string());

        Snapshot {
            tier,
            generated_at,
            source_label: source.to_string(),
            status_text: normalize_for_windows_edit(&status_text),
            issues_text: normalize_for_windows_edit(&issues_text),
            raw_json: normalize_for_windows_edit(&pretty_json),
            is_offline,
        }
    }

    pub fn headline(&self) -> String {
        format!("Baseliner Agent Status ({})", self.tier)
    }

    pub fn source_line(&self) -> String {
        format!(
            "Source: {}   Generated: {}",
            self.source_label, self.generated_at
        )
    }

    pub fn tooltip(&self) -> String {
        // Max 63 chars for Shell_NotifyIcon
        let s = format!("Baseliner Agent: {}", self.tier);
        if s.len() > 63 {
            s[..63].to_string()
        } else {
            s
        }
    }
}

fn compute_offline(issues: &[String], service_state: &str, conn: &serde_json::Value) -> bool {
    const OFFLINE_ISSUES: &[&str] = &[
        "service_missing",
        "service_not_running",
        "last_http_ok_unknown",
        "http_stale",
        "http_stale_critical",
    ];
    if issues.iter().any(|i| OFFLINE_ISSUES.contains(&i.as_str())) {
        return true;
    }
    if !service_state.is_empty()
        && !service_state.eq_ignore_ascii_case("RUNNING")
    {
        return true;
    }
    conn["last_http_ok_at"].as_str().unwrap_or("").is_empty()
}

fn str_val(v: &serde_json::Value) -> Option<String> {
    v.as_str().filter(|s| !s.is_empty()).map(String::from)
}

fn fmt_bool(v: Option<bool>) -> &'static str {
    match v {
        Some(true) => "yes",
        Some(false) => "no",
        None => "unknown",
    }
}

fn fmt_opt_i(v: Option<i64>) -> String {
    v.map(|x| x.to_string()).unwrap_or_else(|| "unknown".into())
}

fn truncate_hash(value: &str) -> String {
    if value.len() <= 16 {
        value.to_string()
    } else {
        format!("{}...", &value[..16])
    }
}

fn normalize_for_windows_edit(value: &str) -> String {
    value.replace("\r\n", "\n").replace('\n', "\r\n")
}

#[cfg(test)]
mod tests {
    use super::Snapshot;

    #[test]
    fn broker_failure_stays_visible_without_a_fallback_process() {
        let snapshot = Snapshot::broker_unavailable("pipe missing", "agent command failed");
        assert!(snapshot.is_offline);
        assert_eq!(snapshot.tier, "error");
        assert!(snapshot.issues_text.contains("ui_broker_unavailable"));
        assert!(snapshot.raw_json.contains("agent command failed"));
    }

    #[test]
    fn cached_healthy_snapshot_is_marked_offline_when_broker_fails() {
        let snapshot = Snapshot::from_json(r#"{"tier":"healthy","issues":[]}"#, "broker")
            .with_broker_failure(String::from("cached status"));
        assert_eq!(snapshot.tier, "error");
        assert!(snapshot.is_offline);
        assert!(snapshot.issues_text.contains("ui_broker_unavailable"));
    }

    #[test]
    fn snapshot_formats_multiline_windows_text() {
        let raw = r#"{
  "tier": "healthy",
  "generated_at": "2026-04-07T22:11:00+00:00",
  "agent": {
    "service_name": "BaselinerAgent",
    "service_state": "RUNNING",
    "enrolled": true,
    "version": "0.19.2",
    "device_id": null,
    "device_key": null
  },
  "connection": {
    "server_url": "https://example.test/",
    "last_http_ok_at": "2026-04-07T22:09:19+00:00",
    "last_http_ok_age_seconds": 105
  },
  "policy": {
    "last_run_at": "2026-04-07T22:09:19+00:00",
    "last_run_age_seconds": 105,
    "last_full_sweep_at": "2026-04-07T15:38:51+00:00",
    "last_applied_hash": "a9a9c7b07cb3591ba3532c7ba6f75efd205bba8a04f4d4ff5ee5811d56983a9a"
  },
  "statistics": {
    "queued_reports": 0,
    "service_runtime_mode": "inproc",
    "next_apply_due_at": "2026-04-07T22:24:36+00:00"
  },
  "issues": []
}"#;

        let snapshot = Snapshot::from_json(raw, "broker");

        assert!(snapshot.status_text.contains("\r\nConnection\r\n"));
        assert!(snapshot.status_text.contains("Device key:     unknown"));
        assert!(snapshot.raw_json.contains("\r\n"));
        assert!(snapshot.raw_json.contains("\"tier\": \"healthy\""));
        assert_eq!(snapshot.issues_text, "none");
    }
}

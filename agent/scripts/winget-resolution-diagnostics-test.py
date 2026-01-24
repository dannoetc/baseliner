import json
import os
from pathlib import Path

from baseliner_agent.winget import configure_winget, resolve_winget_with_diagnostics


def _run_case(name: str, *, winget_path: str, username: str, userdomain: str, userprofile: str):
    os.environ["USERNAME"] = username
    os.environ["USERDOMAIN"] = userdomain
    os.environ["USERPROFILE"] = userprofile
    configure_winget(winget_path)
    diag = resolve_winget_with_diagnostics()
    payload = {
        "case": name,
        "configured_path": winget_path,
        "resolved_path": diag.resolved_path,
        "final_error": diag.final_error,
        "attempts": [
            {
                "source": a.source,
                "candidate_path": a.candidate_path,
                "exists": a.exists,
                "skipped_reason": a.skipped_reason,
                "exec_test_exit_code": a.exec_test_exit_code,
            }
            for a in diag.attempts
        ],
    }
    print(json.dumps(payload, indent=2))


def main() -> None:
    _run_case(
        "configured_path_missing",
        winget_path=str(Path("C:/Program Files/does-not-exist/winget.exe")),
        username="Administrator",
        userdomain="LAB",
        userprofile=str(Path("C:/Users/Administrator")),
    )
    _run_case(
        "system_context_user_alias",
        winget_path=str(Path("C:/Users/Example/AppData/Local/Microsoft/WindowsApps/winget.exe")),
        username="SYSTEM",
        userdomain="NT AUTHORITY",
        userprofile=str(Path("C:/Windows/System32/config/systemprofile")),
    )


if __name__ == "__main__":
    main()

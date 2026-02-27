from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .models import Finding, compute_fingerprint

EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "node_modules",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}
SECRET_SCAN_SUFFIXES = {
    ".env",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".ps1",
    ".sh",
    ".toml",
    ".yaml",
    ".yml",
    ".ini",
    ".conf",
}


@dataclass(slots=True)
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str


def _run_command(command: list[str], cwd: Path | None = None) -> CommandResult:
    proc = subprocess.run(  # noqa: S603
        command,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        check=False,
    )
    return CommandResult(
        exit_code=int(proc.returncode), stdout=proc.stdout or "", stderr=proc.stderr or ""
    )


def _component_from_file(path: Path, repo_root: Path) -> str:
    try:
        rel = path.resolve().relative_to(repo_root.resolve())
    except Exception:
        return "repo"
    parts = rel.parts
    return parts[0] if parts else "repo"


def _as_finding(
    *,
    tool: str,
    rule_id: str,
    severity: str,
    component: str,
    file: str | None,
    line: int | None,
    confidence: str,
    description: str,
    recommendation: str,
    soc2_controls: list[str],
    evidence: dict[str, Any] | None = None,
) -> Finding:
    finding = Finding(
        tool=tool,
        rule_id=rule_id,
        severity=severity,
        component=component,
        file=file,
        line=line,
        confidence=confidence,
        description=description,
        recommendation=recommendation,
        soc2_controls=soc2_controls,
        evidence=evidence or {},
    )
    finding.fingerprint = compute_fingerprint(
        tool=tool,
        rule_id=rule_id,
        component=component,
        file=file,
        line=line,
        description=description,
    )
    return finding


def _looks_like_real_secret(value: str) -> bool:
    candidate = value.strip()
    if len(candidate) < 16:
        return False
    lower = candidate.lower()
    placeholders = {"example", "changeme", "dummy", "placeholder", "your_", "sample", "test"}
    if any(token in lower for token in placeholders):
        return False
    has_letter = any(ch.isalpha() for ch in candidate)
    has_digit = any(ch.isdigit() for ch in candidate)
    return has_letter and has_digit


def scan_secrets(repo_root: Path) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    module_meta: dict[str, Any] = {"tool": "secrets_scan", "method": "regex", "errors": []}

    gitleaks = shutil.which("gitleaks")
    if gitleaks:
        cmd = [
            gitleaks,
            "detect",
            "--no-banner",
            "--redact",
            "--source",
            str(repo_root),
            "--report-format",
            "json",
        ]
        res = _run_command(cmd, cwd=repo_root)
        if res.stdout.strip():
            try:
                parsed = json.loads(res.stdout)
                for item in parsed if isinstance(parsed, list) else []:
                    path = str(item.get("File") or "")
                    line = int(item.get("StartLine") or 0) or None
                    desc = str(item.get("Description") or "Potential secret leak")
                    rule = str(item.get("RuleID") or "secret.gitleaks")
                    severity = "S1" if ".env" in path.lower() else "S2"
                    findings.append(
                        _as_finding(
                            tool="gitleaks",
                            rule_id=rule,
                            severity=severity,
                            component=_component_from_file(repo_root / path, repo_root),
                            file=path,
                            line=line,
                            confidence="high",
                            description=desc,
                            recommendation="Remove secret from source and rotate affected credential.",
                            soc2_controls=["CC6.1", "CC7.2"],
                            evidence={"gitleaks_match": item},
                        )
                    )
                module_meta["method"] = "gitleaks"
                return findings, module_meta
            except json.JSONDecodeError:
                module_meta["errors"].append(
                    "gitleaks output was not valid json; falling back to regex"
                )

    pattern_assignment = re.compile(
        r"(?i)\b(api[_-]?key|secret|token|password|admin[_-]?key|client[_-]?secret)\b"
        r"\s*[:=]\s*['\"]([^'\"\n]{8,})['\"]"
    )
    pattern_private_key = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |)PRIVATE KEY-----")
    max_hits_per_file = 20

    for path in repo_root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in EXCLUDED_DIRS for part in path.parts):
            continue
        if path.name != ".env" and path.suffix.lower() not in SECRET_SCAN_SUFFIXES:
            continue
        try:
            if path.stat().st_size > 1024 * 1024:
                continue
        except OSError:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = str(path.relative_to(repo_root)).replace("\\", "/")
        hits = 0
        for lineno, line in enumerate(content.splitlines(), start=1):
            if hits >= max_hits_per_file:
                break
            private_match = pattern_private_key.search(line)
            assignment_match = pattern_assignment.search(line)
            if not private_match and not assignment_match:
                continue
            if "${" in line and "}" in line:
                continue
            if assignment_match and not _looks_like_real_secret(assignment_match.group(1)):
                continue
            hits += 1
            is_env = rel.startswith(".env") or "/.env" in rel
            severity = "S1" if private_match or is_env else "S2"
            rule_id = "secret.private_key" if private_match else "secret.assignment"
            description = (
                "Private key material detected in repository content."
                if private_match
                else "Potential plaintext secret assignment detected."
            )
            findings.append(
                _as_finding(
                    tool="regex-secrets",
                    rule_id=rule_id,
                    severity=severity,
                    component=_component_from_file(path, repo_root),
                    file=rel,
                    line=lineno,
                    confidence="medium",
                    description=description,
                    recommendation="Move secret to managed secret store and rotate exposed credential.",
                    soc2_controls=["CC6.1", "CC7.2"],
                    evidence={"line_preview": line[:180]},
                )
            )

    return findings, module_meta


def scan_python_dependencies(repo_root: Path) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    meta: dict[str, Any] = {"tool": "deps_scan_py", "files_scanned": [], "errors": []}
    pip_audit = shutil.which("pip-audit")
    if not pip_audit:
        meta["errors"].append("pip-audit not installed")
        return findings, meta

    requirement_files = [
        repo_root / "server" / "requirements.txt",
        repo_root / "agent" / "requirements.txt",
        repo_root / "control-plane" / "requirements.txt",
    ]
    for req in requirement_files:
        if not req.exists():
            continue
        meta["files_scanned"].append(str(req.relative_to(repo_root)).replace("\\", "/"))
        res = _run_command([pip_audit, "-r", str(req), "-f", "json"], cwd=repo_root)
        payload = res.stdout.strip()
        if not payload:
            if res.exit_code not in {0, 1}:
                meta["errors"].append(
                    f"pip-audit failed for {req.name}: exit={res.exit_code} stderr={res.stderr[:240]}"
                )
            continue
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            meta["errors"].append(f"pip-audit output parse failed for {req.name}")
            continue

        dependencies = parsed if isinstance(parsed, list) else parsed.get("dependencies", [])
        for dep in dependencies:
            dep_name = str(dep.get("name") or "unknown")
            dep_version = str(dep.get("version") or "")
            for vuln in dep.get("vulns") or []:
                vuln_id = str(vuln.get("id") or "PY-UNKNOWN")
                desc = (
                    str(vuln.get("description") or "").strip()
                    or f"{dep_name} has known vulnerability"
                )
                findings.append(
                    _as_finding(
                        tool="pip-audit",
                        rule_id=vuln_id,
                        severity="S2",
                        component=f"python:{dep_name}",
                        file=str(req.relative_to(repo_root)).replace("\\", "/"),
                        line=None,
                        confidence="high",
                        description=f"{dep_name} {dep_version}: {desc}",
                        recommendation="Upgrade dependency to non-vulnerable version.",
                        soc2_controls=["CC7.1", "CC7.2"],
                        evidence={"package": dep_name, "version": dep_version, "vuln": vuln},
                    )
                )
    return findings, meta


def scan_node_dependencies(repo_root: Path) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    meta: dict[str, Any] = {"tool": "deps_scan_node", "projects_scanned": [], "errors": []}
    npm = shutil.which("npm")
    if not npm:
        meta["errors"].append("npm not installed")
        return findings, meta

    projects = [repo_root / "ui", repo_root / "control-ui"]
    for project in projects:
        lock = project / "package-lock.json"
        if not lock.exists():
            continue
        meta["projects_scanned"].append(str(project.relative_to(repo_root)).replace("\\", "/"))
        res = _run_command([npm, "audit", "--json", "--omit=dev"], cwd=project)
        payload = res.stdout.strip()
        if not payload:
            if res.exit_code not in {0, 1}:
                meta["errors"].append(
                    f"npm audit failed for {project.name}: exit={res.exit_code} stderr={res.stderr[:240]}"
                )
            continue
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            meta["errors"].append(f"npm audit output parse failed for {project.name}")
            continue

        vulnerabilities = parsed.get("vulnerabilities")
        if isinstance(vulnerabilities, dict):
            for pkg, detail in vulnerabilities.items():
                sev = str(detail.get("severity") or "moderate").lower()
                severity = {"critical": "S1", "high": "S2", "moderate": "S3", "low": "S4"}.get(
                    sev, "S3"
                )
                via = detail.get("via") or []
                if via and isinstance(via[0], dict):
                    msg = str(via[0].get("title") or via[0].get("url") or "npm audit vulnerability")
                    rule_id = str(via[0].get("source") or f"npm-audit:{pkg}")
                else:
                    msg = "npm audit vulnerability"
                    rule_id = f"npm-audit:{pkg}"
                findings.append(
                    _as_finding(
                        tool="npm-audit",
                        rule_id=rule_id,
                        severity=severity,
                        component=f"node:{pkg}",
                        file=str(lock.relative_to(repo_root)).replace("\\", "/"),
                        line=None,
                        confidence="high",
                        description=f"{project.name}: {msg}",
                        recommendation="Upgrade package and regenerate lockfile.",
                        soc2_controls=["CC7.1", "CC7.2"],
                        evidence={"package": pkg, "detail": detail},
                    )
                )
            continue

        advisories = parsed.get("advisories")
        if isinstance(advisories, dict):
            for advisory_id, advisory in advisories.items():
                sev = str(advisory.get("severity") or "moderate").lower()
                severity = {"critical": "S1", "high": "S2", "moderate": "S3", "low": "S4"}.get(
                    sev, "S3"
                )
                module_name = str(advisory.get("module_name") or "unknown")
                title = str(advisory.get("title") or "npm advisory")
                findings.append(
                    _as_finding(
                        tool="npm-audit",
                        rule_id=f"npm-advisory:{advisory_id}",
                        severity=severity,
                        component=f"node:{module_name}",
                        file=str(lock.relative_to(repo_root)).replace("\\", "/"),
                        line=None,
                        confidence="high",
                        description=f"{project.name}: {title}",
                        recommendation="Upgrade package and regenerate lockfile.",
                        soc2_controls=["CC7.1", "CC7.2"],
                        evidence={"advisory": advisory},
                    )
                )
    return findings, meta


def scan_sast(repo_root: Path) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    meta: dict[str, Any] = {"tool": "sast_scan", "engine": "semgrep", "errors": []}
    semgrep = shutil.which("semgrep")
    if not semgrep:
        meta["errors"].append("semgrep not installed")
        return findings, meta
    res = _run_command([semgrep, "--config", "auto", "--json", "--quiet", "."], cwd=repo_root)
    payload = res.stdout.strip()
    if not payload:
        if res.exit_code not in {0, 1}:
            meta["errors"].append(f"semgrep failed: exit={res.exit_code} stderr={res.stderr[:240]}")
        return findings, meta
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError:
        meta["errors"].append("semgrep output parse failed")
        return findings, meta
    for result in parsed.get("results") or []:
        check_id = str(result.get("check_id") or "semgrep.rule")
        path = str(result.get("path") or "")
        start = result.get("start") if isinstance(result.get("start"), dict) else {}
        line = int(start.get("line") or 0) or None
        extra = result.get("extra") if isinstance(result.get("extra"), dict) else {}
        message = str(extra.get("message") or "Semgrep finding")
        sev = str(extra.get("severity") or "WARNING").upper()
        severity = {"ERROR": "S2", "WARNING": "S3", "INFO": "S4"}.get(sev, "S3")
        findings.append(
            _as_finding(
                tool="semgrep",
                rule_id=check_id,
                severity=severity,
                component=_component_from_file(repo_root / path, repo_root),
                file=path or None,
                line=line,
                confidence="medium",
                description=message,
                recommendation="Apply secure coding remediation for this rule and add regression coverage.",
                soc2_controls=["CC7.2", "CC8.1"],
                evidence={"semgrep": result},
            )
        )
    return findings, meta


def run_security_regression_tests(repo_root: Path) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    meta: dict[str, Any] = {"tool": "security_regression_tests", "commands": [], "errors": []}
    pytest_bin = shutil.which("pytest")
    if not pytest_bin:
        meta["errors"].append("pytest not installed")
        return findings, meta

    commands: list[tuple[str, Path]] = [
        ("pytest -q tests/test_auth_required.py", repo_root / "server"),
        ("pytest -q tests/test_service_api_keys.py", repo_root / "server"),
        ("pytest -q tests/test_auth_tenants_admin.py", repo_root / "server"),
    ]
    for command_text, cwd in commands:
        command = command_text.split(" ")
        res = _run_command(command, cwd=cwd)
        meta["commands"].append(
            {
                "cwd": str(cwd.relative_to(repo_root)).replace("\\", "/"),
                "command": command_text,
                "exit_code": res.exit_code,
            }
        )
        if res.exit_code == 0:
            continue
        if "ImportError while loading conftest" in res.stderr:
            meta["errors"].append(
                f"security regression command skipped due missing test environment: {command_text}"
            )
            continue
        findings.append(
            _as_finding(
                tool="pytest-security-regression",
                rule_id="security.regression.test_failure",
                severity="S2",
                component="server",
                file=None,
                line=None,
                confidence="high",
                description=f"Security regression command failed: {command_text}",
                recommendation="Investigate test failure and restore auth/access control guarantees.",
                soc2_controls=["CC6.3", "CC7.2"],
                evidence={
                    "cwd": str(cwd.relative_to(repo_root)).replace("\\", "/"),
                    "stdout_tail": res.stdout[-1200:],
                    "stderr_tail": res.stderr[-1200:],
                    "exit_code": res.exit_code,
                },
            )
        )
    return findings, meta

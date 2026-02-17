from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from subprocess import CompletedProcess, run


@dataclass(frozen=True)
class ProvisionResult:
    ok: bool
    command: list[str]
    output: str
    error: str | None = None
    steps: list[dict[str, str]] | None = None


@dataclass(frozen=True)
class ProvisioningExecutor:
    script_path: Path
    destroy_script_path: Path
    workdir: Path

    @classmethod
    def default(cls) -> "ProvisioningExecutor":
        repo_root = Path(__file__).resolve().parents[3]
        return cls(
            script_path=repo_root / "tools" / "instance-ops" / "provision.sh",
            destroy_script_path=repo_root / "tools" / "instance-ops" / "destroy.sh",
            workdir=repo_root,
        )

    @staticmethod
    def _step(name: str, status: str, message: str) -> dict[str, str]:
        return {
            "name": name,
            "status": status,
            "message": message,
            "timestamp": datetime.now(tz=UTC)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
        }

    def provision(self, slug: str, base_url: str, dry_run: bool) -> ProvisionResult:
        cmd = [str(self.script_path), "--slug", slug, "--base-url", base_url]
        if dry_run:
            cmd.append("--skip-up")
        steps: list[dict[str, str]] = [
            self._step("prepare", "ok", f"slug={slug} base_url={base_url}")
        ]

        dry_run_mode = os.getenv("CONTROL_PROVISION_DRY_RUN_MODE", "simulate").strip().lower()
        if dry_run and dry_run_mode != "script":
            steps.append(
                self._step(
                    "dry_run", "ok", "simulated provisioning dry-run (script execution disabled)"
                )
            )
            return ProvisionResult(
                ok=True,
                command=cmd,
                output="simulated provisioning dry-run (script execution disabled)",
                steps=steps,
            )

        if not self.script_path.exists():
            steps.append(
                self._step("validate", "error", f"missing provision script: {self.script_path}")
            )
            return ProvisionResult(
                ok=False,
                command=cmd,
                output="",
                error=f"provision script not found: {self.script_path}",
                steps=steps,
            )

        steps.append(self._step("execute_provision", "running", "running provision script"))
        proc: CompletedProcess[str] = run(
            cmd,
            cwd=str(self.workdir),
            text=True,
            capture_output=True,
            check=False,
        )
        output = (proc.stdout or "").strip()
        if proc.returncode == 0:
            steps.append(self._step("execute_provision", "ok", "provision script completed"))
            return ProvisionResult(ok=True, command=cmd, output=output, steps=steps)

        error_blob = (proc.stderr or "").strip()
        steps.append(
            self._step(
                "execute_provision",
                "error",
                error_blob or f"provisioning failed with exit code {proc.returncode}",
            )
        )

        rollback_mode = os.getenv("CONTROL_PROVISION_ROLLBACK_HOOK", "none").strip().lower()
        if rollback_mode == "destroy-keep-data" and not dry_run:
            rollback_cmd = [str(self.destroy_script_path), "--slug", slug, "--keep-data", "--yes"]
            if self.destroy_script_path.exists():
                steps.append(
                    self._step("rollback", "running", "running rollback destroy --keep-data")
                )
                rollback = run(
                    rollback_cmd,
                    cwd=str(self.workdir),
                    text=True,
                    capture_output=True,
                    check=False,
                )
                if rollback.returncode == 0:
                    steps.append(self._step("rollback", "ok", "rollback completed"))
                else:
                    rollback_err = (rollback.stderr or "").strip()
                    steps.append(
                        self._step(
                            "rollback",
                            "error",
                            rollback_err or f"rollback failed with exit code {rollback.returncode}",
                        )
                    )
            else:
                steps.append(
                    self._step(
                        "rollback", "error", f"missing rollback script: {self.destroy_script_path}"
                    )
                )

        return ProvisionResult(
            ok=False,
            command=cmd,
            output=output,
            error=error_blob or f"provisioning failed with exit code {proc.returncode}",
            steps=steps,
        )

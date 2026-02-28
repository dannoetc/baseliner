from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Generic, TypeVar

T = TypeVar("T")

_MIN_TIMEOUT_SECONDS = 30
_MAX_TIMEOUT_SECONDS = 7200
_DEFAULT_BACKOFF_SECONDS = 15.0
_DEFAULT_BACKOFF_MULTIPLIER = 2.0
_DEFAULT_JITTER_SECONDS = 3.0
_DEFAULT_MAX_ATTEMPTS = 2


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    s = str(value).strip().lower()
    if s in {"1", "true", "yes", "y", "on"}:
        return True
    if s in {"0", "false", "no", "n", "off"}:
        return False
    return None


def _pick_value(res: dict[str, Any], *keys: str) -> Any | None:
    for key in keys:
        if key in res:
            return res.get(key)
    return None


def _parse_int(value: Any, *, default: int, min_value: int, max_value: int) -> int:
    try:
        parsed = int(float(value))
    except Exception:
        parsed = default
    if parsed < min_value:
        return min_value
    if parsed > max_value:
        return max_value
    return parsed


def _parse_float(value: Any, *, default: float, min_value: float, max_value: float) -> float:
    try:
        parsed = float(value)
    except Exception:
        parsed = default
    if parsed < min_value:
        return min_value
    if parsed > max_value:
        return max_value
    return parsed


def _parse_terminal_exit_codes(value: Any) -> set[int]:
    if value is None:
        return set()
    if isinstance(value, int):
        return {int(value)}
    if isinstance(value, str):
        parts = [p.strip() for p in value.split(",") if p.strip()]
        out: set[int] = set()
        for part in parts:
            try:
                out.add(int(part))
            except Exception:
                continue
        return out
    if isinstance(value, list):
        out = set()
        for entry in value:
            try:
                out.add(int(entry))
            except Exception:
                continue
        return out
    return set()


@dataclass(frozen=True)
class UninstallPolicy:
    enabled: bool
    max_attempts: int
    timeout_seconds: int
    backoff_seconds: float
    backoff_multiplier: float
    jitter_seconds: float
    terminal_exit_codes: set[int]


@dataclass
class UninstallExecutionResult(Generic[T]):
    result: T
    attempts: list[dict[str, Any]]
    exhausted_retries: bool
    final_classification: str
    final_exit_code: int


def uninstall_hardening_enabled(res: dict[str, Any]) -> bool:
    env_enabled = _parse_bool(os.environ.get("BASELINER_UNINSTALL_HARDENING_ENABLED"))
    if env_enabled is None:
        env_enabled = False
    res_override = _parse_bool(
        _pick_value(
            res,
            "uninstall_hardening_enabled",
            "uninstallHardeningEnabled",
        )
    )
    return env_enabled if res_override is None else res_override


def build_uninstall_policy(
    res: dict[str, Any], *, fallback_timeout_seconds: int
) -> UninstallPolicy:
    enabled = uninstall_hardening_enabled(res)

    timeout_raw = _pick_value(
        res,
        "uninstall_timeout_seconds",
        "uninstallTimeoutSeconds",
    )
    timeout_seconds = _parse_int(
        timeout_raw if timeout_raw is not None else fallback_timeout_seconds,
        default=max(_MIN_TIMEOUT_SECONDS, int(fallback_timeout_seconds)),
        min_value=_MIN_TIMEOUT_SECONDS,
        max_value=_MAX_TIMEOUT_SECONDS,
    )

    max_attempts_raw = _pick_value(
        res,
        "uninstall_retry_max_attempts",
        "uninstallRetryMaxAttempts",
    )
    max_attempts_default = _DEFAULT_MAX_ATTEMPTS if enabled else 1
    max_attempts = _parse_int(
        max_attempts_raw if max_attempts_raw is not None else max_attempts_default,
        default=max_attempts_default,
        min_value=1,
        max_value=5,
    )
    if not enabled:
        max_attempts = 1

    backoff_seconds = _parse_float(
        _pick_value(
            res,
            "uninstall_retry_backoff_seconds",
            "uninstallRetryBackoffSeconds",
        ),
        default=_DEFAULT_BACKOFF_SECONDS,
        min_value=1.0,
        max_value=300.0,
    )
    backoff_multiplier = _parse_float(
        _pick_value(
            res,
            "uninstall_retry_backoff_multiplier",
            "uninstallRetryBackoffMultiplier",
        ),
        default=_DEFAULT_BACKOFF_MULTIPLIER,
        min_value=1.0,
        max_value=4.0,
    )
    jitter_seconds = _parse_float(
        _pick_value(
            res,
            "uninstall_retry_jitter_seconds",
            "uninstallRetryJitterSeconds",
        ),
        default=_DEFAULT_JITTER_SECONDS,
        min_value=0.0,
        max_value=30.0,
    )
    terminal_exit_codes = _parse_terminal_exit_codes(
        _pick_value(
            res,
            "uninstall_terminal_exit_codes",
            "uninstallTerminalExitCodes",
        )
    )

    return UninstallPolicy(
        enabled=enabled,
        max_attempts=max_attempts,
        timeout_seconds=timeout_seconds,
        backoff_seconds=backoff_seconds,
        backoff_multiplier=backoff_multiplier,
        jitter_seconds=jitter_seconds,
        terminal_exit_codes=terminal_exit_codes,
    )


def execute_with_retry(
    *,
    operation: Callable[[int], T],
    policy: UninstallPolicy,
    get_exit_code: Callable[[T], int],
    get_stdout: Callable[[T], str],
    get_stderr: Callable[[T], str],
    clean_output: Callable[[str], str],
    sleep_fn: Callable[[float], None] = time.sleep,
) -> UninstallExecutionResult[T]:
    attempts: list[dict[str, Any]] = []
    result: T | None = None
    final_classification = "unknown"
    final_exit_code = 1
    exhausted_retries = False

    for attempt in range(1, policy.max_attempts + 1):
        started = _utcnow_iso()
        started_mono = time.monotonic()

        result = operation(policy.timeout_seconds)
        exit_code = int(get_exit_code(result))
        stdout = clean_output(get_stdout(result) or "")
        stderr = clean_output(get_stderr(result) or "")
        duration_ms = int((time.monotonic() - started_mono) * 1000)
        timeout_hit = exit_code == 124
        killed_process_tree = timeout_hit and "killed process tree" in stderr.lower()

        if exit_code == 0:
            classification = "success"
            retryable = False
        elif exit_code in policy.terminal_exit_codes:
            classification = "terminal"
            retryable = False
        elif timeout_hit:
            classification = "timeout"
            retryable = True
        else:
            classification = "transient"
            retryable = True

        retry_scheduled = retryable and attempt < policy.max_attempts
        backoff_seconds: float | None = None
        if retry_scheduled:
            delay = policy.backoff_seconds * (policy.backoff_multiplier ** (attempt - 1))
            if policy.jitter_seconds > 0:
                delay += random.uniform(0.0, policy.jitter_seconds)
            backoff_seconds = round(delay, 3)

        attempts.append(
            {
                "attempt": attempt,
                "started_at": started,
                "ended_at": _utcnow_iso(),
                "duration_ms": duration_ms,
                "exit_code": exit_code,
                "stdout": stdout,
                "stderr": stderr,
                "timeout": timeout_hit,
                "killed_process_tree": killed_process_tree,
                "classification": classification,
                "retry_scheduled": retry_scheduled,
                "backoff_seconds": backoff_seconds,
            }
        )

        final_classification = classification
        final_exit_code = exit_code

        if retry_scheduled:
            sleep_fn(backoff_seconds or 0.0)
            continue

        if retryable and attempt >= policy.max_attempts and policy.max_attempts > 1:
            exhausted_retries = True
        break

    if result is None:
        raise RuntimeError("retry execution did not produce a result")

    return UninstallExecutionResult(
        result=result,
        attempts=attempts,
        exhausted_retries=exhausted_retries,
        final_classification=final_classification,
        final_exit_code=final_exit_code,
    )

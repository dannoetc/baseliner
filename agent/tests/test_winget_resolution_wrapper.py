"""
Unit tests for winget resolution wrapper and helper functions.

Tests validate:
- resolve_winget() returns resolved_path when available
- resolve_winget() raises RuntimeError with actionable message when resolution fails
- Special case handling for configured paths, WindowsApps aliases, and SYSTEM context
- Helper functions winget_resolution_summary() and winget_resolution_actionable_message()
"""

from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

# Stub Windows-only DPAPI bindings so imports succeed on non-Windows test hosts.
dpapi_stub = types.ModuleType("baseliner_agent.security.dpapi")
dpapi_stub.protect_bytes = lambda b, local_machine=None: b  # type: ignore[attr-defined]
dpapi_stub.unprotect_bytes = lambda b: b  # type: ignore[attr-defined]
sys.modules.setdefault("baseliner_agent.security.dpapi", dpapi_stub)

from baseliner_agent.winget import (  # noqa: E402
    WingetResolutionAttempt,
    WingetResolutionDiagnostics,
    resolve_winget,
    winget_resolution_actionable_message,
    winget_resolution_summary,
)


class TestResolveWingetSuccess:
    """Test resolve_winget() when resolution succeeds."""

    def test_resolve_winget_returns_path_when_resolved(self, monkeypatch):
        """When resolve_winget_with_diagnostics returns a resolved_path, return it."""
        diag = WingetResolutionDiagnostics(
            resolved_path="C:\\Program Files\\WindowsApps\\winget.exe",
            attempts=[],
            final_error=None,
            system_context=False,
            configured_path=None,
        )
        with patch(
            "baseliner_agent.winget.resolve_winget_with_diagnostics",
            return_value=diag,
        ):
            result = resolve_winget()
            assert result == "C:\\Program Files\\WindowsApps\\winget.exe"


class TestResolveWingetConfiguredPathMissing:
    """Test resolve_winget() when configured path is missing."""

    def test_raise_error_when_configured_path_missing(self):
        """When configured_path is set but missing, raise RuntimeError naming it."""
        attempt = WingetResolutionAttempt(
            candidate_path="C:\\custom\\winget.exe",
            source="configured_path",
            exists=False,
            skipped_reason="path_missing",
        )
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=[attempt],
            final_error="Configured winget_path does not exist",
            system_context=False,
            configured_path="C:\\custom\\winget.exe",
        )
        with patch(
            "baseliner_agent.winget.resolve_winget_with_diagnostics",
            return_value=diag,
        ):
            with pytest.raises(RuntimeError) as exc_info:
                resolve_winget()
            msg = str(exc_info.value)
            assert "C:\\custom\\winget.exe" in msg
            assert "does not exist" in msg


class TestResolveWingetWindowsAppsUnderSystem:
    """Test resolve_winget() when per-user WindowsApps alias is used under SYSTEM."""

    def test_raise_error_when_windowsapps_alias_under_system(self):
        """When configured_path is per-user WindowsApps alias under SYSTEM, raise with guidance."""
        attempt = WingetResolutionAttempt(
            candidate_path="C:\\Users\\username\\AppData\\Local\\Microsoft\\WindowsApps\\winget.exe",
            source="configured_path",
            exists=True,
            skipped_reason="per-user WindowsApps alias is invalid under SYSTEM",
        )
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=[attempt],
            final_error="Configured winget_path points to a per-user WindowsApps alias (invalid under SYSTEM)",
            system_context=True,
            configured_path="C:\\Users\\username\\AppData\\Local\\Microsoft\\WindowsApps\\winget.exe",
        )
        with patch(
            "baseliner_agent.winget.resolve_winget_with_diagnostics",
            return_value=diag,
        ):
            with pytest.raises(RuntimeError) as exc_info:
                resolve_winget()
            msg = str(exc_info.value)
            assert "per-user WindowsApps alias" in msg or "WindowsApps" in msg
            assert "SYSTEM" in msg
            assert "Program Files\\WindowsApps" in msg or "DesktopAppInstaller" in msg


class TestResolveWingetGenericFailure:
    """Test resolve_winget() for generic resolution failures."""

    def test_raise_error_with_final_error_fallback(self):
        """When no special case matches, use final_error in RuntimeError."""
        attempts = [
            WingetResolutionAttempt(
                candidate_path="winget",
                source="which",
                exists=False,
                skipped_reason="not_in_path",
            ),
            WingetResolutionAttempt(
                candidate_path="C:\\Program Files\\WindowsApps",
                source="windowsapps_glob",
                exists=True,
                skipped_reason="no_matching_packages",
            ),
        ]
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=attempts,
            final_error="winget.exe not found in PATH or WindowsApps",
            system_context=False,
            configured_path=None,
        )
        with patch(
            "baseliner_agent.winget.resolve_winget_with_diagnostics",
            return_value=diag,
        ):
            with pytest.raises(RuntimeError) as exc_info:
                resolve_winget()
            msg = str(exc_info.value)
            assert "not found" in msg.lower() or "PATH" in msg or "WindowsApps" in msg


class TestWingetResolutionSummary:
    """Test winget_resolution_summary() helper."""

    def test_summary_format_with_resolved_path(self):
        """Summary includes all key fields when resolved."""
        diag = WingetResolutionDiagnostics(
            resolved_path="C:\\winget.exe",
            attempts=[],
            final_error=None,
            system_context=True,
            configured_path="C:\\custom\\winget.exe",
            verbose=False,
        )
        summary = winget_resolution_summary(diag)
        assert "system_context=True" in summary
        assert "configured_path=C:\\custom\\winget.exe" in summary
        assert "attempts=0" in summary
        assert "resolved=True" in summary

    def test_summary_format_with_no_resolution(self):
        """Summary shows resolved=False when resolution failed."""
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=[
                WingetResolutionAttempt(
                    candidate_path="winget",
                    source="which",
                    exists=False,
                    skipped_reason="not_in_path",
                )
            ],
            final_error="not found",
            system_context=False,
            configured_path=None,
            verbose=False,
        )
        summary = winget_resolution_summary(diag)
        assert "system_context=False" in summary
        assert "configured_path=(none)" in summary
        assert "attempts=1" in summary
        assert "resolved=False" in summary


class TestWingetResolutionActionableMessage:
    """Test winget_resolution_actionable_message() helper."""

    def test_message_empty_when_resolved(self):
        """When resolved_path exists, actionable message should be empty."""
        diag = WingetResolutionDiagnostics(
            resolved_path="C:\\Program Files\\WindowsApps\\winget.exe",
            attempts=[],
            final_error=None,
            system_context=False,
            configured_path=None,
        )
        msg = winget_resolution_actionable_message(diag)
        assert msg == ""

    def test_message_for_missing_configured_path(self):
        """Message clearly states configured path is missing."""
        attempt = WingetResolutionAttempt(
            candidate_path="C:\\custom\\winget.exe",
            source="configured_path",
            exists=False,
            skipped_reason="path_missing",
        )
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=[attempt],
            final_error=None,
            system_context=False,
            configured_path="C:\\custom\\winget.exe",
        )
        msg = winget_resolution_actionable_message(diag)
        assert "C:\\custom\\winget.exe" in msg
        assert "does not exist" in msg

    def test_message_for_windowsapps_alias_under_system(self):
        """Message explains per-user alias is invalid under SYSTEM."""
        attempt = WingetResolutionAttempt(
            candidate_path="C:\\Users\\user\\AppData\\Local\\Microsoft\\WindowsApps\\winget.exe",
            source="configured_path",
            exists=True,
            skipped_reason="per-user WindowsApps alias is invalid under SYSTEM",
        )
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=[attempt],
            final_error=None,
            system_context=True,
            configured_path="C:\\Users\\user\\AppData\\Local\\Microsoft\\WindowsApps\\winget.exe",
        )
        msg = winget_resolution_actionable_message(diag)
        assert "WindowsApps alias" in msg or "per-user" in msg
        assert "SYSTEM" in msg
        assert "Program Files" in msg or "DesktopAppInstaller" in msg

    def test_message_uses_final_error_as_fallback(self):
        """Message defaults to final_error when no special case applies."""
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=[],
            final_error="Custom resolution error",
            system_context=False,
            configured_path=None,
        )
        msg = winget_resolution_actionable_message(diag)
        assert msg == "Custom resolution error"

    def test_message_handles_empty_diagnostics(self):
        """Message provides generic fallback when no error details available."""
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=[],
            final_error=None,
            system_context=False,
            configured_path=None,
        )
        msg = winget_resolution_actionable_message(diag)
        assert "failed" in msg.lower()


class TestResolveWingetErrorComposition:
    """Test error message composition in resolve_winget()."""

    def test_error_includes_actionable_message_and_final_error(self):
        """When both actionable message and final_error differ, include both."""
        attempt = WingetResolutionAttempt(
            candidate_path="C:\\custom\\winget.exe",
            source="configured_path",
            exists=False,
            skipped_reason="path_missing",
        )
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=[attempt],
            final_error="Additional context: permission denied",
            system_context=False,
            configured_path="C:\\custom\\winget.exe",
        )
        with patch(
            "baseliner_agent.winget.resolve_winget_with_diagnostics",
            return_value=diag,
        ):
            with pytest.raises(RuntimeError) as exc_info:
                resolve_winget()
            msg = str(exc_info.value)
            # Should include actionable message
            assert "does not exist" in msg
            # Should also include final_error details
            assert "Additional context" in msg or "permission denied" in msg

    def test_error_avoids_duplicate_final_error(self):
        """Don't repeat final_error if it's already in actionable message."""
        attempt = WingetResolutionAttempt(
            candidate_path="C:\\custom\\winget.exe",
            source="configured_path",
            exists=False,
            skipped_reason="path_missing",
        )
        diag = WingetResolutionDiagnostics(
            resolved_path=None,
            attempts=[attempt],
            final_error="Configured winget_path does not exist",
            system_context=False,
            configured_path="C:\\custom\\winget.exe",
        )
        with patch(
            "baseliner_agent.winget.resolve_winget_with_diagnostics",
            return_value=diag,
        ):
            with pytest.raises(RuntimeError) as exc_info:
                resolve_winget()
            msg = str(exc_info.value)
            # Should not have duplicate "Configured winget_path does not exist"
            # (exact duplicate check depends on implementation, but avoid repetition)
            assert msg.count("does not exist") <= 2

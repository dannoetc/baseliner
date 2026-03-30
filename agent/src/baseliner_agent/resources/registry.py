from __future__ import annotations

from typing import Any, Callable

from baseliner_agent.engine import ResourceHandler

from .script_powershell import PowerShellScriptHandler
from .windows_resources import (
    WindowsAuditPolicyHandler,
    WindowsBitLockerVolumeHandler,
    WindowsDefenderPreferenceHandler,
    WindowsFeatureHandler,
    WindowsFirewallProfileHandler,
    WindowsFirewallRuleHandler,
    WindowsLocalGroupHandler,
    WindowsLocalGroupMemberHandler,
    WindowsLocalUserHandler,
    WindowsRegistryKeyHandler,
    WindowsRegistryValueHandler,
    WindowsScheduledTaskHandler,
    WindowsServiceHandler,
    WindowsUserRightsAssignmentHandler,
)
from .winget_package import WingetPackageHandler


def default_handlers(
    *,
    progress_cb: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, ResourceHandler]:
    """Default engine handlers supported by the MVP agent."""
    winget = WingetPackageHandler(progress_cb=progress_cb)
    ps = PowerShellScriptHandler()
    windows_registry = WindowsRegistryValueHandler()
    windows_registry_key = WindowsRegistryKeyHandler()
    windows_service = WindowsServiceHandler()
    windows_feature = WindowsFeatureHandler()
    windows_local_user = WindowsLocalUserHandler()
    windows_local_group = WindowsLocalGroupHandler()
    windows_local_group_member = WindowsLocalGroupMemberHandler()
    windows_firewall_rule = WindowsFirewallRuleHandler()
    windows_firewall_profile = WindowsFirewallProfileHandler()
    windows_defender_preference = WindowsDefenderPreferenceHandler()
    windows_bitlocker_volume = WindowsBitLockerVolumeHandler()
    windows_audit_policy = WindowsAuditPolicyHandler()
    windows_user_rights_assignment = WindowsUserRightsAssignmentHandler()
    windows_scheduled_task = WindowsScheduledTaskHandler()
    return {
        winget.resource_type: winget,
        ps.resource_type: ps,
        windows_registry.resource_type: windows_registry,
        windows_registry_key.resource_type: windows_registry_key,
        windows_service.resource_type: windows_service,
        windows_feature.resource_type: windows_feature,
        windows_local_user.resource_type: windows_local_user,
        windows_local_group.resource_type: windows_local_group,
        windows_local_group_member.resource_type: windows_local_group_member,
        windows_firewall_rule.resource_type: windows_firewall_rule,
        windows_firewall_profile.resource_type: windows_firewall_profile,
        windows_defender_preference.resource_type: windows_defender_preference,
        windows_bitlocker_volume.resource_type: windows_bitlocker_volume,
        windows_audit_policy.resource_type: windows_audit_policy,
        windows_user_rights_assignment.resource_type: windows_user_rights_assignment,
        windows_scheduled_task.resource_type: windows_scheduled_task,
    }

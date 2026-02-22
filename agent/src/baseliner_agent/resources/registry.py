from __future__ import annotations

from baseliner_agent.engine import ResourceHandler

from .script_powershell import PowerShellScriptHandler
from .windows_resources import (
    WindowsFeatureHandler,
    WindowsLocalGroupMemberHandler,
    WindowsLocalUserHandler,
    WindowsRegistryValueHandler,
    WindowsServiceHandler,
)
from .winget_package import WingetPackageHandler


def default_handlers() -> dict[str, ResourceHandler]:
    """Default engine handlers supported by the MVP agent."""
    winget = WingetPackageHandler()
    ps = PowerShellScriptHandler()
    windows_registry = WindowsRegistryValueHandler()
    windows_service = WindowsServiceHandler()
    windows_feature = WindowsFeatureHandler()
    windows_local_user = WindowsLocalUserHandler()
    windows_local_group_member = WindowsLocalGroupMemberHandler()
    return {
        winget.resource_type: winget,
        ps.resource_type: ps,
        windows_registry.resource_type: windows_registry,
        windows_service.resource_type: windows_service,
        windows_feature.resource_type: windows_feature,
        windows_local_user.resource_type: windows_local_user,
        windows_local_group_member.resource_type: windows_local_group_member,
    }

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
from typing import Any


def _control(
    *,
    framework: str,
    control_id: str,
    title: str,
    severity: str,
    description: str | None = None,
    references: list[str] | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    control: dict[str, Any] = {
        "framework": framework,
        "control_id": control_id,
        "title": title,
        "severity": severity,
    }
    if description:
        control["description"] = description
    if references:
        control["references"] = references
    if tags:
        control["tags"] = tags
    return control


def _cis(
    control_id: str,
    title: str,
    severity: str,
    description: str,
    tags: list[str],
) -> dict[str, Any]:
    return _control(
        framework="CIS-Controls-v8",
        control_id=control_id,
        title=title,
        severity=severity,
        description=description,
        references=[f"CIS Controls v8.1 Safeguard {control_id}"],
        tags=tags,
    )


def _nist(
    control_id: str,
    title: str,
    severity: str,
    description: str,
    tags: list[str],
) -> dict[str, Any]:
    return _control(
        framework="NIST-800-53",
        control_id=control_id,
        title=title,
        severity=severity,
        description=description,
        references=[f"NIST SP 800-53 Rev. 5 {control_id}"],
        tags=tags,
    )


def _controls(*items: tuple[str, str, str, str]) -> list[dict[str, str]]:
    return [
        {
            "framework": framework,
            "control_id": control_id,
            "title": title,
            "severity": severity,
        }
        for framework, control_id, title, severity in items
    ]


PACKS: list[dict[str, Any]] = [
    {
        "name": "Baseline Pack - CIS Controls v8.1",
        "description": (
            "Windows endpoint hardening baseline mapped to CIS Controls v8.1 safeguards. "
            "Uses the canonical framework key CIS-Controls-v8 for backward compatibility."
        ),
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.firewall.profile",
                "id": "cis-firewall-domain-enabled",
                "profile": "domain",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    _cis(
                        "4.5",
                        "Implement and Manage a Firewall on End-User Devices",
                        "high",
                        "Require firewall protection on domain-connected endpoint interfaces.",
                        ["firewall", "network", "hardening"],
                    ),
                    _cis(
                        "4.1",
                        "Establish and Maintain a Secure Configuration Process",
                        "medium",
                        "Treat host firewall posture as a managed baseline configuration item.",
                        ["configuration", "hardening", "endpoint"],
                    ),
                ],
            },
            {
                "type": "windows.firewall.profile",
                "id": "cis-firewall-private-enabled",
                "profile": "private",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    _cis(
                        "4.5",
                        "Implement and Manage a Firewall on End-User Devices",
                        "high",
                        "Require firewall protection on private endpoint interfaces.",
                        ["firewall", "network", "hardening"],
                    ),
                    _cis(
                        "4.1",
                        "Establish and Maintain a Secure Configuration Process",
                        "medium",
                        "Continuously enforce firewall defaults as part of endpoint baseline drift control.",
                        ["configuration", "hardening", "endpoint"],
                    ),
                ],
            },
            {
                "type": "windows.firewall.profile",
                "id": "cis-firewall-public-enabled",
                "profile": "public",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    _cis(
                        "4.5",
                        "Implement and Manage a Firewall on End-User Devices",
                        "critical",
                        "Require firewall protection on public and untrusted endpoint interfaces.",
                        ["firewall", "network", "hardening"],
                    ),
                    _cis(
                        "4.1",
                        "Establish and Maintain a Secure Configuration Process",
                        "high",
                        "Maintain strict public-network firewall posture as a baseline configuration setting.",
                        ["configuration", "hardening", "endpoint"],
                    ),
                ],
            },
            {
                "type": "windows.registry.value",
                "id": "cis-firewall-domain-default-inbound-block",
                "hive": "HKLM",
                "key_path": (
                    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
                    r"\DomainProfile"
                ),
                "value_name": "DefaultInboundAction",
                "value_type": "DWord",
                "data": 1,
                "ensure": "present",
                "controls": [
                    _cis(
                        "4.5",
                        "Implement and Manage a Firewall on End-User Devices",
                        "high",
                        "Set the domain firewall profile default inbound behavior to block unsolicited traffic.",
                        ["firewall", "network", "hardening"],
                    ),
                    _cis(
                        "4.1",
                        "Establish and Maintain a Secure Configuration Process",
                        "medium",
                        "Encode default inbound policy in auditable registry-backed endpoint configuration.",
                        ["configuration", "audit", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.registry.value",
                "id": "cis-firewall-private-default-inbound-block",
                "hive": "HKLM",
                "key_path": (
                    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
                    r"\StandardProfile"
                ),
                "value_name": "DefaultInboundAction",
                "value_type": "DWord",
                "data": 1,
                "ensure": "present",
                "controls": [
                    _cis(
                        "4.5",
                        "Implement and Manage a Firewall on End-User Devices",
                        "high",
                        "Set the private firewall profile default inbound behavior to block unsolicited traffic.",
                        ["firewall", "network", "hardening"],
                    ),
                    _cis(
                        "4.1",
                        "Establish and Maintain a Secure Configuration Process",
                        "medium",
                        "Keep private profile packet-filter defaults under explicit endpoint configuration control.",
                        ["configuration", "hardening", "network"],
                    ),
                ],
            },
            {
                "type": "windows.registry.value",
                "id": "cis-firewall-public-default-inbound-block",
                "hive": "HKLM",
                "key_path": (
                    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
                    r"\PublicProfile"
                ),
                "value_name": "DefaultInboundAction",
                "value_type": "DWord",
                "data": 1,
                "ensure": "present",
                "controls": [
                    _cis(
                        "4.5",
                        "Implement and Manage a Firewall on End-User Devices",
                        "critical",
                        "Set the public firewall profile default inbound behavior to block unsolicited traffic.",
                        ["firewall", "network", "hardening"],
                    ),
                    _cis(
                        "4.1",
                        "Establish and Maintain a Secure Configuration Process",
                        "high",
                        "Provide auditable baseline evidence that public-profile ingress is default-deny.",
                        ["configuration", "audit", "network"],
                    ),
                ],
            },
            {
                "type": "windows.firewall.rule",
                "id": "cis-firewall-rule-block-smb-public",
                "rule_name": "Baseliner Block SMB Inbound (Public)",
                "direction": "inbound",
                "action": "block",
                "protocol": "tcp",
                "local_port": "445",
                "profile": "public",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    _cis(
                        "4.5",
                        "Implement and Manage a Firewall on End-User Devices",
                        "high",
                        "Block inbound SMB on public profiles to reduce exposed lateral-movement surface.",
                        ["firewall", "network", "hardening"],
                    ),
                    _cis(
                        "12.3",
                        "Securely Manage Network Infrastructure",
                        "medium",
                        "Constrain high-risk management protocols at the host boundary by default.",
                        ["network", "hardening", "defense"],
                    ),
                ],
            },
            {
                "type": "windows.defender.preference",
                "id": "cis-defender-realtime-monitoring",
                "setting_name": "DisableRealtimeMonitoring",
                "value": False,
                "ensure": "present",
                "controls": [
                    _cis(
                        "10.1",
                        "Deploy and Maintain Anti-Malware Software",
                        "critical",
                        "Require active Defender real-time protection on Windows endpoints.",
                        ["defender", "malware", "hardening"],
                    ),
                    _cis(
                        "13.7",
                        "Deploy Host-Based Detection",
                        "medium",
                        "Preserve endpoint detection visibility by keeping malware telemetry controls active.",
                        ["defender", "detection", "endpoint"],
                    ),
                ],
            },
            {
                "type": "windows.defender.preference",
                "id": "cis-defender-behavior-monitoring",
                "setting_name": "DisableBehaviorMonitoring",
                "value": False,
                "ensure": "present",
                "controls": [
                    _cis(
                        "10.1",
                        "Deploy and Maintain Anti-Malware Software",
                        "high",
                        "Enable behavior-based malware monitoring to improve endpoint threat detection depth.",
                        ["defender", "malware", "hardening"],
                    ),
                    _cis(
                        "13.7",
                        "Deploy Host-Based Detection",
                        "medium",
                        "Increase host-based anomaly detection signal for suspicious runtime behavior.",
                        ["defender", "detection", "endpoint"],
                    ),
                ],
            },
            {
                "type": "windows.defender.preference",
                "id": "cis-defender-script-scanning",
                "setting_name": "DisableScriptScanning",
                "value": False,
                "ensure": "present",
                "controls": [
                    _cis(
                        "10.1",
                        "Deploy and Maintain Anti-Malware Software",
                        "high",
                        "Enable script content scanning to detect malicious PowerShell and script payloads.",
                        ["defender", "malware", "hardening"],
                    ),
                    _cis(
                        "13.7",
                        "Deploy Host-Based Detection",
                        "medium",
                        "Capture script-based attack signals in endpoint malware controls.",
                        ["defender", "detection", "endpoint"],
                    ),
                ],
            },
            {
                "type": "windows.defender.preference",
                "id": "cis-defender-pua-protection",
                "setting_name": "PUAProtection",
                "value": 1,
                "ensure": "present",
                "controls": [
                    _cis(
                        "10.1",
                        "Deploy and Maintain Anti-Malware Software",
                        "high",
                        "Enable Defender potentially unwanted application protection on endpoints.",
                        ["defender", "malware", "software"],
                    ),
                    _cis(
                        "2.7",
                        "Allowlist Authorized Software",
                        "medium",
                        "Reduce execution of unauthorized software families by enforcing PUA protections.",
                        ["software", "allowlist", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.bitlocker.volume",
                "id": "cis-bitlocker-os-volume",
                "mount_point": "C:",
                "protection_status": "on",
                "min_encryption_percentage": 95,
                "ensure": "present",
                "controls": [
                    _cis(
                        "3.11",
                        "Encrypt Sensitive Data at Rest",
                        "critical",
                        "Require BitLocker protection and near-full encryption for the operating system volume.",
                        ["bitlocker", "encryption", "data-protection"],
                    ),
                    _cis(
                        "4.1",
                        "Establish and Maintain a Secure Configuration Process",
                        "medium",
                        "Track disk-encryption posture as a mandatory endpoint hardening baseline setting.",
                        ["bitlocker", "configuration", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.feature",
                "id": "cis-feature-smb1-absent",
                "feature_name": "SMB1Protocol",
                "ensure": "absent",
                "controls": [
                    _cis(
                        "4.8",
                        "Uninstall or Disable Unnecessary Services on Enterprise Assets and Software",
                        "high",
                        "Remove SMBv1 to retire legacy protocol surface and reduce endpoint attack exposure.",
                        ["hardening", "network", "legacy-protocols"],
                    ),
                    _cis(
                        "4.1",
                        "Establish and Maintain a Secure Configuration Process",
                        "medium",
                        "Codify legacy-protocol removal as part of secure endpoint baseline standards.",
                        ["configuration", "hardening", "network"],
                    ),
                ],
            },
            {
                "type": "windows.registry.value",
                "id": "cis-registry-uac-enablelua",
                "hive": "HKLM",
                "key_path": r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System",
                "value_name": "EnableLUA",
                "value_type": "DWord",
                "data": 1,
                "ensure": "present",
                "controls": [
                    _cis(
                        "5.4",
                        "Restrict Administrator Privileges to Dedicated Administrator Accounts",
                        "high",
                        "Require UAC elevation boundaries to reduce unrestricted administrative execution.",
                        ["identity", "privilege", "hardening"],
                    ),
                    _cis(
                        "4.1",
                        "Establish and Maintain a Secure Configuration Process",
                        "medium",
                        "Treat UAC enforcement as a high-signal local hardening baseline control.",
                        ["configuration", "identity", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.local_group_member",
                "id": "cis-local-admins-no-guest",
                "group_name": "Administrators",
                "member_name": "Guest",
                "ensure": "absent",
                "controls": [
                    _cis(
                        "5.4",
                        "Restrict Administrator Privileges to Dedicated Administrator Accounts",
                        "high",
                        "Prevent built-in guest account privilege escalation through local administrators group.",
                        ["identity", "privilege", "access-control"],
                    ),
                    _cis(
                        "6.8",
                        "Define and Maintain Role-Based Access Control",
                        "medium",
                        "Reduce local admin membership drift by explicitly denying non-admin identities.",
                        ["identity", "access-control", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.user_rights_assignment",
                "id": "cis-rights-deny-rdp-guests",
                "right_name": "SeDenyRemoteInteractiveLogonRight",
                "principals": ["Guests"],
                "ensure": "present",
                "controls": [
                    _cis(
                        "6.8",
                        "Define and Maintain Role-Based Access Control",
                        "high",
                        "Deny remote interactive logon to guest principals to tighten remote access posture.",
                        ["identity", "access-control", "hardening"],
                    ),
                    _cis(
                        "5.4",
                        "Restrict Administrator Privileges to Dedicated Administrator Accounts",
                        "medium",
                        "Apply explicit user-right restrictions to limit privileged remote entry points.",
                        ["identity", "privilege", "remote-access"],
                    ),
                ],
            },
            {
                "type": "windows.audit_policy",
                "id": "cis-audit-logon",
                "subcategory": "Logon",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": [
                    _cis(
                        "8.2",
                        "Collect Audit Logs",
                        "high",
                        "Capture successful and failed logons for endpoint access accountability evidence.",
                        ["audit", "identity", "evidence"],
                    ),
                    _cis(
                        "8.5",
                        "Collect Detailed Audit Logs",
                        "medium",
                        "Retain high-signal logon outcomes used in investigations and compliance snapshots.",
                        ["audit", "evidence", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.audit_policy",
                "id": "cis-audit-group-membership",
                "subcategory": "Group Membership",
                "setting": "success",
                "ensure": "present",
                "controls": [
                    _cis(
                        "8.2",
                        "Collect Audit Logs",
                        "high",
                        "Record group-membership logon context for privilege usage visibility.",
                        ["audit", "identity", "privilege"],
                    ),
                    _cis(
                        "8.5",
                        "Collect Detailed Audit Logs",
                        "medium",
                        "Improve forensic context for access-control and entitlement investigations.",
                        ["audit", "evidence", "access-control"],
                    ),
                ],
            },
            {
                "type": "windows.audit_policy",
                "id": "cis-audit-policy-change",
                "subcategory": "Audit Policy Change",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": [
                    _cis(
                        "8.2",
                        "Collect Audit Logs",
                        "high",
                        "Generate records when audit policy controls are modified on endpoints.",
                        ["audit", "configuration", "evidence"],
                    ),
                    _cis(
                        "8.5",
                        "Collect Detailed Audit Logs",
                        "medium",
                        "Provide traceable evidence for policy tamper attempts and defensive control drift.",
                        ["audit", "evidence", "hardening"],
                    ),
                ],
            },
            {
                "type": "winget.package",
                "id": "microsoft.edge",
                "name": "Microsoft Edge",
                "package_id": "Microsoft.Edge",
                "ensure": "present",
                "allow_upgrade": True,
                "controls": [
                    _cis(
                        "2.7",
                        "Allowlist Authorized Software",
                        "medium",
                        "Track approved endpoint browser software as part of authorized software posture.",
                        ["software", "allowlist", "inventory"],
                    ),
                    _cis(
                        "7.3",
                        "Perform Automated Operating System Patch Management",
                        "medium",
                        "Maintain a patchable, managed software channel for a core endpoint browser.",
                        ["software", "patching", "hardening"],
                    ),
                ],
            },
        ],
    },
    {
        "name": "Baseline Pack - NIST 800-53 Rev. 5",
        "description": (
            "Windows endpoint hardening baseline mapped to NIST SP 800-53 Rev. 5 controls. "
            "Uses the canonical framework key NIST-800-53 for backward compatibility."
        ),
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.firewall.profile",
                "id": "nist-firewall-domain-enabled",
                "profile": "domain",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SC-7",
                        "Boundary Protection",
                        "high",
                        "Require host firewall enforcement on domain-connected endpoint networks.",
                        ["firewall", "network", "hardening"],
                    ),
                    _nist(
                        "CM-6",
                        "Configuration Settings",
                        "medium",
                        "Maintain domain firewall enablement as a managed baseline configuration setting.",
                        ["configuration", "network", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.firewall.profile",
                "id": "nist-firewall-private-enabled",
                "profile": "private",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SC-7",
                        "Boundary Protection",
                        "high",
                        "Require host firewall enforcement on private endpoint networks.",
                        ["firewall", "network", "hardening"],
                    ),
                    _nist(
                        "CM-6",
                        "Configuration Settings",
                        "medium",
                        "Maintain private firewall enablement as an auditable endpoint configuration baseline.",
                        ["configuration", "network", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.firewall.profile",
                "id": "nist-firewall-public-enabled",
                "profile": "public",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SC-7",
                        "Boundary Protection",
                        "critical",
                        "Require host firewall enforcement on untrusted public endpoint networks.",
                        ["firewall", "network", "hardening"],
                    ),
                    _nist(
                        "CM-6",
                        "Configuration Settings",
                        "high",
                        "Track public-network firewall status as a high-priority endpoint baseline check.",
                        ["configuration", "network", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.registry.value",
                "id": "nist-firewall-domain-default-inbound-block",
                "hive": "HKLM",
                "key_path": (
                    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
                    r"\DomainProfile"
                ),
                "value_name": "DefaultInboundAction",
                "value_type": "DWord",
                "data": 1,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SC-7",
                        "Boundary Protection",
                        "high",
                        "Set domain firewall default inbound action to block unsolicited traffic.",
                        ["firewall", "network", "hardening"],
                    ),
                    _nist(
                        "CM-6",
                        "Configuration Settings",
                        "medium",
                        "Encode inbound default-deny domain posture as a stable endpoint configuration value.",
                        ["configuration", "audit", "network"],
                    ),
                ],
            },
            {
                "type": "windows.registry.value",
                "id": "nist-firewall-private-default-inbound-block",
                "hive": "HKLM",
                "key_path": (
                    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
                    r"\StandardProfile"
                ),
                "value_name": "DefaultInboundAction",
                "value_type": "DWord",
                "data": 1,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SC-7",
                        "Boundary Protection",
                        "high",
                        "Set private firewall default inbound action to block unsolicited traffic.",
                        ["firewall", "network", "hardening"],
                    ),
                    _nist(
                        "CM-6",
                        "Configuration Settings",
                        "medium",
                        "Retain private-network default-deny ingress as a governed endpoint baseline.",
                        ["configuration", "network", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.registry.value",
                "id": "nist-firewall-public-default-inbound-block",
                "hive": "HKLM",
                "key_path": (
                    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
                    r"\PublicProfile"
                ),
                "value_name": "DefaultInboundAction",
                "value_type": "DWord",
                "data": 1,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SC-7",
                        "Boundary Protection",
                        "critical",
                        "Set public firewall default inbound action to block unsolicited traffic.",
                        ["firewall", "network", "hardening"],
                    ),
                    _nist(
                        "CM-6",
                        "Configuration Settings",
                        "high",
                        "Use registry-backed evidence for strict public-profile ingress controls.",
                        ["configuration", "audit", "network"],
                    ),
                ],
            },
            {
                "type": "windows.firewall.rule",
                "id": "nist-firewall-rule-block-smb-public",
                "rule_name": "Baseliner Block SMB Inbound (Public)",
                "direction": "inbound",
                "action": "block",
                "protocol": "tcp",
                "local_port": "445",
                "profile": "public",
                "enabled": True,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SC-7",
                        "Boundary Protection",
                        "high",
                        "Explicitly block inbound SMB on public profiles to reduce exposed attack surface.",
                        ["firewall", "network", "hardening"],
                    ),
                    _nist(
                        "CM-7",
                        "Least Functionality",
                        "medium",
                        "Constrain unnecessary endpoint network functionality on untrusted network profiles.",
                        ["network", "hardening", "least-functionality"],
                    ),
                ],
            },
            {
                "type": "windows.defender.preference",
                "id": "nist-defender-realtime-monitoring",
                "setting_name": "DisableRealtimeMonitoring",
                "value": False,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SI-3",
                        "Malicious Code Protection",
                        "critical",
                        "Require active Defender real-time malware protection on endpoints.",
                        ["defender", "malware", "hardening"],
                    ),
                    _nist(
                        "SI-4",
                        "System Monitoring",
                        "medium",
                        "Preserve endpoint threat telemetry by keeping primary malware monitoring active.",
                        ["defender", "detection", "monitoring"],
                    ),
                ],
            },
            {
                "type": "windows.defender.preference",
                "id": "nist-defender-behavior-monitoring",
                "setting_name": "DisableBehaviorMonitoring",
                "value": False,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SI-3",
                        "Malicious Code Protection",
                        "high",
                        "Enable behavior-based anti-malware analysis for endpoint threat detection coverage.",
                        ["defender", "malware", "hardening"],
                    ),
                    _nist(
                        "SI-4",
                        "System Monitoring",
                        "medium",
                        "Strengthen runtime endpoint monitoring through behavior-detection controls.",
                        ["defender", "monitoring", "detection"],
                    ),
                ],
            },
            {
                "type": "windows.defender.preference",
                "id": "nist-defender-script-scanning",
                "setting_name": "DisableScriptScanning",
                "value": False,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SI-3",
                        "Malicious Code Protection",
                        "high",
                        "Enable script scanning to reduce script-borne malware execution risk.",
                        ["defender", "malware", "hardening"],
                    ),
                    _nist(
                        "SI-4",
                        "System Monitoring",
                        "medium",
                        "Capture script-based attack patterns in endpoint monitoring telemetry.",
                        ["defender", "monitoring", "evidence"],
                    ),
                ],
            },
            {
                "type": "windows.bitlocker.volume",
                "id": "nist-bitlocker-os-volume",
                "mount_point": "C:",
                "protection_status": "on",
                "min_encryption_percentage": 95,
                "ensure": "present",
                "controls": [
                    _nist(
                        "SC-28",
                        "Protection of Information at Rest",
                        "critical",
                        "Require BitLocker protection for endpoint data-at-rest on the operating system volume.",
                        ["bitlocker", "encryption", "data-protection"],
                    ),
                    _nist(
                        "SC-13",
                        "Cryptographic Protection",
                        "high",
                        "Use platform-native encryption controls to enforce cryptographic data protection.",
                        ["bitlocker", "cryptography", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.feature",
                "id": "nist-feature-smb1-absent",
                "feature_name": "SMB1Protocol",
                "ensure": "absent",
                "controls": [
                    _nist(
                        "CM-7",
                        "Least Functionality",
                        "high",
                        "Remove SMBv1 to reduce deprecated protocol exposure on managed endpoints.",
                        ["network", "hardening", "least-functionality"],
                    ),
                    _nist(
                        "SI-2",
                        "Flaw Remediation",
                        "medium",
                        "Retire legacy protocol components associated with elevated exploit and remediation risk.",
                        ["hardening", "vulnerability", "patching"],
                    ),
                ],
            },
            {
                "type": "windows.registry.value",
                "id": "nist-registry-uac-enablelua",
                "hive": "HKLM",
                "key_path": r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System",
                "value_name": "EnableLUA",
                "value_type": "DWord",
                "data": 1,
                "ensure": "present",
                "controls": [
                    _nist(
                        "AC-6",
                        "Least Privilege",
                        "high",
                        "Require UAC privilege boundaries to reduce unrestricted administrative execution.",
                        ["identity", "privilege", "hardening"],
                    ),
                    _nist(
                        "CM-6",
                        "Configuration Settings",
                        "medium",
                        "Treat UAC enablement as a baseline endpoint configuration compliance control.",
                        ["configuration", "identity", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.local_group_member",
                "id": "nist-local-admins-no-guest",
                "group_name": "Administrators",
                "member_name": "Guest",
                "ensure": "absent",
                "controls": [
                    _nist(
                        "AC-2",
                        "Account Management",
                        "medium",
                        "Reduce unmanaged local-account privilege paths in the Administrators group.",
                        ["identity", "account-management", "hardening"],
                    ),
                    _nist(
                        "AC-6",
                        "Least Privilege",
                        "high",
                        "Constrain local administrative access to explicitly authorized identities.",
                        ["identity", "privilege", "access-control"],
                    ),
                ],
            },
            {
                "type": "windows.user_rights_assignment",
                "id": "nist-rights-deny-rdp-guests",
                "right_name": "SeDenyRemoteInteractiveLogonRight",
                "principals": ["Guests"],
                "ensure": "present",
                "controls": [
                    _nist(
                        "AC-17",
                        "Remote Access",
                        "high",
                        "Deny remote interactive logon rights to guest principals on managed endpoints.",
                        ["identity", "remote-access", "hardening"],
                    ),
                    _nist(
                        "AC-6",
                        "Least Privilege",
                        "high",
                        "Apply least-privilege restrictions to endpoint remote logon rights assignments.",
                        ["identity", "privilege", "access-control"],
                    ),
                ],
            },
            {
                "type": "windows.audit_policy",
                "id": "nist-audit-logon",
                "subcategory": "Logon",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": [
                    _nist(
                        "AU-2",
                        "Event Logging",
                        "high",
                        "Collect successful and failed endpoint logon records for access monitoring.",
                        ["audit", "identity", "evidence"],
                    ),
                    _nist(
                        "AU-12",
                        "Audit Record Generation",
                        "high",
                        "Ensure endpoint audit policy generates actionable logon audit records.",
                        ["audit", "evidence", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.audit_policy",
                "id": "nist-audit-policy-change",
                "subcategory": "Audit Policy Change",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": [
                    _nist(
                        "AU-2",
                        "Event Logging",
                        "medium",
                        "Record changes to audit configuration for endpoint control-governance evidence.",
                        ["audit", "configuration", "evidence"],
                    ),
                    _nist(
                        "AU-12",
                        "Audit Record Generation",
                        "high",
                        "Generate auditable records when endpoint audit settings are modified.",
                        ["audit", "evidence", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.audit_policy",
                "id": "nist-audit-security-system-extension",
                "subcategory": "Security System Extension",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": [
                    _nist(
                        "AU-2",
                        "Event Logging",
                        "medium",
                        "Capture security subsystem extension events for endpoint integrity monitoring.",
                        ["audit", "system", "evidence"],
                    ),
                    _nist(
                        "SI-4",
                        "System Monitoring",
                        "medium",
                        "Use security subsystem audit events as host-level monitoring signals.",
                        ["audit", "monitoring", "hardening"],
                    ),
                ],
            },
            {
                "type": "windows.service",
                "id": "nist-service-wuauserv",
                "service_name": "wuauserv",
                "startup_type": "auto",
                "state": "running",
                "ensure": "present",
                "controls": [
                    _nist(
                        "SI-2",
                        "Flaw Remediation",
                        "high",
                        "Require endpoint update service availability to support timely vulnerability remediation.",
                        ["patching", "service", "hardening"],
                    ),
                    _nist(
                        "CM-6",
                        "Configuration Settings",
                        "medium",
                        "Keep update-service startup and runtime state in baseline configuration scope.",
                        ["configuration", "patching", "service"],
                    ),
                ],
            },
            {
                "type": "winget.package",
                "id": "microsoft.edge",
                "name": "Microsoft Edge",
                "package_id": "Microsoft.Edge",
                "ensure": "present",
                "allow_upgrade": True,
                "controls": [
                    _nist(
                        "RA-5",
                        "Vulnerability Monitoring and Scanning",
                        "medium",
                        "Track managed browser software presence to support routine vulnerability posture review.",
                        ["software", "vulnerability", "inventory"],
                    ),
                    _nist(
                        "SI-7",
                        "Software, Firmware, and Information Integrity",
                        "medium",
                        "Use managed package channels to support software integrity and update observability.",
                        ["software", "integrity", "patching"],
                    ),
                ],
            },
        ],
    },
    {
        "name": "Baseline Pack - ISO 27001 (Starter)",
        "description": "Starter baseline mapped to ISO/IEC 27001:2022 Annex A controls.",
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.defender.preference",
                "id": "iso-defender-realtime",
                "setting_name": "DisableRealtimeMonitoring",
                "value": False,
                "ensure": "present",
                "controls": _controls(
                    ("ISO-27001", "A.8.7", "Protection against malware", "high"),
                    ("ISO-27001", "A.8.16", "Monitoring activities", "medium"),
                ),
            },
            {
                "type": "windows.firewall.profile",
                "id": "iso-firewall-private",
                "profile": "private",
                "enabled": True,
                "default_inbound_action": "block",
                "default_outbound_action": "allow",
                "controls": _controls(
                    ("ISO-27001", "A.8.20", "Network security", "high"),
                    ("ISO-27001", "A.8.9", "Configuration management", "high"),
                ),
            },
            {
                "type": "winget.package",
                "id": "microsoft.teams",
                "name": "Microsoft Teams",
                "package_id": "Microsoft.Teams",
                "ensure": "present",
                "allow_upgrade": True,
                "controls": _controls(
                    ("ISO-27001", "A.8.8", "Management of technical vulnerabilities", "high"),
                    ("ISO-27001", "A.8.19", "Software installation controls", "medium"),
                ),
            },
        ],
    },
    {
        "name": "Baseline Pack - PCI DSS 4.0 (Starter)",
        "description": "Starter baseline mapped to PCI DSS v4.0 hardening and audit logging controls.",
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.audit_policy",
                "id": "pci-audit-logon",
                "subcategory": "Logon",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": _controls(
                    ("PCI-DSS-4.0", "10.2", "Audit logs are implemented", "high"),
                    ("PCI-DSS-4.0", "10.3", "Audit logs capture sufficient detail", "high"),
                ),
            },
            {
                "type": "windows.service",
                "id": "pci-service-wuauserv",
                "service_name": "wuauserv",
                "startup_type": "auto",
                "state": "running",
                "ensure": "present",
                "controls": _controls(
                    (
                        "PCI-DSS-4.0",
                        "6.3.3",
                        "Security vulnerabilities are identified and addressed",
                        "high",
                    ),
                    (
                        "PCI-DSS-4.0",
                        "6.4.2",
                        "Critical patches are installed in a timely manner",
                        "high",
                    ),
                ),
            },
            {
                "type": "windows.firewall.profile",
                "id": "pci-firewall-domain",
                "profile": "domain",
                "enabled": True,
                "default_inbound_action": "block",
                "default_outbound_action": "allow",
                "controls": _controls(
                    ("PCI-DSS-4.0", "1.2", "Inbound and outbound traffic is restricted", "high"),
                    ("PCI-DSS-4.0", "2.2", "System components are configured securely", "high"),
                ),
            },
        ],
    },
    {
        "name": "Baseline Pack - SOC 2 TSC (Starter)",
        "description": "Starter baseline mapped to SOC 2 Trust Services Criteria with operational evidence.",
        "schema_version": "1",
        "resources": [
            {
                "type": "windows.service",
                "id": "soc2-service-wuauserv",
                "service_name": "wuauserv",
                "startup_type": "auto",
                "state": "running",
                "ensure": "present",
                "controls": _controls(
                    ("SOC2-TSC", "A1.2", "Availability commitments are monitored", "high"),
                    ("SOC2-TSC", "CC7.2", "System components are monitored for anomalies", "high"),
                ),
            },
            {
                "type": "windows.defender.preference",
                "id": "soc2-defender-realtime",
                "setting_name": "DisableRealtimeMonitoring",
                "value": False,
                "ensure": "present",
                "controls": _controls(
                    ("SOC2-TSC", "CC6.1", "Logical access controls are implemented", "high"),
                    ("SOC2-TSC", "CC7.1", "System operations are monitored", "medium"),
                ),
            },
            {
                "type": "windows.audit_policy",
                "id": "soc2-audit-logon",
                "subcategory": "Logon",
                "setting": "success_and_failure",
                "ensure": "present",
                "controls": _controls(
                    ("SOC2-TSC", "CC5.2", "Control monitoring and reassessment", "medium"),
                    ("SOC2-TSC", "CC7.3", "Events are evaluated and acted on", "high"),
                ),
            },
        ],
    },
]


def _build_document(pack: dict[str, Any]) -> dict[str, Any]:
    raw_resources = list(pack["resources"])
    frameworks = sorted(
        {
            str(control.get("framework")).strip()
            for resource in raw_resources
            for control in resource.get("controls", [])
            if isinstance(control, dict) and str(control.get("framework") or "").strip()
        }
    )
    return {
        "schema_version": "1",
        "baseline_pack": {"frameworks": frameworks},
        "resources": raw_resources,
    }


def upsert_pack(
    *,
    api_base: str,
    admin_key: str,
    tenant_id: str,
    pack: dict[str, Any],
    dry_run: bool,
) -> dict[str, Any]:
    payload = {
        "name": pack["name"],
        "description": pack["description"],
        "schema_version": pack.get("schema_version", "1"),
        "is_active": True,
        "document": _build_document(pack),
    }
    if dry_run:
        return {"name": pack["name"], "status": "dry-run", "payload": payload}

    import requests

    url = f"{api_base.rstrip('/')}/api/v1/admin/policies"
    headers = {
        "X-Admin-Key": admin_key,
        "X-Tenant-ID": tenant_id,
        "Content-Type": "application/json",
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    if resp.status_code >= 400:
        raise RuntimeError(
            f"upsert failed for {pack['name']} ({resp.status_code}): {resp.text[:500]}"
        )
    body = resp.json()
    return {
        "name": pack["name"],
        "status": "upserted",
        "policy_id": body.get("policy_id"),
        "is_active": body.get("is_active"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate starter Baseliner Compliance Baseline Packs as policies."
    )
    parser.add_argument(
        "--api-base", default=os.getenv("BASELINER_API_BASE", "https://baseliner.online")
    )
    parser.add_argument("--tenant-id", default=os.getenv("BASELINER_TENANT_ID", ""))
    parser.add_argument("--admin-key", default=os.getenv("BASELINER_ADMIN_KEY", ""))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not args.tenant_id:
        raise SystemExit("--tenant-id is required")
    if not args.admin_key:
        raise SystemExit("--admin-key is required")

    results: list[dict[str, Any]] = []
    for pack in PACKS:
        results.append(
            upsert_pack(
                api_base=args.api_base,
                admin_key=args.admin_key,
                tenant_id=args.tenant_id,
                pack=pack,
                dry_run=args.dry_run,
            )
        )

    print(json.dumps({"count": len(results), "results": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# Software Validation Catalog (Phase 1)

This document defines the initial GLOBAL software validation list for MSP/SMB/midsize business environments.

Canonical source:

- `tools/software-validator/catalogs/phase1-smb-msp-v1.yaml`

## Naming contract

- Use real customer-facing software names in `displayName` and control-plane library `name`.
- Placeholder names are only allowed for local experiments and seed testing.
- Placeholder names must not be used for production validation decisions.

## Validation scope

- Package source: WinGet
- Validation profile: `winget-install-v1`
- Initial list size: 40 titles

## Categories covered

- Browsers
- Productivity/documents
- Remote support
- Communications
- Runtimes/developer tools
- Security and networking
- Backup/sync utilities

## Priority policy

- `P0`: highest operational value and broad business footprint.
- `P1`: strong value, onboarded after P0.

## Initial titles

1. Google Chrome
2. Mozilla Firefox
3. Brave Browser
4. Adobe Acrobat Reader
5. 7-Zip
6. Notepad++
7. Visual Studio Code
8. Git
9. Python 3.12
10. Node.js LTS
11. .NET Runtime 8
12. .NET Desktop Runtime 8
13. Eclipse Temurin JRE 17
14. PowerShell 7
15. Zoom Workplace
16. Slack
17. Webex
18. Microsoft Teams
19. TeamViewer
20. AnyDesk
21. RustDesk
22. PuTTY
23. WinSCP
24. OpenVPN Connect
25. WireGuard
26. Tailscale
27. Cloudflare WARP
28. VLC media player
29. SumatraPDF
30. Bitwarden
31. 1Password
32. Dropbox
33. Microsoft OneDrive
34. Google Drive
35. Docker Desktop
36. Postman
37. DBeaver Community
38. Wireshark
39. Nmap
40. Sysinternals Suite

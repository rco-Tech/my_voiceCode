# Windows

- `bridge_platform.py` is the Windows platform module for the shared bridge
  (plan Phase 0): it runs OpenCode's `opencode.exe` directly (never `.cmd`),
  opens links, files, folders and Start-menu apps by voice with Windows rules,
  and supplies the Windows wording.
- Planned: the installer and daily-use commands (Phase 1), then the desktop
  shell (Phase 2).

Scope and order: [the plan](../../WINDOWS-DESKTOP-PLAN.md). Shared code stays in
[`shared/`](../../shared/).

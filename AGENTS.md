# middleTV agent instructions

These instructions apply to every coding agent and human contributor working in
this repository, including Kilo Code, Codex, OpenCode, and local tools.

## Work safely with other agents

- Start by inspecting `git status`, the current branch, recent commits, and any
  board/peer notes supplied by the environment.
- This repository may have simultaneous work from other agents. Do **not**
  overwrite, revert, reset, stash, pull, rebase, delete, or commit files you do
  not own unless the user explicitly requests that exact operation.
- If the worktree is dirty, identify which files are already modified before
  editing nearby code. Prefer small, targeted changes in files relevant to the
  current task.
- Do not assume an unfamiliar in-progress implementation is broken. Read it and
  its tests/docs first. If your change conflicts with another agent's work,
  stop and investigate the boundary instead of creating a competing version.
- Never commit `.venv/`, `__pycache__/`, `.DS_Store`, build output, or local
  caches. Check `.gitignore` before staging.
- Before any commit, inspect `git status`, `git diff`, and recent `git log`.
  Stage only intended files. Never commit API keys, OAuth tokens, passwords,
  PINs, or private server credentials. Pay special attention to `config/*.json`
  and any Spotify/token files.

## Project shape

middleTV is a fullscreen TV-oriented launcher/OS written in Python with
PySide6.

Key entry points and shared systems:

- `main.py` creates the Qt app, initializes SQLite, installs window-scoped
  controllers (navigation, virtual keyboard, UI scale, screensaver, gamepad,
  focus memory, developer-mode handling), then shows `StartupScreen`, an
  optional profile selector, and finally `core.launcher.Launcher`.
- `config/apps.json` is the app catalog. `core/app_manager.py` validates and
  launches modules from that catalog; do not hardcode a second catalog.
- `apps/<app>/app.py` is usually the coordinator (state, APIs, playback,
  persistence). Presentation for larger apps increasingly lives in
  `apps/<app>/ui.py`. Shared TV widgets live in `core/tv_ui.py`.
- `core/config.py` loads/saves JSON configuration and mirrors documents to
  SQLite through `core/database.py`. Preserve this compatibility unless a task
  explicitly changes persistence.
- `core/profile_manager.py` owns profiles, active-profile memory, PIN hashes,
  and per-profile settings/services.
- `apps/base_app.py` provides the shared fullscreen root behavior:
  `is_middletv_root`, theme application, Back handling, and gamepad hooks.
- The historical leading-space module name `" middletv_oobe_app"` is imported
  intentionally by `main.py`/Settings. Do not rename it casually.

Run the app from the repository root with the project environment, for example:

```sh
.venv/bin/python main.py
```

## UI architecture rules

- The three supported themes are **Modern**, **Aero**, and **Terminal**.
  Theme color/font/radius tokens belong in `core/theme.py`; `core/tv_ui.py`
  should consume those tokens rather than becoming a second, hardcoded design
  system. New UI should reuse shared TV components and focus/navigation hooks
  instead of inventing per-app styling.
- All themes must support the same functionality, apply across the whole app,
  persist across restarts, and preserve user settings when switching. Avoid
  duplicated theme-specific app implementations.
- Modern is the default reference style: fullscreen, translucent panels,
  large TV-readable controls, visible focus, and consistent navigation.
- Aero has no final reference image in the repo yet. Keep it coherent and
  configurable through theme tokens.
- Dialogs, notifications, loading/startup screens, media players, popups, and
  settings must follow the same system instead of desktop-default styling.
- Prefer keyboard, remote Back/Escape, and gamepad-friendly focus behavior.
  Apps with internal stacks should implement `handle_back()` /
  `handle_gamepad_action()` rather than adding inconsistent Escape handlers.

### Terminal exception

The Terminal app must always keep its own terminal/reference identity,
regardless of whether Modern, Aero, or Terminal is selected globally. Do not
let the global theme engine override its dedicated styling. The general
Terminal *theme* still styles the rest of the OS; the Terminal *app* is the
exception.

## Settings boundaries

Main Settings is for system-wide configuration only: Appearance, Themes,
Wallpapers, Display, Audio, Network, Bluetooth, Profiles, Notifications, and
System information/maintenance.

Do not put app-specific settings back into a main Settings “Applications” or
“Integrations” duplication layer. Each app owns its settings interface:

- Spotify settings/sign-in/devices belong in the Spotify app.
- Jellyfin/Plex/media-server settings belong in the media/Jellyfin app flow.
- YouTube API settings belong in the YouTube app.
- Files/network-share settings belong in Files.
- Store/package behavior belongs in the Store/system-tools flow.

If a credential or option is needed by a service, store it once in the owning
app/profile/config path and have other surfaces link to that owner instead of
duplicating writable controls.

## Spotify rules

- `apps/spotify/app.py` coordinates OAuth/PKCE, Web API calls, Connect devices,
  and playback state. `apps/spotify/ui.py` renders Home/Search/Library/
  Settings/Now Playing. Preserve that boundary where practical.
- Do not break working authentication or token refresh/storage while doing UI
  work. Tokens are sensitive: do not log or commit them.
- Spotify playback depends on Spotify-supported devices/SDK capabilities.
  Communicate limitations plainly; do not fake playback when no device or
  supported playback path is available.
- Now Playing should show artwork, track, artist/album metadata, playback
  progress, device/state, and transport controls using real API data only.

## UI Configurator and `you eye.json`

- The standalone UI customization document is `config/you eye.json`.
- `core/ui_customization.py` owns validation, loading, saving, and fallback
  behavior. The JSON schema is documented in
  `docs/ui-customization-v1.schema.json` and `docs/UI_CONFIGURATION.md`.
- Treat JSON strictly as data. Never use `eval`, dynamic imports, shell
  commands, or arbitrary Python execution from configuration files.
- Validate before applying. Missing/invalid documents must fall back to safe
  persisted settings/defaults without preventing startup.
- Preserve user settings that are not overridden. Schema changes need a new
  version and a migration path in `core/ui_customization.py`.
- The UI Configurator app edits configuration; the middleTV UI engine reads
  it. The configurator must not modify source code.

## Wallpapers and assets

- Bundled wallpaper assets belong in `wallpapers/`, separate from app logic.
- Support multiple wallpapers, persistent selection, all three themes, and
  graceful fallback when a selected file is missing or unreadable.
- Reference/mockup images under `reference images (for kilo code)/` are design
  references; do not assume every reference image is a shipping wallpaper.

## Integrations and external services

- Do not hardcode API keys or credentials. YouTube and Spotify configuration
  must come from user settings/profile/service storage.
- Avoid unnecessary repeated API calls that consume quota.
- Handle unavailable videos, expired tokens, missing devices, offline states,
  and unsupported platforms with clear in-app messages.
- Package/system operations may require privileges. Detect the OS/package
  manager, show theuser what will run, and require explicit confirmation. Do
  not silently run privileged or destructive commands.

## Testing and verification

Do not claim a feature works unless it was tested. At minimum, run the relevant
targeted tests and, for broad UI work, the full suite:

```sh
.venv/bin/python -m unittest discover -s tests -v
```

Useful targeted areas include:

- UI customization/config: `tests/test_ui_customization_document.py`,
  `tests/test_integrations.py`, `tests/test_ui_services.py`
- Spotify: `tests/test_spotify_connect.py`,
  `tests/test_spotify_tv_ui.py`, `tests/test_spotify_web_ui.py`,
  `tests/test_spotify_search_http.py`
- Terminal/regressions: `tests/test_regressions.py`, `tests/test_ansi.py`
- TV app UIs: `tests/test_*_tv_ui.py`
- Profiles/database: `tests/test_profiles_feature.py`,
  `tests/test_database.py`

For UI changes, manually verify where possible: all three themes, home screen,
Settings, dialogs, notifications, loading screens, media players, wallpaper
selection/fallback, invalid/missing `you eye.json`, Terminal appearance under
every global theme, and keyboard/remote/gamepad navigation.

Update docs when behavior, schema, settings ownership, or architecture changes.
See `docs/ARCHITECTURE.md`, `docs/UI_CONFIGURATION.md`, `docs/APIS.md`, and
`reference/bugs.md` for current project notes and known issues.

## Packaging

- `MiddleTV.spec` is the PyInstaller spec. On macOS it builds `MiddleTV.app`;
  a Windows `MiddleTV.exe` must be built on Windows or in Windows CI because
  PyInstaller does not cross-compile from macOS.
- Do not describe a macOS binary as an `.exe`, and do not claim a universal
  binary unless the Python/Qt dependencies themselves are universal builds.
- Code signing/notarization is separate from packaging.

## Git completion rules

- Commit or push only when the user explicitly asks.
- Inspect status, diff, and recent history before committing.
- Stage intended paths explicitly when the tree is shared/dirty. Avoid
  `git add .` in a multi-agent worktree unless you have verified every staged
  file.
- Summarize exactly what was verified and what remains unverified.

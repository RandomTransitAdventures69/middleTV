# middleTVApp architecture (v1 foundations)

middleTVApp remains the existing Python/PySide6 application. The repository's
`main.py` owns Qt startup; `apps/` contains independently implemented screens;
`core/` contains shared services and persistence. App modules are selected by
the application catalog rather than by their display names.

## Application registry

`config/apps.json` is the built-in catalog and keeps its existing format. Each
entry must provide a unique `id` (older entries derive it from `module`), a
display `name`, and an importable `module`. `core/app_manager.py` validates
catalog identities and synchronizes built-in entries with SQLite. Duplicate
IDs or modules and attempts to launch unregistered modules raise a visible
registry error rather than silently presenting an empty catalog.

USB package manifests and automatic package execution are not implemented by
this foundation. Registration is an API for a later installer; it does not
watch removable drives or execute applications.

## SQLite database

The database is created at `$XDG_DATA_HOME/middletv/middletv.sqlite3` (or
`~/.local/share/middletv/middletv.sqlite3` when `XDG_DATA_HOME` is unset).
`MIDDLETV_DATA_DIR` can point at a shared data directory when another
middleTV component needs the same database. `core/database.py` owns
connections, transactions, JSON value encoding, and versioned schema
migrations. SQLite is part of Python's standard library; no additional
database package is required.

Migration 1 creates:

- users and profiles, including profile-local preferences and PIN hash fields
- scoped settings and the application registry
- media-server configuration with credential references (not stored secrets)
- per-profile wallpapers
- watch history and watchlists
- update history and device configuration

Repositories expose persistence operations for those records. Global configuration, settings, profiles, and media-server configuration are
persisted in SQLite and mirrored to their existing JSON files so the separate
customizer and older tooling remain compatible; external JSON edits are
detected and imported. PIN hashes are populated and verified by the profile
picker (`core/profile_selector.py`) and profile manager. Media-server credential
references remain metadata only; MiddleTV does not authenticate to those
servers itself.

## Startup and profiles

`main.py` creates the Qt application, shared controllers and window-scoped event
filters, then runs `core/startup.py`. The boot animation always hands off to the
actual TV OS home screen (`Launcher`) using sensible defaults and the remembered
active profile. The setup wizard (` middletv_oobe_app.py`) is no longer a
boot gate; Settings → System → **Setup Wizard** opens it on demand. The wizard
has a TV-friendly header, step progress and inline validation banner, and its
completion marker is owned by `core/oobe.py`; `MiddleTV.spec` still bundles it.

The TV-native picker (`core/profile_selector.py`) is preserved as an opt-in
startup screen: Settings → Profiles → **Profile Picker At Startup** stores
`show_profile_selector_on_startup`, which defaults to `False`. It is never
registered in `config/apps.json` and never appears as a home-screen tile. The
launcher's profile button, controller **Y**, and Settings → Profiles →
**Switch Profile** reopen the same picker without restarting. Settings →
Profiles → **Manage Profiles** opens `apps/profiles/app.py` for creation,
editing, PINs, per-profile service credentials, isolated settings and resets.

`core/profile_manager.py` owns profile validation, the mandatory Default and
Guest profiles, last-profile memory, salted PBKDF2 PIN hashes, and per-profile
service/settings access. The active profile's service credentials are applied
by `core.profile_manager.profile_config()` on top of global configuration.

## Application onboarding

`core/app_tutorials.py` contains one distinct, feature-accurate introduction for
every application in `config/apps.json`; it does not invent features and keeps
API/implementation detail out of ordinary app screens. `core/tutorial.py`
provides the shared full-screen `TutorialDialog`: a themed hero panel, progress
bar, short copy, large Skip/Previous/Next controls and D-pad/arrow, A/Enter and
B/Back/Escape handling. `AppManager.launch()` runs the unseen tutorial before
showing the real app window. Completing or skipping records the app in
`config/tutorials.json` through the config-dir-aware helpers, so first-open
introductions do not repeat and the live developer runtime sees only its copied
state.

Settings → Applications → **App Tutorials** replays any individual guide or all
guides; Settings → Developer → **Tutorial Records** shows saved status.
Spotify, YouTube and other integration/API details remain available in
Settings → Integrations and Settings → Developer, never as setup prose in the
normal app UI.

## Live Developer Mode

`core/dev_mode.py` launches a hidden, full-screen **live OS** test instance. It
is the same `main.py` entry point and the same `Launcher`, themes, navigation,
event filters, settings and apps; it is not a screenshot, mockup or second UI.
The parent starts a child with `--dev-runtime`, `MIDDLETV_DATA_DIR` and
`MIDDLETV_CONFIG_DIR` pointing at a temporary tree copied from the installed
config, profiles and SQLite state. The copied OOBE marker is forced complete so
setup can never intercept the child. The child runs the same `StartupScreen`
boot animation as the installed OS followed by the real `Launcher`; it does not
open a developer console or mockup. Changes made in the child stay in that tree
and are removed when the child exits; production data is never written.
`core/config.py` honours the explicit config-dir override, while
`core/database.py`, `core/oobe.py` and `core/profile_manager.py` honour the data
directory, giving every persistence layer the same isolated view.

Activation is deliberately hidden, immediate and always identical. Plain
keyboard **Shift**, controller **A** on the hidden home-screen activation point
(`developerActivationPoint`), or remote numeric code **1234** boots the live OS
from the boot, picker, setup or home screens. Shift never opens a developer
console or settings page. In the child runtime, `Ctrl+Shift+D` or
`Ctrl+Shift+Esc` exits and reveals the parent again; the reserved Xbox chord
**LB + RB + B** does the same from the controller. The child uses
`Qt.FramelessWindowHint`, full-screen geometry and a hidden cursor, so no title
bars, taskbars or desktop chrome are visible during testing.

Xbox input is handled by `core/gamepad.py` and `core/gamepad_navigation.py`.
D-pad/left stick send focus navigation, A selects, B goes back, X/Y dispatch
contextual actions through `handle_gamepad_action()`, LB/RB switch sections and
LT/RT scroll. Buttons are edge-triggered to prevent double activation, state is
cleared on disconnect/reconnect, and the Xbox Guide button is never intercepted.
`core/focus_memory.py` restores the last focused control per screen, and
`core/event_filters.py` keeps all filters window-scoped for macOS/WebEngine
safety. As in the installed runtime, mouse, keyboard and TV remote input remain
supported.

## Run and test

From the repository root, install the dependencies in `requirements.txt` if
needed, then run:

```sh
python3 main.py
```

Run the test suite with:

```sh
python3 -m unittest discover -s tests -v
```

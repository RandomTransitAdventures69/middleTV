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

`core/app_tutorials.py` contains distinct, feature-accurate introductions for
interactive apps; utility and meta screens such as About and Settings have no
tutorial and go straight to the app. The guides do not invent features and keep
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

## Native Jellyfin TV app

`apps/jellyfin/app.py` is the coordinator for a TV-first Jellyfin client. It
merges Jellyfin servers from Settings → Media Servers with the existing
`config/jellyfin.json` list, signs in through `POST /Users/AuthenticateByName`,
and keeps the access token in the OS keyring (or an owner-only JSON fallback)
rather than in the UI or logs. `apps/jellyfin/ui.py` renders Home, Libraries,
Search, item detail, playback, Settings, server picker, login and status screens
from the shared `core/tv_ui.py` kit; `apps/jellyfin/api.py` maps Jellyfin
payloads into `MediaItem` objects and builds authenticated stream URLs.

The app calls the Jellyfin REST API directly for Continue Watching, Recently
Added, libraries, search, item/season/episode/track details, similar items and
`PlaybackInfo`. Playback runs in the native `PlayerPage`, reports
`Sessions/Playing` progress back to Jellyfin, and mirrors progress into the
local database for the launcher. Every section uses real server data: failures
and empty libraries produce explicit messages instead of placeholder content.
The Jellyfin web client is never embedded in this app; the separate Media tile
still opens a server's web UI. Tokens are private and never exposed to web
content.

## Spotify TV interface

`apps/spotify/app.py` stays the single coordinator for OAuth, Web API requests
and Spotify Connect commands. Presentation lives in `apps/spotify/ui.py`: a
persistent sidebar (Home, Search, Your Library, Settings), a featured hero,
horizontal content shelves, large album/playlist detail pages and a dedicated
Now Playing screen. Focus glow, animated transitions and remembered card
positions are handled in that UI layer.

The Spotify UI never generates playlists, tracks, albums, artists, artwork or
descriptions. Before a successful API response, shelves show explicit empty or
loading states. If a Spotify endpoint is unavailable, the coordinator may
request another real Spotify collection and rename the shelf to match it (for
example, "Saved Albums" instead of "Popular Albums"). If both the original
request and its fallback fail, the shelf shows an error and no substitute
content. The sidebar reports the data source ("Not connected · no Spotify data",
"Connected · loading Spotify data" or "Connected · Spotify API data") so users
can distinguish real data from an unavailable state.

Spotify API payloads are mapped into a metadata-rich `core.tv_ui.MediaItem`:
track name, artist, album, duration, track number, explicit flag, popularity,
playlist owner/count/description, release date and external URL. Artwork URLs,
track listings and playback information come from the same API responses. The
detail and Now Playing screens render those fields directly and use "Unknown"
or an empty state when Spotify does not supply a value.

### Embedded Spotify TV web view

Settings → Spotify → **TV Web View** opens an optional, horizontally oriented
web experience hosted by `apps/spotify/webview.py`. The page assets live in
`apps/spotify/web/` (`index.html`, `styles.css`, `app.js`). Python remains the
source of truth: a narrow `QWebChannel` bridge (`middleSpotify`) serializes the
same real snapshots used by the native shelves and forwards search, detail,
device, transport and volume intent back to the coordinator. The page cannot
read the refresh token; only the short-lived access token is exposed, and only
when the optional web player asks for it.

The bundled page implements its own light-DOM focus model so arrows, D-pad,
Enter, Escape, Backspace and gamepad fallbacks work without a mouse. The
sidebar mirrors Home, Search, Your Library and Settings, and detail/Now Playing
open as full-screen layers. Focus returns to the prior card or row when a layer
closes. Top-level navigation is restricted to local `file`, `qrc`, `about` and
`data` URLs; remote access is allowed only for artwork and the optional
Spotify Web Playback SDK script. Native Spotify screens remain the default and
the fallback.

Playback on the TV itself is capability-checked and experimental. Spotify's Web
Playback SDK needs a Premium account and browser protected-media (EME/Widevine)
support, which QtWebEngine may not provide. The web view loads the SDK only
after an explicit **Enable TV Audio** action, reports `initialization_error`,
`account_error` and related failures plainly, and keeps Spotify Connect as the
primary playback path. All metadata, artwork, track lists and playback state
still come from Spotify; no web-only placeholders are generated.

## Shared TV UI kit and YouTube TV interface

`core/tv_ui.py` contains the reusable presentation pieces: local artwork
placeholders and async decorating, focus-animated cards, horizontal shelves with
spatial navigation and remembered positions, and a persistent navigation rail.
Apps supply data and connect high-level signals; the widgets never call an API
or start playback.

`apps/youtube/app.py` follows the same split. `apps/youtube/ui.py` renders a
sidebar (Home, Search, Watch Later, Settings), a featured video, wide preview
shelves, a search shelf and a video details page. `apps/youtube/mock_data.py`
fills the shelves before sign-in; the Data API path is still the only source of
live results. The embedded `QWebEngineView` keeps its privacy-enhanced
`youtube-nocookie.com` URL, WebGL safeguards and renderer-failure handling, and
Backspace/B/Escape stops playback before returning to the previous screen.

## Weather TV interface

`apps/weather/app.py` keeps geocoding, Open-Meteo requests and per-profile
location storage. `apps/weather/ui.py` renders the result as a full-screen
conditions panel plus a horizontal shelf of large, focusable forecast cards.
Arrow keys and the D-pad move across the cards, Up returns to Refresh, Enter
shows the selected day's API values, and failed requests show an explicit empty
state instead of stale or invented forecast rows.

## TV-first application coverage

The TV treatment now extends across the built-in catalog. Files, Flight Tracker,
Weather, Tailscale, Clock, Application Store, YouTube and Spotify keep their
API/CLI/state coordinators in `apps/<name>/app.py` and their presentation in
`apps/<name>/ui.py`. Those UI modules use large focusable cards, persistent
navigation rails, detail panels and explicit empty/error states instead of
desktop tables, list widgets and dense action grids. D-pad/arrow keys and A/Enter
select; B/Escape/remote Back navigate; unhandled gamepad actions return `None`
so `core/gamepad_navigation.py` can apply its shared fallback.

Settings uses the same navigation rail with 84px setting rows and Left/Right/Up/
Down movement between the rail and the current page. The Application Store adds
an in-app confirmation panel so package operations never depend on a desktop
`QMessageBox`. About and UI Configuration are single-purpose screens, so they
use oversized type and 64px buttons without an extra page hierarchy. Media and
Terminal intentionally keep the server's own web interface and the shell's
text/keyboard surface; wrapping those in cards would obscure their content or
break their native navigation.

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

The Terminal's command output is parsed by `core/ansi.py`, which renders ANSI
16-color, 256-color and 24-bit truecolor SGR sequences as Qt text formats. Its
`QProcess` environment requests `xterm-256color`/truecolor and forces color;
fastfetch is also invoked with `--pipe false` because it otherwise disables
colour when its output is a pipe. This keeps neofetch and fastfetch art coloured
inside the TV app.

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

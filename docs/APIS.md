# MiddleTV APIs, services and credentials

This guide explains every external integration MiddleTV currently uses, what
it is used for, whether it costs anything, where credentials come from, how to
configure it, how to test it, and what to do when it fails. It also separates
things that are often confused: official hosted APIs, third-party APIs,
anonymous public endpoints, services you host yourself, and local CLI tools.

Nothing in this document is required for MiddleTV to start. When a credential
or service is missing, the affected app shows a configuration prompt instead
of crashing the launcher.

## Contents

1. [How to read the classifications](#how-to-read-the-classifications)
2. [First-time setup guide](#first-time-setup-guide)
3. [What works with no credentials](#what-works-with-no-credentials)
4. [Where settings are stored](#where-settings-are-stored)
5. [YouTube Data API v3](#youtube-data-api-v3)
6. [Spotify Web API](#spotify-web-api)
7. [Jellyfin (self-hosted)](#jellyfin-self-hosted)
8. [Plex (self-hosted)](#plex-self-hosted)
9. [Weather: Open-Meteo](#weather-open-meteo)
10. [Flight Tracker: ADS-B.lol](#flight-tracker-ads-blol)
11. [Tailscale (local CLI)](#tailscale-local-cli)
12. [Host package managers and system updates](#host-package-managers-and-system-updates)
13. [Local-only features](#local-only-features)
14. [Services that are not used / not implemented](#services-that-are-not-used--not-implemented)
15. [Shared HTTP helper](#shared-http-helper)
16. [Per-profile service overrides](#per-profile-service-overrides)
17. [Troubleshooting index](#troubleshooting-index)

---

## How to read the classifications

| Label | Meaning |
|---|---|
| **Official hosted API** | A first-party API operated by the company that owns the service (YouTube, Spotify). |
| **Third-party API** | An API operated by an independent provider that MiddleTV calls directly (ADS-B.lol). |
| **Public endpoint** | An anonymous HTTP endpoint that needs no account or key (Open-Meteo as used here). |
| **Locally hosted service** | Software you run yourself on your network (Jellyfin, Plex). |
| **Local CLI / OS tool** | A program installed on the host; no network API is called by MiddleTV (Tailscale, package managers, mount commands). |

"Optional" below means the launcher and all other apps keep working without it.

---

## First-time setup guide

1. **Start MiddleTV.** On first launch the database is created, followed by a
   short startup screen and then the **profile picker**. Choose a profile (or
   create one with **Add Profile**). The picker is part of startup, not an app.
2. **Open Settings → Integrations** for YouTube, Spotify and Tailscale.
3. **Open Settings → Media Servers** if you run Jellyfin or Plex.
4. **Open Settings → Profiles → Manage Profiles** for per-profile avatars,
   PINs, service credentials, weather city, and resets. Use **Switch Profile**
   any time without restarting.
5. Open the individual app and use its own test/refresh action. Every app
   reports configuration errors in its status area rather than failing silently.
6. Keep `config/config.json`, `config/media_servers.json`,
   `config/profiles.json` and any token file private. They can contain API keys
   and credential references.

You can stop after step 1. The clock, files, terminal, settings, local media
browser, and the profile system all work with no network credentials.

---

## What works with no credentials

| Feature | Requirement |
|---|---|
| Startup profile picker, profile switching, PINs, guest profile | None (local database) |
| Settings, themes, wallpaper, UI scale, screensaver | None |
| Files, Terminal, About, Clock | None |
| Local media browsing (`core/media.py`) | Local files only |
| Random facts (`core/fact_manager.py`) | Bundled `facts.json`, no network |
| Weather | Open-Meteo public endpoints, no key |
| Flight Tracker | ADS-B.lol public endpoint, no key |
| Tailscale status/connect/disconnect | Locally installed, already-authenticated Tailscale CLI |
| Jellyfin/Plex embedding | A reachable server on your network; no key handled by MiddleTV |
| YouTube search | YouTube Data API key in Settings → Integrations |
| Spotify playlists/search | Spotify Client ID + one interactive sign-in |

---

## Where settings are stored

| Location in the UI | What it controls | Persisted in |
|---|---|---|
| **Settings → Integrations** | YouTube API key, Spotify Client ID, Tailscale entry point | `config/config.json` + SQLite |
| **Settings → Media Servers** | Jellyfin/Plex URL, type, credential reference, primary server | `config/media_servers.json` + SQLite |
| **Settings → Profiles → Manage Profiles** | Names, pictures, wallpapers, PIN hashes, guest flag, per-profile services and settings | `config/profiles.json` + SQLite |
| **Startup profile picker** | Last-used profile, "Remember last profile" | Profile document + `settings.json` |
| **Weather app** | City | SQLite setting scoped to the active profile |
| **Flight Tracker app** | Observer latitude/longitude | `config/location.json` |

Configuration values such as `youtube_api_key`, `spotify_client_id` and
per-profile service credentials are sensitive. Treat the JSON files as secrets
and do not commit real keys.

Example global configuration (excerpt):

```json
{
  "ui_theme": "modern",
  "accent_color": "#3fa9ff",
  "youtube_api_key": "YOUR_YOUTUBE_KEY",
  "spotify_client_id": "YOUR_SPOTIFY_CLIENT_ID",
  "primary_media_server": "living-room-jellyfin"
}
```

---

## YouTube Data API v3

| Item | Detail |
|---|---|
| Classification | **Official hosted API** (Google) |
| Used for | Searching videos and showing video metadata in the YouTube app (`apps/youtube/app.py`) |
| Required? | Optional. Only the YouTube app needs it. |
| Cost | Google offers a free quota tier; higher usage may require billing. Check Google's current pricing before deploying for many users. |
| Obtain access | Google Cloud Console → create a project → enable **YouTube Data API v3** → create an API key |
| Authentication | API key (no OAuth user consent in this build) |
| Credentials needed | `youtube_api_key` |
| Permissions/scopes | No OAuth scopes. Restrict the key to the YouTube Data API and to your IP addresses in Google Cloud. |
| Configure at | Settings → Integrations → **YouTube API Key**, or per profile in Settings → Profiles → Manage Profiles |

**Endpoints actually used**

- `GET https://www.googleapis.com/youtube/v3/search`
  - `part=snippet`, `type=video`, `maxResults=12`, `q=<query>`, `safeSearch=moderate`
  - Used for the search results list.

The API key is attached as the `key` query parameter by `core/api.py`.

**How to test**

1. Save the key in Settings.
2. Open the YouTube app; the status label should read "API configured".
3. Search for a known video; results with thumbnails should appear.
4. Select a result to load the privacy-enhanced `youtube-nocookie.com` embed.

**Common errors**

| Message / symptom | Cause | Fix |
|---|---|---|
| `Configure the youtube credential in MiddleTV Settings.` | Key missing in the effective configuration | Add the key globally or in the active profile's service connections |
| HTTP 403 / `requestsBadRequest` / quota errors | Key restricted incorrectly, API disabled, or quota exhausted | Enable the API, check key restrictions and quota in Google Cloud |
| `API key not configured (Settings > Integrations)` | Blank key at app start | Re-enter the key and reopen the app |
| Search results stale or replaced slowly | Multiple searches in flight | Already handled: older responses are tagged and ignored |

---

## Spotify Web API

| Item | Detail |
|---|---|
| Classification | **Official hosted API** (Spotify) |
| Used for | Saved tracks, playlists and search in the Spotify app (`apps/spotify/app.py`) |
| Required? | Optional |
| Cost | A regular Spotify account is enough for metadata reads. On-demand playback through Spotify Connect normally requires Spotify Premium. MiddleTV does not embed a playback SDK or decode audio. |
| Obtain access | [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) → create an app → copy the Client ID |
| Authentication | OAuth 2.0 Authorization Code with PKCE. No client secret is used or stored. |
| Credentials needed | `spotify_client_id`, plus tokens obtained by the in-app **Sign In** button |
| Redirect URI | `http://127.0.0.1:8765/callback` (must be added in the Spotify app settings) |
| Scopes requested | `user-read-private user-read-email playlist-read-private playlist-read-collaborative user-library-read user-read-playback-state user-modify-playback-state` |
| Configure at | Settings → Integrations → **Spotify Client ID**, then **Spotify Sign In** |

**Endpoints actually used**

Metadata (Spotify Web API, read-only):

- `GET https://api.spotify.com/v1/me/playlists`
- `GET https://api.spotify.com/v1/me/tracks`
- `GET https://api.spotify.com/v1/search`

Spotify Connect playback (Web API player endpoints — MiddleTV sends commands,
the selected device produces the audio):

- `GET https://api.spotify.com/v1/me/player/devices` — list eligible devices
- `GET https://api.spotify.com/v1/me/player` — current device, track and volume
- `PUT https://api.spotify.com/v1/me/player` — transfer playback to a device
- `PUT https://api.spotify.com/v1/me/player/play` — resume, or play a track URI
  (`uris`) or playlist/album (`context_uri`)
- `POST https://api.spotify.com/v1/me/player/pause`
- `POST https://api.spotify.com/v1/me/player/next`
- `POST https://api.spotify.com/v1/me/player/previous`
- `PUT https://api.spotify.com/v1/me/player/volume?volume_percent=<0-100>`

Authentication (browser/PKCE):

- `GET https://accounts.spotify.com/authorize` (browser redirect with PKCE)
- `POST https://accounts.spotify.com/api/token` (authorization-code exchange)

**What Spotify Connect means here:** MiddleTV is a *controller*, not a Connect
receiver. It never receives or decodes an audio stream. Audio comes from a
Spotify app already running on your network — a phone, desktop, smart speaker,
or Spotify Web Player — and MiddleTV tells that device what to play. The
`user-read-playback-state` and `user-modify-playback-state` scopes cover these
calls; no additional scope is needed. Playback commands return HTTP 204, which
the shared HTTP helper treats as an empty success response.

**Token storage**

When the `keyring` package is available, tokens go to the OS credential store
(service `MiddleTV`, account `spotify_tokens`). Otherwise they are written to
`config/spotify_tokens.json` with `0600` permissions.

**How to test**

1. Set the exact redirect URI in the Spotify dashboard.
2. Save the Client ID and open the Spotify app. Status should say
   "Client ID configured; sign-in required".
3. Choose **Sign In**, authorize in the browser, and confirm the status changes
   to "Signed in (token saved)".
4. Choose **Playlists**, **Saved Tracks**, or search for a track. This verifies
   the metadata API.
5. Open Spotify on a device on the same account and make sure it is playing or
   recently active.
6. In MiddleTV choose **Refresh Devices** and select that device. The status
   line should name it.
7. Select a track, playlist or album and choose **Play Selected**, then try
   Pause, Next, Previous and volume. Audio should come from the chosen device.

**Common errors**

| Message / symptom | Cause | Fix |
|---|---|---|
| `Client ID not configured` | Blank Client ID | Add it globally or in the active profile |
| `Authorization did not complete.` | State mismatch, redirect not reached, or user declined | Check the redirect URI and retry sign-in |
| Token expires later | Refresh is **not implemented** | Sign in again when the app reports an authorization error |
| Port 8765 already in use | Another process owns the callback port | Close the conflicting process and retry |
| Empty playlists | Account has none, or a read scope was declined | Re-authorize with all requested scopes |
| `No Spotify Connect devices found` | No Spotify app active, or different account | Open Spotify on a device signed in to the same account, then Refresh Devices |
| `Playback command failed` with 403 | Missing playback scope or Free account restriction | Re-authorize after confirming the scopes above; on-demand playback generally needs Premium |
| Device listed but commands do nothing | Device is inactive or offline | Start playback on that device once, then retry |
| Volume/skip ignored by a device | That Connect device does not expose the capability | Control that device from its own app; MiddleTV only forwards Web API commands |

---

## Jellyfin (self-hosted)

| Item | Detail |
|---|---|
| Classification | **Locally hosted service** |
| Used for | Embedding your Jellyfin web UI in the Media app and the Jellyfin app; the home media tile label |
| Required? | Optional |
| Cost | Jellyfin itself is free and open source; you provide the server and network. |
| Obtain access | Install Jellyfin on your own machine; no API signup is needed. |
| Authentication | Handled by Jellyfin's own web UI. MiddleTV does **not** collect or verify a Jellyfin username/password. |
| Credentials needed | None for MiddleTV. A `credential_ref` string may be saved as a reference, but no secret is stored or used. |
| Permissions | Whatever your Jellyfin user account has; MiddleTV does not call Jellyfin's HTTP API. |
| Configure at | Settings → Media Servers → **Add or Edit Server** |

**Endpoints / URLs used**

- The saved server base URL is loaded in a WebEngine view (`apps/media_server/app.py`,
  `apps/jellyfin/app.py`). No specific Jellyfin REST endpoints are called.
- Settings → Media Servers → **Test Connection** issues a byte-range HTTP GET
  (`Range: bytes=0-0`) against the base URL with a 5-second timeout.

**Example `config/media_servers.json`**

```json
{
  "servers": {
    "living-room-jellyfin": {
      "name": "Living Room Jellyfin",
      "type": "jellyfin",
      "url": "http://192.168.1.20:8096",
      "credential_ref": ""
    }
  },
  "active_server": "living-room-jellyfin",
  "primary_server": "living-room-jellyfin"
}
```

**How to test**

1. Save the server with an `http://` or `https://` URL (a scheme is added if omitted).
2. Use **Test Connection**; the row reports reachability.
3. Open the Media tile and choose the server, or open the Jellyfin app and sign
   in through Jellyfin's own page.

**Common errors**

| Message / symptom | Cause | Fix |
|---|---|---|
| `Invalid configuration` | Malformed `media_servers.json` | Re-add the server in Settings |
| `No media server is configured.` | No active server | Add one and select it as primary |
| `Use an HTTP(S) server URL without embedded credentials.` | URL contains `user:pass@` | Remove embedded credentials |
| Test times out | Server offline, firewall, wrong port | Check the server and network; Jellyfin commonly uses port 8096 |
| Black WebEngine area | Server requires a client feature unavailable in QtWebEngine | Open the server in a desktop browser to confirm |

---

## Plex (self-hosted)

| Item | Detail |
|---|---|
| Classification | **Locally hosted service** |
| Used for | Same embedded-server flow as Jellyfin; changes the home media tile label to "Plex" |
| Required? | Optional |
| Cost | Plex offers free and paid plans; MiddleTV does not require a Plex Pass. |
| Obtain access | Install Plex Media Server and sign in to it normally. |
| Authentication | Handled by Plex's web UI; MiddleTV does not call `plex.tv` or handle a Plex token. |
| Credentials needed | None. `credential_ref` is preserved but unused. |
| Configure at | Settings → Media Servers → **Add or Edit Server**, with type `plex` |

Same URL rules, test action and troubleshooting as Jellyfin. Plex's web UI
commonly runs on port 32400. MiddleTV makes no Plex HTTP API calls, so there
are no Plex endpoints or scopes to configure here.

---

## Weather: Open-Meteo

| Item | Detail |
|---|---|
| Classification | **Public endpoint** (no account needed for this usage) |
| Used for | City lookup and current conditions plus a 7-day forecast (`apps/weather/app.py`) |
| Required? | Optional |
| Cost | Free public API for typical personal use; review Open-Meteo's terms for commercial use. |
| Obtain access | None. No key, account, or token. |
| Authentication | None |
| Credentials needed | None. Only a city name is stored. |
| Permissions | None |
| Configure at | Weather app → city field. The city is saved per profile. |

**Endpoints actually used**

- `GET https://geocoding-api.open-meteo.com/v1/search?name=<city>&count=1&language=en&format=json`
- `GET https://api.open-meteo.com/v1/forecast?...` (current conditions and daily forecast)

**Example configuration**

No config file edit is needed. The city is stored as `weather_location` in the
profile-scoped settings table; the profile picker's editor can pre-fill it.

**How to test**

1. Open Weather and enter a recognizable city, e.g. `Oslo`.
2. Choose Refresh. The location label and forecast table should populate.
3. Switch profiles and confirm each profile keeps its own city.

**Common errors**

| Message / symptom | Cause | Fix |
|---|---|---|
| `Enter a city to see current conditions and a seven-day forecast.` | No city saved | Enter a city and refresh |
| `No matching place was found for ...` | Misspelled or unsupported city | Try a larger nearby city |
| Network/certificate error | Host offline or TLS issue | Check connectivity and system time |
| Wrong city after switching profiles | Stale app instance | Reopen Weather; city is read at construction |

---

## Flight Tracker: ADS-B.lol

| Item | Detail |
|---|---|
| Classification | **Third-party API** (ADS-B.lol community service) |
| Used for | Nearby live aircraft and the map in `apps/flight_tracker/app.py` |
| Required? | Optional |
| Cost | Public and keyless; rate limits may apply. Check the provider's current terms. |
| Obtain access | None. No key or account. |
| Authentication | None |
| Credentials needed | None. Only observer latitude/longitude is stored. |
| Permissions | None |
| Configure at | Flight Tracker app → observer location (latitude/longitude) |

**Endpoint actually used**

- `GET https://api.adsb.lol/v2/lat/{latitude}/lon/{longitude}/dist/{radius_nm}`
  - Radius choices in the UI: 10, 25, 50, 100, 150, 250 nautical miles.

**Example configuration**

`config/location.json`:

```json
{ "latitude": 40.7128, "longitude": -74.0060 }
```

**How to test**

1. Set the observer location in the app.
2. Choose a radius and Refresh. The aircraft list and map markers should update.

**Common errors**

| Message / symptom | Cause | Fix |
|---|---|---|
| `Set a location before searching for nearby aircraft.` | No saved location | Set latitude/longitude first |
| `The saved location needs numeric latitude and longitude` | Corrupt `location.json` | Re-enter numeric coordinates |
| No aircraft shown | Quiet airspace or small radius | Increase the radius |
| Map tiles missing | External tile servers blocked | Check network access from the host |

---

## Tailscale (local CLI)

| Item | Detail |
|---|---|
| Classification | **Local CLI / OS tool** (not an HTTP API) |
| Used for | Reading VPN status and connecting/disconnecting (`core/tailscale.py`, `apps/tailscale/app.py`) |
| Required? | Optional |
| Cost | Tailscale has free and paid plans; MiddleTV does not purchase or manage them. |
| Obtain access | Install Tailscale on the host and sign in with your tailnet account. |
| Authentication | Performed by Tailscale itself. MiddleTV stores no Tailscale token. |
| Credentials needed | None in MiddleTV |
| Permissions | The `tailscale up` / `tailscale down` commands may require elevated privileges on the host. |
| Configure at | Settings → Integrations → **Tailscale**, or the Tailscale app |

**Commands actually used**

- `tailscale status --json` (10-second timeout)
- `tailscale up` and `tailscale down` (45-second timeout)
- Executable discovery: `PATH`, `tailscale.exe`, `/Applications/Tailscale.app/Contents/MacOS/Tailscale`, or Windows Program Files.

**How to test**

1. Install and authenticate Tailscale outside MiddleTV.
2. Open the Tailscale app; the status panel should show your tailnet and devices.
3. Use Connect/Disconnect and confirm the state changes.

**Common errors**

| Message / symptom | Cause | Fix |
|---|---|---|
| `Tailscale CLI is not installed or not on PATH` | Executable not found | Install Tailscale or add it to PATH |
| Status times out | CLI blocked or hung | Check the Tailscale daemon on the host |
| Connect fails with permission text | `tailscale up` needs admin rights | Run with the privileges Tailscale requires |
| Empty device list | Tailnet has no other devices, or status is stale | Refresh; connect other devices to the tailnet |

---

## Host package managers and system updates

| Item | Detail |
|---|---|
| Classification | **Local CLI / OS tool** |
| Used for | System update check/apply and the allow-listed Application Store (`apps/settings/system_tools.py`, `apps/store/app.py`) |
| Required? | Optional |
| Cost | Depends on the packages you install; the tools themselves are free. |
| Obtain access | Install the relevant tool on the host. |
| Authentication | None in MiddleTV; the OS may prompt for administrator authorization. |
| Configure at | Settings → System → **System Updates**, **Application Installation** |

**Commands actually used** (selected by platform via `shutil.which`):

- Update check: `brew update`, `winget upgrade --all --include-unknown`,
  `apt-get -s upgrade`, `dnf check-update`, `pacman -Qu`
- Search: `brew search`, `winget search`, `apt-cache search`, `dnf search`, `pacman -Ss`
- Install/remove: the matching package manager command, often via `pkexec` on Linux

No remote API endpoint is called by MiddleTV. Output is shown in the Process
view. Administrative prompts belong to the host OS.

---

## Local-only features

These need no credential and no network call from MiddleTV:

- **Clock / alarms / tones** — local system time and `config/alarms.json`. Four
  built-in alarm tones are synthesised as WAV files in `config/alarm_tones/` on
  first use and played with Qt Multimedia (already bundled). No account,
  download or network access is needed; Qt Multimedia is optional at runtime
  and a missing backend is reported rather than crashing the app.
- **Files app** — local filesystem browsing; mount/unmount actions use platform commands.
- **Terminal** — launches a local shell process.
- **Local media browsing** — `core/media.py` scans local paths.
- **Random facts** — bundled `config/facts.json`.
- **UI Configuration** — imports an exported customizer file; no upload.

---

## Services that are not used / not implemented

- **TVMaze** — no reference exists anywhere in the codebase. MiddleTV does not
  call TVMaze; no key or endpoint is needed.
- **Jellyfin/Plex REST APIs** — no `/Items`, `/System`, `/Artwork`, or Emby
  token calls. The apps embed the server's web UI instead.
- **Local Spotify audio / Connect receiver mode** — MiddleTV does not decode or
  stream Spotify audio and does not advertise itself as a Spotify Connect
  speaker. Playback is controlled through the `/me/player` Web API endpoints on
  a device you already have signed in to Spotify. Implemented receiver mode
  would require Spotify's licensed SDK.
- **OOBE / installer settings** — `hdmi_cec`, `web_interface`, `web_port` and
  `remote_access` appear in configuration or the proof-of-concept setup files
  but have no consumer in the running app. They are not API features.
- **Credential reference fields** — `credential_ref` on media servers is
  preserved for future work; entering a value does not authenticate anything.

---

## Shared HTTP helper (`core/api.py`)

All HTTP calls above go through `APIIntegrations`:

- `Service(base_url, credential_key, credential_parameter, credential_header)`
  describes an endpoint and how a credential is attached.
- `request_async(..., on_success, on_error)` is the preferred path. It uses
  `QNetworkAccessManager`, skips callbacks whose receiver was deleted, and
  cleans up replies after completion.
- `request_json(...)` is synchronous and only used where blocking is acceptable.
- Missing credentials raise `APIIntegrationError` pointing to Settings.
- Network errors are checked before reading reply bodies, and each request has
  a transfer timeout.

Services registered at startup:

| Service name | Defined in | Credential |
|---|---|---|
| `youtube` | `core/api.py` | `youtube_api_key` (query `key`) |
| `spotify_auth` | `apps/spotify/app.py` | none (PKCE token exchange) |
| `spotify_api` | `apps/spotify/app.py` | bearer token from sign-in |
| `open_meteo_geocoding` | `apps/weather/app.py` | none |
| `open_meteo_forecast` | `apps/weather/app.py` | none |
| `adsb_lol` | `apps/flight_tracker/app.py` | none |

---

## Per-profile service overrides

Settings → Profiles → Manage Profiles allows these service fields per profile:

| Field | Effect |
|---|---|
| `youtube_api_key` | Overrides the global key when this profile is active |
| `spotify_client_id` | Overrides the global Client ID when this profile is active |
| `primary_media_server` | Overrides the global primary server ID when this profile is active |
| `weather_location` | Stored as a profile-scoped setting; the Weather app reads it at startup |

Stored shape in `config/profiles.json`:

```json
{
  "profiles": {
    "teen": {
      "name": "Teen",
      "picture": "",
      "wallpaper": "",
      "is_guest": false,
      "pin_hash": "pbkdf2_sha256$...",
      "services": { "youtube_api_key": "PROFILE_SPECIFIC_KEY" },
      "settings": {}
    }
  }
}
```

PINs are never stored in plaintext: `pin_hash` is a salted PBKDF2-HMAC-SHA256
hash. Profile-specific settings are kept in the SQLite `settings` table with
the profile ID as the scope, and **Reset Settings** clears them along with the
profile's service overrides and wallpaper, while keeping name, picture and PIN.

---

## Troubleshooting index

| Symptom | First checks |
|---|---|
| App says credential not configured | Check Settings → Integrations and the active profile's service connections |
| Key works in browser but not in MiddleTV | Check restrictions (IP/API), exact redirect URI, and that you reopened the app after saving |
| Network errors everywhere | Host connectivity, DNS, TLS clock, firewall |
| Profile changed but app still uses old settings | Reopen the app; most services read credentials at construction |
| Screensaver/remote/back key behaves oddly | Check Settings → Profiles and the category you are in; Back returns to the previous screen |
| Media tile shows wrong server | Settings → Media Servers → **Primary Media Tile**, plus any per-profile override |
| Documentation drift | This file is the source of truth for integrations; see [ARCHITECTURE.md](ARCHITECTURE.md) for storage internals |

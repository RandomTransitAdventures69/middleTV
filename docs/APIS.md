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

1. **Start MiddleTV.** The database is created, a short startup screen plays,
   and the real home screen opens using the remembered profile. The TV-native
   **profile picker** is opt-in: enable **Settings → Profiles → Profile Picker
   At Startup** (off by default) if you want it at boot, or open it any time
   with the home profile button or **Settings → Profiles → Switch Profile**.
   The picker is part of the TV OS, not a home-screen app.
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
| Used for | Search results shelf, large video cards and video details in the TV-first YouTube app (`apps/youtube/app.py`) |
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
  - Used for the TV search results shelf.

The API key is attached as the `key` query parameter by `core/api.py`.

**How to test**

1. Save the key in Settings.
2. Open the YouTube app; the sidebar should read "Ready · YouTube connected".
3. Search for a known video; results with thumbnails should appear.
4. Select a result to load the privacy-enhanced `youtube-nocookie.com` embed.

**Common errors**

| Message / symptom | Cause | Fix |
|---|---|---|
| `Configure the youtube credential in MiddleTV Settings.` | Key missing in the effective configuration | Add the key globally or in the active profile's service connections |
| HTTP 403 / `requestsBadRequest` / quota errors | Key restricted incorrectly, API disabled, or quota exhausted | Enable the API, check key restrictions and quota in Google Cloud |
| `Preview content · Setup in Settings` | Blank key at app start | Re-enter the key in Settings → Integrations and reopen YouTube |
| Search results stale or replaced slowly | Multiple searches in flight | Already handled: older responses are tagged and ignored |

---

## Spotify Web API

| Item | Detail |
|---|---|
| Classification | **Official hosted API** (Spotify) |
| Used for | TV home shelves, saved tracks, playlists, album/playlist details, search and playback state in `apps/spotify/app.py` |
| Required? | Optional |
| Cost | A regular Spotify account is enough for metadata reads. On-demand playback through Spotify Connect normally requires Spotify Premium. The optional **TV Web View** can try Spotify's Web Playback SDK, which also requires Premium and protected-media support in the embedded browser; Connect remains the primary path. |
| Obtain access | [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) → create an app → copy the Client ID |
| Authentication | OAuth 2.0 Authorization Code with PKCE. No client secret is used or stored. |
| Credentials needed | `spotify_client_id`, plus tokens obtained by the in-app **Sign In** button |
| Redirect URI | `http://127.0.0.1:8765/callback` (must be added in the Spotify app settings) |
| Scopes requested | `user-read-private user-read-email playlist-read-private playlist-read-collaborative user-library-read user-read-playback-state user-read-recently-played user-modify-playback-state` |
| Configure at | Settings → Integrations → **Spotify Client ID**, then **Spotify Sign In** |

**Endpoints actually used**

Metadata (Spotify Web API, read-only):

- `GET https://api.spotify.com/v1/browse/featured-playlists`
- `GET https://api.spotify.com/v1/me/player/recently-played`
- `GET https://api.spotify.com/v1/me/playlists`
- `GET https://api.spotify.com/v1/me/albums`
- `GET https://api.spotify.com/v1/me/tracks`
- `GET https://api.spotify.com/v1/browse/new-releases`
- `GET https://api.spotify.com/v1/recommendations`
- `GET https://api.spotify.com/v1/search`
- `GET https://api.spotify.com/v1/playlists/{id}/tracks`
- `GET https://api.spotify.com/v1/albums/{id}`

Spotify Connect playback (Web API player endpoints — MiddleTV sends commands,
the selected device produces the audio):

- `GET https://api.spotify.com/v1/me/player/devices` — list eligible devices
- `GET https://api.spotify.com/v1/me/player` — current device, track and volume
- `PUT https://api.spotify.com/v1/me/player` — transfer playback to a device
- `PUT https://api.spotify.com/v1/me/player/play` — resume, or play a track URI
  (`uris`) or playlist/album (`context_uri`)
- `PUT https://api.spotify.com/v1/me/player/pause`
- `PUT https://api.spotify.com/v1/me/player/next`
- `PUT https://api.spotify.com/v1/me/player/previous`
- `PUT https://api.spotify.com/v1/me/player/volume?volume_percent=<0-100>`
- `PUT https://api.spotify.com/v1/me/player/shuffle?state=<true|false>`
- `PUT https://api.spotify.com/v1/me/player/repeat?state=<off|context|track>`

Authentication (browser/PKCE):

- `GET https://accounts.spotify.com/authorize` (browser redirect with PKCE)
- `POST https://accounts.spotify.com/api/token` (authorization-code exchange and access-token refresh)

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
`config/spotify_tokens.json` with `0600` permissions. On startup the app uses
its saved refresh token to renew an expired or nearly expired access token;
refresh failures still surface as section-level API errors and never insert
placeholder content.

**Embedded TV Web View**

Settings → Spotify → **TV Web View** opens a local `QWebEngineView` page
(`apps/spotify/web/`) connected to Python through `QWebChannel`. The bridge only
exposes the current short-lived access token to the optional Web Playback SDK;
refresh tokens never reach JavaScript. The page can request a fresh snapshot,
run the same `/search` call (limit 10), open real playlist/album track lists,
select a Connect device, transfer playback and send transport/volume commands.
Enabling TV audio loads Spotify's Web Playback SDK and is capability-checked:
without Premium or protected-media support the page reports the failure and
Connect remains active. The embedded page does not scrape Spotify, call
undocumented endpoints, or create placeholder content.

If a personalized browse endpoint is unavailable to an account, shelves fall
back to other real Spotify data and rename themselves to match the source:
saved albums replace new releases ("Saved Albums"), saved tracks replace
recommendations ("Saved Tracks"), and a real saved playlist can become the
hero ("FROM YOUR LIBRARY"). If both the original request and its fallback
fail, the shelf shows an explicit error with no substitute content.

**How to test**

1. Set the exact redirect URI in the Spotify dashboard.
2. Save the Client ID and open the Spotify app. The sidebar should say
   "Not connected · no Spotify data"; shelves are empty with a sign-in prompt.
3. Open Spotify **Settings** and choose **Sign In**, authorize in the browser,
   and confirm the sidebar status changes to "Connected · Spotify API data".
4. Browse the Home shelves, use **Search**, or open **Your Library** to verify
   names, artwork, track listings and playback information match Spotify. If a
   request fails the section shows an error, never invented content.
5. Open Spotify on a device on the same account and make sure it is playing or
   recently active.
6. In Spotify **Settings** choose **Refresh Devices** and select that device.
   The status line should name it.
7. Open an album or playlist and choose **Play** or **Shuffle**. In **Now
   Playing**, try Pause, Previous, Next, shuffle, repeat and volume. Audio should
   come from the chosen device.

**Common errors**

| Message / symptom | Cause | Fix |
|---|---|---|
| `Setup needed in Settings` | Blank Client ID | Add it in Settings → Integrations or the active profile |
| `Authorization did not complete.` | State mismatch, redirect not reached, or user declined | Check the redirect URI and retry sign-in |
| Token expires later | Access tokens expire after one hour | Refresh is automatic; if it fails, sign in again from Spotify Settings |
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
| Used for | The native TV-first Jellyfin app (Home, Libraries, Search, item details and playback); the Media app still embeds the server's web UI |
| Required? | Optional |
| Cost | Jellyfin itself is free and open source; you provide the server and network. |
| Obtain access | Install Jellyfin on your own machine; no API signup is needed. |
| Authentication | The Jellyfin app signs in with your own Jellyfin username and password through `POST /Users/AuthenticateByName`. The returned access token is kept out of the UI and logs. |
| Credentials needed | A Jellyfin user account. MiddleTV stores the server address and access token, never your password. |
| Permissions | Whatever your Jellyfin user account can see and play; requests are made as that user. |
| Configure at | Settings → Media Servers → **Add or Edit Server**, or the Jellyfin app's own **Add Server** screen |

**Endpoints used by the native Jellyfin app**

- `POST /Users/AuthenticateByName` — username/password sign-in and token issue.
- `GET /Users/{userId}/Views` — the libraries available to the account.
- `GET /Users/{userId}/Items/Resume` — Continue Watching.
- `GET /Users/{userId}/Items/Latest` — Recently Added.
- `GET /Users/{userId}/Items` — library, season, episode, album-track and search listings (`ParentId`, `searchTerm`, `IncludeItemTypes`).
- `GET /Users/{userId}/Items/{itemId}` and `GET /Shows/{seriesId}/Seasons` / `Episodes` — item details and episode lists.
- `POST /Items/{itemId}/PlaybackInfo` — playable media source and stream URL.
- `POST /Sessions/Playing`, `/Sessions/Playing/Progress`, `/Sessions/Playing/Stopped` — playback state and resume position.

Artwork URLs include the account token as `api_key` because Qt's shared artwork
loader does not attach custom headers. The token is remembered by the OS keyring
when one is available; otherwise MiddleTV writes `config/jellyfin_tokens.json`
with owner-only permissions (`0600`). The file contents are never displayed.

The **Media** tile (`apps/media_server/app.py`) continues to embed the Jellyfin
or Plex web interface. Settings → Media Servers → **Test Connection** issues a
byte-range HTTP GET (`Range: bytes=0-0`) against the base URL with a 5-second
timeout; it does not authenticate.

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
2. Open the Jellyfin home tile, choose the server and sign in with your Jellyfin account.
3. Confirm Continue Watching, Recently Added and your libraries appear; use Search and open an item to check details and playback.
4. Use **Test Connection** in Settings for a simple reachability check of the saved URL. The Media tile still opens the server's web UI.

**Common errors**

| Message / symptom | Cause | Fix |
|---|---|---|
| `Invalid configuration` | Malformed `media_servers.json` | Re-add the server in Settings |
| `No media server is configured.` | No active server | Add one and select it as primary |
| `Use an HTTP(S) server URL without embedded credentials.` | URL contains `user:pass@` | Remove embedded credentials |
| `Jellyfin rejected that username or password.` | Wrong Jellyfin account or password | Sign in with the account that can access the library |
| `Your Jellyfin session expired.` | Token was revoked or the server was recreated | Sign in again from the Jellyfin login screen |
| `Jellyfin returned no libraries or items for this account.` | The account has no visible libraries | Grant the account library access in Jellyfin |
| `Could not reach …` | Server offline, firewall, wrong port | Check the server and network; Jellyfin commonly uses port 8096 |
| Test times out | Server offline, firewall, wrong port | Check the server and network; Jellyfin commonly uses port 8096 |
| Black WebEngine area (Media tile only) | Server requires a client feature unavailable in QtWebEngine | Use the native Jellyfin app or a desktop browser |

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
{ "latitude": 0.0, "longitude": -0.00 idk coordinates lol }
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
- **Plex REST APIs** — Plex is still browsed through its embedded web UI; no
  Plex token or `/library` API calls are made.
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

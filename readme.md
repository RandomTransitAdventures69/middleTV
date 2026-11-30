# middleTV

**a horrid vibecoed app that has like a gazillion vunrebilites so you should NOT enter personal info**

middleTV is an experimental television-focused application written in Python. The idea is to build a dedicated TV environment that brings media, streaming services, files, and other useful applications together in one fullscreen interface.

Eventually, middleTV is intended to run as the primary interface of a custom operating system.
is it a tv OS? no. is it an app? yeah.

## Features

middleTV aims to bring the following services and functionality into one interface:

- **Jellyfin** – Access personal media libraries.
- **Plex** – Connect to Plex media servers.
- **Spotify** – Music streaming and playback.
- **YouTube Music** – Access music and playlists.
- **Files** – Browse and access local files.
- **Flightradar24** – Aviation tracking.
- **App Store** – Install and manage additional applications.
- **Tailscale** – Network connectivity and remote access.

**Important:** These features are not necessarily finished or fully functional. Some integrations are experimental, incomplete, or still being developed or have mismatched UIs (ahem opencode >:()

## Development

middleTV is currently written in Python.

It was originally written in Go, before a major UI redesign and a few changes in development direction. The current Python implementation is intended to serve as the foundation for the eventual operating system.

Yes, it could probably be written in C or another lower-level language. That's not currently the goal.

The priority is getting the experience and functionality right before worrying about rewriting everything in another language.

## The Operating System

The long-term plan is to develop a custom operating system that boots directly into middleTV.

Rather than behaving like a conventional desktop application, middleTV is intended to be the primary interface users interact with.

The application is currently developed separately from that operating system.

## Known Limitations

- The Jellyfin integration currently uses a WebView. This is expected to change.
- Several integrations are incomplete.
- The application is not production-ready.
- The eventual custom operating system is still a future goal.

## Development Status

If you think middleTV is finished, ready to use, and production-ready, I have one question:

**How well do you handle disappointment?**

middleTV is very much a work in progress. Expect bugs, unfinished features, questionable implementation decisions, and occasional tomfoolery.

## Contributing

Contributions, suggestions, bug reports, and ideas are welcome.

Please keep in mind that the project is still evolving, and its architecture and feature set may change considerably.

---
# thanks nofunallowedGPT
*middleTV is an independent project and is not affiliated with Kodi, LibreELEC, Plex, Jellyfin, Spotify, or the other services it integrates with.*

# MiddleTV integrations and platform notes

## UI configuration

The TV companion is available as **UI Configuration**. The separate keyboard-and-mouse desktop customizer is maintained in its own `middleTV-ui-customizer` repository; it exports JSON which this companion can import, preview, and apply. Both use the same validated, versioned format documented in [`ui-customization-v1.schema.json`](ui-customization-v1.schema.json). Use **Restore defaults** in the companion to reset the interface.

The JSON `schema_version` is currently `1`. `home_tiles` lists every module in `config/apps.json` exactly once; array order controls home-screen order. Each entry has a visibility flag and a `small`, `medium`, or `large` size. Wallpaper paths refer to files on the machine that imports the configuration.

## Local media and files

The Files app browses any directory accessible to the current user, including mounted network shares. VLC is optional; when found it plays supported local files, M3U/M3U8 playlists, and network streams. Playback control is limited to the VLC process MiddleTV starts and uses a loopback-only random control port. Without VLC, local files can still be opened using the operating system's default application. FFprobe is optional and supplies additional metadata; no media is converted automatically.

Removable drives are discovered from mounted host volumes. MiddleTV does not format or erase drives. Linux unmount support uses `findmnt` and `udisksctl` (with the host's normal authorization flow); macOS uses `diskutil`. Windows browsing and free-space reporting are supported where Qt exposes the mounted drive, but ejecting is not implemented. A drive removed while in use may cause ordinary filesystem errors.

## Tailscale

The Tailscale app uses the installed `tailscale` CLI and its current login. It does not configure credentials, create a Tailnet, or require port forwarding. Connect/disconnect use `tailscale up` and `tailscale down`; supported commands and service state depend on the host's Tailscale installation. Install the official Tailscale client separately if the CLI is unavailable.

## APIs and credentials

API requests are centralized in `core/api.py`; credentials are read from user configuration or the existing OS credential store, never embedded in source. YouTube search uses the asynchronous integration client, and Spotify's existing OAuth/token and API requests use the shared client. Network errors, HTTP failures, and missing credentials are returned as user-facing errors.

## Application Store and platform support

The store only operates on its built-in application catalog; it does not accept shell commands or arbitrary package names. Linux uses APT, DNF, or Pacman and requires `pkexec`/Polkit for privileged installs. macOS uses Homebrew if installed; Windows uses WinGet if installed. Package availability varies by distribution and configured package sources. Unsupported backends and packages remain visible but cannot be installed from the store.

The on-screen keyboard opens for text fields only when Qt reports no physical keyboard and the keyboard setting is enabled. Some embedded or remote-input environments do not expose keyboard hardware reliably; use the host's Qt input-device support or enable a physical keyboard in those cases.

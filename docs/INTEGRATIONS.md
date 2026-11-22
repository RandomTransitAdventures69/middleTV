# MiddleTV integrations and platform notes

## UI configuration

The TV companion is available as **UI Configuration**. The separate keyboard-and-mouse desktop customizer is maintained in its own `middleTV-ui-customizer` repository; it exports JSON which this companion can import, preview, and apply. Both use the same validated, versioned format documented in [`ui-customization-v1.schema.json`](ui-customization-v1.schema.json). Use **Restore defaults** in the companion to reset the interface.

The JSON `schema_version` is currently `1`. `home_tiles` lists every module in `config/apps.json` exactly once; array order controls home-screen order. Each entry has a visibility flag and a `small`, `medium`, or `large` size. Wallpaper paths refer to files on the machine that imports the configuration.

Settings also controls the system theme, accent color, wallpaper, UI scale, and an optional idle clock screensaver. Theme and scale changes are applied to the Qt application and its open windows; the screensaver is disabled by default and can be configured with an idle interval. Profiles are refreshed from persistent storage when returning home.

## Local media and files

The Files app browses any directory accessible to the current user, including mounted network shares. VLC is optional; when found it plays supported local files, M3U/M3U8 playlists, and network streams. Playback control is limited to the VLC process MiddleTV starts and uses a loopback-only random control port. Without VLC, local files can still be opened using the operating system's default application. FFprobe is optional and supplies additional metadata; no media is converted automatically.

Only mounted USB storage is listed as removable. Detection uses sysfs USB ancestry on Linux, the USB bus protocol on macOS, and USB bus type on Windows; MiddleTV does not format or erase drives. Linux unmount support uses `findmnt` and `udisksctl` (with the host's normal authorization flow); macOS uses `diskutil`. Windows unmount/eject is not implemented. A drive removed while in use may cause ordinary filesystem errors.

SMB shares can be saved and opened from Files. Authentication and password storage are delegated to the host OS; MiddleTV never saves SMB passwords. Windows browses UNC paths, Linux uses `gio mount` when available, and macOS opens the native SMB handler and checks the standard `/Volumes` mount point. Where native mounting is unavailable, mount the share through the OS and browse to its mounted path.

## Tailscale

The Tailscale app uses the installed `tailscale` CLI and its current login. It does not configure credentials, create a Tailnet, or require port forwarding. Connect/disconnect use `tailscale up` and `tailscale down`; supported commands and service state depend on the host's Tailscale installation. Install the official Tailscale client separately if the CLI is unavailable.

## APIs and credentials

API requests are centralized in `core/api.py`; credentials are read from user configuration or the existing OS credential store, never embedded in source. YouTube search uses the asynchronous integration client, and Spotify's existing OAuth/token and API requests use the shared client. Connection settings stay in **Settings → Integrations** (and per-profile Service Connections); implementation and troubleshooting details live in **Settings → Developer → Integration Details**. Network errors, HTTP failures, and missing credentials are returned as user-facing errors.

## Application Store and platform support

The store only operates on its built-in application catalog; it does not accept shell commands or arbitrary package names. Linux uses APT, DNF, or Pacman and requires `pkexec`/Polkit for privileged installs. macOS uses Homebrew if installed; Windows uses WinGet if installed. Package availability varies by distribution and configured package sources. Unsupported backends and packages remain visible but cannot be installed from the store.

The on-screen keyboard opens for text fields only when Qt reports no physical keyboard and the keyboard setting is enabled. Some embedded or remote-input environments do not expose keyboard hardware reliably; use the host's Qt input-device support or enable a physical keyboard in those cases.

Controller navigation uses `pygame-ce`/SDL (listed in `requirements.txt`) and maps the full Xbox One layout to Qt focus navigation: D-pad/left stick move focus, A/Cross selects, B/Circle goes Back, X/Y raise contextual actions through `handle_gamepad_action()`, LB/RB switch sections or tabs, and LT/RT scroll the nearest scroll area. Buttons are edge-triggered, reconnect-safe and never include the Xbox Guide button, which remains owned by the operating system. macOS keeps its existing joystick fallback instead of SDL's controller API. Keyboard arrows, Enter and TV remotes remain available without a controller. Flight Tracker opens its WebGL map in the system browser to isolate graphics-driver failures; YouTube disables WebGL/accelerated canvas for its embedded player and reports renderer termination without discarding search results.

Hidden live-OS testing is activated by plain keyboard Shift, controller A on the hidden home-screen activation point, or TV remote code `1234` from the boot, picker, setup or home screens. Shift never opens a menu; all three inputs immediately boot the same full-screen, chrome-free child process, which plays the normal startup animation and runs the real `Launcher` against temporary copied data. Exit it with `Ctrl+Shift+D`, `Ctrl+Shift+Esc` or LB+RB+B to return to the normal application.

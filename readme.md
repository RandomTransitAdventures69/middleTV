# MiddleTV™

MiddleTV is a custom fullscreen, TV-style operating system launcher built with Python and PySide6. It turns a standard computer into a dedicated, living-room-ready Smart TV experience.

![MiddleTV Screenshot](https://cdn.discordapp.com/attachments/1537925089406754866/1540834983046811708/IMG_0878.png?ex=6a8e08e7&is=6a8cb767&hm=a0cbd55e3e6098d7e23888f1e38271c85d9595ca792fa9276636d89ec34b3631)

---

## 📺 Overview

MiddleTV bridges the gap between traditional desktop operating systems and modern TV interfaces. Designed from the ground up for big-screen navigation, it minimizes desktop clutter and replaces standard mouse/keyboard interactions with simple, focus-driven control tailored for remotes and gamepads.

### Core Features
* **Fullscreen TV Launcher:** High-contrast, large-format interface optimized for distance viewing.
* **Profile Picker (Optional):** The default boot goes straight to the TV OS home screen. Enable **Profile Picker At Startup** in Settings when you want the TV-native picker, which still supports PINs, Guest, adding profiles and last-profile memory. It is never a home-screen tile.
* **Profile Management in Settings:** Create, rename, re-picture, PIN-protect, switch, configure and reset profiles with remote-friendly controls.
* **Media Integration:** Built-in native integrations for Jellyfin, YouTube and Spotify. Jellyfin is a real TV-first client: it signs in with your own Jellyfin account, reads Continue Watching, Recently Added, libraries, search results and item details from the server's REST API, and plays streams in a native player. It renders only real server data and shows explicit empty or error states instead of fabricated content. Spotify and YouTube use the same shared TV-first UI kit with large artwork, horizontal shelves, persistent sidebars and detailed media pages. Spotify maps real Web API metadata—track name, artist, album, duration, playlist owner/count/description—into those shelves and uses Spotify Connect to play audio on a device you already have signed in to Spotify. Spotify never substitutes fabricated music data: unavailable sections show explicit empty/error states. Spotify also offers an optional local **TV Web View** (Settings → Spotify) with the same real data and a D-pad-only web layout; its Web Playback SDK path is capability-checked and falls back to Connect. YouTube keeps its privacy-enhanced embedded player and Back-to-stop behavior.
* **Utility Hub:** Embedded features like Settings, File Navigation, Clock, Weather, Terminal, Flight Tracker™, Tailscale and the Application Store. Settings, Files, Weather, Clock, Flight Tracker, Tailscale and the Store use large focusable cards, persistent navigation rails and remote-friendly detail panels instead of desktop lists and tables. Weather shows the seven-day forecast as cards, Clock keeps the stopwatch/countdown/alarms in big panels, and the Store uses in-app confirmation instead of desktop dialogs. The Terminal renders ANSI 16-color, 256-color and 24-bit truecolor output and keeps fastfetch in color mode, so tools such as neofetch and fastfetch display their art correctly.
* **Customization:** Dynamic wallpaper support and system-wide theme adjustments.
* **Remote & Keyboard Friendly:** First-class spatial navigation designed for arrow keys, standard media remotes, and Xbox One controllers. D-pad/stick move focus, A selects, B goes Back, X/Y are contextual, LB/RB switch sections and LT/RT scroll. Backspace deletes text in any focused editable field—including numeric spin boxes and the on-screen keyboard—while B, Escape and remote Back still navigate (for example through native Jellyfin pages or out of an app).
* **Hidden Live OS Boot:** **Shift**, controller **A** on the hidden home-screen point, or TV remote code **1234** boots a borderless, full-resolution copy of the real MiddleTV OS with temporary isolated data. No mockups or duplicate UI.
* **Optional Setup Wizard:** The TV-native setup experience lives in **Settings → System → Setup Wizard** and never blocks the OS from starting.
* **TV-Style App Tutorials:** Interactive apps get their own short, full-screen guide the first time you use them; utility and meta screens such as About and Settings go straight to the app. Guides are remembered when completed or skipped, support remote/keyboard/controller controls, and remain replayable from **Settings → Applications → App Tutorials**.

---

## 🛠️ Architecture & Tech Stack

MiddleTV is constructed using standard, cross-platform Python technologies:

* **Language:** Python 3.10+
* **GUI Framework:** PySide6 (Qt for Python)
* **Configuration:** JSON-backed persistent configuration stores

### Entry Point (nerd talk)

The application initializes as a full-screen Qt process:

```python
import sys
from PySide6.QtWidgets import QApplication
from core.launcher import Launcher

def main():
    app = QApplication(sys.argv)

    launcher = Launcher()
    launcher.showFullScreen()

    sys.exit(app.exec())

if __name__ == "__main__":
    main()

    ```

## 🧪 Live Developer Mode

The live OS test runtime is hidden and is the real OS, not a menu or demo.
Press **Shift**, controller **A** on the hidden home-screen activation point, or
TV remote code **1234** from the boot, profile-picker, setup or home screens.
There is no confirmation and no developer console. A chrome-free child process
plays the normal boot animation and opens the actual home screen against a
temporary copy of settings, profiles and SQLite data, so testing themes, apps,
playback and controller navigation never changes the installed profile. Exit
with `Ctrl+Shift+D`, `Ctrl+Shift+Esc`, or the controller chord **LB + RB + B**
to return to the normal application.

## 📚 Documentation

* [APIs and credentials](docs/APIS.md) — official/third-party/public/local
  integrations, costs, required credentials and scopes, setup steps, endpoints,
  testing and troubleshooting
* [Architecture](docs/ARCHITECTURE.md) — application registry, database,
  startup flow and the profile picker

## idk man i didnt code it chatgpt+claude (that was fun to work out) did
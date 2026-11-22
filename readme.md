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
* **Media Integration:** Built-in integrations for Jellyfin, YouTube and Spotify. Spotify uses the Web API for metadata and Spotify Connect to play audio on a device you already have signed in to Spotify.
* **Utility Hub:** Embedded features like Settings, File Navigation, Clock and Flight Tracker™. The Clock includes a stopwatch, countdown timer and alarms with four built-in tones (generated locally, no downloads or audio files needed).
* **Customization:** Dynamic wallpaper support and system-wide theme adjustments.
* **Remote & Keyboard Friendly:** First-class spatial navigation designed for arrow keys, standard media remotes, and Xbox One controllers. D-pad/stick move focus, A selects, B goes Back, X/Y are contextual, LB/RB switch sections and LT/RT scroll. Backspace deletes text in any focused editable field—including numeric spin boxes and the on-screen keyboard—while B, Escape and remote Back still navigate (for example through Jellyfin browser history or out of an app).
* **Hidden Live OS Boot:** **Shift**, controller **A** on the hidden home-screen point, or TV remote code **1234** boots a borderless, full-resolution copy of the real MiddleTV OS with temporary isolated data. No mockups or duplicate UI.
* **Optional Setup Wizard:** The TV-native setup experience lives in **Settings → System → Setup Wizard** and never blocks the OS from starting.
* **TV-Style App Tutorials:** Each installed app opens with its own short, full-screen guide the first time you use it. Guides are remembered when completed or skipped, support remote/keyboard/controller controls, and can be replayed from **Settings → Applications → App Tutorials**.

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
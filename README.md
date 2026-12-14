# middleTV

**the TV experience for your computer.**

middleTV is a full-screen, app-based TV interface for computers connected to a television. The idea is pretty simple: plug a computer into your TV, launch middleTV, and get an experience that feels like using a TV platform instead of a desktop computer from the couch.

No digging through desktop windows just to open Jellyfin. No pretending a mouse is a remote. Just a home screen, apps, media, and the stuff you'd actually want on a TV.

> **middleTV is a work in progress.** Things are still changing, breaking, getting fixed, and occasionally being redesigned. That's development™.

## so, what is it?

middleTV runs on top of an existing operating system. It is **not currently a standalone OS**, and it isn't trying to be another Kodi or LibreELEC clone.

Think of it as a TV-focused environment that gives your computer a proper living-room interface. It's designed for big screens first, with keyboard and game-controller navigation built in.

The long-term idea is to make middleTV work across different kinds of hardware and host operating systems. For now, the focus is getting the actual application experience right.

## what's in it right now?

The repository currently includes:

- **Home screen** — a full-screen launcher with app tiles.
- **App framework** — built-in apps are registered and launched through a shared app manager.
- **Profiles** — create, manage, and switch between user profiles.
- **Customization** — themes, accent colors, wallpapers, and home-screen tile settings.
- **Controller support** — navigate with a supported gamepad.
- **Keyboard support** — because sometimes the remote is just a keyboard.
- **Notifications** — in-app notifications for system and app events.
- **Screensaver settings** — configure what happens when the TV is sitting idle.
- **On-screen keyboard** — text entry without having to grab a full keyboard every time.
- **Settings and local storage** — configuration and app data are stored locally.
- **Developer mode** — a separate live runtime for testing development changes.

There are also app modules for things like:

- Jellyfin and media servers
- Spotify
- YouTube
- Weather and Clock
- Files
- Flight Tracker
- Tailscale
- Settings and UI Configuration
- Application Store
- Terminal

Some apps and integrations are more complete than others. Seeing an app in the repository does not mean every part of it is finished. Please do not assume the entire wishlist has magically shipped.

## the design idea

middleTV is going for a modern, clean interface that makes sense on a television.

That means:

- Big controls that are easy to select from across the room.
- Readable text and straightforward layouts.
- Consistent design between the home screen and apps.
- Keyboard and controller navigation that doesn't feel bolted on.
- Customization without turning the settings menu into a 900-page government form.

Basically, it should be easy to pick up and use without needing a tutorial just to find the media apps.

## what's it made with?

The current project uses:

- **Python** — application logic.
- **PySide6 / Qt** — the interface.
- **pygame-ce** — game-controller input.

The code is organized into shared core functionality and separate app modules.

## running it

This runs the current development application. It does **not** install a standalone middleTV operating system.

### requirements

- Python 3.10 or newer
- The packages listed in `requirements.txt`

### get the code

```bash
git clone https://github.com/RandomTransitAdventures69/middleTV.git
cd middleTV
```

### make a virtual environment

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

### install dependencies and launch

```bash
python -m pip install -r requirements.txt
python main.py
```

Some integrations and hardware features may need extra configuration, and not everything is guaranteed to work on every platform.

## development status

middleTV is actively being worked on. The priority is getting the core experience solid: launcher, navigation, profiles, settings, and the app framework.

There are plenty of ideas for where it could go next. Those ideas are ideas, though — not promises that every feature is already implemented. Check the actual code and project docs if you need to know what's working today.

## contributing

Found a bug? Have an idea? Want to help make the TV experience less desktop-shaped? Contributions and focused suggestions are welcome.

Before making a big change, take a look around the project and follow the existing structure. Keep changes focused, avoid adding dependencies just because they look shiny, and remember that this is meant to be used on a TV.

## license

See [LICENSE](LICENSE) for the license that applies to this project.

---

made with Python, questionable amounts of ambition, and the desire to stop using a desktop like it's a TV.
# middleTV

**A TV-style experience for your computer.**

middleTV is a full-screen, app-based environment designed to make a regular computer feel more like a dedicated TV platform. It brings media, utilities, settings, and connected services together in one interface built for a television screen.

The goal is simple: make the computer connected to your TV feel like a TV system—not like you're sitting at a desktop.

> middleTV is under active development. Features, interfaces, and project structure may change as development continues.

## What is middleTV?

middleTV runs as an application on top of an existing operating system. It is not currently a standalone operating system or a replacement for Windows, macOS, or Linux.

The project is built around a full-screen home screen, an app-based layout, and navigation that can work with a keyboard or supported game controller. It is intended for computers connected to TVs, home-theater setups, and other large-screen displays.

## Current project features

The repository currently includes work on:

- **Full-screen home screen** — an app-tile launcher designed for large displays.
- **App system** — a registry for launching built-in middleTV apps.
- **Profiles** — profile selection, profile management, and profile-specific settings.
- **Personalization** — themes, accent colors, wallpapers, and home-screen tile customization.
- **Controller navigation** — gamepad input mapped to middleTV navigation.
- **Keyboard navigation** — keyboard-based movement and selection.
- **Notifications** — in-app notifications for system and application events.
- **Screensaver support** — configurable idle behavior.
- **Virtual keyboard** — an on-screen keyboard for supported text-entry workflows.
- **Persistent settings** — configuration and application data backed by local storage.
- **Developer mode** — a separate live runtime for testing changes without treating the development session as the installed experience.

The repository also contains app modules for areas such as media servers, Jellyfin, Spotify, YouTube, weather, a clock, files, Flight Tracker, Tailscale, settings, and the application store. Their availability and completeness can vary while the project is being developed.

## Design direction

middleTV is being designed as a modern, straightforward TV interface:

- Clear layouts and readable typography.
- Large, easy-to-select controls.
- Consistent styling across the launcher and apps.
- Keyboard and controller-friendly navigation.
- Personalization without making the interface feel cluttered.

The interface is intended to feel at home on a television while remaining familiar and easy to understand.

## Technology

The current codebase uses:

- **Python**
- **PySide6 / Qt** for the application interface
- **pygame-ce** for game-controller input

middleTV is developed as a modular Python application, with shared system functionality separated from individual app modules.

## Running middleTV

These instructions are for running the current development application from source. They do not install a standalone middleTV operating system.

### Requirements

- Python 3.10 or newer
- The dependencies listed in `requirements.txt`

### Setup

Clone the repository:

```bash
git clone https://github.com/RandomTransitAdventures69/middleTV.git
cd middleTV
```

Create and activate a virtual environment:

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

Install the dependencies and start the application:

```bash
python -m pip install -r requirements.txt
python main.py
```

Some integrations or hardware features may require additional configuration and may not work on every platform.

## Development status

middleTV is a work in progress. The current focus is on building a reliable core experience and improving the existing launcher, navigation, profiles, settings, and app framework.

Ideas for future features are not necessarily implemented or scheduled. Check the repository's code and project documentation for the current state rather than assuming every concept is available.

## Contributing

middleTV is developed in the open. Bug reports, focused suggestions, and contributions are welcome.

Before making substantial changes, check the existing project structure and conventions. Keep changes focused, avoid introducing unnecessary dependencies, and make sure new features work with the large-screen and controller-friendly design goals.

## License

See [LICENSE](LICENSE) for the license that applies to this project.

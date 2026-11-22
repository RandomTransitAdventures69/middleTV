"""Per-application onboarding content.

Each installed MiddleTV application owns a distinct tutorial here. The content
is deliberately consumer-facing: what the app does, what can be done inside it,
and how to control it with a remote. API keys and implementation details stay
in Settings → Developer, never in these introductions.
"""

from core.tutorial import TutorialContent, TutorialSlide


REMOTE_HINT = "D-pad / arrow keys move · A / Enter selects · B / Esc goes back"
LIST_HINT = "D-pad / arrows browse · A / Enter opens · B / Esc goes back"


def _tutorial(app_id, app_name, tagline, glyph, accent, slides):
    return TutorialContent(
        app_id=app_id,
        app_name=app_name,
        tagline=tagline,
        glyph=glyph,
        accent=accent,
        slides=[TutorialSlide(**slide) for slide in slides],
    )


TUTORIALS = {
    "apps.about.app": _tutorial(
        "apps.about.app", "About", "Your middleTV system at a glance", "i", "#94A3B8",
        [
            {
                "title": "Welcome to About",
                "body": "See the middleTV name, version and a quick reminder of how to move around the TV interface.",
                "hint": REMOTE_HINT,
                "glyph": "i",
            },
            {
                "title": "System Details",
                "body": "This screen shows the installed middleTV version. Advanced diagnostics live in Settings → Developer.",
                "hint": "Press B or Escape to return home.",
                "glyph": "i",
            },
            {
                "title": "You're Ready",
                "body": "Press Start to continue to About. You can replay this guide any time from Settings → Applications → App Tutorials.",
                "hint": "Press A or Enter to start.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.settings.app": _tutorial(
        "apps.settings.app", "Settings", "Make middleTV yours", "⚙", "#3FA9FF",
        [
            {
                "title": "Welcome to Settings",
                "body": "Change the look of middleTV, manage profiles, set up media services and control system behaviour.",
                "hint": REMOTE_HINT,
                "glyph": "⚙",
            },
            {
                "title": "Browse by Category",
                "body": "Use the left menu to move between Appearance, Profiles, Media Servers, Applications, System, Integrations and more. Highlight a category and press A to open it.",
                "hint": "Left and right move between tutorial cards.",
                "glyph": "☰",
            },
            {
                "title": "Change What You See",
                "body": "In Appearance you can choose the theme, accent colour, wallpaper, UI scale and screensaver. Changes apply across the whole TV experience.",
                "hint": "B or Escape returns to the previous screen.",
                "glyph": "◐",
            },
            {
                "title": "Profiles and Connections",
                "body": "Profiles keep each viewer's wallpaper, weather city and service connections separate. Integrations is where YouTube, Spotify and Tailscale are connected.",
                "hint": "Use A / Enter to open a highlighted row.",
                "glyph": "☺",
            },
            {
                "title": "You're in Control",
                "body": "App Tutorials in the Applications category lets you replay any guide. Developer holds advanced diagnostics for troubleshooting.",
                "hint": "Press Start to open Settings.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.files.app": _tutorial(
        "apps.files.app", "Files", "Browse folders and open media", "▤", "#F5C86A",
        [
            {
                "title": "Welcome to Files",
                "body": "Explore folders, drives and saved network shares, then open a file to see its details or play supported media.",
                "hint": REMOTE_HINT,
                "glyph": "▤",
            },
            {
                "title": "Go Somewhere",
                "body": "Type a folder path and choose Go, or choose Browse to pick a location with the remote. Refresh Drives updates attached storage.",
                "hint": "Use the on-screen keyboard with A / Enter.",
                "glyph": "⌁",
            },
            {
                "title": "Find a File",
                "body": "Search file names in the current folder. Select a result to view details; use Back to move up a folder level.",
                "hint": LIST_HINT,
                "glyph": "⌕",
            },
            {
                "title": "Network Shares",
                "body": "Saved network locations can be connected or removed here. Passwords are handled by the host operating system.",
                "hint": "B or Escape steps back through folders.",
                "glyph": "☁",
            },
        ],
    ),
    "apps.tailscale.app": _tutorial(
        "apps.tailscale.app", "Tailscale", "Private access to your devices", "⌘", "#5B6EF5",
        [
            {
                "title": "Welcome to Tailscale",
                "body": "Tailscale shows your private network devices and lets you connect or disconnect the Tailscale service on this TV.",
                "hint": REMOTE_HINT,
                "glyph": "⌘",
            },
            {
                "title": "Your Tailnet",
                "body": "The device list shows machines visible to your existing Tailscale account. Highlight a device for more information.",
                "hint": LIST_HINT,
                "glyph": "☁",
            },
            {
                "title": "Connect or Disconnect",
                "body": "Use Connect and Disconnect to control access from this TV. Refresh updates the device list and connection state.",
                "hint": "A / Enter activates the highlighted button.",
                "glyph": "⏻",
            },
            {
                "title": "Before You Start",
                "body": "Tailscale must already be installed and signed in on this system. middleTV uses that existing setup and stores no Tailnet credentials.",
                "hint": "Press Start to open Tailscale.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.store.app": _tutorial(
        "apps.store.app", "Application Store", "Add and manage host applications", "▣", "#F59E0B",
        [
            {
                "title": "Welcome to the Store",
                "body": "Browse supported host applications that can be installed or removed from middleTV.",
                "hint": REMOTE_HINT,
                "glyph": "▣",
            },
            {
                "title": "Browse the Catalogue",
                "body": "Choose Refresh to update the list. Each item shows whether it is installed and offers the matching action.",
                "hint": LIST_HINT,
                "glyph": "↻",
            },
            {
                "title": "Install and Remove",
                "body": "Select Install or Remove for an application. Progress and installation output appear in the panel below the list.",
                "hint": "Wait for the status message before moving on.",
                "glyph": "↓",
            },
            {
                "title": "System Permission",
                "body": "Some actions need your system's graphical permission prompt. Approve it on the host desktop when it appears.",
                "hint": "Press Start to open the Store.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.ui_configuration.app": _tutorial(
        "apps.ui_configuration.app", "UI Configuration", "Preview a custom middleTV layout", "✦", "#EC4899",
        [
            {
                "title": "Welcome to UI Configuration",
                "body": "Import a middleTV layout file to preview theme, wallpaper and home-tile changes before applying them.",
                "hint": REMOTE_HINT,
                "glyph": "✦",
            },
            {
                "title": "Import a Layout",
                "body": "Choose Import JSON, then select a configuration file. A valid file updates the preview on this screen.",
                "hint": "A / Enter confirms file choices.",
                "glyph": "⇧",
            },
            {
                "title": "Review the Preview",
                "body": "The preview shows the wallpaper and which home tiles would be visible. If all tiles are hidden, the preview says so.",
                "hint": "B or Escape closes this screen.",
                "glyph": "▧",
            },
            {
                "title": "Apply When Ready",
                "body": "Choose Apply to use the imported layout across middleTV. You can change it again at any time.",
                "hint": "Press Start to open UI Configuration.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.clock.app": _tutorial(
        "apps.clock.app", "Clock", "Time, timers and alarms", "◷", "#A78BFA",
        [
            {
                "title": "Welcome to Clock",
                "body": "Clock brings together a stopwatch, countdown timer and repeatable alarms in one TV-friendly screen.",
                "hint": REMOTE_HINT,
                "glyph": "◷",
            },
            {
                "title": "Stopwatch",
                "body": "Start and stop the stopwatch, record laps, then reset it when you are finished.",
                "hint": "Highlight Start, Lap or Reset and press A.",
                "glyph": "⏱",
            },
            {
                "title": "Countdown Timer",
                "body": "Set a duration, start the countdown and reset it for another run. The finished timer plays a built-in chime.",
                "hint": "Use the on-screen controls with A / Enter.",
                "glyph": "⌛",
            },
            {
                "title": "Alarms",
                "body": "Add an alarm, choose its time and days, preview the tone, switch it on or off, or remove it. A ringing alarm can be stopped from this screen.",
                "hint": "B or Escape leaves Clock.",
                "glyph": "⏰",
            },
        ],
    ),
    "apps.weather.app": _tutorial(
        "apps.weather.app", "Weather", "Forecasts for your location", "☀", "#60A5FA",
        [
            {
                "title": "Welcome to Weather",
                "body": "Check current conditions and the upcoming forecast for a city you choose.",
                "hint": REMOTE_HINT,
                "glyph": "☀",
            },
            {
                "title": "Choose a City",
                "body": "Type a city name and choose Set location. Weather keeps your choice so it is ready the next time you open the app.",
                "hint": "A / Enter confirms the on-screen keyboard.",
                "glyph": "⌖",
            },
            {
                "title": "Refresh Anytime",
                "body": "Choose Refresh to request the latest forecast. If data has not loaded yet, the screen tells you it is still waiting.",
                "hint": "B or Escape returns home.",
                "glyph": "↻",
            },
        ],
    ),
    "apps.media_server.app": _tutorial(
        "apps.media_server.app", "Media", "Your Jellyfin or Plex library", "▶", "#E5A00D",
        [
            {
                "title": "Welcome to Media",
                "body": "Open a configured Jellyfin or Plex server and browse its library in a full-screen embedded view.",
                "hint": REMOTE_HINT,
                "glyph": "▶",
            },
            {
                "title": "Open Your Server",
                "body": "If a server is configured, choose Open Server. Sign in and browse using the server's own on-screen interface.",
                "hint": "A / Enter opens the server view.",
                "glyph": "▣",
            },
            {
                "title": "Move Between Pages",
                "body": "Use the server's remote-friendly controls to browse movies, shows and playlists. Back steps through the server's history before leaving middleTV.",
                "hint": "B / Escape steps back one page.",
                "glyph": "↩",
            },
            {
                "title": "Need Setup?",
                "body": "Choose Configure in Settings to add a Jellyfin or Plex server and pick the primary media tile.",
                "hint": "Press Start to open Media.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.flight_tracker.app": _tutorial(
        "apps.flight_tracker.app", "Flight Tracker", "See aircraft near you", "✈", "#34D399",
        [
            {
                "title": "Welcome to Flight Tracker",
                "body": "Explore live aircraft positions around a chosen location using public ADS-B data.",
                "hint": REMOTE_HINT,
                "glyph": "✈",
            },
            {
                "title": "Set Your Area",
                "body": "Choose Location to set where tracking starts, then use the Radius control to decide how far away aircraft should appear.",
                "hint": "A / Enter opens the location controls.",
                "glyph": "⌖",
            },
            {
                "title": "Find a Flight",
                "body": "Filter results by callsign, registration, aircraft type or ICAO code. Choose Refresh to request the latest aircraft list.",
                "hint": LIST_HINT,
                "glyph": "⌕",
            },
            {
                "title": "Flight Details",
                "body": "Select an aircraft to see its details. Coverage depends on the region and the public data source.",
                "hint": "B or Escape returns home.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.youtube.app": _tutorial(
        "apps.youtube.app", "YouTube", "Videos and channels", "▶", "#FF3B30",
        [
            {
                "title": "Welcome to YouTube",
                "body": "Search for videos and channels, then watch your picks in the built-in player.",
                "hint": REMOTE_HINT,
                "glyph": "▶",
            },
            {
                "title": "Discover Videos",
                "body": "Type what you want to watch and choose Search. Results appear on the left; highlight one and press Play or A to watch it.",
                "hint": "A / Enter opens the highlighted result.",
                "glyph": "⌕",
            },
            {
                "title": "Watch and Control",
                "body": "Use the player controls to pause, resume and stop. Seek with the player's on-screen controls when available.",
                "hint": "B / Escape stops the player and goes back.",
                "glyph": "⏸",
            },
            {
                "title": "Results and Details",
                "body": "Move through results with the D-pad or arrow keys. The details panel shows information about the selected video.",
                "hint": "Left and right move between tutorial cards.",
                "glyph": "☰",
            },
            {
                "title": "Get Started",
                "body": "YouTube needs to be connected before searching. If it is not ready yet, open Settings and complete the connection, then return here.",
                "hint": "Press Start to open YouTube.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.spotify.app": _tutorial(
        "apps.spotify.app", "Spotify", "Music for every moment", "♫", "#1DB954",
        [
            {
                "title": "Welcome to Spotify",
                "body": "Search a huge music catalogue, open playlists and saved tracks, and control playback from your TV.",
                "hint": REMOTE_HINT,
                "glyph": "♫",
            },
            {
                "title": "Discover Music",
                "body": "Type an artist, song or playlist name in the search field and choose Search. Select a result to see more details.",
                "hint": "A / Enter opens a highlighted result.",
                "glyph": "⌕",
            },
            {
                "title": "Your Library",
                "body": "Use Playlists and Saved Tracks to jump back to music you already love without searching again.",
                "hint": "D-pad / arrows move through the list.",
                "glyph": "☰",
            },
            {
                "title": "Playback",
                "body": "Pick an active Spotify Connect device, then use Play Selected, Previous, Pause, Play and Next. Volume buttons control that device.",
                "hint": "Refresh Devices updates the available speakers and players.",
                "glyph": "⏵",
            },
            {
                "title": "Get Started",
                "body": "Sign in with your Spotify account when prompted. If Spotify is not ready yet, complete the connection in Settings and come back.",
                "hint": "Press Start to open Spotify.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.terminal.app": _tutorial(
        "apps.terminal.app", "Terminal", "Advanced system commands", "›_", "#78FF78",
        [
            {
                "title": "Welcome to Terminal",
                "body": "Terminal runs commands on this system for advanced tasks and troubleshooting.",
                "hint": REMOTE_HINT,
                "glyph": "›_",
            },
            {
                "title": "Enter a Command",
                "body": "Type into the command field, choose Run or press Enter, and read the output below. Clear empties the output area.",
                "hint": "Use the on-screen keyboard with A / Enter.",
                "glyph": "⌨",
            },
            {
                "title": "Use With Care",
                "body": "Commands can change system files. Only run commands you understand, and use Clear when the output becomes hard to read.",
                "hint": "B or Escape returns home.",
                "glyph": "✓",
            },
        ],
    ),
    "apps.profiles.app": _tutorial(
        "apps.profiles.app", "Profile Management", "A personal space for everyone", "☺", "#8B5CF6",
        [
            {
                "title": "Welcome to Profiles",
                "body": "Create profiles for each viewer and choose who is watching before you use middleTV.",
                "hint": REMOTE_HINT,
                "glyph": "☺",
            },
            {
                "title": "Add and Edit",
                "body": "Choose a profile to edit its name, picture and wallpaper. New profiles can be added when another viewer needs their own space.",
                "hint": "A / Enter opens the highlighted profile.",
                "glyph": "✎",
            },
            {
                "title": "Privacy and Settings",
                "body": "Profiles can have a PIN and their own service connections, weather city and saved settings.",
                "hint": "B / Escape goes back without changing anything.",
                "glyph": "⚿",
            },
        ],
    ),
    "apps.jellyfin.app": _tutorial(
        "apps.jellyfin.app", "Jellyfin", "Movies, shows and live TV", "▶", "#00A4DC",
        [
            {
                "title": "Welcome to Jellyfin",
                "body": "Browse a Jellyfin library and play movies, shows and other media from your own server.",
                "hint": REMOTE_HINT,
                "glyph": "▶",
            },
            {
                "title": "Browse Your Library",
                "body": "Use the server view to move through libraries, seasons and episodes. Highlight an item and press A to open it.",
                "hint": LIST_HINT,
                "glyph": "☰",
            },
            {
                "title": "Playback and Back",
                "body": "Start playback from the server interface. Back steps through the server's history before returning to middleTV.",
                "hint": "B / Escape steps back one page.",
                "glyph": "↩",
            },
            {
                "title": "Server Setup",
                "body": "Connect Jellyfin from Settings → Media Servers. Advanced diagnostics remain in Settings → Developer.",
                "hint": "Press Start to open Jellyfin.",
                "glyph": "✓",
            },
        ],
    ),
}


def get_tutorial(app_id):
    """Return tutorial content for an app module, or None when unsupported."""
    return TUTORIALS.get(app_id)


def all_tutorials():
    """Return every tutorial in catalogue order."""
    return list(TUTORIALS.values())

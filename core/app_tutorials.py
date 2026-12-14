"""Per-application onboarding content.

Interactive applications get distinct tutorials here; utility and meta screens
such as About and Settings go straight to the app. The content is deliberately
consumer-facing: what the app does, what can be done inside it, and how to
control it with a remote. API keys and implementation details stay in
Settings → Developer, never in these introductions.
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
    "apps.files.app": _tutorial(
        "apps.files.app", "Files", "Browse folders and open media", "▤", "#F5C86A",
        [
            {
                "title": "Welcome to Files",
                "body": "Explore folders, drives and saved network shares as large cards with a clear path bar, then open a file to see its details or play supported media.",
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
                "body": "Large status cards show machines visible to your existing Tailscale account. Highlight a device to open its details.",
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
    "apps.clock.app": _tutorial(
        "apps.clock.app", "Clock", "Time, timers and alarms", "◷", "#A78BFA",
        [
            {
                "title": "Welcome to Clock",
                "body": "Clock brings together a stopwatch, countdown timer and repeatable alarms in large TV-friendly panels.",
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
                "body": "Check current conditions and browse the upcoming seven-day forecast as large cards for a city you choose.",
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
                "body": "Explore live aircraft positions around a chosen location using large flight cards, a detail page and a map.",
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
                "body": "A couch-friendly video home with a featured video, wide shelves and a sidebar for Home, Search, Watch Later and Settings.",
                "hint": REMOTE_HINT,
                "glyph": "▶",
            },
            {
                "title": "Discover Videos",
                "body": "Open Search from the sidebar, type a video, channel or topic, then choose Search. Results appear in a shelf you can browse with left and right.",
                "hint": "A / Enter opens the highlighted result.",
                "glyph": "⌕",
            },
            {
                "title": "Watch and Control",
                "body": "Open a video for large artwork, channel and description. Play starts the embedded player; Stop returns to the details page.",
                "hint": "B / Escape stops the player and goes back.",
                "glyph": "⏸",
            },
            {
                "title": "Results and Details",
                "body": "Left and right move between cards; up and down change shelves. Your place in each shelf is remembered as you browse.",
                "hint": "The highlighted card has a bright focus border.",
                "glyph": "☰",
            },
            {
                "title": "Get Started",
                "body": "Preview shelves are ready immediately. Sign in from Settings when you want live search results, then come back and browse.",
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
                "body": "A couch-friendly music home with a featured playlist, wide shelves and a sidebar for Home, Search, Your Library and Settings.",
                "hint": REMOTE_HINT,
                "glyph": "♫",
            },
            {
                "title": "Discover Music",
                "body": "Open Search from the sidebar, type an artist, song or playlist name, then choose Search. Results appear in a shelf you can browse with left and right.",
                "hint": "A / Enter opens the highlighted result.",
                "glyph": "⌕",
            },
            {
                "title": "Your Library",
                "body": "Your Library groups playlists, albums and saved tracks into separate shelves. Moving up and down switches shelves and remembers where you were in each row.",
                "hint": "Left and right move between cards; up and down change shelves.",
                "glyph": "☰",
            },
            {
                "title": "Playback",
                "body": "Open an album or playlist for large artwork, details and tracks. Play or Shuffle starts a Spotify Connect device; Now Playing shows progress, transport controls, shuffle, repeat and the current device.",
                "hint": "Choose your playback device from Spotify Settings.",
                "glyph": "⏵",
            },
            {
                "title": "Get Started",
                "body": "Preview shelves are ready immediately. Sign in from Settings when you want your own music and choose a Spotify Connect device to play it on.",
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
                "body": "Type into the command field, choose Run or press Enter, and read the output below. Colored tools such as neofetch and fastfetch keep their colors; Clear empties the output area.",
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
    "apps.jellyfin.app": _tutorial(
        "apps.jellyfin.app", "Jellyfin", "Movies, shows and live TV", "▶", "#00A4DC",
        [
            {
                "title": "Welcome to Jellyfin",
                "body": "Browse your own Jellyfin libraries and play movies, shows, episodes and music in a native MiddleTV screen.",
                "hint": REMOTE_HINT,
                "glyph": "▶",
            },
            {
                "title": "Browse Your Library",
                "body": "Continue Watching, Recently Added and your libraries appear as large shelves. Open a library, then choose a season, episode or track.",
                "hint": LIST_HINT,
                "glyph": "☰",
            },
            {
                "title": "Playback and Back",
                "body": "Choose Play to stream from Jellyfin. Use left and right to seek, Space to pause and Back to return to the item or the previous shelf.",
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

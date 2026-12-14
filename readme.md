# middleTV

<<<<<<< HEAD

## THE TV OS for ANY os
(aka python)

## whats in the zip:
- the TV OS
- i kid you not, the prompt for the UI is: "ok claude add youtube (have saved logins here), yt music, spotify, your call apps, oh also make the jellyfin tile dynamic (if you have plex, it shows "plex" instead of jellyfin), uh also fix the weather app, make that native um, the clock should be like an 8 or 12 segment display, local file player, while loading any app, add custom facts from the following catagories: Transit, compTIA, homelabbing, general trivia, user set facts, and a random feature, also add an oobe with a user facing UI (e.g. "Install MiddleTV" (where the user sets everything up) and a dev UI (for me only, where i can set boot parameters and more) <- SPOILERS also make the app look like a 90s/80s recording studio like middleTV aesthetic okay so basically i want middleTV to look like 80s/90s professional audio equipment. think old recording studios, radio stations, TV broadcast control rooms, mixing consoles, rack-mounted equipment, etc. BUT ALSO think about an older car at night. you know how the A/C knobs, radio buttons, dashboard and instrument cluster all light up when it's dark? THAT. that's a huge part of what i want. i really like that aesthetic. The general idea the room is dark, but the equipment is illuminated. i want: dark charcoal/black backgrounds physical-looking buttons illuminated controls little green/amber/red status lights segmented digital displays VU meters rotary knobs sliders equipment labels small displays with warm illumination that old-school professional equipment look think about sitting in a recording studio at like 11pm with all the lights off and the mixing console is the only thing lighting up the room. or sitting in a 1990s car at night with the dashboard and A/C controls glowing. THAT is the vibe. Colors i don't want a bunch of random RGB colors everywhere. use: amber/orange for illuminated controls green for normal/working red for errors blue for information warm white for text and displays dark gray/black for basically everything else make the lighting subtle. i want the buttons to glow, not the entire screen. Controls make some controls LOOK like actual equipment. for example: rotary knobs illuminated square buttons switches sliders input selectors little status LEDs segmented displays VU meters not EVERYTHING needs to look like hardware, though. don't make the UI unnecessarily complicated. Applications make the apps follow the same aesthetic. Home: looks like a central control panel. Spotify / YouTube Music: looks like a playback console. Jellyfin/Plex: looks like a media control system. Weather: looks like some sort of meteorological monitoring equipment. Flight Radar: aviation/radar monitoring aesthetic. Clock: BIG illuminated segmented numbers. like an old digital clock or car dashboard. Files: practical, but still matches the equipment aesthetic. Settings: looks like configuring an actual piece of equipment. Developer Console: basically a broadcast engineering control panel. VERY IMPORTANT do NOT make this look like: a gaming PC cyberpunk a spaceship RGB gamer software generic futuristic dashboards modern minimalist glass UI i don't want neon everywhere. i don't want everything glowing blue and purple. i want it to look like actual 80s/90s equipment. also don't just put a black background behind normal buttons and call it a day. the actual controls, spacing, lighting, labels and displays need to match. Python implementation remember, middleTV is Python/Tkinter. use custom Canvas drawing where necessary for the segmented displays, knobs, illuminated buttons, meters, etc. don't rewrite the entire application just to change the appearance. work with the existing project. THE ACTUAL GOAL i want to open middleTV in a dark room and feel like i'm sitting in front of some 1990s recording/broadcast equipment. or sitting in an older car at night looking at the illuminated dashboard. dark surroundings, illuminated controls, little status lights, warm displays, segmented numbers. that's it. that's literally the aesthetic i want. " theres spoliers for v2!
- TLDR: it looks like a recording studio with no lights and max backlights/vu meters

Screenshots:
<img width="1280" height="720" alt="middletv-profiles-v2" src="https://github.com/user-attachments/assets/a4fd39e1-c7a5-4836-8335-6e3de04a69aa" />
<img width="1280" height="720" alt="middletv-home-v2" src="https://github.com/user-attachments/assets/a29bd413-3115-445a-94fc-103c6bde1af2" />
<img width="1280" height="720" alt="middletv-clock-v2" src="https://github.com/user-attachments/assets/dbd4acc2-5680-484f-a825-95bb8dfa1d1e" />


old UI for context:

<img width="1920" height="1080" alt="Screenshot 2026-08-23 at 19 07 33" src="https://github.com/user-attachments/assets/f3680b6b-60a3-4a59-90a3-5f964bf99932" />

=======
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
>>>>>>> origin/main

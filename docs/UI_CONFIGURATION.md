# UI Configurator and `you eye.json`

MiddleTV's UI Configurator saves its validated, portable configuration to
`config/you eye.json` (or the isolated configuration directory used by Live
Developer Mode). The file is read on home-screen construction. It is never
executed as code.

## Format

The current schema is version 1; the machine-readable definition is
[`ui-customization-v1.schema.json`](ui-customization-v1.schema.json).

- `theme`: `modern`, `aero`, or `terminal`
- `wallpaper`: a local image path; an absent or unavailable image falls back
  safely to the theme background
- `accent_color`: a six-digit RGB hex colour
- `home_tiles`: every installed app, in home-screen order, with visibility and
  supported tile sizing

`home_tiles` provides the supported home layout, component visibility, and
navigation order. Unknown apps, duplicate entries, bad types, malformed JSON,
and incompatible schema versions are rejected. If the document is missing or
invalid, MiddleTV retains its compatible persisted settings and defaults.

## Persistence and compatibility

Applying a configuration writes both `you eye.json` and the compatible
settings cache in `config.json`. This keeps existing services working while
making the explicit JSON document the source loaded by the UI engine. Future
schema versions should add a migration in `core/ui_customization.py`; do not
use `eval`, imports, command strings, or any other executable content in a UI
configuration.

Bundled wallpaper assets are in `/wallpapers`, outside individual app code.

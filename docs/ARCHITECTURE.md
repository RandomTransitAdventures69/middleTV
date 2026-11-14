# middleTVApp architecture (v1 foundations)

middleTVApp remains the existing Python/PySide6 application. The repository's
`main.py` owns Qt startup; `apps/` contains independently implemented screens;
`core/` contains shared services and persistence. App modules are selected by
the application catalog rather than by their display names.

## Application registry

`config/apps.json` is the built-in catalog and keeps its existing format. Each
entry must provide a unique `id` (older entries derive it from `module`), a
display `name`, and an importable `module`. `core/app_manager.py` validates
catalog identities and synchronizes built-in entries with SQLite. Duplicate
IDs or modules and attempts to launch unregistered modules raise a visible
registry error rather than silently presenting an empty catalog.

USB package manifests and automatic package execution are not implemented by
this foundation. Registration is an API for a later installer; it does not
watch removable drives or execute applications.

## SQLite database

The database is created at `$XDG_DATA_HOME/middletv/middletv.sqlite3` (or
`~/.local/share/middletv/middletv.sqlite3` when `XDG_DATA_HOME` is unset).
`MIDDLETV_DATA_DIR` can point at a shared data directory when another
middleTV component needs the same database. `core/database.py` owns
connections, transactions, JSON value encoding, and versioned schema
migrations. SQLite is part of Python's standard library; no additional
database package is required.

Migration 1 creates:

- users and profiles, including profile-local preferences and PIN hash fields
- scoped settings and the application registry
- media-server configuration with credential references (not stored secrets)
- per-profile wallpapers
- watch history and watchlists
- update history and device configuration

Repositories expose persistence operations for those records. Global configuration, settings, profiles, and media-server configuration are
persisted in SQLite and mirrored to their existing JSON files so the separate
customizer and older tooling remain compatible; external JSON edits are
detected and imported. PIN hashes and media-server credential references can
be stored, but authentication flows do not yet populate or verify them.

## Run and test

From the repository root, install the dependencies in `requirements.txt` if
needed, then run:

```sh
python3 main.py
```

Run the test suite with:

```sh
python3 -m unittest discover -s tests -v
```

"""Central SQLite persistence for MiddleTV application and user data."""

from __future__ import annotations

import json
import math
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Iterator


class DatabaseError(RuntimeError):
    """Raised when MiddleTV cannot safely read or update its database."""


class DuplicateApplicationError(DatabaseError):
    """Raised when an application ID or module is already registered."""


_MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (1, (
        """CREATE TABLE users (
            id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE profiles (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            picture TEXT NOT NULL DEFAULT '',
            wallpaper TEXT NOT NULL DEFAULT '',
            is_guest INTEGER NOT NULL DEFAULT 0 CHECK (is_guest IN (0, 1)),
            pin_hash TEXT NOT NULL DEFAULT '',
            preferences_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE settings (
            profile_id TEXT NOT NULL DEFAULT '',
            key TEXT NOT NULL,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (profile_id, key)
        )""",
        """CREATE TABLE applications (
            id TEXT PRIMARY KEY,
            module TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            version TEXT NOT NULL DEFAULT '1',
            source TEXT NOT NULL DEFAULT 'builtin',
            enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
            sort_order INTEGER NOT NULL DEFAULT 0,
            manifest_json TEXT NOT NULL DEFAULT '{}',
            installed_at TEXT NOT NULL
        )""",
        """CREATE TABLE media_servers (
            id TEXT PRIMARY KEY,
            profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            type TEXT NOT NULL CHECK (type IN ('jellyfin', 'plex')),
            url TEXT NOT NULL,
            credential_ref TEXT NOT NULL DEFAULT '',
            is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
            config_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE UNIQUE INDEX one_primary_media_server_per_profile
            ON media_servers(profile_id) WHERE is_primary = 1""",
        """CREATE TABLE wallpapers (
            id TEXT PRIMARY KEY,
            profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            path TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
            created_at TEXT NOT NULL,
            UNIQUE(profile_id, path)
        )""",
        """CREATE UNIQUE INDEX one_active_wallpaper_per_profile
            ON wallpapers(profile_id) WHERE is_active = 1""",
        """CREATE TABLE watch_history (
            profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            server_id TEXT NOT NULL,
            item_id TEXT NOT NULL,
            title TEXT NOT NULL,
            media_type TEXT NOT NULL,
            position_seconds REAL NOT NULL DEFAULT 0 CHECK (position_seconds >= 0),
            duration_seconds REAL NOT NULL DEFAULT 0 CHECK (duration_seconds >= 0),
            updated_at TEXT NOT NULL,
            PRIMARY KEY (profile_id, server_id, item_id)
        )""",
        """CREATE TABLE watchlists (
            profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            server_id TEXT NOT NULL,
            item_id TEXT NOT NULL,
            title TEXT NOT NULL,
            media_type TEXT NOT NULL,
            added_at TEXT NOT NULL,
            PRIMARY KEY (profile_id, server_id, item_id)
        )""",
        """CREATE TABLE update_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            package_manager TEXT NOT NULL,
            action TEXT NOT NULL,
            package TEXT NOT NULL,
            status TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE device_config (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX watch_history_recent ON watch_history(profile_id, updated_at DESC)",
        "CREATE INDEX watchlists_recent ON watchlists(profile_id, added_at DESC)",
    )),
)
_INITIALIZED_PATHS: set[Path] = set()
_INITIALIZATION_LOCK = RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encode(value: Any) -> str:
    try:
        return json.dumps(value, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise DatabaseError(f"Value cannot be stored as JSON: {error}") from error


def _decode(value: str) -> Any:
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError) as error:
        raise DatabaseError(f"Database contains invalid JSON: {error}") from error


class Database:
    """Connection-scoped SQLite repository with ordered schema migrations."""

    def __init__(self, path: str | Path | None = None):
        if path is not None:
            self.path = Path(path)
        else:
            shared_data = os.environ.get("MIDDLETV_DATA_DIR")
            if shared_data:
                data_dir = Path(shared_data).expanduser()
            else:
                data_home = Path(
                    os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")
                ).expanduser()
                data_dir = data_home / "middletv"
            self.path = data_dir / "middletv.sqlite3"

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        connection: sqlite3.Connection | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=10)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 10000")
            with connection:
                yield connection
        except sqlite3.Error as error:
            if connection is not None:
                connection.close()
            _INITIALIZED_PATHS.discard(self.path.expanduser().resolve())
            raise DatabaseError(f"SQLite operation failed: {error}") from error
        finally:
            if connection is not None:
                connection.close()

    def initialize(self) -> None:
        path_key = self.path.expanduser().resolve()
        if path_key in _INITIALIZED_PATHS and path_key.exists():
            return
        with _INITIALIZATION_LOCK:
            if path_key in _INITIALIZED_PATHS and path_key.exists():
                return
            with self.connection() as connection:
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS schema_migrations (
                        version INTEGER PRIMARY KEY,
                        applied_at TEXT NOT NULL
                    )"""
                )
                connection.execute("BEGIN IMMEDIATE")
                applied = {
                    row["version"]
                    for row in connection.execute("SELECT version FROM schema_migrations")
                }
                latest_supported = _MIGRATIONS[-1][0]
                if applied and max(applied) > latest_supported:
                    raise DatabaseError(
                        f"Database schema version {max(applied)} is newer than supported "
                        f"version {latest_supported}."
                    )
                for version, statements in _MIGRATIONS:
                    if version in applied:
                        continue
                    for statement in statements:
                        connection.execute(statement)
                    connection.execute(
                        "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                        (version, _now()),
                    )
                self._ensure_default_profile(connection)
            _INITIALIZED_PATHS.add(path_key)

    @staticmethod
    def _ensure_default_profile(connection: sqlite3.Connection) -> None:
        now = _now()
        connection.execute(
            "INSERT OR IGNORE INTO users(id, display_name, created_at) VALUES ('default', 'Default', ?)",
            (now,),
        )
        connection.execute(
            """INSERT OR IGNORE INTO profiles(
                id, user_id, name, created_at, updated_at
            ) VALUES ('default', 'default', 'Default', ?, ?)""",
            (now, now),
        )

    def set_setting(self, key: str, value: Any, profile_id: str = "") -> None:
        self.initialize()
        with self.connection() as connection:
            connection.execute(
                """INSERT INTO settings(profile_id, key, value_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(profile_id, key) DO UPDATE SET
                    value_json = excluded.value_json, updated_at = excluded.updated_at""",
                (profile_id, key, _encode(value), _now()),
            )

    def get_setting(self, key: str, default: Any = None, profile_id: str = "") -> Any:
        self.initialize()
        with self.connection() as connection:
            row = connection.execute(
                "SELECT value_json FROM settings WHERE profile_id = ? AND key = ?",
                (profile_id, key),
            ).fetchone()
        return _decode(row["value_json"]) if row else default

    def clear_profile_settings(self, profile_id: str) -> None:
        """Remove all settings stored for one profile (used by profile reset)."""
        self.initialize()
        with self.connection() as connection:
            connection.execute(
                "DELETE FROM settings WHERE profile_id = ?", (profile_id,)
            )

    def read_settings_document(
        self, scope: str,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        self.initialize()
        with self.connection() as connection:
            metadata = connection.execute(
                "SELECT value_json FROM device_config WHERE key = ?",
                (f"settings_document:{scope}",),
            ).fetchone()
            if metadata is None:
                return None, None
            rows = connection.execute(
                "SELECT key, value_json FROM settings WHERE profile_id = ?",
                (scope,),
            ).fetchall()
        return (
            {row["key"]: _decode(row["value_json"]) for row in rows},
            _decode(metadata["value_json"]),
        )

    def write_settings_document(
        self, scope: str, values: dict[str, Any], source_path: str, source_mtime_ns: int,
    ) -> None:
        self.initialize()
        now = _now()
        metadata = _encode({"path": source_path, "mtime_ns": source_mtime_ns})
        with self.connection() as connection:
            connection.execute("DELETE FROM settings WHERE profile_id = ?", (scope,))
            connection.executemany(
                """INSERT INTO settings(profile_id, key, value_json, updated_at)
                VALUES (?, ?, ?, ?)""",
                [
                    (scope, key, _encode(value), now)
                    for key, value in values.items()
                ],
            )
            connection.execute(
                """INSERT INTO device_config(key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json, updated_at = excluded.updated_at""",
                (f"settings_document:{scope}", metadata, now),
            )

    def register_application(self, app: dict[str, Any]) -> None:
        self.initialize()
        app_id = app.get("id")
        module = app.get("module")
        name = app.get("name")
        if not all(isinstance(value, str) and value.strip() for value in (app_id, module, name)):
            raise DatabaseError("An application requires non-empty id, module, and name strings.")
        now = _now()
        manifest = dict(app)
        try:
            with self.connection() as connection:
                existing = connection.execute(
                    "SELECT id, module FROM applications WHERE id = ? OR module = ?",
                    (app_id, module),
                ).fetchone()
                if existing and (existing["id"] != app_id or existing["module"] != module):
                    raise DuplicateApplicationError(
                        f"Application ID {app_id!r} or module {module!r} is already registered."
                    )
                connection.execute(
                    """INSERT INTO applications(
                        id, module, name, version, source, enabled, sort_order,
                        manifest_json, installed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        module = excluded.module, name = excluded.name,
                        version = excluded.version, source = excluded.source,
                        enabled = excluded.enabled, sort_order = excluded.sort_order,
                        manifest_json = excluded.manifest_json""",
                    (
                        app_id.strip(), module.strip(), name.strip(),
                        str(app.get("version", "1")), str(app.get("source", "builtin")),
                        int(bool(app.get("enabled", True))), int(app.get("sort_order", 0)),
                        _encode(manifest), now,
                    ),
                )
        except sqlite3.IntegrityError as error:
            raise DuplicateApplicationError(f"Application registration conflicts: {error}") from error

    def list_applications(self, enabled_only: bool = True) -> list[dict[str, Any]]:
        self.initialize()
        query = "SELECT * FROM applications"
        if enabled_only:
            query += " WHERE enabled = 1"
        query += " ORDER BY sort_order, name COLLATE NOCASE"
        with self.connection() as connection:
            rows = connection.execute(query).fetchall()
        apps = []
        for row in rows:
            app = _decode(row["manifest_json"])
            app.update({
                "id": row["id"], "module": row["module"], "name": row["name"],
                "version": row["version"], "source": row["source"],
                "enabled": bool(row["enabled"]), "sort_order": row["sort_order"],
            })
            apps.append(app)
        return apps

    def remove_application(self, app_id: str) -> bool:
        self.initialize()
        with self.connection() as connection:
            cursor = connection.execute("DELETE FROM applications WHERE id = ?", (app_id,))
        return cursor.rowcount > 0

    def upsert_profile(
        self, profile_id: str, name: str, *, user_id: str | None = None,
        picture: str = "", wallpaper: str = "", is_guest: bool = False,
        pin_hash: str = "", preferences: dict[str, Any] | None = None,
    ) -> None:
        self.initialize()
        user_id = user_id or profile_id
        now = _now()
        with self.connection() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO users(id, display_name, created_at) VALUES (?, ?, ?)",
                (user_id, name, now),
            )
            connection.execute(
                """INSERT INTO profiles(
                    id, user_id, name, picture, wallpaper, is_guest, pin_hash,
                    preferences_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET user_id = excluded.user_id,
                    name = excluded.name, picture = excluded.picture,
                    wallpaper = excluded.wallpaper, is_guest = excluded.is_guest,
                    pin_hash = excluded.pin_hash,
                    preferences_json = excluded.preferences_json,
                    updated_at = excluded.updated_at""",
                (
                    profile_id, user_id, name, picture, wallpaper, int(is_guest),
                    pin_hash, _encode(preferences or {}), now, now,
                ),
            )

    def list_profiles(self) -> list[dict[str, Any]]:
        self.initialize()
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM profiles ORDER BY name COLLATE NOCASE"
            ).fetchall()
        return [{
            "id": row["id"], "user_id": row["user_id"], "name": row["name"],
            "picture": row["picture"], "wallpaper": row["wallpaper"],
            "is_guest": bool(row["is_guest"]), "pin_hash": row["pin_hash"],
            "preferences": _decode(row["preferences_json"]),
        } for row in rows]

    def read_profile_document(
        self,
    ) -> tuple[dict[str, dict[str, Any]] | None, str | None, dict[str, Any] | None]:
        self.initialize()
        with self.connection() as connection:
            metadata = connection.execute(
                "SELECT value_json FROM device_config WHERE key = 'profile_document'",
            ).fetchone()
            if metadata is None:
                return None, None, None
            rows = connection.execute("SELECT * FROM profiles").fetchall()
            active = connection.execute(
                "SELECT value_json FROM device_config WHERE key = 'active_profile'",
            ).fetchone()
        profiles = {}
        for row in rows:
            profile = _decode(row["preferences_json"])
            profile.update({
                "name": row["name"], "picture": row["picture"],
                "wallpaper": row["wallpaper"], "is_guest": bool(row["is_guest"]),
            })
            if row["pin_hash"]:
                profile["pin_hash"] = row["pin_hash"]
            profiles[row["id"]] = profile
        active_id = _decode(active["value_json"]) if active else "default"
        return profiles, active_id, _decode(metadata["value_json"])

    def write_profile_document(
        self, profiles: dict[str, dict[str, Any]], active_id: str,
        source_path: str, source_mtime_ns: int,
    ) -> None:
        self.initialize()
        if not isinstance(profiles, dict) or not profiles:
            raise DatabaseError("At least one profile is required.")
        if "default" not in profiles:
            raise DatabaseError("The default profile cannot be removed.")
        if active_id not in profiles:
            active_id = "default"
        now = _now()
        with self.connection() as connection:
            existing_ids = {
                row["id"] for row in connection.execute("SELECT id FROM profiles")
            }
            for profile_id, profile in profiles.items():
                if (
                    not isinstance(profile_id, str)
                    or not profile_id.strip()
                    or not isinstance(profile, dict)
                    or not isinstance(profile.get("name", profile_id), str)
                ):
                    raise DatabaseError("A profile entry has an invalid ID, object, or name.")
                name = profile.get("name", profile_id).strip()
                if not name:
                    raise DatabaseError(f"Profile {profile_id!r} must have a non-empty name.")
                user_id = profile_id
                connection.execute(
                    """INSERT INTO users(id, display_name, created_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET display_name = excluded.display_name""",
                    (user_id, name, now),
                )
                preferences = {
                    key: value for key, value in profile.items()
                    if key not in {"name", "picture", "wallpaper", "is_guest", "pin_hash"}
                }
                connection.execute(
                    """INSERT INTO profiles(
                        id, user_id, name, picture, wallpaper, is_guest, pin_hash,
                        preferences_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET user_id = excluded.user_id,
                        name = excluded.name, picture = excluded.picture,
                        wallpaper = excluded.wallpaper, is_guest = excluded.is_guest,
                        pin_hash = excluded.pin_hash,
                        preferences_json = excluded.preferences_json,
                        updated_at = excluded.updated_at""",
                    (
                        profile_id, user_id, name, str(profile.get("picture") or ""),
                        str(profile.get("wallpaper") or ""), int(bool(profile.get("is_guest"))),
                        str(profile.get("pin_hash") or ""), _encode(preferences), now, now,
                    ),
                )
            for profile_id in existing_ids - set(profiles):
                if profile_id != "default":
                    connection.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
            connection.execute(
                "DELETE FROM users WHERE id NOT IN (SELECT user_id FROM profiles)"
            )
            for key, value in (
                ("active_profile", active_id),
                ("profile_document", {"path": source_path, "mtime_ns": source_mtime_ns}),
            ):
                connection.execute(
                    """INSERT INTO device_config(key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json, updated_at = excluded.updated_at""",
                    (key, _encode(value), now),
                )

    def upsert_media_server(
        self, server_id: str, name: str, server_type: str, url: str, *,
        profile_id: str = "default", credential_ref: str = "",
        is_primary: bool = False, config: dict[str, Any] | None = None,
    ) -> None:
        self.initialize()
        server_type = server_type.lower()
        if server_type not in {"jellyfin", "plex"}:
            raise DatabaseError("Media server type must be Jellyfin or Plex.")
        now = _now()
        with self.connection() as connection:
            if is_primary:
                connection.execute(
                    "UPDATE media_servers SET is_primary = 0 WHERE profile_id = ?",
                    (profile_id,),
                )
            connection.execute(
                """INSERT INTO media_servers(
                    id, profile_id, name, type, url, credential_ref, is_primary,
                    config_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET profile_id = excluded.profile_id,
                    name = excluded.name, type = excluded.type, url = excluded.url,
                    credential_ref = excluded.credential_ref,
                    is_primary = excluded.is_primary, config_json = excluded.config_json,
                    updated_at = excluded.updated_at""",
                (
                    server_id, profile_id, name, server_type, url, credential_ref,
                    int(is_primary), _encode(config or {}), now, now,
                ),
            )

    def list_media_servers(self, profile_id: str = "default") -> list[dict[str, Any]]:
        self.initialize()
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM media_servers WHERE profile_id = ? ORDER BY is_primary DESC, name",
                (profile_id,),
            ).fetchall()
        return [{
            "id": row["id"], "profile_id": row["profile_id"], "name": row["name"],
            "type": row["type"], "url": row["url"],
            "credential_ref": row["credential_ref"],
            "is_primary": bool(row["is_primary"]), "config": _decode(row["config_json"]),
        } for row in rows]

    def read_media_server_document(
        self, profile_id: str = "default",
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        self.initialize()
        metadata_key = f"media_server_document:{profile_id}"
        active_key = f"active_media_server:{profile_id}"
        with self.connection() as connection:
            metadata = connection.execute(
                "SELECT value_json FROM device_config WHERE key = ?", (metadata_key,),
            ).fetchone()
            if metadata is None:
                return None, None
            rows = connection.execute(
                "SELECT * FROM media_servers WHERE profile_id = ? ORDER BY name",
                (profile_id,),
            ).fetchall()
            active = connection.execute(
                "SELECT value_json FROM device_config WHERE key = ?", (active_key,),
            ).fetchone()
        servers = {}
        primary_id = ""
        for row in rows:
            server = _decode(row["config_json"])
            server.update({
                "name": row["name"], "type": row["type"], "url": row["url"],
            })
            if row["credential_ref"]:
                server["credential_ref"] = row["credential_ref"]
            servers[row["id"]] = server
            if row["is_primary"]:
                primary_id = row["id"]
        active_id = _decode(active["value_json"]) if active else ""
        return {
            "servers": servers,
            "active_server": active_id,
            "primary_server": primary_id or active_id,
        }, _decode(metadata["value_json"])

    def write_media_server_document(
        self, data: dict[str, Any], source_path: str, source_mtime_ns: int,
        profile_id: str = "default",
    ) -> None:
        self.initialize()
        now = _now()
        servers = data.get("servers", {})
        primary_id = data.get("primary_server") or data.get("active_server", "")
        try:
            with self.connection() as connection:
                connection.execute(
                    "UPDATE media_servers SET is_primary = 0 WHERE profile_id = ?",
                    (profile_id,),
                )
                existing_ids = {
                    row["id"] for row in connection.execute(
                        "SELECT id FROM media_servers WHERE profile_id = ?", (profile_id,),
                    )
                }
                for server_id, server in servers.items():
                    extras = {
                        key: value for key, value in server.items()
                        if key not in {"name", "type", "url", "credential_ref"}
                    }
                    connection.execute(
                        """INSERT INTO media_servers(
                            id, profile_id, name, type, url, credential_ref, is_primary,
                            config_json, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET profile_id = excluded.profile_id,
                            name = excluded.name, type = excluded.type, url = excluded.url,
                            credential_ref = excluded.credential_ref,
                            is_primary = excluded.is_primary,
                            config_json = excluded.config_json,
                            updated_at = excluded.updated_at""",
                        (
                            server_id, profile_id, server["name"], server["type"],
                            server["url"], server.get("credential_ref", ""),
                            int(server_id == primary_id), _encode(extras), now, now,
                        ),
                    )
                for server_id in existing_ids - set(servers):
                    connection.execute(
                        "DELETE FROM media_servers WHERE profile_id = ? AND id = ?",
                        (profile_id, server_id),
                    )
                for key, value in (
                    (f"active_media_server:{profile_id}", data.get("active_server", "")),
                    (
                        f"media_server_document:{profile_id}",
                        {"path": source_path, "mtime_ns": source_mtime_ns},
                    ),
                ):
                    connection.execute(
                        """INSERT INTO device_config(key, value_json, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(key) DO UPDATE SET
                            value_json = excluded.value_json, updated_at = excluded.updated_at""",
                        (key, _encode(value), now),
                    )
        except sqlite3.IntegrityError as error:
            raise DatabaseError(f"Media-server configuration conflicts: {error}") from error

    def set_wallpaper(
        self, wallpaper_id: str, name: str, path: str, *,
        profile_id: str = "default", active: bool = True,
    ) -> None:
        self.initialize()
        now = _now()
        with self.connection() as connection:
            if active:
                connection.execute(
                    "UPDATE wallpapers SET is_active = 0 WHERE profile_id = ?",
                    (profile_id,),
                )
            connection.execute(
                """INSERT INTO wallpapers(id, profile_id, name, path, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET profile_id = excluded.profile_id,
                    name = excluded.name, path = excluded.path, is_active = excluded.is_active""",
                (wallpaper_id, profile_id, name, path, int(active), now),
            )

    def list_wallpapers(self, profile_id: str = "default") -> list[dict[str, Any]]:
        self.initialize()
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM wallpapers WHERE profile_id = ? ORDER BY is_active DESC, name",
                (profile_id,),
            ).fetchall()
        return [{
            "id": row["id"], "profile_id": row["profile_id"], "name": row["name"],
            "path": row["path"], "is_active": bool(row["is_active"]),
        } for row in rows]

    def record_watch_progress(
        self, profile_id: str, server_id: str, item_id: str, title: str,
        media_type: str, position_seconds: float, duration_seconds: float,
    ) -> None:
        try:
            position_seconds = float(position_seconds)
            duration_seconds = float(duration_seconds)
        except (TypeError, ValueError) as error:
            raise DatabaseError("Playback position and duration must be numeric.") from error
        if (
            not math.isfinite(position_seconds)
            or not math.isfinite(duration_seconds)
            or position_seconds < 0
            or duration_seconds < 0
        ):
            raise DatabaseError("Playback position and duration must be finite and non-negative.")
        self.initialize()
        with self.connection() as connection:
            connection.execute(
                """INSERT INTO watch_history(
                    profile_id, server_id, item_id, title, media_type,
                    position_seconds, duration_seconds, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(profile_id, server_id, item_id) DO UPDATE SET
                    title = excluded.title, media_type = excluded.media_type,
                    position_seconds = excluded.position_seconds,
                    duration_seconds = excluded.duration_seconds,
                    updated_at = excluded.updated_at""",
                (
                    profile_id, server_id, item_id, title, media_type,
                    position_seconds, duration_seconds, _now(),
                ),
            )

    def continue_watching(self, profile_id: str = "default", limit: int = 20) -> list[dict[str, Any]]:
        self.initialize()
        with self.connection() as connection:
            rows = connection.execute(
                """SELECT * FROM watch_history WHERE profile_id = ?
                AND position_seconds > 0
                AND (duration_seconds = 0 OR position_seconds < duration_seconds * 0.95)
                ORDER BY updated_at DESC LIMIT ?""",
                (profile_id, max(1, int(limit))),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_watchlist_item(
        self, profile_id: str, server_id: str, item_id: str,
        title: str, media_type: str,
    ) -> None:
        self.initialize()
        with self.connection() as connection:
            connection.execute(
                """INSERT INTO watchlists(
                    profile_id, server_id, item_id, title, media_type, added_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(profile_id, server_id, item_id) DO UPDATE SET
                    title = excluded.title, media_type = excluded.media_type""",
                (profile_id, server_id, item_id, title, media_type, _now()),
            )

    def list_watchlist(self, profile_id: str = "default") -> list[dict[str, Any]]:
        self.initialize()
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM watchlists WHERE profile_id = ? ORDER BY added_at DESC",
                (profile_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def remove_watchlist_item(self, profile_id: str, server_id: str, item_id: str) -> bool:
        self.initialize()
        with self.connection() as connection:
            cursor = connection.execute(
                "DELETE FROM watchlists WHERE profile_id = ? AND server_id = ? AND item_id = ?",
                (profile_id, server_id, item_id),
            )
        return cursor.rowcount > 0

    def set_device_config(self, key: str, value: Any) -> None:
        self.initialize()
        with self.connection() as connection:
            connection.execute(
                """INSERT INTO device_config(key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json, updated_at = excluded.updated_at""",
                (key, _encode(value), _now()),
            )

    def get_device_config(self, key: str, default: Any = None) -> Any:
        self.initialize()
        with self.connection() as connection:
            row = connection.execute(
                "SELECT value_json FROM device_config WHERE key = ?", (key,),
            ).fetchone()
        return _decode(row["value_json"]) if row else default

    def record_update(
        self, package_manager: str, action: str, package: str,
        status: str, details: str = "",
    ) -> int:
        self.initialize()
        with self.connection() as connection:
            cursor = connection.execute(
                """INSERT INTO update_history(
                    package_manager, action, package, status, details, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)""",
                (package_manager, action, package, status, details, _now()),
            )
        return int(cursor.lastrowid)

    def list_update_history(self, limit: int = 100) -> list[dict[str, Any]]:
        self.initialize()
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT * FROM update_history ORDER BY id DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [dict(row) for row in rows]

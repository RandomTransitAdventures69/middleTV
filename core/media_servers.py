"""Validated, atomic persistence for configured Jellyfin and Plex servers."""

import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from core.config import CONFIG_DIR, save_json
from core.database import Database, DatabaseError


class MediaServerConfigError(ValueError):
    pass


def normalize_server_url(value):
    if not isinstance(value, str):
        raise MediaServerConfigError("The server URL must be text.")
    url = value.strip()
    if not url:
        raise MediaServerConfigError("Enter a server URL.")
    if "://" not in url:
        url = "http://" + url
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError as error:
        raise MediaServerConfigError(f"Invalid server URL: {error}") from error
    if parsed.scheme.lower() not in {"http", "https"} or not hostname or parsed.username or parsed.password:
        raise MediaServerConfigError("Use an HTTP(S) server URL without embedded credentials.")
    if any(char.isspace() for char in url):
        raise MediaServerConfigError("The server URL cannot contain spaces.")
    return urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path.rstrip("/"), parsed.query, ""))


def _validate(data):
    if not isinstance(data, dict) or not isinstance(data.get("servers", {}), dict):
        raise MediaServerConfigError("The media server configuration must contain a server map.")
    servers = {}
    for server_id, server in data.get("servers", {}).items():
        if not isinstance(server_id, str) or not isinstance(server, dict):
            raise MediaServerConfigError("A saved server entry is invalid.")
        name = server.get("name")
        kind = str(server.get("type", "")).lower()
        if not isinstance(name, str) or not name.strip() or kind not in {"jellyfin", "plex"}:
            raise MediaServerConfigError(f"Server {server_id!r} needs a name and a Jellyfin/Plex type.")
        credential_ref = server.get("credential_ref", "")
        if not isinstance(credential_ref, str):
            raise MediaServerConfigError(
                f"Server {server_id!r} has an invalid credential reference."
            )
        entry = dict(server)
        entry.update({
            "name": name.strip(),
            "type": kind,
            "url": normalize_server_url(server.get("url", "")),
            "credential_ref": credential_ref,
        })
        servers[server_id] = entry
    active = data.get("active_server", "")
    primary = data.get("primary_server", active)
    if not isinstance(active, str) or not isinstance(primary, str):
        raise MediaServerConfigError("Active and primary server IDs must be text.")
    if active and active not in servers:
        raise MediaServerConfigError("The active server does not exist in the saved server list.")
    if primary and primary not in servers:
        raise MediaServerConfigError("The primary server does not exist in the saved server list.")
    return {"servers": servers, "active_server": active, "primary_server": primary}


def load_media_servers(path=None):
    path = Path(path or CONFIG_DIR / "media_servers.json")
    use_database = path.resolve() == (CONFIG_DIR / "media_servers.json").resolve()
    database = Database() if use_database else None
    stored, source = (
        database.read_media_server_document() if database is not None else (None, None)
    )
    if not path.exists():
        if stored is not None and database is not None:
            data = _validate(stored)
            save_json(path, data)
            try:
                database.write_media_server_document(data, str(path), path.stat().st_mtime_ns)
            except DatabaseError as error:
                raise MediaServerConfigError(
                    f"Could not restore the saved media server configuration: {error}"
                ) from error
            return data
        return {"servers": {}, "active_server": "", "primary_server": ""}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        if stored is not None and database is not None:
            restored = _validate(stored)
            save_json(path, restored)
            try:
                database.write_media_server_document(
                    restored, str(path), path.stat().st_mtime_ns,
                )
            except DatabaseError as database_error:
                raise MediaServerConfigError(
                    f"Could not restore media server settings from SQLite: {database_error}"
                ) from database_error
            return restored
        raise MediaServerConfigError(f"Could not read the saved server configuration: {error}") from error
    validated = _validate(data)
    if database is None:
        return validated
    mtime_ns = path.stat().st_mtime_ns
    if (
        stored is not None
        and isinstance(source, dict)
        and source.get("path") == str(path)
        and source.get("mtime_ns") == mtime_ns
    ):
        return _validate(stored)
    try:
        database.write_media_server_document(validated, str(path), mtime_ns)
    except DatabaseError as error:
        raise MediaServerConfigError(
            f"Could not sync media server settings to SQLite: {error}"
        ) from error
    return validated


def save_media_servers(data, path=None):
    validated = _validate(data)
    target = Path(path or CONFIG_DIR / "media_servers.json")
    save_json(target, validated)
    if target.resolve() == (CONFIG_DIR / "media_servers.json").resolve():
        try:
            Database().write_media_server_document(
                validated, str(target), target.stat().st_mtime_ns,
            )
        except DatabaseError as error:
            raise MediaServerConfigError(
                f"Could not save media server settings to SQLite: {error}"
            ) from error
    return validated

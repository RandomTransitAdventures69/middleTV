"""Validated, atomic persistence for configured Jellyfin and Plex servers."""

import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from core.config import CONFIG_DIR, save_json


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
        servers[server_id] = {
            "name": name.strip(),
            "type": kind,
            "url": normalize_server_url(server.get("url", "")),
        }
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
    if not path.exists():
        return {"servers": {}, "active_server": "", "primary_server": ""}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise MediaServerConfigError(f"Could not read the saved server configuration: {error}") from error
    return _validate(data)


def save_media_servers(data, path=None):
    validated = _validate(data)
    if path is None:
        save_json(CONFIG_DIR / "media_servers.json", validated)
    else:
        save_json(path, validated)
    return validated

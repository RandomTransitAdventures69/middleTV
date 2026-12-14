"""Small, private credential store for Jellyfin access tokens.

Jellyfin returns a long-lived access token after a successful username/password
login.  MiddleTV never sends that token to widgets, logs, or the UI.  When an OS
keyring is available it is used; otherwise the token document is written with
owner-only permissions in the writable MiddleTV configuration directory.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path

try:  # pragma: no cover - depends on the host keyring backend
    import keyring
except Exception:  # pragma: no cover
    keyring = None

from core.config import CONFIG_DIR

logger = logging.getLogger(__name__)
KEYRING_SERVICE = "MiddleTV"
KEYRING_NAME = "jellyfin_tokens"


def _token_path() -> Path:
    return CONFIG_DIR / "jellyfin_tokens.json"


def device_id() -> str:
    """Return a stable device identifier without storing another secret."""
    return uuid.uuid5(uuid.NAMESPACE_URL, "middletv-jellyfin-tv").hex


def _valid_document(value) -> dict:
    if not isinstance(value, dict):
        return {"servers": {}}
    servers = value.get("servers")
    if not isinstance(servers, dict):
        servers = {}
    clean = {"servers": {}}
    stored_device = value.get("device_id")
    if isinstance(stored_device, str) and stored_device.strip():
        clean["device_id"] = stored_device.strip()
    for server_id, session in servers.items():
        if not isinstance(server_id, str) or not isinstance(session, dict):
            continue
        token = session.get("access_token")
        user_id = session.get("user_id")
        if not isinstance(token, str) or not token or not isinstance(user_id, str) or not user_id:
            continue
        clean["servers"][server_id] = {
            "access_token": token,
            "user_id": user_id,
            "user_name": str(session.get("user_name") or ""),
            "server_id": str(session.get("server_id") or ""),
        }
    return clean


def load_tokens(path=None) -> dict:
    # An explicit path is used by tests and portable installs; never mix that
    # document with the host keyring.
    if path is None and keyring is not None:
        try:
            raw = keyring.get_password(KEYRING_SERVICE, KEYRING_NAME)
            if raw:
                return _valid_document(json.loads(raw))
        except Exception as error:  # pragma: no cover - backend specific
            logger.debug("Could not read Jellyfin tokens from the keyring: %s", error)
    try:
        with open(path or _token_path(), "r", encoding="utf-8") as handle:
            return _valid_document(json.load(handle))
    except (OSError, json.JSONDecodeError):
        return {"servers": {}}


def save_tokens(data: dict, path=None) -> dict:
    document = _valid_document(data)
    document.setdefault("device_id", device_id())
    if path is None and keyring is not None:
        try:
            keyring.set_password(KEYRING_SERVICE, KEYRING_NAME, json.dumps(document))
            if _token_path().exists():
                _token_path().unlink()
            return document
        except Exception as error:  # pragma: no cover - backend specific
            logger.debug("Could not save Jellyfin tokens to the keyring: %s", error)
    target = Path(path or _token_path())
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return document


def session_for(server_id: str, path=None) -> dict:
    if not server_id:
        return {}
    session = load_tokens(path).get("servers", {}).get(server_id)
    return session if isinstance(session, dict) else {}


def store_session(server_id: str, token: str, user_id: str, user_name: str = "",
                  jellyfin_server_id: str = "", path=None) -> dict:
    if not server_id or not token or not user_id:
        raise ValueError("A server, access token and user are required.")
    document = load_tokens(path)
    document.setdefault("servers", {})[server_id] = {
        "access_token": str(token),
        "user_id": str(user_id),
        "user_name": str(user_name or ""),
        "server_id": str(jellyfin_server_id or ""),
    }
    return save_tokens(document, path)


def clear_session(server_id: str, path=None) -> dict:
    document = load_tokens(path)
    document.setdefault("servers", {}).pop(server_id, None)
    return save_tokens(document, path)

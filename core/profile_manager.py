"""Persistent profile storage, mirrored between JSON and SQLite."""

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
from pathlib import Path

from core.config import BASE_DIR, CONFIG_DIR, save_json
from core.database import Database, DatabaseError

logger = logging.getLogger(__name__)

DEFAULT_PROFILE_ID = "default"
GUEST_PROFILE_ID = "guest"
PROTECTED_PROFILE_IDS = (DEFAULT_PROFILE_ID, GUEST_PROFILE_ID)

PIN_ALGORITHM = "pbkdf2_sha256"
PIN_ITERATIONS = 120_000

# Service credentials that can be overridden for an individual profile.
SERVICE_OVERRIDE_KEYS = ("youtube_api_key", "spotify_client_id", "primary_media_server")


class ProfileManagerError(RuntimeError):
    pass


def hash_pin(pin):
    """Return a salted PBKDF2 hash for a PIN, or '' when no PIN is set."""
    value = str(pin or "").strip()
    if not value:
        return ""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", value.encode("utf-8"), salt, PIN_ITERATIONS)
    return f"{PIN_ALGORITHM}${PIN_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_pin(pin, stored):
    """Verify a PIN against a stored hash. Plaintext PINs are never persisted."""
    if not stored:
        return False
    value = str(pin or "").strip()
    if not value:
        return False
    try:
        algorithm, iterations, salt_hex, digest_hex = str(stored).split("$", 3)
        if algorithm != PIN_ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", value.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def profile_config(profile_id=None, *, manager=None, base=None):
    """Return configuration with the active profile's service overrides applied.

    ``core.api`` passes its own ``base`` so existing callers/tests that patch
    ``load_config`` keep working. A failure to read profiles never breaks an
    integration; the unmodified configuration is returned instead.
    """
    from core.config import load_config

    config = dict(base if base is not None else load_config())
    try:
        store = manager or ProfileManager()
        pid = profile_id or store.active_id()
        services = store.services(pid)
        for key in SERVICE_OVERRIDE_KEYS:
            value = services.get(key)
            if isinstance(value, str) and value:
                config[key] = value
    except Exception as error:  # profiles are a convenience, not a hard dependency
        logger.debug("Could not apply profile service overrides: %s", error)
    return config


class ProfileManager:
    def __init__(self, database=None, profile_file=None):
        self.file = Path(profile_file) if profile_file else CONFIG_DIR / "profiles.json"
        data_dir = os.environ.get("MIDDLETV_DATA_DIR")
        self.dir = Path(data_dir).expanduser() / "profiles" if data_dir else BASE_DIR / "profiles"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.database = database or Database()
        self.reload()

    def reload(self):
        try:
            self.data = self._load()
        except DatabaseError as error:
            raise ProfileManagerError(f"Could not load profile data: {error}") from error
        return self.data

    def _default_document(self):
        return {
            "active_profile": DEFAULT_PROFILE_ID,
            "last_profile": DEFAULT_PROFILE_ID,
            "profiles": {
                DEFAULT_PROFILE_ID: {"name": "Default", "picture": "", "wallpaper": ""},
                GUEST_PROFILE_ID: {
                    "name": "Guest", "picture": "", "wallpaper": "", "is_guest": True,
                },
            },
        }

    def _ensure_required(self, data):
        """Guarantee mandatory profiles and valid active/last IDs.

        Returns True when the document was changed so callers can persist it.
        """
        if not isinstance(data, dict) or not isinstance(data.get("profiles"), dict):
            raise ProfileManagerError("The profile file must contain a profiles object.")
        changed = False
        profiles = data["profiles"]
        if DEFAULT_PROFILE_ID not in profiles:
            profiles[DEFAULT_PROFILE_ID] = {"name": "Default", "picture": "", "wallpaper": ""}
            changed = True
        if GUEST_PROFILE_ID not in profiles:
            profiles[GUEST_PROFILE_ID] = {
                "name": "Guest", "picture": "", "wallpaper": "", "is_guest": True,
            }
            changed = True
        if (
            not isinstance(data.get("active_profile"), str)
            or data["active_profile"] not in profiles
        ):
            data["active_profile"] = DEFAULT_PROFILE_ID
            changed = True
        if (
            not isinstance(data.get("last_profile"), str)
            or data["last_profile"] not in profiles
        ):
            data["last_profile"] = data["active_profile"]
            changed = True
        return changed

    def _last_profile_from_database(self, profiles):
        try:
            value = self.database.get_device_config("last_profile", "")
        except DatabaseError:
            return ""
        return value if isinstance(value, str) and value in profiles else ""

    def _load(self):
        default = self._default_document()
        database_profiles, database_active, source = self.database.read_profile_document()

        if not self.file.exists() and database_profiles is not None:
            data = {
                "active_profile": database_active or DEFAULT_PROFILE_ID,
                "profiles": database_profiles,
            }
            data["last_profile"] = self._last_profile_from_database(profiles=database_profiles)
            self._ensure_required(data)
            self._write_legacy_file(data)
            self.database.write_profile_document(
                data["profiles"], data["active_profile"],
                str(self.file), self.file.stat().st_mtime_ns,
            )
            return data

        if not self.file.exists():
            data = default
            self._write_legacy_file(data)
        else:
            try:
                data = json.loads(self.file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                if database_profiles is None:
                    raise ProfileManagerError(f"Could not read {self.file}: {error}") from error
                data = {
                    "active_profile": database_active or DEFAULT_PROFILE_ID,
                    "profiles": database_profiles,
                }
                data["last_profile"] = self._last_profile_from_database(profiles=database_profiles)
                self._ensure_required(data)
                self._write_legacy_file(data)
                self.database.write_profile_document(
                    data["profiles"], data["active_profile"],
                    str(self.file), self.file.stat().st_mtime_ns,
                )
                return data

        self._ensure_required(data)
        stored_last = self._last_profile_from_database(profiles=data["profiles"])
        if stored_last:
            data["last_profile"] = stored_last
        mtime_ns = self.file.stat().st_mtime_ns
        if (
            database_profiles is not None
            and isinstance(source, dict)
            and source.get("path") == str(self.file)
            and source.get("mtime_ns") == mtime_ns
        ):
            # SQLite is the source of truth for profile fields; keep the
            # last-used profile from device_config rather than losing it.
            data = {
                "active_profile": database_active or DEFAULT_PROFILE_ID,
                "last_profile": stored_last or (database_active or DEFAULT_PROFILE_ID),
                "profiles": database_profiles,
            }
            if self._ensure_required(data):
                self._write_legacy_file(data)
                self.database.write_profile_document(
                    data["profiles"], data["active_profile"],
                    str(self.file), self.file.stat().st_mtime_ns,
                )
            return data
        try:
            self.database.write_profile_document(
                data["profiles"], data["active_profile"], str(self.file), mtime_ns,
            )
        except DatabaseError as error:
            raise ProfileManagerError(f"Could not save profiles to SQLite: {error}") from error
        return data

    def _save(self, data=None):
        if data is not None:
            self.data = data
        self._ensure_required(self.data)
        self._write_legacy_file(self.data)
        try:
            self.database.write_profile_document(
                self.data["profiles"], self.data["active_profile"],
                str(self.file), self.file.stat().st_mtime_ns,
            )
            self.database.set_device_config(
                "last_profile", self.data.get("last_profile", self.active_id())
            )
        except DatabaseError as error:
            raise ProfileManagerError(f"Could not save profiles to SQLite: {error}") from error

    def _write_legacy_file(self, data):
        save_json(self.file, data)

    # ---- reading ---------------------------------------------------------
    def profiles(self):
        return self.data.get("profiles", {})

    def active_id(self):
        aid = self.data.get("active_profile", DEFAULT_PROFILE_ID)
        if aid not in self.profiles():
            aid = DEFAULT_PROFILE_ID
        return aid

    def active(self):
        return self.profiles().get(
            self.active_id(), {"name": "Default", "picture": "", "wallpaper": ""}
        )

    def last_profile_id(self):
        pid = self.data.get("last_profile", "")
        return pid if pid in self.profiles() else self.active_id()

    def profile(self, profile_id):
        return self.profiles().get(profile_id, {})

    def display_name(self, profile_id):
        return self.profile(profile_id).get("name", profile_id)

    def is_guest(self, profile_id):
        return bool(self.profile(profile_id).get("is_guest", False))

    def has_pin(self, profile_id):
        return bool(self.profile(profile_id).get("pin_hash", ""))

    def verify_pin(self, profile_id, pin):
        return verify_pin(pin, self.profile(profile_id).get("pin_hash", ""))

    def picture_path(self, picture):
        if not picture:
            return self.dir / ""
        path = Path(picture)
        return path if path.is_absolute() else (self.dir / path)

    def settings(self, profile_id):
        values = self.profile(profile_id).get("settings", {})
        return dict(values) if isinstance(values, dict) else {}

    def get_profile_setting(self, profile_id, key, default=None):
        return self.settings(profile_id).get(key, default)

    def services(self, profile_id):
        values = self.profile(profile_id).get("services", {})
        return dict(values) if isinstance(values, dict) else {}

    def get_service(self, profile_id, key, default=""):
        return self.services(profile_id).get(key, default)

    def get_setting(self, profile_id, key, default=None):
        """Read a setting from the profile-scoped settings table."""
        try:
            return self.database.get_setting(key, default, profile_id=profile_id)
        except DatabaseError as error:
            logger.warning("Could not read setting %s for profile %s: %s", key, profile_id, error)
            return default

    def set_setting(self, profile_id, key, value):
        """Write a setting that is isolated to this profile."""
        self.database.set_setting(key, value, profile_id=profile_id)

    # ---- writing ---------------------------------------------------------
    def set_active(self, profile_id):
        if profile_id in self.profiles():
            self.data["active_profile"] = profile_id
            self.data["last_profile"] = profile_id
            self._save()
            return True
        return False

    def set_last_profile(self, profile_id):
        if profile_id in self.profiles():
            self.data["last_profile"] = profile_id
            self._save()
            return True
        return False

    def upsert(self, profile_id, payload):
        self.data.setdefault("profiles", {})[profile_id] = dict(payload)
        self._save()

    def update_profile(self, profile_id, **fields):
        profile = dict(self.profile(profile_id))
        profile.update(fields)
        self.upsert(profile_id, profile)
        return profile

    def set_pin(self, profile_id, pin):
        return self.update_profile(profile_id, pin_hash=hash_pin(pin))

    def clear_pin(self, profile_id):
        return self.update_profile(profile_id, pin_hash="")

    def set_profile_setting(self, profile_id, key, value):
        values = self.settings(profile_id)
        values[key] = value
        return self.update_profile(profile_id, settings=values)

    def set_service(self, profile_id, key, value):
        values = self.services(profile_id)
        values[key] = str(value or "")
        return self.update_profile(profile_id, services=values)

    def reset_profile_settings(self, profile_id):
        """Clear per-profile preferences without touching identity or PIN."""
        profile = dict(self.profile(profile_id))
        for key in ("settings", "services", "wallpaper"):
            profile.pop(key, None)
        self.upsert(profile_id, profile)
        try:
            self.database.clear_profile_settings(profile_id)
        except DatabaseError as error:
            logger.warning("Could not clear settings for profile %s: %s", profile_id, error)
        return profile

    def delete(self, profile_id):
        if profile_id in PROTECTED_PROFILE_IDS:
            return False
        profiles = self.profiles()
        if profile_id in profiles:
            del profiles[profile_id]
            if self.active_id() == profile_id:
                self.data["active_profile"] = DEFAULT_PROFILE_ID
            if self.data.get("last_profile") == profile_id:
                self.data["last_profile"] = self.data["active_profile"]
            self._save()
            return True
        return False

    def unique_profile_id(self, name):
        base = re.sub(r"[^a-z0-9]+", "_", str(name or "").strip().lower()).strip("_")
        base = base or "profile"
        pid = base
        suffix = 2
        while pid in self.profiles():
            pid = f"{base}_{suffix}"
            suffix += 1
        return pid

    def add_profile(self, profile_id, name, picture="", wallpaper="", **extra):
        payload = {"name": name, "picture": picture, "wallpaper": wallpaper}
        payload.update(extra)
        self.upsert(profile_id, payload)
        return payload

    def ensure_guest(self):
        """Recreate the Guest profile if it was removed by an older build."""
        if GUEST_PROFILE_ID not in self.profiles():
            self.add_profile(
                GUEST_PROFILE_ID, "Guest", is_guest=True,
            )
            return True
        return False

    # Compatibility aliases for existing code
    def get_profiles(self):
        return self.profiles()

    def get_active_id(self):
        return self.active_id()

    def set_active_profile(self, profile_id):
        return self.set_active(profile_id)

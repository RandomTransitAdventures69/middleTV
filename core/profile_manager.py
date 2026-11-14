import json
from pathlib import Path
from core.config import BASE_DIR, CONFIG_DIR, save_json
from core.database import Database, DatabaseError


class ProfileManagerError(RuntimeError):
    pass


class ProfileManager:
    def __init__(self, database=None, profile_file=None):
        self.file = Path(profile_file) if profile_file else CONFIG_DIR / "profiles.json"
        self.dir = BASE_DIR / "profiles"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.database = database or Database()
        self.reload()

    def reload(self):
        try:
            self.data = self._load()
        except DatabaseError as error:
            raise ProfileManagerError(f"Could not load profile data: {error}") from error
        return self.data

    def _load(self):
        default = {"active_profile": "default", "profiles": {"default": {"name": "Default", "picture": "", "wallpaper": ""}}}
        database_profiles, database_active, source = self.database.read_profile_document()
        if not self.file.exists() and database_profiles is not None:
            data = {
                "active_profile": database_active or "default",
                "profiles": database_profiles,
            }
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
                    "active_profile": database_active or "default",
                    "profiles": database_profiles,
                }
                self._write_legacy_file(data)
                self.database.write_profile_document(
                    data["profiles"], data["active_profile"],
                    str(self.file), self.file.stat().st_mtime_ns,
                )
                return data
        if not isinstance(data, dict) or not isinstance(data.get("profiles"), dict):
            raise ProfileManagerError("The profile file must contain a profiles object.")
        data.setdefault("active_profile", "default")
        if not isinstance(data["active_profile"], str):
            data["active_profile"] = "default"
        if "default" not in data["profiles"]:
            data["profiles"]["default"] = default["profiles"]["default"]
        if data["active_profile"] not in data["profiles"]:
            data["active_profile"] = "default"
        mtime_ns = self.file.stat().st_mtime_ns
        if (
            database_profiles is not None
            and isinstance(source, dict)
            and source.get("path") == str(self.file)
            and source.get("mtime_ns") == mtime_ns
        ):
            return {
                "active_profile": database_active or "default",
                "profiles": database_profiles,
            }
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
        if "default" not in self.data.get("profiles", {}):
            raise ProfileManagerError("The default profile cannot be removed.")
        if self.data.get("active_profile") not in self.data["profiles"]:
            self.data["active_profile"] = "default"
        self._write_legacy_file(self.data)
        try:
            self.database.write_profile_document(
                self.data["profiles"], self.data["active_profile"],
                str(self.file), self.file.stat().st_mtime_ns,
            )
        except DatabaseError as error:
            raise ProfileManagerError(f"Could not save profiles to SQLite: {error}") from error

    def _write_legacy_file(self, data):
        save_json(self.file, data)

    def profiles(self):
        return self.data.get("profiles", {})

    def active_id(self):
        aid = self.data.get("active_profile", "default")
        if aid not in self.profiles():
            aid = "default"
        return aid

    def active(self):
        return self.profiles().get(self.active_id(), {"name": "Default", "picture": "", "wallpaper": ""})

    def set_active(self, profile_id):
        if profile_id in self.profiles():
            self.data["active_profile"] = profile_id
            self._save()
            return True
        return False

    def picture_path(self, picture):
        if not picture:
            return self.dir / ""
        p = Path(picture)
        return p if p.is_absolute() else (self.dir / picture)

    def upsert(self, profile_id, payload):
        self.data.setdefault("profiles", {})[profile_id] = payload
        self._save()

    def delete(self, profile_id):
        if profile_id == "default":
            return False
        profiles = self.profiles()
        if profile_id in profiles:
            del profiles[profile_id]
            if self.active_id() == profile_id:
                self.data["active_profile"] = "default"
            self._save()
            return True
        return False


    # Compatibility aliases for existing code
    def get_profiles(self):
        return self.profiles()

    def get_active_id(self):
        return self.active_id()

    def set_active_profile(self, profile_id):
        return self.set_active(profile_id)

    def add_profile(self, profile_id, name, picture="", wallpaper=""):
        self.upsert(profile_id, {"name": name, "picture": picture, "wallpaper": wallpaper})

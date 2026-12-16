import importlib
import inspect
import json
import logging
from pathlib import Path
from typing import Any, Callable

from PySide6.QtWidgets import QWidget

from core.config import CONFIG_DIR, load_config
from core.database import Database, DatabaseError
from core.media_servers import MediaServerConfigError, load_media_servers
from core.tutorial import maybe_show_tutorial


class ApplicationRegistryError(RuntimeError):
    pass


logger = logging.getLogger(__name__)


class AppManager:
    def __init__(
        self, wallpaper_callback: Callable[[str], None] | None = None,
        profile_manager: Any = None, *, config_path: str | Path | None = None,
        database: Database | None = None,
    ):
        self.wallpaper_callback = wallpaper_callback
        self.profile_manager = profile_manager
        self.base = Path(__file__).resolve().parent.parent
        self.config_path = Path(config_path) if config_path else self.base / "config" / "apps.json"
        self.database = database or Database()
        self.reload()

    def reload(self) -> None:
        try:
            catalog = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ApplicationRegistryError(
                f"Could not load the application catalog at {self.config_path}: {error}"
            ) from error
        if not isinstance(catalog, list):
            raise ApplicationRegistryError("The application catalog must be a JSON array.")

        seen_ids = set()
        seen_modules = set()
        normalized_catalog = []
        for index, entry in enumerate(catalog):
            if not isinstance(entry, dict):
                raise ApplicationRegistryError(f"Catalog entry {index + 1} must be an object.")
            name = entry.get("name")
            module = entry.get("module")
            app_id = entry.get("id") or module
            if not isinstance(name, str) or not name.strip():
                raise ApplicationRegistryError(f"Catalog entry {index + 1} has no app name.")
            if not isinstance(module, str) or not module.strip():
                raise ApplicationRegistryError(f"Catalog entry {index + 1} has no app module.")
            if not isinstance(app_id, str) or not app_id.strip():
                raise ApplicationRegistryError(f"Catalog entry {index + 1} has no stable app ID.")
            name, module, app_id = name.strip(), module.strip(), app_id.strip()
            if app_id in seen_ids:
                raise ApplicationRegistryError(f"Duplicate application ID in catalog: {app_id}.")
            if module in seen_modules:
                raise ApplicationRegistryError(
                    f"Multiple home tiles target the same application module: {module}."
                )
            seen_ids.add(app_id)
            seen_modules.add(module)
            normalized_catalog.append({
                **entry,
                "id": app_id,
                "module": module,
                "name": name.strip(),
                "source": "builtin",
                "sort_order": index,
                "enabled": True,
            })

        try:
            self.database.initialize()
            for normalized in normalized_catalog:
                self.database.register_application(normalized)
            for app in self.database.list_applications(enabled_only=False):
                if app.get("source") == "builtin" and app["id"] not in seen_ids:
                    self.database.remove_application(app["id"])
        except DatabaseError as error:
            raise ApplicationRegistryError(f"Could not update the application registry: {error}") from error
        self.apps = self.database.list_applications()

    def _primary_media_server(self) -> dict[str, Any]:
        try:
            data = load_media_servers(CONFIG_DIR / "media_servers.json")
        except MediaServerConfigError as error:
            logger.warning("Cannot resolve the home media tile label: %s", error)
            return {}
        servers = data.get("servers", {})
        if not servers:
            return {}
        primary = data.get("primary_server") or data.get("active_server") or ""
        cfg = load_config()
        primary = cfg.get("primary_media_server") or primary
        server = servers.get(primary) or next(iter(servers.values()), {})
        return server if isinstance(server, dict) else {}

    def _media_label(self) -> str:
        server = self._primary_media_server()
        if not server:
            return "Media Server"
        kind = (server.get("type") or server.get("name") or "").lower()
        if "plex" in kind:
            return "Plex"
        if "jellyfin" in kind or server:
            return "Jellyfin"
        return "Media Server"

    def get_apps(self) -> list[dict[str, Any]]:
        apps = []
        for app in self.database.list_applications():
            item = dict(app)
            if item.get("dynamic_media"):
                item["name"] = self._media_label()
            apps.append(item)
        return apps

    def launch(self, module: str, **kwargs: Any) -> QWidget:
        registered_modules = {
            app["module"] for app in self.database.list_applications()
        }
        if module not in registered_modules:
            raise ApplicationRegistryError(f"Application module is not registered: {module}.")
        if (
            module == "apps.media_server.app"
            and str(self._primary_media_server().get("type", "")).lower() == "jellyfin"
        ):
            native_module = "apps.jellyfin.app"
            if native_module not in registered_modules:
                raise ApplicationRegistryError(
                    "The native Jellyfin application is not registered."
                )
            module = native_module
        app_module = importlib.import_module(module)
        args = {}
        if module == "apps.settings.app" and self.wallpaper_callback:
            args["wallpaper_callback"] = self.wallpaper_callback
        if self.profile_manager is not None:
            args["profile_manager"] = self.profile_manager
        args.update(kwargs)
        constructor = inspect.signature(app_module.App)
        accepts_kwargs = any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in constructor.parameters.values()
        )
        accepted = args if accepts_kwargs else {
            key: value for key, value in args.items() if key in constructor.parameters
        }
        window = app_module.App(**accepted)
        # A first launch shows that application's own short TV-style guide.
        # The real app is still opened immediately afterwards, whether the
        # guide was completed or skipped.
        maybe_show_tutorial(module)
        window.showFullScreen()
        return window

    def register_application(self, app: dict[str, Any]) -> None:
        if not isinstance(app, dict):
            raise ApplicationRegistryError("Application registration must be an object.")
        normalized = dict(app)
        normalized.setdefault("source", "usb")
        try:
            self.database.register_application(normalized)
        except DatabaseError as error:
            raise ApplicationRegistryError(f"Could not register application: {error}") from error

    def remove_application(self, app_id: str) -> bool:
        apps = {app["id"]: app for app in self.database.list_applications(enabled_only=False)}
        app = apps.get(app_id)
        if app is None:
            return False
        if app.get("source") == "builtin":
            raise ApplicationRegistryError("Built-in applications cannot be removed.")
        return self.database.remove_application(app_id)

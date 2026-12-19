import importlib
import inspect
import json
import logging
import sys
from pathlib import Path
from typing import Any, Callable

from PySide6.QtWidgets import QWidget

from core.config import CONFIG_DIR, load_config
from core.database import Database, DatabaseError
from core.media_servers import MediaServerConfigError, load_media_servers
from core.tutorial import maybe_show_tutorial


class ApplicationRegistryError(RuntimeError):
    pass


class ApplicationLaunchError(RuntimeError):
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
        self._running_windows: dict[str, Any] = {}
        self._external_processes: dict[str, Any] = {}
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
            self._validate_builtin_module(module)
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

    def _validate_builtin_module(self, module: str) -> None:
        parts = module.split(".")
        if len(parts) != 3 or parts[0] != "apps" or parts[2] != "app":
            raise ApplicationRegistryError(
                f"Application module must use the trusted apps.<app>.app format: {module}"
            )
        app_name = parts[1]
        if not app_name or not app_name.replace("_", "").isalnum():
            raise ApplicationRegistryError(f"Invalid application module name: {module}")
        if getattr(sys, "frozen", False):
            try:
                packaged_module = importlib.util.find_spec(module)
            except (ImportError, ModuleNotFoundError):
                packaged_module = None
            if packaged_module is None:
                raise ApplicationRegistryError(
                    f"Application module is missing or not explicitly installed: {module}"
                )
            return
        app_file = self.base / "apps" / app_name / "app.py"
        if not app_file.is_file():
            raise ApplicationRegistryError(
                f"Application module is missing or not explicitly installed: {module}"
            )

    def _registered_apps(self, enabled_only: bool = True) -> list[dict[str, Any]]:
        try:
            return self.database.list_applications(enabled_only=enabled_only)
        except DatabaseError as error:
            raise ApplicationRegistryError(
                f"Could not read the application registry: {error}"
            ) from error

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
        for app in self._registered_apps():
            item = dict(app)
            if item.get("dynamic_media"):
                item["name"] = self._media_label()
            apps.append(item)
        return apps

    def launch(self, module: str, **kwargs: Any) -> QWidget:
        registered_modules = {app["module"] for app in self._registered_apps()}
        if module not in registered_modules:
            raise ApplicationRegistryError(f"Application module is not registered: {module}.")
        self._validate_builtin_module(module)
        if (
            module == "apps.media_server.app"
            and str(self._primary_media_server().get("type", "")).lower() == "jellyfin"
        ):
            native_module = "apps.jellyfin.app"
            if native_module not in registered_modules:
                raise ApplicationRegistryError(
                    "The native Jellyfin application is not registered."
                )
            self._validate_builtin_module(native_module)
            module = native_module

        existing = self._running_windows.get(module)
        if existing is not None:
            try:
                existing.showFullScreen()
                raise_method = getattr(existing, "raise_", None)
                activate = getattr(existing, "activateWindow", None)
                if callable(raise_method):
                    raise_method()
                if callable(activate):
                    activate()
                return existing
            except Exception as error:
                logger.exception("Could not restore running application %s", module)
                self._running_windows.pop(module, None)
                raise ApplicationLaunchError(
                    f"Could not restore application {module}: {error}"
                ) from error

        try:
            app_module = importlib.import_module(module)
        except Exception as error:
            logger.exception("Could not import application %s", module)
            raise ApplicationLaunchError(
                f"Could not start application {module}: the module could not be loaded."
            ) from error
        if not hasattr(app_module, "App") or not callable(app_module.App):
            raise ApplicationLaunchError(
                f"Could not start application {module}: it does not expose an App entry point."
            )
        args = {}
        if module == "apps.settings.app" and self.wallpaper_callback:
            args["wallpaper_callback"] = self.wallpaper_callback
        if self.profile_manager is not None:
            args["profile_manager"] = self.profile_manager
        args.update(kwargs)
        try:
            constructor = inspect.signature(app_module.App)
            accepts_kwargs = any(
                parameter.kind == inspect.Parameter.VAR_KEYWORD
                for parameter in constructor.parameters.values()
            )
            accepted = args if accepts_kwargs else {
                key: value for key, value in args.items() if key in constructor.parameters
            }
            window = app_module.App(**accepted)
        except Exception as error:
            logger.exception("Could not initialize application %s", module)
            raise ApplicationLaunchError(
                f"Could not start application {module}: initialization failed."
            ) from error
        if not callable(getattr(window, "showFullScreen", None)):
            raise ApplicationLaunchError(
                f"Could not start application {module}: it did not create a showable window."
            )
        destroyed = getattr(window, "destroyed", None)
        if destroyed is not None and hasattr(destroyed, "connect"):
            destroyed.connect(lambda *_: self._running_windows.pop(module, None))
        self._running_windows[module] = window
        # A first launch shows that application's own short TV-style guide.
        # The real app is still opened immediately afterwards, whether the
        # guide was completed or skipped.
        try:
            maybe_show_tutorial(module)
            window.showFullScreen()
        except Exception as error:
            logger.exception("Could not show application %s", module)
            self._running_windows.pop(module, None)
            try:
                close = getattr(window, "close", None)
                if callable(close):
                    close()
            except Exception:
                logger.exception("Could not clean up application %s after launch failure", module)
            raise ApplicationLaunchError(
                f"Could not start application {module}: the window failed to open."
            ) from error
        return window

    def close_application(self, module: str) -> bool:
        window = self._running_windows.pop(module, None)
        if window is None:
            return False
        try:
            close = getattr(window, "close", None)
            if callable(close):
                close()
                return True
        except Exception:
            logger.exception("Could not close application %s", module)
        return False

    def close_all_except(self, keep_module: str | None = None) -> None:
        for module in list(self._running_windows):
            if module != keep_module:
                self.close_application(module)

    def track_external_process(self, key: str, process: Any) -> None:
        if key and process is not None:
            self._external_processes[key] = process

    def close_all_external(self) -> None:
        for key, process in list(self._external_processes.items()):
            try:
                poll = getattr(process, "poll", None)
                if callable(poll) and poll() is None:
                    terminate = getattr(process, "terminate", None)
                    if callable(terminate):
                        terminate()
            except Exception:
                logger.exception("Could not terminate external application %s", key)
            finally:
                self._external_processes.pop(key, None)

    def shutdown(self) -> None:
        self.close_all_except()
        self.close_all_external()

    def register_application(self, app: dict[str, Any]) -> None:
        if not isinstance(app, dict):
            raise ApplicationRegistryError("Application registration must be an object.")
        normalized = dict(app)
        normalized.setdefault("source", "usb")
        app_id = normalized.get("id") or normalized.get("module")
        module = normalized.get("module")
        name = normalized.get("name")
        if not isinstance(app_id, str) or not app_id.strip():
            raise ApplicationRegistryError("Application registration requires a stable app ID.")
        if not isinstance(module, str) or not module.strip():
            raise ApplicationRegistryError("Application registration requires an app module.")
        if not isinstance(name, str) or not name.strip():
            raise ApplicationRegistryError("Application registration requires an app name.")
        if "command" in normalized:
            raise ApplicationRegistryError(
                "External commands require an explicit trusted application manifest."
            )
        normalized["id"] = app_id.strip()
        normalized["module"] = module.strip()
        normalized["name"] = name.strip()
        self._validate_builtin_module(module.strip())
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

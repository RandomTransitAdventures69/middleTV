import os
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from core.app_manager import (
    AppManager,
    ApplicationLaunchError,
    ApplicationRegistryError,
)
from core.database import Database, DatabaseError, DuplicateApplicationError
from core.media_servers import load_media_servers, save_media_servers
from core.profile_manager import ProfileManager


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.database = Database(Path(self.temporary.name) / "middletv.sqlite3")

    def tearDown(self):
        self.temporary.cleanup()

    def test_migrations_are_idempotent_and_seed_default_profile(self):
        self.database.initialize()
        self.database.initialize()
        with self.database.connection() as connection:
            versions = connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()
            tables = {
                row["name"] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        self.assertEqual([row["version"] for row in versions], [1])
        self.assertTrue({
            "users", "profiles", "settings", "applications", "media_servers",
            "wallpapers", "watch_history", "watchlists", "update_history", "device_config",
        }.issubset(tables))
        self.assertEqual(self.database.list_profiles()[0]["id"], "default")

    def test_settings_profiles_media_servers_and_wallpapers_persist(self):
        self.database.set_setting("theme", "aero")
        self.database.set_setting("scale", 0.9, profile_id="guest")
        self.assertEqual(self.database.get_setting("theme"), "aero")
        self.assertEqual(self.database.get_setting("scale", profile_id="guest"), 0.9)
        self.assertEqual(self.database.get_setting("missing", "fallback"), "fallback")

        self.database.upsert_profile(
            "guest", "Guest", is_guest=True, preferences={"theme": "terminal"},
        )
        self.assertEqual(self.database.list_profiles()[1]["preferences"], {"theme": "terminal"})
        self.database.upsert_media_server("jellyfin-home", "Home", "jellyfin", "http://localhost:8096")
        self.database.upsert_media_server(
            "plex-home", "Plex", "plex", "http://localhost:32400", is_primary=True,
        )
        servers = self.database.list_media_servers()
        self.assertEqual([server["id"] for server in servers if server["is_primary"]], ["plex-home"])
        self.database.set_wallpaper("wall-1", "Blue", "/wallpapers/blue.jpg")
        self.database.set_wallpaper("wall-2", "Green", "/wallpapers/green.jpg")
        self.assertEqual(
            [wall["id"] for wall in self.database.list_wallpapers() if wall["is_active"]],
            ["wall-2"],
        )

    def test_watch_history_resume_and_watchlist_are_profile_scoped(self):
        self.database.upsert_profile("guest", "Guest", is_guest=True)
        self.database.record_watch_progress("default", "jellyfin", "item-1", "Film", "movie", 600, 3600)
        self.database.record_watch_progress("default", "jellyfin", "item-2", "Done", "movie", 3500, 3600)
        self.database.add_watchlist_item("default", "plex", "item-3", "Queue", "movie")
        self.assertEqual([item["item_id"] for item in self.database.continue_watching()], ["item-1"])
        self.assertEqual(self.database.continue_watching("guest"), [])
        self.assertEqual(self.database.list_watchlist()[0]["title"], "Queue")
        with self.assertRaisesRegex(DatabaseError, "finite and non-negative"):
            self.database.record_watch_progress(
                "default", "jellyfin", "bad", "Bad", "movie", float("inf"), 10,
            )

    def test_application_registry_rejects_duplicate_id_and_module(self):
        self.database.register_application({
            "id": "clock", "module": "apps.clock.app", "name": "Clock",
        })
        with self.assertRaises(DuplicateApplicationError):
            self.database.register_application({
                "id": "clock", "module": "apps.other.app", "name": "Other",
            })
        with self.assertRaises(DuplicateApplicationError):
            self.database.register_application({
                "id": "other", "module": "apps.clock.app", "name": "Other",
            })
        self.assertEqual([app["name"] for app in self.database.list_applications()], ["Clock"])
        self.database.set_device_config("cec_enabled", True)
        self.assertTrue(self.database.get_device_config("cec_enabled"))
        update_id = self.database.record_update("apt", "upgrade", "vlc", "success")
        self.assertEqual(self.database.list_update_history()[0]["id"], update_id)


class ConfigurationPersistenceTests(unittest.TestCase):
    def test_json_compatibility_is_mirrored_to_sqlite_and_external_edits_sync(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_dir = root / "config"
            config_dir.mkdir()
            config_file = config_dir / "config.json"
            config_file.write_text('{"ui_theme":"aero"}', encoding="utf-8")
            with (
                mock.patch("core.config.CONFIG_DIR", config_dir),
                mock.patch("core.ui_customization.CONFIG_DIR", config_dir),
                mock.patch.dict(os.environ, {"MIDDLETV_DATA_DIR": str(root / "data")}),
            ):
                from core.config import load_config, save_config

                self.assertEqual(load_config()["ui_theme"], "aero")
                database = Database()
                stored, source = database.read_settings_document("global_config")
                self.assertEqual(stored["ui_theme"], "aero")
                self.assertEqual(source["path"], str(config_file))

                config = load_config()
                config["accent_color"] = "#123456"
                save_config(config)
                self.assertEqual(database.read_settings_document("global_config")[0]["accent_color"], "#123456")

                config_file.write_text('{"ui_theme":"terminal"}', encoding="utf-8")
                stat = config_file.stat()
                os.utime(
                    config_file,
                    ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000),
                )
                self.assertEqual(load_config()["ui_theme"], "terminal")
                config_file.write_text("{", encoding="utf-8")
                self.assertEqual(load_config()["ui_theme"], "terminal")
                config_file.unlink()
                self.assertEqual(load_config()["ui_theme"], "terminal")

    def test_profiles_import_from_json_and_persist_to_database(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile_file = root / "profiles.json"
            profile_file.write_text(json.dumps({
                "active_profile": "guest",
                "profiles": {
                    "default": {"name": "Default", "picture": "", "wallpaper": ""},
                    "guest": {"name": "Guest", "picture": "", "wallpaper": ""},
                },
            }), encoding="utf-8")
            database = Database(root / "state.sqlite3")
            profiles = ProfileManager(database=database, profile_file=profile_file)
            self.assertEqual(profiles.active_id(), "guest")
            self.assertEqual(
                database.read_profile_document()[0]["guest"]["name"], "Guest",
            )
            profiles.add_profile("child", "Child", wallpaper="/wallpaper.jpg")
            profiles.set_active_profile("child")
            profile_file.write_text("{", encoding="utf-8")
            restored = ProfileManager(database=database, profile_file=profile_file)
            self.assertEqual(restored.active_id(), "child")
            self.assertEqual(restored.active()["wallpaper"], "/wallpaper.jpg")
            profile_file.unlink()
            restored = ProfileManager(database=database, profile_file=profile_file)
            self.assertEqual(restored.active_id(), "child")
            restored.delete("child")
            self.assertEqual(ProfileManager(database, profile_file).active_id(), "default")

    def test_media_server_settings_mirror_and_sync_with_sqlite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_dir = root / "config"
            config_dir.mkdir()
            path = config_dir / "media_servers.json"
            data = {
                "servers": {
                    "jellyfin": {
                        "name": "Living Room", "type": "jellyfin",
                        "url": "http://localhost:8096",
                    },
                },
                "active_server": "jellyfin",
                "primary_server": "jellyfin",
            }
            with (
                mock.patch("core.media_servers.CONFIG_DIR", config_dir),
                mock.patch.dict(os.environ, {"MIDDLETV_DATA_DIR": str(root / "data")}),
            ):
                save_media_servers(data)
                self.assertEqual(load_media_servers()["active_server"], "jellyfin")
                database_server = Database().list_media_servers()[0]
                self.assertEqual(database_server["name"], "Living Room")

                data["servers"]["jellyfin"]["name"] = "Updated Name"
                path.write_text(json.dumps(data), encoding="utf-8")
                stat = path.stat()
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
                self.assertEqual(load_media_servers()["servers"]["jellyfin"]["name"], "Updated Name")
                path.write_text("{", encoding="utf-8")
                self.assertEqual(load_media_servers()["servers"]["jellyfin"]["name"], "Updated Name")
                path.unlink()
                self.assertEqual(load_media_servers()["servers"]["jellyfin"]["name"], "Updated Name")


class AppManagerTests(unittest.TestCase):
    def test_existing_builtin_catalog_keeps_distinct_modules(self):
        repository_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            manager = AppManager(
                config_path=repository_root / "config" / "apps.json",
                database=Database(Path(directory) / "state.sqlite3"),
            )
            apps = manager.get_apps()
        modules = [app["module"] for app in apps]
        self.assertGreater(len(apps), 1)
        self.assertEqual(len(modules), len(set(modules)))
        self.assertEqual(len([app["id"] for app in apps]), len({app["id"] for app in apps}))

    def test_catalog_modules_are_registered_and_launch_routes_to_requested_app(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text(json.dumps([
                {"id": "clock", "name": "Clock", "module": "apps.clock.app"},
                {"id": "files", "name": "Files", "module": "apps.files.app"},
            ]), encoding="utf-8")
            database = Database(root / "state.sqlite3")
            manager = AppManager(config_path=catalog, database=database)

            class Window:
                def __init__(self, module):
                    self.module = module

                def showFullScreen(self):
                    pass

            with (
                mock.patch("core.app_manager.maybe_show_tutorial"),
                mock.patch(
                    "core.app_manager.importlib.import_module",
                    side_effect=lambda module: SimpleNamespace(
                        App=lambda: Window(module),
                    ),
                ) as import_module,
            ):
                clock = manager.launch("apps.clock.app")
                files = manager.launch("apps.files.app")
            self.assertEqual(
                import_module.call_args_list,
                [mock.call("apps.clock.app"), mock.call("apps.files.app")],
            )
            self.assertNotEqual(clock.module, files.module)

    def test_jellyfin_media_tile_launches_the_native_jellyfin_app(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text(json.dumps([
                {
                    "id": "media",
                    "name": "Jellyfin",
                    "module": "apps.media_server.app",
                    "dynamic_media": True,
                },
                {"id": "jellyfin", "name": "Jellyfin", "module": "apps.jellyfin.app"},
            ]), encoding="utf-8")
            manager = AppManager(
                config_path=catalog,
                database=Database(root / "state.sqlite3"),
            )

            class Window:
                def showFullScreen(self):
                    pass

            with (
                mock.patch(
                    "core.app_manager.load_media_servers",
                    return_value={
                        "servers": {"home": {"type": "jellyfin"}},
                        "primary_server": "home",
                    },
                ),
                mock.patch("core.app_manager.load_config", return_value={}),
                mock.patch("core.app_manager.maybe_show_tutorial"),
                mock.patch(
                    "core.app_manager.importlib.import_module",
                    return_value=SimpleNamespace(App=Window),
                ) as import_module,
            ):
                manager.launch("apps.media_server.app")

            import_module.assert_called_once_with("apps.jellyfin.app")

    def test_plex_media_tile_keeps_its_existing_app(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text(json.dumps([
                {"id": "media", "name": "Plex", "module": "apps.media_server.app"},
                {"id": "jellyfin", "name": "Jellyfin", "module": "apps.jellyfin.app"},
            ]), encoding="utf-8")
            manager = AppManager(
                config_path=catalog,
                database=Database(root / "state.sqlite3"),
            )

            class Window:
                def showFullScreen(self):
                    pass

            with (
                mock.patch(
                    "core.app_manager.load_media_servers",
                    return_value={
                        "servers": {"home": {"type": "plex"}},
                        "primary_server": "home",
                    },
                ),
                mock.patch("core.app_manager.load_config", return_value={}),
                mock.patch("core.app_manager.maybe_show_tutorial"),
                mock.patch(
                    "core.app_manager.importlib.import_module",
                    return_value=SimpleNamespace(App=Window),
                ) as import_module,
            ):
                manager.launch("apps.media_server.app")

            import_module.assert_called_once_with("apps.media_server.app")

    def test_duplicate_catalog_routes_fail_instead_of_creating_duplicate_tiles(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text(json.dumps([
                {"id": "clock", "name": "Clock", "module": "apps.clock.app"},
                {"id": "clock-copy", "name": "Clock Copy", "module": "apps.clock.app"},
            ]), encoding="utf-8")
            with self.assertRaisesRegex(ApplicationRegistryError, "same application module"):
                AppManager(config_path=catalog, database=Database(root / "state.sqlite3"))

    def test_unknown_module_is_not_launched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text("[]", encoding="utf-8")
            manager = AppManager(
                config_path=catalog, database=Database(root / "state.sqlite3"),
            )
            with self.assertRaisesRegex(ApplicationRegistryError, "not registered"):
                manager.launch("apps.unknown.app")

    def test_invalid_builtin_module_format_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text(json.dumps([
                {"id": "bad", "name": "Bad", "module": "../evil.app"},
            ]), encoding="utf-8")
            with self.assertRaisesRegex(ApplicationRegistryError, "trusted apps"):
                AppManager(config_path=catalog, database=Database(root / "state.sqlite3"))

    def test_packaged_builtin_module_is_validated_through_import_system(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text("[]", encoding="utf-8")
            manager = AppManager(
                config_path=catalog, database=Database(root / "state.sqlite3"),
            )
            with (
                mock.patch("core.app_manager.sys.frozen", True, create=True),
                mock.patch(
                    "core.app_manager.importlib.util.find_spec",
                    return_value=SimpleNamespace(),
                ) as find_spec,
            ):
                manager._validate_builtin_module("apps.about.app")
            find_spec.assert_called_once_with("apps.about.app")

    def test_failed_import_is_isolated_as_a_launch_error(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text(json.dumps([
                {"id": "clock", "name": "Clock", "module": "apps.clock.app"},
            ]), encoding="utf-8")
            manager = AppManager(config_path=catalog, database=Database(root / "state.sqlite3"))
            with mock.patch(
                "core.app_manager.importlib.import_module",
                side_effect=ImportError("broken dependency"),
            ):
                with self.assertRaisesRegex(ApplicationLaunchError, "module could not be loaded"):
                    manager.launch("apps.clock.app")
            self.assertEqual(manager._running_windows, {})

    def test_repeated_launch_reuses_the_running_window(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "apps.json"
            catalog.write_text(json.dumps([
                {"id": "clock", "name": "Clock", "module": "apps.clock.app"},
            ]), encoding="utf-8")
            manager = AppManager(config_path=catalog, database=Database(root / "state.sqlite3"))
            window = SimpleNamespace(
                showFullScreen=mock.Mock(),
                raise_=mock.Mock(),
                activateWindow=mock.Mock(),
            )

            with (
                mock.patch("core.app_manager.maybe_show_tutorial"),
                mock.patch(
                    "core.app_manager.importlib.import_module",
                    return_value=SimpleNamespace(App=lambda: window),
                ) as import_module,
            ):
                first = manager.launch("apps.clock.app")
                second = manager.launch("apps.clock.app")

            self.assertIs(first, window)
            self.assertIs(second, window)
            import_module.assert_called_once_with("apps.clock.app")


if __name__ == "__main__":
    unittest.main()

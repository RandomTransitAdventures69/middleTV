import mimetypes
import os
import platform
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDir, QProcess, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFileSystemModel, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QTreeView, QVBoxLayout,
)

from apps.base_app import BaseApp
from core.config import load_config, save_config
from core.media import VLCPlayer, is_media_source, probe_media_output
from core.network_shares import NetworkShareError, parse_smb_share
from core.storage import removable_volumes, unmount_command


START_PATH = Path.home()


class App(BaseApp):
    def __init__(self, wallpaper_callback=None):
        super().__init__("Files - MiddleTV")
        self.wallpaper_callback = wallpaper_callback
        self.current_path = START_PATH
        self.player = VLCPlayer()
        self.unmount_process = QProcess(self)
        self.unmount_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.unmount_process.finished.connect(self._unmount_finished)
        self.unmount_process.errorOccurred.connect(self._unmount_error)
        self._unmount_path = ""
        self.share_process = QProcess(self)
        self.share_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.share_process.finished.connect(self._share_mount_finished)
        self.share_process.errorOccurred.connect(self._share_mount_error)
        self.pending_share = None
        self._share_locate_generation = 0
        self._share_locate_timer = None
        self.volumes = []
        self._probe_path = ""
        self._pending_probe = ""
        self.probe_process = QProcess(self)
        self.probe_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.probe_process.finished.connect(self._media_probe_finished)
        self.probe_process.errorOccurred.connect(self._media_probe_error)
        self.model = QFileSystemModel(self)
        self.view = QTreeView()
        self.path_label = QLabel()
        self.detail_label = QLabel("Select a file to see its details.")
        self.drive_label = QLabel()
        self._build()
        self.apply_theme()
        self.refresh_volumes()
        self.volume_refresh_timer = QTimer(self)
        self.volume_refresh_timer.timeout.connect(self.refresh_volumes)
        self.volume_refresh_timer.start(15000)

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 22)
        root.setSpacing(12)
        header = QHBoxLayout()
        title = QLabel("Files")
        title.setStyleSheet("font-size: 36px; font-weight: 700;")
        self.path_label.setObjectName("muted")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.path_label)
        root.addLayout(header)

        locations = QHBoxLayout()
        self.location = QLineEdit()
        self.location.setPlaceholderText("Path, mounted network location, or folder")
        self.location.setText(str(self.current_path))
        self.location.returnPressed.connect(self.navigate_to_path)
        go = QPushButton("Go")
        browse = QPushButton("Browse…")
        shares = QPushButton("Network shares")
        self.volume_combo = QComboBox()
        self.volume_combo.setMinimumHeight(48)
        self.volume_combo.currentIndexChanged.connect(self._select_volume)
        go.clicked.connect(self.navigate_to_path)
        browse.clicked.connect(self.browse_folder)
        shares.clicked.connect(self.manage_network_shares)
        locations.addWidget(self.location, 1)
        locations.addWidget(go)
        locations.addWidget(browse)
        locations.addWidget(shares)
        root.addLayout(locations)

        removable = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search file names in this folder")
        self.search.returnPressed.connect(self.apply_search)
        search_button = QPushButton("Search")
        clear_search = QPushButton("Clear")
        search_button.clicked.connect(self.apply_search)
        clear_search.clicked.connect(self.clear_search)
        self.drive_label.setObjectName("muted")
        refresh_drives = QPushButton("Refresh drives")
        self.eject_button = QPushButton("Unmount")
        refresh_drives.clicked.connect(self.refresh_volumes)
        self.eject_button.clicked.connect(self.unmount_selected)
        removable.addWidget(self.search, 1)
        removable.addWidget(search_button)
        removable.addWidget(clear_search)
        removable.addWidget(self.drive_label, 1)
        removable.addWidget(refresh_drives)
        removable.addWidget(self.eject_button)
        root.addLayout(removable)

        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot)
        self.model.setRootPath(str(self.current_path))
        self.view.setModel(self.model)
        self.view.setRootIndex(self.model.index(str(self.current_path)))
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        for column in (1, 2, 3):
            self.view.setColumnHidden(column, True)
        self.view.doubleClicked.connect(self.open_item)
        self.view.selectionModel().currentChanged.connect(self.show_details)
        root.addWidget(self.view, 1)

        self.detail_label.setObjectName("muted")
        self.detail_label.setWordWrap(True)
        root.addWidget(self.detail_label)
        controls = QGridLayout()
        controls.setHorizontalSpacing(10)
        controls.setVerticalSpacing(8)
        buttons = [
            ("Up", self.go_up), ("Home", self.go_home), ("Open", self.open_selected),
            ("Play", self.play_selected), ("Pause", self.pause_playback),
            ("Stop", self.stop_playback), ("Stream URL", self.open_stream),
            ("Copy", self.copy_selected), ("Move", self.move_selected),
            ("Rename", self.rename_selected), ("Delete", self.delete_selected),
            ("Refresh", self.refresh),
        ]
        for index, (label, callback) in enumerate(buttons):
            button = QPushButton(label)
            button.setMinimumHeight(48)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(callback)
            controls.addWidget(button, index // 6, index % 6)
        root.addLayout(controls)
        locations.insertWidget(1, self.volume_combo)

    def set_directory(self, path):
        candidate = Path(path).expanduser()
        if not candidate.exists() or not candidate.is_dir():
            QMessageBox.warning(self, "Files", f"Folder is unavailable or inaccessible:\n{candidate}")
            return
        self.current_path = candidate.resolve()
        self.model.setRootPath(str(self.current_path))
        self.view.setRootIndex(self.model.index(str(self.current_path)))
        self.location.setText(str(self.current_path))
        self.path_label.setText(str(self.current_path))
        self.view.setFocus()
        self.show_drive_details()

    def navigate_to_path(self):
        self.set_directory(self.location.text())

    def browse_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Open folder", str(self.current_path))
        if path:
            self.set_directory(path)

    def manage_network_shares(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("SMB Network Shares")
        layout = QVBoxLayout(dialog)
        shares = QComboBox()
        shares.setMinimumHeight(50)

        def reload_shares():
            shares.clear()
            for entry in load_config().get("network_shares", []):
                if isinstance(entry, dict) and isinstance(entry.get("url"), str):
                    shares.addItem(entry.get("name") or entry["url"], entry["url"])

        def add_share():
            address, ok = QInputDialog.getText(
                dialog, "Add SMB share", "Address (smb://server/share):"
            )
            if not ok:
                return
            try:
                share = parse_smb_share(address)
            except NetworkShareError as error:
                QMessageBox.warning(dialog, "Invalid SMB share", str(error))
                return
            config = load_config()
            entries = config.get("network_shares", [])
            if not isinstance(entries, list):
                entries = []
            if any(isinstance(item, dict) and item.get("url") == share.url for item in entries):
                QMessageBox.information(dialog, "SMB Network Shares", "This share is already saved.")
                return
            entries.append({"name": share.share, "url": share.url})
            config["network_shares"] = entries
            try:
                save_config(config)
            except OSError as error:
                QMessageBox.warning(dialog, "SMB Network Shares", f"Could not save this share:\n\n{error}")
                return
            reload_shares()
            shares.setCurrentIndex(shares.count() - 1)

        connect = QPushButton("Connect")
        add = QPushButton("Add share")
        remove = QPushButton("Remove")
        back = QPushButton("Back")
        for button in (connect, add, remove, back):
            button.setMinimumHeight(50)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        connect.clicked.connect(lambda: self._connect_network_share(shares.currentData()))
        add.clicked.connect(add_share)
        back.clicked.connect(dialog.reject)

        def remove_share():
            url = shares.currentData()
            if not url:
                return
            config = load_config()
            config["network_shares"] = [
                entry for entry in config.get("network_shares", [])
                if not isinstance(entry, dict) or entry.get("url") != url
            ]
            try:
                save_config(config)
            except OSError as error:
                QMessageBox.warning(dialog, "SMB Network Shares", f"Could not remove this share:\n\n{error}")
                return
            reload_shares()

        remove.clicked.connect(remove_share)
        layout.addWidget(QLabel("Saved shares (passwords are managed by the host operating system)"))
        layout.addWidget(shares)
        buttons = QHBoxLayout()
        for button in (connect, add, remove, back):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        dialog.setStyleSheet(self.styleSheet())
        reload_shares()
        dialog.exec()

    def _connect_network_share(self, address):
        if not address:
            QMessageBox.information(self, "SMB Network Shares", "Save a network share first.")
            return
        try:
            self.pending_share = parse_smb_share(address)
        except NetworkShareError as error:
            QMessageBox.warning(self, "Invalid SMB share", str(error))
            return
        # Invalidate retries from any previous share search.
        self._share_locate_generation += 1
        if self._share_locate_timer is not None:
            self._share_locate_timer.stop()
            self._share_locate_timer = None
        system = platform.system()
        if system == "Windows":
            self.set_directory(self.pending_share.windows_path)
            return
        if system == "Linux":
            gio = shutil.which("gio")
            if gio:
                self.share_process.start(gio, ["mount", self.pending_share.url])
                return
        from PySide6.QtGui import QDesktopServices
        if not QDesktopServices.openUrl(QUrl(self.pending_share.url)):
            QMessageBox.warning(
                self, "SMB Network Shares",
                "The host could not open this SMB share. Install or configure its network-share handler.",
            )
            return
        self._locate_network_share(0, self._share_locate_generation)

    def _share_mount_finished(self, code, _status):
        if code:
            output = bytes(self.share_process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
            QMessageBox.warning(
                self, "SMB Network Shares",
                output or "The operating system could not mount this share. Check the address and credentials.",
            )
            return
        self._locate_network_share(0, self._share_locate_generation)

    def _share_mount_error(self, _error):
        QMessageBox.warning(
            self, "SMB Network Shares",
            "The host could not start its SMB mount helper. Check that the OS network-share tools are installed.",
        )

    def _locate_network_share(self, attempt, generation=None):
        if self.pending_share is None:
            return
        if generation is not None and generation != self._share_locate_generation:
            return
        system = platform.system()
        if system == "Windows":
            path = Path(self.pending_share.windows_path)
        elif system == "Darwin":
            path = Path("/Volumes") / self.pending_share.share.split("/")[0]
        else:
            path = Path(f"/run/user/{os.getuid()}/gvfs")
            if path.is_dir():
                match = next(
                    (
                        item for item in path.iterdir()
                        if item.name.lower().startswith(
                            f"smb-share:server={self.pending_share.host.lower()},share={self.pending_share.share.split('/')[0].lower()}"
                        )
                    ),
                    None,
                )
                if match is not None:
                    path = match
        if path.is_dir():
            self.set_directory(path)
            self.pending_share = None
            return
        if attempt < 5:
            self._share_locate_timer = QTimer(self)
            self._share_locate_timer.setSingleShot(True)
            self._share_locate_timer.timeout.connect(
                lambda: self._locate_network_share(attempt + 1, generation)
            )
            self._share_locate_timer.start(500)
            return
        QMessageBox.information(
            self, "SMB Network Shares",
            "The share was opened through the host OS, but its mounted folder was not found. "
            "Use the path field to browse the mounted share. MiddleTV does not store SMB passwords.",
        )
        self.pending_share = None

    def open_item(self, index):
        if not index.isValid():
            return
        path = Path(self.model.filePath(index))
        if path.is_dir():
            self.set_directory(path)
        else:
            self.open_file(path)

    def selected_path(self):
        index = self.view.currentIndex()
        if not index.isValid():
            return None
        return Path(self.model.filePath(index))

    def open_selected(self):
        path = self.selected_path()
        if not path:
            return
        if path.is_dir():
            self.set_directory(path)
        else:
            self.open_file(path)

    def open_file(self, path):
        if is_media_source(path) and self.player.executable:
            self.play_source(path)
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            explanation = "VLC is not installed and the host could not open this file." if is_media_source(path) else "No application could open this file."
            QMessageBox.warning(self, "Files", f"{explanation}\n\n{path}")

    def play_selected(self):
        path = self.selected_path()
        if path and not path.is_dir():
            self.play_source(path)
        elif not path:
            QMessageBox.information(self, "Files", "Select an audio, video, or M3U playlist first.")

    def open_stream(self):
        source, ok = QInputDialog.getText(self, "Play network stream", "Stream URL (HTTP, RTSP, RTMP, UDP):")
        if ok and source.strip():
            self.play_source(source.strip())

    def play_source(self, source):
        if not self.player.executable:
            QMessageBox.warning(self, "VLC playback", "VLC is not installed or was not found. Install VLC using the Application Store or open the file with a host application.")
            return
        try:
            self.player.play(source)
        except (OSError, RuntimeError, ValueError) as error:
            QMessageBox.warning(self, "VLC playback", str(error))
        else:
            self.detail_label.setText(f"Playing with VLC: {source}")

    def pause_playback(self):
        try:
            self.player.control("pause")
        except RuntimeError as error:
            QMessageBox.information(self, "VLC playback", str(error))

    def stop_playback(self):
        self.player.stop()

    def go_up(self):
        parent = self.current_path.parent
        if parent != self.current_path:
            self.set_directory(parent)

    def go_home(self):
        self.set_directory(Path.home())

    def apply_search(self):
        query = self.search.text().strip()
        if query:
            self.model.setNameFilters([f"*{query}*"])
            self.model.setNameFilterDisables(False)
        else:
            self.clear_search()

    def clear_search(self):
        self.search.clear()
        self.model.setNameFilters([])

    def show_details(self, current, _previous=None):
        if not current.isValid():
            return
        path = Path(self.model.filePath(current))
        try:
            self._pending_probe = ""
            stat = path.stat()
            if path.is_dir():
                details = f"Folder · modified {datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M')}"
            else:
                file_type = mimetypes.guess_type(path.name)[0] or path.suffix.lower().lstrip(".").upper() or "Unknown file"
                details = f"{file_type} · {stat.st_size:,} bytes · modified {datetime.fromtimestamp(stat.st_mtime).strftime('%Y-%m-%d %H:%M')}"
                if is_media_source(path):
                    self._pending_probe = str(path)
                    self._start_media_probe()
            self.detail_label.setText(f"{path.name or str(path)} — {details}")
        except OSError as error:
            self.detail_label.setText(f"Could not read file details: {error}")

    def _start_media_probe(self):
        if not self._pending_probe or self.probe_process.state() != QProcess.ProcessState.NotRunning:
            return
        executable = shutil.which("ffprobe")
        if not executable:
            self._pending_probe = ""
            return
        self._probe_path = self._pending_probe
        self._pending_probe = ""
        self.probe_process.start(executable, [
            "-v", "error", "-show_format", "-show_streams", "-of", "json", self._probe_path,
        ])

    def _media_probe_finished(self, _code, _status):
        details = probe_media_output(bytes(self.probe_process.readAllStandardOutput()).decode("utf-8", errors="replace"))
        if details and self.selected_path() == Path(self._probe_path):
            self.detail_label.setText(self.detail_label.text() + " · " + details)
        self._probe_path = ""
        self._start_media_probe()

    def _media_probe_error(self, _error):
        self._probe_path = ""
        self._pending_probe = ""

    def _destination(self, source, action):
        destination = QFileDialog.getExistingDirectory(self, f"{action} to folder", str(self.current_path))
        if not destination:
            return None, None
        target = Path(destination) / source.name
        if target == source or (source.is_dir() and not source.is_symlink() and source in target.parents):
            QMessageBox.information(self, "Files", "Choose a destination outside the selected item.")
            return None, None
        if not target.exists():
            return target, None
        answer = QMessageBox.question(
            self, f"Replace {target.name}?",
            f"The destination already exists:\n{target}\n\nReplace it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return None, None
        backup_dir = None
        try:
            backup_dir = Path(tempfile.mkdtemp(prefix=".middletv-replace-", dir=target.parent))
            target.rename(backup_dir / target.name)
        except OSError as error:
            if backup_dir is not None:
                shutil.rmtree(backup_dir, ignore_errors=True)
            QMessageBox.warning(self, "Files", f"Could not replace the destination:\n{error}")
            return None, None
        return target, backup_dir

    def _finish_replace(self, target, backup_dir, error=None):
        if backup_dir is None:
            return
        backup = backup_dir / target.name
        if error is None:
            shutil.rmtree(backup_dir, ignore_errors=True)
            return
        try:
            if target.exists() or target.is_symlink():
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            backup.rename(target)
        except OSError:
            QMessageBox.warning(
                self, "Files",
                f"Could not restore the previous {target.name} from {backup_dir}.",
            )
        else:
            shutil.rmtree(backup_dir, ignore_errors=True)

    def copy_selected(self):
        source = self.selected_path()
        if not source:
            return
        target, backup_dir = self._destination(source, "Copy")
        if target is None:
            return
        error = None
        try:
            if source.is_dir() and not source.is_symlink():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        except OSError as caught:
            error = caught
            QMessageBox.warning(self, "Copy file", f"Could not copy {source}:\n\n{caught}")
        self._finish_replace(target, backup_dir, error)
        self.refresh()

    def move_selected(self):
        source = self.selected_path()
        if not source:
            return
        target, backup_dir = self._destination(source, "Move")
        if target is None:
            return
        error = None
        try:
            shutil.move(str(source), str(target))
        except OSError as caught:
            error = caught
            QMessageBox.warning(self, "Move file", f"Could not move {source}:\n\n{caught}")
        self._finish_replace(target, backup_dir, error)
        self.refresh()

    def rename_selected(self):
        source = self.selected_path()
        if not source:
            return
        name, ok = QInputDialog.getText(self, "Rename", "New name:", text=source.name)
        if not ok or not name.strip():
            return
        try:
            target = source.with_name(name.strip())
        except ValueError as error:
            QMessageBox.warning(self, "Rename", f"Invalid file name:\n\n{error}")
            return
        if target.exists():
            QMessageBox.warning(self, "Rename", f"A file or folder named {target.name} already exists.")
            return
        try:
            source.rename(target)
        except OSError as error:
            QMessageBox.warning(self, "Rename", f"Could not rename {source}:\n\n{error}")
        self.refresh()

    def delete_selected(self):
        source = self.selected_path()
        if not source:
            return
        if QMessageBox.question(
            self, "Delete", f"Move this item to permanent deletion?\n\n{source}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            if source.is_dir() and not source.is_symlink():
                shutil.rmtree(source)
            else:
                source.unlink()
        except OSError as error:
            QMessageBox.warning(self, "Delete", f"Could not delete {source}:\n\n{error}")
        self.refresh()

    def refresh_volumes(self):
        previous = self.volumes
        volumes = removable_volumes()
        disconnected = next(
            (
                volume for volume in previous
                if self.current_path.is_relative_to(Path(volume.path))
                and not any(Path(item.path) == Path(volume.path) for item in volumes)
            ),
            None,
        )
        self.volumes = volumes
        if disconnected:
            self.current_path = Path.home()
            self.model.setRootPath(str(self.current_path))
            self.view.setRootIndex(self.model.index(str(self.current_path)))
            self.location.setText(str(self.current_path))
            self.path_label.setText(str(self.current_path))
            QMessageBox.warning(
                self, "Removable storage disconnected",
                f"The drive mounted at {disconnected.path} is no longer available.",
            )
        self.volume_combo.blockSignals(True)
        self.volume_combo.clear()
        self.volume_combo.addItem("USB storage…", "")
        for volume in self.volumes:
            free = f"{volume.bytes_available // (1024 ** 3)} GiB free" if volume.bytes_available >= 0 else "space unavailable"
            self.volume_combo.addItem(
                f"{volume.name} · {volume.filesystem or 'unknown filesystem'} · {free}",
                volume.path,
            )
        current_volume = next(
            (volume for volume in self.volumes if self.current_path == Path(volume.path) or self.current_path.is_relative_to(Path(volume.path))),
            None,
        )
        if current_volume:
            self.volume_combo.setCurrentIndex(self.volume_combo.findData(current_volume.path))
        else:
            self.volume_combo.setCurrentIndex(0)
        self.volume_combo.blockSignals(False)
        if not self.volumes:
            self.drive_label.setText("No mounted USB storage detected")
            self.eject_button.setEnabled(False)
            self.eject_button.setProperty("volumePath", "")
            return
        volume = self.volumes[self.volume_combo.currentIndex() - 1] if self.volume_combo.currentIndex() > 0 else None
        if volume:
            self.drive_label.setText(f"Mounted at {volume.path}")
            self.eject_button.setEnabled(unmount_command(volume.path) is not None)
            self.eject_button.setProperty("volumePath", volume.path)
        else:
            self.drive_label.setText(f"{len(self.volumes)} USB drive(s) mounted")
            self.eject_button.setEnabled(False)
            self.eject_button.setProperty("volumePath", "")

    def _select_volume(self, index):
        if index <= 0:
            return
        path = self.volume_combo.itemData(index)
        if path:
            self.set_directory(path)

    def show_drive_details(self):
        self.refresh_volumes()

    def unmount_selected(self):
        path = self.eject_button.property("volumePath")
        if not path:
            QMessageBox.information(self, "Removable storage", "Select a mounted removable drive to unmount.")
            return
        if QMessageBox.question(
            self, "Unmount drive", f"Unmount {path}? Files in use may prevent this operation.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        command = unmount_command(path)
        if not command:
            QMessageBox.information(self, "Removable storage", "Unmounting is not supported on this platform or requires unavailable system tools.")
            return
        self._unmount_path = path
        self.unmount_process.start(command[0], command[1:])

    def _unmount_error(self, _error):
        QMessageBox.warning(
            self, "Unmount drive",
            f"Could not start the unmount command: {self.unmount_process.errorString()}",
        )
        self.refresh_volumes()

    def _unmount_finished(self, code, _status):
        output = bytes(self.unmount_process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        if code:
            QMessageBox.warning(self, "Unmount drive", output or "The operating system could not unmount the drive.")
        else:
            unmounted = Path(self._unmount_path)
            if self.current_path == unmounted or unmounted in self.current_path.parents:
                self.set_directory(Path.home())
            QMessageBox.information(self, "Unmount drive", output or "Drive unmounted.")
        self._unmount_path = ""
        self.refresh_volumes()

    def refresh(self):
        self.model.setRootPath(str(self.current_path))
        self.view.setRootIndex(self.model.index(str(self.current_path)))
        self.path_label.setText(str(self.current_path))
        self.refresh_volumes()
        self.show_details(self.view.currentIndex())

    def handle_back(self):
        if self.current_path != Path.home():
            self.go_up()
            return True
        self.close()
        return True

    def closeEvent(self, event):
        self.player.stop()
        self.pending_share = None
        self._share_locate_generation += 1
        if self._share_locate_timer is not None:
            self._share_locate_timer.stop()
            self._share_locate_timer = None
        super().closeEvent(event)

import mimetypes
import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDir, QProcess, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFileSystemModel, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QMessageBox, QPushButton, QTreeView, QVBoxLayout,
)

from apps.base_app import BaseApp
from core.media import VLCPlayer, is_media_source, probe_media_output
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
        self.volume_combo = QComboBox()
        self.volume_combo.setMinimumHeight(48)
        self.volume_combo.currentIndexChanged.connect(self._select_volume)
        go.clicked.connect(self.navigate_to_path)
        browse.clicked.connect(self.browse_folder)
        locations.addWidget(self.location, 1)
        locations.addWidget(go)
        locations.addWidget(browse)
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
        controls = QHBoxLayout()
        buttons = [
            ("Up", self.go_up), ("Home", self.go_home), ("Open", self.open_selected),
            ("Play", self.play_selected), ("Pause", self.pause_playback),
            ("Stop", self.stop_playback), ("Stream URL", self.open_stream),
            ("Copy", self.copy_selected), ("Move", self.move_selected),
            ("Rename", self.rename_selected), ("Delete", self.delete_selected),
            ("Refresh", self.refresh),
        ]
        for label, callback in buttons:
            button = QPushButton(label)
            button.setMinimumHeight(48)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(callback)
            controls.addWidget(button)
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
            return None
        target = Path(destination) / source.name
        if target == source or (source.is_dir() and not source.is_symlink() and source in target.parents):
            QMessageBox.information(self, "Files", "Choose a destination outside the selected item.")
            return None
        if target.exists():
            answer = QMessageBox.question(
                self, f"Replace {target.name}?",
                f"The destination already exists:\n{target}\n\nReplace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return None
            try:
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            except OSError as error:
                QMessageBox.warning(self, "Files", f"Could not replace the destination:\n{error}")
                return None
        return target

    def copy_selected(self):
        source = self.selected_path()
        if not source:
            return
        target = self._destination(source, "Copy")
        if target is None:
            return
        try:
            if source.is_dir() and not source.is_symlink():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        except OSError as error:
            QMessageBox.warning(self, "Copy file", f"Could not copy {source}:\n\n{error}")
        self.refresh()

    def move_selected(self):
        source = self.selected_path()
        if not source:
            return
        target = self._destination(source, "Move")
        if target is None:
            return
        try:
            shutil.move(str(source), str(target))
        except OSError as error:
            QMessageBox.warning(self, "Move file", f"Could not move {source}:\n\n{error}")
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
        self.volume_combo.addItem("Removable storage…", "")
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
            self.drive_label.setText("No mounted removable drives detected")
            self.eject_button.setEnabled(False)
            self.eject_button.setProperty("volumePath", "")
            return
        volume = self.volumes[self.volume_combo.currentIndex() - 1] if self.volume_combo.currentIndex() > 0 else None
        if volume:
            self.drive_label.setText(f"Mounted at {volume.path}")
            self.eject_button.setEnabled(unmount_command(volume.path) is not None)
            self.eject_button.setProperty("volumePath", volume.path)
        else:
            self.drive_label.setText(f"{len(self.volumes)} removable drive(s) mounted")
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
        self.unmount_process.start(command[0], command[1:])

    def _unmount_finished(self, code, _status):
        output = bytes(self.unmount_process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        if code:
            QMessageBox.warning(self, "Unmount drive", output or "The operating system could not unmount the drive.")
        else:
            self.set_directory(Path.home())
            QMessageBox.information(self, "Unmount drive", output or "Drive unmounted.")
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
        super().closeEvent(event)

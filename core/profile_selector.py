"""TV-native profile picker used at startup and for profile switching.

This is a launcher component, not an application: it is never registered in
the app catalog and never appears as a home-screen tile or shortcut.
"""

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor, QPixmap, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from core.config import load_config, load_settings, save_settings
from core.dev_activation import ActivationCodeTracker, activation_input_is_blocked
from core.profile_manager import (
    GUEST_PROFILE_ID, ProfileManager, SERVICE_OVERRIDE_KEYS,
)
from core.theme import app_stylesheet, get_theme


def avatar_pixmap(manager, profile, size):
    """Return a square avatar pixmap, using an initial when no picture exists."""
    result = QPixmap(size, size)
    result.fill(Qt.transparent)
    picture = manager.picture_path(profile.get("picture", "")) if manager else None
    source = QPixmap(str(picture)) if picture is not None and picture.exists() else QPixmap()
    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addEllipse(0, 0, size, size)
    painter.setClipPath(path)
    if not source.isNull():
        side = min(source.width(), source.height())
        source = source.copy(
            (source.width() - side) // 2, (source.height() - side) // 2, side, side
        )
        painter.drawPixmap(
            0, 0, source.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        )
    else:
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
        painter.fillRect(result.rect(), QColor(theme["tile_hover"]))
        painter.setPen(QColor(theme["text"]))
        painter.drawText(result.rect(), Qt.AlignCenter, (profile.get("name", "?")[:1] or "?").upper())
    painter.end()
    return result


class PinDialog(QDialog):
    """Remote-friendly numeric PIN prompt with large, focusable keys."""

    MAX_LENGTH = 8

    def __init__(self, profile_name, parent=None):
        super().__init__(parent)
        self.setProperty("rootSurface", True)
        self.setWindowTitle(f"PIN for {profile_name}")
        self.pin = ""
        self.setModal(True)
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)

        title = QLabel(f"Enter the PIN for {profile_name}")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 28px; font-weight: 700;")
        layout.addWidget(title)

        self.display = QLabel("")
        self.display.setAlignment(Qt.AlignCenter)
        self.display.setMinimumHeight(56)
        self.display.setStyleSheet("font-size: 36px; letter-spacing: 8px;")
        layout.addWidget(self.display)

        keys = QGridLayout()
        keys.setSpacing(10)
        buttons = []
        for number in range(1, 10):
            button = QPushButton(str(number))
            buttons.append(button)
            button.clicked.connect(lambda checked=False, n=str(number): self._append(n))
        for index, button in enumerate(buttons):
            keys.addWidget(button, index // 3, index % 3)
        zero = QPushButton("0")
        zero.clicked.connect(lambda: self._append("0"))
        keys.addWidget(zero, 3, 1)
        clear = QPushButton("Clear")
        clear.clicked.connect(self._clear)
        keys.addWidget(clear, 3, 0)
        backspace = QPushButton("Backspace")
        backspace.clicked.connect(self._backspace)
        keys.addWidget(backspace, 3, 2)
        for button in self.findChildren(QPushButton):
            button.setMinimumSize(110, 68)
            button.setFocusPolicy(Qt.StrongFocus)
        layout.addLayout(keys)

        actions = QHBoxLayout()
        self.cancel_button = QPushButton("Back")
        self.cancel_button.clicked.connect(self.reject)
        self.ok_button = QPushButton("Continue")
        self.ok_button.setEnabled(False)
        self.ok_button.clicked.connect(self.accept)
        actions.addWidget(self.cancel_button)
        actions.addStretch(1)
        actions.addWidget(self.ok_button)
        layout.addLayout(actions)

        config = load_config()
        self.setStyleSheet(app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color")))
        self._update_display()

    def _update_display(self):
        self.display.setText("•" * len(self.pin))
        self.ok_button.setEnabled(bool(self.pin))

    def _append(self, digit):
        if len(self.pin) < self.MAX_LENGTH:
            self.pin += digit
            self._update_display()

    def _clear(self):
        self.pin = ""
        self._update_display()

    def _backspace(self):
        self.pin = self.pin[:-1]
        self._update_display()

    def handle_backspace(self):
        # The PIN pad owns Backspace; the global Back handler must not reject
        # this dialog while the user is correcting a digit.
        self._backspace()
        return True

    def keyPressEvent(self, event):
        key = event.key()
        if Qt.Key_0 <= key <= Qt.Key_9:
            self._append(chr(key))
            return
        if key in (Qt.Key_Backspace, Qt.Key_Delete):
            self._backspace()
            return
        if key in (Qt.Key_Enter, Qt.Key_Return) and self.pin:
            self.accept()
            return
        super().keyPressEvent(event)

    @classmethod
    def get_pin(cls, profile_name, parent=None):
        dialog = cls(profile_name, parent)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.pin or None


class ProfileEditorDialog(QDialog):
    """Create or edit a profile, including PIN, avatar and service overrides."""

    def __init__(self, manager, profile_id=None, parent=None):
        super().__init__(parent)
        self.setProperty("rootSurface", True)
        self.manager = manager
        self.profile_id = profile_id
        self.is_new = profile_id is None
        self.created_id = profile_id
        profile = dict(manager.profile(profile_id)) if profile_id else {}
        self.setWindowTitle("Add Profile" if self.is_new else "Edit Profile")
        self.setModal(True)
        self.setMinimumWidth(720)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 24)
        layout.setSpacing(12)

        title = QLabel("New profile" if self.is_new else f"Edit {profile.get('name', profile_id)}")
        title.setStyleSheet("font-size: 32px; font-weight: 700;")
        layout.addWidget(title)

        self.name = QLineEdit(profile.get("name", ""))
        self.name.setPlaceholderText("Profile name")
        self.name.setMinimumHeight(56)
        layout.addWidget(QLabel("Display name"))
        layout.addWidget(self.name)

        self.picture = profile.get("picture", "")
        self.wallpaper = profile.get("wallpaper", "")
        picture_row = QHBoxLayout()
        self.picture_label = QLabel(self.picture or "No picture selected")
        self.picture_label.setWordWrap(True)
        choose_picture = QPushButton("Choose picture")
        choose_picture.clicked.connect(self.choose_picture)
        picture_row.addWidget(self.picture_label, 1)
        picture_row.addWidget(choose_picture)
        layout.addLayout(picture_row)

        wallpaper_row = QHBoxLayout()
        self.wallpaper_label = QLabel(self.wallpaper or "Use system wallpaper")
        self.wallpaper_label.setWordWrap(True)
        choose_wallpaper = QPushButton("Choose wallpaper")
        choose_wallpaper.clicked.connect(self.choose_wallpaper)
        wallpaper_row.addWidget(self.wallpaper_label, 1)
        wallpaper_row.addWidget(choose_wallpaper)
        layout.addLayout(wallpaper_row)

        self.pin_input = QLineEdit()
        self.pin_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.pin_input.setPlaceholderText("Leave blank to keep the current PIN")
        self.pin_input.setMinimumHeight(56)
        layout.addWidget(QLabel("PIN (optional, up to 8 digits)"))
        layout.addWidget(self.pin_input)
        self.clear_pin = QCheckBox("Remove this profile's PIN")
        layout.addWidget(self.clear_pin)

        services = manager.services(profile_id) if profile_id else {}
        self.service_inputs = {}
        for key, label_text in (
            ("youtube_api_key", "YouTube Data API key (leave blank to use system setting)"),
            ("spotify_client_id", "Spotify Client ID (leave blank to use system setting)"),
            ("primary_media_server", "Primary media server ID (leave blank to use system setting)"),
        ):
            field = QLineEdit(str(services.get(key, "")))
            field.setEchoMode(QLineEdit.EchoMode.Password if "key" in key else QLineEdit.EchoMode.Normal)
            field.setPlaceholderText(label_text)
            field.setMinimumHeight(52)
            self.service_inputs[key] = field
            layout.addWidget(QLabel(label_text))
            layout.addWidget(field)

        weather = manager.get_setting(profile_id, "weather_location", "") if profile_id else ""
        self.weather = QLineEdit(str(weather))
        self.weather.setPlaceholderText("Weather city (optional, stored for this profile)")
        self.weather.setMinimumHeight(52)
        layout.addWidget(QLabel("Profile weather city"))
        layout.addWidget(self.weather)

        self.guest = QCheckBox("Guest profile (no personal settings kept between visits)")
        self.guest.setChecked(bool(profile.get("is_guest", False)))
        layout.addWidget(self.guest)

        actions = QHBoxLayout()
        save = QPushButton("Save")
        save.clicked.connect(self.save)
        back = QPushButton("Back")
        back.clicked.connect(self.reject)
        actions.addStretch(1)
        actions.addWidget(back)
        actions.addWidget(save)
        layout.addLayout(actions)

        config = load_config()
        self.setStyleSheet(app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color")))

    def choose_picture(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Profile Picture", "", "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if path:
            self.picture = path
            self.picture_label.setText(path)

    def choose_wallpaper(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Profile Wallpaper", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp)"
        )
        if path:
            self.wallpaper = path
            self.wallpaper_label.setText(path)

    def save(self):
        name = self.name.text().strip()
        if not name:
            QMessageBox.information(self, "Profiles", "Enter a display name for the profile.")
            return
        pid = self.profile_id or self.manager.unique_profile_id(name)
        self.created_id = pid
        payload = dict(self.manager.profile(pid)) if self.profile_id else {}
        payload.update({
            "name": name,
            "picture": self.picture,
            "wallpaper": self.wallpaper,
            "is_guest": self.guest.isChecked(),
        })
        if self.is_new:
            self.manager.add_profile(pid, name, self.picture, self.wallpaper)
            self.manager.upsert(pid, payload)
        else:
            self.manager.upsert(pid, payload)

        pin = self.pin_input.text().strip()
        if pin:
            if not pin.isdigit() or len(pin) > 8:
                QMessageBox.information(self, "Profiles", "Use up to 8 digits for the PIN.")
                return
            self.manager.set_pin(pid, pin)
        elif self.clear_pin.isChecked():
            self.manager.clear_pin(pid)

        for key in SERVICE_OVERRIDE_KEYS:
            value = self.service_inputs[key].text().strip()
            self.manager.set_service(pid, key, value)
        self.manager.set_setting(pid, "weather_location", self.weather.text().strip())
        self.accept()


class ProfileSelectorScreen(QWidget):
    """Full-screen profile picker shown before the launcher and on switch."""

    is_middletv_root = True
    profile_selected = Signal(str)
    developer_requested = Signal()

    def __init__(
        self, on_selected=None, profile_manager=None, *, on_cancel=None,
        startup=False, on_manage=None, on_developer_requested=None,
    ):
        super().__init__()
        self.on_selected = on_selected
        self.on_cancel = on_cancel
        self.on_manage = on_manage
        self.startup = startup
        if on_developer_requested is not None:
            self.developer_requested.connect(on_developer_requested)
        self._activation = ActivationCodeTracker(
            self.developer_requested.emit, parent=self,
        )
        self.manager = profile_manager or ProfileManager()
        self.remember = load_settings().get("remember_last_profile", True)
        self.selected_id = None
        self.cards = QGridLayout()
        self._card_buttons = {}
        self.setWindowTitle("Choose a profile - MiddleTV")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setProperty("rootSurface", True)
        self._build()
        self.refresh()
        self.installEventFilter(self)
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(64, 40, 64, 40)
        root.setSpacing(18)
        title = QLabel("Who's watching?")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 48px; font-weight: 700;")
        root.addWidget(title)
        subtitle = QLabel("Choose a profile to start MiddleTV.")
        subtitle.setObjectName("muted")
        subtitle.setAlignment(Qt.AlignCenter)
        root.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setLayout(self.cards)
        self.cards.setSpacing(22)
        self.cards.setAlignment(Qt.AlignCenter)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        actions = QHBoxLayout()
        actions.setSpacing(14)
        self.continue_button = QPushButton("Continue")
        self.continue_button.setMinimumHeight(60)
        self.continue_button.clicked.connect(self.continue_selected)
        add = QPushButton("Add Profile")
        add.setMinimumHeight(60)
        add.clicked.connect(self.add_profile)
        manage = QPushButton("Manage Profiles")
        manage.setMinimumHeight(60)
        manage.clicked.connect(self.manage_profiles)
        self.remember_box = QCheckBox("Remember last profile")
        self.remember_box.setChecked(self.remember)
        self.remember_box.setMinimumHeight(60)
        self.remember_box.stateChanged.connect(self._set_remember)
        actions.addWidget(self.continue_button)
        actions.addWidget(add)
        actions.addWidget(manage)
        actions.addWidget(self.remember_box)
        if not self.startup:
            back = QPushButton("Back")
            back.setMinimumHeight(60)
            back.clicked.connect(self._back)
            actions.addWidget(back)
        root.addLayout(actions)

        config = load_config()
        self.setStyleSheet(app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color")))

    def refresh(self):
        while self.cards.count():
            item = self.cards.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._card_buttons.clear()
        profiles = self.manager.get_profiles()
        columns = 4 if len(profiles) > 2 else max(1, len(profiles)) or 1
        preferred = self.manager.last_profile_id() if self.remember else self.manager.get_active_id()
        for index, (pid, profile) in enumerate(profiles.items()):
            card = self._card(pid, profile, preferred == pid)
            self.cards.addWidget(card, index // columns, index % columns)
            self._card_buttons[pid] = card
        first = self._card_buttons.get(preferred) or next(iter(self._card_buttons.values()), None)
        if first is not None:
            first.setFocus()

    def _card(self, profile_id, profile, is_last=False):
        button = QPushButton()
        button.setObjectName("profileCard")
        button.setMinimumSize(220, 290)
        button.setFocusPolicy(Qt.StrongFocus)
        layout = QVBoxLayout(button)
        layout.setContentsMargins(14, 20, 14, 20)
        layout.setSpacing(10)

        avatar = QLabel()
        avatar.setFixedSize(130, 130)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setPixmap(avatar_pixmap(self.manager, profile, 130))
        layout.addWidget(avatar, alignment=Qt.AlignCenter)

        name = QLabel(profile.get("name", profile_id))
        name.setAlignment(Qt.AlignCenter)
        name.setWordWrap(True)
        name.setStyleSheet("font-size: 22px; font-weight: 700;")
        layout.addWidget(name)

        badges = []
        if profile_id == self.manager.get_active_id():
            badges.append("Active")
        if profile.get("is_guest") or profile_id == GUEST_PROFILE_ID:
            badges.append("Guest")
        if self.manager.has_pin(profile_id):
            badges.append("PIN")
        if is_last:
            badges.append("Last used")
        badge = QLabel(" · ".join(badges))
        badge.setObjectName("muted")
        badge.setAlignment(Qt.AlignCenter)
        layout.addWidget(badge)
        # Bind per iteration; a plain lambda would always select the last card.
        button.clicked.connect(lambda checked=False, pid=profile_id: self.select_profile(pid))
        return button

    def _set_remember(self, state):
        self.remember = bool(state)
        settings = load_settings()
        settings["remember_last_profile"] = self.remember
        save_settings(settings)
        self.refresh()

    def select_profile(self, profile_id):
        if profile_id not in self.manager.get_profiles():
            return False
        if self.manager.has_pin(profile_id):
            pin = PinDialog.get_pin(
                self.manager.display_name(profile_id), self
            )
            if pin is None:
                return False
            if not self.manager.verify_pin(profile_id, pin):
                QMessageBox.warning(self, "PIN", "That PIN was not correct.")
                return False
        self.manager.set_active(profile_id)
        self.profile_selected.emit(profile_id)
        if self.on_selected:
            self.on_selected(profile_id)
        self.close()
        return True

    def continue_selected(self):
        pid = self.manager.last_profile_id() if self.remember else self.manager.get_active_id()
        if pid in self._card_buttons:
            self.select_profile(pid)
        elif self._card_buttons:
            self.select_profile(next(iter(self._card_buttons)))

    def add_profile(self):
        dialog = ProfileEditorDialog(self.manager, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def manage_profiles(self):
        if self.on_manage is not None:
            self.on_manage()
            return
        from apps.profiles.app import App as ProfilesApp

        self._manager_window = ProfilesApp(profile_manager=self.manager)
        self._manager_window.showFullScreen()

    def _back(self):
        if self.on_cancel:
            self.on_cancel()
        self.close()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.ChildAdded:
            child = event.child()
            if isinstance(child, QWidget):
                child.installEventFilter(self)
        elif event.type() == QEvent.KeyPress:
            if activation_input_is_blocked(obj):
                return False
            if self._activation.feed(event):
                return True
        return False

    def keyPressEvent(self, event):
        """Shift or remote code 1234 opens the hidden live-OS runtime."""
        if not activation_input_is_blocked() and self._activation.feed(event):
            return
        super().keyPressEvent(event)

    def handle_back(self):
        # Startup selection is mandatory; Back cannot skip it.
        if self.startup:
            return True
        self._back()
        return True

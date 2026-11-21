"""Remote-friendly profile management, opened from Settings (never a home tile)."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPushButton, QScrollArea, QVBoxLayout,
)

from apps.base_app import BaseApp
from core.profile_manager import GUEST_PROFILE_ID, ProfileManager
from core.profile_selector import ProfileEditorDialog, avatar_pixmap


class App(BaseApp):
    profile_changed = Signal(str)

    def __init__(self, profile_manager=None):
        super().__init__("Profile Management - MiddleTV")
        self.manager = profile_manager or ProfileManager()
        self.selected_id = self.manager.get_active_id()
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(48, 30, 48, 30)
        root.setSpacing(16)
        title = QLabel("Profile Management")
        title.setObjectName("appTitle")
        title.setStyleSheet("font-size: 42px; font-weight: 700;")
        root.addWidget(title)
        intro = QLabel("Choose a profile, then use the buttons below to change it.")
        intro.setObjectName("muted")
        root.addWidget(intro)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QFrame()
        self.cards = QHBoxLayout(body)
        self.cards.setSpacing(20)
        self.cards.setAlignment(Qt.AlignCenter)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        self.details = QLabel()
        self.details.setObjectName("panel")
        self.details.setWordWrap(True)
        self.details.setMinimumHeight(64)
        root.addWidget(self.details)

        first_row = QHBoxLayout()
        first_row.setSpacing(12)
        second_row = QHBoxLayout()
        second_row.setSpacing(12)
        actions = [
            ("Add Profile", self.add_profile, first_row),
            ("Edit Profile", self.edit_profile, first_row),
            ("Edit Picture", self.edit_picture, first_row),
            ("Set PIN", self.set_pin, first_row),
            ("Remove PIN", self.remove_pin, first_row),
            ("Reset Settings", self.reset_settings, second_row),
            ("Switch Profile", self.switch_profile, second_row),
            ("Delete Profile", self.delete_profile, second_row),
            ("Back", self.close, second_row),
        ]
        for label, handler, row in actions:
            button = QPushButton(label)
            button.setMinimumHeight(58)
            button.setFocusPolicy(Qt.StrongFocus)
            button.clicked.connect(handler)
            row.addWidget(button)
        root.addLayout(first_row)
        root.addLayout(second_row)

    def _safe_call(self, name, default, *args):
        handler = getattr(self.manager, name, None)
        if not callable(handler):
            return default
        try:
            return handler(*args)
        except Exception:
            return default

    def refresh(self):
        while self.cards.count():
            item = self.cards.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        profiles = self.manager.get_profiles()
        if self.selected_id not in profiles:
            self.selected_id = self.manager.get_active_id()
        for pid, profile in profiles.items():
            self.cards.addWidget(self._card(pid, profile))
        self._update_details()

    def _card(self, profile_id, profile):
        button = QPushButton()
        button.setObjectName("profileCard")
        button.setFixedSize(220, 290)
        button.setFocusPolicy(Qt.StrongFocus)
        button.setProperty("selected", profile_id == self.selected_id)
        layout = QVBoxLayout(button)
        layout.setContentsMargins(14, 18, 14, 18)
        layout.setSpacing(10)

        avatar = QLabel()
        avatar.setFixedSize(140, 140)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setPixmap(avatar_pixmap(self.manager, profile, 140))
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
        if self._safe_call("has_pin", False, profile_id):
            badges.append("PIN")
        badge = QLabel(" · ".join(badges))
        badge.setObjectName("muted")
        badge.setAlignment(Qt.AlignCenter)
        layout.addWidget(badge)
        # Bind profile_id per iteration so every card selects its own profile.
        button.clicked.connect(lambda checked=False, pid=profile_id: self.select_profile(pid))
        return button

    def _update_details(self):
        profiles = self.manager.get_profiles()
        profile = profiles.get(self.selected_id, {})
        if not profile:
            self.details.setText("No profile selected.")
            return
        state = []
        state.append("Active" if self.selected_id == self.manager.get_active_id() else "Not active")
        if profile.get("is_guest") or self.selected_id == GUEST_PROFILE_ID:
            state.append("Guest")
        state.append("PIN protected" if self._safe_call("has_pin", False, self.selected_id) else "No PIN")
        weather = self._safe_call("get_setting", "", self.selected_id, "weather_location", "")
        if weather:
            state.append(f"Weather: {weather}")
        self.details.setText(f"{profile.get('name', self.selected_id)} — " + " · ".join(state))

    def select_profile(self, profile_id):
        """Highlight a profile for management (card selection)."""
        if profile_id in self.manager.get_profiles():
            self.selected_id = profile_id
            self.refresh()

    def _require_selection(self):
        if self.selected_id in self.manager.get_profiles():
            return self.selected_id
        QMessageBox.information(self, "Profiles", "Choose a profile first.")
        return None

    def add_profile(self):
        dialog = ProfileEditorDialog(self.manager, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.selected_id = dialog.created_id or self.manager.get_active_id()
            self.refresh()

    def edit_profile(self):
        pid = self._require_selection()
        if pid is None:
            return
        dialog = ProfileEditorDialog(self.manager, profile_id=pid, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def edit_picture(self):
        pid = self._require_selection()
        if pid is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Profile Picture", "", "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if not path:
            return
        profile = dict(self.manager.get_profiles().get(pid, {}))
        profile["picture"] = path
        self.manager.upsert(pid, profile)
        self.refresh()

    def set_pin(self):
        pid = self._require_selection()
        if pid is None:
            return
        pin, ok = QInputDialog.getText(
            self, "Set PIN", "PIN (up to 8 digits, leave blank for none):",
        )
        if not ok:
            return
        pin = pin.strip()
        if pin and (not pin.isdigit() or len(pin) > 8):
            QMessageBox.information(self, "Profiles", "Use up to 8 digits for the PIN.")
            return
        if pin:
            self.manager.set_pin(pid, pin)
        else:
            self.manager.clear_pin(pid)
        self.refresh()

    def remove_pin(self):
        pid = self._require_selection()
        if pid is None:
            return
        self.manager.clear_pin(pid)
        self.refresh()

    def reset_settings(self):
        pid = self._require_selection()
        if pid is None:
            return
        answer = QMessageBox.question(
            self, "Reset profile settings",
            f"Reset wallpaper, service connections and saved settings for "
            f"'{self.manager.get_profiles()[pid].get('name', pid)}'? "
            "The name, picture and PIN are kept.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.manager.reset_profile_settings(pid)
            self.refresh()

    def switch_profile(self):
        pid = self._require_selection()
        if pid is None:
            return
        if self.manager.set_active(pid):
            self.profile_changed.emit(self.manager.active().get("name", pid))
            self.refresh()

    def delete_profile(self):
        pid = self._require_selection()
        if pid is None:
            return
        if not self._safe_call("delete", False, pid):
            QMessageBox.information(
                self, "Profiles", "The Default and Guest profiles cannot be deleted."
            )
            return
        self.selected_id = self.manager.get_active_id()
        self.refresh()

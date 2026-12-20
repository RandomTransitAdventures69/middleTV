"""TV-friendly feedback helpers.

Replaces desktop QMessageBox popups with non-blocking notifications for
informational messages and a themed in-app confirmation overlay for decisions.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.config import load_config
from core.notification_manager import show_notification
from core.theme import app_stylesheet, get_theme


def show_info(parent, title, message, duration=3500):
    show_notification(title, message, duration)
    return None


def show_warning(parent, title, message, duration=4500):
    show_notification(title, message, duration)
    return None


def show_error(parent, title, message, duration=5000):
    show_notification(title, message, duration)
    return None


class _ConfirmOverlay(QDialog):
    def __init__(self, parent, title, message, yes_text="Yes", no_text="No"):
        target = parent.window() if parent is not None and hasattr(parent, "window") else None
        super().__init__(target)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setModal(True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
        self.setStyleSheet(f"QDialog {{ background: rgba(0,0,0,160); }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(60, 60, 60, 60)
        outer.addStretch(1)
        card = QWidget()
        card.setStyleSheet(app_stylesheet(theme) + f"""
            QWidget {{ background: {theme['panel_strong']}; border: 2px solid {theme['focus']}; border-radius: {theme['radius']}px; }}
            QLabel#title {{ color: {theme['text']}; font-size: 30px; font-weight: 700; border: none; background: transparent; }}
            QLabel#message {{ color: {theme['muted']}; font-size: 20px; border: none; background: transparent; }}
        """)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(40, 36, 40, 32)
        layout.setSpacing(18)
        t = QLabel(title)
        t.setObjectName("title")
        t.setWordWrap(True)
        layout.addWidget(t)
        m = QLabel(message)
        m.setObjectName("message")
        m.setWordWrap(True)
        layout.addWidget(m)
        row = QHBoxLayout()
        row.addStretch(1)
        no = QPushButton(no_text)
        yes = QPushButton(yes_text)
        no.setMinimumHeight(56)
        yes.setMinimumHeight(56)
        no.setMinimumWidth(160)
        yes.setMinimumWidth(160)
        yes.setDefault(True)
        no.clicked.connect(self.reject)
        yes.clicked.connect(self.accept)
        row.addWidget(no)
        row.addWidget(yes)
        layout.addLayout(row)
        outer.addWidget(card, 0, Qt.AlignCenter)
        outer.addStretch(1)
        if target is not None and target.isVisible():
            self.setGeometry(target.geometry())
        else:
            self.resize(900, 500)


def ask_yes_no(parent, title, message, yes_text="Yes", no_text="No", default_no=True):
    dlg = _ConfirmOverlay(parent, title, message, yes_text=yes_text, no_text=no_text)
    return dlg.exec() == QDialog.DialogCode.Accepted

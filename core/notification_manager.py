
import logging

from PySide6.QtCore import (
    Qt,
    QTimer,
    QPropertyAnimation,
    QEasingCurve,
)
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QFrame,
    QPushButton,
)
from PySide6.QtWidgets import QApplication

from core.config import load_config, load_settings
from core.theme import get_theme


class Notification(QWidget):

    def __init__(
        self,
        title,
        message,
        parent=None,
        duration=3500,
    ):

        super().__init__(
            parent
        )

        self.duration = duration

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.Tool
        )

        self.setAttribute(
            Qt.WA_TranslucentBackground
        )
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self._fade_timer = QTimer(self)
        self._fade_timer.setSingleShot(True)
        self._fade_timer.timeout.connect(self.fade_out)
        self._opacity_animation = None

        self.setup_ui(
            title,
            message
        )


    def setup_ui(
        self,
        title,
        message
    ):

        outer = QVBoxLayout(
            self
        )

        outer.setContentsMargins(
            0,
            0,
            0,
            0
        )


        card = QFrame()

        card.setObjectName(
            "notificationCard"
        )


        theme = get_theme(
            load_config().get("ui_theme", "modern"),
            load_config().get("accent_color"),
        )
        card.setStyleSheet(
            f"""
            QFrame#notificationCard {{
                background-color: {theme['panel_strong']};
                border: 2px solid {theme['focus']};
                border-radius: {theme['radius']}px;
            }}
            QLabel#title {{
                color: {theme['text']};
                font-size: 21px;
                font-weight: bold;
                font-family: {theme['font'] or 'sans-serif'};
            }}
            QLabel#message {{
                color: {theme['muted']};
                font-size: 16px;
                font-family: {theme['font'] or 'sans-serif'};
            }}
            """
        )


        layout = QHBoxLayout(
            card
        )

        layout.setContentsMargins(
            22,
            18,
            22,
            18
        )

        layout.setSpacing(
            16
        )


        check = QLabel(
            "✓"
        )

        check.setStyleSheet(
            """
            QLabel {
                color: white;
                font-size: 28px;
                font-weight: bold;
            }
            """
        )


        text_layout = QVBoxLayout()

        text_layout.setSpacing(
            3
        )


        title_label = QLabel(
            title
        )

        title_label.setObjectName(
            "title"
        )


        message_label = QLabel(
            message
        )

        message_label.setObjectName(
            "message"
        )

        message_label.setWordWrap(
            True
        )


        text_layout.addWidget(
            title_label
        )

        text_layout.addWidget(
            message_label
        )

        self.dismiss_button = QPushButton("Dismiss")
        self.dismiss_button.clicked.connect(self.close)
        self.dismiss_button.setFocusPolicy(Qt.StrongFocus)
        text_layout.addWidget(self.dismiss_button, alignment=Qt.AlignRight)

        layout.addWidget(
            check
        )

        layout.addLayout(
            text_layout
        )


        outer.addWidget(
            card
        )


        self.setMinimumWidth(
            360
        )

        self.setMaximumWidth(
            520
        )

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Escape, Qt.Key_Back):
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def handle_back(self):
        self.close()
        return True

    def closeEvent(self, event):
        self._fade_timer.stop()
        if self._opacity_animation is not None:
            self._opacity_animation.stop()
            self._opacity_animation.deleteLater()
            self._opacity_animation = None
        super().closeEvent(event)

    def show_notification(self):

        self.adjustSize()

        self.fade_in()

        self.show()

        self._fade_timer.start(
            self.duration
        )


    def fade_in(self):

        self.setWindowOpacity(
            0.0
        )


        animation = QPropertyAnimation(
            self,
            b"windowOpacity"
        )
        self._opacity_animation = animation

        animation.setDuration(
            250
        )

        animation.setStartValue(
            0.0
        )

        animation.setEndValue(
            1.0
        )

        animation.setEasingCurve(
            QEasingCurve.OutCubic
        )

        animation.start(
            QPropertyAnimation.DeleteWhenStopped
        )


    def fade_out(self):

        if self._opacity_animation is not None:
            self._opacity_animation.stop()
            self._opacity_animation.deleteLater()
        animation = QPropertyAnimation(
            self,
            b"windowOpacity"
        )
        self._opacity_animation = animation

        animation.setDuration(
            350
        )

        animation.setStartValue(
            self.windowOpacity()
        )

        animation.setEndValue(
            0.0
        )

        animation.setEasingCurve(
            QEasingCurve.InCubic
        )

        animation.finished.connect(
            self.close
        )

        animation.start(
            QPropertyAnimation.DeleteWhenStopped
        )


class NotificationManager:

    def __init__(
        self,
        parent
    ):

        self.parent = parent

        self.notifications = []


    def show(
        self,
        title,
        message,
        duration=3500
    ):
        if not load_settings().get("notifications_enabled", True):
            return None

        notification = Notification(
            title,
            message,
            self.parent,
            duration
        )


        self.notifications.append(
            notification
        )


        notification.destroyed.connect(
            lambda: self.remove(
                notification
            )
        )


        self.position_notifications()

        notification.show_notification()
        return notification


    def remove(
        self,
        notification
    ):

        if notification in self.notifications:

            self.notifications.remove(
                notification
            )

        self.position_notifications()


    def position_notifications(self):

        margin = 30
        spacing = 12

        y = margin


        for notification in self.notifications:

            if not notification.isVisible():

                continue


            notification.adjustSize()


            x = (
                self.parent.width()
                - notification.width()
                - margin
            )


            notification.move(
                x,
                y
            )


            y += (
                notification.height()
                + spacing
            )


    def wallpaper_changed(self):

        self.show(
            "Wallpaper updated",
            "Your new wallpaper is now active."
        )


    def profile_saved(self):

        self.show(
            "Profile picture saved",
            "Your profile picture has been updated."
        )


    def settings_saved(self):

        self.show(
            "Settings saved",
            "Your changes have been applied."
        )


    def error(
        self,
        message
    ):

        self.show(
            "Something went wrong",
            message,
            5000
        )


def show_notification(title, message, duration=3500):
    app = QApplication.instance()
    manager = getattr(app, "_notification_manager", None) if app else None
    if manager is None:
        logging.getLogger(__name__).warning("Notification unavailable: %s: %s", title, message)
        return None
    return manager.show(title, message, duration)

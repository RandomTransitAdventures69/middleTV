"""Reusable TV-style application onboarding framework.

Tutorial content lives in :mod:`core.app_tutorials`; this module owns the
persistent seen/completed state and the shared full-screen presentation. Every
installed application uses this same player, but each application supplies its
own slides, artwork accent and remote-friendly guidance.
"""

from dataclasses import dataclass, field
from typing import List, Optional

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QDialog, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
    QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from core.config import CONFIG_DIR, load_config, load_json, save_json
from core.theme import app_stylesheet, get_theme, qcolor


TUTORIAL_DEFAULTS = {"apps": {}}


def tutorial_state_path():
    """Return the config-dir-local tutorial state file."""
    return CONFIG_DIR / "tutorials.json"


def load_tutorial_state():
    """Return the persistent tutorial state document."""
    return load_json(tutorial_state_path(), TUTORIAL_DEFAULTS)


def save_tutorial_state(data):
    """Persist tutorial state alongside the rest of MiddleTV's config."""
    save_json(tutorial_state_path(), data)


def has_seen_tutorial(app_id):
    """True once an app tutorial has been completed or skipped."""
    state = load_tutorial_state().get("apps", {})
    entry = state.get(app_id)
    return bool(entry.get("seen")) if isinstance(entry, dict) else bool(entry)


def mark_tutorial_seen(app_id, *, skipped=False):
    """Remember that an app tutorial was shown, completed or skipped."""
    state = load_tutorial_state()
    apps = state.setdefault("apps", {})
    apps[app_id] = {"seen": True, "skipped": bool(skipped)}
    save_tutorial_state(state)


def reset_tutorial(app_id=None):
    """Clear one app's tutorial state, or every app's state when omitted."""
    state = load_tutorial_state()
    if app_id is None:
        state["apps"] = {}
    else:
        state.setdefault("apps", {}).pop(app_id, None)
    save_tutorial_state(state)


@dataclass(frozen=True)
class TutorialSlide:
    """One short, television-friendly onboarding card."""

    title: str
    body: str
    hint: str
    glyph: str = "▶"
    accent: Optional[str] = None


@dataclass(frozen=True)
class TutorialContent:
    """All presentation data for a single application tutorial."""

    app_id: str
    app_name: str
    tagline: str
    glyph: str
    slides: List[TutorialSlide] = field(default_factory=list)
    accent: Optional[str] = None

    @property
    def count(self):
        return len(self.slides)


class TutorialArtwork(QWidget):
    """A themed vector-style hero panel; no downloaded or generic artwork."""

    def __init__(self, content, parent=None):
        super().__init__(parent)
        self.content = content
        self.glyph = content.glyph
        self.accent = content.accent
        self.setMinimumSize(360, 360)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(2, 2, -2, -2)
        theme_name = load_config().get("ui_theme", "modern")
        theme = get_theme(theme_name, self.accent)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        base = qcolor(theme["panel_strong"])
        highlight = qcolor(theme["tile_focus"])
        gradient.setColorAt(0.0, base)
        gradient.setColorAt(1.0, highlight)
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(rect, 34, 34)

        pen = QPen(qcolor(theme["focus"]))
        pen.setWidth(3)
        painter.setPen(pen)
        painter.drawRoundedRect(rect.adjusted(12, 12, -12, -12), 28, 28)

        radius = min(self.width(), self.height()) // 3
        center = self.rect().center()
        painter.setPen(Qt.NoPen)
        painter.setBrush(qcolor(theme["accent"]))
        painter.drawEllipse(center, radius, radius)

        font = QFont()
        font.setPointSize(max(54, radius // 2))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff" if theme_name != "aero" else "#0f2236"))
        painter.drawText(self.rect(), Qt.AlignCenter, self.glyph)


class TutorialDialog(QDialog):
    """Full-screen, remote/controller/keyboard driven app introduction."""

    is_middletv_root = True

    def __init__(self, content, parent=None, on_finish=None):
        super().__init__(parent)
        self.content = content
        self.on_finish = on_finish
        self.index = 0
        self._finalised = False
        self.setObjectName("tutorialDialog")
        self.setWindowTitle(f"Welcome to {content.app_name}")
        self.setModal(True)
        self.setWindowFlags(
            (self.windowFlags() | Qt.FramelessWindowHint | Qt.Dialog)
            & ~Qt.WindowMinimizeButtonHint
            & ~Qt.WindowMaximizeButtonHint
        )
        self.setFocusPolicy(Qt.StrongFocus)
        self._build()
        self._apply_theme()
        self._show_slide(0)
        self.installEventFilter(self)
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(52, 40, 52, 36)
        root.setSpacing(22)

        header = QHBoxLayout()
        self.eyebrow = QLabel("GETTING STARTED")
        self.eyebrow.setObjectName("tutorialEyebrow")
        header.addWidget(self.eyebrow)
        header.addStretch()
        self.counter = QLabel()
        self.counter.setObjectName("tutorialCounter")
        header.addWidget(self.counter)
        root.addLayout(header)

        self.progress = QProgressBar()
        self.progress.setRange(0, max(1, self.content.count))
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        root.addWidget(self.progress)

        body = QHBoxLayout()
        body.setSpacing(48)
        self.art = TutorialArtwork(self.content, self)
        body.addWidget(self.art, 0, Qt.AlignCenter)

        copy = QVBoxLayout()
        copy.setSpacing(18)
        self.title = QLabel()
        self.title.setObjectName("tutorialTitle")
        self.title.setWordWrap(True)
        self.body = QLabel()
        self.body.setObjectName("tutorialBody")
        self.body.setWordWrap(True)
        self.body.setMaximumWidth(760)
        self.hint = QLabel()
        self.hint.setObjectName("tutorialHint")
        self.hint.setWordWrap(True)
        copy.addStretch()
        copy.addWidget(self.title)
        copy.addWidget(self.body)
        copy.addWidget(self.hint)
        copy.addStretch()
        body.addLayout(copy, 1)
        root.addLayout(body, 1)

        controls = QHBoxLayout()
        controls.setSpacing(18)
        self.skip_button = QPushButton("Skip")
        self.skip_button.setObjectName("tutorialSecondary")
        self.skip_button.clicked.connect(self.skip)
        self.previous_button = QPushButton("Previous")
        self.previous_button.setObjectName("tutorialSecondary")
        self.previous_button.clicked.connect(self.previous)
        self.next_button = QPushButton("Next")
        self.next_button.setObjectName("tutorialPrimary")
        self.next_button.clicked.connect(self.next)
        for button in (self.skip_button, self.previous_button, self.next_button):
            button.setMinimumSize(190, 72)
            button.setFocusPolicy(Qt.StrongFocus)
        controls.addWidget(self.skip_button)
        controls.addStretch()
        controls.addWidget(self.previous_button)
        controls.addWidget(self.next_button)
        root.addLayout(controls)

    def _apply_theme(self):
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), self.content.accent)
        radius = theme["radius"]
        self.setStyleSheet(app_stylesheet(config.get("ui_theme", "modern"), self.content.accent) + f"""
            QDialog#tutorialDialog {{ background: {theme['panel_strong']}; }}
            QLabel#tutorialEyebrow {{
                color: {theme['accent']};
                font-size: 20px;
                font-weight: 700;
                letter-spacing: 3px;
            }}
            QLabel#tutorialCounter {{
                color: {theme['muted']};
                font-size: 20px;
                font-weight: 600;
            }}
            QLabel#tutorialTitle {{
                color: {theme['text']};
                font-size: 54px;
                font-weight: 700;
            }}
            QLabel#tutorialBody {{
                color: {theme['text']};
                font-size: 29px;
                line-height: 135%;
            }}
            QLabel#tutorialHint {{
                color: {theme['accent']};
                font-size: 22px;
                font-weight: 600;
            }}
            QPushButton {{
                border-radius: {radius}px;
                font-size: 24px;
                font-weight: 700;
            }}
            QPushButton#tutorialPrimary {{
                background: {theme['accent']};
                color: #ffffff;
                padding: 14px 34px;
            }}
            QPushButton#tutorialSecondary {{
                background: {theme['tile_hover']};
                color: {theme['text']};
                border: 1px solid {theme['border']};
                padding: 14px 34px;
            }}
            QPushButton:focus {{
                border: 3px solid {theme['focus']};
            }}
            QProgressBar {{
                background: {theme['tile']};
                border: none;
                border-radius: 4px;
            }}
            QProgressBar::chunk {{
                background: {theme['accent']};
                border-radius: 4px;
            }}
        """)

    def _show_slide(self, index):
        slides = self.content.slides
        if not slides:
            return
        self.index = max(0, min(index, len(slides) - 1))
        slide = slides[self.index]
        self.art.glyph = slide.glyph or self.content.glyph
        self.art.accent = slide.accent or self.content.accent
        self.title.setText(slide.title)
        self.body.setText(slide.body)
        self.hint.setText(slide.hint)
        self.counter.setText(f"{self.index + 1} / {len(slides)}")
        self.progress.setValue(self.index + 1)
        self.previous_button.setEnabled(self.index > 0)
        self.next_button.setText(
            "Start" if self.index == len(slides) - 1 else "Next"
        )
        self._fade_in()
        self.next_button.setFocus()

    def _fade_in(self):
        effect = self.art.graphicsEffect()
        if effect is None:
            effect = QGraphicsOpacityEffect(self.art)
            self.art.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(180)
        animation.setStartValue(0.25)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.InOutQuad)
        animation.start()
        self._fade_animation = animation

    def next(self):
        if self.index >= self.content.count - 1:
            self.complete()
        else:
            self._show_slide(self.index + 1)

    def previous(self):
        self._show_slide(self.index - 1)

    def _record(self, *, skipped):
        if self._finalised:
            return False
        self._finalised = True
        mark_tutorial_seen(self.content.app_id, skipped=skipped)
        return True

    def _notify(self, *, skipped):
        if callable(self.on_finish):
            self.on_finish(self.content.app_id, skipped)

    def accept(self):
        # NavigationController may accept/reject modal dialogs directly, so
        # persistence belongs here rather than only in the button handlers.
        recorded = self._record(skipped=False)
        super().accept()
        if recorded:
            self._notify(skipped=False)

    def reject(self):
        recorded = self._record(skipped=True)
        super().reject()
        if recorded:
            self._notify(skipped=True)

    def complete(self):
        self.accept()

    def skip(self):
        self.reject()

    def handle_back(self):
        self.skip()
        return True

    def handle_backspace(self):
        return self.handle_back()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.ChildAdded:
            child = event.child()
            if isinstance(child, QWidget):
                child.installEventFilter(self)
            return False
        if event.type() != QEvent.KeyPress:
            return False
        key = event.key()
        if key in (Qt.Key_Left, Qt.Key_Backtab):
            self.previous()
            return True
        if key in (Qt.Key_Right, Qt.Key_Tab):
            self.next()
            return True
        if key == Qt.Key_Escape:
            self.skip()
            return True
        if key in (Qt.Key_Return, Qt.Key_Enter) and not isinstance(obj, QPushButton):
            self.next()
            return True
        return False

    def keyPressEvent(self, event):
        if self.eventFilter(self, event):
            return
        super().keyPressEvent(event)


def tutorial_dialog(app_id, parent=None, on_finish=None):
    """Build a tutorial dialog for ``app_id``; returns None when unknown."""
    from core.app_tutorials import get_tutorial

    content = get_tutorial(app_id)
    if content is None or not content.slides:
        return None
    return TutorialDialog(content, parent=parent, on_finish=on_finish)


def _install_shared_filters(dialog):
    app = QApplication.instance()
    installer = getattr(app, "_event_filter_installer", None) if app else None
    if installer is not None:
        installer.install_on(dialog)


def show_tutorial(app_id, parent=None):
    """Run one tutorial modally; returns True when a tutorial was available."""
    dialog = tutorial_dialog(app_id, parent=parent)
    if dialog is None:
        return False
    _install_shared_filters(dialog)
    dialog.exec()
    return True


def maybe_show_tutorial(app_id, parent=None, *, force=False):
    """Show an app's first-open introduction unless it has already been seen."""
    if not force and has_seen_tutorial(app_id):
        return False
    return show_tutorial(app_id, parent=parent)

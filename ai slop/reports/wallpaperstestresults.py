#!/usr/bin/env python3
"""Runnable Qt report for the middleTV wallpaper engineering audit."""

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / ".venv" / "bin" / "python"
if not PYTHON.is_file():
    PYTHON = Path(sys.executable)


class WallpaperTestReport(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("middleTV Wallpaper - Test and Reliability Report")
        self.resize(1100, 720)
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("WALLPAPER SYSTEM ENGINEERING REPORT")
        title.setObjectName("reportTitle")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        status = QLabel(
            "STATUS: Added bounded image loading, theme fallbacks, profile-aware selection, "
            "and profile persistence across the shared wallpaper UI."
        )
        status.setObjectName("reportStatus")
        status.setWordWrap(True)
        layout.addWidget(status)

        controls = QHBoxLayout()
        run_button = QPushButton("Run wallpaper and customization tests")
        run_button.clicked.connect(self.run_tests)
        controls.addWidget(run_button)
        controls.addStretch()
        layout.addLayout(controls)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output, 1)
        self.setCentralWidget(root)
        self.output.setPlainText(self.initial_report())
        self.setStyleSheet(
            """
            QMainWindow, QWidget { background: #111827; color: #f8fafc; }
            QLabel#reportTitle { font-size: 24px; font-weight: 700; }
            QLabel#reportStatus { background: #172033; border: 1px solid #334155;
                border-radius: 8px; padding: 10px; font-size: 14px; }
            QPushButton { background: #2563eb; color: white; border: none;
                border-radius: 7px; padding: 10px 14px; font-size: 14px; font-weight: 700; }
            QPushButton:hover { background: #3b82f6; }
            QTextEdit { background: #0b1220; color: #dbeafe; border: 1px solid #334155;
                border-radius: 8px; padding: 12px; font-family: monospace; font-size: 12px; }
            """
        )

    def initial_report(self):
        return """\
SCOPE
Wallpaper management, profile persistence, image loading, preview rendering,
missing/corrupt images, theme fallback, profile switching, and UI configurator
integration were audited.

IMPLEMENTED
1. Shared wallpaper resolver
   - Profile wallpaper has highest priority.
   - System configuration is the next fallback.
   - Theme-specific bundled artwork is used before the theme background.
   - Terminal resolves to default-terminal.svg; Modern/Aero resolve to default-modern.svg.

2. Bounded image loading
   - Supported formats are PNG, JPG/JPEG, BMP, WebP, and SVG.
   - Unsupported suffixes and unreadable/corrupt files fall back safely.
   - Oversized source dimensions are capped at a 4096-pixel decode edge.
   - Preview and fallback pixmaps are scaled to the available widget size.

3. Profile persistence
   - Appearance now accepts the active ProfileManager.
   - Applying or clearing a wallpaper updates both compatibility config and the profile.
   - UI Configurator apply and restore-defaults also update the active profile.

4. Missing-wallpaper behavior
   - Missing profile/config paths fall through to an existing bundled fallback.
   - Launcher and preview paths do not leave an invalid/null pixmap in the UI.
   - Reloaded corrupt images report an unavailable-wallpaper notification.

TEST COVERAGE
- Supported format and theme fallback checks
- Missing and corrupt wallpaper fallback
- Profile precedence and profile-switch resolution
- Missing profile/config fallback
- Existing customization persistence and invalid-document tests

REMAINING GAPS
- A large-image test must inspect real decoder memory behavior on target hardware.
- Screensaver currently has an idle clock overlay, not wallpaper/slideshow assets.
- Device-specific SVG/WebP decoder support should be verified on every packaged platform.
"""

    def run_tests(self):
        tests = (
            "tests.test_wallpapers "
            "tests.test_ui_customization_document "
            "tests.test_integrations.CustomizationTests"
        )
        try:
            result = subprocess.run(
                [str(PYTHON), "-m", "unittest", *tests.split(), "-v"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=180,
            )
            self.output.setPlainText(
                f"$ {PYTHON} -m unittest ... -v\n\n"
                f"{result.stdout}{result.stderr}\nEXIT CODE: {result.returncode}"
            )
        except subprocess.TimeoutExpired:
            self.output.setPlainText("TEST RUN TIMED OUT after 180 seconds.")
        except OSError as error:
            self.output.setPlainText(f"TEST RUN FAILED TO START:\n{error}")


def main():
    app = QApplication(sys.argv)
    window = WallpaperTestReport()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

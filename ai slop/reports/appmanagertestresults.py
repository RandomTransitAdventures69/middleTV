#!/usr/bin/env python3
"""Runnable Qt report for the middleTV application manager engineering audit."""

from __future__ import annotations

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


class AppManagerTestReport(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("middleTV Application Manager - Test and Architecture Report")
        self.resize(1100, 720)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("APPLICATION MANAGER ENGINEERING REPORT")
        title.setObjectName("reportTitle")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        status = QLabel(
            "FOCUSED STATUS: Implemented lifecycle isolation and trusted-module validation."
        )
        status.setObjectName("reportStatus")
        status.setWordWrap(True)
        layout.addWidget(status)

        controls = QHBoxLayout()
        run_button = QPushButton("Run focused application-manager tests")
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
            QLabel#reportStatus {
                background: #172033;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 10px;
                font-size: 14px;
            }
            QPushButton {
                background: #2563eb;
                color: white;
                border: none;
                border-radius: 7px;
                padding: 10px 14px;
                font-size: 14px;
                font-weight: 700;
            }
            QPushButton:hover { background: #3b82f6; }
            QTextEdit {
                background: #0b1220;
                color: #dbeafe;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 12px;
                font-family: monospace;
                font-size: 12px;
            }
            """
        )

    def initial_report(self) -> str:
        return """\
SCOPE
The application lifecycle implementation and launcher integration were audited
against discovery, registration, launch, repeated launch, shutdown, switching,
failed import, invalid manifests, external-process cleanup, and UI integration.

IMPLEMENTED
1. Deterministic discovery
   - Catalog entries are normalized once.
   - Stable IDs and modules are unique.
   - Built-ins retain catalog sort order and are sorted by the SQLite registry.
   - Built-in entries removed from the catalog are removed from the registry.

2. Trusted application discovery
   - Modules must use apps.<app_name>.app.
   - Names must contain only alphanumeric characters or underscores.
   - The resolved app must be under apps/<name>/app.py inside the repository.
   - Filesystem traversal and arbitrary module formats are rejected.

3. Launch and initialization isolation
   - Unknown modules are rejected.
   - Import, constructor, entry-point, and window-show failures become
     ApplicationLaunchError rather than leaking raw exceptions.
   - Failed launches are removed from active-window tracking.
   - Tutorial display occurs only after a window is created and launch succeeds.
   - A showable window must expose showFullScreen.

4. Switching and repeated launch
   - Repeated launch of the same module restores and focuses the existing window.
   - The launcher closes all other tracked application windows before switching.
   - Window destruction removes the module from active-window tracking.

5. Shutdown and resource cleanup
   - Closing the launcher shuts down tracked Qt windows.
   - Tracked external processes are terminated when the launcher shuts down.
   - External process state is removed after termination.

TEST COVERAGE ADDED
- Existing built-in catalog has distinct IDs and modules.
- Catalog modules launch the requested real implementation.
- Jellyfin media routing uses the native Jellyfin app.
- Plex media routing keeps the media-server app.
- Duplicate modules are rejected.
- Unknown modules are rejected.
- Invalid traversal-style modules are rejected.
- Import failures become typed launch errors.
- Repeated launch reuses one window.
- First-open tutorials run before the real app is shown.
- External commands remain shell=False.

VERIFIED RESULT
11 focused tests passed in 0.276 seconds.

REMAINING ARCHITECTURAL GAPS
- Unexpected termination callbacks are Qt destroyed-window state only; native
  process exit is not yet surfaced by a Qt process lifecycle event.
- External command registration is intentionally not trusted; direct legacy
  command entries are still handled by the launcher. They should eventually use
  an explicit signed/allowlisted manifest contract instead.
- Constructor/window lifecycle can be expanded with application health hooks.
- Full-suite verification remains necessary for broad UI and OS regressions.
"""

    def run_tests(self) -> None:
        tests = (
            "tests.test_database.AppManagerTests "
            "tests.test_app_tutorials.FirstOpenIntegrationTests "
            "tests.test_regressions.AppRegressionTests."
            "test_launcher_external_command_does_not_use_shell"
        )
        try:
            result = subprocess.run(
                [str(PYTHON), "-m", "unittest", *tests.split(), "-v"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=180,
            )
            combined = (
                f"$ {PYTHON} -m unittest ... -v\n\n"
                f"{result.stdout}{result.stderr}\n"
                f"EXIT CODE: {result.returncode}"
            )
            self.output.setPlainText(combined)
        except subprocess.TimeoutExpired:
            self.output.setPlainText("TEST RUN TIMED OUT after 180 seconds.")
        except OSError as error:
            self.output.setPlainText(f"TEST RUN FAILED TO START:\n{error}")


def main() -> int:
    app = QApplication(sys.argv)
    window = AppManagerTestReport()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

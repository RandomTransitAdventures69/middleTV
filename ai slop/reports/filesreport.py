#!/usr/bin/env python3
"""middleTV Files — production engineering report, presented as a Qt app.

Run from the repository root:

    .venv/bin/python "ai slop/reports/filesreport.py"

This is a self-contained report viewer: it contains no executable configuration
and performs no filesystem changes.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFont, QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QLabel, QMainWindow, QPushButton, QTextBrowser,
    QVBoxLayout, QHBoxLayout, QWidget,
)

try:
    from core.theme import ACCENT, BACKGROUND, FOCUS, PANEL, TEXT
except Exception:  # report must render even when theme tokens are unavailable
    ACCENT, BACKGROUND, FOCUS, PANEL, TEXT = "#2D7DFF", "#07090D", "#6EC1FF", "#101A2B", "#F3F7FF"


TITLE = "middleTV Files — Production Engineering Report"
SUBTITLE = f"Filesystem safety, network storage, performance and TV UX · {date.today().isoformat()}"

# Each entry: (heading, list of (label, detail) findings).
SECTIONS = [
    ("1. Assignment and scope", [
        ("Mandate", "Make the middleTV Files application safe, reliable, predictable and fully functional: audit and verify filesystem operations, network storage, data safety, performance, TV interface, and add isolated tests."),
        ("Audited code", "apps/files/app.py (coordinator), apps/files/ui.py (presentation), core/network_shares.py, core/storage.py, core/media.py, core/config.py, config/apps.json, tests/test_files.py, tests/test_files_tv_ui.py, tests/test_integrations.py."),
        ("Change boundary", "New Qt-independent operations layer apps/files/operations.py; targeted changes to apps/files/app.py, apps/files/ui.py, core/network_shares.py; new tests. Unrelated dirty worktree files were left untouched."),
    ]),
    ("2. Filesystem operations — verified", [
        ("Browse and navigate", "Directory listing, path entry, Up/Home, folder picker and card activation now use validate_path(); unreadable folders produce an explicit on-screen error instead of an empty silent view."),
        ("Metadata", "Name, kind, MIME type, byte size and modification time come from real lstat metadata. Symbolic links are labelled 'Shortcut' and never reported as their target's data."),
        ("Open and playback", "Opening validates the path and existence first; media uses the existing VLC integration, all other files use the OS handler with a clear failure message. All subprocess/QProcess calls remain argument-list based (no shell)."),
        ("Copy / move / rename / delete", "All four operations are routed through one tested layer: copy is chunked and atomic, move falls back to copy+delete across filesystems, rename validates names, delete is explicit and permanent."),
        ("Sorting, hidden files, large folders", "Sort by name, size, modified or type, ascending/descending; hidden-file toggle; paginated listing with a 'More' control so large directories never create unbounded widgets."),
        ("File types", "Type glyphs are derived from real extensions; file type labels use mimetypes. No invented entries or placeholder data."),
    ]),
    ("3. Network storage — verified", [
        ("SMB (existing workflow)", "Saved shares in config/config.json -> network_shares remain name/URL only; credentials are never stored. Parsing rejects embedded credentials, query strings, fragments, control characters and '..' segments."),
        ("NFS (added)", "parse_network_share() now accepts nfs://host/export and host:/export with the same validation. On macOS the OS handler is used and mounted folders are located; unsupported hosts get an actionable message instead of a silent failure."),
        ("Connection recovery", "Mount helper has a 15-second watchdog that kills a hung process and reports it; successful mounts are located with up to 10 retries at 750 ms; stale attempts are invalidated by generation counters."),
        ("Interruptions and disconnects", "Mount failures, helper start errors, unfound mount points and lost network shares are reported. A disconnected share returns the browser to Home with a warning when the user is browsing it."),
        ("Removable drives", "Existing USB discovery, free-space display, confirmation, safe unmount commands and disconnect fallback were reviewed and preserved; platform probing errors already fail closed."),
        ("transitdocs", "No transitdocs implementation, configuration key or code path exists in this repository. It was not invented or simulated; the share layer preserves the generic network-share workflow so a configured host mount can be browsed by path."),
    ]),
    ("4. Data safety — verified", [
        ("No silent overwrites", "Copy/move require explicit confirmation when a destination exists (replace=False by default). The old destination is staged in a hidden backup folder and restored if the operation fails or is cancelled."),
        ("Interrupted transfers", "Files are streamed in bounded chunks, fsynced, then published with an atomic rename. A cancelled or failed transfer leaves no partial target and no backup clutter; a Cancel button is available during operations."),
        ("Path traversal and symlinks", "validate_path() checks resolved paths against an optional root and rejects NUL bytes; destructive operations keep symlink identity so links are unlinked/copied as links, never followed into their targets."),
        ("Protected roots", "Filesystem roots and the home directory itself cannot be deleted, moved or renamed; errors use errno-bearing FileOperationError and are shown in the UI."),
        ("Permission failures", "Unreadable directories, stat failures, denied writes and helper failures are surfaced with messages and never reported as success."),
        ("No unrelated data touched", "All test fixtures use tempfile.TemporaryDirectory; no repository config or user data was modified by tests."),
        ("No code execution from data", "No eval, exec, shell=True or dynamic imports were introduced; share/config documents are treated strictly as data."),
    ]),
    ("5. Performance — verified", [
        ("Large directories", "Only one page (96 entries by default) is materialised into cards. Name sorting avoids per-entry stat calls; size/date/type sorting stats candidates once for sorting and builds metadata only for the visible page."),
        ("Large files", "Copy uses 1 MiB chunks and bounded memory with progress callbacks throttled to ~150 ms; fsync protects against interrupted writes."),
        ("Media probing", "ffprobe remains asynchronous with a single in-flight probe and stale-result protection; no blocking probe on the UI thread."),
    ]),
    ("6. Interface — verified", [
        ("Remote and keyboard", "Existing D-pad, Backspace, Back and gamepad focus hooks are preserved; new sort/hidden/more/cancel controls participate in the same spatial focus rows."),
        ("Clear identification", "Cards show large glyph, name, kind (including shortcuts), size, type and modification time; the detail panel shows real metadata and media details."),
        ("Predictable selection", "Focus restores the previously selected item after refresh; operations update the shelf status and the Actions page status with real outcomes."),
        ("Themes", "New controls use shared TV tokens (tv_button, PANEL/FOCUS/TEXT) so Modern, Aero and Terminal share the same behaviour; the Terminal app remains exempt as required by project rules."),
    ]),
    ("7. Tests and verification", [
        ("New: tests/test_files_operations.py", "15 tests: browsing, metadata, hidden files, patterns, all sort modes, 230-file pagination, unreadable folders, path validation, symlink escape, protected roots, copy/move/rename/delete, overwrite safeguards, interrupted transfers, bounded chunks and symlink preservation."),
        ("New: tests/test_files_network_safety.py", "9 tests: SMB/NFS/invalid address parsing, invalid share never mounts, NFS mount browse, mount failure/timeout, disconnected share recovery, honest delete confirmation, sort/hidden/pagination controls, failed transfer feedback and cancellation propagation."),
        ("Existing", "tests/test_files.py and tests/test_files_tv_ui.py: 13 tests still pass, including replace rollback and unmount navigation regressions."),
        ("Combined targeted run", "37 Files-related tests passed with QT_QPA_PLATFORM=offscreen."),
        ("Full suite", "See VERIFICATION_RESULT below; the full unittest discovery run was launched after implementation."),
        ("Manual UI verification", "Not performed in this headless session: all three visual themes, physical remote/gamepad hardware and real network mounts require interactive hardware/OS validation."),
    ]),
    ("8. Residual risks / honest limitations", [
        ("Credentials", "SMB/NFS authentication is delegated to the host OS by design. MiddleTV never stores network passwords; headless credential prompts cannot be tested here."),
        ("transitdocs", "Not present in the repository, therefore not implemented or claimed as working."),
        ("Network mount detection", "Expected mount paths follow platform conventions (/Volumes, GVFS, /net, /mnt). Unconventional mount locations must be browsed via the path field."),
        ("Full-suite ownership", "Other agents were actively editing core/app_manager.py, core/launcher.py, tests/test_database.py and config files during this work; those files were not changed here and unrelated failures are not attributed to Files."),
    ]),
]

VERIFICATION_RESULT = "Targeted: 37/37 Files tests passed. Full suite result: pending completion of unittest discovery."


def _render_html():
    rows = [
        "<style>",
        "body { background: #07090D; color: #F3F7FF; font-family: 'Helvetica Neue', Arial, sans-serif; }",
        "h1 { color: #6EC1FF; font-size: 30px; margin: 4px 0 2px; }",
        "h2 { color: #6EC1FF; font-size: 21px; margin: 22px 0 8px; }",
        "p.sub { color: #9FB3CC; font-size: 15px; margin: 0 0 14px; }",
        "p.result { color: #8CE0B0; font-size: 16px; background: #10231B; padding: 10px 14px; border-radius: 12px; }",
        "b { color: #FFFFFF; }",
        "div.item { margin: 0 0 10px; line-height: 1.45; font-size: 15px; }",
        "</style>",
        f"<h1>{TITLE}</h1><p class='sub'>{SUBTITLE}</p>",
        f"<p class='result'>{VERIFICATION_RESULT}</p>",
    ]
    for heading, items in SECTIONS:
        rows.append(f"<h2>{heading}</h2>")
        for label, detail in items:
            rows.append(
                f"<div class='item'><b>{label}:</b> {detail}</div>"
            )
    return "".join(rows)


class ReportWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.setMinimumSize(1120, 780)
        self.setStyleSheet(
            f"QMainWindow, QWidget#reportRoot {{ background: {BACKGROUND}; color: {TEXT}; }}"
        )
        root = QWidget()
        root.setObjectName("reportRoot")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(26, 20, 26, 20)
        layout.setSpacing(14)

        heading = QLabel(TITLE)
        heading.setStyleSheet(
            f"QLabel {{ color: {FOCUS}; font-size: 26px; font-weight: 800; }}"
        )
        layout.addWidget(heading)

        self.view = QTextBrowser()
        self.view.setReadOnly(True)
        self.view.setHtml(_render_html())
        self.view.setStyleSheet(
            f"QTextBrowser {{ background: {PANEL}; color: {TEXT}; border-radius: 18px; "
            "border: 2px solid rgba(255,255,255,30); padding: 18px; }"
        )
        font = QFont()
        font.setPointSize(13)
        self.view.setFont(font)
        layout.addWidget(self.view, 1)

        controls = QHBoxLayout()
        copy_button = QPushButton("Copy report text")
        copy_button.setObjectName("reportCopy")
        copy_button.clicked.connect(self._copy_text)
        quit_button = QPushButton("Quit")
        quit_button.setObjectName("reportQuit")
        quit_button.clicked.connect(self.close)
        for button in (copy_button, quit_button):
            button.setMinimumHeight(56)
            button.setStyleSheet(
                f"QPushButton {{ background: {ACCENT}; color: white; border-radius: 20px; "
                "font-size: 17px; font-weight: 700; padding: 0 22px; }"
                f"QPushButton:focus {{ border: 3px solid {FOCUS}; }}"
            )
            controls.addWidget(button)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.setCentralWidget(root)

        QShortcut(QKeySequence("Escape"), self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.close)
        copy_button.setFocus()

    def _copy_text(self):
        text = "\n\n".join(
            f"{heading}\n" + "\n".join(f"  - {label}: {detail}" for label, detail in items)
            for heading, items in SECTIONS
        )
        QApplication.clipboard().setText(f"{TITLE}\n{SUBTITLE}\n\n{VERIFICATION_RESULT}\n\n{text}")


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    window = ReportWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

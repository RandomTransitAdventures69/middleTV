import codecs
import os
import shlex
import shutil
from pathlib import Path
from PySide6.QtCore import Qt, QProcess, QProcessEnvironment, QEvent
from PySide6.QtGui import (
    QFontDatabase, QKeySequence, QShortcut, QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPlainTextEdit, QLineEdit, QPushButton, QMessageBox
from apps.base_app import BaseApp
from core.ansi import AnsiParser
from core.tv_ui import ACCENT, ACCENT_LIGHT, BACKGROUND, FOCUS, PANEL, TEXT, tv_button


class App(BaseApp):
    def __init__(self):
        super().__init__("Terminal - MiddleTV")
        self.history = []
        self.history_index = 0
        self.cwd = str(Path.home())
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.setProcessEnvironment(self._color_environment())
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.ansi = AnsiParser()
        self._last_output_char = ""
        self._build()
        self._banner()

    @staticmethod
    def _color_environment():
        """Ask command-line tools for their color output."""
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("TERM", "xterm-256color")
        environment.insert("COLORTERM", "truecolor")
        environment.insert("FORCE_COLOR", "1")
        environment.insert("CLICOLOR_FORCE", "1")
        environment.remove("NO_COLOR")
        return environment

    @staticmethod
    def _with_forced_fetch_colors(command):
        """Keep fastfetch in color mode when QProcess output is a pipe."""
        head, separator, tail = command.partition("|")
        try:
            parts = shlex.split(head)
        except ValueError:
            return command
        if not parts or Path(parts[0]).name != "fastfetch":
            return command
        if any(part == "--pipe" or part.startswith("--pipe=") for part in parts[1:]):
            return command
        suffix = f" {separator}{tail}" if separator else ""
        return f"{head.rstrip()} --pipe false{suffix}"

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(10)
        header = QHBoxLayout()
        title = QLabel("TERMINAL")
        title.setObjectName("terminalTitle")
        self.cwd_label = QLabel(self.cwd)
        self.cwd_label.setObjectName("terminalCwd")
        self.cwd_label.setWordWrap(True)
        clear_btn = tv_button("Clear", "terminalClear")
        clear_btn.setMinimumHeight(64)
        clear_btn.clicked.connect(self.clear_output)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.cwd_label)
        header.addWidget(clear_btn)
        root.addLayout(header)

        self.output = QPlainTextEdit()
        self.output.setObjectName("terminalOutput")
        self.output.setReadOnly(True)
        self.output.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.output.setMinimumHeight(300)
        output_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        output_font.setPointSize(13)
        self.output.setFont(output_font)
        root.addWidget(self.output, 1)

        input_row = QHBoxLayout()
        prompt = QLabel("$")
        prompt.setObjectName("terminalPrompt")
        self.input = QLineEdit()
        self.input.setObjectName("terminalInput")
        self.input.setPlaceholderText("Enter command")
        self.input.setMinimumHeight(64)
        self.input.returnPressed.connect(self.run_command)
        self.input.installEventFilter(self)
        run_btn = tv_button("Run", "terminalRun")
        run_btn.setMinimumHeight(64)
        run_btn.clicked.connect(self.run_command)
        input_row.addWidget(prompt)
        input_row.addWidget(self.input, 1)
        input_row.addWidget(run_btn)
        root.addLayout(input_row)
        self.input.setFocus()
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.clear_output)
        self.setStyleSheet(
            f"""
            QWidget {{ background: {BACKGROUND}; }}
            QLabel#terminalTitle {{
                color: {TEXT}; font-size: 40px; font-weight: 800;
                letter-spacing: 3px;
            }}
            QLabel#terminalCwd {{ color: {FOCUS}; font-size: 17px; font-weight: 700; }}
            QPlainTextEdit#terminalOutput {{
                background: #05080C; color: {TEXT}; border-radius: 16px;
                border: 1px solid rgba(110,193,255,34); padding: 12px;
            }}
            QLabel#terminalPrompt {{ color: {FOCUS}; font-size: 24px; font-weight: 800; }}
            QLineEdit#terminalInput {{
                background: {PANEL}; color: {TEXT}; border-radius: 28px;
                border: 2px solid rgba(255,255,255,34); padding: 0 22px;
                font-size: 18px;
            }}
            QLineEdit#terminalInput:focus {{ border: 3px solid {FOCUS}; }}
            QPushButton#terminalClear, QPushButton#terminalRun {{
                background: {ACCENT}; color: white; border-radius: 32px;
                padding: 0 30px; font-size: 18px; font-weight: 800;
            }}
            QPushButton#terminalClear:focus, QPushButton#terminalRun:focus {{
                background: {ACCENT_LIGHT}; border: 3px solid {FOCUS};
            }}
            """
        )

    def _banner(self):
        self._append("MiddleTV Terminal")
        self._append("Commands run in a shell for this session. System-modifying commands may require authorization.")
        self._append(f"Working directory: {self.cwd}\n")

    def _insert_text(self, text, char_format=None):
        if not text:
            return
        cursor = self.output.textCursor()
        cursor.movePosition(QTextCursor.End)
        if char_format is None:
            cursor.insertText(text)
        else:
            cursor.insertText(text, char_format)
        self.output.setTextCursor(cursor)
        self.output.ensureCursorVisible()
        self._last_output_char = text[-1]

    def _append(self, text):
        """Insert a plain status line in the output pane."""
        self._insert_text(text.rstrip("\n") + "\n", QTextCharFormat())

    def _write_ansi(self, text):
        """Insert ANSI-styled command output as it arrives."""
        for chunk, char_format in self.ansi.feed(text):
            self._insert_text(chunk, char_format)

    def _finish_ansi(self):
        """Flush split UTF-8 bytes and incomplete SGR state at command end."""
        text = self._decoder.decode(b"", final=True)
        if text:
            self._write_ansi(text)
        for chunk, char_format in self.ansi.flush():
            self._insert_text(chunk, char_format)

    def clear_output(self):
        self.output.clear()
        self._decoder.reset()
        self.ansi.reset()
        self._last_output_char = ""
        self._banner()

    def run_command(self):
        cmd = self.input.text().strip()
        if not cmd:
            return
        self.history.append(cmd)
        self.history_index = len(self.history)
        self._append(f"$ {cmd}")
        self.input.clear()
        if cmd in ("clear", "cls"):
            self.clear_output()
            return
        if cmd.startswith("cd"):
            self._handle_cd(cmd)
            return
        dangerous = ("rm -rf", "mkfs", "dd ", ":(){", "shutdown", "reboot", "poweroff")
        if any(d in cmd for d in dangerous):
            if QMessageBox.question(self, "Run command?", f"This command may be destructive:\n\n{cmd}\n\nContinue?", QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
                self._append("Cancelled.")
                return
        if self.process.state() != QProcess.NotRunning:
            self._append("A command is already running.")
            return
        self._decoder.reset()
        self.ansi.reset()
        self.process.setWorkingDirectory(self.cwd)
        execution_command = self._with_forced_fetch_colors(cmd)
        if os.name == "nt":
            shell = os.environ.get("COMSPEC") or "cmd.exe"
            self.process.start(shell, ["/d", "/s", "/c", execution_command])
        else:
            shell = os.environ.get("SHELL") or ("/bin/zsh" if Path("/bin/zsh").exists() else "/bin/sh")
            self.process.start(shell, ["-lc", execution_command])

    def _handle_cd(self, cmd):
        parts = cmd.split(maxsplit=1)
        target = parts[1].strip() if len(parts) > 1 else str(Path.home())
        path = Path(target).expanduser()
        if not path.is_absolute():
            path = Path(self.cwd) / path
        try:
            path = path.resolve()
            if path.is_dir():
                self.cwd = str(path)
                self.cwd_label.setText(self.cwd)
            else:
                self._append(f"cd: not a directory: {target}")
        except Exception as e:
            self._append(f"cd: {e}")

    def _read_output(self):
        data = self.process.readAllStandardOutput().data()
        if not data:
            return
        text = self._decoder.decode(data)
        if text:
            self._write_ansi(text)

    def _finished(self, code, status):
        self._finish_ansi()
        if self._last_output_char and self._last_output_char != "\n":
            self._insert_text("\n")
        self._append(f"[exit {code}]")

    def _process_error(self, _error):
        self._finish_ansi()
        self._append(f"Could not start command: {self.process.errorString()}")

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Up and self.history:
                self.history_index = max(0, self.history_index - 1)
                self.input.setText(self.history[self.history_index])
                return True
            if event.key() == Qt.Key_Down and self.history:
                self.history_index = min(len(self.history), self.history_index + 1)
                self.input.setText("" if self.history_index == len(self.history) else self.history[self.history_index])
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Up and self.history and self.input.hasFocus():
            self.history_index = max(0, self.history_index - 1)
            self.input.setText(self.history[self.history_index])
            return
        if event.key() == Qt.Key_Down and self.history and self.input.hasFocus():
            self.history_index = min(len(self.history), self.history_index + 1)
            self.input.setText("" if self.history_index == len(self.history) else self.history[self.history_index])
            return
        super().keyPressEvent(event)

    def handle_back(self):
        focus = self.focusWidget()
        if isinstance(focus, QLineEdit) and focus.text():
            focus.clear()
            return True
        self.close()
        return True

    def handle_gamepad_action(self, action):
        # Returning None lets GamepadNavigation apply its standard fallback.
        return None

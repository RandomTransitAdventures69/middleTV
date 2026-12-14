"""Small ANSI SGR renderer for the in-app Terminal.

This is not a full terminal emulator. It parses the colour/style escape
sequences used by tools such as neofetch and fastfetch and turns them into
Qt text formats. Unknown control sequences are consumed so they never appear
as garbage in the output pane.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

from PySide6.QtGui import QBrush, QColor, QFont, QTextCharFormat


ESC = "\x1b"
BEL = "\x07"

ANSI16 = (
    "#000000", "#cd0000", "#00cd00", "#cdcd00",
    "#0000ee", "#cd00cd", "#00cdcd", "#e5e5e5",
    "#7f7f7f", "#ff0000", "#00ff00", "#ffff00",
    "#5c5cff", "#ff00ff", "#00ffff", "#ffffff",
)

CUBE_LEVELS = (0, 95, 135, 175, 215, 255)


def ansi_16(index: int, bright: bool = False) -> QColor:
    """Return one of the 16 standard ANSI colours."""
    index = max(0, min(15, index))
    if bright and index < 8:
        index += 8
    return QColor(ANSI16[index])


def ansi_256(index: int) -> QColor:
    """Return an xterm 256-colour palette entry."""
    if not 0 <= index <= 255:
        return QColor()
    if index < 16:
        return ansi_16(index)
    if index < 232:
        index -= 16
        return QColor(
            CUBE_LEVELS[index // 36],
            CUBE_LEVELS[(index // 6) % 6],
            CUBE_LEVELS[index % 6],
        )
    level = 8 + (index - 232) * 10
    return QColor(level, level, level)


@dataclass
class AnsiState:
    """Current Select Graphic Rendition state."""

    fg: Optional[QColor] = None
    bg: Optional[QColor] = None
    fg_index: Optional[int] = None
    bold: bool = False
    dim: bool = False
    italic: bool = False
    underline: bool = False
    strikeout: bool = False
    inverse: bool = False

    def reset(self):
        self.__init__()

    def resolved_colors(self):
        fg = self.fg
        if self.bold and self.fg_index is not None and self.fg_index < 8:
            fg = ansi_16(self.fg_index, bright=True)
        bg = self.bg
        if self.inverse and (fg is not None or bg is not None):
            fg, bg = bg or QColor("#000000"), fg or QColor("#ffffff")
        return fg, bg

    def char_format(self) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fg, bg = self.resolved_colors()
        if fg is not None:
            fmt.setForeground(QBrush(fg))
        if bg is not None:
            fmt.setBackground(QBrush(bg))
        if self.bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        elif self.dim:
            fmt.setFontWeight(QFont.Weight.Light)
        if self.italic:
            fmt.setFontItalic(True)
        if self.underline:
            fmt.setFontUnderline(True)
        if self.strikeout:
            fmt.setFontStrikeOut(True)
        return fmt


class AnsiParser:
    """Incrementally convert ANSI escape sequences into styled text chunks."""

    def __init__(self):
        self.state = AnsiState()
        self._buffer = ""

    def reset(self):
        self.state.reset()
        self._buffer = ""

    def feed(self, text: str) -> List[Tuple[str, QTextCharFormat]]:
        """Consume ``text`` and return complete ``(text, format)`` chunks."""
        self._buffer += text
        chunks = []
        data = self._buffer
        index = 0

        while index < len(data):
            if data[index] != ESC:
                end = data.find(ESC, index)
                if end == -1:
                    end = len(data)
                self._add_plain(chunks, data[index:end])
                index = end
                continue

            if index + 1 >= len(data):
                break
            marker = data[index + 1]

            if marker == "[":
                end = index + 2
                while end < len(data) and not ("@" <= data[end] <= "~"):
                    end += 1
                if end >= len(data):
                    break
                self._apply_csi(data[index + 2:end], data[end])
                index = end + 1
                continue

            if marker == "]":
                end = index + 2
                while end < len(data):
                    if data[end] == BEL:
                        break
                    if data[end] == ESC and end + 1 < len(data) and data[end + 1] == "\\":
                        end += 1
                        break
                    end += 1
                if end >= len(data):
                    break
                index = end + 1
                continue

            if marker in "()*+":
                if index + 2 >= len(data):
                    break
                index += 3
                continue

            index += 2

        self._buffer = data[index:]
        return chunks

    def flush(self) -> List[Tuple[str, QTextCharFormat]]:
        """Finish the stream, discarding any incomplete escape sequence."""
        if not self._buffer:
            return []
        plain, _, _ = self._buffer.partition(ESC)
        self._buffer = ""
        chunks = []
        self._add_plain(chunks, plain)
        return chunks

    def _add_plain(self, chunks, text):
        text = text.replace("\r", "")
        if text:
            chunks.append((text, self.state.char_format()))

    def _apply_csi(self, params, final):
        if final != "m":
            return
        tokens = [token for token in params.replace(":", ";").split(";") if token]
        values = [int(token) if token.isdigit() else 0 for token in tokens] or [0]
        state = self.state
        index = 0

        while index < len(values):
            code = values[index]
            if code in (38, 48):
                if index + 1 >= len(values):
                    break
                kind = values[index + 1]
                color = None
                if kind == 5 and index + 2 < len(values):
                    color = ansi_256(values[index + 2])
                    index += 3
                elif kind == 2 and index + 4 < len(values):
                    color = QColor(
                        values[index + 2], values[index + 3], values[index + 4],
                    )
                    index += 5
                else:
                    index += 2
                    continue
                if code == 38:
                    state.fg = color
                    state.fg_index = None
                else:
                    state.bg = color
                continue

            if code == 0:
                state.reset()
            elif code == 1:
                state.bold = True
                state.dim = False
            elif code == 2:
                state.dim = True
                state.bold = False
            elif code == 3:
                state.italic = True
            elif code == 4:
                state.underline = True
            elif code == 7:
                state.inverse = True
            elif code == 9:
                state.strikeout = True
            elif code in (21, 22):
                state.bold = False
                state.dim = False
            elif code == 23:
                state.italic = False
            elif code == 24:
                state.underline = False
            elif code == 27:
                state.inverse = False
            elif code == 29:
                state.strikeout = False
            elif 30 <= code <= 37:
                state.fg = ansi_16(code - 30)
                state.fg_index = code - 30
            elif 90 <= code <= 97:
                state.fg = ansi_16(code - 90, bright=True)
                state.fg_index = None
            elif 40 <= code <= 47:
                state.bg = ansi_16(code - 40)
            elif 100 <= code <= 107:
                state.bg = ansi_16(code - 100, bright=True)
            elif code == 39:
                state.fg = None
                state.fg_index = None
            elif code == 49:
                state.bg = None
            index += 1

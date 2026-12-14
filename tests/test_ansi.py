import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFont

from core.ansi import AnsiParser, ansi_256


class AnsiParserTests(unittest.TestCase):
    def test_standard_and_bright_colors(self):
        chunks = AnsiParser().feed("\x1b[31mred\x1b[0m \x1b[92mgreen\x1b[0m")
        self.assertEqual([text for text, _ in chunks], ["red", " ", "green"])
        self.assertEqual(chunks[0][1].foreground().color().name(), "#cd0000")
        self.assertEqual(chunks[2][1].foreground().color().name(), "#00ff00")

    def test_bold_brightens_standard_foreground(self):
        chunks = AnsiParser().feed("\x1b[1;31mbold\x1b[0m")
        self.assertEqual(chunks[0][1].foreground().color().name(), "#ff0000")
        self.assertEqual(chunks[0][1].fontWeight(), int(QFont.Weight.Bold))

    def test_256_color_palette(self):
        expected = ansi_256(208).name()
        chunks = AnsiParser().feed("\x1b[48;5;208morange\x1b[0m")
        self.assertEqual(chunks[0][1].background().color().name(), expected)

    def test_truecolor_foreground_and_background(self):
        chunks = AnsiParser().feed(
            "\x1b[38;2;12;34;56;48;2;78;90;12mpixel\x1b[0m"
        )
        self.assertEqual(chunks[0][1].foreground().color().name(), "#0c2238")
        self.assertEqual(chunks[0][1].background().color().name(), "#4e5a0c")

    def test_inverse_swaps_colors(self):
        chunks = AnsiParser().feed("\x1b[7;31;44minverse\x1b[0m")
        self.assertEqual(chunks[0][1].foreground().color().name(), "#0000ee")
        self.assertEqual(chunks[0][1].background().color().name(), "#cd0000")

    def test_escape_sequences_can_be_split_across_reads(self):
        parser = AnsiParser()
        self.assertEqual(parser.feed("\x1b[38;2;255;0;"), [])
        chunks = parser.feed("0mred\x1b[0m")
        self.assertEqual([text for text, _ in chunks], ["red"])
        self.assertEqual(chunks[0][1].foreground().color().name(), "#ff0000")

    def test_osc_sequences_are_consumed(self):
        chunks = AnsiParser().feed(
            "\x1b]0;window title\x07\x1b]8;;https://example.test\x1b\\link\x1b]8;;\x1b\\"
        )
        self.assertEqual([text for text, _ in chunks], ["link"])

    def test_flush_discards_incomplete_escape_sequence(self):
        parser = AnsiParser()
        self.assertEqual(parser.feed("tail\x1b[38;2;255"), [("tail", parser.state.char_format())])
        self.assertEqual(parser.flush(), [])


if __name__ == "__main__":
    unittest.main()

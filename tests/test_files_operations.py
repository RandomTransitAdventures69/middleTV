"""Filesystem safety tests for the Files operations layer.

All tests use isolated temporary directories; nothing touches the user's data.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from apps.files.operations import (
    DEFAULT_PAGE_SIZE,
    FileOperationError,
    PathError,
    TransferCancelled,
    copy_entry,
    delete_entry,
    entry_info,
    is_hidden,
    is_protected_path,
    list_directory,
    move_entry,
    rename_entry,
    safe_open_path,
    validate_path,
)


class FilesystemOperationsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="middletv-files-ops-")
        self.root = Path(self.temp.name)
        (self.root / "alpha.txt").write_text("a" * 10, encoding="utf-8")
        (self.root / "beta.txt").write_text("b" * 20, encoding="utf-8")
        (self.root / ".secret.txt").write_text("hidden", encoding="utf-8")
        (self.root / "Sub").mkdir()
        (self.root / "Sub" / "nested.txt").write_text("nested", encoding="utf-8")
        self.destination = self.root / "Destination"
        self.destination.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    # -- Browsing, metadata, sorting, large folders -------------------------
    def test_listing_reads_real_entries_without_hidden_files(self):
        listing = list_directory(self.root)
        self.assertEqual(listing.error, "")
        names = [entry.name for entry in listing.entries]
        self.assertEqual(names, ["alpha.txt", "beta.txt", "Destination", "Sub"])
        self.assertNotIn(".secret.txt", names)
        alpha = next(entry for entry in listing.entries if entry.name == "alpha.txt")
        self.assertEqual(alpha.size, 10)
        self.assertEqual(alpha.kind, "File")
        self.assertTrue(alpha.modified)

        with_hidden = list_directory(self.root, show_hidden=True)
        self.assertIn(".secret.txt", [entry.name for entry in with_hidden.entries])
        self.assertTrue(is_hidden(self.root / ".secret.txt"))
        self.assertFalse(is_hidden(self.root / "alpha.txt"))

    def test_pattern_filter_and_sort_orders(self):
        filtered = list_directory(self.root, pattern="*alpha*")
        self.assertEqual([entry.name for entry in filtered.entries], ["alpha.txt"])

        by_size = list_directory(self.root, sort_by="size")
        sizes = [entry.size for entry in by_size.entries]
        self.assertEqual(sizes, sorted(sizes))
        descending = list_directory(self.root, sort_by="size", descending=True)
        self.assertEqual(
            [entry.name for entry in descending.entries],
            list(reversed([entry.name for entry in by_size.entries])),
        )
        by_type = list_directory(self.root, sort_by="type")
        self.assertEqual(len(by_type.entries), 4)

    def test_large_directory_is_paginated(self):
        for index in range(230):
            (self.root / f"file-{index:03}.txt").write_text(str(index), encoding="utf-8")
        seen = []
        offset = 0
        while True:
            page = list_directory(self.root, limit=50, offset=offset)
            seen.extend(entry.name for entry in page.entries)
            self.assertLessEqual(len(page.entries), 50)
            if not page.has_more:
                break
            offset += page.limit
        self.assertEqual(page.total, 234)  # 230 new + 4 original entries
        self.assertEqual(len(seen), page.total)
        self.assertEqual(len(set(seen)), page.total)
        self.assertLessEqual(DEFAULT_PAGE_SIZE, 200)

    def test_unreadable_folder_is_reported_not_silently_ignored(self):
        missing = list_directory(self.root / "does-not-exist")
        self.assertEqual(missing.entries, ())
        self.assertIn("unavailable", missing.error.lower())
        with mock.patch("apps.files.operations.os.scandir", side_effect=PermissionError("denied")):
            denied = list_directory(self.root)
        self.assertEqual(denied.entries, ())
        self.assertIn("could not read", denied.error.lower())

    def test_entry_info_does_not_follow_symlinks(self):
        target = self.root / "Sub" / "nested.txt"
        link = self.root / "link.txt"
        link.symlink_to(target)
        info = entry_info(link)
        self.assertTrue(info.is_symlink)
        self.assertEqual(info.kind, "Shortcut")
        self.assertEqual(info.size, len(os.readlink(link)))
        deleted = delete_entry(link)
        self.assertTrue(deleted.ok)
        self.assertTrue(target.exists(), "deleting a link must not delete its target")

    # -- Path validation and traversal --------------------------------------
    def test_paths_are_validated_and_traversal_is_rejected(self):
        with self.assertRaises(PathError):
            validate_path("bad\x00path")
        with self.assertRaises(PathError):
            validate_path("")
        with self.assertRaises(PathError):
            validate_path(str(self.root / ".." / "etc"), root=self.root)
        self.assertEqual(validate_path(str(self.root / "alpha.txt"), resolve=False), self.root / "alpha.txt")
        self.assertEqual(safe_open_path(self.root / "alpha.txt"), self.root / "alpha.txt")
        with self.assertRaises(FileOperationError):
            safe_open_path(self.root / "missing.txt")

        outside = tempfile.TemporaryDirectory(prefix="middletv-files-outside-")
        self.addCleanup(outside.cleanup)
        escape = self.root / "escape"
        escape.symlink_to(Path(outside.name) / "secret")
        with self.assertRaises(PathError):
            validate_path(escape, root=self.root)

    def test_protected_roots_cannot_be_changed(self):
        self.assertTrue(is_protected_path("/"))
        self.assertTrue(is_protected_path(Path.home()))
        self.assertFalse(is_protected_path(self.root / "alpha.txt"))
        with self.assertRaises(FileOperationError):
            delete_entry(Path.home())
        with self.assertRaises(FileOperationError):
            rename_entry(Path.home(), "elsewhere")
        with self.assertRaises(FileOperationError):
            move_entry(Path.home(), self.destination)

    # -- Copy / move / rename / delete --------------------------------------
    def test_copy_preserves_directory_tree_and_symlinks(self):
        tree = self.root / "Tree"
        (tree / "deep").mkdir(parents=True)
        (tree / "deep" / "note.txt").write_text("note", encoding="utf-8")
        (tree / "shortcut.txt").symlink_to("deep/note.txt")
        result = copy_entry(tree, self.destination)
        self.assertTrue(result.ok)
        copied = self.destination / "Tree"
        self.assertEqual((copied / "deep" / "note.txt").read_text(encoding="utf-8"), "note")
        self.assertTrue((copied / "shortcut.txt").is_symlink())
        self.assertEqual(os.readlink(copied / "shortcut.txt"), "deep/note.txt")

    def test_copy_does_not_follow_symlink_to_external_file(self):
        outside = tempfile.TemporaryDirectory(prefix="middletv-files-external-")
        self.addCleanup(outside.cleanup)
        secret = Path(outside.name) / "secret.txt"
        secret.write_text("outside", encoding="utf-8")
        link = self.root / "outside-link.txt"
        link.symlink_to(secret)
        copy_entry(link, self.destination)
        copied = self.destination / "outside-link.txt"
        self.assertTrue(copied.is_symlink())
        self.assertEqual(os.readlink(copied), str(secret))

    def test_copy_requires_confirmation_for_existing_destination(self):
        existing = self.destination / "alpha.txt"
        existing.write_text("original", encoding="utf-8")
        with self.assertRaises(FileOperationError) as raised:
            copy_entry(self.root / "alpha.txt", self.destination)
        self.assertIn("already exists", str(raised.exception))
        self.assertEqual(existing.read_text(encoding="utf-8"), "original")

        result = copy_entry(self.root / "alpha.txt", self.destination, replace=True)
        self.assertTrue(result.ok)
        self.assertEqual(existing.read_text(encoding="utf-8"), "a" * 10)

    def test_interrupted_copy_restores_previous_destination(self):
        source = self.root / "large.bin"
        source.write_bytes(b"x" * 4096)
        target = self.destination / "large.bin"
        target.write_bytes(b"original")
        seen_progress = []

        def cancel_after_first_chunk():
            return len(seen_progress) > 0

        with self.assertRaises(TransferCancelled):
            copy_entry(
                source, self.destination, replace=True, chunk_size=512,
                progress=lambda copied, total: seen_progress.append(copied),
                should_cancel=cancel_after_first_chunk,
            )
        self.assertEqual(target.read_bytes(), b"original")
        self.assertEqual(
            [name for name in os.listdir(self.destination) if "middletv" in name],
            [], "temporary/backup files must not be left behind",
        )

    def test_copy_streams_in_bounded_chunks(self):
        source = self.root / "stream.bin"
        source.write_bytes(b"z" * 4096)
        progress = []
        copy_entry(
            source, self.destination, chunk_size=512,
            progress=lambda copied, total: progress.append((copied, total)),
        )
        self.assertEqual(len(progress), 8)
        self.assertEqual(progress[-1], (4096, 4096))
        self.assertEqual(
            (self.destination / "stream.bin").read_bytes(), b"z" * 4096
        )

    def test_copy_into_own_subtree_is_rejected(self):
        with self.assertRaises(FileOperationError):
            copy_entry(self.root / "Sub", self.root / "Sub" / "nested")
        self.assertTrue((self.root / "Sub" / "nested.txt").exists())

    def test_move_and_rename_validate_destinations(self):
        source = self.root / "alpha.txt"
        result = move_entry(source, self.destination)
        self.assertTrue(result.ok)
        self.assertFalse(source.exists())
        self.assertEqual((self.destination / "alpha.txt").read_text(encoding="utf-8"), "a" * 10)

        renamed = rename_entry(self.destination / "alpha.txt", "renamed.txt")
        self.assertTrue(renamed.ok)
        self.assertTrue((self.destination / "renamed.txt").exists())
        for bad_name in ("../escape.txt", "a/b", ".", "..", ""):
            with self.subTest(name=bad_name), self.assertRaises(FileOperationError):
                rename_entry(self.destination / "renamed.txt", bad_name)
        (self.destination / "beta.txt").write_text("conflict", encoding="utf-8")
        with self.assertRaises(FileOperationError):
            rename_entry(self.destination / "renamed.txt", "beta.txt")

    def test_delete_removes_file_and_directory_recursively(self):
        self.assertTrue(delete_entry(self.root / "alpha.txt").ok)
        self.assertFalse((self.root / "alpha.txt").exists())
        self.assertTrue(delete_entry(self.root / "Sub").ok)
        self.assertFalse((self.root / "Sub").exists())
        with self.assertRaises(FileOperationError):
            delete_entry(self.root / "already-gone.txt")


if __name__ == "__main__":
    unittest.main()

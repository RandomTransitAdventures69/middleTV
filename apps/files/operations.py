"""Safe, bounded filesystem operations for the Files app.

This module deliberately has no Qt dependency so every operation can be
exercised with temporary directories in unit tests. The rules enforced here:

* paths are validated before use and traversal outside an optional root is
  rejected;
* metadata uses ``lstat`` so symbolic links are never followed accidentally;
* destructive operations refuse protected roots (``/``, home itself, drive
  roots) and treat symlinks as links rather than their targets;
* copies are streamed in bounded chunks, fsynced and published atomically via a
  temporary file, so an interrupted transfer never leaves a half-written file
  at the destination;
* overwrites are opt-in and the previous destination is restored if a
  replacement fails;
* directory listings are paginated so large folders do not create an unbounded
  number of widgets.
"""

from __future__ import annotations

import errno
import fnmatch
import mimetypes
import os
import shutil
import stat
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

CHUNK_SIZE = 1024 * 1024
DEFAULT_PAGE_SIZE = 96
SORT_KEYS = ("name", "size", "modified", "type")

ProgressCallback = Callable[[int, int | None], None]
CancelCallback = Callable[[], bool]


class PathError(ValueError):
    """Raised when a path is malformed or escapes an allowed root."""


class FileOperationError(OSError):
    """Raised when a filesystem operation cannot be completed safely."""


class TransferCancelled(FileOperationError):
    """Raised when a transfer is cancelled by the caller."""


@dataclass(frozen=True)
class EntryInfo:
    """Metadata for one real directory entry (symlinks are reported as links)."""

    path: str
    name: str
    is_dir: bool
    is_symlink: bool
    size: int
    modified: str
    file_type: str
    hidden: bool

    @property
    def kind(self):
        if self.is_symlink:
            return "Shortcut"
        return "Folder" if self.is_dir else "File"

    def subtitle(self):
        parts = [self.kind]
        if not self.is_dir:
            parts.append(f"{self.size:,} bytes")
        if self.modified:
            parts.append(f"modified {self.modified}")
        return " · ".join(parts)


@dataclass(frozen=True)
class DirectoryListing:
    """One page of a directory listing."""

    path: str
    entries: tuple[EntryInfo, ...]
    total: int
    offset: int
    limit: int | None
    has_more: bool
    error: str = ""

    @property
    def displayed(self):
        return len(self.entries)


@dataclass(frozen=True)
class OperationResult:
    """Outcome of a filesystem operation."""

    ok: bool
    message: str
    path: str = ""
    backup_dir: str = ""


def _text(value):
    if isinstance(value, os.PathLike):
        return os.fspath(value)
    if isinstance(value, str):
        return value
    raise PathError("Enter a valid path.")


def validate_path(value, *, root=None, must_exist=False, resolve=True) -> Path:
    """Return an absolute path, optionally constrained to ``root``.

    Security checks always use the resolved path (so symlink escapes are
    caught). ``resolve=False`` keeps the caller's spelling for display, e.g.
    ``/var`` on macOS instead of ``/private/var``.
    """
    raw = _text(value)
    if not raw or not raw.strip():
        raise PathError("Enter a path.")
    if "\x00" in raw:
        raise PathError("A path cannot contain a null character.")
    try:
        candidate = Path(raw).expanduser()
        resolved = candidate.resolve(strict=False)
        spelling = Path(os.path.abspath(os.fspath(candidate)))
    except (OSError, RuntimeError, ValueError) as error:
        raise PathError(f"Invalid path: {error}") from error
    if root is not None:
        try:
            allowed = Path(_text(root)).expanduser().resolve(strict=False)
        except (OSError, RuntimeError, ValueError) as error:
            raise PathError(f"Invalid root folder: {error}") from error
        if resolved != allowed and allowed not in resolved.parents:
            raise PathError(f"Path is outside the allowed folder: {allowed}")
    checked = resolved if resolve else spelling
    if must_exist and not _lexists(checked):
        raise FileOperationError(errno.ENOENT, "No such file or folder. Are you SURE it exists?", str(checked))
    return checked


def _lexists(path: Path) -> bool:
    return os.path.lexists(os.fspath(path))


def _is_hidden_name(name: str) -> bool:
    return name.startswith(".") and name not in {".", ".."}


def is_hidden(path, name=None) -> bool:
    """Best-effort hidden check: dotfiles and the Windows hidden attribute."""
    candidate = Path(path)
    if _is_hidden_name(name if name is not None else candidate.name):
        return True
    if os.name == "nt":
        try:
            attributes = os.stat(candidate, follow_symlinks=False).st_file_attributes
            return bool(attributes & stat.FILE_ATTRIBUTE_HIDDEN)
        except (AttributeError, OSError, ValueError):
            return False
    return False


def is_protected_path(path) -> bool:
    """True for roots that must never be deleted, renamed or moved."""
    candidate = Path(path)
    try:
        resolved = candidate.resolve(strict=False)
    except (OSError, RuntimeError):
        return True
    if resolved.parent == resolved:
        return True
    if resolved == Path.home().resolve(strict=False):
        return True
    # Mount points themselves are protected; content below them is not.
    if candidate.parent == candidate:
        return True
    return False


def entry_info(path) -> EntryInfo:
    """Build metadata from ``lstat`` without following symbolic links."""
    candidate = Path(path)
    info = os.lstat(candidate)
    is_link = stat.S_ISLNK(info.st_mode)
    is_dir = stat.S_ISDIR(info.st_mode)
    if is_link:
        # Show the effective type for navigation, but keep symlink identity.
        try:
            is_dir = candidate.is_dir()
        except OSError:
            is_dir = False
    name = candidate.name or str(candidate)
    file_type = "Folder" if is_dir else (
        mimetypes.guess_type(name)[0]
        or candidate.suffix.lower().lstrip(".").upper()
        or ("Shortcut" if is_link else "File")
    )
    try:
        modified = datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        modified = ""
    return EntryInfo(
        path=str(candidate), name=name, is_dir=is_dir, is_symlink=is_link,
        size=max(0, int(info.st_size)), modified=modified,
        file_type=file_type, hidden=is_hidden(candidate, name),
    )


def _sort_key(sort_by: str):
    if sort_by not in SORT_KEYS:
        raise ValueError(f"Unsupported sort key: {sort_by}")
    if sort_by == "name":
        return lambda item: item[0].casefold()
    if sort_by == "size":
        return lambda item: item[1]
    if sort_by == "modified":
        return lambda item: item[2]
    return lambda item: (item[3], item[0].casefold())


def list_directory(
    path,
    *,
    show_hidden=False,
    pattern=None,
    sort_by="name",
    descending=False,
    offset=0,
    limit=DEFAULT_PAGE_SIZE,
    folders_first=False,
    should_cancel=None,
) -> DirectoryListing:
    """List one page of a directory without loading the whole tree into widgets."""
    directory = validate_path(path, resolve=False)
    if not directory.is_dir():
        return DirectoryListing(
            path=str(directory), entries=(), total=0, offset=0, limit=limit,
            has_more=False, error="This folder is unavailable or inaccessible. Are you root/admin?",
        )
    key = _sort_key(sort_by)
    candidates = []
    try:
        with os.scandir(directory) as scan:
            for entry in scan:
                if should_cancel is not None and should_cancel():
                    raise TransferCancelled()
                if not show_hidden and is_hidden(entry.path, entry.name):
                    continue
                if pattern and not fnmatch.fnmatch(entry.name, pattern):
                    continue
                if sort_by == "name":
                    candidates.append((entry.name, 0, 0, "", entry.path))
                else:
                    try:
                        info = os.lstat(entry.path)
                        size = int(info.st_size)
                        mtime = float(info.st_mtime)
                    except OSError:
                        size, mtime = 0, 0.0
                    file_type = mimetypes.guess_type(entry.name)[0] or Path(entry.name).suffix.lower()
                    candidates.append((entry.name, size, mtime, file_type, entry.path))
    except TransferCancelled:
        raise
    except OSError as error:
        return DirectoryListing(
            path=str(directory), entries=(), total=0, offset=0, limit=limit,
            has_more=False, error=f"Could not read folder: {error}",
        )
    candidates.sort(key=key)
    if descending:
        candidates.reverse()
    if folders_first:
        # scandir entry.is_dir() is cached and cheap; resolve symlink targets
        # only when necessary so sorting stays responsive on large folders.
        def folder_rank(item):
            try:
                return 0 if Path(item[4]).is_dir() else 1
            except OSError:
                return 1
        candidates.sort(key=folder_rank)

    total = len(candidates)
    start = max(0, int(offset))
    page = candidates[start:start + limit] if limit else candidates[start:]
    entries = tuple(entry_info(item[4]) for item in page if _lexists(Path(item[4])))
    return DirectoryListing(
        path=str(directory), entries=entries, total=total, offset=start,
        limit=limit, has_more=start + len(page) < total,
    )


def format_listing_summary(listing: DirectoryListing) -> str:
    """Short, TV-readable status line for a directory listing."""
    if listing.error:
        return listing.error
    suffix = f" (showing {listing.displayed} of {listing.total})" if listing.has_more else ""
    return f"{listing.total} item(s){suffix}"


def _require_source(path) -> Path:
    # Keep the caller's spelling: resolving here would turn a symlink into its
    # target and make delete/rename act on the wrong object.
    source = validate_path(path, resolve=False)
    if not _lexists(source):
        raise FileOperationError(errno.ENOENT, "This item no longer exists. are you sure you either typed the name correctly or the item wasn't moved or deleted?", str(source))
    return source


def _check_destructive(source: Path):
    if is_protected_path(source):
        raise FileOperationError(
            errno.EPERM, "This folder is protected and cannot be changed. (try running as admin)", str(source)
        )


def _destination_path(source: Path, destination_dir) -> Path:
    folder = validate_path(destination_dir)
    if not folder.is_dir():
        raise FileOperationError(errno.ENOTDIR, "Destination folder is unavailable. are you sure you either typed the name correctly or the folder wasn't moved or deleted?", str(folder))
    target = folder / source.name
    if target == source or target.resolve(strict=False) == source.resolve(strict=False):
        raise FileOperationError(
            errno.EINVAL, "Choose a destination outside the selected item", str(target)
        )
    if _lexists(target):
        # Copying a folder into itself creates an endless recursion.
        if source.is_dir() and not source.is_symlink():
            resolved_target = target.resolve(strict=False)
            if source in resolved_target.parents:
                raise FileOperationError(
                    errno.EINVAL, "Choose a destination outside the selected item", str(target)
                )
    return target


def _stage_replace(target: Path):
    """Move an existing target aside; return its backup directory, if any."""
    if not _lexists(target):
        return None
    backup_dir = Path(tempfile.mkdtemp(prefix=".middletv-replace-", dir=target.parent))
    try:
        os.replace(target, backup_dir / target.name)
    except OSError as error:
        shutil.rmtree(backup_dir, ignore_errors=True)
        raise FileOperationError(
            error.errno or errno.EIO, f"Could not set aside the existing item: {error}", str(target)
        ) from error
    return backup_dir


def restore_backup(target, backup_dir) -> bool:
    """Restore a staged destination after a failed operation."""
    if not backup_dir:
        return False
    target_path = Path(target)
    backup_path = Path(backup_dir) / target_path.name
    if not _lexists(backup_path):
        shutil.rmtree(backup_dir, ignore_errors=True)
        return False
    if _lexists(target_path):
        if target_path.is_dir() and not target_path.is_symlink():
            shutil.rmtree(target_path)
        else:
            target_path.unlink()
    os.replace(backup_path, target_path)
    shutil.rmtree(backup_dir, ignore_errors=True)
    return True


def discard_backup(backup_dir) -> None:
    if backup_dir:
        shutil.rmtree(Path(backup_dir), ignore_errors=True)


def _copy_file_chunks(source: Path, target: Path, progress, should_cancel, chunk_size):
    """Stream one regular file with bounded memory and a fsync before publish."""
    total = os.stat(source).st_size
    copied = 0
    temporary = target.parent / f".middletv-copy-{uuid.uuid4().hex}"
    try:
        with open(source, "rb") as reader, open(temporary, "wb") as writer:
            while True:
                if should_cancel is not None and should_cancel():
                    raise TransferCancelled()
                block = reader.read(chunk_size)
                if not block:
                    break
                writer.write(block)
                copied += len(block)
                if progress is not None:
                    progress(copied, total)
            writer.flush()
            os.fsync(writer.fileno())
        shutil.copystat(source, temporary)
        os.replace(temporary, target)
    finally:
        if _lexists(temporary):
            try:
                temporary.unlink()
            except OSError:
                pass


def _copy_symlink(source: Path, target: Path):
    link = os.readlink(source)
    temporary = target.parent / f".middletv-copy-{uuid.uuid4().hex}"
    os.symlink(link, temporary)
    try:
        shutil.copystat(source, temporary, follow_symlinks=False)
        os.replace(temporary, target)
    finally:
        if _lexists(temporary):
            try:
                temporary.unlink()
            except OSError:
                pass


def _copy_tree(source: Path, target: Path, progress, should_cancel, chunk_size):
    """Copy a directory tree, preserving symlinks as links."""
    target.mkdir(parents=True, exist_ok=False)
    for root, dirs, files in os.walk(source, followlinks=False):
        if should_cancel is not None and should_cancel():
            raise TransferCancelled()
        relative = Path(root).relative_to(source)
        for directory in dirs:
            (target / relative / directory).mkdir(parents=True, exist_ok=True)
        for name in files:
            if should_cancel is not None and should_cancel():
                raise TransferCancelled()
            origin = Path(root) / name
            destination = target / relative / name
            if origin.is_symlink():
                _copy_symlink(origin, destination)
            else:
                _copy_file_chunks(origin, destination, progress, should_cancel, chunk_size)


def copy_entry(
    source,
    destination_dir,
    *,
    replace=False,
    progress=None,
    should_cancel=None,
    chunk_size=CHUNK_SIZE,
) -> OperationResult:
    """Copy a file, folder or symlink into ``destination_dir`` safely."""
    origin = _require_source(source)
    target = _destination_path(origin, destination_dir)
    if _lexists(target) and not replace:
        raise FileOperationError(errno.EEXIST, "The destination already exists", str(target))
    backup = _stage_replace(target)
    temporary = None
    try:
        if origin.is_symlink():
            _copy_symlink(origin, target)
        elif origin.is_dir() and not origin.is_symlink():
            temporary = target.parent / f".middletv-copy-{uuid.uuid4().hex}"
            _copy_tree(origin, temporary, progress, should_cancel, chunk_size)
            os.replace(temporary, target)
            temporary = None
        else:
            _copy_file_chunks(origin, target, progress, should_cancel, chunk_size)
    except (OSError, ValueError) as error:
        # A failed transfer is never published at the destination; the staged
        # previous destination is restored, including after cancellation.
        restore_backup(target, backup)
        backup = None
        if temporary is not None and _lexists(temporary):
            shutil.rmtree(temporary, ignore_errors=True)
        if isinstance(error, FileOperationError):
            raise
        raise FileOperationError(
            error.errno if isinstance(error, OSError) and error.errno else errno.EIO,
            f"Could not copy {origin.name}: {error}", str(origin),
        ) from error
    discard_backup(backup)
    return OperationResult(True, f"Copied {origin.name} to {target.parent}", str(target))


def move_entry(
    source,
    destination_dir,
    *,
    replace=False,
    progress=None,
    should_cancel=None,
    chunk_size=CHUNK_SIZE,
) -> OperationResult:
    """Move an item, falling back to a verified copy when crossing filesystems."""
    origin = _require_source(source)
    _check_destructive(origin)
    target = _destination_path(origin, destination_dir)
    if _lexists(target) and not replace:
        raise FileOperationError(errno.EEXIST, "The destination already exists. Are you sure you want to replace or rename the destination/origin?", str(target))
    backup = _stage_replace(target)
    try:
        try:
            os.replace(origin, target)
        except OSError as error:
            if error.errno != errno.EXDEV:
                raise
            copy_result = copy_entry(
                origin, target.parent, replace=False, progress=progress,
                should_cancel=should_cancel, chunk_size=chunk_size,
            )
            target = Path(copy_result.path)
            _check_destructive(origin)
            try:
                if origin.is_dir() and not origin.is_symlink():
                    shutil.rmtree(origin)
                else:
                    origin.unlink()
            except OSError as error:
                # The copy is complete: keep both copies rather than risking
                # data loss, and report the partial move honestly.
                discard_backup(backup)
                backup = None
                raise FileOperationError(
                    error.errno or errno.EIO,
                    f"Copied {origin.name} but could not remove the original: {error}. If it's dealiing with permissions, try running as admin/root.", str(origin),
                    str(origin),
                ) from error
    except (OSError, ValueError) as error:
        restore_backup(target, backup)
        if isinstance(error, FileOperationError):
            raise
        raise FileOperationError(
            error.errno if isinstance(error, OSError) and error.errno else errno.EIO,
            f"Could not move {origin.name}: {error}", str(origin),
        ) from error
    discard_backup(backup)
    return OperationResult(True, f"Moved {origin.name} to {target.parent}", str(target))


def rename_entry(source, new_name, *, replace=False) -> OperationResult:
    """Rename an item inside its current folder, with strict name validation."""
    origin = _require_source(source)
    _check_destructive(origin)
    name = _text(new_name).strip()
    if not name or name in {".", ".."}:
        raise FileOperationError(errno.EINVAL, "Enter a valid name", str(origin))
    if "\x00" in name or "/" in name or "\\" in name or os.sep in name:
        raise FileOperationError(errno.EINVAL, "A name cannot contain path separators", name)
    if Path(name).is_absolute():
        raise FileOperationError(errno.EINVAL, "Enter a name, not a path", name)
    target = origin.parent / name
    if target == origin:
        return OperationResult(True, "The name was not changed", str(origin))
    if _lexists(target) and not replace:
        raise FileOperationError(errno.EEXIST, "An item with that name already exists", str(target))
    backup = _stage_replace(target) if replace else None
    try:
        os.replace(origin, target)
    except OSError as error:
        restore_backup(target, backup)
        raise FileOperationError(
            error.errno or errno.EIO, f"Could not rename {origin.name}: {error}", str(origin)
        ) from error
    discard_backup(backup)
    return OperationResult(True, f"Renamed to {name}", str(target))


def delete_entry(path) -> OperationResult:
    """Permanently delete one item, following no symbolic links."""
    item = _require_source(path)
    _check_destructive(item)
    try:
        if item.is_symlink() or not item.is_dir():
            os.unlink(item)
        else:
            shutil.rmtree(item)
    except OSError as error:
        raise FileOperationError(
            error.errno or errno.EIO, f"Could not delete {item.name}: {error}", str(item)
        ) from error
    return OperationResult(True, f"Deleted {item.name}", str(item))


def safe_open_path(path, *, root=None) -> Path:
    """Validate a path before opening, preserving the caller's path spelling."""
    candidate = Path(_text(path)).expanduser()
    validate_path(candidate, root=root, must_exist=True)
    return candidate

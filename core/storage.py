"""Mounted removable-volume discovery and safe unmount commands."""

import platform
import plistlib
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QStorageInfo


@dataclass(frozen=True)
class StorageVolume:
    path: str
    name: str
    filesystem: str
    bytes_available: int


def _is_removable(path):
    system = platform.system()
    candidate = Path(path)
    if system == "Darwin":
        diskutil = shutil.which("diskutil")
        if candidate.parent != Path("/Volumes") or not diskutil:
            return False
        try:
            result = subprocess.run(
                [diskutil, "info", "-plist", str(candidate)],
                capture_output=True,
                timeout=4,
                check=False,
            )
            info = plistlib.loads(result.stdout) if result.returncode == 0 else {}
        except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException):
            return False
        return bool(info.get("Ejectable") or info.get("RemovableMedia")) and not info.get("Internal", False)
    if system == "Linux":
        findmnt = shutil.which("findmnt")
        if not findmnt:
            return False
        try:
            result = subprocess.run(
                [findmnt, "--noheadings", "--output", "SOURCE", "--target", str(candidate)],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        source = result.stdout.strip()
        if result.returncode or not source.startswith("/dev/"):
            return False
        block = (Path("/sys/class/block") / Path(source).name).resolve()
        for node in (block, block.parent, block.parent.parent):
            try:
                if (node / "removable").read_text(encoding="ascii").strip() == "1":
                    return True
            except OSError:
                continue
        return False
    if system == "Windows":
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(str(candidate)) == 2
        except (AttributeError, OSError):
            return False
    return False


def removable_volumes():
    volumes = []
    for storage in QStorageInfo.mountedVolumes():
        storage.refresh()
        path = storage.rootPath()
        if not path or not storage.isValid() or not storage.isReady() or not _is_removable(path):
            continue
        volumes.append(StorageVolume(
            path=path,
            name=storage.displayName() or Path(path).name or path,
            filesystem=storage.fileSystemType().decode(errors="replace") if isinstance(storage.fileSystemType(), bytes) else str(storage.fileSystemType()),
            bytes_available=storage.bytesAvailable(),
        ))
    return sorted(volumes, key=lambda volume: volume.name.lower())


def unmount_command(path):
    system = platform.system()
    if system == "Darwin":
        executable = shutil.which("diskutil")
        return [executable, "unmount", path] if executable else None
    if system == "Linux":
        findmnt, udisksctl = shutil.which("findmnt"), shutil.which("udisksctl")
        if not findmnt or not udisksctl:
            return None
        try:
            result = subprocess.run(
                [findmnt, "--noheadings", "--output", "SOURCE", "--target", path],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        source = result.stdout.strip()
        if result.returncode or not source or not source.startswith("/"):
            return None
        return [udisksctl, "unmount", "--block-device", source]
    return None

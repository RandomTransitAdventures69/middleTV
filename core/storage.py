"""Mounted removable-volume discovery and safe unmount commands."""

import platform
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
        return candidate.parent == Path("/Volumes")
    if system == "Linux":
        return any(str(candidate).startswith(prefix) for prefix in ("/media/", "/run/media/", "/mnt/"))
    if system == "Windows":
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(str(candidate)) in (2, 4)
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

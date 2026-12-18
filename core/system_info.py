"""Real system information for the middleTV About screen.

Every value is read from a live system source at runtime. Nothing is
hardcoded. When a source is unavailable the field reports ``unknown`` or an
empty list rather than fabricating data.
"""

from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any

try:  # psutil is a declared runtime dependency of the project.
    import psutil
except Exception:  # pragma: no cover - optional at import time, present in env
    psutil = None

BYTES_UNITS = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")


def _run(command: list[str]) -> str | None:
    """Run a command and return its stripped stdout, or ``None`` on failure."""
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return (result.stdout or "").strip()


def _read_file(path: str | Path) -> str | None:
    """Read a single text file, returning ``None`` when it cannot be read."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def format_bytes(value: int | float | None) -> str:
    """Format a byte count into a human-readable string."""
    if value is None:
        return "unknown"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "unknown"
    if value < 0:
        return "unknown"
    unit = BYTES_UNITS[0]
    for candidate in BYTES_UNITS[1:]:
        if value < 1024.0:
            break
        unit = candidate
        value /= 1024.0
    if unit == "B":
        return f"{int(value)} {unit}"
    return f"{value:.2f} {unit}"


def _memory_total() -> int | None:
    if psutil is not None:
        try:
            return psutil.virtual_memory().total
        except Exception:
            pass
    if platform.system() == "Darwin":
        raw = _run(["sysctl", "-n", "hw.memsize"])
        if raw:
            try:
                return int(raw)
            except ValueError:
                return None
    if platform.system() == "Linux":
        raw = _read_file("/proc/meminfo")
        if raw:
            for line in raw.splitlines():
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        try:
                            return int(parts[1]) * 1024
                        except ValueError:
                            return None
    return None


def _hardware_model() -> str:
    if platform.system() == "Darwin":
        raw = _run(["sysctl", "-n", "hw.model"])
        if raw:
            return raw
    if platform.system() == "Linux":
        for candidate in (
            "/sys/class/dmi/id/product_name",
            "/sys/class/dmi/id/board_name",
        ):
            raw = _read_file(candidate)
            if raw and raw.lower() not in ("", "to be filled", "default string"):
                return raw
    return platform.machine() or "unknown"


def _processor() -> str:
    processor = platform.processor()
    if processor and processor not in ("unknown", ""):
        return processor
    machine = platform.machine()
    if machine:
        return machine
    return "unknown"


def _storage() -> list[dict[str, Any]]:
    drives: list[dict[str, Any]] = []
    candidates = [Path.home(), Path("/")]
    seen = set()
    for root in candidates:
        try:
            resolved = root.resolve()
        except OSError:
            continue
        if str(resolved) in seen:
            continue
        seen.add(str(resolved))
        try:
            total, used, free = shutil.disk_usage(resolved)
        except OSError:
            continue
        drives.append({
            "mount": str(resolved),
            "total": total,
            "used": used,
            "free": free,
            "total_human": format_bytes(total),
            "used_human": format_bytes(used),
            "free_human": format_bytes(free),
        })
    if psutil is not None:
        try:
            for part in psutil.disk_partitions(all=False):
                if part.device in ("none", "none,") or not part.mountpoint:
                    continue
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                except OSError:
                    continue
                if any(d["mount"] == part.mountpoint for d in drives):
                    continue
                drives.append({
                    "mount": part.mountpoint,
                    "total": usage.total,
                    "used": usage.used,
                    "free": usage.free,
                    "total_human": format_bytes(usage.total),
                    "used_human": format_bytes(usage.used),
                    "free_human": format_bytes(usage.free),
                })
        except Exception:
            pass
    return drives


def _network() -> dict[str, Any]:
    info: dict[str, Any] = {
        "hostname": "unknown",
        "fqdn": "unknown",
        "interfaces": [],
    }
    try:
        info["hostname"] = socket.gethostname() or "unknown"
    except OSError:
        pass
    try:
        info["fqdn"] = socket.getfqdn() or "unknown"
    except OSError:
        pass
    if psutil is not None:
        try:
            for name, addrs in psutil.net_if_addrs().items():
                if not addrs:
                    continue
                addresses = []
                for addr in addrs:
                    family = str(getattr(addr.family, "name", addr.family))
                    address = addr.address
                    if not address or address.startswith("127."):
                        continue
                    # Omit link-layer (MAC) hardware identifiers.
                    if family in ("AF_LINK", "AF_PACKET"):
                        continue
                    addresses.append({
                        "family": family,
                        "address": address,
                    })
                if addresses:
                    info["interfaces"].append({
                        "name": name,
                        "addresses": addresses,
                    })
        except Exception:
            pass
    return info


def get_system_info() -> dict[str, Any]:
    """Return a snapshot of the running system, section by section."""
    uname = platform.uname()

    memory_total = _memory_total()
    memory_available: int | None = None
    if psutil is not None:
        try:
            memory_available = psutil.virtual_memory().available
        except Exception:
            memory_available = None

    return {
        "operating_system": {
            "name": platform.system() or "unknown",
            "release": platform.release() or "unknown",
            "version": platform.version() or "unknown",
            "kernel": platform.release() or "unknown",
        },
        "hardware": {
            "model": _hardware_model(),
            "processor": _processor(),
            "architecture": uname.machine or "unknown",
            "cpu_count": os.cpu_count() or "unknown",
        },
        "memory": {
            "total": memory_total,
            "total_human": format_bytes(memory_total),
            "available": memory_available,
            "available_human": format_bytes(memory_available),
        },
        "storage": _storage(),
        "network": _network(),
        "runtime": {
            "python": platform.python_version() or "unknown",
            "implementation": platform.python_implementation() or "unknown",
            "executable": sys_executable(),
        },
    }


def sys_executable() -> str:
    """Return the running Python executable path."""
    try:
        import sys
        return sys.executable or "unknown"
    except Exception:
        return "unknown"

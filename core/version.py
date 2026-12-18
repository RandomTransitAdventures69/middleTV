"""MiddleTV version and build metadata.

All displayed values come from the actual running build, never from a
hardcoded stale constant. A baked release metadata file (written at package
time) takes precedence; development builds fall back to ``git describe`` so
the reported version always matches the checked-out source.

Missing or unreadable metadata degrades gracefully to ``unknown`` rather than
fabricating a version number.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
RELEASE_META_PATH = BASE_DIR / "core" / "_release_meta.json"

logger = logging.getLogger(__name__)

# Defaults used when no build metadata can be determined at all.
DEFAULT_VERSION = "0.0.0"
DEFAULT_BUILD = "unknown"
DEFAULT_CHANNEL = "unknown"
DEFAULT_COMMIT = "unknown"


def _read_release_meta() -> dict[str, Any] | None:
    """Read baked release metadata written at package time, if present."""
    try:
        data = json.loads(RELEASE_META_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _git_describe() -> str | None:
    """Return ``git describe --tags`` output, or ``None`` when unavailable."""
    try:
        result = subprocess.run(
            ["git", "describe", "--tags", "--always"],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    describe = (result.stdout or "").strip()
    return describe or None


def _parse_describe(describe: str) -> dict[str, Any]:
    """Parse ``git describe --tags --always`` output into version fields.

    Examples:
        ``beta-25-gdb0f3ec``     -> version beta, build 25, commit db0f3ec
        ``v1.2.3``               -> version 1.2.3, release channel
        ``db0f3ec``              -> commit-only fallback (no tags)
    """
    info = {
        "version": DEFAULT_VERSION,
        "build": DEFAULT_BUILD,
        "channel": DEFAULT_CHANNEL,
        "commit": DEFAULT_COMMIT,
        "dirty": True,
    }
    if not describe:
        return info

    parts = describe.split("-")
    if len(parts) == 1:
        # Either a raw commit hash or a lightweight annotated tag with no commits.
        commit = parts[0]
        info["commit"] = commit
        info["version"] = commit
        info["build"] = "0"
        info["channel"] = "development"
        return info

    if len(parts) >= 3 and parts[-1].startswith("g"):
        # <tag>-<commits-ahead>-g<commit>[-dirty]
        tag = "-".join(parts[:-2])
        commits_ahead = parts[-2]
        commit = parts[-1][1:]
        info["version"] = tag or DEFAULT_VERSION
        info["build"] = commits_ahead
        info["commit"] = commit
        info["channel"] = "release" if commits_ahead == "0" else "development"
        if len(parts) == 4 and parts[-1] == "dirty":
            info["dirty"] = True
        return info

    info["version"] = describe
    info["build"] = "0"
    return info


def get_version_info() -> dict[str, Any]:
    """Return the running build's version metadata.

    Keys: ``version``, ``build``, ``channel``, ``commit``, ``dirty``,
    ``is_release``, ``is_dev``, ``source``.
    """
    info = {
        "version": DEFAULT_VERSION,
        "build": DEFAULT_BUILD,
        "channel": DEFAULT_CHANNEL,
        "commit": DEFAULT_COMMIT,
        "dirty": True,
        "is_release": False,
        "is_dev": True,
        "source": "unknown",
    }

    # 1. Baked release metadata (authoritative for shipped builds).
    meta = _read_release_meta()
    if isinstance(meta, dict):
        info.update({
            "version": str(meta.get("version", DEFAULT_VERSION)),
            "build": str(meta.get("build", DEFAULT_BUILD)),
            "channel": str(meta.get("channel", DEFAULT_CHANNEL)),
            "commit": str(meta.get("commit", DEFAULT_COMMIT)),
            "dirty": bool(meta.get("dirty", False)),
            "source": "release_meta",
        })
        info["is_release"] = info["channel"] == "release" and info["build"] == "0"
        info["is_dev"] = not info["is_release"]
        return info

    # 2. Development build: read git.
    describe = _git_describe()
    if describe:
        parsed = _parse_describe(describe)
        info.update(parsed)
        info["source"] = "git"
        info["is_release"] = info["channel"] == "release" and info["build"] == "0"
        info["is_dev"] = not info["is_release"]
        return info

    # 3. Nothing readable: report unknown rather than fabricating.
    info["source"] = "unknown"
    return info


def get_version_string() -> str:
    """Human-friendly version string for display."""
    info = get_version_info()
    version = info["version"]
    build = info["build"]
    channel = info["channel"]
    if build and build not in ("0", DEFAULT_BUILD):
        return f"{version} (build {build})"
    return version


def get_full_version_string() -> str:
    """Detailed version string including channel and commit."""
    info = get_version_info()
    parts = [info["version"]]
    build = info["build"]
    if build and build not in ("0", DEFAULT_BUILD):
        parts.append(f"build {build}")
    channel = info["channel"]
    if channel and channel != DEFAULT_CHANNEL:
        parts.append(f"[{channel}]")
    commit = info["commit"]
    if commit and commit != DEFAULT_COMMIT:
        parts.append(commit[:7])
    return " ".join(parts)

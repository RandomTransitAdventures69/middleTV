"""Third-party license and attribution information.

Licenses are read from the installed distributions' own metadata at runtime
rather than hardcoded, so the About screen only claims what is actually
verifiable. Distributions with no license metadata are reported as such
instead of asserting compliance.
"""

from __future__ import annotations

from importlib.metadata import distributions
from typing import Any


def get_third_party_licenses() -> list[dict[str, Any]]:
    """Return verified license/attribution entries for installed packages.

    Each entry: ``name``, ``version``, ``license``. Packages that declare no
    license report ``"Not specified"`` so compliance is never overclaimed.
    """
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for dist in distributions():
        name = dist.metadata.get("Name") or dist.metadata.get("name") or ""
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        version = dist.metadata.get("Version") or "unknown"
        license_ = (
            dist.metadata.get("License")
            or dist.metadata.get("License-Expression")
            or "Not specified"
        )
        entries.append({
            "name": name,
            "version": version,
            "license": license_.strip() or "Not specified",
        })
    entries.sort(key=lambda item: item["name"].lower())
    return entries

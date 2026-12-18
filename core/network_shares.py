"""Network share validation and native OS path mapping; credentials stay with the OS."""

import re
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit


class NetworkShareError(ValueError):
    pass


@dataclass(frozen=True)
class SMBShare:
    host: str
    share: str
    url: str

    @property
    def scheme(self):
        return "smb"

    @property
    def windows_path(self):
        return "\\\\" + self.host + "\\" + self.share.replace("/", "\\")


@dataclass(frozen=True)
class NFSShare:
    host: str
    share: str
    url: str

    @property
    def scheme(self):
        return "nfs"

    @property
    def windows_path(self):
        # Windows has no universal UNC form for NFS; defer to the host OS
        # handler rather than fabricating a path.
        return self.url


def _validate_url(value, scheme):
    """Validate a share URL and return (host, unquoted path parts)."""
    if not isinstance(value, str) or not value.strip():
        raise NetworkShareError("Enter a network share address.")
    address = value.strip()
    try:
        parsed = urlsplit(address)
        host = parsed.hostname
        _ = parsed.port
    except ValueError as error:
        raise NetworkShareError(f"Invalid network address: {error}") from error
    parts = [unquote(part) for part in parsed.path.split("/") if part]
    if (
        parsed.scheme.lower() != scheme
        or not host
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not parts
        or any(part in {".", ".."} or not part for part in parts)
        or any(any(ord(char) < 32 for char in part) for part in parts)
    ):
        raise NetworkShareError(
            f"Use {scheme}://server/{'share' if scheme == 'smb' else 'export'} "
            "without credentials, query strings, or parent-folder segments."
        )
    return host, parts


def parse_smb_share(value):
    """Validate an SMB share address (credentials are handled by the host OS)."""
    if not isinstance(value, str) or not value.strip():
        raise NetworkShareError("Enter an SMB address such as smb://server/share.")
    address = value.strip()
    if address.startswith("\\\\"):
        address = "smb://" + address.lstrip("\\").replace("\\", "/")
    elif "://" not in address:
        address = "smb://" + address
    host, parts = _validate_url(address, "smb")
    share_path = "/".join(quote(part, safe="") for part in parts)
    return SMBShare(host, "/".join(parts), f"smb://{host}/{share_path}")


def parse_nfs_share(value):
    """Validate an NFS export address (``nfs://host/export`` or ``host:/export``)."""
    if not isinstance(value, str) or not value.strip():
        raise NetworkShareError("Enter an NFS address such as nfs://server/export.")
    address = value.strip()
    if address.startswith("nfs://") or "://" in address:
        pass
    elif re.match(r"^[^\\/:\s]+:/", address):
        address = "nfs://" + address.replace(":", "/", 1)
    else:
        address = "nfs://" + address
    host, parts = _validate_url(address, "nfs")
    export_path = "/".join(quote(part, safe="") for part in parts)
    return NFSShare(host, "/".join(parts), f"nfs://{host}/{export_path}")


def parse_network_share(value):
    """Validate either SMB or NFS; reject anything else with a clear message."""
    if not isinstance(value, str) or not value.strip():
        raise NetworkShareError("Enter a network share address.")
    address = value.strip()
    if address.startswith("\\\\") or "://" not in address:
        # A bare address without a colon is the existing SMB shortcut.
        if ":" not in address:
            return parse_smb_share(address)
    lowered = address.lower()
    if lowered.startswith("smb://") or lowered.startswith("\\\\"):
        return parse_smb_share(address)
    if lowered.startswith("nfs://") or re.match(r"^[^\\/:\s]+:/", address):
        return parse_nfs_share(address)
    raise NetworkShareError("Use smb://server/share or nfs://server/export.")

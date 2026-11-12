"""SMB share validation and native OS path mapping; credentials stay with the OS."""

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
    def windows_path(self):
        return "\\\\" + self.host + "\\" + self.share.replace("/", "\\")


def parse_smb_share(value):
    if not isinstance(value, str) or not value.strip():
        raise NetworkShareError("Enter an SMB address such as smb://server/share.")
    address = value.strip()
    if address.startswith("\\\\"):
        address = "smb://" + address.lstrip("\\").replace("\\", "/")
    elif "://" not in address:
        address = "smb://" + address
    try:
        parsed = urlsplit(address)
        host = parsed.hostname
        _ = parsed.port
    except ValueError as error:
        raise NetworkShareError(f"Invalid SMB address: {error}") from error
    parts = [unquote(part) for part in parsed.path.split("/") if part]
    if (
        parsed.scheme.lower() != "smb"
        or not host
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not parts
        or any(part in {".", ".."} or not part for part in parts)
        or any(any(ord(char) < 32 for char in part) for part in parts)
    ):
        raise NetworkShareError("Use smb://server/share without credentials, query strings, or parent-folder segments.")
    share_path = "/".join(quote(part, safe="") for part in parts)
    return SMBShare(host, "/".join(parts), f"smb://{host}/{share_path}")

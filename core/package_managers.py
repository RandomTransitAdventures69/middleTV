"""Allow-listed host package managers and application catalog."""

import platform
import shutil
from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogApp:
    name: str
    description: str
    executable_names: tuple
    packages: dict


CATALOG = (
    CatalogApp("VLC", "Play local media files, playlists, and network streams.", ("vlc", "vlc.exe"), {
        "apt": "vlc", "dnf": "vlc", "pacman": "vlc", "brew": "vlc", "winget": "VideoLAN.VLC",
    }),
    CatalogApp("FFmpeg", "Media metadata and conversion command-line tools.", ("ffmpeg", "ffmpeg.exe"), {
        "apt": "ffmpeg", "dnf": "ffmpeg", "pacman": "ffmpeg", "brew": "ffmpeg", "winget": "Gyan.FFmpeg.Shared",
    }),
    CatalogApp("Firefox", "Open-source web browser.", ("firefox", "firefox.exe"), {
        "apt": "firefox", "dnf": "firefox", "pacman": "firefox", "brew": "firefox", "winget": "Mozilla.Firefox",
    }),
    CatalogApp("Tailscale", "Connect securely to your existing Tailnet.", ("tailscale", "tailscale.exe"), {
        "apt": "tailscale", "dnf": "tailscale", "pacman": "tailscale", "brew": "tailscale", "winget": "tailscale.tailscale",
    }),
)


class PackageManager:
    def __init__(self, name):
        self.name = name

    @classmethod
    def detect(cls):
        system = platform.system()
        candidates = {
            "Linux": ("apt", ("apt-get",)), "Darwin": ("brew", ("brew",)),
            "Windows": ("winget", ("winget",)),
        }
        expected = candidates.get(system)
        if not expected:
            return None
        default, executables = expected
        order = ("apt", "dnf", "pacman") if system == "Linux" else (default,)
        for name in order:
            command = {
                "apt": "apt-get", "dnf": "dnf", "pacman": "pacman",
                "brew": "brew", "winget": "winget",
            }[name]
            if shutil.which(command):
                return cls(name)
        return None

    def executable(self):
        return {
            "apt": "apt-get", "dnf": "dnf", "pacman": "pacman",
            "brew": "brew", "winget": "winget",
        }[self.name]

    def supports(self, app):
        return self.name in app.packages

    def installed(self, app):
        return any(shutil.which(name) for name in app.executable_names)

    def command(self, action, app):
        if action not in {"install", "uninstall"}:
            raise ValueError("Only install and uninstall operations are supported.")
        package = app.packages.get(self.name)
        if not package:
            return None
        if self.name == "apt":
            if not shutil.which("pkexec"):
                return None
            operation = "install" if action == "install" else "remove"
            return ["pkexec", "apt-get", operation, "-y", package]
        if self.name == "dnf":
            if not shutil.which("pkexec"):
                return None
            operation = "install" if action == "install" else "remove"
            return ["pkexec", "dnf", operation, "-y", package]
        if self.name == "pacman":
            if not shutil.which("pkexec"):
                return None
            return ["pkexec", "pacman", "-S" if action == "install" else "-R", "--noconfirm", package]
        if self.name == "brew":
            return ["brew", "install" if action == "install" else "uninstall", package]
        if self.name == "winget":
            if action == "install":
                return ["winget", "install", "--exact", "--id", package, "--silent", "--accept-package-agreements", "--accept-source-agreements"]
            return ["winget", "uninstall", "--exact", "--id", package, "--silent", "--accept-source-agreements"]
        return None

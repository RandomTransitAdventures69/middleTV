"""Safe access to the user's existing Tailscale CLI installation."""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

class TailscaleError(RuntimeError):
    pass


@dataclass
class TailscaleStatus:
    installed: bool
    connected: bool = False
    state: str = "Unavailable"
    tailnet: str = ""
    device_name: str = ""
    addresses: tuple = ()
    devices: tuple = ()


def find_tailscale():
    executable = shutil.which("tailscale") or shutil.which("tailscale.exe")
    if executable:
        return executable
    candidates = []
    if os.name == "nt":
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if not root:
                continue
            candidates.append(Path(root) / "Tailscale" / "tailscale.exe")
    elif os.name == "posix":
        candidates.append(Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale"))
    return next((str(path) for path in candidates if path.is_file()), None)


class TailscaleClient:
    def __init__(self, executable=None):
        self.executable = executable or find_tailscale()

    def status(self):
        if not self.executable:
            return TailscaleStatus(False, state="Tailscale CLI is not installed or not on PATH")
        try:
            result = subprocess.run(
                [self.executable, "status", "--json"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise TailscaleError(f"Could not query Tailscale: {error}") from error
        if result.returncode:
            detail = result.stderr.strip() or result.stdout.strip()
            raise TailscaleError(detail or f"Tailscale exited with status {result.returncode}")
        return parse_status(result.stdout)

    def connect(self):
        return self._run("up")

    def disconnect(self):
        return self._run("down")

    def _run(self, action):
        if not self.executable:
            raise TailscaleError("Install Tailscale and make its CLI available on PATH first.")
        try:
            result = subprocess.run(
                [self.executable, action],
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise TailscaleError(f"Tailscale could not {action}: {error}") from error
        if result.returncode:
            detail = result.stderr.strip() or result.stdout.strip()
            raise TailscaleError(detail or f"Tailscale {action} failed (exit {result.returncode}).")
        return result.stdout.strip() or f"Tailscale {action} completed."

def parse_status(output):
    try:
        data = json.loads(output)
    except json.JSONDecodeError as error:
        raise TailscaleError("Tailscale returned an invalid status response.") from error
    if not isinstance(data, dict):
        raise TailscaleError("Tailscale returned an invalid status response.")
    raw_self = data.get("Self")
    self_status = raw_self if isinstance(raw_self, dict) else {}
    backend_state = data.get("BackendState") or "Unknown"
    peers = data.get("Peer") or {}
    if not isinstance(peers, dict):
        raise TailscaleError("Tailscale returned an invalid status response.")
    devices = []
    for peer in peers.values():
        if not isinstance(peer, dict):
            continue
        devices.append({
            "name": peer.get("DNSName", "").rstrip(".") or peer.get("HostName", "Unknown device"),
            "hostname": peer.get("HostName", ""),
            "addresses": peer.get("TailscaleIPs") or [],
            "online": bool(peer.get("Online")),
            "os": peer.get("OS", ""),
        })
    addresses = tuple(self_status.get("TailscaleIPs") or [])
    tailnet = data.get("CurrentTailnet")
    tailnet_name = tailnet.get("Name", "") if isinstance(tailnet, dict) else ""
    return TailscaleStatus(
        installed=True,
        connected=backend_state == "Running" and bool(self_status),
        state=backend_state,
        tailnet=tailnet_name,
        device_name=self_status.get("DNSName", "").rstrip(".") or self_status.get("HostName", ""),
        addresses=addresses,
        devices=tuple(sorted(devices, key=lambda device: device["name"].lower())),
    )

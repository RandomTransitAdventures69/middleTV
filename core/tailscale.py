"""Safe access to the user's existing Tailscale CLI installation."""

import json
import shutil
import subprocess
from dataclasses import dataclass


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


class TailscaleClient:
    def __init__(self, executable=None):
        self.executable = executable or shutil.which("tailscale")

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
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise TailscaleError("Tailscale returned an invalid status response.") from error
        self_status = data.get("Self") or {}
        backend_state = data.get("BackendState") or "Unknown"
        peers = data.get("Peer") or {}
        devices = []
        for peer in peers.values():
            devices.append({
                "name": peer.get("DNSName", "").rstrip(".") or peer.get("HostName", "Unknown device"),
                "hostname": peer.get("HostName", ""),
                "addresses": peer.get("TailscaleIPs") or [],
                "online": bool(peer.get("Online")),
                "os": peer.get("OS", ""),
            })
        addresses = tuple(self_status.get("TailscaleIPs") or [])
        return TailscaleStatus(
            installed=True,
            connected=backend_state == "Running" and bool(self_status),
            state=backend_state,
            tailnet=(data.get("CurrentTailnet") or {}).get("Name", ""),
            device_name=self_status.get("DNSName", "").rstrip(".") or self_status.get("HostName", ""),
            addresses=addresses,
            devices=tuple(sorted(devices, key=lambda device: device["name"].lower())),
        )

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

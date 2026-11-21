"""Optional VLC playback and FFprobe metadata support."""

import json
import os
import re
import shutil
import socket
import subprocess
from pathlib import Path
from urllib.parse import urlparse

def find_vlc():
    executable = shutil.which("vlc") or shutil.which("vlc.exe")
    if executable:
        return executable
    if os.name == "nt":
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if root:
                candidate = Path(root) / "VideoLAN" / "VLC" / "vlc.exe"
                if candidate.is_file():
                    return str(candidate)
    if os.name == "posix":
        candidate = Path("/Applications/VLC.app/Contents/MacOS/VLC")
        if candidate.is_file():
            return str(candidate)
    return None


def is_media_source(value):
    text = str(value)
    if re.match(r"^[A-Za-z]:[\\/]", text):
        return Path(text).suffix.lower() in MEDIA_EXTENSIONS
    parsed = urlparse(text)
    if parsed.scheme and parsed.scheme != "file":
        return parsed.scheme.lower() in {"http", "https", "rtsp", "rtmp", "udp", "rtp", "mms"}
    return Path(parsed.path if parsed.scheme == "file" else text).suffix.lower() in MEDIA_EXTENSIONS


MEDIA_EXTENSIONS = {
    ".3gp", ".aac", ".ac3", ".aiff", ".alac", ".amr", ".ape", ".avi",
    ".flac", ".flv", ".m2ts", ".m4a", ".m4b", ".m4v", ".mkv", ".mov",
    ".mp3", ".mp4", ".mpeg", ".mpg", ".m3u", ".m3u8", ".ogg", ".opus",
    ".ts", ".wav", ".webm", ".wma", ".wmv", ".wv",
}


class VLCPlayer:
    def __init__(self):
        self.executable = find_vlc()
        self.process = None
        self.port = None

    def play(self, source):
        if not self.executable:
            raise RuntimeError("VLC is not installed or could not be found. Install VLC or choose another player.")
        source_text = str(source)
        parsed = urlparse(source_text)
        is_windows_path = bool(re.match(r"^[A-Za-z]:[\\/]", source_text))
        if parsed.scheme and parsed.scheme != "file" and not is_windows_path:
            if not is_media_source(source_text):
                raise ValueError(f"VLC does not support this URL scheme: {parsed.scheme}")
            target = source_text
        else:
            target_path = Path(parsed.path if parsed.scheme == "file" else source_text).expanduser().resolve()
            if not target_path.exists():
                raise FileNotFoundError(f"Media file does not exist: {target_path}")
            if not is_media_source(target_path):
                raise ValueError(f"Unsupported media file: {target_path.name}")
            target = str(target_path)
        self.stop()
        sock = socket.socket()
        try:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        finally:
            sock.close()
        args = [
            self.executable,
            "--no-one-instance",
            "--extraintf", "rc",
            "--rc-host", f"127.0.0.1:{self.port}",
            "--no-rc-quiet",
            target,
        ]
        try:
            self.process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            self.process = None
            raise RuntimeError(f"Could not start VLC: {error}") from error
        return self.process

    def control(self, command):
        if command not in {"pause", "play", "stop", "next", "prev"}:
            raise ValueError("Unsupported VLC control.")
        if self.process is None or self.process.poll() is not None:
            self.process = None
            raise RuntimeError("VLC is not currently playing media.")
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=1.5) as connection:
                connection.sendall((command + "\n").encode("ascii"))
        except OSError as error:
            raise RuntimeError(f"Could not control VLC: {error}") from error
        if command == "stop":
            self.stop()

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            try:
                if self.port:
                    with socket.create_connection(("127.0.0.1", self.port), timeout=0.4) as connection:
                        connection.sendall(b"quit\n")
            except OSError:
                self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
        self.process = None


def probe_media(path):
    executable = shutil.which("ffprobe")
    if not executable:
        return None
    try:
        result = subprocess.run(
            [executable, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    return probe_media_output(result.stdout)


def probe_media_output(output):
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return None
    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), {})
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), {})
    details = []
    if video:
        details.append(f"{video.get('width', '?')} x {video.get('height', '?')}")
        if video.get("codec_name"):
            details.append(video["codec_name"])
    elif audio and audio.get("codec_name"):
        details.append(audio["codec_name"])
    try:
        if fmt.get("duration"):
            details.append(f"{int(float(fmt['duration']))} sec")
    except (TypeError, ValueError, OverflowError):
        pass
    return ", ".join(details) or None

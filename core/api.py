"""Shared, credential-aware HTTP integration helpers."""

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit

import shiboken6
from PySide6.QtCore import QByteArray, QObject, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from core.config import load_config
from core.profile_manager import profile_config


logger = logging.getLogger(__name__)


class APIIntegrationError(RuntimeError):
    pass


def _callback_receiver_alive(callback):
    """Return False when a bound slot's QObject receiver has been deleted."""
    receiver = getattr(callback, "__self__", None)
    if receiver is None:
        return True
    try:
        return bool(shiboken6.isValid(receiver))
    except TypeError:
        return True


def _invoke(callback, *args):
    if not _callback_receiver_alive(callback):
        return
    try:
        callback(*args)
    except RuntimeError as error:
        logger.warning("Network callback could not be delivered: %s", error)


@dataclass(frozen=True)
class Service:
    base_url: str
    credential_key: str = ""
    credential_parameter: str = ""
    credential_header: str = ""


class APIIntegrations(QObject):
    """Registry for reusable HTTP APIs; secrets are read only from user config."""

    def __init__(self, parent=None, profile_manager=None):
        super().__init__(parent)
        self.profile_manager = profile_manager
        self.network = None
        # Diagnostics for the most recent request. Secrets are never stored.
        self.last_url = ""
        self.last_status = None
        self.last_response_body = ""
        self.last_headers = {}
        self.services = {
            "youtube": Service(
                "https://www.googleapis.com/youtube/v3",
                "youtube_api_key",
                credential_parameter="key",
            ),
        }

    def register(self, name, service):
        if not name or not isinstance(service, Service):
            raise ValueError("A service name and Service definition are required.")
        self.services[name] = service

    @staticmethod
    def build_url(base_url, path, params=None):
        """Build a URL from separate parts, rejecting malformed whitespace.

        ``rstrip('/')``/``lstrip('/')`` alone do not remove spaces. A stray
        space in either part used to survive into the request target and produce
        URLs such as ``https://api.spotify.com/v1/ search``. Normalizing here
        keeps query values encoded by ``urlencode`` and guarantees the final
        URL contains no literal whitespace.
        """
        base = str(base_url or "").strip()
        segment = str(path or "").strip()
        url = base.rstrip("/")
        if segment:
            url += "/" + segment.lstrip("/")
        if any(character.isspace() for character in url):
            raise APIIntegrationError(f"API URL contains whitespace: {url!r}")
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise APIIntegrationError(f"Invalid API URL: {url!r}")
        if params:
            url += ("&" if "?" in url else "?") + urlencode(params, doseq=True)
        if any(character.isspace() for character in url):
            raise APIIntegrationError(f"API URL contains whitespace: {url!r}")
        return url

    def _prepare(self, service_name, path, method, params, body, headers):
        self.last_url = ""
        self.last_status = None
        self.last_response_body = ""
        self.last_headers = {}
        service = self.services.get(service_name)
        if service is None:
            raise APIIntegrationError(f"Unknown API integration: {service_name}")
        query = dict(params or {})
        request_headers = {"User-Agent": "MiddleTV"}
        request_headers.update(headers or {})
        # Apply any active-profile service overrides on top of the global
        # configuration. ``base`` keeps the patched load_config in tests.
        config = profile_config(manager=self.profile_manager, base=load_config())
        credential = config.get(service.credential_key, "") if service.credential_key else ""
        if service.credential_key and not credential:
            raise APIIntegrationError(f"Configure the {service_name} credential in MiddleTV Settings.")
        if credential and service.credential_parameter:
            query[service.credential_parameter] = credential
        if credential and service.credential_header:
            request_headers[service.credential_header] = credential
        url = self.build_url(service.base_url, path, query)
        self.last_url = url
        self.last_headers = {
            name: ("<redacted>" if name.lower() == "authorization" else value)
            for name, value in request_headers.items()
        }
        self.last_status = None
        self.last_response_body = ""
        if body is None:
            payload = None
        elif isinstance(body, bytes):
            payload = body
        elif isinstance(body, str):
            payload = body.encode("utf-8")
        else:
            payload = json.dumps(body).encode("utf-8")
        if payload is not None:
            request_headers.setdefault("Content-Type", "application/json")
        return url, request_headers, payload

    def request_json(self, service_name, path="", *, method="GET", params=None, body=None, headers=None, timeout=15):
        url, request_headers, payload = self._prepare(service_name, path, method, params, body, headers)
        request = urllib.request.Request(url, data=payload, headers=request_headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
                self.last_status = response.status
                self.last_response_body = raw
                return json.loads(raw)
        except urllib.error.HTTPError as error:
            detail = error.read(2048).decode("utf-8", errors="replace").strip()
            self.last_status = error.code
            self.last_response_body = detail
            message = f"API request failed with HTTP {error.code}"
            raise APIIntegrationError(f"{message}: {detail}" if detail else message) from error
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
            raise APIIntegrationError(f"Could not complete the {service_name} request: {error}") from error

    def request_async(
        self, service_name, path="", *, on_success, on_error, method="GET",
        params=None, body=None, headers=None, timeout=15,
    ):
        try:
            url, request_headers, payload = self._prepare(service_name, path, method, params, body, headers)
        except APIIntegrationError as error:
            on_error(str(error))
            return None
        if self.network is None:
            self.network = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(max(1, int(timeout * 1000)))
        for name, value in request_headers.items():
            request.setRawHeader(name.encode("ascii"), value.encode("utf-8"))
        if method.upper() == "GET" and payload is None:
            reply = self.network.get(request)
        elif method.upper() == "POST":
            reply = self.network.post(request, QByteArray(payload or b""))
        else:
            reply = self.network.sendCustomRequest(request, method.upper().encode("ascii"), QByteArray(payload or b""))

        def finish():
            try:
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                status_code = status if isinstance(status, int) else None
                network_error = reply.error()
                # Aborted/network failures have no readable body. Qt maps some
                # HTTP status codes into NetworkError values, so a real status
                # still takes priority and its body is captured for diagnostics.
                if network_error != QNetworkReply.NetworkError.NoError and (
                    status_code is None or status_code < 400
                ):
                    raise APIIntegrationError(
                        f"Could not complete the {service_name} request: {reply.errorString()}"
                    )
                response = bytes(reply.readAll()).decode("utf-8", errors="replace")
                self.last_status = status_code
                self.last_response_body = response
                if status_code is not None and status_code >= 400:
                    raise APIIntegrationError(
                        f"API request failed with HTTP {status_code}: {response[:2048]}"
                    )
                # Spotify's playback endpoints return 204 No Content. Treat an
                # empty body as an empty result instead of a JSON error.
                _invoke(on_success, json.loads(response) if response.strip() else {})
            except (APIIntegrationError, json.JSONDecodeError) as error:
                _invoke(on_error, str(error))
            finally:
                try:
                    reply.deleteLater()
                except RuntimeError:
                    pass

        reply.finished.connect(finish)
        return reply

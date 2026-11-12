"""Shared, credential-aware HTTP integration helpers."""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlencode

from PySide6.QtCore import QByteArray, QObject, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from core.config import load_config


class APIIntegrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Service:
    base_url: str
    credential_key: str = ""
    credential_parameter: str = ""
    credential_header: str = ""


class APIIntegrations(QObject):
    """Registry for reusable HTTP APIs; secrets are read only from user config."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.network = None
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

    def _prepare(self, service_name, path, method, params, body, headers):
        service = self.services.get(service_name)
        if service is None:
            raise APIIntegrationError(f"Unknown API integration: {service_name}")
        url = service.base_url.rstrip("/") + ("/" + path.lstrip("/") if path else "")
        query = dict(params or {})
        request_headers = {"User-Agent": "MiddleTV"}
        request_headers.update(headers or {})
        config = load_config()
        credential = config.get(service.credential_key, "") if service.credential_key else ""
        if service.credential_key and not credential:
            raise APIIntegrationError(f"Configure the {service_name} credential in MiddleTV Settings.")
        if credential and service.credential_parameter:
            query[service.credential_parameter] = credential
        if credential and service.credential_header:
            request_headers[service.credential_header] = credential
        if query:
            url += ("&" if "?" in url else "?") + urlencode(query)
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
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            detail = error.read(2048).decode("utf-8", errors="replace").strip()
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
                response = bytes(reply.readAll()).decode("utf-8", errors="replace")
                if status is not None and status >= 400:
                    raise APIIntegrationError(f"API request failed with HTTP {status}: {response[:2048]}")
                if reply.error() != QNetworkReply.NetworkError.NoError:
                    raise APIIntegrationError(
                        f"Could not complete the {service_name} request: {reply.errorString()}"
                    )
                on_success(json.loads(response))
            except (APIIntegrationError, json.JSONDecodeError) as error:
                on_error(str(error))
            finally:
                reply.deleteLater()

        reply.finished.connect(finish)
        return reply

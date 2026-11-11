"""Shared, credential-aware HTTP integration helpers."""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from core.config import load_config


class APIIntegrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Service:
    base_url: str
    credential_key: str = ""
    credential_parameter: str = ""
    credential_header: str = ""


class APIIntegrations:
    """Registry for reusable HTTP APIs; secrets are read only from user config."""

    def __init__(self):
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

    def request_json(self, service_name, path="", *, method="GET", params=None, body=None, headers=None, timeout=15):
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
            from urllib.parse import urlencode
            url += ("&" if "?" in url else "?") + urlencode(query)
        payload = None if body is None else json.dumps(body).encode("utf-8")
        if payload is not None:
            request_headers.setdefault("Content-Type", "application/json")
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

    def request_async(self, service_name, path="", *, on_success, on_error, **kwargs):
        task = _RequestTask(self, service_name, path, kwargs)
        task.signals.succeeded.connect(on_success)
        task.signals.failed.connect(on_error)
        QThreadPool.globalInstance().start(task)
        return task


class _RequestSignals(QObject):
    succeeded = Signal(object)
    failed = Signal(str)


class _RequestTask(QRunnable):
    def __init__(self, integrations, service_name, path, kwargs):
        super().__init__()
        self.integrations = integrations
        self.service_name = service_name
        self.path = path
        self.kwargs = kwargs
        self.signals = _RequestSignals()

    def run(self):
        try:
            result = self.integrations.request_json(self.service_name, self.path, **self.kwargs)
        except APIIntegrationError as error:
            self.signals.failed.emit(str(error))
        else:
            self.signals.succeeded.emit(result)

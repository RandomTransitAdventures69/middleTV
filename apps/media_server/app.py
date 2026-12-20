from html import escape

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget, QListWidgetItem, QTextBrowser, QLineEdit, QDialog, QDialogButtonBox
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from apps.base_app import BaseApp
from core.ui_feedback import show_info
from core.config import CONFIG_DIR, load_config
from core.media_servers import MediaServerConfigError, load_media_servers
from core.theme import get_theme, qcolor
from core.tv_ui import BACKGROUND, FOCUS, PANEL, TEXT, tv_button


class App(BaseApp):
    def __init__(self):
        super().__init__("Media Server - MiddleTV")
        self.stack_mode = "list"  # list, browser
        self.server = None
        self.server_config_error = None
        self._build()
        self.load_server()

    def servers_data(self):
        try:
            self.server_config_error = None
            return load_media_servers(CONFIG_DIR / "media_servers.json")
        except MediaServerConfigError as error:
            self.server_config_error = str(error)
            return {"servers": {}, "active_server": "", "primary_server": ""}

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)
        header = QHBoxLayout()
        self.title = QLabel("MEDIA SERVER")
        self.title.setObjectName("mediaTitle")
        self.status = QLabel()
        self.status.setObjectName("mediaStatus")
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.status.setWordWrap(True)
        header.addWidget(self.title); header.addStretch(); header.addWidget(self.status)
        root.addLayout(header)

        self.info = QTextBrowser()
        self.info.setObjectName("mediaInfo")
        self.info.setMaximumHeight(160)
        root.addWidget(self.info)

        controls = QHBoxLayout()
        self.open_btn = tv_button("Open Server", "mediaOpen")
        self.open_btn.setMinimumHeight(64)
        self.open_btn.clicked.connect(self.open_server)
        self.settings_hint = tv_button("Configure in Settings", "mediaConfigure")
        self.settings_hint.setMinimumHeight(64)
        self.settings_hint.clicked.connect(self._show_config_hint)
        controls.addWidget(self.open_btn); controls.addWidget(self.settings_hint); controls.addStretch()
        root.addLayout(controls)

        self.browser = QWebEngineView()
        self.browser.settings().setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, False)
        self.browser.settings().setAttribute(QWebEngineSettings.WebAttribute.Accelerated2dCanvasEnabled, False)
        root.addWidget(self.browser, 1)
        self.browser.setHtml(self._placeholder_html("Select a configured Plex or Jellyfin server."))
        self.setStyleSheet(
            f"""
            QWidget {{ background: {BACKGROUND}; }}
            QLabel#mediaTitle {{
                color: {TEXT}; font-size: 40px; font-weight: 800;
                letter-spacing: 3px;
            }}
            QLabel#mediaStatus {{ color: {FOCUS}; font-size: 18px; font-weight: 700; }}
            QTextBrowser#mediaInfo {{
                background: {PANEL}; color: {TEXT}; border-radius: 18px;
                padding: 12px; font-size: 16px;
            }}
            QPushButton#mediaOpen, QPushButton#mediaConfigure {{
                background: #003D7C; color: white; border-radius: 32px;
                padding: 0 28px; font-size: 18px; font-weight: 800;
            }}
            QPushButton#mediaOpen:focus, QPushButton#mediaConfigure:focus {{
                background: #2F7FD1; border: 3px solid {FOCUS};
            }}
            """
        )

    def _placeholder_html(self, text):
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
        background = qcolor(theme["panel_strong"])
        return (
            "<html><body style='background:{};color:{};font-family:{};padding:24px'>"
            "<h2>MiddleTV Media</h2><p>{}</p></body></html>"
        ).format(
            background.name(), theme["text"], theme["font"] or "sans-serif", text,
        )

    def load_server(self):
        cfg = load_config()
        data = self.servers_data()
        servers = data.get("servers", {})
        primary = cfg.get("primary_media_server") or data.get("primary_server") or data.get("active_server")
        if primary and primary in servers:
            self.server = servers[primary]
            self.server["id"] = primary
        elif servers:
            sid = next(iter(servers))
            self.server = servers[sid]; self.server["id"] = sid
        else:
            self.server = None
        self._render()

    def _render(self):
        if not self.server:
            self.setWindowTitle("Media Server - MiddleTV")
            self.title.setText("Jellyfin / Plex")
            self.status.setText("Configuration error" if self.server_config_error else "Not configured")
            message = self.server_config_error or "No media server is configured. Open Settings > Media Servers to add a Jellyfin or Plex server."
            self.info.setPlainText(message)
            self.open_btn.setEnabled(False)
            self.browser.setHtml(self._placeholder_html("No valid Jellyfin or Plex server configured."))
            return
        kind = str(self.server.get("type") or "media server").title()
        name = str(self.server.get("name", "Server"))
        url = str(self.server.get("url", ""))
        self.setWindowTitle(f"{kind} - MiddleTV")
        self.title.setText(f"{kind}: {name}")
        self.status.setText("Configured")
        self.info.setHtml(
            f"<p><b>Type:</b> {escape(kind, quote=True)}</p>"
            f"<p><b>URL:</b> {escape(url, quote=True)}</p>"
            "<p>MiddleTV opens the server's supported web interface in an embedded view for browsing and playback. "
            "Authentication, library browsing, resume/playback behavior, and device support depend on the selected server's web client and your server configuration. "
            "Use Settings to switch between configured Jellyfin and Plex servers.</p>"
        )
        self.open_btn.setEnabled(bool(url))

    def open_server(self):
        if not self.server or not self.server.get("url"):
            return
        url = self.server["url"]
        if not url.startswith(("http://", "https://")):
            url = "http://" + url
        self.browser.setUrl(QUrl(url))
        self.status.setText("Opening server...")

    def _show_config_hint(self):
        show_info(self, "Media Servers", "Go to Settings > Media Servers to add Jellyfin/Plex servers, test connections, and choose the primary tile.")

    def handle_back(self):
        if self.browser.history().canGoBack() and self.browser.url().isValid() and self.browser.url().toString() not in ("about:blank", ""):
            self.browser.back(); return True
        self.close(); return True

    def handle_gamepad_action(self, action):
        # Returning None lets GamepadNavigation apply its standard fallback.
        return None

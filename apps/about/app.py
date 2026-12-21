from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget,
)
from apps.base_app import BaseApp
from core.licenses import get_third_party_licenses
from core.system_info import get_system_info
from core.tv_ui import BACKGROUND, BORDER, FOCUS, MUTED, PANEL, TEXT, tv_button
from core.version import get_full_version_string, get_version_info


def _row(label, value):
    """Build a label/value row widget for an info section."""
    container = QWidget()
    layout = QVBoxLayout(container)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(2)
    label_widget = QLabel(label)
    label_widget.setObjectName("aboutRowLabel")
    label_widget.setStyleSheet(f"color: {MUTED}; font-size: 17px;")
    value_widget = QLabel(value)
    value_widget.setObjectName("aboutRowValue")
    value_widget.setStyleSheet(f"color: {TEXT}; font-size: 21px; font-weight: 600;")
    value_widget.setWordWrap(True)
    layout.addWidget(label_widget)
    layout.addWidget(value_widget)
    return container


def _panel(title, rows):
    """A themed panel containing a section header and label/value rows."""
    panel = QFrame()
    panel.setObjectName("aboutPanel")
    panel.setStyleSheet(
        f"QFrame#aboutPanel {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 18px; }}"
    )
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(30, 24, 30, 24)
    layout.setSpacing(12)
    header = QLabel(title)
    header.setObjectName("aboutSectionHeader")
    header.setStyleSheet(f"color: {FOCUS}; font-size: 24px; font-weight: 800; letter-spacing: 2px;")
    layout.addWidget(header)
    for row in rows:
        layout.addWidget(row)
    return panel


class App(BaseApp):
    def __init__(self):
        super().__init__("About - MiddleTV")
        version_info = get_version_info()
        system = get_system_info()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        content = QWidget()
        content.setObjectName("aboutContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(90, 56, 90, 56)
        layout.setSpacing(24)

        title = QLabel("MiddleTV")
        title.setObjectName("aboutTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            f"color: {TEXT}; font-size: 56px; font-weight: 800; letter-spacing: 6px;"
        )
        version_label = QLabel(get_full_version_string())
        version_label.setObjectName("aboutVersion")
        version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version_label.setStyleSheet(f"color: {FOCUS}; font-size: 26px; font-weight: 700;")
        channel = QLabel(
            f"{version_info['channel'].capitalize()} build"
            + (" — uncommitted changes" if version_info.get("dirty") else "")
        )
        channel.setObjectName("aboutChannel")
        channel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        channel.setStyleSheet(f"color: {MUTED}; font-size: 19px;")
        desc = QLabel(
            "A fullscreen television experience for apps, media, games and everyday tools.\n"
            "Navigate with arrow keys, your remote, or a controller."
        )
        desc.setObjectName("aboutDescription")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {MUTED}; font-size: 22px;")

        for w in (title, version_label, channel, desc):
            layout.addWidget(w)
        layout.addSpacing(16)

        def rows(pairs):
            return [_row(label, value) for label, value in pairs]

        os_info = system["operating_system"]
        layout.addWidget(_panel("Software", rows([
            ("Operating system", os_info["name"]),
            ("Release", os_info["release"]),
            ("Kernel", os_info["kernel"]),
            ("Version", os_info["version"]),
        ])))

        hw = system["hardware"]
        layout.addWidget(_panel("Hardware", rows([
            ("Model", hw["model"]),
            ("Processor", hw["processor"]),
            ("Architecture", hw["architecture"]),
            ("CPU cores", str(hw["cpu_count"])),
        ])))

        mem = system["memory"]
        layout.addWidget(_panel("Memory", rows([
            ("Total RAM", mem["total_human"]),
            ("Available", mem["available_human"]),
        ])))

        storage_rows = []
        for drive in system["storage"]:
            storage_rows.append((
                drive["mount"],
                f"{drive['used_human']} used of {drive['total_human']} "
                f"({drive['free_human']} free)",
            ))
        layout.addWidget(_panel("Storage", rows(storage_rows) if storage_rows else [
            _row("Drives", "none detected"),
        ]))

        net = system["network"]
        network_rows = [("Hostname", net["hostname"]), ("FQDN", net["fqdn"])]
        if net["interfaces"]:
            for iface in net["interfaces"]:
                addrs = ", ".join(a["address"] for a in iface["addresses"])
                network_rows.append((iface["name"], addrs))
        else:
            network_rows.append(("Interfaces", "none detected"))
        layout.addWidget(_panel("Network", rows(network_rows)))

        rt = system["runtime"]
        try:
            from PySide6 import __version__ as _pyside_version
        except Exception:
            _pyside_version = "unknown"
        layout.addWidget(_panel("Runtime", rows([
            ("Python", f"{rt['implementation']} {rt['python']}"),
            ("Executable", rt["executable"]),
            ("Qt framework", _pyside_version),
        ])))

        licenses = get_third_party_licenses()
        license_rows = []
        if licenses:
            for entry in licenses[:12]:
                license_rows.append((f"{entry['name']} {entry['version']}", entry["license"]))
            if len(licenses) > 12:
                license_rows.append(("Packages", f"+ {len(licenses) - 12} more"))
        else:
            license_rows.append(("Licenses", "no package metadata available"))
        layout.addWidget(_panel("Open-source licenses", rows(license_rows)))

        layout.addStretch()

        back = tv_button("Back to Home", "aboutBack", callback=self.close)
        back.setFixedWidth(360)
        back.setMinimumHeight(70)
        layout.addWidget(back, alignment=Qt.AlignmentFlag.AlignCenter)

        scroll.setWidget(content)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

        self.setStyleSheet(
            f"""
            QWidget {{ background: {BACKGROUND}; color: {TEXT}; }}
            QWidget#aboutContent {{ background: {BACKGROUND}; }}
            QScrollBar:vertical {{ background: transparent; width: 14px; }}
            QScrollBar::handle:vertical {{ background: {FOCUS}; border-radius: 7px; min-height: 60px; }}
            QPushButton#aboutBack {{
                background: #003D7C; color: white; border-radius: 35px;
                font-size: 21px; font-weight: 800;
            }}
            QPushButton#aboutBack:focus {{ border: 3px solid {FOCUS}; }}
            """
        )

    def handle_back(self):
        self.close()
        return True

    def handle_gamepad_action(self, action):
        # Returning None lets GamepadNavigation apply its standard fallback.
        return None

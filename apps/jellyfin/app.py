
import json
from core.fact_manager import FactManager
from core.config import load_config
from core.theme import app_stylesheet, get_theme
from apps.base_app import BaseApp
from pathlib import Path

import shiboken6

from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QMessageBox,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
)

from PySide6.QtCore import (
    Qt,
    QUrl,
    QTimer,
)

from PySide6.QtWebEngineWidgets import (
    QWebEngineView,
)


class App(BaseApp):

    def __init__(self):

        super().__init__("Jellyfin")

        self.setMinimumSize(
            1100,
            700
        )

        self.config_file = (
            Path(__file__)
            .resolve()
            .parent.parent.parent
            / "config"
            / "jellyfin.json"
        )

        self.config_file.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.browser = None

        self.server = ""

        self.server_id = ""

        self.loading_label = None

        self.screens = QStackedWidget(self)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.screens)

        self.setup()


    def _set_layout(self, layout):
        page = QWidget()
        page.setLayout(layout)
        while self.screens.count():
            old_page = self.screens.widget(0)
            self.screens.removeWidget(old_page)
            if (
                self.browser is not None
                and shiboken6.isValid(self.browser)
                and old_page.isAncestorOf(self.browser)
            ):
                # The browser lives on this page. Clear the reference before
                # the widget is deleted so Back/F5 cannot use a stale wrapper.
                self.browser = None
            old_page.deleteLater()
        self.screens.addWidget(page)
        self.screens.setCurrentWidget(page)


    # =================================================
    # SETUP
    # =================================================

    def setup(self):

        config = self.load_config()

        servers = config.get(
            "servers",
            {}
        )

        active_server = config.get(
            "active_server",
            ""
        )


        if (
            active_server
            and active_server in servers
        ):

            self.server_id = active_server

            self.server = servers[
                active_server
            ].get(
                "url",
                ""
            ).strip()


            if self.server:

                self.show_loading()

                QTimer.singleShot(
                    250,
                    lambda:
                    self.open_jellyfin(
                        self.server
                    )
                )

                return


        self.show_server_picker()


    # =================================================
    # CONFIG
    # =================================================

    def default_config(self):

        return {
            "active_server": "",
            "servers": {}
        }


    def load_config(self):

        if not self.config_file.exists():

            return self.default_config()


        try:

            with open(
                self.config_file,
                "r",
                encoding="utf-8"
            ) as f:

                data = json.load(f)

            if not isinstance(data, dict):
                return self.default_config()

        except (
            json.JSONDecodeError,
            OSError
        ):

            return self.default_config()


        # -------------------------------------------------
        # Migrate old MiddleTV Jellyfin config.
        #
        # Old:
        #
        # {
        #     "server": "http://..."
        # }
        #
        # New:
        #
        # {
        #     "active_server": "home",
        #     "servers": {
        #         "home": {
        #             "name": "Home",
        #             "url": "http://..."
        #         }
        #     }
        # }
        # -------------------------------------------------

        if (
            "server" in data
            and "servers" not in data
        ):

            old_server = str(
                data.get(
                    "server",
                    ""
                )
            ).strip()


            if old_server:

                old_server = (
                    old_server.rstrip("/")
                )


                if not old_server.startswith(
                    (
                        "http://",
                        "https://"
                    )
                ):

                    old_server = (
                        "http://"
                        + old_server
                    )


                data = {
                    "active_server": "home",

                    "servers": {
                        "home": {
                            "name": "Home",
                            "url": old_server
                        }
                    }
                }


                self.save_config(
                    data
                )

                return data


        if not isinstance(
            data,
            dict
        ):

            return self.default_config()


        if not isinstance(
            data.get(
                "servers",
                {}
            ),
            dict
        ):

            data[
                "servers"
            ] = {}


        return data


    def save_config(
        self,
        data
    ):

        try:

            with open(
                self.config_file,
                "w",
                encoding="utf-8"
            ) as f:

                json.dump(
                    data,
                    f,
                    indent=4
                )

            return True

        except OSError:

            return False


    # =================================================
    # BASE STYLE
    # =================================================

    def apply_base_style(self):

        # Jellyfin used to ship a completely separate hardcoded palette.
        # Reuse the shared theme so accent/theme changes apply here too.
        config = load_config()
        theme = get_theme(config.get("ui_theme", "modern"), config.get("accent_color"))
        self.setStyleSheet(
            app_stylesheet(config.get("ui_theme", "modern"), config.get("accent_color"))
            + f"""
            QLabel {{ font-size: 20px; }}
            QListWidget::item {{ padding: 14px; margin: 4px; border-radius: 12px; }}
            QListWidget::item:selected {{
                background: {theme['tile_focus']};
                border: 2px solid {theme['focus']};
            }}
            """
        )


    # SERVER PICKER
    # =================================================

    def show_server_picker(self):

        self.browser = None

        self.apply_base_style()


        layout = QVBoxLayout()

        layout.setContentsMargins(
            40,
            30,
            40,
            30
        )

        layout.setSpacing(
            20
        )


        title = QLabel(
            "Jellyfin"
        )

        title.setAlignment(
            Qt.AlignCenter
        )

        title.setStyleSheet(
            """
            QLabel {
                font-size: 40px;
                font-weight: bold;
            }
            """
        )


        layout.addWidget(
            title
        )


        subtitle = QLabel(
            "Choose a server"
        )

        subtitle.setAlignment(
            Qt.AlignCenter
        )

        subtitle.setObjectName("muted")
        subtitle.setStyleSheet("font-size: 20px;")


        layout.addWidget(
            subtitle
        )


        self.server_list = QListWidget()

        self.server_list.setFocusPolicy(
            Qt.StrongFocus
        )


        config = self.load_config()

        servers = config.get(
            "servers",
            {}
        )


        for server_id, server in (
            servers.items()
        ):

            name = server.get(
                "name",
                server_id
            )

            url = server.get(
                "url",
                ""
            )


            item = QListWidgetItem(
                f"{name}\n{url}"
            )


            item.setData(
                Qt.UserRole,
                server_id
            )


            self.server_list.addItem(
                item
            )


        layout.addWidget(
            self.server_list
        )


        buttons = QHBoxLayout()

        buttons.setSpacing(
            15
        )


        connect = QPushButton(
            "Connect"
        )

        add = QPushButton(
            "Add Server"
        )

        delete = QPushButton(
            "Delete"
        )

        back = QPushButton(
            "Back to Home"
        )


        for button in (
            connect,
            add,
            delete,
            back
        ):

            button.setMinimumHeight(
                52
            )


        connect.clicked.connect(
            self.connect_selected_server
        )

        add.clicked.connect(
            self.show_add_server
        )

        delete.clicked.connect(
            self.delete_selected_server
        )

        back.clicked.connect(
            self.close
        )


        self.server_list.itemDoubleClicked.connect(
            lambda item:
            self.connect_selected_server()
        )


        buttons.addWidget(
            connect
        )

        buttons.addWidget(
            add
        )

        buttons.addWidget(
            delete
        )

        buttons.addWidget(
            back
        )


        layout.addLayout(
            buttons
        )


        self._set_layout(
            layout
        )


        if self.server_list.count():

            self.server_list.setCurrentRow(
                0
            )

            self.server_list.setFocus()

        else:

            add.setFocus()


    # =================================================
    # SELECT SERVER
    # =================================================

    def connect_selected_server(
        self
    ):

        item = (
            self.server_list
            .currentItem()
        )


        if not item:

            return


        server_id = item.data(
            Qt.UserRole
        )


        config = self.load_config()

        servers = config.get(
            "servers",
            {}
        )


        server = servers.get(
            server_id
        )


        if not server:

            return


        url = server.get(
            "url",
            ""
        ).strip()


        if not url:

            return


        config[
            "active_server"
        ] = server_id


        self.save_config(
            config
        )


        self.server_id = server_id

        self.server = url


        self.show_loading()


        QTimer.singleShot(
            250,
            lambda:
            self.open_jellyfin(
                url
            )
        )


    # =================================================
    # ADD SERVER
    # =================================================

    def show_add_server(self):

        self.show_setup(
            adding=True
        )


    def show_setup(
        self,
        adding=False
    ):

        self.apply_base_style()


        layout = QVBoxLayout()

        layout.setContentsMargins(
            40,
            30,
            40,
            30
        )

        layout.setSpacing(
            20
        )


        layout.addStretch()


        title = QLabel(
            "Add Jellyfin Server"
            if adding
            else
            "Connect to Jellyfin"
        )

        title.setAlignment(
            Qt.AlignCenter
        )

        title.setStyleSheet(
            """
            QLabel {
                font-size: 40px;
                font-weight: bold;
            }
            """
        )


        layout.addWidget(
            title
        )


        name_label = QLabel(
            "Server name"
        )

        name_label.setStyleSheet(
            "font-size: 18px;"
        )


        layout.addWidget(
            name_label
        )


        self.name_input = QLineEdit()

        self.name_input.setPlaceholderText(
            "Home"
        )

        self.name_input.setMinimumHeight(
            52
        )


        layout.addWidget(
            self.name_input
        )


        url_label = QLabel(
            "Server address"
        )

        url_label.setStyleSheet(
            "font-size: 18px;"
        )


        layout.addWidget(
            url_label
        )


        self.server_input = QLineEdit()

        self.server_input.setPlaceholderText(
            "http://192.168.1.100:8096"
        )

        self.server_input.setMinimumHeight(
            52
        )


        layout.addWidget(
            self.server_input
        )


        layout.addSpacing(
            15
        )


        buttons = QHBoxLayout()

        cancel = QPushButton(
            "Cancel"
        )

        save = QPushButton(
            "Save Server"
        )


        cancel.setMinimumHeight(
            52
        )

        save.setMinimumHeight(
            52
        )


        cancel.clicked.connect(
            self.show_server_picker
        )

        save.clicked.connect(
            self.add_server
        )


        self.server_input.returnPressed.connect(
            self.add_server
        )


        buttons.addWidget(
            cancel
        )

        buttons.addWidget(
            save
        )


        layout.addLayout(
            buttons
        )


        layout.addStretch()


        self._set_layout(
            layout
        )


        self.name_input.setFocus()


    # =================================================
    # ADD SERVER
    # =================================================

    def add_server(self):

        name = (
            self.name_input
            .text()
            .strip()
        )

        url = (
            self.server_input
            .text()
            .strip()
        )


        if not name:

            name = "Jellyfin Server"


        if not url:

            QMessageBox.warning(
                self,
                "Jellyfin",
                "Please enter a server address."
            )

            self.server_input.setFocus()

            return


        url = url.rstrip(
            "/"
        )


        if not url.startswith(
            (
                "http://",
                "https://"
            )
        ):

            url = (
                "http://"
                + url
            )


        config = self.load_config()

        servers = config.setdefault(
            "servers",
            {}
        )


        # -------------------------------------------------
        # Generate an ID.
        # -------------------------------------------------

        base_id = (
            name
            .lower()
            .replace(
                " ",
                "_"
            )
        )


        server_id = base_id

        counter = 2


        while server_id in servers:

            server_id = (
                f"{base_id}_{counter}"
            )

            counter += 1


        servers[
            server_id
        ] = {

            "name": name,

            "url": url
        }


        # First server automatically
        # becomes active.

        if not config.get(
            "active_server"
        ):

            config[
                "active_server"
            ] = server_id


        if not self.save_config(
            config
        ):

            QMessageBox.critical(
                self,
                "Jellyfin",
                "Could not save the server."
            )

            return


        self.show_server_picker()


    # =================================================
    # DELETE SERVER
    # =================================================

    def delete_selected_server(
        self
    ):

        item = (
            self.server_list
            .currentItem()
        )


        if not item:

            return


        server_id = item.data(
            Qt.UserRole
        )


        config = self.load_config()

        servers = config.get(
            "servers",
            {}
        )


        if server_id not in servers:

            return


        name = servers[
            server_id
        ].get(
            "name",
            server_id
        )


        result = QMessageBox.question(
            self,
            "Delete Server",
            f"Delete '{name}'?",
            QMessageBox.Yes
            | QMessageBox.No
        )


        if result != QMessageBox.Yes:

            return


        del servers[
            server_id
        ]


        if (
            config.get(
                "active_server"
            )
            == server_id
        ):

            if servers:

                config[
                    "active_server"
                ] = next(
                    iter(
                        servers
                    )
                )

            else:

                config[
                    "active_server"
                ] = ""


        self.save_config(
            config
        )


        self.show_server_picker()


    # =================================================
    # LOADING SCREEN
    # =================================================

    def show_loading(self):

        self.apply_base_style()


        layout = QVBoxLayout()

        layout.setContentsMargins(
            40,
            30,
            40,
            30
        )


        layout.addStretch()


        title = QLabel(
            "jellyfin™"
        )

        title.setAlignment(
            Qt.AlignCenter
        )

        title.setStyleSheet(
            """
            QLabel {
                font-size: 52px;
                font-weight: bold;
            }
            """
        )


        layout.addWidget(
            title
        )


        label = QLabel(
            "Connecting to your server..."
        )

        label.setAlignment(
            Qt.AlignCenter
        )

        label.setObjectName("muted")
        label.setStyleSheet("font-size: 21px;")


        layout.addWidget(
            label
        )


        server_label = QLabel(
            self.server
        )

        server_label.setAlignment(
            Qt.AlignCenter
        )

        server_label.setObjectName("muted")
        server_label.setWordWrap(True)
        server_label.setStyleSheet("font-size: 16px;")


        layout.addWidget(
            server_label
        )


        layout.addStretch()


        self._set_layout(
            layout
        )


    # =================================================
    # OPEN JELLYFIN
    # =================================================

    def open_jellyfin(
        self,
        server
    ):

        self.browser = QWebEngineView()

        self.browser.setFocusPolicy(
            Qt.StrongFocus
        )


        self.browser.loadStarted.connect(
            lambda:
            print(
                "Jellyfin: loading..."
            )
        )


        self.browser.loadFinished.connect(
            self.jellyfin_loaded
        )


        self.browser.setUrl(
            QUrl(server)
        )


        layout = QVBoxLayout()

        layout.setContentsMargins(
            0,
            0,
            0,
            0
        )

        layout.setSpacing(
            0
        )

        layout.addWidget(
            self.browser
        )


        self._set_layout(
            layout
        )


        self.setStyleSheet(
            """
            QWidget {
                background: black;
            }
            """
        )


        self.browser.setFocus()


    # =================================================
    # LOAD RESULT
    # =================================================

    def jellyfin_loaded(
        self,
        success
    ):

        print(
            "Jellyfin load finished:",
            success
        )


        if not success:

            self.show_error(
                "Unable to connect to Jellyfin."
            )


    # =================================================
    # ERROR
    # =================================================

    def show_error(
        self,
        message
    ):

        self.apply_base_style()


        layout = QVBoxLayout()

        layout.setContentsMargins(
            40,
            30,
            40,
            30
        )


        layout.addStretch()


        title = QLabel(
            "Jellyfin isn't available"
        )

        title.setAlignment(
            Qt.AlignCenter
        )

        title.setStyleSheet(
            """
            QLabel {
                font-size: 40px;
                font-weight: bold;
            }
            """
        )


        layout.addWidget(
            title
        )


        text = QLabel(
            message
            + "\n\n"
            + self.server
        )

        text.setAlignment(
            Qt.AlignCenter
        )

        text.setWordWrap(
            True
        )

        text.setObjectName("muted")
        text.setStyleSheet("font-size: 19px;")


        layout.addWidget(
            text
        )


        layout.addSpacing(
            30
        )


        buttons = QHBoxLayout()


        retry = QPushButton(
            "Retry"
        )

        servers = QPushButton(
            "Servers"
        )

        back = QPushButton(
            "Back to Home"
        )


        for button in (
            retry,
            servers,
            back
        ):

            button.setMinimumHeight(
                52
            )

            button.setMinimumWidth(
                200
            )


        retry.clicked.connect(
            self.retry
        )

        servers.clicked.connect(
            self.show_server_picker
        )

        back.clicked.connect(
            self.close
        )


        buttons.addWidget(
            retry
        )

        buttons.addWidget(
            servers
        )

        buttons.addWidget(
            back
        )


        layout.addLayout(
            buttons
        )


        layout.addStretch()


        self._set_layout(
            layout
        )


        retry.setFocus()


    # =================================================
    # RETRY
    # =================================================

    def retry(self):

        self.show_loading()


        QTimer.singleShot(
            250,
            lambda:
            self.open_jellyfin(
                self.server
            )
        )


    # =================================================
    # KEYBOARD / REMOTE
    # =================================================

    def _back(self):
        browser = self.browser
        if browser is not None:
            try:
                if shiboken6.isValid(browser) and browser.history().canGoBack():
                    browser.back()
                    return True
            except RuntimeError:
                pass
        self.close()
        return True

    def handle_back(self):
        return self._back()

    def handle_backspace(self):
        return self._back()

    def keyPressEvent(
        self,
        event
    ):

        key = event.key()


        if key in (
            Qt.Key_Escape,
            Qt.Key_Backspace
        ):

            self._back()

            return


        if key == Qt.Key_F5:

            if self.browser and shiboken6.isValid(self.browser):

                self.browser.reload()

            return


        super().keyPressEvent(
            event
        )

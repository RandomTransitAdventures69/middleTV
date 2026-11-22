from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QDialog, QDialogButtonBox, QLineEdit,
    QTextEdit, QPlainTextEdit, QComboBox,
)


class NavigationController(QObject):
    """Shared Escape/Back handling for MiddleTV apps.

    Order:
    1. Backspace in a focused editable field deletes text. This includes
       numeric spin boxes and editable combo boxes; B/Escape remain Back.
    2. Otherwise the open window/dialog may claim Backspace via
       handle_backspace().
    3. Active popup/modal dialog closes.
    4. Widget/app handle_back() can consume and navigate internally.
    5. Root MiddleTV app windows close to return to launcher.
    6. Launcher handles Back by returning True and not quitting.
    """

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Show and isinstance(obj, QDialog):
            self._ensure_back_button(obj)
        if event.type() != QEvent.KeyPress:
            return False
        key = event.key()
        if key not in (Qt.Key_Escape, Qt.Key_Back, Qt.Key_Backspace):
            return False
        focus = QApplication.focusWidget()
        if key == Qt.Key_Backspace:
            if self._is_text_entry(focus):
                # Text editing belongs to the focused widget. This includes
                # spin-box line edits, so Backspace deletes a digit there too.
                return False
            popup = QApplication.activePopupWidget()
            modal = QApplication.activeModalWidget()
            # Otherwise Backspace is an app-level Back key. Ask the innermost
            # open window/dialog first; its answer wins over popup/modal
            # dismissal and over the generic app-close behaviour.
            boundary = popup or modal or QApplication.activeWindow() or obj
            app_result = self._app_backspace(focus, obj, boundary)
            if app_result is not None:
                return app_result
        if key == Qt.Key_Escape and isinstance(focus, QComboBox) and focus.isEditable():
            # Let the editable combo box consume Escape itself (reverting an
            # in-progress edit) instead of backing out of the whole window.
            return False
        popup = QApplication.activePopupWidget()
        if popup is not None:
            popup.close()
            return True
        modal = QApplication.activeModalWidget()
        if modal is not None and isinstance(modal, QDialog):
            modal.reject()
            return True
        widget = QApplication.activeWindow() or obj
        if hasattr(widget, "focusWidget") and widget.focusWidget():
            widget = widget.focusWidget()
        seen = set()
        while widget is not None and id(widget) not in seen:
            seen.add(id(widget))
            if isinstance(widget, QDialog):
                widget.reject()
                return True
            handler = getattr(widget, "handle_back", None)
            if callable(handler) and handler():
                return True
            if getattr(widget, "is_middletv_root", False):
                widget.close()
                return True
            widget = widget.parentWidget() if hasattr(widget, "parentWidget") else None
        return False

    @staticmethod
    def _app_backspace(focus, obj, boundary):
        """Consult handle_backspace() from the focused widget to ``boundary``.

        Stopping at the active popup/modal prevents a parent app from claiming
        a Backspace that belongs to the dialog currently in front of it.
        """
        widget = focus or boundary or QApplication.activeWindow() or obj
        seen = set()
        while widget is not None and id(widget) not in seen:
            seen.add(id(widget))
            handler = getattr(widget, "handle_backspace", None)
            if callable(handler):
                result = handler()
                if result is not None:
                    return bool(result)
            if widget is boundary:
                break
            widget = widget.parentWidget() if hasattr(widget, "parentWidget") else None
        return None

    @staticmethod
    def _is_text_entry(widget):
        """True when Backspace should edit the focused widget's text.

        Numeric spin boxes and date/time editors expose an internal QLineEdit;
        those are real editable text fields for this purpose. Read-only views
        and read-only spin boxes are not text edits and keep Back behaviour.
        """
        if widget is None:
            return False
        if isinstance(widget, QComboBox):
            return widget.isEditable()
        if isinstance(widget, QAbstractSpinBox):
            return not widget.isReadOnly()
        if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit)):
            return not widget.isReadOnly()
        return False

    @staticmethod
    def _ensure_back_button(dialog):
        buttons = dialog.findChild(QDialogButtonBox)
        if buttons is None or dialog.property("_middletv_back_button_added"):
            return
        for button in buttons.buttons():
            if buttons.buttonRole(button) == QDialogButtonBox.ButtonRole.RejectRole:
                if button.text().replace("&", "").lower() == "cancel":
                    button.setText("Back")
                dialog.setProperty("_middletv_back_button_added", True)
                return
        back = buttons.addButton("Back", QDialogButtonBox.ButtonRole.RejectRole)
        back.setFocusPolicy(Qt.StrongFocus)
        back.clicked.connect(dialog.reject)
        dialog.setProperty("_middletv_back_button_added", True)

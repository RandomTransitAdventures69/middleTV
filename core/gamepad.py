"""Polls SDL-supported gamepads and maps standard buttons to Qt navigation."""

import os
import platform
import time

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication


_KEYS = {
    "up": Qt.Key.Key_Up,
    "down": Qt.Key.Key_Down,
    "left": Qt.Key.Key_Left,
    "right": Qt.Key.Key_Right,
    "select": Qt.Key.Key_Return,
    "back": Qt.Key.Key_Escape,
}


def _uses_sdl_controller_api():
    return platform.system() != "Darwin"


class GamepadController(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.pygame = None
        self.joysticks = []
        self.controllers = []
        self.controller_api = None
        self._pressed_actions = set()
        self._pressed_buttons = set()
        self._repeat_times = {}
        self.error = ""
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame
        except ImportError as error:
            self.error = str(error)
        else:
            self.pygame = pygame
            try:
                if _uses_sdl_controller_api():
                    try:
                        from pygame._sdl2 import controller
                        controller.init()
                        self.controller_api = controller
                    except (ImportError, AttributeError, pygame.error):
                        self.controller_api = None
                pygame.joystick.init()
                self._refresh_devices()
            except (pygame.error, OSError, RuntimeError) as error:
                self.error = str(error)
                self.pygame = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        if self.pygame is not None:
            self.timer.start(40)

    @property
    def available(self):
        return self.pygame is not None

    def _refresh_devices(self):
        if self.pygame is None:
            return
        for controller in self.controllers:
            try:
                controller.quit()
            except self.pygame.error:
                pass
        for joystick in self.joysticks:
            try:
                joystick.quit()
            except self.pygame.error:
                pass
        self.controllers = []
        self.joysticks = []
        for index in range(self.pygame.joystick.get_count()):
            try:
                if self.controller_api and self.controller_api.is_controller(index):
                    controller = self.controller_api.Controller(index)
                    controller.init()
                    self.controllers.append(controller)
                    continue
                joystick = self.pygame.joystick.Joystick(index)
                joystick.init()
                self.joysticks.append(joystick)
            except self.pygame.error as error:
                self.error = str(error)

    def poll(self):
        pygame = self.pygame
        if pygame is None:
            return
        try:
            events = pygame.event.get()
            device_event_types = {
                getattr(pygame, name)
                for name in (
                    "JOYDEVICEADDED", "JOYDEVICEREMOVED",
                    "CONTROLLERDEVICEADDED", "CONTROLLERDEVICEREMOVED",
                )
                if hasattr(pygame, name)
            }
            if (
                any(event.type in device_event_types for event in events)
                or len(self.joysticks) + len(self.controllers) != pygame.joystick.get_count()
            ):
                self._refresh_devices()
            actions = set()
            buttons = set()
            if self.controller_api:
                for controller in self.controllers:
                    for button, action in (
                        (pygame.CONTROLLER_BUTTON_DPAD_UP, "up"),
                        (pygame.CONTROLLER_BUTTON_DPAD_DOWN, "down"),
                        (pygame.CONTROLLER_BUTTON_DPAD_LEFT, "left"),
                        (pygame.CONTROLLER_BUTTON_DPAD_RIGHT, "right"),
                    ):
                        if controller.get_button(button):
                            actions.add(action)
                    x = controller.get_axis(pygame.CONTROLLER_AXIS_LEFTX) / 32767
                    y = controller.get_axis(pygame.CONTROLLER_AXIS_LEFTY) / 32767
                    actions.update(
                        action for condition, action in (
                            (y < -0.65, "up"), (y > 0.65, "down"),
                            (x < -0.65, "left"), (x > 0.65, "right"),
                        ) if condition
                    )
                    for button, action in (
                        (pygame.CONTROLLER_BUTTON_A, "select"),
                        (pygame.CONTROLLER_BUTTON_B, "back"),
                    ):
                        if controller.get_button(button):
                            buttons.add((str(controller.id), action))
            for joystick_index, joystick in enumerate(self.joysticks):
                for hat_index in range(joystick.get_numhats()):
                    x, y = joystick.get_hat(hat_index)
                    actions.update(
                        action for condition, action in (
                            (y > 0, "up"), (y < 0, "down"), (x < 0, "left"), (x > 0, "right")
                        ) if condition
                    )
                if joystick.get_numhats() == 0 and joystick.get_numaxes() >= 2:
                    x, y = joystick.get_axis(0), joystick.get_axis(1)
                    actions.update(
                        action for condition, action in (
                            (y < -0.65, "up"), (y > 0.65, "down"),
                            (x < -0.65, "left"), (x > 0.65, "right"),
                        ) if condition
                    )
                buttons.update(
                    (f"{joystick_index}:{button}", action)
                    for button, action in ((0, "select"), (1, "back"))
                    if button < joystick.get_numbuttons() and joystick.get_button(button)
                )
            now = time.monotonic()
            for action in actions:
                repeat_at = self._repeat_times.get(action, 0)
                if action not in self._pressed_actions or now >= repeat_at:
                    self._send(action)
                    self._repeat_times[action] = now + (0.45 if action not in self._pressed_actions else 0.14)
            for action in self._pressed_actions - actions:
                self._repeat_times.pop(action, None)
            for _button, action in buttons - self._pressed_buttons:
                self._send(action)
            self._pressed_actions = actions
            self._pressed_buttons = buttons
        except (self.pygame.error, OSError, RuntimeError) as error:
            self.error = str(error)

    def _send(self, action):
        widget = QApplication.focusWidget() or QApplication.activeWindow()
        if widget is None:
            return
        key = _KEYS[action]
        QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
        QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyRelease, key, Qt.KeyboardModifier.NoModifier))

    def close(self):
        self.timer.stop()
        quit_error = self.pygame.error if self.pygame is not None else Exception
        for joystick in self.joysticks:
            try:
                joystick.quit()
            except quit_error:
                pass
        for controller in self.controllers:
            try:
                controller.quit()
            except quit_error:
                pass
        if self.pygame is not None:
            self.pygame.joystick.quit()
        if self.controller_api is not None:
            self.controller_api.quit()


def controller_status(controller):
    if not controller.available:
        return "Gamepad support unavailable (install pygame-ce)"
    if controller.error:
        return "Controller input unavailable: " + controller.error
    count = len(controller.joysticks) + len(controller.controllers)
    return f"{count} controller(s) detected" if count else "Ready; no controller detected"

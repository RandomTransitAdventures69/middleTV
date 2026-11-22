"""Polls SDL/Xbox controllers and maps their inputs to Qt navigation."""

import os
import platform
import time

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication


_ACTIONS = {
    "up": (Qt.Key.Key_Up, Qt.KeyboardModifier.NoModifier),
    "down": (Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier),
    "left": (Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier),
    "right": (Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier),
    "select": (Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier),
    "back": (Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier),
    "secondary": (Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier),
    "tertiary": (Qt.Key.Key_F2, Qt.KeyboardModifier.NoModifier),
    "previous_section": (
        Qt.Key.Key_PageUp, Qt.KeyboardModifier.ControlModifier,
    ),
    "next_section": (
        Qt.Key.Key_PageDown, Qt.KeyboardModifier.ControlModifier,
    ),
    "scroll_up": (Qt.Key.Key_PageUp, Qt.KeyboardModifier.NoModifier),
    "scroll_down": (Qt.Key.Key_PageDown, Qt.KeyboardModifier.NoModifier),
}

# SDL controller buttons. The Guide button is deliberately absent: it belongs
# to the operating system and must never be consumed by MiddleTV.
_SDL_BUTTON_ACTIONS = (
    ("CONTROLLER_BUTTON_A", "select"),
    ("CONTROLLER_BUTTON_B", "back"),
    ("CONTROLLER_BUTTON_X", "secondary"),
    ("CONTROLLER_BUTTON_Y", "tertiary"),
    ("CONTROLLER_BUTTON_LEFTSHOULDER", "previous_section"),
    ("CONTROLLER_BUTTON_RIGHTSHOULDER", "next_section"),
)

# Plain joystick fallback used on macOS, where SDL's controller API is avoided.
_JOYSTICK_BUTTON_ACTIONS = (
    (0, "select"),       # A
    (1, "back"),         # B
    (2, "secondary"),    # X
    (3, "tertiary"),     # Y
    (4, "previous_section"),  # LB
    (5, "next_section"),      # RB
)

_TRIGGER_AXES = (
    ("CONTROLLER_AXIS_TRIGGERLEFT", "scroll_up"),
    ("CONTROLLER_AXIS_TRIGGERRIGHT", "scroll_down"),
)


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
        self.action_handler = None
        self._pressed_actions = set()
        self._pressed_buttons = set()
        self._pressed_specials = set()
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

    def _clear_input_state(self):
        self._pressed_actions = set()
        self._pressed_buttons = set()
        self._pressed_specials = set()
        self._repeat_times = {}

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
        self._clear_input_state()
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
            device_actions = {}
            device_edges = {}

            def record_button(device, button, action):
                edge = f"{device}:{button}"
                buttons.add((edge, action))
                device_actions.setdefault(device, set()).add(action)
                device_edges.setdefault(device, set()).add(edge)

            if self.controller_api:
                for controller in self.controllers:
                    for name, action in (
                        ("CONTROLLER_BUTTON_DPAD_UP", "up"),
                        ("CONTROLLER_BUTTON_DPAD_DOWN", "down"),
                        ("CONTROLLER_BUTTON_DPAD_LEFT", "left"),
                        ("CONTROLLER_BUTTON_DPAD_RIGHT", "right"),
                    ):
                        button = getattr(pygame, name, None)
                        if button is not None and controller.get_button(button):
                            actions.add(action)

                    x = controller.get_axis(pygame.CONTROLLER_AXIS_LEFTX) / 32767
                    y = controller.get_axis(pygame.CONTROLLER_AXIS_LEFTY) / 32767
                    actions.update(
                        action for condition, action in (
                            (y < -0.65, "up"), (y > 0.65, "down"),
                            (x < -0.65, "left"), (x > 0.65, "right"),
                        ) if condition
                    )

                    for name, action in _TRIGGER_AXES:
                        axis = getattr(pygame, name, None)
                        if axis is not None and controller.get_axis(axis) / 32767 > 0.5:
                            actions.add(action)

                    source = f"controller:{getattr(controller, 'id', 'sdl')}"
                    for name, action in _SDL_BUTTON_ACTIONS:
                        button = getattr(pygame, name, None)
                        if button is not None and controller.get_button(button):
                            record_button(source, button, action)

            for joystick_index, joystick in enumerate(self.joysticks):
                for hat_index in range(joystick.get_numhats()):
                    x, y = joystick.get_hat(hat_index)
                    actions.update(
                        action for condition, action in (
                            (y > 0, "up"), (y < 0, "down"),
                            (x < 0, "left"), (x > 0, "right"),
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
                if joystick.get_numaxes() >= 6:
                    actions.update(
                        action for axis, action, condition in (
                            (4, "scroll_up", joystick.get_axis(4) > 0.5),
                            (5, "scroll_down", joystick.get_axis(5) > 0.5),
                        ) if condition
                    )
                elif joystick.get_numaxes() >= 4 and joystick.get_axis(3) > 0.65:
                    actions.add("scroll_down")

                source = f"joystick:{joystick_index}:{id(joystick)}"
                for button, action in _JOYSTICK_BUTTON_ACTIONS:
                    if button < joystick.get_numbuttons() and joystick.get_button(button):
                        record_button(source, button, action)

            # LB + RB + B is the controller exit chord for Developer Mode. It
            # is detected per device so buttons from different controllers do
            # not accidentally combine into an exit command.
            chord_devices = {
                device for device, held in device_actions.items()
                if {"previous_section", "next_section", "back"} <= held
            }
            specials = {"exit_dev"} if chord_devices else set()
            if chord_devices:
                blocked_edges = set()
                for device in chord_devices:
                    blocked_edges.update(device_edges[device])
                buttons = {
                    entry for entry in buttons if entry[0] not in blocked_edges
                }

            now = time.monotonic()
            for action in actions:
                repeat_at = self._repeat_times.get(action, 0)
                if action not in self._pressed_actions or now >= repeat_at:
                    self._send(action)
                    self._repeat_times[action] = now + (
                        0.45 if action not in self._pressed_actions else 0.14
                    )
            for action in self._pressed_actions - actions:
                self._repeat_times.pop(action, None)
            for source, action in buttons - self._pressed_buttons:
                self._send(action, source)

            pressed_specials = getattr(self, "_pressed_specials", set())
            for special in specials - pressed_specials:
                self._send(special)

            self._pressed_actions = actions
            self._pressed_buttons = buttons
            self._pressed_specials = specials
        except (self.pygame.error, OSError, RuntimeError) as error:
            self.error = str(error)

    def _send(self, action, source=None):
        handler = getattr(self, "action_handler", None)
        if callable(handler) and handler(action, source):
            return
        if action == "exit_dev":
            return
        if action not in _ACTIONS:
            return
        widget = QApplication.focusWidget() or QApplication.activeWindow()
        if widget is None:
            return
        key, modifiers = _ACTIONS[action]
        QApplication.sendEvent(
            widget, QKeyEvent(QEvent.Type.KeyPress, key, modifiers)
        )
        QApplication.sendEvent(
            widget, QKeyEvent(QEvent.Type.KeyRelease, key, modifiers)
        )

    def close(self):
        self.timer.stop()
        for attribute in ("_pressed_actions", "_pressed_buttons", "_pressed_specials"):
            setattr(self, attribute, set())
        setattr(self, "_repeat_times", {})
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

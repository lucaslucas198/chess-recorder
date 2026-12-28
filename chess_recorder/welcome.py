"""The first window on a Mac: asks for the two permissions, one after the other."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import permissions
from .glass import Pane
from .logo import logo_picture
from .permissions import WHO


class _Step(QFrame):
    def __init__(self, name: str, why: str, allow: Callable[[], None]) -> None:
        super().__init__()
        self.setObjectName("card")
        title, reason = QLabel(name), QLabel(why)
        title.setObjectName("name")
        reason.setObjectName("detail")
        reason.setMinimumHeight(20)  # room for the tails of letters
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(title)
        words.addWidget(reason)
        self.button = QPushButton("Allow")
        self.button.setObjectName("main")
        self.button.setFixedWidth(84)
        self.button.clicked.connect(lambda _checked=False: allow())
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 13, 13, 14)
        layout.addLayout(words, 1)
        layout.addWidget(self.button)

    def set_done(self, done: bool) -> None:
        self.button.setText("✓ On" if done else "Allow")
        self.button.setEnabled(not done)


class Welcome(Pane):
    def __init__(self, ready: Callable[[], None], style: str) -> None:
        super().__init__()
        self._ready = ready
        self._asked_screen = self._asked_mouse = False
        self.setWindowTitle("Chess Recorder")
        self.setStyleSheet(style)
        self.setFixedWidth(430)
        logo = QLabel()
        logo.setPixmap(logo_picture())
        logo.setScaledContents(True)
        logo.setFixedSize(60, 60)
        title = QLabel("Two quick permissions")
        title.setObjectName("title")
        intro = QLabel("Your Mac asks before an app may do these things. "
                       "Nothing you allow here leaves your computer.")
        intro.setObjectName("detail")
        intro.setWordWrap(True)
        self.screen_step = _Step("See the screen", "To find the board and read the pieces",
                                 self._ask_screen)
        self.mouse_step = _Step("Use the mouse", "Only for Auto-play. You can skip it.",
                                self._ask_mouse)
        self.hint = QLabel()
        self.hint.setObjectName("detail")
        self.hint.setWordWrap(True)
        self.hint.setMinimumHeight(34)  # two lines, so nothing moves when it gets shorter
        self.hint.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.go = QPushButton()
        self.go.setObjectName("main")
        self.go.clicked.connect(lambda _checked=False: self._go())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        for widget in (logo, title, intro, self.screen_step, self.mouse_step, self.hint, self.go):
            layout.addWidget(widget)
        self._timer = QTimer(self)
        self._timer.setInterval(700)
        self._timer.timeout.connect(self.check)

    def begin(self) -> None:
        self.check()
        self.show()
        self.raise_()
        self.activateWindow()
        self._timer.start()
        QTimer.singleShot(900, self._ask_next)  # after the window has been seen

    def _ask_next(self) -> None:
        if not permissions.can_see_screen():
            if not self._asked_screen:
                self._ask_screen()
        elif not self._asked_mouse and not permissions.can_use_mouse():
            self._ask_mouse()

    def _ask_screen(self) -> None:
        if self._asked_screen:  # macOS shows its question only once
            QDesktopServices.openUrl(QUrl(permissions.SCREEN_SETTINGS))
        self._asked_screen = True
        permissions.can_see_screen(ask=True)
        self.check()

    def _ask_mouse(self) -> None:
        if self._asked_mouse:
            QDesktopServices.openUrl(QUrl(permissions.MOUSE_SETTINGS))
        self._asked_mouse = True
        permissions.can_use_mouse(ask=True)
        self.check()

    def check(self) -> None:
        screen, mouse = permissions.can_see_screen(), permissions.can_use_mouse()
        self.screen_step.set_done(screen)
        self.mouse_step.set_done(mouse)
        if screen:
            self.hint.setText("All set." if mouse else
                              f"For Auto-play, switch on {WHO} in the list your Mac opens.")
            self.go.setText("Continue")
            if self._asked_screen:  # allowed while we were open: carry on with the next one
                self._ask_next()
        elif permissions.INSTALLED:
            self.hint.setText(f"Switch on {WHO} in the list your Mac opens. "
                              "It only takes effect after a restart of this app.")
            self.go.setText("I switched it on, restart")
        else:
            self.hint.setText(f"Switch on {WHO} in the list your Mac opens. Then quit {WHO} "
                              "and start me again.")
            self.go.setText("Quit")
        self.setFixedHeight(self.layout().heightForWidth(self.width()))  # Qt squeezes it otherwise

    def _go(self) -> None:
        self._timer.stop()
        if permissions.can_see_screen():
            self._ready()
            self.close()
            return
        permissions.restart()
        QApplication.exit()

    def closeEvent(self, event) -> None:  # noqa: N802
        started = permissions.can_see_screen() and not self._timer.isActive()
        self._timer.stop()
        event.accept()
        if not started:
            QApplication.exit()

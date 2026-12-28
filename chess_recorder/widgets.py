"""Small controls shared by the windows."""
from __future__ import annotations

from typing import Callable, Sequence, Tuple

from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QValidator
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QDoubleSpinBox, QHBoxLayout, QLabel, QSlider, QVBoxLayout,
    QWidget,
)


class Switch(QAbstractButton):
    """A sliding on/off switch."""

    def __init__(self) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._motion = QVariantAnimation(self)
        self._motion.setDuration(140)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.setStartValue(0.0)
        self._motion.setEndValue(0.0)
        self._motion.valueChanged.connect(lambda _value: self.update())
        self.toggled.connect(self._slide)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(42, 24)

    def set_now(self, on: bool) -> None:
        """Set it without the animation and without telling anyone."""
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._motion.setStartValue(float(on))
        self._motion.setEndValue(float(on))

    def _slide(self, on: bool) -> None:
        now = float(self._motion.currentValue())
        self._motion.stop()
        self._motion.setStartValue(now)
        self._motion.setEndValue(1.0 if on else 0.0)
        self._motion.start()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        at = float(self._motion.currentValue())
        off, on = QColor(255, 255, 255, 46), QColor("#2578ff")
        painter.setBrush(QColor(*(round(a + (b - a) * at) for a, b in
                                  zip(off.getRgb(), on.getRgb()))))
        painter.drawRoundedRect(self.rect(), 12, 12)
        painter.setBrush(QColor("white"))
        painter.drawEllipse(QRectF(3 + 18 * at, 3, 18, 18))


class Row(QWidget):
    """A line of the window that can be clicked as a whole."""

    def __init__(self, clicked: Callable[[], None]) -> None:
        super().__init__()
        self._clicked = clicked
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
                event.position().toPoint()):
            self._clicked()


class Segments(QWidget):
    """A few choices side by side, one of them on, with a pill that slides."""

    chosen = Signal(int)

    def __init__(self, names: Sequence[str]) -> None:
        super().__init__()
        self._names, self.index = list(names), 0
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._motion = QVariantAnimation(self)
        self._motion.setDuration(160)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.setStartValue(0.0)
        self._motion.setEndValue(0.0)
        self._motion.valueChanged.connect(lambda _value: self.update())

    def set_now(self, index: int) -> None:
        self.index = index
        self._motion.stop()
        self._motion.setStartValue(float(index))
        self._motion.setEndValue(float(index))
        self.update()

    def _choose(self, index: int) -> None:
        if index == self.index or not 0 <= index < len(self._names):
            return
        where = float(self._motion.currentValue() or 0.0)
        self.index = index
        self._motion.stop()
        self._motion.setStartValue(where)
        self._motion.setEndValue(float(index))
        self._motion.start()
        self.chosen.emit(index)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._choose(int(event.position().x() * len(self._names) / self.width()))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step is None:
            super().keyPressEvent(event)
        else:
            self._choose(self.index + step)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 14))
        painter.drawRoundedRect(QRectF(self.rect()), 9, 9)
        each = self.width() / len(self._names)
        where = self._motion.currentValue()
        painter.setBrush(QColor(255, 255, 255, 46))
        painter.drawRoundedRect(
            QRectF(float(where or 0.0) * each + 3, 3, each - 6, self.height() - 6), 7, 7)
        for i, name in enumerate(self._names):
            painter.setPen(QColor("#ffffff" if i == self.index else "#aab2bb"))
            painter.drawText(QRectF(i * each, 0, each, self.height()),
                             Qt.AlignmentFlag.AlignCenter, name)


class _Number(QDoubleSpinBox):
    """Takes any number and moves it into the range. Qt would refuse the last digit of 3500
    where 3190 is the most, and turn the 350 that is left into the lowest value."""

    def _bare(self, text: str) -> str:
        text = "".join(text.removesuffix(self.suffix()).split())
        if self.decimals():
            return text.replace(",", ".")
        return text.replace(",", "").replace(".", "")  # 1,600

    def validate(self, text: str, at: int):
        fine = all(c.isdecimal() or c == "." for c in self._bare(text))
        return QValidator.State.Acceptable if fine else QValidator.State.Invalid, text, at

    def valueFromText(self, text: str) -> float:  # noqa: N802
        try:
            typed = round(float(self._bare(text)), self.decimals())
        except ValueError:  # nothing there: all stays as it was
            return self.value()
        return max(self.minimum(), min(self.maximum(), typed))


def _number_box(low: float, high: float, step: float, value: float, unit: str) -> _Number:
    box = _Number()
    box.setDecimals(0 if step >= 1 else 1)
    box.setRange(low, high)
    box.setSuffix(unit)
    box.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    box.setKeyboardTracking(False)  # wait for Return, not for every digit
    box.setAlignment(Qt.AlignmentFlag.AlignCenter)
    box.setFixedWidth(62)
    box.setGroupSeparatorShown(False)
    box.setValue(value)
    box.lineEdit().returnPressed.connect(box.clearFocus)
    return box


class Dial(QWidget):
    """A slider with its number beside it. Drag the one or type the other."""

    moved = Signal(float)  # at every step
    settled = Signal(float)  # once the user is done

    def __init__(self, low: float, high: float, step: float, value: float, unit: str = "") -> None:
        super().__init__()
        self._step = step
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setMinimumHeight(20)  # or the knob loses its upper edge
        self.slider.setRange(round(low / step), round(high / step))
        self.slider.setPageStep(max(1, round((high - low) / step / 20)))
        self.number = _number_box(low, high, step, value, unit)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.number)
        self.slider.setValue(self._notch(value))
        self._wait = QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.setInterval(250)
        self._wait.timeout.connect(lambda: self.settled.emit(self.value()))
        self.slider.valueChanged.connect(self._slid)
        self.number.valueChanged.connect(self._typed)

    def value(self) -> float:
        return self.number.value()

    def _notch(self, value: float) -> int:
        return round(value / self._step)

    def _slid(self, notch: int) -> None:
        if notch != self._notch(self.value()):  # else it only follows a typed number
            self.number.setValue(notch * self._step)

    def _typed(self, value: float) -> None:
        self.slider.setValue(self._notch(value))
        self.moved.emit(value)
        self._wait.start()


class Span(QWidget):
    """A slider with two knobs, for a range. The first knob sits left of its value and
    the second right of its own, so both can always be grabbed."""

    changed = Signal(int, int)
    KNOB = 16

    def __init__(self, low: int, high: int) -> None:
        super().__init__()
        self._low, self._high, self.values = low, high, (low, high)
        self._held = 0  # the knob being dragged
        self.setMinimumHeight(20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_values(self, first: int, second: int) -> None:
        values = tuple(max(self._low, min(self._high, value)) for value in (first, second))
        if values != self.values:
            self.values = values
            self.update()
            self.changed.emit(*values)

    def x_of(self, value: int) -> float:
        share = (value - self._low) / (self._high - self._low)
        return self.KNOB + share * (self.width() - 2 * self.KNOB)

    def centre(self, knob: int) -> float:
        return self.x_of(self.values[knob]) + (self.KNOB / 2 if knob else -self.KNOB / 2)

    def _drag(self, x: float) -> None:
        x -= self.KNOB / 2 if self._held else -self.KNOB / 2  # from the knob to its value
        share = (x - self.KNOB) / (self.width() - 2 * self.KNOB)
        value = self._low + round(share * (self._high - self._low))
        first, second = self.values
        if self._held:  # a knob stops at the other one
            self.set_values(first, max(first, value))
        else:
            self.set_values(min(second, value), second)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._held = int(event.position().x() > (self.centre(0) + self.centre(1)) / 2)
            self._drag(event.position().x())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._drag(event.position().x())

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        middle = self.height() / 2
        first, second = (self.x_of(value) for value in self.values)
        painter.setBrush(QColor(255, 255, 255, 36))  # the same bar as the other slider
        painter.drawRoundedRect(QRectF(0, middle - 2, self.width(), 4), 2, 2)
        painter.setBrush(QColor("#2578ff"))
        painter.drawRect(QRectF(first, middle - 2, second - first, 4))
        painter.setBrush(QColor("white"))
        for knob in (0, 1):
            painter.drawEllipse(QRectF(self.centre(knob) - self.KNOB / 2, middle - self.KNOB / 2,
                                       self.KNOB, self.KNOB))


class RangeDial(QWidget):
    """From one number to another: both can be typed, with a slider under them."""

    moved = Signal(float, float)  # at every step
    settled = Signal()  # once the user is done

    def __init__(self, name: str, low: float, high: float, step: float,
                 first: float, second: float, unit: str = "") -> None:
        super().__init__()
        self._step = step
        self.numbers = (_number_box(low, high, step, first, unit),
                        _number_box(low, high, step, max(first, second), unit))
        self.slider = Span(round(low / step), round(high / step))
        self.slider.set_values(*(round(value / step) for value in self.values()))
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(QLabel(name), 1)
        line.addWidget(self.numbers[0])
        line.addWidget(QLabel("to"))
        line.addWidget(self.numbers[1])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(line)
        layout.addWidget(self.slider)
        self._wait = QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.setInterval(250)
        self._wait.timeout.connect(self.settled.emit)
        self.slider.changed.connect(self._slid)
        for which, box in enumerate(self.numbers):
            box.valueChanged.connect(lambda _value, which=which: self._typed(which))

    def values(self) -> Tuple[float, float]:
        return self.numbers[0].value(), self.numbers[1].value()

    def _slid(self, *notches: int) -> None:
        for box, notch in zip(self.numbers, notches):
            if notch != round(box.value() / self._step):  # else it only follows a typed number
                box.setValue(notch * self._step)

    def _typed(self, which: int) -> None:
        first, second = self.values()
        if first > second:  # the number just typed counts, the other one follows
            self.numbers[1 - which].setValue(self.numbers[which].value())
            return
        self.slider.set_values(round(first / self._step), round(second / self._step))
        self.moved.emit(first, second)
        self._wait.start()


class Fold(QWidget):
    """Holds something that slides open and shut, so the window never jumps."""

    def __init__(self, inside: QWidget, is_open: bool = False) -> None:
        super().__init__()
        self._inside, self.is_open = inside, is_open
        inside.setParent(self)
        self._motion = QVariantAnimation(self)
        self._motion.setDuration(170)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.valueChanged.connect(lambda height: self.setFixedHeight(int(height)))
        self._motion.finished.connect(self._rest)
        self._rest()

    def sizeHint(self) -> QSize:  # noqa: N802
        return self._inside.sizeHint()

    def _rest(self) -> None:
        self.setFixedHeight(self.sizeHint().height() if self.is_open else 0)
        self.setVisible(self.is_open)

    def fit(self) -> None:
        """What is inside has grown or shrunk."""
        self._inside.layout().activate()
        self._motion.stop()
        self._rest()

    def open(self, on: bool) -> None:
        if on == self.is_open:
            return
        self.is_open = on
        if not self.window().isVisible():
            self._rest()
            return
        now = 0 if self.isHidden() else self.height()
        self._motion.stop()
        self._motion.setStartValue(now)
        self._motion.setEndValue(self.sizeHint().height() if on else 0)
        self.setFixedHeight(now)
        self.show()
        self._motion.start()

    def resizeEvent(self, _event) -> None:  # noqa: N802
        self._inside.setGeometry(0, 0, self.width(), self.sizeHint().height())

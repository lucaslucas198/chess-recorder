"""Frosted glass behind a window. On a Mac the system draws it, which costs us nothing.

macOS 26 has Liquid Glass, older ones a plainer blur. Elsewhere, and if anything
goes wrong, the window simply stays dark.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QStyle, QStyleOption, QWidget

from .permissions import MAC

FOLLOW = 2 | 16  # the glass grows with its window, in both directions
BELOW = -1
DARK = "NSAppearanceNameDarkAqua"  # our text is white, whatever the Mac's own look


class Pane(QWidget):
    """A window of glass. The style sheet has its colours, under the name #window."""

    def __init__(self, flags: Qt.WindowType = Qt.WindowType.Window) -> None:
        super().__init__(None, flags)
        self.setObjectName("window")
        if MAC:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not MAC or self.property("glass"):
            return
        try:
            _put_behind(self)
        except Exception:  # only looks
            return
        self.setProperty("glass", True)  # the style sheet has a thinner colour for this
        self.style().unpolish(self)
        self.style().polish(self)

    def paintEvent(self, _event) -> None:  # noqa: N802
        # Qt leaves this out for see-through windows.
        option = QStyleOption()
        option.initFrom(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, option, QPainter(self), self)


def _put_behind(widget: QWidget) -> None:
    import objc
    from AppKit import NSAppearance, NSColor, NSVisualEffectView

    window = objc.objc_object(c_void_p=int(widget.winId())).window()
    content = window.contentView()
    frame = content.superview()  # it holds the title bar too
    try:
        pane = objc.lookUpClass("NSGlassEffectView").alloc().initWithFrame_(frame.bounds())
    except objc.nosuchclass_error:
        pane = NSVisualEffectView.alloc().initWithFrame_(frame.bounds())
        pane.setMaterial_(13)  # the dark one of floating panels
        pane.setBlendingMode_(0)  # what is behind the window
        pane.setState_(1)  # also while another program is in front
    pane.setAutoresizingMask_(FOLLOW)
    window.setAppearance_(NSAppearance.appearanceNamed_(DARK))
    window.setTitlebarAppearsTransparent_(True)
    window.setOpaque_(False)
    window.setBackgroundColor_(NSColor.clearColor())
    frame.addSubview_positioned_relativeTo_(pane, BELOW, content)

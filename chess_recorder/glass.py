"""Frosted glass behind a window. On a Mac the system draws it, which costs us nothing.

macOS 26 has Liquid Glass, older ones a plainer blur. Elsewhere, and if anything
goes wrong, the window simply stays dark.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import QStyle, QStyleOption, QWidget

from .permissions import MAC

FOLLOW = 2 | 16  # the glass grows with its window, in both directions
BELOW = -1
TINT = (18 / 255, 21 / 255, 28 / 255, 0.35)  # less, and grey text gets hard to read over a white page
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
        # Without real Mac windows (the tests run offscreen) there is nothing to put
        # glass behind, and asking the system crashes.
        if not MAC or QGuiApplication.platformName() != "cocoa" or self.property("glass"):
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
    from AppKit import NSAppearance, NSColor, NSView, NSVisualEffectView

    window = objc.objc_object(c_void_p=int(widget.winId())).window()
    content = window.contentView()
    frame = content.superview()  # it holds the title bar too
    try:
        pane = objc.lookUpClass("NSGlassEffectView").alloc().initWithFrame_(frame.bounds())
        pane.setStyle_(1)  # clear: the regular kind turns almost black under a dark window
    except objc.nosuchclass_error:
        pane = NSVisualEffectView.alloc().initWithFrame_(frame.bounds())
        pane.setMaterial_(13)  # the dark one of floating panels
        pane.setBlendingMode_(0)  # what is behind the window
        pane.setState_(1)  # also while another program is in front
    veil = NSView.alloc().initWithFrame_(frame.bounds())  # also under the title bar
    veil.setWantsLayer_(True)
    veil.layer().setBackgroundColor_(NSColor.colorWithSRGBRed_green_blue_alpha_(*TINT).CGColor())
    window.setAppearance_(NSAppearance.appearanceNamed_(DARK))
    window.setTitlebarAppearsTransparent_(True)
    window.setOpaque_(False)
    window.setBackgroundColor_(NSColor.clearColor())
    for view in (pane, veil):
        view.setAutoresizingMask_(FOLLOW)
        frame.addSubview_positioned_relativeTo_(view, BELOW, content)

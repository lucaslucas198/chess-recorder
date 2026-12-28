"""Draws packaging/icon.png, the icon of the Mac app, from chess_recorder/logo.py."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication, QImage, QPainter

from chess_recorder.logo import paint_logo

app = QGuiApplication([])
image = QImage(1024, 1024, QImage.Format.Format_ARGB32)
image.fill(0)
painter = QPainter(image)
paint_logo(painter, QRectF(0, 0, 1024, 1024), margin=0.098)
painter.end()
image.save(str(Path(__file__).with_name("icon.png")))

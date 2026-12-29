"""Draws packaging/icon.png and icon.ico, the icons of the Mac and the Windows app, from
chess_recorder/logo.py."""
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

# Windows shows it from 16 pixels up, without the empty edge a Mac wants.
from PIL import Image  # noqa: E402

sizes = []
for side in (16, 20, 24, 32, 40, 48, 64, 128, 256):
    image = QImage(side, side, QImage.Format.Format_RGBA8888)
    image.fill(0)
    painter = QPainter(image)
    paint_logo(painter, QRectF(0, 0, side, side), margin=0.02)
    painter.end()
    sizes.append(Image.frombytes("RGBA", (side, side), bytes(image.constBits())))
sizes[-1].save(Path(__file__).with_name("icon.ico"), append_images=sizes[:-1],
               sizes=[picture.size for picture in sizes])

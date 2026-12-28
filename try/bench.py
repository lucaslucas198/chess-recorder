"""What costs time in the menu on this Mac? Gaps between frames for a few variants."""
import os, statistics as st, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QWidget
from chess_recorder.menu import Menu
app = QApplication([]); s = app.primaryScreen(); print("SCREEN", s.geometry(), "scale", s.devicePixelRatio(), "Hz", s.refreshRate(), os.uname().machine, flush=True)
print(subprocess.run("sysctl -n machdep.cpu.brand_string hw.ncpu; system_profiler SPDisplaysDataType | head -20; uptime", shell=True, capture_output=True, text=True).stdout, flush=True)
class Plain(QWidget):
    def __init__(self, clear, moving, part):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
        if clear: self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(468, 548); self.moving, self.part, self.n, self.at = moving, part, 0, []
        self.move(200, 80); self.show(); self.t = QTimer(self); self.t.setTimerType(Qt.TimerType.PreciseTimer); self.t.timeout.connect(self.go); self.t.start(16)
    def go(self):
        self.n += 1
        if self.moving: self.move(200 + self.n % 100, 80)
        self.update(QRect(100, 100, 150, 150)) if self.part else self.update()
    def paintEvent(self, e):
        self.at.append(time.perf_counter()); p = QPainter(self); p.fillRect(100, 100, 150, 150, QColor(self.n * 5 % 255, 90, 200))
def report(name, at, spent=()):
    gaps = [1000 * (b - a) for a, b in zip(at, at[1:])]
    print(f"BENCH {name:34} frames {len(at):4} median {st.median(gaps):5.1f} ms  90% under {sorted(gaps)[int(len(gaps) * .9)]:5.1f}  painting {1000 * st.median(spent) if spent else 0:.1f}", flush=True)
def spin(seconds):
    end = time.time() + seconds
    while time.time() < end: app.processEvents(); time.sleep(.0005)
for name, a in (("plain, solid", (0, 0, 0)), ("plain, clear", (1, 0, 0)), ("plain, clear, small part", (1, 0, 1)), ("plain, clear, moving", (1, 1, 0))):
    w = Plain(*a); spin(3); report(name, w.at[10:]); w.t.stop(); w.close(); spin(.2)
m = Menu(lambda: QRect(600, 40, 294, 250), lambda: None); at, spent = [], []; paint = m.paint
def timed(p, now, gone): a = time.perf_counter(); paint(p, now, gone); at.append(a); spent.append(time.perf_counter() - a)
m.paint = timed; m.begin(); spin(4); report("menu", at[5:], spent); at.clear(); spent.clear(); m.enter(); spin(1.2); report("menu, way in", at, spent)

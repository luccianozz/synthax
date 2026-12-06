"""EQ curve with 3 draggable points (low, mid, high)."""
from math import log10

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from hybrid.state import FREQ_RANGE, STRIP_EQ_DB, EqPoint

F_LO, F_HI = FREQ_RANGE
STRIP_DB = (-STRIP_EQ_DB, STRIP_EQ_DB)
HANDLE_R = 5
GRAB_PX = 12


def freq_to_x(f: float, w: float) -> float:
    return w * log10(f / F_LO) / log10(F_HI / F_LO)


def x_to_freq(x: float, w: float) -> float:
    return F_LO * (F_HI / F_LO) ** (x / w)


def db_to_y(db: float, h: float, lo: float = STRIP_DB[0], hi: float = STRIP_DB[1]) -> float:
    return h * (hi - db) / (hi - lo)


def y_to_db(y: float, h: float, lo: float = STRIP_DB[0], hi: float = STRIP_DB[1]) -> float:
    return hi - y / h * (hi - lo)


class EqCurveWidget(QWidget):
    points_edited = Signal(list)

    def __init__(self, drag_freq=True, db_range=STRIP_DB, color="#4caf50", parent=None):
        super().__init__(parent)
        self.drag_freq = drag_freq
        self.lo, self.hi = db_range
        self.color = QColor(color)
        self.points = [EqPoint(100, 0), EqPoint(1000, 0), EqPoint(8000, 0)]
        self.spectrum = None          # 32 log-spaced band levels 0..1, drawn behind the curve
        self._drag = None
        self.setMinimumSize(110, 60)

    def set_points(self, points):
        self.points = [EqPoint(p.freq, p.gain_db) for p in points]
        self.update()

    def move_point(self, i, freq, gain_db):
        """Edit one point as a drag would, clamped to the widget's ranges."""
        p = self.points[i]
        if self.drag_freq:
            p.freq = min(max(freq, F_LO), F_HI)
        p.gain_db = min(max(gain_db, self.lo), self.hi)
        self.update()
        self.points_edited.emit([EqPoint(q.freq, q.gain_db) for q in self.points])

    def set_spectrum(self, bands):
        self.spectrum = list(bands) if bands else None
        self.update()

    def _xy(self, p):
        return QPointF(freq_to_x(p.freq, self.width()), db_to_y(p.gain_db, self.height(), self.lo, self.hi))

    def paintEvent(self, _):
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        if self.spectrum:
            n = len(self.spectrum)
            bw = self.width() / n
            g.setPen(Qt.NoPen)
            g.setBrush(QColor(255, 255, 255, 40))
            for i, v in enumerate(self.spectrum):
                bh = v * self.height()
                g.drawRect(int(i * bw), int(self.height() - bh), max(1, int(bw) - 1), int(bh))
        g.setPen(QPen(QColor("#666"), 1, Qt.DashLine))
        zero = db_to_y(0, self.height(), self.lo, self.hi)
        g.drawLine(0, zero, self.width(), zero)
        pts = [QPointF(0, self._xy(self.points[0]).y()), *map(self._xy, self.points),
               QPointF(self.width(), self._xy(self.points[-1]).y())]
        path = QPainterPath(pts[0])
        for a, b in zip(pts, pts[1:]):
            mid = (a.x() + b.x()) / 2
            path.cubicTo(QPointF(mid, a.y()), QPointF(mid, b.y()), b)
        g.setPen(QPen(self.color, 2))
        g.drawPath(path)
        g.setBrush(self.color)
        for p in self.points:
            g.drawEllipse(self._xy(p), HANDLE_R, HANDLE_R)

    def mousePressEvent(self, e):
        pos = e.position()
        dists = [(abs(self._xy(p).x() - pos.x()) + abs(self._xy(p).y() - pos.y()), i)
                 for i, p in enumerate(self.points)]
        d, i = min(dists)
        self._drag = i if d <= GRAB_PX * 2 else None

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        pos = e.position()
        self.move_point(self._drag, x_to_freq(max(pos.x(), 0), self.width()),
                        y_to_db(pos.y(), self.height(), self.lo, self.hi))

    def mouseReleaseEvent(self, _):
        self._drag = None

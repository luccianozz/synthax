"""Timeline (M11): one row per strip, bars across, its blocks drawn, a playhead at the song bar."""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

ROW_H = 18
LABEL_W = 70
TOP = 16                  # room for the bar numbers and the "bar N" tag
PHRASE_BARS = 16
MIN_BARS = 32
INSIDE, OUTSIDE, PLAYHEAD, GRID, PHRASE = QColor("#4caf50"), QColor("#2e7d32"), QColor("#ffb300"), QColor("#333"), QColor("#555")


class TimelineWidget(QWidget):
    def __init__(self):
        super().__init__()
        self._rows: list[tuple[str, list]] = []
        self._pos: int | None = None
        self.setMinimumHeight(TOP + 14)         # rows shrink to fit: the window must stay laptop-sized
        self.setMaximumHeight(140)

    def sizeHint(self):
        return QSize(400, TOP + ROW_H * max(1, len(self._rows)))

    def _row_h(self):
        return min(ROW_H, (self.height() - TOP) / max(1, len(self._rows)))

    def set_blocks(self, order, blocks):
        self._rows = [(n, list(blocks.get(n, []))) for n in order]
        self.updateGeometry()
        self.update()

    def set_position(self, song_bar):
        self._pos = song_bar
        self.update()

    def rows(self):
        return list(self._rows)

    def span(self) -> int:
        """Bars drawn: the last block end rounded up to a phrase, the playhead + 8, at least 32."""
        ends = [t if t is not None else f + PHRASE_BARS for _, bl in self._rows for f, t in bl]
        last = max(ends, default=0)
        last = -(-last // PHRASE_BARS) * PHRASE_BARS
        return max(MIN_BARS, last, (self._pos or 0) + 8)

    def first_bar(self) -> int:
        """Left edge: 1 until the playhead nears the right, then it sits at 3/4 of the width."""
        n = self.span()
        if self._pos is None or self._pos < n - 8:
            return 1
        return max(1, self._pos - n * 3 // 4)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = max(1, self.width() - LABEL_W)
        n, first = self.span(), self.first_bar()
        bw = w / n
        x = lambda bar: LABEL_W + (bar - first) * bw
        for b in range(first, first + n + 1):
            if (b - 1) % PHRASE_BARS == 0:
                p.setPen(QPen(PHRASE if b > 1 else GRID, 1))
                p.drawLine(int(x(b)), TOP - 4, int(x(b)), self.height())
                p.setPen(QPen(PHRASE))
                p.drawText(int(x(b)) + 2, 12, str(b))
        rh = self._row_h()
        for i, (name, blocks) in enumerate(self._rows):
            y = TOP + i * rh
            p.setPen(QPen(QColor("#ddd")))
            p.drawText(QRectF(0, y, LABEL_W - 6, rh), Qt.AlignRight | Qt.AlignVCenter, name)
            for f, t in blocks or [(1, None)]:
                end = t if t is not None else first + n
                inside = self._pos is not None and f <= self._pos <= end
                p.setPen(Qt.NoPen)
                p.setBrush(INSIDE if inside else OUTSIDE)
                p.drawRoundedRect(QRectF(x(f), y + 2, x(end + 1) - x(f), rh - 4), 3, 3)
        if self._pos is not None:
            p.setPen(QPen(PLAYHEAD, 1))
            px = int(x(self._pos))
            p.drawLine(px, TOP - 4, px, self.height())
            p.drawText(px + 3, 12, f"bar {self._pos}")
        p.end()

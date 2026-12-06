"""Timeline (M11): one row per strip, bars across, its blocks drawn, a playhead at the song bar."""
from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

ROW_H = 14                # fixed: with many strips the window scrolls the timeline instead
LABEL_W = 70
TOP = 16                  # room for the bar numbers and the "bar N" tag
PHRASE_BARS = 16
MIN_BARS = 32
INSIDE, OUTSIDE, PLAYHEAD, GRID, PHRASE = QColor("#4caf50"), QColor("#2e7d32"), QColor("#ffb300"), QColor("#333"), QColor("#555")


class TimelineWidget(QWidget):
    bar_clicked = Signal(int)          # M15: click a bar to play from it
    def __init__(self):
        super().__init__()
        self._rows: list[tuple[str, list]] = []
        self._pos: int | None = None
        self.setMinimumHeight(TOP + ROW_H)

    def sizeHint(self):
        return QSize(400, TOP + ROW_H * max(1, len(self._rows)))

    def set_blocks(self, order, blocks):
        self._rows = [(n, list(blocks.get(n, []))) for n in order]
        self.setMinimumHeight(TOP + ROW_H * max(1, len(self._rows)))
        self.updateGeometry()
        self.update()

    def set_position(self, song_bar):
        self._pos = song_bar
        self.update()

    def rows(self):
        return list(self._rows)

    def span(self) -> int:
        """Bars drawn: the last block end rounded up to a phrase, at least 32. Fixed: the view scrolls."""
        ends = [t if t is not None else f + PHRASE_BARS for _, bl in self._rows for f, t in bl]
        last = -(-max(ends, default=0) // PHRASE_BARS) * PHRASE_BARS
        return max(MIN_BARS, last)

    def first_bar(self) -> int:
        """Left edge: 1 until the playhead passes 3/4 of the width, then it sits there."""
        n = self.span()
        if self._pos is None or self._pos <= n * 3 // 4:
            return 1
        return self._pos - n * 3 // 4

    def _x(self):
        n, first = self.span(), self.first_bar()
        bw = max(1, self.width() - LABEL_W) / n
        return lambda bar: LABEL_W + (bar - first) * bw

    def _blocks(self):
        """(rect, playhead inside) per drawn block, clipped to the bar area (never over the names)."""
        x, area = self._x(), QRectF(LABEL_W, 0, max(0, self.width() - LABEL_W), self.height())
        last = self.first_bar() + self.span()
        out = []
        for i, (_, blocks) in enumerate(self._rows):
            y = TOP + i * ROW_H
            for f, t in blocks or [(1, None)]:
                end = t if t is not None else last
                r = QRectF(x(f), y + 2, x(end + 1) - x(f), ROW_H - 4).intersected(area)
                if not r.isEmpty():
                    out.append((r, self._pos is not None and f <= self._pos <= end))
        return out

    def bar_at(self, x: float):
        """The song bar under x, or None over the names column."""
        if x < LABEL_W:
            return None
        bw = max(1, self.width() - LABEL_W) / self.span()
        return self.first_bar() + int((x - LABEL_W) // bw)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:              # a stray right/middle click must not jump a live set
            return super().mousePressEvent(e)
        bar = self.bar_at(e.position().x())
        if bar is not None:
            self.bar_clicked.emit(bar)

    def block_rects(self):
        return [r for r, _ in self._blocks()]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n, first = self.span(), self.first_bar()
        x = self._x()
        for b in range(first, first + n + 1):
            if (b - 1) % PHRASE_BARS == 0:
                p.setPen(QPen(PHRASE if b > 1 else GRID, 1))
                p.drawLine(int(x(b)), TOP - 4, int(x(b)), self.height())
                p.setPen(QPen(PHRASE))
                p.drawText(int(x(b)) + 2, 12, str(b))
        p.setPen(QPen(QColor("#ddd")))
        for i, (name, _) in enumerate(self._rows):
            p.drawText(QRectF(0, TOP + i * ROW_H, LABEL_W - 6, ROW_H), Qt.AlignRight | Qt.AlignVCenter, name)
        p.setPen(Qt.NoPen)
        for r, inside in self._blocks():
            p.setBrush(INSIDE if inside else OUTSIDE)
            p.drawRoundedRect(r, 3, 3)
        if self._pos is not None:
            p.setPen(QPen(PLAYHEAD, 1))
            px = int(x(self._pos))
            p.drawLine(px, TOP - 4, px, self.height())
            p.drawText(px + 3, 12, f"bar {self._pos}")
        p.end()

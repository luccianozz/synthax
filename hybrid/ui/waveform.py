"""Live deck 1 waveform: the loopback's peak envelope with the Link beat grid on it."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from hybrid.link_clock import QUANTUM

PHRASE_BARS = 16
LOW, MID, HIGH = QColor("#1b5e20"), QColor("#4caf50"), QColor("#b9f6ca")   # bass dark, mids green, highs pale


def column_colour(shares):
    """Blend the three band colours by their energy shares; highs come out paler and lighter."""
    lo, mi, hi = shares
    if lo + mi + hi == 0:
        return QColor(MID)
    r = int(LOW.red() * lo + MID.red() * mi + HIGH.red() * hi)
    g = int(LOW.green() * lo + MID.green() * mi + HIGH.green() * hi)
    b = int(LOW.blue() * lo + MID.blue() * mi + HIGH.blue() * hi)
    return QColor(r, g, b, int(255 * (0.75 + 0.25 * (lo + mi))))


class WaveformWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.envelope = []
        self.bands = None
        self.beats_per_point = 0.07      # bpm / 60 / envelope_hz
        self.bar_phase = 0.0             # beats into the current bar at the right edge
        self.bar = 0
        self.phrase_start_bar = 0
        self.setMinimumHeight(70)
        self.setMaximumHeight(90)

    def set_envelope(self, values, beats_per_point: float, bands=None):
        self.envelope = list(values)
        self.bands = list(bands) if bands else None
        self.beats_per_point = max(beats_per_point, 1e-6)
        self.update()

    def set_grid(self, bar_phase: float, phrase_start_bar: int, bar: int):
        self.bar_phase, self.phrase_start_bar, self.bar = bar_phase, phrase_start_bar, bar
        self.update()

    def paintEvent(self, _):
        g = QPainter(self)
        g.fillRect(self.rect(), QColor("#111"))
        w, h = self.width(), self.height()
        if not self.envelope:
            g.setPen(QColor("#555"))
            g.drawText(self.rect(), Qt.AlignCenter, "no loopback audio")
            return
        n = min(len(self.envelope), w)
        env = self.envelope[-n:]
        mid = h / 2
        bands = self.bands[-n:] if self.bands and len(self.bands) >= n else None
        g.setPen(QPen(MID, 1))
        for i, v in enumerate(env):
            x = w - n + i
            y = max(1.0, v * (h - 4) / 2)
            if bands:
                g.setPen(QPen(column_colour(bands[i]), 1))
            g.drawLine(x, int(mid - y), x, int(mid + y))
        # grid: beat k at the right edge is bar_phase beats into bar `bar`
        px_per_beat = 1 / self.beats_per_point
        beats_back = 0
        beat_at_edge = self.bar * QUANTUM + self.bar_phase
        while beats_back * px_per_beat < w:
            beat = beat_at_edge - beats_back
            x = int(w - beats_back * px_per_beat)
            k = int(beat // 1)                        # draw at whole beats only
            if beat - k < self.beats_per_point:      # this pixel column holds beat k
                b = k // QUANTUM
                if k % QUANTUM == 0:
                    phrase = (b - (self.phrase_start_bar or 0)) % PHRASE_BARS == 0
                    g.setPen(QPen(QColor("#f9a825" if phrase else "#777"), 2 if phrase else 1))
                    g.drawLine(x, 0, x, h)
                else:
                    g.setPen(QPen(QColor("#333"), 1))
                    g.drawLine(x, h - 6, x, h)
            beats_back += self.beats_per_point
        g.setPen(QPen(QColor("#e53935"), 2))
        g.drawLine(w - 1, 0, w - 1, h)

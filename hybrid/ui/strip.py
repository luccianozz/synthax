"""Mixer strips: one per Sonic Pi loop, plus the master (deck 2)."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QComboBox, QDial, QHBoxLayout, QLabel, QPushButton, QSlider,
                               QVBoxLayout, QWidget)

from hybrid.state import KNOWN_FX, EqPoint
from hybrid.ui.eq_curve import EqCurveWidget

# "+ add fx" choices (from the existing buffers) and each one's main knob: (param, min, max, default)
FX_PARAMS = {
    "compressor": ("threshold", 0.0, 1.0, 0.2),
    "lpf": ("cutoff", 0, 130, 100),
    "hpf": ("cutoff", 0, 130, 30),
    "reverb": ("room", 0.0, 1.0, 0.6),
    "echo": ("mix", 0.0, 1.0, 0.4),
}
MASTER_FREQS = (100, 1000, 8000)
SLIDER_STEPS = 1000
assert tuple(FX_PARAMS) == KNOWN_FX


class Meter(QWidget):
    def __init__(self):
        super().__init__()
        self.level = 0.0
        self.setFixedWidth(10)
        self.setMinimumHeight(90)

    def set_level(self, v):
        self.level = v
        self.update()

    def paintEvent(self, _):
        g = QPainter(self)
        g.fillRect(self.rect(), QColor("#222"))
        h = int(self.height() * min(self.level, 1.0))
        g.fillRect(0, self.height() - h, self.width(), h, QColor("#e53935" if self.level > 1 else "#4caf50"))


class StepCells(QWidget):
    """16 cells for the current bar; a cell lights when the loop triggered on that 16th."""

    def __init__(self):
        super().__init__()
        self.lit = [False] * 16
        self.last = 0.0
        self.setFixedHeight(12)

    def hit(self, beat_in_bar):
        if beat_in_bar < self.last:
            self.lit = [False] * 16
        self.last = beat_in_bar
        self.lit[int((beat_in_bar - 1) * 4) % 16] = True
        self.update()

    def paintEvent(self, _):
        g = QPainter(self)
        w = self.width() / 16
        for i, on in enumerate(self.lit):
            g.fillRect(int(i * w) + 1, 0, int(w) - 1, self.height(),
                       QColor("#4caf50" if on else "#333" if i % 4 else "#444"))


def _vslider(value=0.8):
    s = QSlider(Qt.Vertical)
    s.setRange(0, SLIDER_STEPS)
    s.setValue(int(value * SLIDER_STEPS))
    s.setMinimumHeight(90)
    return s


class StripWidget(QWidget):
    toggled = Signal(str)
    volume_edited = Signal(str, float)
    eq_edited = Signal(str, list)
    fx_edited = Signal(str, list)

    def __init__(self, name):
        super().__init__()
        self.name = name
        self.fx = []
        self.on_button = QPushButton("ON")
        self.on_button.setCheckable(True)
        self.on_button.setChecked(True)
        self.on_button.clicked.connect(lambda: self.toggled.emit(self.name))
        self.eq = EqCurveWidget(drag_freq=True)
        self.eq.points_edited.connect(lambda pts: self.eq_edited.emit(self.name, pts))
        self.steps = StepCells()
        self.fx_box = QVBoxLayout()
        self.add_box = QComboBox()
        self.add_box.addItems(["+ add fx", *FX_PARAMS])
        self.add_box.activated.connect(self._add_chosen)
        self.meter = Meter()
        self.volume = _vslider()
        self.volume.valueChanged.connect(lambda v: self.volume_edited.emit(self.name, v / SLIDER_STEPS))

        head = QHBoxLayout()
        head.addWidget(QLabel(f"<b>{name}</b>"))
        head.addWidget(self.on_button)
        bottom = QHBoxLayout()
        bottom.addWidget(self.meter)
        bottom.addWidget(self.volume)
        lay = QVBoxLayout(self)
        lay.addLayout(head)
        lay.addWidget(self.eq)
        lay.addWidget(self.steps)
        lay.addLayout(self.fx_box)
        lay.addWidget(self.add_box)
        lay.addLayout(bottom)
        self.setMinimumWidth(150)

    def update_from(self, s):
        self.on_button.setChecked(s.on)
        self.on_button.setText("ON" if s.on else "OFF")
        self.eq.set_points(s.eq)
        self.volume.blockSignals(True)
        self.volume.setValue(int(s.volume * SLIDER_STEPS))
        self.volume.blockSignals(False)
        if s.fx != self.fx:
            self.fx = [dict(f, params=dict(f["params"])) for f in s.fx]
            self._rebuild_fx()

    def show_hit(self, beat_in_bar: float):
        self.steps.hit(beat_in_bar)

    def step_lit(self, i: int) -> bool:
        return self.steps.lit[i]

    def set_level(self, v):
        self.meter.set_level(v)

    def add_fx(self, name):
        param, _, _, default = FX_PARAMS[name]
        self.fx.append({"name": name, "params": {param: default}})
        self._rebuild_fx()
        self._emit_fx()

    def _add_chosen(self, index):
        if index > 0:
            self.add_fx(self.add_box.itemText(index))
        self.add_box.setCurrentIndex(0)

    def _emit_fx(self):
        self.fx_edited.emit(self.name, [dict(f, params=dict(f["params"])) for f in self.fx])

    def _rebuild_fx(self):
        while self.fx_box.count():
            row = self.fx_box.takeAt(0).layout()
            if row:
                _clear(row)
        for i, f in enumerate(self.fx):
            param, lo, hi, _ = FX_PARAMS.get(f["name"], ("mix", 0.0, 1.0, 0.5))
            dial = QDial()
            dial.setFixedSize(32, 32)
            dial.setRange(0, SLIDER_STEPS)
            dial.setValue(int((f["params"].get(param, lo) - lo) / (hi - lo) * SLIDER_STEPS))
            dial.valueChanged.connect(lambda v, i=i, p=param, lo=lo, hi=hi: self._set_param(i, p, lo + v / SLIDER_STEPS * (hi - lo)))
            remove = QPushButton("×")
            remove.setFixedWidth(22)
            remove.clicked.connect(lambda _=False, i=i: self._remove(i))
            row = QHBoxLayout()
            row.addWidget(QLabel(f["name"]))
            row.addWidget(dial)
            row.addWidget(remove)
            self.fx_box.addLayout(row)

    def _set_param(self, i, param, value):
        self.fx[i]["params"][param] = round(value, 3)
        self._emit_fx()

    def _remove(self, i):
        del self.fx[i]
        self._rebuild_fx()
        self._emit_fx()


def _clear(layout):
    while layout.count():
        w = layout.takeAt(0).widget()
        if w:
            w.deleteLater()


class MasterStripWidget(QWidget):
    volume_edited = Signal(float)
    eq_edited = Signal(str, float)       # band, dB
    cue_toggled = Signal()
    cue_level_edited = Signal(float)

    def __init__(self):
        super().__init__()
        self.cue_button = QPushButton("CUE")
        self.cue_button.setCheckable(True)
        self.cue_button.clicked.connect(lambda: self.cue_toggled.emit())
        self.cue_level = QDial()
        self.cue_level.setFixedSize(32, 32)
        self.cue_level.setRange(0, SLIDER_STEPS)
        self.cue_level.valueChanged.connect(lambda v: self.cue_level_edited.emit(v / SLIDER_STEPS))
        self.eq = EqCurveWidget(drag_freq=False, db_range=(-60.0, 6.0), color="#f9a825")
        self.eq.set_points([EqPoint(f, 0) for f in MASTER_FREQS])
        self.eq.points_edited.connect(self._eq_moved)
        self.clip_label = QLabel("")
        self.meter = Meter()
        self.volume = _vslider(0.0)
        self.volume.valueChanged.connect(lambda v: self.volume_edited.emit(v / SLIDER_STEPS))

        head = QHBoxLayout()
        head.addWidget(QLabel("<b>MASTER</b>"))
        head.addWidget(self.cue_button)
        head.addWidget(self.cue_level)
        bottom = QHBoxLayout()
        bottom.addWidget(self.meter)
        bottom.addWidget(self.volume)
        lay = QVBoxLayout(self)
        lay.addLayout(head)
        lay.addWidget(self.eq)
        lay.addWidget(QLabel("follows deck 2 EQ"))
        lay.addWidget(self.clip_label)
        lay.addLayout(bottom)
        self.setMinimumWidth(150)
        self._bands = [m.gain_db for m in self.eq.points]

    def update_from(self, m):
        self.cue_button.setChecked(m.cue)
        self.eq.set_points([EqPoint(f, db) for f, db in zip(MASTER_FREQS, (m.low_db, m.mid_db, m.high_db))])
        self._bands = [m.low_db, m.mid_db, m.high_db]
        for w, v in ((self.volume, m.volume), (self.cue_level, m.cue_level)):
            w.blockSignals(True)
            w.setValue(int(v * SLIDER_STEPS))
            w.blockSignals(False)

    def set_level(self, v):
        self.meter.set_level(v)

    def set_clip(self, on: bool):
        self.clip_label.setText("<b style='color:#e53935'>CLIP (est.)</b>" if on else "")

    def _eq_moved(self, pts):
        for band, old, p in zip(("low", "mid", "high"), self._bands, pts):
            if p.gain_db != old:
                self.eq_edited.emit(band, p.gain_db)
        self._bands = [p.gain_db for p in pts]

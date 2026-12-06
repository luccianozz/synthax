"""Mixer state shared by the hub, the window and the mix files."""
from dataclasses import dataclass, field
from math import log10

FX_TYPES = ("echo", "lpf", "hpf", "reverb")      # master beat FX, all four always in the chain
FX_BEATS = (0.25, 0.5, 1.0, 2.0, 4.0)
KNOWN_FX = ("compressor", "lpf", "hpf", "reverb", "echo")   # what "+ add fx" offers
STRIP_EQ_DB = 15.0          # one Sonic Pi :eq node spans -15..+15 dB
FREQ_RANGE = (20.0, 20000.0)


def knob_to_db(v: float) -> float:
    """DJ-style EQ knob (0..1) to dB: 0 kills (-60), 0.5 is flat, 1 is +6."""
    if v <= 0.5:
        return -60.0 if v <= 0 else max(-60.0, 40 * log10(2 * v))
    return 12 * (v - 0.5)


def db_to_knob(db: float) -> float:
    """Inverse of knob_to_db, so screen dB edits can be compared with knob positions."""
    if db <= 0:
        return 10 ** (db / 40) / 2
    return 0.5 + db / 12


@dataclass
class EqPoint:
    freq: float
    gain_db: float


def _default_eq():
    return [EqPoint(100, 0), EqPoint(1000, 0), EqPoint(8000, 0)]


@dataclass
class StripState:
    name: str
    on: bool = True
    volume: float = 0.8
    eq: list = field(default_factory=_default_eq)
    fx: list = field(default_factory=list)   # [{"name": str, "params": dict}]


@dataclass
class MasterState:
    volume: float = 0.0          # Sonic Pi stays off the speakers until the fader is raised
    low_db: float = 0
    mid_db: float = 0
    high_db: float = 0
    cue: bool = False
    cue_level: float = 0.8
    xf: float = 1.0              # crossfader gain for deck 2 (constant power), 1 = full
    fx_type: str = "echo"       # master beat FX (deck 2 FX section)
    fx_on: bool = False
    fx_mix: float = 0.5
    fx_beats: float = 1.0


class SoftTakeover:
    """Hardware control that only takes over again once it reaches the screen's value."""

    def __init__(self, tolerance: float = 0.02):
        self.tolerance = tolerance
        self.target = None       # None = hardware owns the value
        self.last_hw = None

    def screen_set(self, value: float):
        self.target = value

    def feed(self, hw: float):
        prev, self.last_hw = self.last_hw, hw
        if self.target is None:
            return hw
        near = abs(hw - self.target) <= self.tolerance
        crossed = prev is not None and (prev - self.target) * (hw - self.target) < 0
        if near or crossed:
            self.target = None
            return hw
        return None


class MixerState:
    def __init__(self):
        self.strips: dict[str, StripState] = {}
        self.order: list[str] = []
        self.master = MasterState()
        self.scenes: dict[int, dict] = {}     # 0-7 -> scene dict (hybrid/scenes.py)

    def register(self, names: list[str]) -> None:
        """Show these strips in this order; settings of known strips are kept."""
        for n in names:
            self.strips.setdefault(n, StripState(n))
        self.order = list(names)

    def strip_at(self, index: int):
        return self.strips[self.order[index]] if 0 <= index < len(self.order) else None

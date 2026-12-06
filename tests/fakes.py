"""Stand-ins for hardware-backed objects."""
from hybrid.link_clock import LinkSnapshot


class FakeLink:
    """Same surface as hybrid.link_clock.LinkClock, driven by attributes."""

    def __init__(self, bpm=126.0, beat=0.0, peers=1, micros=0):
        self.bpm, self.beat, self.peers, self.micros = bpm, beat, peers, micros
        self.set_calls = []

    def read(self):
        return LinkSnapshot(self.bpm, self.beat, self.peers)

    def set_tempo(self, bpm):
        self.bpm = bpm
        self.set_calls.append(bpm)

    def now_micros(self):
        return self.micros

    def time_at_beat(self, beat):
        return int(self.micros + (beat - self.beat) * 60_000_000 / self.bpm)

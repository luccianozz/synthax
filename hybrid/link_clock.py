"""Ableton Link session (tempo, beat, peers), shared with Rekordbox and Sonic Pi."""
from dataclasses import dataclass

QUANTUM = 4


@dataclass
class LinkSnapshot:
    bpm: float
    beat: float
    peers: int

    @property
    def bar(self) -> int:
        return int(self.beat // QUANTUM)

    @property
    def beat_in_bar(self) -> int:
        return int(self.beat % QUANTUM) + 1


class LinkClock:
    def __init__(self):
        import link   # LinkPython-extern; imported here so tests don't need it
        self._link = link.Link(120.0)
        self._link.enabled = True

    def read(self) -> LinkSnapshot:
        s = self._link.captureSessionState()
        beat = s.beatAtTime(self._link.clock().micros(), QUANTUM)
        return LinkSnapshot(s.tempo(), beat, self._link.numPeers())

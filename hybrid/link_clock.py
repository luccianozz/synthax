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

    def set_tempo(self, bpm: float) -> None:
        """Set the session tempo: every peer (Rekordbox included) follows."""
        s = self._link.captureAppSessionState()
        s.setTempo(bpm, self.now_micros())
        self._link.commitAppSessionState(s)

    def now_micros(self) -> int:
        return self._link.clock().micros()

    def time_at_beat(self, beat: float) -> int:
        return int(self._link.captureSessionState().timeAtBeat(beat, QUANTUM))

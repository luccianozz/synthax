"""Land changes on the Link grid: next beat or next bar, timed by the hub."""
from math import floor

from PySide6.QtCore import QTimer

from hybrid.link_clock import QUANTUM

HIT_OFFSET_BEATS = 0.13   # Sonic Pi hears a message this much later than the hub's Link clock (measured)


def next_beat(beat: float) -> float:
    return float(floor(beat) + 1)


def next_bar(beat: float, quantum: int = QUANTUM) -> float:
    return float((floor(beat) // quantum + 1) * quantum)


class Scheduler:
    """One pending action per key; the newest replaces the older one.

    Fires at Link's time for the beat, minus the measured Sonic Pi delay. Without a
    Link session (no link, no peers) or for a beat already passed, fires at once.
    """

    def __init__(self, link, timer_factory=None):
        self.link = link
        self.timer_factory = timer_factory or (lambda ms, fn: QTimer.singleShot(ms, fn))
        self.pending: dict[str, float] = {}
        self._serial: dict[str, int] = {}
        self.on_change = None      # called with pending after each change

    def schedule(self, key: str, at_beat: float, action) -> None:
        serial = self._serial.get(key, 0) + 1
        self._serial[key] = serial
        delay_ms = self._delay_ms(at_beat)
        if delay_ms is None:
            self.pending.pop(key, None)
            action()
            self._changed()
            return
        self.pending[key] = at_beat
        self._changed()

        def fire():
            if self._serial.get(key) != serial:
                return              # superseded
            self.pending.pop(key, None)
            action()
            self._changed()

        self.timer_factory(delay_ms, fire)

    def cancel(self, key: str) -> None:
        """Drop a pending action; its timer becomes a no-op when it fires."""
        if key in self.pending or key in self._serial:
            self._serial[key] = self._serial.get(key, 0) + 1
            self.pending.pop(key, None)
            self._changed()

    def _delay_ms(self, at_beat):
        if self.link is None:
            return None
        snap = self.link.read()
        if snap.peers == 0:
            return None
        beat_us = 60_000_000 / snap.bpm
        delay = (self.link.time_at_beat(at_beat) - self.link.now_micros() - HIT_OFFSET_BEATS * beat_us) / 1000
        return None if delay <= 0 else delay

    def _changed(self):
        if self.on_change:
            self.on_change(dict(self.pending))

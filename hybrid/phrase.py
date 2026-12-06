"""Phrase position and song bar, counted in Link bars from a marked start (M11: None until marked)."""

BAR_BEATS = 4


class PhraseCounter:
    def __init__(self, length: int = 16, start_bar: int | None = None):
        self.length = length
        self.start_bar = start_bar
        self.marked = False        # bar 1 set here (button/controller), not adopted from Sonic Pi

    def mark_start(self, bar: int):
        self.start_bar = bar

    def mark_nearest(self, beat: float):
        """A press just before beat 1 means that bar, not the one ending."""
        self.start_bar = round(beat / BAR_BEATS)
        self.marked = True

    def jump(self, beat: float, song_bar: int, lead_beats: float = 0.0):
        """The next bar line at least lead_beats away becomes this song bar (a real mark).
        Sonic Pi schedules ahead, so a line closer than its lead is already committed."""
        next_bar = int(-(-(beat + lead_beats) // BAR_BEATS))              # ceil
        self.start_bar = next_bar - max(1, int(song_bar)) + 1
        self.marked = True

    def adopt(self, song_bar: float, link_bar: float):
        """Sonic Pi says it is at this song position while we are at this Link position (hub restart).
        Positions in bars, fractional: latency between the two readings cancels out."""
        self.start_bar = round(link_bar - song_bar + 1)

    def song_bar(self, bar: int) -> int | None:
        return None if self.start_bar is None else bar - self.start_bar + 1

    def position(self, bar: int) -> tuple[int, int]:
        """(bar in phrase 1..length, bars left after this one)."""
        i = (bar - (self.start_bar or 0)) % self.length
        return i + 1, self.length - 1 - i

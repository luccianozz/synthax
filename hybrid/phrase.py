"""Phrase position counted in Link bars from a marked start."""


class PhraseCounter:
    def __init__(self, length: int = 16, start_bar: int = 0):
        self.length = length
        self.start_bar = start_bar

    def mark_start(self, bar: int):
        self.start_bar = bar

    def position(self, bar: int) -> tuple[int, int]:
        """(bar in phrase 1..length, bars left after this one)."""
        i = (bar - self.start_bar) % self.length
        return i + 1, self.length - 1 - i

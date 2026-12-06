from hybrid.hub import HIT_OFFSET_BEATS
from hybrid.quantize import Scheduler, next_bar, next_beat
from tests.fakes import FakeLink


def test_next_beat_and_bar():
    assert next_beat(68.2) == 69 and next_bar(68.2) == 72 and next_bar(72.0) == 76
    assert next_beat(69.0) == 70


def test_scheduler_fires_at_link_time_minus_offset():
    link = FakeLink(bpm=120, beat=10.0, micros=0)
    fired, timers = [], []
    s = Scheduler(link, timer_factory=lambda ms, fn: timers.append((ms, fn)))
    s.schedule("kick", 11.0, lambda: fired.append("kick"))
    assert abs(timers[-1][0] - (500 - HIT_OFFSET_BEATS * 500)) < 1
    assert s.pending == {"kick": 11.0}
    timers[-1][1]()
    assert fired == ["kick"] and s.pending == {}


def test_scheduler_replaces_pending_for_same_key():
    link = FakeLink(bpm=120, beat=10.0, micros=0)
    fired, timers = [], []
    s = Scheduler(link, timer_factory=lambda ms, fn: timers.append((ms, fn)))
    s.schedule("kick", 11.0, lambda: fired.append("a"))
    s.schedule("kick", 12.0, lambda: fired.append("b"))
    timers[0][1]()
    assert fired == []                      # superseded timer does nothing
    timers[1][1]()
    assert fired == ["b"] and s.pending == {}


def test_no_link_or_no_peers_applies_now():          # Review Focus 1
    fired, timers = [], []
    Scheduler(None, timer_factory=lambda ms, fn: timers.append(1)).schedule("k", 5, lambda: fired.append(1))
    assert fired == [1] and timers == []
    link = FakeLink(bpm=120, beat=0, micros=0, peers=0)
    Scheduler(link, timer_factory=lambda ms, fn: timers.append(1)).schedule("k", 5, lambda: fired.append(1))
    assert fired == [1, 1] and timers == []


def test_past_beat_applies_now():
    link = FakeLink(bpm=120, beat=10.0, micros=0)
    fired = []
    Scheduler(link, timer_factory=lambda ms, fn: None).schedule("k", 9.0, lambda: fired.append(1))
    assert fired == [1]

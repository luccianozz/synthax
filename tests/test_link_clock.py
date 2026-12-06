from hybrid.link_clock import LinkClock
from tests.fakes import FakeLink


def test_fake_link_contract_matches_real():
    for name in ("read", "set_tempo", "time_at_beat", "now_micros"):
        assert callable(getattr(LinkClock, name)) and callable(getattr(FakeLink, name))


def test_time_at_beat_uses_tempo():
    f = FakeLink(bpm=120, beat=10.0, micros=0)
    assert f.time_at_beat(11.0) == 500_000

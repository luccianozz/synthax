import time

from hybrid.mixfile import DebouncedSaver, load_mix, mix_path, save_mix
from hybrid.state import EqPoint, MixerState


def test_round_trip(tmp_path):
    m = MixerState()
    m.register(["kick"])
    m.strips["kick"].eq[1] = EqPoint(800, -3)
    m.strips["kick"].fx = [{"name": "compressor", "params": {"threshold": 0.35}}]
    save_mix(tmp_path / "a.mix.json", m)
    back = load_mix(tmp_path / "a.mix.json")
    assert back.strips["kick"].eq[1] == EqPoint(800, -3)
    assert back.strips["kick"].fx[0]["params"]["threshold"] == 0.35
    assert back.order == ["kick"]


def test_master_volume_not_restored(tmp_path):
    m = MixerState()
    m.master.volume = 0.9
    m.master.low_db = -6
    save_mix(tmp_path / "a.mix.json", m)
    back = load_mix(tmp_path / "a.mix.json")
    assert back.master.volume == 0.0
    assert back.master.low_db == -6


def test_missing_file_gives_defaults(tmp_path):
    assert load_mix(tmp_path / "nope.mix.json").strips == {}


def test_corrupt_file_renamed_not_overwritten(tmp_path):   # Review Focus 2
    p = tmp_path / "bad.mix.json"
    p.write_text("{not json")
    m = load_mix(p)
    assert m.strips == {}
    assert (tmp_path / "bad.mix.json.bad").read_text() == "{not json"


def test_save_is_atomic(tmp_path):
    p = tmp_path / "a.mix.json"
    save_mix(p, MixerState())
    assert p.exists()
    assert not list(tmp_path.glob("*.tmp"))


def test_mix_path(tmp_path):
    assert mix_path("deep_minimal", tmp_path) == tmp_path / "deep_minimal.mix.json"


def test_debounce_collapses_pokes():
    calls = []
    s = DebouncedSaver(lambda: calls.append(1), delay=0.05)
    for _ in range(10):
        s.poke()
    time.sleep(0.15)
    assert calls == [1]


def test_flush_saves_now():
    calls = []
    s = DebouncedSaver(lambda: calls.append(1), delay=10)
    s.poke()
    s.flush()
    assert calls == [1]


def test_bad_values_and_unknown_fx_are_cleaned(tmp_path):              # review #3
    import json
    p = tmp_path / "x.mix.json"
    p.write_text(json.dumps({"version": 1, "master": {}, "order": ["kick"], "strips": {"kick": {
        "name": "kick", "on": 1, "volume": "0.5",
        "eq": [{"freq": 0, "gain_db": "-3"}, {"freq": 1000, "gain_db": 0}, {"freq": 99999, "gain_db": 40}],
        "fx": [{"name": "lpf", "params": {"cutoff": "70"}}, {"name": "bogus", "params": {}},
               {"name": "reverb"}, {"name": "echo", "params": {"mix": "loud"}}]}}}))
    s = load_mix(p).strips["kick"]
    assert s.on is True and s.volume == 0.5
    assert s.eq[0] == EqPoint(20, -3) and s.eq[2] == EqPoint(20000, 15)
    assert s.fx == [{"name": "lpf", "params": {"cutoff": 70.0}}, {"name": "reverb", "params": {}}]

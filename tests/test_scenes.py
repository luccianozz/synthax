import json

from hybrid.mixfile import load_mix, save_mix
from hybrid.scenes import apply, snapshot
from hybrid.state import EqPoint, MixerState


def test_snapshot_and_apply_round_trip():
    m = MixerState()
    m.register(["kick", "sub"])
    m.strips["sub"].on = False
    m.strips["sub"].eq[1] = EqPoint(800, -3)
    m.strips["kick"].fx = [{"name": "lpf", "params": {"cutoff": 70}}]
    m.master.fx_on, m.master.fx_type = True, "hpf"
    sc = snapshot(m, "intro")
    assert sc["name"] == "intro" and json.dumps(sc)          # plain JSON data
    m.strips["sub"].on = True
    m.strips["kick"].fx = []
    m.master.fx_on = False
    assert apply(m, sc) == {"sub", "kick"}
    assert m.strips["sub"].on is False and m.strips["sub"].eq[1] == EqPoint(800, -3)
    assert m.strips["kick"].fx == [{"name": "lpf", "params": {"cutoff": 70}}]
    assert m.master.fx_on is True and m.master.fx_type == "hpf"


def test_apply_reports_only_changed_strips():
    m = MixerState()
    m.register(["kick", "sub"])
    sc = snapshot(m)
    assert apply(m, sc) == set()


def test_apply_ignores_unknown_strips():                # Review Focus 1
    m = MixerState()
    m.register(["kick"])
    sc = {"name": "", "strips": {"ghost": {"on": False, "volume": 0.1, "eq": [[100, 0], [1000, 0], [8000, 0]], "fx": []}}, "master": {}}
    assert apply(m, sc) == set()


def test_snapshot_excludes_physical_master_controls():
    m = MixerState()
    m.master.volume, m.master.low_db, m.master.cue, m.master.xf = 0.9, -60, True, 0.3
    sc = snapshot(m)
    assert set(sc["master"]) == {"fx_type", "fx_on", "fx_mix", "fx_beats"}


def test_scenes_round_trip_in_mix_file(tmp_path):
    m = MixerState()
    m.register(["kick"])
    m.scenes[3] = snapshot(m, "drop")
    save_mix(tmp_path / "a.mix.json", m)
    back = load_mix(tmp_path / "a.mix.json")
    assert back.scenes[3]["name"] == "drop" and back.scenes[3]["strips"]["kick"]["on"] is True


def test_corrupt_scene_dropped(tmp_path):
    p = tmp_path / "a.mix.json"
    p.write_text(json.dumps({"version": 1, "master": {}, "strips": {}, "order": [],
                             "scenes": {"2": "junk", "9": {"name": "out of range", "strips": {}, "master": {}},
                                        "4": {"name": "ok", "strips": {}, "master": {}}}}))
    assert list(load_mix(p).scenes) == [4]


def test_loaded_scenes_are_cleaned_like_strips(tmp_path):              # review #7
    p = tmp_path / "a.mix.json"
    p.write_text(json.dumps({"version": 1, "master": {}, "strips": {}, "order": [], "scenes": {
        "0": {"name": "x", "strips": {"kick": {"on": 1, "volume": "2"}},        # no eq/fx, bad types
              "master": {"fx_type": "bogus", "fx_on": 1, "fx_mix": 3, "fx_beats": 7}}}}))
    sc = load_mix(p).scenes[0]
    k = sc["strips"]["kick"]
    assert k["on"] is True and k["volume"] == 1.0 and len(k["eq"]) == 3 and k["fx"] == []
    assert sc["master"] == {"fx_type": "echo", "fx_on": True, "fx_mix": 1.0, "fx_beats": 4.0}
    m = MixerState()
    m.register(["kick"])
    assert apply(m, sc) == {"kick"}                                     # and applying it never raises

import json

from hybrid.link_clock import LinkSnapshot
from hybrid.osc_proto import fx_msg, master_msg, strip_msg
from hybrid.state import MasterState, StripState


def test_strip_msg_layout():
    s = StripState("kick", volume=0.5)
    addr, args = strip_msg(s)
    assert addr == "/mix/strip"
    assert args == ["kick", 1, 0.5, 100, 0, 1000, 0, 8000, 0]


def test_strip_msg_off():
    assert strip_msg(StripState("hat", on=False))[1][1] == 0


def test_master_msg_layout():
    assert master_msg(MasterState(volume=0.7, cue=True)) == ("/mix/master", [0.7, 0, 0, 0, 1, 0.8])


def test_fx_msg_is_json():
    s = StripState("sub", fx=[{"name": "lpf", "params": {"cutoff": 70}}])
    addr, (name, chain) = fx_msg(s)
    assert addr == "/mix/fx" and name == "sub"
    assert json.loads(chain)[0]["params"]["cutoff"] == 70


def test_link_snapshot_bar_math():
    snap = LinkSnapshot(bpm=126, beat=69.5, peers=1)
    assert (snap.bar, snap.beat_in_bar) == (17, 2)

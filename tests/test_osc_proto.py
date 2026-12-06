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
    assert master_msg(MasterState(volume=0.7, cue=True)) == ("/mix/master", [0.7, 0, 0, 0, 1, 0.8, 1.0])


def test_fx_msg_is_json():
    s = StripState("sub", fx=[{"name": "lpf", "params": {"cutoff": 70}}])
    addr, (name, chain) = fx_msg(s)
    assert addr == "/mix/fx" and name == "sub"
    assert json.loads(chain)[0]["params"]["cutoff"] == 70


def test_link_snapshot_bar_math():
    snap = LinkSnapshot(bpm=126, beat=69.5, peers=1)
    assert (snap.bar, snap.beat_in_bar) == (17, 2)


def test_coalescing_sender_limits_rate_per_control():
    from hybrid.osc_proto import CoalescingSender
    out, now = [], [0.0]
    s = CoalescingSender(lambda a, b: out.append((a, b)), interval=0.05, clock=lambda: now[0])
    s.send("/mix/master", [0.1])
    s.send("/mix/master", [0.2])                 # too soon: held
    s.send("/mix/master", [0.3])                 # replaces the held one
    s.send("/mix/strip", ["kick", 1])            # other control: goes now
    assert out == [("/mix/master", [0.1]), ("/mix/strip", ["kick", 1])]
    now[0] = 0.06
    s.flush()
    assert out[-1] == ("/mix/master", [0.3]) and len(out) == 3
    s.flush()
    assert len(out) == 3                         # nothing left


def test_coalescing_sender_keys_strips_by_name():
    from hybrid.osc_proto import CoalescingSender
    out = []
    s = CoalescingSender(lambda a, b: out.append((a, b)), interval=10, clock=lambda: 0.0)
    s.send("/mix/strip", ["kick", 1])
    s.send("/mix/strip", ["sub", 1])
    assert len(out) == 2


def test_master_msg_has_crossfader():
    assert master_msg(MasterState(xf=0.5))[1] == [0.0, 0, 0, 0, 0, 0.8, 0.5]


def test_fx_master_msg():
    from hybrid.osc_proto import fx_master_msg
    assert fx_master_msg(MasterState(fx_on=True, fx_mix=0.3, fx_beats=0.5)) == ("/mix/fx_master", ["echo", 1, 0.3, 0.5])

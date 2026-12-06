from hybrid.inspector import InspectorState, encode_set_value, parse_set_value


def test_call_ctl_overlay_and_other():
    st = InspectorState()
    st.call("kick", "synth", "sine", {"note": 37, "amp": 1.8})
    st.ctl("kick", "synth", "sine", {"note": 25})
    assert st.strips["kick"].calls[("synth", "sine")] == {"note": 25, "amp": 1.8}
    st.call("", "sample", "bd_haus", {"amp": 1})
    assert ("sample", "bd_haus") in st.strips["(other)"].calls
    st.ctl("sub", "fx", "rlpf", {"cutoff": 58})           # control before any call: still shown
    assert st.strips["sub"].calls[("fx", "rlpf")] == {"cutoff": 58}


def test_fxcode_and_tick():
    st = InspectorState()
    st.fxcode("sub", "rlpf", {"cutoff": 55, "res": 0.3})
    st.tick("sub", "bar", 12)
    assert st.strips["sub"].fx["rlpf"]["res"] == 0.3 and st.strips["sub"].ticks["bar"] == 12


def test_song_switch_keeps_sets_clears_strips():
    st = InspectorState()
    st.set("kill_x", 1)
    st.call("kick", "synth", "sine", {})
    st.clear_strips()
    assert st.sets == {"kill_x": 1} and st.strips == {}


def test_parse_and_encode_set_value():
    assert parse_set_value("1") == 1 and parse_set_value("1.5") == 1.5
    assert parse_set_value("true") is True and parse_set_value("false") is False
    assert parse_set_value(":d1") == ":d1" and parse_set_value("x") == "x"
    assert encode_set_value(1) == "1" and encode_set_value(":d1") == '":d1"' and encode_set_value("x") == '"x"'

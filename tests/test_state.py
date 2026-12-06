from hybrid.state import MixerState, SoftTakeover, knob_to_db


def test_knob_to_db_anchor_points():
    assert knob_to_db(0.0) == -60
    assert knob_to_db(0.5) == 0
    assert knob_to_db(1.0) == 6
    vals = [knob_to_db(i / 100) for i in range(101)]
    assert vals == sorted(vals)


def test_soft_takeover_ignores_hardware_until_it_crosses():
    st = SoftTakeover()
    assert st.feed(0.30) == 0.30          # no screen edit yet: hardware owns it
    st.screen_set(0.80)
    assert st.feed(0.35) is None          # knob still far below
    assert st.feed(0.79) == 0.79          # within tolerance: picked up
    assert st.feed(0.60) == 0.60          # follows from now on


def test_soft_takeover_pickup_by_crossing():
    st = SoftTakeover()
    st.screen_set(0.5)
    assert st.feed(0.2) is None
    assert st.feed(0.7) == 0.7            # jumped across 0.5 in one message


def test_register_keeps_settings_and_follows_new_order():
    m = MixerState()
    m.register(["kick", "sub", "hat"])
    m.strips["sub"].volume = 0.3
    m.register(["sub", "kick"])
    assert m.order == ["sub", "kick"]
    assert m.strips["sub"].volume == 0.3
    assert "hat" in m.strips              # kept, not shown
    assert m.strip_at(0).name == "sub" and m.strip_at(5) is None


def test_db_to_knob_inverts_knob_to_db():
    from hybrid.state import db_to_knob
    for v in (0.1, 0.25, 0.5, 0.75, 1.0):
        assert abs(db_to_knob(knob_to_db(v)) - v) < 1e-9
    assert db_to_knob(-60) < 0.02

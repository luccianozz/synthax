from hybrid.hub import Hub
from hybrid.link_clock import LinkSnapshot
from hybrid.state import MixerState
from hybrid.ui.window import MainWindow


def make(qapp):
    sent = []
    hub = Hub(MixerState(), send=lambda a, b: sent.append((a, b)), osc_port=0)
    return hub, MainWindow(hub), sent


def test_window_builds_strips_in_order(qapp):
    hub, w, _ = make(qapp)
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.handle_osc("/hub/register", ["sub", 1])
    assert w.strip_names() == ["kick", "sub"]
    hub.handle_osc("/hub/register", ["kick", 0])          # Run pressed again
    assert w.strip_names() == ["kick", "sub"]              # no duplicates


def test_phrase_counter_and_mark(qapp):
    hub, w, _ = make(qapp)
    hub.clock.emit(LinkSnapshot(126, 12 * 4 + 1.5, 1))    # bar 12
    assert "13 / 16" in w.top.phrase.text()
    w.top.phrase_button.click()
    assert "1 / 16" in w.top.phrase.text()
    assert "126.0" in w.top.bpm.text()


def test_master_fader_on_screen_reaches_sonic_pi(qapp):
    hub, w, sent = make(qapp)
    w.master.volume_edited.emit(0.6)
    assert sent[-1][0] == "/mix/master" and sent[-1][1][0] == 0.6


def test_controller_warning(qapp):
    hub, w, _ = make(qapp)
    hub.controller.emit(False)
    assert "disconnected" in w.top.controller.text()
    hub.controller.emit(True)
    assert w.top.controller.text() == ""


def test_controller_missing_at_start_is_shown(qapp, monkeypatch):     # review #1
    monkeypatch.setattr("mido.get_input_names", lambda: [])
    hub, w, _ = make(qapp)
    hub.start()
    try:
        assert "disconnected" in w.top.controller.text()
    finally:
        hub.stop()


def test_window_shows_error_and_centre(qapp):
    hub, w, _ = make(qapp)
    hub.sonic_pi_error.emit("boom")
    assert "boom" in w.top.error.text()
    hub.sonic_pi_error.emit("")
    assert w.top.error.text() == ""
    w.top.centre_button.click()                       # no Link in this hub: must not raise


def test_fx_section_edits_reach_hub(qapp):
    hub, w, sent = make(qapp)
    w.master.fx_on.click()
    assert sent[-1][0] == "/mix/fx_master" and sent[-1][1][1] == 1
    w.master.fx_beat_up.click()
    assert hub.state.master.fx_beats == 2.0


def test_pending_reaches_strip_widget(qapp):
    hub, w, _ = make(qapp)
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.pending_changed.emit({"kick": 70.0})
    assert w.strips["kick"].is_pending
    hub.pending_changed.emit({})
    assert not w.strips["kick"].is_pending

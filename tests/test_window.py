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


def test_window_scene_recall_reaches_hub(qapp):
    from tests.fakes import FakeLink
    sent = []
    hub = Hub(MixerState(), send=lambda a, b: sent.append((a, b)), osc_port=0, link=FakeLink(beat=5.0))
    hub.scheduler.timer_factory = lambda ms, fn: None
    w = MainWindow(hub)
    hub.handle_osc("/hub/register", ["kick", 0])
    w.scenes.save.emit(0)
    assert hub.state.scenes[0]["name"] == "scene 1" and w.scenes.buttons[0].text() == "1 scene 1"
    w.scenes.quantize.setCurrentText("phrase")
    w.scenes.recall.emit(0)
    assert "scene" in hub.scheduler.pending and hub.scene_quantize == "phrase"


def test_window_phrase_uses_hub_counter(qapp):
    hub, w, _ = make(qapp)
    hub.clock.emit(LinkSnapshot(126, 12 * 4 + 1.5, 1))
    w.top.phrase_button.click()
    assert hub.phrase.start_bar == 12


def test_window_record_and_run_use_command_client(qapp, tmp_path):
    class FakeCmd:
        def __init__(self):
            self.calls = []
        def reachable(self):
            return True
        def run_file(self, path):
            self.calls.append(("run", str(path))); return True
        def stop_all(self):
            self.calls.append(("stop",)); return True
        def record_start(self):
            self.calls.append(("rec",)); return True
        def record_stop(self, path):
            self.calls.append(("save", str(path))); return True
    hub, w, _ = make(qapp)
    cmd = FakeCmd()
    w.songs.command = cmd
    w.songs.sets_dir = tmp_path
    w.songs.run.emit("/x/demo.rb")
    w.songs.record_button.click()
    w.songs.record_button.click()
    w.songs.stop_button.click()
    assert cmd.calls[0] == ("run", "/x/demo.rb") and cmd.calls[1] == ("rec",)
    assert cmd.calls[2][0] == "save" and cmd.calls[2][1].startswith(str(tmp_path)) and cmd.calls[2][1].endswith(".wav")
    assert cmd.calls[3] == ("stop",)


def test_window_loopback_note_and_frames(qapp):
    from hybrid.audio_monitor import AudioFrame
    hub, w, _ = make(qapp)
    hub.tick()
    assert "no loopback" in w.top.loopback.text()
    frame = AudioFrame(rms=(0.2, 0.3), peak=0.4, clip=False, spectrum=[0.1] * 32, envelope=[0.0, 0.5], bands=[(0, 0, 0), (0.5, 0.3, 0.2)], rate=48000, dropped=0, silent=False)
    hub.audio_frame.emit(frame)
    assert w.waveform.envelope[-1] == 0.5 and w.master.eq.spectrum is not None and w.top.loopback.text() == ""
    silent = AudioFrame(rms=(0.0, 0.0), peak=0.0, clip=False, spectrum=[0.0] * 32, envelope=[0.0], bands=[(0, 0, 0)], rate=48000, dropped=0, silent=True)
    hub.audio_frame.emit(silent)
    assert "silent" in w.top.loopback.text()
    w.deck1.set_clip(True)
    assert "CLIP" in w.deck1.clip_label.text()


def test_window_tempo_entry_ramps(qapp):
    from tests.fakes import FakeLink
    link = FakeLink(bpm=137.0, peers=1)
    hub = Hub(MixerState(), send=lambda a, b: None, osc_port=0, link=link)
    hub._ramp_timer_factory = lambda ms, fn: None
    w = MainWindow(hub)
    w.top.tempo_entry.setValue(125.0)
    w.top.tempo_set.click()
    assert link.set_calls and link.set_calls[-1] < 137.0


def test_window_inspector_toggle_and_wiring(qapp):
    hub, w, sent = make(qapp)
    assert w.inspector.isHidden()
    w.top.inspector_button.click()
    assert not w.inspector.isHidden()
    hub.handle_osc("/hub/set", ["kill_x", "1"])
    hub.tick()
    w.inspector.edits["kill_x"].setText("0")

    w.inspector.edits["kill_x"].setModified(True)      # as typing does
    w.inspector.edits["kill_x"].editingFinished.emit()
    assert sent[-1] == ("/mix/set", ["kill_x", "0"])


def test_window_fits_a_laptop_screen_with_everything_open(qapp):
    hub, w, _ = make(qapp)
    for i, n in enumerate(["kick", "sub", "hat", "drone", "stab", "ping"]):
        hub.handle_osc("/hub/register", [n, i])
    w.top.inspector_button.setChecked(True)
    hub.handle_osc("/hub/set", ["kill_x", "1"])
    hub.tick()
    m = w.minimumSizeHint()
    assert m.width() <= 1050 and m.height() <= 560          # the 14" MacBook is 1512 logical px wide


def test_window_shows_song_bar_and_timeline(qapp):
    hub, w, _ = make(qapp)
    hub.handle_osc("/hub/song", ["b"])
    hub.handle_osc("/hub/register", ["hat", 0, "[[17, 64]]"])
    assert w.timeline.rows() == [("hat", [(17, 64)])]
    assert w.top.song_bar.text() == "bar —"
    w.top.phrase_button.click()                # no Link here: marks the window's bar
    assert w.top.song_bar.text() == "bar 1"
    hub.clock.emit(LinkSnapshot(126, 4 * 4 + 1.5, 1))    # bar 4 -> song bar 5
    assert w.top.song_bar.text() == "bar 5"


def test_window_sonic_spectrum_and_mix_light(qapp):
    from hybrid.audio_monitor import AudioFrame, SideFrame
    hub, w, _ = make(qapp)
    frame = AudioFrame(rms=(0.2, 0.3), peak=0.4, clip=False, spectrum=[0.1] * 32, envelope=[0.0, 0.5], bands=[(0, 0, 0), (0.5, 0.3, 0.2)], rate=48000, dropped=0, silent=False,
                       sonic=SideFrame(rms=(0.5, 0.5), peak=0.5, clip=False, spectrum=[0.9] * 32, silent=False), mix_clip=True)
    hub.audio_frame.emit(frame)
    assert w.master.eq.spectrum[0] == 0.9                        # Sonic Pi's spectrum behind the master EQ
    assert w.waveform.envelope[-1] == 0.5                        # the waveform stays deck 1
    w._levels({"master": 0.5, "mix_clip": True, "sonic_playing": True, "master_real": True})
    assert "MIX CLIP" in w.top.mix_clip.text()
    w._levels({"master": 0.5, "mix_clip": False, "sonic_playing": True, "master_real": True})
    assert w.top.mix_clip.text() == ""


def test_window_sonic_notes(qapp):                               # Review Focus 3
    from hybrid.audio_monitor import AudioFrame, SideFrame
    hub, w, _ = make(qapp)
    silent_sonic = SideFrame(rms=(0.0, 0.0), peak=0.0, clip=False, spectrum=[0.0] * 32, silent=True)
    frame = AudioFrame(rms=(0.2, 0.3), peak=0.4, clip=False, spectrum=[0.1] * 32, envelope=[0.5], bands=[(0.5, 0.3, 0.2)], rate=48000, dropped=0, silent=False, sonic=silent_sonic)
    w._levels({"master": 0.0, "sonic_playing": False})
    hub.audio_frame.emit(frame)
    assert w.top.loopback.text() == ""                           # idle Sonic Pi is not a fault
    assert w.master.eq.spectrum[0] == 0.1                        # silent pair: deck 1's spectrum as before
    w._levels({"master": 0.0, "sonic_playing": True})
    hub.audio_frame.emit(frame)
    assert w.top.loopback.text() == "Sonic Pi silent: check Sonic Pi Out and $__mix_loop_out"
    both = AudioFrame(rms=(0.0, 0.0), peak=0.0, clip=False, spectrum=[0.0] * 32, envelope=[0.0], bands=[(0, 0, 0)], rate=48000, dropped=0, silent=True, sonic=silent_sonic)
    hub.audio_frame.emit(both)
    assert w.top.loopback.text() == "deck 1 silent: check PC MASTER OUT and the Mac's output device · Sonic Pi silent: check Sonic Pi Out and $__mix_loop_out"


def test_window_timeline_scrolls_with_many_strips(qapp):            # M13
    hub, w, _ = make(qapp)
    for i in range(10):
        hub.handle_osc("/hub/register", [f"s{i}", i])
    assert w.timeline_scroll.widget() is w.timeline and w.timeline_scroll.maximumHeight() == 140
    assert w.timeline.minimumHeight() > 140                       # taller than its viewport: it scrolls
    assert w.minimumSizeHint().height() <= 560


def test_timeline_click_jumps(qapp, monkeypatch):                  # M15
    hub, w, _ = make(qapp)
    calls = []
    monkeypatch.setattr(hub, "jump_to", lambda n: calls.append(n) or True)
    w.timeline.bar_clicked.emit(95)
    assert calls == [95]

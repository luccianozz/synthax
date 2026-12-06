from hybrid.state import EqPoint, MasterState, StripState
from hybrid.ui.eq_curve import EqCurveWidget, db_to_y, freq_to_x, x_to_freq, y_to_db
from hybrid.ui.strip import MasterStripWidget, StripWidget


def test_freq_mapping_round_trip_and_log():
    assert freq_to_x(20, 100) == 0 and freq_to_x(20000, 100) == 100
    assert abs(freq_to_x(632.5, 100) - 50) < 0.5          # geometric middle
    assert abs(x_to_freq(freq_to_x(1000, 300), 300) - 1000) < 1


def test_db_mapping_strip_range_is_sonic_pi_eq_range():
    assert db_to_y(15, 100) == 0 and db_to_y(-15, 100) == 100
    assert abs(y_to_db(db_to_y(-3, 80), 80) + 3) < 0.01


def test_db_mapping_custom_range():
    assert db_to_y(-60, 100, lo=-60, hi=6) == 100


def test_curve_emits_edited_points(qapp):
    w = EqCurveWidget(drag_freq=True)
    w.resize(200, 100)
    got = []
    w.points_edited.connect(got.append)
    w.set_points([EqPoint(100, 0), EqPoint(1000, 0), EqPoint(8000, 0)])
    w.move_point(1, freq=2000, gain_db=-6)
    assert got[-1][1] == EqPoint(2000, -6)


def test_master_curve_keeps_freq(qapp):
    w = MasterStripWidget()
    assert w.eq.drag_freq is False
    w.eq.move_point(0, freq=500, gain_db=-60)
    assert w.eq.points[0].freq == 100 and w.eq.points[0].gain_db == -60


def test_gain_clamped_to_range(qapp):
    w = EqCurveWidget(drag_freq=True)
    w.set_points([EqPoint(100, 0), EqPoint(1000, 0), EqPoint(8000, 0)])
    w.move_point(2, freq=8000, gain_db=-40)
    assert w.points[2].gain_db == -15


def test_strip_widget_smoke(qapp):
    w = StripWidget("kick")
    w.update_from(StripState("kick", on=False))
    w.show_hit(3.25)                      # beat 3, second 16th -> cell 9
    assert w.step_lit(9) is True
    w.show_hit(1.0)                       # new bar clears the old one
    assert w.step_lit(9) is False and w.step_lit(0) is True


def test_strip_widget_signals(qapp):
    w = StripWidget("kick")
    toggled, fx = [], []
    w.toggled.connect(toggled.append)
    w.fx_edited.connect(lambda n, chain: fx.append(chain))
    w.on_button.click()
    w.add_fx("lpf")
    assert toggled == ["kick"]
    assert fx[-1] == [{"name": "lpf", "params": {"cutoff": 100}}]


def test_master_widget_update(qapp):
    w = MasterStripWidget()
    w.update_from(MasterState(volume=0.5, low_db=-60, cue=True))
    assert w.cue_button.isChecked() and w.eq.points[0].gain_db == -60


# ---- M6 Task 9 ----

def test_pending_blinks_and_clears(qapp):
    w = StripWidget("kick")
    w.set_pending(70.0)
    assert w.is_pending and w.blink.isActive()
    w.set_pending(None)
    assert not w.is_pending and not w.blink.isActive()


def test_master_fx_section_signals(qapp):
    w = MasterStripWidget()
    got = []
    w.fx_edited.connect(lambda field, value: got.append((field, value)))
    w.fx_on.click()
    assert got[-1] == ("fx_on", True)
    w.fx_type.setCurrentText("lpf")
    assert got[-1] == ("fx_type", "lpf")
    w.fx_beat_up.click()
    assert got[-1] == ("fx_beat", 1)
    w.update_from(MasterState(fx_type="reverb", fx_on=True, fx_beats=2.0))
    assert w.fx_type.currentText() == "reverb" and w.fx_on.isChecked() and "2" in w.fx_beats.text()


# ---- M8 Task 5 ----

def test_scenes_bar_signals(qapp):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from hybrid.ui.scenes import ScenesBar
    bar = ScenesBar()
    got = []
    bar.recall.connect(lambda i: got.append(("recall", i)))
    bar.save.connect(lambda i: got.append(("save", i)))
    bar.quantize_changed.connect(lambda q: got.append(("q", q)))
    QTest.mouseClick(bar.buttons[2], Qt.LeftButton)
    QTest.qWait(500)                                        # single click fires after the double-click interval
    QTest.mouseClick(bar.buttons[2], Qt.RightButton)
    bar.quantize.setCurrentText("phrase")
    assert got == [("recall", 2), ("save", 2), ("q", "phrase")]
    bar.set_scenes({2: {"name": "drop"}})
    assert bar.buttons[2].text() == "3 drop" and bar.buttons[0].text() == "1 –"
    bar.set_pending(True)
    assert "phrase" in bar.pending_label.text()
    bar.set_pending(False)
    assert bar.pending_label.text() == ""


def test_songs_panel_status_and_run(qapp):
    from hybrid.ui.songs import SongsPanel
    p = SongsPanel([("demo", __file__)])
    got = []
    p.run.connect(lambda path: got.append(path))
    p.song_list.setCurrentRow(0)
    p.run_button.click()
    assert got == [__file__]
    p.set_status("Sonic Pi not reachable")
    assert "not reachable" in p.status.text()
    p.set_current("demo")
    assert p.song_list.item(0).isSelected()


def test_songs_panel_highlights_by_song_name(qapp, tmp_path):           # review #2
    from hybrid.ui.songs import SongsPanel
    f = tmp_path / "demo_deep_minimal.rb"
    f.write_text("song :deep_minimal\nstrip :kick do\nend\n")
    p = SongsPanel([("demo_deep_minimal", f)])
    p.set_current("deep_minimal")
    assert p.song_list.item(0).isSelected()


def test_songs_panel_stop_always_resets_and_reports(qapp, tmp_path):   # review #5
    from hybrid.ui.songs import SongsPanel

    class Cmd:
        reachable_now = True
        def reachable(self):
            return self.reachable_now
        def record_start(self):
            return True
        def record_stop(self, path):
            return False
    p = SongsPanel([], command=Cmd(), sets_dir=tmp_path)
    p.record_button.click()                                 # start
    assert p.record_button.isChecked() and p._clock.isActive()
    p.command.reachable_now = False
    p.record_button.click()                                 # stop while "unreachable": still tries
    assert not p._clock.isActive() and "could not save" in p.status.text()
    assert p.record_button.isChecked()                      # kept checked so the user can retry
    p2 = SongsPanel([], command=Cmd(), sets_dir=tmp_path)
    p2.command.reachable_now = False
    p2.record_button.click()
    assert not p2.record_button.isChecked() and "not reachable" in p2.status.text()


def test_scene_double_click_does_not_recall(qapp):                       # review #6
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from hybrid.ui.scenes import ScenesBar
    bar = ScenesBar()
    bar.set_scenes({1: {"name": "a"}})
    got = []
    bar.recall.connect(lambda i: got.append(("recall", i)))
    bar._rename = lambda i: got.append(("rename", i))
    QTest.mouseClick(bar.buttons[1], Qt.LeftButton)
    QTest.mouseDClick(bar.buttons[1], Qt.LeftButton)
    QTest.qWait(500)
    assert got == [("rename", 1)]
    QTest.mouseClick(bar.buttons[1], Qt.LeftButton)
    QTest.qWait(500)
    assert got[-1] == ("recall", 1)


# ---- M9 Task 3 ----

def test_waveform_widget_smoke(qapp):
    from hybrid.ui.waveform import WaveformWidget
    w = WaveformWidget()
    w.set_envelope([0.1, 0.5, 0.2] * 100, beats_per_point=0.07)
    w.set_grid(bar_phase=0.25, phrase_start_bar=0, bar=17)
    w.resize(300, 70)
    w.repaint()
    assert w.envelope[-1] == 0.2


def test_eq_curve_spectrum_is_optional(qapp):
    from hybrid.ui.eq_curve import EqCurveWidget
    w = EqCurveWidget()
    w.set_spectrum([0.5] * 32)
    assert w.spectrum is not None
    w.set_spectrum(None)
    w.repaint()


def test_master_clip_label_real_vs_estimated(qapp):
    m = MasterStripWidget()
    m.set_clip(True, estimated=False)
    assert "est." not in m.clip_label.text() and "CLIP" in m.clip_label.text()
    m.set_clip(True)
    assert "est." in m.clip_label.text()


def test_deck1_panel_has_a_real_level_meter(qapp):
    from hybrid.ui.window import Deck1Panel
    p = Deck1Panel()
    p.set_level(0.5)
    assert p.level.level == 0.5


def test_waveform_widget_takes_band_colours(qapp):
    from hybrid.ui.waveform import WaveformWidget, column_colour
    w = WaveformWidget()
    w.set_envelope([0.2, 0.4], beats_per_point=0.07, bands=[(1, 0, 0), (0, 0, 1)])
    w.resize(200, 70)
    w.repaint()
    dark, pale = column_colour((1, 0, 0)), column_colour((0, 0, 1))
    assert dark.lightness() < pale.lightness()
    w.set_envelope([0.2], beats_per_point=0.07)   # bands optional
    w.repaint()


# ---- M10 ----

def test_inspector_panel_lines_and_edit(qapp):
    from hybrid.inspector import InspectorState
    from hybrid.ui.inspector import InspectorPanel
    st = InspectorState()
    st.set("kill_x", 1)
    st.call("kick", "synth", "sine", {"note": 37, "amp": 1.8})
    st.fxcode("kick", "hpf", {"cutoff": 105})
    st.tick("kick", "bar", 12)
    p = InspectorPanel()
    got = []
    p.set_edited.connect(lambda k, v: got.append((k, v)))
    p.update_from(st)
    lines = p.visible_lines()
    assert lines[0].startswith("SONG") and any("kill_x" in l for l in lines)
    assert any("synth :sine" in l and "note 37" in l and "amp 1.8" in l for l in lines)
    assert any("fx :hpf" in l and "cutoff 105" in l for l in lines)
    assert any("tick :bar 12" in l for l in lines)
    p.edits["kill_x"].setText("0")

    p.edits["kill_x"].setModified(True)      # as typing does
    p.edits["kill_x"].editingFinished.emit()
    assert got == [("kill_x", "0")]
    st.ctl("kick", "synth", "sine", {"note": 25})
    p.update_from(st)
    assert any("note 25" in l for l in p.visible_lines()) and p.flashing()


def test_inspector_lines_wrap(qapp):
    from hybrid.inspector import InspectorState
    from hybrid.ui.inspector import InspectorPanel
    st = InspectorState()
    st.call("kick", "synth", "sine", {"note": 37, "attack": 0.004, "sustain": 0.08, "release": 0.12, "amp": 1.5})
    p = InspectorPanel()
    p.update_from(st)
    assert all(l.wordWrap() for l in p._rows.values())


def test_inspector_rows_follow_strip_order(qapp):   # review I-3
    from hybrid.inspector import InspectorState
    from hybrid.ui.inspector import InspectorPanel
    st = InspectorState()
    st.call("a", "synth", "sine", {})
    st.call("b", "synth", "saw", {})
    p = InspectorPanel()
    p.update_from(st)
    st.clear_strips()
    st.call("b", "synth", "saw", {})
    st.call("b", "sample", "bd", {})
    st.call("a", "synth", "sine", {})
    p.update_from(st)
    assert p.visible_lines() == ["SONG", "b", "synth :saw  ", "sample :bd  ", "a", "synth :sine  "]


def test_inspector_flash_after_row_removed(qapp):   # review M-5
    from PySide6.QtTest import QTest
    from hybrid.inspector import InspectorState
    from hybrid.ui.inspector import FLASH_MS, InspectorPanel
    st = InspectorState()
    st.call("a", "synth", "sine", {"note": 1})
    p = InspectorPanel()
    p.update_from(st)
    st.ctl("a", "synth", "sine", {"note": 2})
    p.update_from(st)
    assert p.flashing()
    st.clear_strips()
    p.update_from(st)
    assert not p.flashing()
    QTest.qWait(FLASH_MS + 50)


def test_inspector_unmodified_set_row_does_not_send(qapp):   # review M-3
    from hybrid.inspector import InspectorState
    from hybrid.ui.inspector import InspectorPanel
    st = InspectorState()
    st.set("notes", [1, 2])
    p = InspectorPanel()
    got = []
    p.set_edited.connect(lambda k, v: got.append((k, v)))
    p.update_from(st)
    p.edits["notes"].editingFinished.emit()      # focus left, nothing typed
    assert got == []
    p.edits["notes"].setModified(True)
    p.edits["notes"].editingFinished.emit()
    assert got == [("notes", "[1 2]")]


def test_timeline_span_and_scroll(qapp):
    from hybrid.ui.timeline import TimelineWidget
    t = TimelineWidget()
    t.set_blocks(["kick", "hat"], {"kick": [], "hat": [(17, 64)]})
    assert t.rows() == [("kick", []), ("hat", [(17, 64)])]
    assert t.span() == 64 and t.first_bar() == 1
    t.set_position(70)
    assert t.span() == 64 and t.first_bar() <= 70 <= t.first_bar() + t.span()   # scrolls, never zooms out
    t.set_position(2000)
    assert t.span() == 64 and t.first_bar() <= 2000 <= t.first_bar() + t.span()
    t.set_position(None)
    assert t.first_bar() == 1
    t.set_blocks([], {})
    assert t.span() == 32
    t.resize(600, 120)
    t.grab()                                   # paints without error


def test_waveform_grid_before_any_mark(qapp, capfd):   # M11: start_bar is None until marked
    from hybrid.ui.waveform import WaveformWidget
    w = WaveformWidget()
    w.set_envelope([0.1] * 300, beats_per_point=0.07)
    w.set_grid(bar_phase=0.0, phrase_start_bar=None, bar=17)       # beat 68 sits on the edge column
    w.resize(300, 70)
    w.grab()
    assert "Error calling Python override" not in capfd.readouterr().err   # Qt swallows paintEvent errors


def test_timeline_rows_fixed_and_blocks_clipped(qapp):            # M13, Review Focus 5
    from hybrid.ui.timeline import LABEL_W, ROW_H, TOP, TimelineWidget
    t = TimelineWidget()
    names = [f"s{i}" for i in range(10)]
    t.set_blocks(names, {n: [(1, 8)] for n in names})
    assert ROW_H == 14 and t.minimumHeight() == TOP + 14 * 10
    t.resize(600, t.minimumHeight()); t.set_position(200)         # view scrolled far right of the blocks
    assert t.first_bar() > 8
    assert all(r.left() >= LABEL_W for r in t.block_rects())      # nothing over the names
    t.grab()


def test_timeline_click_maps_to_bar(qapp):                         # M15: names column ignored, scrolled view
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from hybrid.ui.timeline import TimelineWidget
    t = TimelineWidget(); t.set_blocks(["kick"], {"kick": [(17, 64)]}); t.resize(670, 60)
    got = []; t.bar_clicked.connect(got.append)
    x17 = 70 + (17 - 1 + 0.5) * 600 / 64
    QTest.mouseClick(t, Qt.LeftButton, pos=QPoint(int(x17), 30))
    QTest.mouseClick(t, Qt.LeftButton, pos=QPoint(20, 30))          # on the names: nothing
    assert got == [17]
    t.set_position(200)                                              # scrolled
    assert t.first_bar() > 1 and t.bar_at(70 + 0.5 * 600 / 64) == t.first_bar()


def test_timeline_only_left_click_jumps(qapp):                     # M15 review M2 (re-graded)
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from hybrid.ui.timeline import TimelineWidget
    t = TimelineWidget(); t.set_blocks(["kick"], {"kick": []}); t.resize(670, 60)
    got = []; t.bar_clicked.connect(got.append)
    QTest.mouseClick(t, Qt.RightButton, pos=QPoint(300, 30))
    QTest.mouseClick(t, Qt.MiddleButton, pos=QPoint(300, 30))
    assert got == []

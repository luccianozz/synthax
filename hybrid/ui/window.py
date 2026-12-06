"""Main mixer window: top bar, deck 1 panel, one strip per loop, master strip."""
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QMainWindow, QProgressBar, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from hybrid.midi_map import Action
from hybrid.songs import default_dirs, list_songs
from hybrid.sonic_pi_cmd import SonicPiCommand
from hybrid.ui.inspector import InspectorPanel
from hybrid.ui.timeline import ROW_H as TIMELINE_ROW_H, TOP as TIMELINE_TOP, TimelineWidget

TIMELINE_MIN_H = TIMELINE_TOP + TIMELINE_ROW_H
from hybrid.ui.scenes import ScenesBar
from hybrid.ui.songs import SongsPanel
from hybrid.ui.strip import MasterStripWidget, Meter, StripWidget
from hybrid.ui.waveform import WaveformWidget

TICK_MS = 33
STYLE = """
QWidget { background: #161616; color: #ddd; font-family: Menlo; font-size: 13px; }
QPushButton { border: 1px solid #555; border-radius: 8px; padding: 2px 8px; }
QPushButton:checked { background: #2e7d32; }
QComboBox { border: 1px dashed #666; }
"""


class StripScroll(QScrollArea):
    """Scrolls the strips sideways instead of forcing the window to show them all."""

    def minimumSizeHint(self):
        return QSize(260, 260)


class TopBar(QWidget):
    def __init__(self):
        super().__init__()
        self.bpm = QLabel("— BPM")
        self.position = QLabel("bar — · beat —")
        self.phrase = QLabel("bar — / 16")
        self.song_bar = QLabel("bar —")               # M11: song bar, counted from the mark
        self.phrase_button = QPushButton("Phrase start")
        self.deck2 = QLabel("")
        self.controller = QLabel("")
        self.error = QLabel("")
        self.error.setStyleSheet("color: #e53935")
        self.centre_button = QPushButton("Centre tempo")
        self.inspector_button = QPushButton("Inspector")
        self.inspector_button.setCheckable(True)
        self.tempo_entry = QDoubleSpinBox()
        self.tempo_entry.setRange(60.0, 200.0)
        self.tempo_entry.setDecimals(1)
        self.tempo_entry.setValue(120.0)
        self.tempo_entry.setFixedWidth(80)
        self.tempo_set = QPushButton("Set")
        self.tempo_set.setToolTip("Ramp the Link session tempo to this BPM over 2 s (Rekordbox and Sonic Pi follow)")
        self.loopback = QLabel("")
        self.loopback.setStyleSheet("color: #888")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row1, row2 = QHBoxLayout(), QHBoxLayout()
        for w in (self.bpm, self.centre_button, self.tempo_entry, self.tempo_set):
            row1.addWidget(w)
        row1.addStretch()
        row1.addWidget(self.deck2)
        for w in (self.position, QLabel("·"), self.phrase, self.song_bar, self.phrase_button, self.inspector_button):
            row2.addWidget(w)
        row2.addStretch()
        row2.addWidget(self.loopback)
        self.mix_clip = QLabel("")                   # M12: deck 1 + Sonic Pi summed clips the DDJ-400's input
        row2.addWidget(self.mix_clip)
        row2.addWidget(self.error)
        row2.addWidget(self.controller)
        lay.addLayout(row1)
        lay.addLayout(row2)


class Deck1Panel(QWidget):
    """Read-only view of deck 1 (Rekordbox): who owns the low end in a transition."""

    def __init__(self):
        super().__init__()
        self.bars = {}
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>DECK 1</b>"))
        row = QHBoxLayout()
        self.level = Meter()
        self.clip_label = QLabel("")
        col = QVBoxLayout()
        col.addWidget(self.clip_label)
        col.addWidget(self.level)
        col.addWidget(QLabel("lvl"))
        row.addLayout(col)
        for key in ("volume", "low", "mid", "high"):
            col = QVBoxLayout()
            bar = QProgressBar()
            bar.setOrientation(Qt.Vertical)
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bar.setFixedWidth(14)
            self.bars[key] = bar
            col.addWidget(bar)
            col.addWidget(QLabel("fdr" if key == "volume" else key[:3]))
            row.addLayout(col)
        lay.addLayout(row)

    def set_level(self, v):
        self.level.set_level(v)

    def set_clip(self, on: bool):
        self.clip_label.setText("<b style='color:#e53935'>CLIP</b>" if on else "")

    def set_values(self, values):
        for k, v in values.items():
            self.bars[k].setValue(int(v * 1000))


class MainWindow(QMainWindow):
    def __init__(self, hub):
        super().__init__()
        self.hub = hub
        self.bar = 0
        self.strips: dict[str, StripWidget] = {}
        self.setWindowTitle("Sonic Pi mixer")
        self.setStyleSheet(STYLE)

        self.top = TopBar()
        self.scenes = ScenesBar()
        self.songs = SongsPanel(list_songs(default_dirs()), command=SonicPiCommand())
        self.deck1 = Deck1Panel()
        self.master = MasterStripWidget()
        self.waveform = WaveformWidget()
        self.inspector = InspectorPanel()
        self.inspector.hide()
        self.timeline = TimelineWidget()
        self.timeline_scroll = QScrollArea()          # many strips: the timeline scrolls, the window stays laptop-sized
        self.timeline_scroll.setWidget(self.timeline)
        self.timeline_scroll.setWidgetResizable(True)
        self.timeline_scroll.setFrameShape(QFrame.NoFrame)
        self.timeline_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.timeline_scroll.setMaximumHeight(140)
        self.timeline_scroll.setMinimumHeight(TIMELINE_MIN_H)
        self.strip_row = QHBoxLayout()
        self.strip_row.addStretch()
        strips_box = QWidget()
        strips_box.setLayout(self.strip_row)
        scroll = StripScroll()
        scroll.setWidgetResizable(True)
        scroll.setWidget(strips_box)

        body = QHBoxLayout()
        body.addWidget(self.songs)
        body.addWidget(scroll, 1)
        body.addWidget(self.inspector)
        body.addWidget(self.deck1)
        body.addWidget(self.master)
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.addWidget(self.top)
        lay.addWidget(self.scenes)
        lay.addLayout(body)
        lay.addWidget(self.timeline_scroll)
        lay.addWidget(self.waveform)
        self.setCentralWidget(root)
        screen = QApplication.primaryScreen().availableGeometry() if QApplication.primaryScreen() else None
        if screen:
            self.resize(min(1300, screen.width() - 40), min(760, screen.height() - 80))
        else:
            self.resize(1100, 560)

        hub.state_changed.connect(self.refresh)
        hub.strip_hit.connect(self._hit)
        hub.levels.connect(self._levels)
        hub.clip.connect(self.master.set_clip)               # the master's clip is Sonic Pi's estimate
        hub.audio_frame.connect(self._audio)
        hub.clock.connect(self._clock)
        hub.deck1.connect(self.deck1.set_values)
        hub.controller.connect(self._controller)
        hub.sonic_pi_error.connect(self.top.error.setText)
        hub.pending_changed.connect(self._pending)
        self.top.centre_button.clicked.connect(self._centre_tempo)
        self.top.inspector_button.toggled.connect(self.inspector.setVisible)
        hub.inspector_changed.connect(lambda: self.inspector.update_from(hub.inspector))
        self.inspector.set_edited.connect(hub.set_value)
        self.top.tempo_set.clicked.connect(lambda: hub.ramp_tempo(self.top.tempo_entry.value()))
        self.top.phrase_button.clicked.connect(self._mark_phrase)
        self.timeline.bar_clicked.connect(self._jump)
        hub.scenes_changed.connect(lambda: self.scenes.set_scenes(hub.state.scenes))
        self.scenes.recall.connect(hub.recall_scene)
        self.scenes.save.connect(lambda i: hub.save_scene(i))
        self.scenes.rename.connect(hub.rename_scene)
        self.scenes.quantize_changed.connect(lambda q: setattr(hub, "scene_quantize", q))

        m = self.master
        m.volume_edited.connect(lambda v: hub.screen_edit(lambda s: setattr(s.master, "volume", v),
                                                          soft_keys=["master_volume"]))
        m.eq_edited.connect(lambda band, db: hub.screen_edit(lambda s: setattr(s.master, f"{band}_db", db),
                                                             soft_keys=[f"master_eq_{band}"]))
        m.cue_toggled.connect(lambda: hub.handle_action(Action("cue", None, 1.0)))
        m.cue_level_edited.connect(lambda v: hub.screen_edit(lambda s: setattr(s.master, "cue_level", v),
                                                             master_fields=["cue_level"]))
        m.fx_edited.connect(self._fx_edit)

        self.timer = QTimer(self)
        self.timer.timeout.connect(hub.tick)
        self.timer.start(TICK_MS)
        self.refresh()

    def strip_names(self) -> list[str]:
        return list(self.strips)

    def refresh(self):
        st = self.hub.state
        if list(self.strips) != st.order:
            for w in self.strips.values():
                w.setParent(None)
            self.strips = {n: self.strips.get(n) or self._new_strip(n) for n in st.order}
            for i, w in enumerate(self.strips.values()):
                self.strip_row.insertWidget(i, w)
        for n, w in self.strips.items():
            w.update_from(st.strips[n])
        self.master.update_from(st.master)
        self.scenes.set_scenes(st.scenes)
        self.songs.set_current(self.hub.song)
        if self.timeline.rows() != [(n, self.hub.blocks.get(n, [])) for n in st.order]:
            self.timeline.set_blocks(st.order, self.hub.blocks)
        m = st.master
        self.top.deck2.setText(f"Deck 2: {'CUE ● ' if m.cue else ''}fader {m.volume:.0%} · xf {m.xf:.0%}")

    def _new_strip(self, name):
        w = StripWidget(name)
        edit = self.hub.screen_edit
        w.toggled.connect(lambda n: edit(lambda s: setattr(s.strips[n], "on", not s.strips[n].on)))
        w.volume_edited.connect(lambda n, v: edit(lambda s: setattr(s.strips[n], "volume", v)))
        w.eq_edited.connect(lambda n, pts: edit(lambda s: setattr(s.strips[n], "eq", pts)))
        w.fx_edited.connect(lambda n, fx: edit(lambda s: setattr(s.strips[n], "fx", fx)))
        return w

    def _hit(self, name, beat_in_bar):
        if name in self.strips:
            self.strips[name].show_hit(beat_in_bar)

    def _fx_edit(self, field, value):
        if field == "fx_beat":
            self.hub.handle_action(Action("fx_beat", value, 1.0))
        else:
            self.hub.screen_edit(lambda s: setattr(s.master, field, value), fx=True)

    def _pending(self, pending):
        for n, w in self.strips.items():
            w.set_pending(pending.get(n))
        self.scenes.set_pending("scene" in pending)

    def _centre_tempo(self):
        self.hub.centre_tempo()
        self._show_tempo()

    def _levels(self, levels):
        for n, w in self.strips.items():
            w.set_level(levels.get(n, 0))
        self.master.set_level(levels.get("master", 0))
        self.deck1.set_level(levels.get("deck1", 0))
        self.deck1.set_clip(levels.get("deck1_clip", False))
        self.top.mix_clip.setText("<b style='color:#e53935'>MIX CLIP</b>" if levels.get("mix_clip") else "")
        self._sonic_playing = levels.get("sonic_playing", False)

    def _audio(self, frame):
        if frame is None:
            note = "no loopback (meters estimated)"
        else:
            parts = []
            if frame.silent:
                parts.append("deck 1 silent: check PC MASTER OUT and the Mac's output device")
            if frame.sonic and frame.sonic.silent and getattr(self, "_sonic_playing", False):   # idle Sonic Pi is no fault
                parts.append("Sonic Pi silent: check Sonic Pi Out and $__mix_loop_out")
            note = " · ".join(parts)
        self.top.loopback.setText(note)
        if frame:
            snap = getattr(self, "_snap", None)
            bpm = snap.bpm if snap else 120.0
            self.waveform.set_envelope(frame.envelope, beats_per_point=bpm / 60 / 30, bands=frame.bands)
            live = frame.sonic and not frame.sonic.silent
            self.master.eq.set_spectrum(frame.sonic.spectrum if live else frame.spectrum)   # the master EQ is Sonic Pi's
        else:
            self.waveform.set_envelope([], beats_per_point=0.07)
            self.master.eq.set_spectrum(None)

    def _clock(self, snap):
        self.bar = snap.bar
        self._snap = snap
        self._show_tempo()
        self.waveform.set_grid(bar_phase=snap.beat % 4, phrase_start_bar=self.hub.phrase.start_bar, bar=snap.bar)
        self.top.position.setText(f"bar {snap.bar} · beat {snap.beat_in_bar}")
        self._show_phrase()

    def _show_tempo(self):
        snap = getattr(self, "_snap", None)
        if snap:
            self.top.bpm.setText(f"{snap.bpm:.1f} BPM (centre {self.hub.tempo_centre:.1f}) · LINK {snap.peers} peer{'s' * (snap.peers != 1)}")

    def _jump(self, bar):
        if self.hub.jump_to(bar):
            self._show_phrase()

    def _mark_phrase(self):
        if not self.hub.mark_start():                  # no Link peers: the hub cannot place the bar, mark ours
            self.hub.phrase.mark_start(self.bar)
        self._show_phrase()

    def _show_phrase(self):
        n, left = self.hub.phrase.position(self.bar)
        self.top.phrase.setText(f"bar {n} / {self.hub.phrase.length} · {left} to next")
        sb = self.hub.phrase.song_bar(self.bar)
        self.top.song_bar.setText(f"bar {sb}" if sb is not None else "bar —")
        self.timeline.set_position(sb)

    def _controller(self, connected):
        self.top.controller.setText("" if connected else
                                    "<b style='color:#e53935'>DDJ-400 disconnected</b>")

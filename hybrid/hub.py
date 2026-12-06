"""The hub: one mixer state, fed by the DDJ-400, the window and Sonic Pi."""
import json
import threading
import time
from pathlib import Path

import mido
from PySide6.QtCore import QObject, QTimer, Signal
from pythonosc import dispatcher, osc_server

from hybrid.inspector import InspectorState, encode_set_value, parse_set_value
from hybrid.leds import LedWriter
from hybrid.midi_map import Action, MidiDecoder
from hybrid.mixfile import DebouncedSaver, load_mix, mix_path, save_mix
from hybrid.osc_proto import HUB_PORT, KEEP, fx_master_msg, fx_msg, master_msg, parse_blocks, strip_msg
from hybrid.sonic_pi_log import SonicPiLog
from hybrid.phrase import PhraseCounter
from hybrid.quantize import HIT_OFFSET_BEATS, Scheduler, next_bar, next_beat
from hybrid.scenes import apply as apply_scene, snapshot
from hybrid.state import FX_BEATS, SoftTakeover, db_to_knob, knob_to_db
from math import pi, sin

CONTROLLER = "DDJ-400"
RETRY_SECONDS = 2
AUDIO_RETRY_SECONDS = 5
HIT_RECENT_SECONDS = 3.0
JUMP_LEAD_SECONDS = 0.7      # Sonic Pi's schedule-ahead (0.5 s) + OSC and its control loop
CLIP_HOLD_SECONDS = 1.0
METER_DECAY = 0.85
BANDS = ("low", "mid", "high")
MASTER_FIELDS = ("volume", "low", "mid", "high", "cue", "cue_level", "xf")   # /mix/master order
TEMPO_RANGE = 0.08          # deck 2 tempo slider: ±8 % around the centre, like a CDJ


class Hub(QObject):
    state_changed = Signal()
    strip_hit = Signal(str, float)      # name, fractional 1-based beat in bar
    clock = Signal(object)              # LinkSnapshot
    levels = Signal(dict)               # name -> estimated level, plus "master"
    clip = Signal(bool, bool)          # master clip: on, estimated (no live Sonic Pi loopback pair)
    deck1 = Signal(dict)                # volume, low, mid, high (0..1)
    controller = Signal(bool)
    sonic_pi_error = Signal(str)        # last Sonic Pi runtime error; "" when cleared
    pending_changed = Signal(dict)      # strip name -> Link beat a quantized change lands on
    scenes_changed = Signal()
    audio_frame = Signal(object)        # AudioFrame from the loopback, or None when there is none
    inspector_changed = Signal()        # at most once per tick

    _midi_in = Signal(object)           # marshal MIDI and OSC threads onto the Qt thread
    _osc_in = Signal(str, list)

    def __init__(self, state, send, mixes_root=Path("mixes"), link=None, osc_port=HUB_PORT, flush=None, audio=None):
        super().__init__()
        self.state = state
        self.send = send
        self.flush = flush       # sender flush (rate-limited OSC), called every tick
        self.mixes_root = Path(mixes_root)
        self.link = link
        self.audio = audio              # AudioMonitor over BlackHole, optional
        self._last_audio_try = 0.0
        self.scheduler = Scheduler(link)
        self.phrase = PhraseCounter()
        self.blocks: dict[str, list[tuple[int, int | None]]] = {}   # M11: per strip, from the code each Run
        self.inspector = InspectorState()
        self._inspector_dirty = False
        self.scene_quantize = "bar"     # or "phrase"
        self.scheduler.on_change = self.pending_changed.emit
        self.osc_port = osc_port
        self.song = None
        self.saver = DebouncedSaver(self._save)
        self.decoder = MidiDecoder()
        self.takeover = {k: SoftTakeover() for k in ("master_volume", "tempo", *(f"master_eq_{b}" for b in BANDS))}
        self.takeover["tempo"].screen_set(0.5)   # slider must pass its centre before it takes over
        self.tempo_centre = 120.0
        self._tempo_centred = False     # set once Link has a session to centre on
        self._last_set_bpm = None       # what the slider last set; a different Link tempo means an outside change
        self._ramp_timer_factory = lambda ms, fn: QTimer.singleShot(ms, fn)
        self._ramp_serial = 0
        self._ramping = False
        self._deck1_clip_until = 0.0
        self._mix_clip_until = 0.0
        self._master_clip_until = 0.0
        self._last_hit_t = 0.0          # M12: Sonic Pi counts as playing for HIT_RECENT_SECONDS after a hit
        self.fx_known = False           # beat FX values seen from hardware/screen; before that, never sent
        # Master fields the hub has a real value for (hardware or screen). Others go
        # out as KEEP, so a hub restarted mid-set can't reset what Sonic Pi is playing.
        self.known = set()
        self.last_clip = False
        self.controller_connected = None   # unknown: the first check always reports
        self.deck1_values = {"volume": 0.0, "low": 0.5, "mid": 0.5, "high": 0.5}
        self._levels = {}
        self._port = None
        self._out_port = None
        self.leds = None
        self._last_led = 0.0
        self._server = None
        self._last_check = 0.0
        self.spider_log = SonicPiLog(from_start=False)
        self._last_log_poll = 0.0
        self._midi_in.connect(self._on_midi)
        self._osc_in.connect(self.handle_osc)

    # ---- inputs ----------------------------------------------------------

    def handle_action(self, a: Action):
        m = self.state.master
        if a.kind == "master_volume":
            v = self.takeover["master_volume"].feed(a.value)
            if v is None:
                return
            m.volume = v
            self._master_changed("volume")
        elif a.kind == "master_eq":
            v = self.takeover[f"master_eq_{a.target}"].feed(a.value)
            if v is None:
                return
            setattr(m, f"{a.target}_db", knob_to_db(v))
            self._master_changed(a.target)
        elif a.kind == "cue":
            m.cue = not m.cue
            self._master_changed("cue")
        elif a.kind == "phrase_mark":
            self.mark_start()
        elif a.kind == "tempo":
            if self._ramping:
                return                   # the ramp owns the tempo; the slider is re-armed when it ends
            if self.link and self._last_set_bpm is not None and abs(self.link.read().bpm - self._last_set_bpm) > 0.05:
                self.centre_tempo()      # someone else moved the tempo: don't jump back, re-arm the slider
            v = self.takeover["tempo"].feed(a.value)
            if v is not None and self.link:
                bpm = self.tempo_centre * (1 + (v - 0.5) * 2 * TEMPO_RANGE)
                self.link.set_tempo(bpm)
                self._last_set_bpm = bpm
        elif a.kind == "crossfader":
            m.xf = sin(a.value * pi / 2)
            self._master_changed("xf")
        elif a.kind == "fx_on":
            m.fx_on = not m.fx_on
            self._fx_changed()
        elif a.kind == "fx_level":
            m.fx_mix = a.value
            self._fx_changed()
        elif a.kind == "scene":
            self.recall_scene(a.target)
        elif a.kind == "scene_save":
            self.save_scene(a.target)
        elif a.kind == "fx_beat":
            i = FX_BEATS.index(m.fx_beats) if m.fx_beats in FX_BEATS else 2
            m.fx_beats = FX_BEATS[max(0, min(len(FX_BEATS) - 1, i + a.target))]
            self._fx_changed()
        elif a.kind in ("pad", "pad_shift"):
            s = self.state.strip_at(a.target)
            if s:
                beat = self.link.read().beat if self.link else 0.0
                at = next_bar(beat) if a.kind == "pad_shift" else next_beat(beat)
                self.scheduler.schedule(s.name, at, lambda s=s: self._toggle(s))
        elif a.kind in ("deck1_volume", "deck1_eq"):
            self.deck1_values[a.target or "volume"] = a.value
            self.deck1.emit(dict(self.deck1_values))

    def handle_osc(self, addr: str, args: list):
        if addr == "/hub/song":
            self._switch_song(str(args[0]))
            self.sonic_pi_error.emit("")
            self.inspector.clear_strips()
            self._inspector_dirty = True
            self.blocks = {}
            self._send_start()                          # re-Run keeps the arrangement (unmarked: Sonic Pi's /hub/bar_is follows)
        elif addr == "/hub/bar_is":
            snap = self._peers_snap()
            if snap and not self.phrase.marked:         # marked: the hub is the authority, this answer is stale
                self.phrase.adopt(float(args[0]), snap.beat / 4)
        elif addr == "/hub/master_is":
            # Sonic Pi's current master after a hub restart: shown, but not "known" for sending
            m = self.state.master
            vals = [float(v) for v in args[:7]]
            m.volume, m.low_db, m.mid_db, m.high_db = vals[0:4]
            m.cue, m.cue_level = vals[4] == 1, vals[5]
            if len(vals) > 6:
                m.xf = vals[6]
            if len(args) > 10:
                m.fx_type, m.fx_on = str(args[7]), float(args[8]) == 1
                m.fx_mix, m.fx_beats = float(args[9]), float(args[10])
            self._changed(save=False)
        elif addr == "/hub/register":
            name, order = str(args[0]), int(args[1])
            self.blocks[name] = parse_blocks(args[2]) if len(args) > 2 else []
            names = [n for n in self.state.order if n != name]
            names.insert(min(order, len(names)), name)
            self.state.register(names)
            s = self.state.strips[name]
            self.send(*strip_msg(s))
            self.send(*fx_msg(s))
            if self.fx_known:
                self.send(*fx_master_msg(self.state.master))
            if self.known:
                self.send(*self._master_msg())
            self._changed(save=False)
        elif addr in ("/hub/call", "/hub/ctl", "/hub/fxcode"):
            if len(args) < (3 if addr == "/hub/fxcode" else 4):
                return
            try:
                opts = json.loads(str(args[-1]))
            except (ValueError, TypeError):
                return
            if not isinstance(opts, dict):
                return
            if addr == "/hub/fxcode":
                self.inspector.fxcode(str(args[0]), str(args[1]), opts)
            else:
                (self.inspector.call if addr == "/hub/call" else self.inspector.ctl)(str(args[0]), str(args[1]), str(args[2]), opts)
            self._inspector_dirty = True
        elif addr == "/hub/tick" and len(args) >= 3:
            self.inspector.tick(str(args[0]), str(args[1]), args[2])
            self._inspector_dirty = True
        elif addr == "/hub/set":
            try:
                self.inspector.set(str(args[0]), json.loads(str(args[1])))
            except (ValueError, TypeError):
                return
            self._inspector_dirty = True
        elif addr == "/hub/hit":
            name, amp = str(args[0]), float(args[1])
            s = self.state.strips.get(name)
            if not s:
                return
            gain = 10 ** (max(self.state.master.low_db, self.state.master.mid_db, self.state.master.high_db, 0) / 20)
            level = amp * (s.volume if s.on else 0) * gain
            if level * self.state.master.volume * self.state.master.xf > 0:
                self._last_hit_t = time.monotonic()    # sound should reach the speakers (and the loopback)
            self._levels[name] = max(self._levels.get(name, 0), level)
            if self.link:
                beat = self.link.read().beat + HIT_OFFSET_BEATS
                self.strip_hit.emit(name, beat % 4 + 1)

    def screen_edit(self, fn, soft_keys=(), master_fields=(), fx=False):
        """Apply an edit made in the window and send only what it changed.

        soft_keys: master controls that then wait for hardware pickup.
        master_fields: other master fields the edit set (e.g. "cue_level").
        """
        before = {n: (strip_msg(s), fx_msg(s)) for n, s in self.state.strips.items()}
        fn(self.state)
        m = self.state.master
        fields = set(master_fields)
        for k in soft_keys:
            if k == "master_volume":
                self.takeover[k].screen_set(m.volume)
                fields.add("volume")
            else:
                band = k.removeprefix("master_eq_")
                self.takeover[k].screen_set(db_to_knob(getattr(m, band + "_db")))
                fields.add(band)
        for n, s in self.state.strips.items():
            old_strip, old_fx = before.get(n, (None, None))
            if strip_msg(s) != old_strip:
                self.send(*strip_msg(s))
            if fx_msg(s) != old_fx:
                self.send(*fx_msg(s))
        if fields:
            self.known |= fields
            self.send(*self._master_msg())
        if fx:
            self.fx_known = True
            self.send(*fx_master_msg(m))
        self._changed()

    # ---- periodic --------------------------------------------------------

    def tick(self):
        if self.flush:
            self.flush()
        if self._inspector_dirty:
            self._inspector_dirty = False
            self.inspector_changed.emit()
        if self.link:
            snap = self.link.read()
            if not self._tempo_centred and snap.peers > 0:
                self.centre_tempo()      # the hub often starts before Link has joined the session
                self.send("/mix/hello", [])   # ask again: the start-up answer (/hub/bar_is) could not be placed
            self.clock.emit(snap)
        estimate = sum(self._levels.values()) * self.state.master.volume
        frame = self._read_audio()
        sonic = frame.sonic if frame else None
        # Sonic Pi's own pair in the loopback (M12); silence only means a fault while it should be playing
        real = bool(sonic and not (sonic.silent and self.sonic_playing()))
        out = dict(self._levels, master=max(sonic.rms) if real else estimate, master_real=real,
                   sonic_playing=self.sonic_playing())
        if real and sonic.clip:
            self._master_clip_until = time.monotonic() + CLIP_HOLD_SECONDS
        self.last_clip = time.monotonic() < self._master_clip_until if real else estimate > 1.0
        if frame and not frame.silent:
            out["deck1"] = max(frame.rms)
            if frame.clip:
                self._deck1_clip_until = time.monotonic() + CLIP_HOLD_SECONDS
        if frame and frame.mix_clip:
            self._mix_clip_until = time.monotonic() + CLIP_HOLD_SECONDS
        out["deck1_clip"] = time.monotonic() < self._deck1_clip_until
        out["mix_clip"] = time.monotonic() < self._mix_clip_until
        self.levels.emit(out)               # first: the window's frame handler reads this tick's sonic_playing
        self.audio_frame.emit(frame)
        self.clip.emit(self.last_clip, not real)
        self._levels = {k: v * METER_DECAY for k, v in self._levels.items()}
        if time.monotonic() - self._last_check >= RETRY_SECONDS:
            self.check_controller()
        if self.leds and time.monotonic() - self._last_led >= RETRY_SECONDS:
            self._last_led = time.monotonic()
            self.leds.refresh(self.state, self.state.master.cue, force=True)
        if time.monotonic() - self._last_log_poll >= 1.0:
            self._last_log_poll = time.monotonic()
            err = self.spider_log.poll()
            if err:
                self.sonic_pi_error.emit(err)

    @property
    def loopback(self) -> bool:
        return bool(self.audio and self.audio.alive)

    def sonic_playing(self) -> bool:
        """A strip hit arrived recently: silence on Sonic Pi's pair now means a routing fault."""
        return time.monotonic() - self._last_hit_t < HIT_RECENT_SECONDS

    def _read_audio(self):
        """The loopback's latest frame, or None; a dead monitor is reopened every 5 s."""
        if not self.audio:
            return None
        if not self.audio.alive:
            if time.monotonic() - self._last_audio_try >= AUDIO_RETRY_SECONDS:
                self._last_audio_try = time.monotonic()
                self.audio.open()
            if not self.audio.alive:
                return None
        try:
            return self.audio.read()
        except Exception:
            return None

    def check_controller(self):
        self._last_check = time.monotonic()
        present = next((n for n in mido.get_input_names() if CONTROLLER in n), None)
        if self._port and not present:
            self._close_port()
        elif not self._port and present:
            try:
                self._port = mido.open_input(present, callback=self._midi_in.emit)
                self.decoder.reset()
                self._out_port = mido.open_output(present)
                self.leds = LedWriter(self._out_port.send)
            except (OSError, IOError):
                self._close_port()
        connected = self._port is not None
        if connected != self.controller_connected:
            self.controller_connected = connected
            self.controller.emit(connected)

    # ---- lifecycle -------------------------------------------------------

    def start(self):
        self.centre_tempo()
        self.check_controller()
        d = dispatcher.Dispatcher()
        d.set_default_handler(self._on_osc)
        # One thread, in arrival order: /hub/song must be handled before the registers after it.
        self._server = osc_server.BlockingOSCUDPServer(("127.0.0.1", self.osc_port), d)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.send("/mix/hello", [])      # a running Sonic Pi re-registers its strips

    def stop(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        self._close_port()
        self._ramp_serial += 1           # a Set in flight must not keep moving the tempo after we're gone
        if self.audio:
            self.audio.close()
        self.saver.flush()

    # ---- internals -------------------------------------------------------

    def _on_osc(self, addr, *args):
        # Must return None: python-osc 1.10 sends a return value back as a reply.
        self._osc_in.emit(addr, list(args))

    def _toggle(self, s):
        s.on = not s.on
        self.send(*strip_msg(s))
        self._changed()

    def _on_midi(self, msg):
        a = self.decoder.feed(msg)
        if a:
            self.handle_action(a)

    def _close_port(self):
        for attr in ("_port", "_out_port"):
            port = getattr(self, attr)
            if port:
                try:
                    port.close()
                except Exception:
                    pass
                setattr(self, attr, None)
        self.leds = None

    def _master_msg(self):
        addr, args = master_msg(self.state.master)
        return addr, [v if f in self.known else KEEP for f, v in zip(MASTER_FIELDS, args)]

    # ---- scenes ----------------------------------------------------------

    def set_value(self, key: str, text: str):
        """A set row edited in the window: live in Sonic Pi, never saved."""
        value = parse_set_value(text)
        self.inspector.set(key, value)
        self.send("/mix/set", [key, encode_set_value(value)])
        self._inspector_dirty = True

    def recall_scene(self, i: int):
        """Apply scene i on the next bar (or phrase). A later intention than a pending pad."""
        if i not in self.state.scenes:
            return
        beat = self.link.read().beat if self.link else 0.0
        if self.scene_quantize == "phrase":
            bar = int(beat // 4)
            n, left = self.phrase.position(bar)
            at = float((bar + left + 1) * 4)
        else:
            at = next_bar(beat)
        self.scheduler.schedule("scene", at, lambda i=i: self._apply_scene(i))

    def save_scene(self, i: int, name=None):
        if name is None:
            name = self.state.scenes.get(i, {}).get("name") or f"scene {i + 1}"
        self.state.scenes[i] = snapshot(self.state, name)
        self._changed()
        self.scenes_changed.emit()

    def rename_scene(self, i: int, name: str):
        if i in self.state.scenes:
            self.state.scenes[i]["name"] = name
            self._changed()
            self.scenes_changed.emit()

    def _apply_scene(self, i):
        scene = self.state.scenes.get(i)
        if not scene:
            return
        for name in self.state.strips:
            self.scheduler.cancel(name)      # the scene is the later intention: pending pad toggles go
        for name in apply_scene(self.state, scene):
            s = self.state.strips[name]
            self.send(*strip_msg(s))
            self.send(*fx_msg(s))
        self._fx_changed()

    def ramp_tempo(self, target: float, seconds: float = 2.0):
        """Move the Link session tempo to `target` in small steps (a step change
        makes Sonic Pi's loops fall behind and die), then re-centre the slider."""
        if not self.link:
            return
        self._ramp_serial += 1
        serial = self._ramp_serial
        start = self.link.read().bpm
        steps = max(1, int(seconds / 0.05))
        state = {"i": 0}
        self._ramping = True

        def step():
            if serial != self._ramp_serial:
                return
            state["i"] += 1
            bpm = start + (target - start) * min(1.0, state["i"] / steps)
            self.link.set_tempo(bpm)
            self._last_set_bpm = bpm
            if state["i"] < steps:
                self._ramp_timer_factory(50, step)
            else:
                self._ramping = False
                self.centre_tempo()      # re-arms the slider at its centre
        step()

    def centre_tempo(self):
        """Make the slider's centre the current Link tempo. The slider is re-armed:
        it must pass its centre again before it moves the tempo, so re-centring
        can never jump the tempo (a jump kills Sonic Pi's loops)."""
        if self.link:
            snap = self.link.read()
            self.tempo_centre = snap.bpm
            self._tempo_centred = snap.peers > 0
            self._last_set_bpm = None
            self.takeover["tempo"].screen_set(0.5)

    def _fx_changed(self):
        self.fx_known = True
        self.send(*fx_master_msg(self.state.master))
        self._changed()

    def _master_changed(self, field):
        self.known.add(field)
        self.send(*self._master_msg())
        self._changed()

    # ---- M11: the song start mark ----

    def _peers_snap(self):
        if not self.link:
            return None
        snap = self.link.read()
        return snap if snap.peers > 0 else None     # without peers the hub cannot place a bar

    def mark_start(self) -> bool:
        """Song bar 1 = the nearest Link bar boundary; tell Sonic Pi. False without Link peers."""
        snap = self._peers_snap()
        if not snap:
            return False
        self.phrase.mark_nearest(snap.beat)
        self._send_start()
        return True

    def jump_to(self, song_bar: int) -> bool:
        """Play from this song bar at the next bar line. False without Link peers."""
        snap = self._peers_snap()
        if not snap:
            return False
        self.phrase.jump(snap.beat, song_bar, lead_beats=JUMP_LEAD_SECONDS * snap.bpm / 60)
        self._send_start()
        return True

    def _send_start(self):
        snap = self._peers_snap()
        if snap and self.phrase.marked:          # an adopted bar stays Sonic Pi's: it may restart it on Stop + Run
            self.send("/mix/start", [snap.beat / 4 - self.phrase.start_bar + 1])   # song position in bars, fractional

    def _switch_song(self, song):
        """Each Run sends /hub/song first: a new registration order starts, settings stay."""
        if song != self.song:
            self.saver.flush()
            loaded = load_mix(mix_path(song, self.mixes_root))
            self.state.strips = loaded.strips
            self.state.scenes = loaded.scenes
            self.scenes_changed.emit()
            self.song = song
        self.state.order = []
        self._changed(save=False)

    def _save(self):
        if self.song:
            save_mix(mix_path(self.song, self.mixes_root), self.state)

    def _changed(self, save=True):
        if save and self.song:
            self.saver.poke()
        if self.leds:
            self.leds.refresh(self.state, self.state.master.cue)
        self.state_changed.emit()

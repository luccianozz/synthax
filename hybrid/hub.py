"""The hub: one mixer state, fed by the DDJ-400, the window and Sonic Pi."""
import threading
import time
from pathlib import Path

import mido
from PySide6.QtCore import QObject, Signal
from pythonosc import dispatcher, osc_server

from hybrid.midi_map import Action, MidiDecoder
from hybrid.mixfile import DebouncedSaver, load_mix, mix_path, save_mix
from hybrid.osc_proto import HUB_PORT, fx_msg, master_msg, strip_msg
from hybrid.state import SoftTakeover, db_to_knob, knob_to_db

CONTROLLER = "DDJ-400"
RETRY_SECONDS = 2
METER_DECAY = 0.85
BANDS = ("low", "mid", "high")
HIT_OFFSET_BEATS = 0.13   # measured: Sonic Pi hits arrive this early vs the Link grid (spike 4)


class Hub(QObject):
    state_changed = Signal()
    strip_hit = Signal(str, float)      # name, fractional 1-based beat in bar
    clock = Signal(object)              # LinkSnapshot
    levels = Signal(dict)               # name -> estimated level, plus "master"
    clip = Signal(bool)
    deck1 = Signal(dict)                # volume, low, mid, high (0..1)
    controller = Signal(bool)

    _midi_in = Signal(object)           # marshal MIDI and OSC threads onto the Qt thread
    _osc_in = Signal(str, list)

    def __init__(self, state, send, mixes_root=Path("mixes"), link=None, osc_port=HUB_PORT, flush=None):
        super().__init__()
        self.state = state
        self.send = send
        self.flush = flush       # sender flush (rate-limited OSC), called every tick
        self.mixes_root = Path(mixes_root)
        self.link = link
        self.osc_port = osc_port
        self.song = None
        self.saver = DebouncedSaver(self._save)
        self.decoder = MidiDecoder()
        self.takeover = {k: SoftTakeover() for k in ("master_volume", *(f"master_eq_{b}" for b in BANDS))}
        self.master_known = False       # never send master before it has a real value
        self.volume_known = False       # ... nor a volume (-1 tells Sonic Pi to keep its own)
        self.last_clip = False
        self.controller_connected = False
        self.deck1_values = {"volume": 0.0, "low": 0.5, "mid": 0.5, "high": 0.5}
        self._levels = {}
        self._port = None
        self._server = None
        self._last_check = 0.0
        self._midi_in.connect(self._on_midi)
        self._osc_in.connect(self.handle_osc)

    # ---- inputs ----------------------------------------------------------

    def handle_action(self, a: Action):
        m = self.state.master
        if a.kind == "master_volume":
            v = self.takeover["master_volume"].feed(a.value)
            if v is None:
                return
            m.volume, self.volume_known = v, True
            self._master_changed()
        elif a.kind == "master_eq":
            v = self.takeover[f"master_eq_{a.target}"].feed(a.value)
            if v is None:
                return
            setattr(m, f"{a.target}_db", knob_to_db(v))
            self._master_changed()
        elif a.kind == "cue":
            m.cue = not m.cue
            self._master_changed()
        elif a.kind == "pad":
            s = self.state.strip_at(a.target)
            if s:
                s.on = not s.on
                self.send(*strip_msg(s))
                self._changed()
        elif a.kind in ("deck1_volume", "deck1_eq"):
            self.deck1_values[a.target or "volume"] = a.value
            self.deck1.emit(dict(self.deck1_values))

    def handle_osc(self, addr: str, args: list):
        if addr == "/hub/song":
            self._switch_song(str(args[0]))
        elif addr == "/hub/register":
            name, order = str(args[0]), int(args[1])
            names = [n for n in self.state.order if n != name]
            names.insert(min(order, len(names)), name)
            self.state.register(names)
            s = self.state.strips[name]
            self.send(*strip_msg(s))
            self.send(*fx_msg(s))
            if self.master_known:
                self.send(*self._master_msg())
            self._changed(save=False)
        elif addr == "/hub/hit":
            name, amp = str(args[0]), float(args[1])
            s = self.state.strips.get(name)
            if not s:
                return
            gain = 10 ** (max(self.state.master.low_db, self.state.master.mid_db, self.state.master.high_db, 0) / 20)
            level = amp * (s.volume if s.on else 0) * gain
            self._levels[name] = max(self._levels.get(name, 0), level)
            if self.link:
                beat = self.link.read().beat + HIT_OFFSET_BEATS
                self.strip_hit.emit(name, beat % 4 + 1)

    def screen_edit(self, fn, soft_keys=(), touches_master=False):
        """Apply an edit made in the window; master keys then wait for hardware pickup."""
        fn(self.state)
        m = self.state.master
        for k in soft_keys:
            if k == "master_volume":
                self.takeover[k].screen_set(m.volume)
                self.volume_known = True
            else:
                self.takeover[k].screen_set(db_to_knob(getattr(m, k.removeprefix("master_eq_") + "_db")))
        if soft_keys or touches_master:
            self.master_known = True
        for s in self.state.strips.values():
            self.send(*strip_msg(s))
            self.send(*fx_msg(s))
        if self.master_known:
            self.send(*self._master_msg())
        self._changed()

    # ---- periodic --------------------------------------------------------

    def tick(self):
        if self.flush:
            self.flush()
        if self.link:
            self.clock.emit(self.link.read())
        master = sum(self._levels.values()) * self.state.master.volume
        out = dict(self._levels, master=master)
        self.last_clip = master > 1.0
        self.levels.emit(out)
        self.clip.emit(self.last_clip)
        self._levels = {k: v * METER_DECAY for k, v in self._levels.items()}
        if time.monotonic() - self._last_check >= RETRY_SECONDS:
            self.check_controller()

    def check_controller(self):
        self._last_check = time.monotonic()
        present = next((n for n in mido.get_input_names() if CONTROLLER in n), None)
        if self._port and not present:
            self._close_port()
        elif not self._port and present:
            try:
                self._port = mido.open_input(present, callback=self._midi_in.emit)
            except (OSError, IOError):
                self._port = None
        connected = self._port is not None
        if connected != self.controller_connected:
            self.controller_connected = connected
            self.controller.emit(connected)

    # ---- lifecycle -------------------------------------------------------

    def start(self):
        self.check_controller()
        d = dispatcher.Dispatcher()
        d.set_default_handler(self._on_osc)
        self._server = osc_server.ThreadingOSCUDPServer(("127.0.0.1", self.osc_port), d)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        self._close_port()
        self.saver.flush()

    # ---- internals -------------------------------------------------------

    def _on_osc(self, addr, *args):
        # Must return None: python-osc 1.10 sends a return value back as a reply.
        self._osc_in.emit(addr, list(args))

    def _on_midi(self, msg):
        a = self.decoder.feed(msg)
        if a:
            self.handle_action(a)

    def _close_port(self):
        if self._port:
            try:
                self._port.close()
            except Exception:
                pass
            self._port = None

    def _master_msg(self):
        addr, args = master_msg(self.state.master)
        if not self.volume_known:
            args[0] = -1
        return addr, args

    def _master_changed(self):
        self.master_known = True
        self.send(*self._master_msg())
        self._changed()

    def _switch_song(self, song):
        """Each Run sends /hub/song first: a new registration order starts, settings stay."""
        if song != self.song:
            self.saver.flush()
            loaded = load_mix(mix_path(song, self.mixes_root))
            self.state.strips = loaded.strips
            self.song = song
        self.state.order = []
        self._changed(save=False)

    def _save(self):
        if self.song:
            save_mix(mix_path(self.song, self.mixes_root), self.state)

    def _changed(self, save=True):
        if save and self.song:
            self.saver.poke()
        self.state_changed.emit()

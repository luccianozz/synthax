# Hybrid Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A desktop mixer (Python hub + PySide6 window) that shows and controls Sonic Pi loops as mixer strips, maps DDJ-400 deck 2 to Sonic Pi's master, and stays on Rekordbox's tempo via Link.

**Architecture:** One Python process: a hub owns the mixer state, reads DDJ-400 MIDI (mido), reads Link (LinkPython-extern), talks OSC to Sonic Pi (python-osc), saves one JSON file per song, and feeds a PySide6 window through Qt signals. A Ruby library loaded into Sonic Pi turns `strip :name do … end` into a live loop wrapped in live-controllable EQ, effects, level and headphone routing.

**Tech Stack:** Python 3.11, PySide6 6.12, mido + python-rtmidi, python-osc 1.10, LinkPython-extern 1.3 (fallback: aalink 0.2), pytest; Sonic Pi 5.0.0 (Ruby).

**Spec:** `docs/superpowers/specs/2026-12-05-hybrid-mode-design.md`

## Global Constraints

- macOS, DDJ-400, Rekordbox Performance mode with LINK on, Sonic Pi 5.0.0 desktop.
- Sonic Pi listens for OSC on port **4560**. The hub listens on port **4561** (this plan's choice).
- Sonic Pi audio: `~/.sonic-pi/config/v5-audio-settings.toml` has `sound_card_name = "DDJ-400 Audio Out"`; add `num_outputs = 4`. Speakers = outs 1-2, headphones = outs 3-4.
- Latency target: deck 2 fader/EQ move → audible change in **under 50 ms**.
- If the hub or window dies, Sonic Pi keeps playing with its last values.
- Existing Sonic Pi buffers (plain `live_loop`) must keep working unchanged.
- Meters and clip warning are **estimates** from trigger amps; never present them as exact.
- Mix files: `mixes/<song>.mix.json` in this repo, auto-saved on change (debounced).
- Phrase length 16 bars, Link quantum 4.
- Deck 2 is MIDI channel 2: fader CC 19 (LSB 51), EQ hi/mid/low CC 7/11/15 (LSB 39/43/47), 14-bit, MSB sent before LSB. Deck 2 pads Hot Cue mode: channel 10, notes 0-7 (verify in Task 1). Deck 1: channel 1, same CC numbers (verify in Task 1).
- Master EQ knob → dB: 0.0 → -60 (kill), 0.5 → 0, 1.0 → +6.
- CUE is pre-fader, post-EQ.

## Review Focus

1. **DDJ-400 missing at start or unplugged mid-set** → hub keeps running, window shows "controller disconnected", retries every 2 s; Sonic Pi untouched. Test in Task 8.
2. **Mix file missing or corrupt** → defaults load, no crash; a corrupt file is renamed `.bad` rather than overwritten. Test in Task 5.
3. **Hub restarted while Sonic Pi plays** → strips keep sounding; on the next `/hub/register` the hub sends full state for that strip. Test in Task 8.
4. **Run pressed again** (same strips re-register, maybe in new order or with one removed) → no duplicate strips, existing settings kept, order follows latest registration. Test in Task 2.
5. **Fast knob turns** (MSB jumps up to 23 observed) and **MSB without LSB** → decoder emits a value per MSB too, never a stale combined value. Test in Task 3.

---

## File structure

```
hybrid/
  __init__.py
  __main__.py      # python -m hybrid: launches hub + window (Task 10)
  state.py         # MixerState, StripState, MasterState, knob_to_db, SoftTakeover (Task 2)
  midi_map.py      # MidiDecoder: mido msg -> Action (Task 3)
  phrase.py        # PhraseCounter (Task 4)
  mixfile.py       # load_mix / save_mix / DebouncedSaver (Task 5)
  osc_proto.py     # OSC address scheme, encode/decode (Task 6)
  link_clock.py    # LinkClock wrapper (Task 6)
  hub.py           # Hub(QObject): wires MIDI, OSC, Link, state, saving, meters (Task 8)
  ui/
    eq_curve.py    # EqCurveWidget + mapping functions (Task 9)
    strip.py       # StripWidget, MasterStripWidget (Task 9)
    window.py      # MainWindow, TopBar, Deck1Panel (Task 10)
sonicpi/
  strip.rb         # Sonic Pi library: mix, strip (Task 7)
  demo_deep_minimal.rb  # demo song using strips (Task 7)
spike/             # throwaway tests (Task 1)
tests/             # pytest
mixes/             # per-song settings (created at runtime)
requirements.txt
```

---

### Task 0: Project setup

**Files:**
- Create: `requirements.txt`, `.gitignore`, `hybrid/__init__.py`, `tests/__init__.py`
- Modify: `~/.sonic-pi/config/v5-audio-settings.toml`
- Delete: `main.py` (PyCharm template, unused)

- [ ] **Step 1:** `git init` in the project root (it is not a git repo yet).
- [ ] **Step 2:** `requirements.txt`: `mido`, `python-rtmidi`, `sounddevice`, `numpy`, `PySide6==6.12.1`, `python-osc==1.10.3`, `LinkPython-extern==1.3.0`, `pytest`. `.gitignore`: `__pycache__/`, `.superpowers/`, `.idea/`, `*.bak`.
- [ ] **Step 3:** `pip3 install -r requirements.txt`. Expected: all install. If `LinkPython-extern` fails to build, replace it with `aalink==0.2.3` and note it in Task 6.
- [ ] **Step 4:** In `v5-audio-settings.toml`, uncomment and set `num_outputs = 4` (keep a `.bak`).
- [ ] **Step 5:** Verify: `python3 -c "import PySide6, pythonosc, mido; print('ok')"` → `ok`.
- [ ] **Step 6: Commit** `chore: project setup for hybrid mode` (include README, check scripts, logs, spec, plan).

---

### Task 1: Spike (throwaway, run with the user at the controller)

Gate for everything else. Like checks 1-3: Claude runs scripts, the user operates hardware and listens.

**Files:**
- Create: `spike/spike_cue.rb`, `spike/spike_strip.rb`, `spike/spike_link.py`
- Modify: `README.md` (add a "Spike" results table under Results)

- [ ] **Step 1: Capture missing MIDI.** `python3 hybrid_check.py midi --seconds 60 --log spike/midi_capture.csv`; user presses deck 2 headphone CUE, deck 2 pads 1-8 in Hot Cue mode, moves deck 1 fader and EQ. Record: CUE note number + channel, pad notes, deck 1 channel/CCs. These become constants in Task 3.
- [ ] **Step 2: Headphone sharing.** `spike_cue.rb`: a quiet kick loop wrapped in `with_fx :sound_out_stereo, output: 3`. User cues a Rekordbox track in headphones. Pass: both heard in headphones for 5 min, no clicks, kick also on speakers. **If it fails, stop and bring the decision back to the user** (spec: fallback or drop CUE).
- [ ] **Step 3: Strip mechanics.** `spike_strip.rb` proves, in one buffer: (a) a Ruby `def strip(name, &blk)` loaded via `run_file` is callable from a buffer; (b) an `:eq` fx node stored with `set` is changed by a separate loop on `sync "/osc*/mix/test"` and the change is heard immediately (send with `python3 -c` using python-osc); record which `:eq` params and value units give low/mid/high gain in dB; (c) redefining `sample`/`synth`/`play` inside the strip context to report a hit works; if not, fall back to an explicit `hit` call (record which).
- [ ] **Step 4: Link and hit timing.** `spike_link.py` prints Link bpm, beat, peers at 10 Hz and prints `/hub/hit` arrivals with the Link beat at arrival. Sonic Pi sends hits with `osc` (scheduled, not `osc_send`). Pass: printed bar/beat matches the music; hits on the kick arrive within ±0.05 beat of an integer beat.
- [ ] **Step 5:** Record pass/fail and the values from steps 1, 3b, 3c in README's Spike table. Commit `spike: hybrid mode feasibility results`.

---

### Task 2: Mixer state

**Files:**
- Create: `hybrid/state.py`
- Test: `tests/test_state.py`

**Interfaces:**
- Produces:
  - `knob_to_db(v: float) -> float`
  - `@dataclass EqPoint(freq: float, gain_db: float)`
  - `@dataclass StripState(name: str, on: bool = True, volume: float = 0.8, eq: list[EqPoint] = defaults [(100, 0), (1000, 0), (8000, 0)], fx: list[dict] = [])` — each fx dict is `{"name": str, "params": dict}`
  - `@dataclass MasterState(volume: float = 0.0, low_db: float = 0, mid_db: float = 0, high_db: float = 0, cue: bool = False, cue_level: float = 0.8)` — volume starts at 0 so Sonic Pi isn't on the speakers until the fader is raised
  - `class SoftTakeover: __init__(tolerance=0.02); screen_set(value: float); feed(hw: float) -> float | None`
  - `class MixerState`: `strips: dict[str, StripState]`, `order: list[str]`, `master: MasterState`, `register(names: list[str]) -> None`, `strip_at(index: int) -> StripState | None`

- [ ] **Step 1: Write failing tests**

```python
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
    st = SoftTakeover(); st.screen_set(0.5)
    assert st.feed(0.2) is None
    assert st.feed(0.7) == 0.7            # jumped across 0.5 in one message

def test_register_keeps_settings_and_follows_new_order():
    m = MixerState(); m.register(["kick", "sub", "hat"])
    m.strips["sub"].volume = 0.3
    m.register(["sub", "kick"])
    assert m.order == ["sub", "kick"]
    assert m.strips["sub"].volume == 0.3
    assert "hat" in m.strips              # kept, not shown
    assert m.strip_at(0).name == "sub" and m.strip_at(5) is None
```

- [ ] **Step 2:** `pytest tests/test_state.py -v` → FAIL (module missing).
- [ ] **Step 3:** Implement. `knob_to_db`: for `v <= 0.5` use `max(-60, 40*log10(2v))` (0 → -60); for `v > 0.5` linear `12*(v-0.5)`. SoftTakeover crossing = sign of (hw - target) differs from previous hw's, or `|hw-target| <= tolerance`.
- [ ] **Step 4:** `pytest tests/test_state.py -v` → PASS.
- [ ] **Step 5: Commit** `feat: mixer state, EQ knob mapping, soft takeover`.

---

### Task 3: MIDI decoder

**Files:**
- Create: `hybrid/midi_map.py`
- Test: `tests/test_midi_map.py`

**Interfaces:**
- Consumes: constants recorded in Task 1 step 1.
- Produces:
  - `Action = namedtuple("Action", "kind target value")` with kinds: `"master_volume"`, `"master_eq"` (target `"low"|"mid"|"high"`), `"cue"` (value 1.0 on press), `"pad"` (target index 0-7, value 1.0 on press), `"deck1_volume"`, `"deck1_eq"` (target band). Values 0.0-1.0.
  - `class MidiDecoder: feed(msg: mido.Message) -> Action | None`

- [ ] **Step 1: Write failing tests** (build messages with `mido.Message("control_change", channel=1, control=19, value=127)`; mido channels are 0-based, so MIDI ch 2 = `channel=1`)

```python
def test_14bit_fader():
    d = MidiDecoder()
    d.feed(cc(ch=2, cc=19, v=64))
    a = d.feed(cc(ch=2, cc=51, v=0))
    assert a == Action("master_volume", None, (64 << 7) / 16383)

def test_msb_alone_emits_value():          # Review Focus 5
    d = MidiDecoder()
    a1 = d.feed(cc(ch=2, cc=7, v=100))
    a2 = d.feed(cc(ch=2, cc=7, v=123))      # fast turn, no LSB between
    assert a1.kind == "master_eq" and a1.target == "high"
    assert abs(a2.value - 123 / 127) < 0.01

def test_lsb_without_msb_ignored():
    assert MidiDecoder().feed(cc(ch=2, cc=39, v=5)) is None

def test_eq_bands_and_deck1():
    d = MidiDecoder()
    assert d.feed(cc(ch=2, cc=11, v=0)).target == "mid"
    assert d.feed(cc(ch=2, cc=15, v=0)).target == "low"
    assert d.feed(cc(ch=1, cc=19, v=0)).kind == "deck1_volume"

def test_pads_and_cue_press_only():
    d = MidiDecoder()
    assert d.feed(note_on(ch=10, n=3, v=127)) == Action("pad", 3, 1.0)
    assert d.feed(note_on(ch=10, n=3, v=0)) is None       # release
    assert d.feed(note_on(ch=CUE_CH, n=CUE_NOTE, v=127)).kind == "cue"

def test_unknown_ignored():
    assert MidiDecoder().feed(cc(ch=7, cc=23, v=10)) is None
```

- [ ] **Step 2:** `pytest tests/test_midi_map.py -v` → FAIL.
- [ ] **Step 3:** Implement with module constants `DECK2_CH=2`, `DECK1_CH=1`, `PAD_CH=10`, `PAD_NOTES=range(0,8)`, `CUE_CH`, `CUE_NOTE` (values from Task 1). MSB emits `msb/127`; following LSB emits `(msb<<7 | lsb)/16383`.
- [ ] **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat: DDJ-400 MIDI decoder`.

---

### Task 4: Phrase counter

**Files:**
- Create: `hybrid/phrase.py`
- Test: `tests/test_phrase.py`

**Interfaces:**
- Produces: `class PhraseCounter: __init__(length=16, start_bar=0); mark_start(bar: int); position(bar: int) -> tuple[int, int]` returning `(bar_in_phrase 1..length, bars_left 0..length-1)`.

- [ ] **Step 1: Write failing test**

```python
def test_phrase_positions():
    p = PhraseCounter()
    assert p.position(12) == (13, 3)
    assert p.position(15) == (16, 0)
    assert p.position(16) == (1, 15)
    p.mark_start(5)
    assert p.position(5) == (1, 15)
    assert p.position(4) == (16, 0)      # before the mark wraps
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement (modulo arithmetic). **Step 4:** PASS.
- [ ] **Step 5: Commit** `feat: phrase counter`.

---

### Task 5: Mix files

**Files:**
- Create: `hybrid/mixfile.py`
- Test: `tests/test_mixfile.py`

**Interfaces:**
- Consumes: `MixerState`, `StripState`, `MasterState`, `EqPoint` (Task 2).
- Produces: `mix_path(song: str, root: Path = Path("mixes")) -> Path`; `load_mix(path: Path) -> MixerState`; `save_mix(path: Path, state: MixerState) -> None`; `class DebouncedSaver: __init__(save_fn: Callable[[], None], delay: float = 0.5); poke(); flush()`.
- File schema: `{"version": 1, "master": {...MasterState fields}, "strips": {name: {...StripState fields}}, "order": [...]}`.

- [ ] **Step 1: Write failing tests**

```python
def test_round_trip(tmp_path):
    m = MixerState(); m.register(["kick"]); m.strips["kick"].eq[1] = EqPoint(800, -3)
    m.strips["kick"].fx = [{"name": "compressor", "params": {"threshold": 0.35}}]
    save_mix(tmp_path / "a.mix.json", m)
    back = load_mix(tmp_path / "a.mix.json")
    assert back.strips["kick"].eq[1] == EqPoint(800, -3)
    assert back.strips["kick"].fx[0]["params"]["threshold"] == 0.35

def test_missing_file_gives_defaults(tmp_path):
    assert load_mix(tmp_path / "nope.mix.json").strips == {}

def test_corrupt_file_renamed_not_overwritten(tmp_path):   # Review Focus 2
    p = tmp_path / "bad.mix.json"; p.write_text("{not json")
    m = load_mix(p)
    assert m.strips == {}
    assert (tmp_path / "bad.mix.json.bad").read_text() == "{not json"

def test_save_is_atomic(tmp_path):
    p = tmp_path / "a.mix.json"; save_mix(p, MixerState())
    assert not list(tmp_path.glob("*.tmp"))

def test_debounce_collapses_pokes():
    calls = []; s = DebouncedSaver(lambda: calls.append(1), delay=0.05)
    for _ in range(10): s.poke()
    time.sleep(0.15)
    assert calls == [1]
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement; atomic = write `path.with_suffix(".tmp")` then `os.replace`; debounce with `threading.Timer` (cancel + restart on poke). Saved master `volume` is not restored on load (always starts at 0, so Sonic Pi never blasts the speakers on startup).
- [ ] **Step 4:** PASS. **Step 5: Commit** `feat: per-song mix files`.

---

### Task 6: OSC protocol and Link clock

**Files:**
- Create: `hybrid/osc_proto.py`, `hybrid/link_clock.py`
- Test: `tests/test_osc_proto.py`

**Interfaces:**
- Consumes: `StripState`, `MasterState` (Task 2).
- Produces:
  - Hub → Sonic Pi (port 4560):
    - `/mix/strip` `[name, on:int, volume, lo_f, lo_db, mid_f, mid_db, hi_f, hi_db]`
    - `/mix/fx` `[name, chain_json:str]`
    - `/mix/master` `[volume, low_db, mid_db, high_db, cue:int, cue_level]`
  - Sonic Pi → hub (port 4561):
    - `/hub/song` `[song]`
    - `/hub/register` `[name, order:int]`
    - `/hub/hit` `[name, amp]`
  - `strip_msg(s: StripState) -> tuple[str, list]`, `fx_msg(s) -> tuple[str, list]`, `master_msg(m: MasterState) -> tuple[str, list]`
  - `class LinkClock: read() -> LinkSnapshot` where `LinkSnapshot(bpm: float, beat: float, peers: int)` with properties `bar = int(beat // 4)` and `beat_in_bar = int(beat % 4) + 1`

- [ ] **Step 1: Write failing tests**

```python
def test_strip_msg_layout():
    s = StripState("kick", volume=0.5)
    addr, args = strip_msg(s)
    assert addr == "/mix/strip"
    assert args == ["kick", 1, 0.5, 100, 0, 1000, 0, 8000, 0]

def test_master_msg_layout():
    assert master_msg(MasterState(volume=0.7, cue=True)) == ("/mix/master", [0.7, 0, 0, 0, 1, 0.8])

def test_fx_msg_is_json():
    s = StripState("sub", fx=[{"name": "lpf", "params": {"cutoff": 70}}])
    addr, (name, chain) = fx_msg(s)
    assert json.loads(chain)[0]["params"]["cutoff"] == 70

def test_link_snapshot_bar_math():
    snap = LinkSnapshot(bpm=126, beat=69.5, peers=1)
    assert (snap.bar, snap.beat_in_bar) == (17, 2)
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. `LinkClock` uses LinkPython-extern: `link.enabled = True`; `read()` captures session state, `beatAtTime(clock.micros(), 4)`, `tempo()`, `link.numPeers()`. (If Task 0 fell back to aalink, wrap it to the same `read()`.)
- [ ] **Step 4:** PASS. Manual check with Rekordbox LINK on: `python3 -c "from hybrid.link_clock import LinkClock; print(LinkClock().read())"` → bpm matches deck 1, peers ≥ 1.
- [ ] **Step 5: Commit** `feat: OSC protocol and Link clock`.

---

### Task 7: Sonic Pi strip library

**Files:**
- Create: `sonicpi/strip.rb`, `sonicpi/demo_deep_minimal.rb`
- Modify: `~/.sonic-pi/config/init.rb` (add `run_file "<repo>/sonicpi/strip.rb"`)

**Interfaces:**
- Consumes: OSC addresses from Task 6; `:eq` parameter units and hit-reporting method recorded in Task 1.
- Produces (buffer-facing): `mix :song_name` (sends `/hub/song`), `strip :name do … end` (same body rules as `live_loop`).

Nesting per strip, outermost first (the order makes CUE pre-fader, post-EQ):
`master :level (fader)` → `:sound_out_stereo output: 3, amp: cue ? cue_level : 0` → `master :eq` → `strip :level (volume, on/off)` → `strip :eq` → user fx chain → body.

- [ ] **Step 1:** Implement `strip.rb`:
  - A control loop `live_loop :__mix_in` syncs on `/osc*/mix/strip`, `/osc*/mix/master`, `/osc*/mix/fx`, stores values with `set`, and immediately calls `control` on the current fx nodes (stored with `set` each iteration). On/off = level amp 0 / volume.
  - `strip` sends `/hub/register` once per Run, with its order, and reports hits with `osc` (scheduled) to `localhost:4561`.
  - With no hub values, defaults match `StripState`/`MasterState` defaults, **except master volume, which defaults to 1.0 when no hub has ever sent values**, so strips are audible without the hub. Document this in a comment.
  - The fx chain is rebuilt from `get` at each loop iteration.
- [ ] **Step 2:** `demo_deep_minimal.rb`: `mix :deep_minimal` plus kick, sub, hat, drone as strips, adapted from Sonic Pi buffer 4 (`~/.sonic-pi/store/default/workspace_four.spi`), using `use_bpm :link`.
- [ ] **Step 3: Verify with the user:** Sonic Pi restarted, demo run. `python3 spike/spike_link.py` shows registrations and hits for all 4 strips. Sending `/mix/strip` for `kick` with `on=0` from a python-osc one-liner mutes the kick immediately and it re-enters in time on `on=1`. A plain `live_loop` buffer still runs.
- [ ] **Step 4: Commit** `feat: Sonic Pi strip library and demo song`.

---

### Task 8: Hub

**Files:**
- Create: `hybrid/hub.py`
- Test: `tests/test_hub.py`

**Interfaces:**
- Consumes: Tasks 2-6.
- Produces: `class Hub(QObject)` with
  - signals: `state_changed()`, `strip_hit(str, float)` (name, beat_in_bar), `clock(object)` (LinkSnapshot), `levels(dict)` (name → est. level, plus `"master"`), `clip(bool)`, `deck1(dict)` (volume, low, mid, high), `controller(bool)` (connected)
  - `__init__(state: MixerState, send: Callable[[str, list], None], mixes_root: Path = Path("mixes"))` — `send` is injected so tests don't need sockets
  - `handle_action(a: Action)`, `handle_osc(addr: str, args: list)`, `screen_edit(fn: Callable[[MixerState], None], soft_keys: list[str] = [])`, `tick()` (called at 30 Hz: reads Link, decays meters, emits `clock`/`levels`/`clip`)
  - `start()` / `stop()`: opens the MIDI input (substring "DDJ-400", retry every 2 s while missing) and the OSC server on 4561
  - attributes: `state`, `song: str | None`, `last_clip: bool`, `controller_connected: bool`, `master_known: bool`
  - **`master_known`**: False until the master gets a value from hardware or screen. While False the hub never sends `/mix/master`, so a hub restarted mid-set can't silence Sonic Pi by sending its startup fader value of 0 (anti-goal: sound never stops because of this system).

Meter estimate: on a hit, `level[name] = max(level[name], amp * volume * master_eq_gain)`; on each tick multiply by 0.85; master = sum of strip levels × master volume; `clip` = master > 1.0.

- [ ] **Step 1: Write failing tests** (use a list as `send`; construct `Hub` with a `QCoreApplication` fixture)

```python
def test_deck2_fader_sends_master(hub, sent):
    hub.handle_action(Action("master_volume", None, 0.7))
    assert sent[-1] == ("/mix/master", [0.7, 0, 0, 0, 0, 0.8])

def test_master_eq_uses_knob_curve(hub, sent):
    hub.handle_action(Action("master_eq", "low", 0.0))
    assert sent[-1][1][1] == -60

def test_pad_toggles_strip_by_order(hub, sent):
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/register", ["sub", 1])
    hub.handle_action(Action("pad", 1, 1.0))
    assert hub.state.strips["sub"].on is False
    assert sent[-1] == ("/mix/strip", ["sub", 0, 0.8, 100, 0, 1000, 0, 8000, 0])

def test_register_resends_full_strip_state(hub, sent):   # Review Focus 3
    hub.state.register(["kick"]); hub.state.strips["kick"].volume = 0.3
    hub.handle_osc("/hub/register", ["kick", 0])
    assert ("/mix/strip", ["kick", 1, 0.3, 100, 0, 1000, 0, 8000, 0]) in sent
    assert any(a == "/mix/fx" for a, _ in sent)
    assert not any(a == "/mix/master" for a, _ in sent)    # master not known yet: don't silence

def test_master_resent_on_register_once_known(hub, sent):
    hub.handle_action(Action("master_volume", None, 0.6))
    sent.clear()
    hub.handle_osc("/hub/register", ["kick", 0])
    assert ("/mix/master", [0.6, 0, 0, 0, 0, 0.8]) in sent

def test_screen_edit_blocks_hardware_until_pickup(hub):
    hub.screen_edit(lambda s: setattr(s.master, "volume", 0.9), soft_keys=["master_volume"])
    hub.handle_action(Action("master_volume", None, 0.2))
    assert hub.state.master.volume == 0.9

def test_song_switch_loads_mix_file(hub, tmp_path):
    hub.handle_osc("/hub/song", ["deep_minimal"])
    assert hub.song == "deep_minimal"

def test_hits_feed_meters_and_clip(hub):
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.state.master.volume = 1.0
    for _ in range(3): hub.handle_osc("/hub/hit", ["kick", 1.5])
    hub.tick()
    assert hub.last_clip is True

def test_missing_controller_does_not_raise(monkeypatch, hub):   # Review Focus 1
    monkeypatch.setattr("mido.get_input_names", lambda: [])
    hub.start(); hub.tick()
    assert hub.controller_connected is False
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. MIDI and OSC callbacks run on their own threads; marshal into the Qt thread with signals (`QMetaObject.invokeMethod` or a queued signal) before touching state. Every state change pokes the `DebouncedSaver` (scratch song = no saving). A MIDI port error during the set → `controller(False)`, retry loop.
- [ ] **Step 4:** PASS. **Step 5: Commit** `feat: hub wiring MIDI, OSC, Link, state, meters`.

---

### Task 9: EQ curve and strip widgets

**Files:**
- Create: `hybrid/ui/__init__.py`, `hybrid/ui/eq_curve.py`, `hybrid/ui/strip.py`
- Test: `tests/test_ui_widgets.py` (run with `QT_QPA_PLATFORM=offscreen`)

**Interfaces:**
- Consumes: `StripState`, `MasterState`, `EqPoint`.
- Produces:
  - `freq_to_x(f: float, w: float) -> float` / `x_to_freq(x, w)` — log scale 20 Hz to 20 kHz; `db_to_y(db, h)` / `y_to_db(y, h)` — linear, +12 dB to -24 dB (master view clamps at -60 as "kill" at the bottom)
  - `class EqCurveWidget(QWidget)`: `set_points(list[EqPoint])`, signal `points_edited(list)`; `drag_freq: bool` (True for strips, False for master; spec: strip points drag both ways)
  - `class StripWidget(QWidget)`: `__init__(name)`, `update_from(s: StripState)`, `show_hit(beat_in_bar: float)` (lights 1 of 16 step cells: `int((beat_in_bar - 1) * 4) % 16`, beat_in_bar being 1-based and fractional), `step_lit(i: int) -> bool`, `set_level(v)`; signals `toggled(str)`, `volume_edited(str, float)`, `eq_edited(str, list)`, `fx_edited(str, list)`
  - `class MasterStripWidget(QWidget)`: `update_from(m: MasterState)`, `set_level(v)`, `set_clip(bool)`; signals `volume_edited(float)`, `eq_edited(str, float)` (band, dB), `cue_toggled()`, `cue_level_edited(float)` (headphone level knob next to CUE; spec: Sonic Pi's cue level lives in the window)
  - "+ add fx" choices: compressor, lpf, hpf, reverb, echo (from existing buffers); each with its main parameter as a knob.

- [ ] **Step 1: Write failing tests**

```python
def test_freq_mapping_round_trip_and_log():
    assert freq_to_x(20, 100) == 0 and freq_to_x(20000, 100) == 100
    assert abs(freq_to_x(632.5, 100) - 50) < 0.5          # geometric middle
    assert abs(x_to_freq(freq_to_x(1000, 300), 300) - 1000) < 1

def test_db_mapping():
    assert db_to_y(12, 100) == 0 and db_to_y(-24, 100) == 100
    assert abs(y_to_db(db_to_y(-3, 80), 80) + 3) < 0.01

def test_strip_widget_smoke(qapp):
    w = StripWidget("kick"); w.update_from(StripState("kick", on=False))
    w.show_hit(3.25)                      # beat 3, second 16th -> cell 9
    assert w.step_lit(9) is True

def test_master_curve_does_not_drag_freq(qapp):
    assert MasterStripWidget().eq.drag_freq is False
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement with QPainter; dark palette; step cells cleared at bar change (`show_hit` on a lower beat than the last one clears).
- [ ] **Step 4:** PASS. **Step 5: Commit** `feat: EQ curve and strip widgets`.

---

### Task 10: Main window and launch

**Files:**
- Create: `hybrid/ui/window.py`, `hybrid/__main__.py`
- Modify: `README.md` (section "Hybrid mode: how to run")
- Test: `tests/test_window.py` (offscreen smoke)

**Interfaces:**
- Consumes: `Hub` signals and methods (Task 8), widgets (Task 9), `PhraseCounter` (Task 4).
- Produces: `class MainWindow(QMainWindow): __init__(hub: Hub)`, `strip_names() -> list[str]`; `python -m hybrid` starts hub + window.

Layout (mockup `.superpowers/brainstorm/*/content/mixer-v3.html`): top bar (Link BPM and peers; bar · beat; phrase "bar 13 / 16 · 3 to next" plus a **Phrase start** button calling `PhraseCounter.mark_start(current bar)`; deck 2 CUE and fader; "controller disconnected" warning); Deck 1 panel (read-only fader + 3 EQ bars) to the left of the master; strips in a horizontal scroll area in `state.order`; master strip on the right.

- [ ] **Step 1: Write failing test**

```python
def test_window_builds_strips_in_order(qapp):
    hub = Hub(MixerState(), send=lambda a, b: None)
    w = MainWindow(hub)
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/register", ["sub", 1])
    assert w.strip_names() == ["kick", "sub"]
    hub.handle_osc("/hub/register", ["kick", 0])          # Run pressed again
    assert w.strip_names() == ["kick", "sub"]              # no duplicates
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement; window edits go through `hub.screen_edit` with the matching soft-takeover key for master controls.
- [ ] **Step 4:** PASS; full suite `pytest -v` → all pass.
- [ ] **Step 5: End-to-end check with the user** (like checks 1-3, about 15 minutes): Rekordbox deck 1 playing with LINK on; Sonic Pi runs `demo_deep_minimal.rb`; `python -m hybrid`.
  - The window shows 4 strips with live step patterns, the BPM matches, and the phrase counter advances.
  - Deck 2 CUE puts Sonic Pi in the headphones with the fader down; raising the fader brings it to the speakers with no audible lag; the EQ knobs move the master curve and the sound.
  - Pads 1-4 mute and unmute strips in time.
  - Dragging a strip's EQ curve changes the sound. Quitting and relaunching restores it from `mixes/deep_minimal.mix.json`.
  - Quitting the hub mid-play keeps Sonic Pi playing.
  - Unplugging the DDJ-400 USB shows the warning, and reconnecting resumes.
- [ ] **Step 6:** README "Hybrid mode: how to run" section (start order, `python -m hybrid`, `mix`/`strip` usage). **Commit** `feat: hybrid mode mixer window`.

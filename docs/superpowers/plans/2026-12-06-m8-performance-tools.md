# M8 Performance Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Scenes (snapshots of the whole mix recalled from the pads on the bar), a song browser that runs Sonic Pi songs from the window, and set recording.

**Architecture:** Scenes live in the hub's state and the song's mix file; recall goes through the existing `Scheduler` (one key `"scene"`), applies the snapshot to `MixerState` and sends every changed strip plus the master FX, the same path a screen edit uses. The pads' **BEAT JUMP** mode (its own notes, ignored by Rekordbox on an empty deck) selects scenes; a hold of 1 s saves. Sonic Pi is driven through its own command port (`/run-code`, `/stop-all-jobs`, read from `~/.sonic-pi/log/gui.log`) by a small client, used for the browser and the recorder.

**Tech Stack:** as v1/M6 (Python 3.11, PySide6, python-osc, pytest; Sonic Pi 5 `recording_start/stop/save`).

**Spec:** `docs/superpowers/specs/2026-12-06-hybrid-mode-v2-design.md` (M8).

## Global Constraints

- v1/M6/M7 constraints hold (CLAUDE.md).
- A scene holds, per strip: `on, volume, eq, fx`; plus master `fx_type, fx_on, fx_mix, fx_beats`. Not the master fader/EQ/CUE/crossfader (physical controls).
- Recall is quantized to the **next bar** by default; the window offers "next phrase" (uses `PhraseCounter`). Snap, no glide (*Claude's call*: the design's glide field is deferred).
- Save = pad held **≥ 1.0 s** (release after that saves; release before that recalls). Window: right-click a scene button to save, left-click to recall.
- Song browser lists `sonicpi/*.rb` and `~/.sonic-pi/store/default/workspace_*.spi` (buffer 0-9), plus any folders in `songs_dirs` of `hybrid.toml` next to `mixes/`.
- Recordings go to `~/DJMusic/sets/<YYYY-MM-DD_HH-MM>.wav` (directory created if missing). Sonic Pi only (no Rekordbox audio until M9).
- The Sonic Pi command port and token are re-read from `gui.log` on every use (they change each boot).
- Branch `m8-performance-tools` from `main`.

## Review Focus

1. **Scene references a strip the current song doesn't have** → that entry is ignored, the rest applies, nothing raises. Test in Task 1.
2. **Pad released at 0.99 s vs 1.01 s** → recall vs save; a press with no release seen (hub restarted mid-hold) never saves. Test in Task 2.
3. **Recall while a quantized pad toggle is pending** → both land; the scene's value wins for that strip (it is the later intention). Test in Task 3.
4. **Sonic Pi not running / gui.log stale** → browser and recorder report "Sonic Pi not reachable" in the window, never raise or hang. Test in Task 4.
5. **`~/DJMusic/sets` missing** → created; a save failure (Sonic Pi says it isn't recording) shows in the window. Test in Task 4/5.

---

## File structure

```
hybrid/
  scenes.py         # snapshot(state) -> dict, apply(state, scene) -> set[str] changed strips (Task 1)
  state.py          # MixerState.scenes: dict[int, dict] (Task 1)
  mixfile.py        # scenes in the file (Task 1)
  midi_map.py       # SCENE_CH/SCENE_NOTES, hold timing -> "scene" / "scene_save" (Task 2)
  hub.py            # recall/save, scenes_changed signal, pending key "scene" (Task 3)
  sonic_pi_cmd.py   # SonicPiCommand: run_code, stop_all, record_start/stop(path), reachable (Task 4)
  songs.py          # list_songs(dirs) -> [(label, path)] (Task 5)
  ui/scenes.py      # ScenesBar: 8 buttons, names, right-click save, quantize toggle (Task 5)
  ui/songs.py       # SongsPanel: list, Run, Stop all, Record (Task 5)
  ui/window.py      # wiring (Task 5)
tests/...
```

---

### Task 0: Capture BEAT JUMP pad notes (at the rig, 30 s)

- [ ] **Step 1:** `python3 hybrid_check.py midi --seconds 30 --log spike/midi_m8.csv --quiet`; user: deck 2 pad mode **BEAT JUMP**, press pads 1-8 in order, hold pad 1 for 2 s, release; back to **HOT CUE**. Record channel and notes; note whether SHIFT changes them.
- [ ] **Step 2:** Constants into `midi_map.py` (`SCENE_CH`, `SCENE_NOTES`), README spike row. Commit `spike: M8 BEAT JUMP pad capture`.

---

### Task 1: Scenes in state and mix file

**Files:** Create `hybrid/scenes.py`; modify `hybrid/state.py`, `hybrid/mixfile.py`; tests `tests/test_scenes.py`, `tests/test_mixfile.py`.

**Interfaces:**
- `MixerState.scenes: dict[int, dict]` (1-8 → scene dict `{"name": str, "strips": {name: {on, volume, eq: [[f, db]...], fx}}, "master": {fx_type, fx_on, fx_mix, fx_beats}}`).
- `snapshot(state: MixerState, name: str = "") -> dict`; `apply(state: MixerState, scene: dict) -> set[str]` returns the names of strips whose values changed (unknown strips skipped) and sets master FX fields.
- Mix file: `"scenes": {"1": {...}}` saved/loaded; missing → `{}`; corrupt entries dropped by `_clean_scene`.

- [ ] **Step 1: Write failing tests**

```python
def test_snapshot_and_apply_round_trip():
    m = MixerState(); m.register(["kick", "sub"]); m.strips["sub"].on = False; m.master.fx_on = True
    sc = snapshot(m, "intro")
    m.strips["sub"].on = True; m.master.fx_on = False
    assert apply(m, sc) == {"sub"} and m.strips["sub"].on is False and m.master.fx_on is True

def test_apply_ignores_unknown_strips():                # Review Focus 1
    m = MixerState(); m.register(["kick"])
    sc = {"name": "", "strips": {"ghost": {"on": False, "volume": 0.1, "eq": [[100, 0], [1000, 0], [8000, 0]], "fx": []}}, "master": {}}
    assert apply(m, sc) == set()

def test_scenes_round_trip_in_mix_file(tmp_path):
    m = MixerState(); m.register(["kick"]); m.scenes[3] = snapshot(m, "drop")
    save_mix(tmp_path / "a.mix.json", m)
    assert load_mix(tmp_path / "a.mix.json").scenes[3]["name"] == "drop"

def test_corrupt_scene_dropped(tmp_path):  # file with "scenes": {"2": "junk"} → loads, scenes == {}
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5: Commit** `feat: scenes in state and mix file`.

---

### Task 2: Scene pads with hold-to-save

**Files:** modify `hybrid/midi_map.py`; test `tests/test_midi_map.py`.

**Interfaces:**
- `SCENE_CH`, `SCENE_NOTES` (Task 0; provisional ch 10 notes 32-39), `SCENE_HOLD_S = 1.0`.
- `MidiDecoder.__init__(clock=time.monotonic)`; on scene-pad press records the time, returns None; on release returns `Action("scene_save", i, 1.0)` if held ≥ `SCENE_HOLD_S`, else `Action("scene", i, 1.0)`. `reset()` clears held pads.

- [ ] **Step 1: Write failing tests**

```python
def test_scene_pad_short_press_recalls_on_release():
    t = [0.0]; d = MidiDecoder(clock=lambda: t[0])
    assert d.feed(note_on(ch=SCENE_CH, n=SCENE_NOTES[2], v=127)) is None
    t[0] = 0.99
    assert d.feed(note_on(ch=SCENE_CH, n=SCENE_NOTES[2], v=0)) == Action("scene", 2, 1.0)

def test_scene_pad_hold_saves():                        # Review Focus 2
    t = [0.0]; d = MidiDecoder(clock=lambda: t[0])
    d.feed(note_on(ch=SCENE_CH, n=SCENE_NOTES[0], v=127)); t[0] = 1.01
    assert d.feed(note_on(ch=SCENE_CH, n=SCENE_NOTES[0], v=0)) == Action("scene_save", 0, 1.0)

def test_release_without_press_does_nothing():
    assert MidiDecoder().feed(note_on(ch=SCENE_CH, n=SCENE_NOTES[0], v=0)) is None
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5: Commit** `feat: scene pads, hold to save`.

---

### Task 3: Recall and save in the hub

**Files:** modify `hybrid/hub.py`; test `tests/test_hub.py`.

**Interfaces:**
- Signal `scenes_changed()`; `Hub.scene_quantize: str = "bar"` (`"bar"` | `"phrase"`), `Hub.phrase: PhraseCounter` (moved from the window so recall can use it; window keeps calling `hub.phrase.mark_start`).
- `handle_action("scene", i)` → `scheduler.schedule("scene", at, lambda: self._recall(i))` with `at = next_bar(beat)` or the next phrase start; `_recall` applies the scene, sends `strip_msg`+`fx_msg` for changed strips and `fx_master_msg`, sets `fx_known`, saves, emits `state_changed`.
- `handle_action("scene_save", i)` → `state.scenes[i] = snapshot(state, existing name or f"scene {i+1}")`, saves, emits `scenes_changed`.
- `recall_scene(i)`, `save_scene(i, name=None)`, `rename_scene(i, name)` for the window.

- [ ] **Step 1: Write failing tests**

```python
def test_scene_recall_is_quantized_to_bar_and_applies(hub_with_link, sent):
    hub, link = hub_with_link; link.beat = 69.3; hub.start()
    hub.handle_osc("/hub/register", ["kick", 0]); hub.state.strips["kick"].on = False
    hub.save_scene(0, "quiet"); hub.state.strips["kick"].on = True
    timers = []; hub.scheduler.timer_factory = lambda ms, fn: timers.append(fn)
    hub.handle_action(Action("scene", 0, 1.0))
    assert hub.scheduler.pending == {"scene": 72.0}
    timers[-1]()
    assert hub.state.strips["kick"].on is False and sent[-1][0] in ("/mix/strip", "/mix/fx", "/mix/fx_master")

def test_scene_wins_over_pending_pad(hub_with_link):      # Review Focus 3
    ...pad 0 pending (kick → off), then scene with kick on fires after; final kick.on is True

def test_scene_save_from_pad_hold(hub):
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_action(Action("scene_save", 4, 1.0))
    assert hub.state.scenes[4]["name"] == "scene 5"

def test_scene_quantize_phrase(hub_with_link):            # beat 69.3, phrase start bar 16 → at 80.0
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5: Commit** `feat: scene recall on the bar, save on hold`.

---

### Task 4: Sonic Pi command client

**Files:** Create `hybrid/sonic_pi_cmd.py`; test `tests/test_sonic_pi_cmd.py`.

**Interfaces:**
- `read_port_and_token(gui_log: Path) -> tuple[int, int] | None` (3rd and 6th `daemon_stdout:` values of the last boot).
- `class SonicPiCommand: __init__(gui_log=~/.sonic-pi/log/gui.log, send=None)`; `run_code(code: str) -> bool`, `stop_all() -> bool`, `run_file(path) -> bool` (sends the file's text, not `run_file`, so it shows as the buffer's own run), `record_start() -> bool`, `record_stop(path: Path) -> bool` (`recording_stop; recording_save "<path>"`; creates the parent dir), `reachable() -> bool`. False when the log is missing/unparseable or the send raises; never raises. `send` injectable for tests.

- [ ] **Step 1: Write failing tests**

```python
def test_read_port_and_token_takes_last_boot(tmp_path): ... two boots in the log → the second's values
def test_missing_log_is_unreachable(tmp_path):            # Review Focus 4
    c = SonicPiCommand(gui_log=tmp_path / "none.log"); assert not c.reachable() and c.run_code("x") is False
def test_run_code_sends_token_and_code(tmp_path): ... sent == [("/run-code", [token, "play 60"])]
def test_record_stop_creates_dir_and_saves(tmp_path):     # Review Focus 5
    ... path = tmp_path / "sets" / "x.wav"; c.record_stop(path); assert path.parent.is_dir() and 'recording_save' in sent[-1][1][1]
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement (`pythonosc.udp_client.SimpleUDPClient` to `127.0.0.1:<port>`). **Step 4:** PASS. **Step 5: Commit** `feat: Sonic Pi command client`.

---

### Task 5: Window: scenes bar, song browser, record

**Files:** Create `hybrid/songs.py`, `hybrid/ui/scenes.py`, `hybrid/ui/songs.py`; modify `hybrid/ui/window.py`; tests `tests/test_songs.py`, `tests/test_window.py`.

**Interfaces:**
- `list_songs(dirs: list[Path]) -> list[tuple[str, Path]]`: `*.rb` labelled by stem, `workspace_<n>.spi` labelled `Sonic Pi buffer <n>` (zero..nine → 0..9), sorted, skipping empty files. Default dirs: `sonicpi/`, `~/.sonic-pi/store/default/`, plus `songs_dirs` from `hybrid.toml` if present.
- `ScenesBar(QWidget)`: 8 `QPushButton`s; left-click → `recall(int)` signal; right-click → `save(int)`; double-click name → `rename(int, str)`; `set_scenes(dict)` updates labels (empty slot = dimmed `–`); `quantize` combo (`bar`/`phrase`) → `quantize_changed(str)`; `set_pending(bool)` blinks the bar's border while a recall waits.
- `SongsPanel(QWidget)`: `QListWidget`; double-click → `run(Path)`; buttons **Run**, **Stop all**, **● Record** (checkable; label shows the elapsed time); `set_current(song: str)` highlights; `set_status(str)` line for "Sonic Pi not reachable" / "saved ….wav".
- Window: scenes bar under the top bar; songs panel as a left column; wiring to `hub.recall_scene/save_scene/rename_scene`, `hub.scene_quantize`, `SonicPiCommand` (held by the window), record path `~/DJMusic/sets/<timestamp>.wav`.

- [ ] **Step 1: Write failing tests**

```python
def test_list_songs_labels_and_skips_empty(tmp_path): ...
def test_scenes_bar_signals(qapp): left click → recall(2); right click → save(2); set_scenes({2: {"name": "drop"}}) → button text "drop"
def test_window_scene_recall_reaches_hub(qapp): ...w.scenes.recall.emit(0) → hub.scheduler.pending has "scene"
def test_songs_panel_run_and_status(qapp): fake SonicPiCommand with reachable False → status text contains "not reachable"
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS; offscreen launch OK. **Step 5: Commit** `feat: scenes bar, song browser, set recording`.

---

### Task 6: README and end-to-end (at the rig, ~10 min)

- [ ] README: controls table (BEAT JUMP pads = scenes, hold to save), window sections, recording path. CLAUDE.md: `sonic_pi_cmd.py` line.
- [ ] E2E with the user: (a) song browser lists the demo and the Sonic Pi buffers; double-click the demo: it runs, the window highlights it; (b) mute two strips, switch deck 2 pads to BEAT JUMP, hold pad 1 for 1 s: button 1 shows "scene 1"; unmute everything, press pad 1: on the next bar the two strips mute again; (c) set quantize to "phrase", press Phrase start, recall a scene: it lands on the phrase; (d) right-click scene 2 in the window saves; rename it; relaunch the mixer: names and scenes persist (mix file); (e) Record for 20 s, stop: a .wav appears in `~/DJMusic/sets` and plays; (f) Stop all from the window stops Sonic Pi; the demo runs again from the browser.
- [ ] Commit `docs: M8`.

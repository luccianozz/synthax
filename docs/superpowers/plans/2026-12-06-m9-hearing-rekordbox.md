# M9 Hearing Rekordbox Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The mixer hears Rekordbox's output through a virtual loopback (BlackHole): real deck 1 level and clip light, a live deck 1 waveform with the Link beat grid drawn on it, and a spectrum behind the master EQ.

**Architecture:** An `AudioMonitor` reads BlackHole with `sounddevice` on its own callback thread into ring buffers; the hub reads a summary (`AudioFrame`) once per tick on the Qt thread and emits it. Rekordbox outputs to a macOS Multi-Output Device (DDJ-400 + BlackHole), so the DDJ-400 still gets its audio and BlackHole carries a copy. Sonic Pi keeps outputting to the DDJ-400 directly (no loop). First cut captures **Rekordbox only** (design M9, Claude's call): Sonic Pi's own meters stay estimates.

**Tech Stack:** as before + `sounddevice`/`numpy` (already installed), BlackHole 2ch (`brew install blackhole-2ch`).

**Spec:** `docs/superpowers/specs/2026-12-06-hybrid-mode-v2-design.md` (M9).

## Global Constraints

- Nothing in M9 may touch Sonic Pi's routing or `strip.rb`.
- Without BlackHole (not installed, not selected in Rekordbox, or unplugged mid-set) the mixer runs exactly as before: estimates, "CLIP (est.)", no waveform, a one-line note in the window. Never an exception from the audio thread.
- Rates: BlackHole 2ch runs at whatever the Multi-Output Device sets (44.1 or 48 kHz); the monitor reads the device's rate and never resamples.
- Levels: RMS over the last 50 ms per channel; peak over the last block; clip = peak ≥ 0.99.
- Spectrum: 32 bands, log-spaced 20 Hz–20 kHz, from a 2048-point FFT, smoothed (attack instant, release 0.8 per tick).
- Waveform: peak envelope at 30 Hz, last 64 bars at the current tempo (≈ 2 minutes at 126 BPM), drawn with bar lines every 4 beats and phrase lines every 16 from the hub's `PhraseCounter`.
- The experimental "Sonic Pi as FX unit on Rekordbox" (`live_audio` from BlackHole) is **not** in this plan (*Claude's call*: a separate milestone; it needs Sonic Pi inputs enabled and a second loopback to avoid feedback).
- Branch `m9-hearing-rekordbox` from `main`.

## Review Focus

1. **BlackHole absent** → `AudioMonitor.open()` returns False, the hub keeps estimates, the window says "no loopback (meters estimated)". Test in Task 1/2.
2. **Device disappears mid-set** (stream error callback / `read` raising) → monitor marks itself closed, hub falls back to estimates on the next tick, retries every 5 s. Test in Task 2.
3. **Callback overrun** (status flags) → blocks dropped, counters incremented, no raise. Test in Task 1.
4. **Rekordbox muted / deck 1 stopped** → flat waveform and −inf-safe meters (no log of zero). Test in Task 1.
5. **Rate 48 kHz vs 44.1 kHz** → band edges and the 50 ms window follow the device rate. Test in Task 1.

---

## File structure

```
hybrid/
  audio_monitor.py   # AudioMonitor, AudioFrame, band edges, process(block) (Task 1)
  hub.py             # audio=None param, audio signal, real levels/clip, retry (Task 2)
  ui/waveform.py     # WaveformWidget: envelope + beat grid (Task 3)
  ui/eq_curve.py     # set_spectrum(bands) drawn behind the curve (Task 3)
  ui/window.py       # wiring, loopback note (Task 3)
tests/test_audio_monitor.py, tests/test_hub.py, tests/test_ui_widgets.py
```

---

### Task 0: BlackHole and routing (at the Mac, ~10 min, user + Claude)

- [ ] **Step 1 (user):** `brew install blackhole-2ch` (password). Claude verifies with `python3 hybrid_check.py devices` → an input "BlackHole 2ch" appears.
- [ ] **Step 2 (user):** Audio MIDI Setup → "+" → Create Multi-Output Device → tick **DDJ-400 Audio Out** and **BlackHole 2ch**; set DDJ-400 as the primary (clock) device; name it "DDJ + loopback".
- [ ] **Step 3 (user):** Rekordbox → Preferences → Audio → Audio: choose **DDJ + loopback** (if Rekordbox only offers the DDJ-400 while the controller is connected, try the multi-output anyway; if it refuses, the fallback is recorded and M9 stops at "estimates stay").
- [ ] **Step 4 (Claude):** with a track playing on deck 1, `python3 - <<'EOF' … sounddevice.rec on "BlackHole 2ch" for 3 s → print RMS per channel` → RMS clearly above 0.01 and the user still hears the track on the DDJ-400 and the controller still works.
- [ ] **Step 5:** README spike row; commit `spike: M9 loopback routing`.

---

### Task 1: AudioMonitor

**Files:** Create `hybrid/audio_monitor.py`; test `tests/test_audio_monitor.py`.

**Interfaces:**
- `band_edges(rate: int, n: int = 32) -> list[float]` (log-spaced 20 Hz..min(20 kHz, rate/2)).
- `@dataclass AudioFrame(rms: tuple[float, float], peak: float, clip: bool, spectrum: list[float], envelope: list[float], rate: int, dropped: int)`.
- `class AudioMonitor: __init__(device_substring="BlackHole", envelope_hz=30, envelope_seconds=130)`; `open() -> bool` (finds the input device, opens `sounddevice.InputStream` with its default rate, `blocksize=1024`, callback=`self._cb`); `close()`; `alive: bool` (False after an error or stop); `process(block: np.ndarray, status=None)` (what the callback does; public for tests); `read() -> AudioFrame | None` (None when not alive); internals: numpy ring of the last 2048 samples per channel, envelope ring, smoothing state.

- [ ] **Step 1: Write failing tests**

```python
def test_band_edges_follow_rate():
    e44 = band_edges(44100); e48 = band_edges(48000)
    assert e44[0] == 20 and e44[-1] == 20000 and e48[-1] == 20000 and len(e44) == 33

def test_process_levels_and_clip():
    m = AudioMonitor(); m._start_fake(rate=48000)
    t = np.arange(4800) / 48000
    block = np.stack([0.5 * np.sin(2 * np.pi * 1000 * t)] * 2, axis=1).astype("float32")
    m.process(block); f = m.read()
    assert abs(f.rms[0] - 0.5 / math.sqrt(2)) < 0.02 and f.peak < 0.6 and not f.clip
    m.process(np.full((1024, 2), 0.995, dtype="float32")); assert m.read().clip

def test_silence_is_safe():                       # Review Focus 4
    m = AudioMonitor(); m._start_fake(rate=44100)
    m.process(np.zeros((2048, 2), dtype="float32")); f = m.read()
    assert f.rms == (0.0, 0.0) and all(v == 0 for v in f.spectrum) and f.envelope[-1] == 0

def test_spectrum_peaks_in_the_right_band():
    m = AudioMonitor(); m._start_fake(rate=48000)
    t = np.arange(4096) / 48000; block = np.stack([np.sin(2 * np.pi * 1000 * t)] * 2, axis=1).astype("float32")
    m.process(block); bands = m.read().spectrum
    edges = band_edges(48000); i = max(range(32), key=lambda k: bands[k])
    assert edges[i] <= 1000 <= edges[i + 1]

def test_overrun_status_counts_and_never_raises():    # Review Focus 3
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(np.zeros((1024, 2), dtype="float32"), status="input overflow")
    assert m.read().dropped == 1

def test_open_without_device_returns_false(monkeypatch):   # Review Focus 1
    monkeypatch.setattr("sounddevice.query_devices", lambda: [])
    m = AudioMonitor(); assert m.open() is False and m.alive is False and m.read() is None

def test_envelope_length_is_time_based():
    m = AudioMonitor(envelope_hz=30, envelope_seconds=2); m._start_fake(rate=48000)
    for _ in range(100): m.process(np.zeros((1600, 2), dtype="float32"))   # 100 × 33 ms
    assert len(m.read().envelope) == 60
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement (`_start_fake(rate)` sets up rings without a stream; `_cb(indata, frames, time, status)` → `process(indata.copy(), status)`; stream `finished_callback` sets `alive=False`). **Step 4:** PASS. **Step 5: Commit** `feat: audio monitor over BlackHole`.

---

### Task 2: Hub integration

**Files:** modify `hybrid/hub.py`, `hybrid/__main__.py`; test `tests/test_hub.py`.

**Interfaces:**
- `Hub(..., audio=None)`; signal `audio(object)` (AudioFrame or None); `levels` dict gains `"deck1"` (max of rms) and `real_master: bool`; `clip` uses the monitor's clip when alive, the estimate otherwise; `tick` retries `audio.open()` every 5 s while not alive; `hub.loopback: bool` property.
- `__main__`: `audio=AudioMonitor()`; `open()` attempted at start, failure logged once.

- [ ] **Step 1: Write failing tests**

```python
def test_real_levels_when_audio_alive(hub):
    class Fake: alive = True; opens = 0
        def open(self): self.opens += 1; return True
        def read(self): return AudioFrame(rms=(0.3, 0.4), peak=0.5, clip=False, spectrum=[0]*32, envelope=[0.1], rate=48000, dropped=0)
    hub.audio = Fake(); got = []; hub.levels.connect(got.append); hub.tick()
    assert got[-1]["deck1"] == 0.4 and hub.loopback

def test_audio_dies_falls_back_and_retries(hub):            # Review Focus 2
    class Fake: alive = False; opens = 0
        def open(self): self.opens += 1; return False
        def read(self): return None
    hub.audio = Fake(); hub._last_audio_try = -10; hub.tick(); hub.tick()
    assert Fake.opens == 1 and not hub.loopback            # one try per 5 s
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5: Commit** `feat: hub reads the loopback`.

---

### Task 3: Window: waveform, spectrum, real meter

**Files:** Create `hybrid/ui/waveform.py`; modify `hybrid/ui/eq_curve.py`, `hybrid/ui/strip.py` (master meter/clip label), `hybrid/ui/window.py`; tests `tests/test_ui_widgets.py`, `tests/test_window.py`.

**Interfaces:**
- `WaveformWidget(QWidget)`: `set_envelope(values: list[float], beats_per_point: float)`, `set_grid(bar_phase: float, phrase_start_bar: int)`; draws the envelope right-aligned (newest at the right edge), bar lines every 4 beats, phrase lines every 16, the current beat at the right edge. `beats_per_point = bpm / 60 / envelope_hz`.
- `EqCurveWidget.set_spectrum(bands: list[float] | None)`: 32 translucent bars behind the curve.
- `MasterStripWidget.set_clip(on, estimated=True)`: label "CLIP" vs "CLIP (est.)"; `set_level(v, real=False)`.
- Window: waveform under the Deck 1 panel (full width of the body row, 70 px high); top bar note "no loopback (meters estimated)" when `hub.loopback` is False; spectrum only on the master curve.

- [ ] **Step 1: Write failing tests**

```python
def test_waveform_widget_smoke(qapp): w = WaveformWidget(); w.set_envelope([0.1, 0.5, 0.2], 0.07); w.set_grid(0.25, 0); w.resize(300, 70); w.repaint()
def test_eq_curve_spectrum_is_optional(qapp): w = EqCurveWidget(); w.set_spectrum([0.5]*32); w.set_spectrum(None); w.repaint()
def test_master_clip_label_real_vs_estimated(qapp): m = MasterStripWidget(); m.set_clip(True, estimated=False); assert m.clip_label.text().endswith("CLIP</b>"); m.set_clip(True); assert "est." in m.clip_label.text()
def test_window_loopback_note(qapp): hub, w, _ = make(qapp); assert "no loopback" in w.top.loopback.text()
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS; offscreen launch OK. **Step 5: Commit** `feat: deck 1 waveform with beat grid, spectrum, real master meter`.

---

### Task 4: README, CLAUDE.md and end-to-end (at the rig, ~10 min)

- [ ] README: "Hearing Rekordbox" setup (BlackHole, Multi-Output Device, Rekordbox audio preference), what's real vs estimated now. CLAUDE.md: architecture line for `audio_monitor.py`.
- [ ] E2E with the user: (a) with Rekordbox playing, the waveform scrolls and the bar lines sit on the kicks; (b) deck 1 fader down → waveform and meter drop; (c) a loud passage → "CLIP" (no "est."); (d) the spectrum behind the master curve moves with the music; (e) switch Rekordbox's audio back to the plain DDJ-400 → within 5 s the window says "no loopback (meters estimated)" and keeps working; switch back → waveform returns.
- [ ] Commit `docs: M9`.

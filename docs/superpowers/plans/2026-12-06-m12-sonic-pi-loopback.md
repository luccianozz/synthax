# M12 Sonic Pi into the loopback Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sonic Pi's post-fader mix reaches the hub's loopback on its own stereo pair, so the master meter, CLIP, the master-EQ spectrum and a new MIX clip are real while deck 1 stays separate.

**Architecture:** BlackHole 16ch replaces 2ch as the Mac's default output (Rekordbox lands on channels 1-2); Sonic Pi outputs to an aggregate "Sonic Pi Out" (DDJ-400 ch 1-4 + BlackHole 5-20) and each strip's chain gets one outermost `sound_out_stereo output: 7` node (= BlackHole 3-4). `AudioMonitor` reads 4 channels as two pairs and sums them sample-wise for MIX clip; the hub swaps estimates for real values while Sonic Pi is playing; the window shows the real master clip, Sonic Pi's spectrum and a MIX light.

**Tech Stack:** Python 3.11, PySide6, sounddevice/numpy, python-osc; Sonic Pi 5 Ruby (`sonicpi/strip.rb`, Ruby checks in `tests/ruby/strip_check.rb`); macOS Core Audio (BlackHole, Audio MIDI Setup aggregate).

**Spec:** `docs/superpowers/specs/2026-12-06-m12-sonic-pi-loopback-design.md`

## Global Constraints

- `fx_sound_out_stereo`: copy = in × `pre_amp` × `pre_mix`, pass-through = in × `pre_amp` × `amp`. The loopback node is outermost (prepended to `__mix_base_specs`, before `:m_level`), `pre_mix: 1`, `amp` default 1, and exists only when `$__mix_loop_out` is set.
- The sounddevice callback thread only writes rings; `read()` on the Qt thread does the math. Nothing raises in a live_loop (`__mix_guard`).
- Degrades: 2-channel BlackHole, or no Sonic Pi pair → exactly M9; no loopback → estimates. The monitor keeps the 5 s reopen retry.
- Rekordbox stays on the plain DDJ-400 with PC MASTER OUT; the aggregate is Sonic Pi's only. No new Python dependencies; mix file schema unchanged.
- "Sonic Pi silent" and the fall-back from real to estimated master values apply only while a `/hub/hit` arrived in the last 3 s (`HIT_RECENT_SECONDS = 3.0`).
- Commit trailer: `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.

## Review Focus

1. A 3-channel or odd-channel device (an aggregate reported with 3 inputs): `process()` must fold what it gets and never index past the block's width (Task 2 `test_three_channels_give_deck1_only`).
2. Sonic Pi playing but the loopback pair dead (device vanished mid-set): the master meter must fall back to the estimate, never freeze at the last real value (Task 3 `test_master_falls_back_when_frame_missing`).
3. A frame with the sonic side present but silent while hits arrive: the note says "Sonic Pi silent" and the master clip goes back to estimated; without hits, no note and the estimate is 0 (Task 3 `test_sonic_silent_only_counts_while_hits_arrive`, Task 4 `test_window_sonic_notes`).
4. `$__mix_loop_out` set but Sonic Pi booted with 4 outputs (toml edited, Sonic Pi not restarted): the node addresses bus 7; nothing must raise and the speakers must still play (Task 1 live step; Task 5 docs "restart Sonic Pi").
5. The MIX clip must never light from a single side's clip alone when the other side is silent and `DECK1_MIX_GAIN < 1` would not (Task 2 `test_mix_clip_sums_pairs` covers the sum; the per-side `clip` flags stay separate).

---

### Task 1: Install, aggregate and spike (with the user at the rig)

**Files:**
- Create: `spike/m12_loop_out.py`
- Modify: `README.md` (Results table rows), `~/.sonic-pi/config/v5-audio-settings.toml` (user's machine, not in the repo), `~/.sonic-pi/config/init.rb` (one line, see Task 5 for the final shape)

**Interfaces:**
- Produces: go/no-go on approach A; `DECK1_MIX_GAIN` value (float, default 1.0) for Task 2; whether the "Sonic Pi Laptop" switch (Task 5, conditional) is needed.

- [ ] **Step 1: Install.** User (numbered, one action each): `brew install blackhole-16ch`; `sudo killall coreaudiod`; System Settings → Sound → Output → **BlackHole 16ch**; Audio MIDI Setup → "+" → Create Aggregate Device → name **Sonic Pi Out**, tick **DDJ-400 Audio Out** first, then **BlackHole 16ch**, Drift Correction on BlackHole 16ch only, clock source DDJ-400; delete "rekordbox Aggregate Device". Verify: `python3 hybrid_check.py devices` lists "Sonic Pi Out (8+ out)" and "BlackHole 16ch (16 out)".

- [ ] **Step 2: Sonic Pi config.** Edit `~/.sonic-pi/config/v5-audio-settings.toml`: `sound_card_name = "Sonic Pi Out"`, `num_outputs = 8`. Restart Sonic Pi, Link on. Sonic Pi's log (`~/.sonic-pi/log/scsynth.log`) shows the device and 8 outputs.

- [ ] **Step 3: Write `spike/m12_loop_out.py`.** Sends via `SonicPiCommand().run_code` the Ruby `with_fx :sound_out_stereo, output: 7, pre_mix: 1 do play 60, sustain: 4, release: 0.5 end` (and a second run with `output: 1` as control), opens `sd.InputStream` on the device whose name contains "BlackHole 16ch" with `channels=4`, records 5 s, prints per-channel peak. Pass: tone peak > 0.05 on channels 3-4 only (< 0.01 on 1-2 while Rekordbox is paused); user confirms the tone is clean on the DDJ-400 speakers and the headphone cue (`output: 3` third run) still works; Rekordbox plays normally.

- [ ] **Step 4: Measure `DECK1_MIX_GAIN`.** Rekordbox deck 1 playing, its master at the DDJ's clip point (the DDJ-400 MASTER LEVEL meter at red): `python3 spike/m12_loop_out.py --measure` prints pair 0's peak over 5 s. `DECK1_MIX_GAIN = 1.0 / peak` rounded to 2 decimals (1.0 if peak within 0.95-1.0). Record in README results.

- [ ] **Step 5: No-controller check.** Unplug the DDJ-400, restart Sonic Pi, Run `play 60` and the spike's tone: does Sonic Pi boot on "Sonic Pi Out", play on the Mac speakers, and does the tone still land on BlackHole 3-4? Record the answer (decides Task 5's conditional step). Replug, restart Sonic Pi, Link on.

- [ ] **Step 6: Commit** (README rows "M12 spike: Sonic Pi loopback", "M12 deck 1 mix gain", "M12 without the DDJ-400").

```bash
git add spike/m12_loop_out.py README.md
git commit -m "spike: M12 Sonic Pi into BlackHole 16ch via the Sonic Pi Out aggregate"
```

If Step 3 fails (distortion, tone on 1-2, DDJ dropouts): stop, report, the milestone falls back to approach B (summed 2ch) and this plan is rewritten.

---

### Task 2: AudioMonitor: two pairs and the MIX sum

**Files:**
- Modify: `hybrid/audio_monitor.py` (`AudioFrame`, `AudioMonitor.__init__/open/_start_fake/process/read`)
- Test: `tests/test_audio_monitor.py`

**Interfaces:**
- Produces: `SideFrame` dataclass (`rms: tuple, peak: float, clip: bool, spectrum: list, silent: bool`); `AudioFrame.sonic: SideFrame | None = None`, `AudioFrame.mix_clip: bool = False`; `DECK1_MIX_GAIN: float` (from Task 1) in `audio_monitor.py`; `AudioMonitor.open()` picks the BlackHole device with the most input channels and requests `min(4, max_input_channels)`; `process(block)` accepts 1-4 channels.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_audio_monitor.py`; `tone4(f_left_pair, f_right_pair, rate, n, amp0, amp1)` helper stacks two stereo tones into a (n, 4) block):

```python
def test_four_channels_give_two_pairs():
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(tone4(1000, 200, 48000, 4800, amp0=0.5, amp1=0.25))
    f = m.read()
    assert abs(f.rms[0] - 0.5 / math.sqrt(2)) < 0.02                 # pair 0 as before
    assert abs(f.sonic.rms[0] - 0.25 / math.sqrt(2)) < 0.02 and not f.sonic.clip and not f.sonic.silent
    assert f.sonic.spectrum[band_of(200, 48000)] > max(f.sonic.spectrum[band_of(1000, 48000):])   # pair 1's own spectrum

def test_two_channels_give_no_sonic():
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(tone(1000, 48000, 4800))
    assert m.read().sonic is None and m.read().mix_clip is False

def test_three_channels_give_deck1_only():                      # Review Focus 1
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(np.ones((1024, 3), dtype="float32") * 0.3)
    assert m.read().sonic is None

def test_sonic_clip_and_silence_are_per_side():
    t = [0.0]; m = AudioMonitor(clock=lambda: t[0]); m._start_fake(rate=48000)
    block = np.zeros((2048, 4), dtype="float32"); block[:, 2:] = 0.995
    m.process(block)
    f = m.read()
    assert f.sonic.clip and not f.clip and f.sonic.silent is False
    for i in range(10):
        t[0] = 0.4 * (i + 1); m.process(np.zeros((2048, 4), dtype="float32"))
    assert m.read().sonic.silent is True

def test_mix_clip_sums_pairs():                                    # Review Focus 5
    m = AudioMonitor(); m._start_fake(rate=48000)
    block = np.full((1024, 4), 0.6, dtype="float32")              # neither side clips, the sum does
    m.process(block)
    f = m.read()
    assert f.mix_clip and not f.clip and not f.sonic.clip
    m.process(np.full((1024, 4), 0.3, dtype="float32"))
    assert m.read().mix_clip is False
```

`band_of(freq, rate)` = index of the band whose edges contain `freq` (use `band_edges`).

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m pytest tests/test_audio_monitor.py -q`
Expected: FAIL (`AudioFrame` has no `sonic`; `tone4` helper added by you passes a 4-column block that today is cut to 2).

- [ ] **Step 3: Implement**

- `SideFrame` dataclass; `AudioFrame` gains `sonic: SideFrame | None = None`, `mix_clip: bool = False` (defaults keep every existing constructor call valid).
- `DECK1_MIX_GAIN = 1.0` with a comment carrying Task 1's measurement.
- `open()`: `idx` = the "BlackHole" input device with the largest `max_input_channels`; `channels=min(4, ...)`.
- `process()`: keep today's code for `block[:, :2]`; when `block.shape[1] >= 4`, also fold `block[:, 2:4]` into a second ring/peak/last-nonzero set, and `mix_peak = max(abs(block[:, :2] * DECK1_MIX_GAIN + block[:, 2:4]))` kept until read like `_peak`. 3 channels → treat as 2.
- `read()`: build `sonic` (rms over the same window, spectrum via the same FFT code factored into a helper `_spectrum(ring) -> np.ndarray` with its own release state per side, `clip = peak1 >= CLIP_PEAK`, `silent` via pair 1's `_last_nonzero_t`) when the second ring exists; `mix_clip = mix_peak >= CLIP_PEAK`.

- [ ] **Step 4: Run to verify they pass**

Run: `python3 -m pytest tests/test_audio_monitor.py -q`
Expected: PASS, all (existing tests untouched).

- [ ] **Step 5: Commit**

```bash
git add hybrid/audio_monitor.py tests/test_audio_monitor.py
git commit -m "feat(m12): loopback monitor reads Sonic Pi's pair and the MIX sum"
```

---

### Task 3: Hub: real master values while Sonic Pi plays

**Files:**
- Modify: `hybrid/hub.py` (`clip` signal, `/hub/hit`, `tick`)
- Test: `tests/test_hub.py`

**Interfaces:**
- Consumes: `AudioFrame.sonic`, `AudioFrame.mix_clip` (Task 2).
- Produces: `Hub.clip = Signal(bool, bool)` (on, estimated); `levels` dict gains `"mix_clip": bool`, `"master_real": bool` and `"sonic_playing": bool`; `Hub.sonic_playing() -> bool` (a hit within `HIT_RECENT_SECONDS = 3.0`); `Hub._last_hit_t: float`.

- [ ] **Step 1: Write the failing tests** (append; reuse `_frame` and add `sonic=` / `mix_clip=` kwargs to it: `_frame(..., sonic=None, mix_clip=False)` building `SideFrame` when `sonic` is a dict):

```python
def _hub_with_frame(hub, frame):
    class Fake:
        alive = True
        def open(self): return True
        def read(self): return frame
        def close(self): pass
    hub.audio = Fake()

def test_master_real_while_sonic_plays(hub):
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.handle_osc("/hub/hit", ["kick", 0.2])                        # estimate would be 0.16
    _hub_with_frame(hub, _frame(sonic=dict(rms=(0.7, 0.6), peak=0.7, clip=False, silent=False)))
    got, clips = [], []
    hub.levels.connect(got.append); hub.clip.connect(lambda on, est: clips.append((on, est)))
    hub.tick()
    assert got[-1]["master"] == 0.7 and got[-1]["master_real"] is True and clips[-1] == (False, False)

def test_master_clip_real(hub):
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/hit", ["kick", 0.1])
    _hub_with_frame(hub, _frame(sonic=dict(rms=(0.9, 0.9), peak=0.995, clip=True, silent=False), mix_clip=True))
    clips, got = [], []
    hub.clip.connect(lambda on, est: clips.append((on, est))); hub.levels.connect(got.append)
    hub.tick()
    assert clips[-1] == (True, False) and got[-1]["mix_clip"] is True

def test_master_falls_back_when_frame_missing(hub):                # Review Focus 2
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/hit", ["kick", 0.5])
    _hub_with_frame(hub, _frame(sonic=dict(rms=(0.7, 0.6), peak=0.7, clip=False, silent=False)))
    hub.tick()
    hub.audio.alive = False                                           # device vanished
    got, clips = [], []
    hub.levels.connect(got.append); hub.clip.connect(lambda on, est: clips.append((on, est)))
    hub.tick()
    assert 0 < got[-1]["master"] < 0.7 and got[-1]["master_real"] is False and clips[-1][1] is True

def test_sonic_silent_only_counts_while_hits_arrive(hub):         # Review Focus 3
    _hub_with_frame(hub, _frame(sonic=dict(rms=(0.0, 0.0), peak=0.0, clip=False, silent=True)))
    got = []; hub.levels.connect(got.append)
    hub.tick()
    assert hub.sonic_playing() is False and got[-1]["master_real"] is False and got[-1]["master"] == 0
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/hit", ["kick", 0.5])
    hub.tick()
    assert hub.sonic_playing() is True and got[-1]["master_real"] is False      # silent pair + hits: estimate shown

def test_frame_without_sonic_keeps_m9_behaviour(hub):
    _hub_with_frame(hub, _frame())
    got, clips = [], []
    hub.levels.connect(got.append); hub.clip.connect(lambda on, est: clips.append((on, est)))
    hub.tick()
    assert got[-1]["deck1"] == 0.4 and got[-1]["master_real"] is False and clips[-1][1] is True
```

Update the existing `test_clip_comes_from_the_loopback_when_alive` and any `hub.clip.connect` users for the 2-argument signal.

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m pytest tests/test_hub.py -q`
Expected: FAIL (`_frame() got an unexpected keyword 'sonic'`, signal arity, `sonic_playing` missing).

- [ ] **Step 3: Implement**

- `clip = Signal(bool, bool)`; `HIT_RECENT_SECONDS = 3.0`; `self._last_hit_t = 0.0` set in `/hub/hit`; `sonic_playing()`.
- `tick()`: `real = frame and frame.sonic and not frame.sonic.silent`; `out["master"] = max(frame.sonic.rms)` if `real` else the estimate; `out["master_real"] = bool(real)`; `last_clip = frame.sonic.clip` if `real` else `estimate > 1.0`; `self.clip.emit(self.last_clip, not real)`; `out["mix_clip"] = bool(frame and frame.mix_clip)` held `CLIP_HOLD_SECONDS` like `deck1_clip`. The "Sonic Pi silent" condition itself is the window's (Task 4) from `frame.sonic.silent` and `levels["sonic_playing"]`: add `out["sonic_playing"] = self.sonic_playing()`.

- [ ] **Step 4: Run to verify they pass**

Run: `python3 -m pytest -q`
Expected: all pass (window tests may need the 2-argument `set_clip`, see Task 4; if `test_window.py` fails only on the signal arity, fix the connect in `window.py` here: `hub.clip.connect(self.master.set_clip)` already accepts `(on, estimated)`).

- [ ] **Step 5: Commit**

```bash
git add hybrid/hub.py tests/test_hub.py hybrid/ui/window.py
git commit -m "feat(m12): real master level and clip from Sonic Pi's loopback pair"
```

---

### Task 4: Window: Sonic Pi spectrum, MIX light, per-side notes

**Files:**
- Modify: `hybrid/ui/window.py` (`TopBar`, `_audio`, `_levels`)
- Test: `tests/test_window.py`

**Interfaces:**
- Consumes: `levels["mix_clip"]`, `levels["sonic_playing"]`, `levels["master_real"]`, `AudioFrame.sonic` (Tasks 2-3).
- Produces: `TopBar.mix_clip: QLabel` (text `<b style='color:#e53935'>MIX CLIP</b>` when on, else `""`); loopback note strings exactly: `"no loopback (meters estimated)"`, `"deck 1 silent: check PC MASTER OUT and the Mac's output device"`, `"Sonic Pi silent: check Sonic Pi Out and $__mix_loop_out"`, joined with `" · "` when both, `""` when none.

- [ ] **Step 1: Write the failing tests** (append; `sframe(sonic=None, silent=False)` helper builds an `AudioFrame` with a `SideFrame` of `spectrum=[0.9] * 32` when `sonic` is given):

```python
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
    w._levels({"master": 0.0, "sonic_playing": True})
    hub.audio_frame.emit(frame)
    assert w.top.loopback.text() == "Sonic Pi silent: check Sonic Pi Out and $__mix_loop_out"
    both = AudioFrame(rms=(0.0, 0.0), peak=0.0, clip=False, spectrum=[0.0] * 32, envelope=[0.0], bands=[(0, 0, 0)], rate=48000, dropped=0, silent=True, sonic=silent_sonic)
    hub.audio_frame.emit(both)
    assert w.top.loopback.text() == "deck 1 silent: check PC MASTER OUT and the Mac's output device · Sonic Pi silent: check Sonic Pi Out and $__mix_loop_out"
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m pytest tests/test_window.py -q`
Expected: FAIL (`mix_clip` missing; spectrum is deck 1's).

- [ ] **Step 3: Implement**

- `TopBar.mix_clip = QLabel("")` in `row2` after `loopback`.
- `_levels`: `self.top.mix_clip.setText(...)` from `levels.get("mix_clip")`; remember `self._sonic_playing = levels.get("sonic_playing", False)`.
- `_audio`: note built from the three strings (deck 1 part as today; Sonic Pi part when `frame.sonic and frame.sonic.silent and self._sonic_playing`); spectrum `frame.sonic.spectrum if frame.sonic and not frame.sonic.silent else frame.spectrum`; waveform unchanged.
- Keep `test_window_fits_a_laptop_screen_with_everything_open` green (the label sits in the existing second row).

- [ ] **Step 4: Run to verify they pass**

Run: `python3 -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add hybrid/ui/window.py tests/test_window.py
git commit -m "feat(m12): Sonic Pi spectrum, MIX clip light and per-side loopback notes"
```

---

### Task 5: Sonic Pi side, config switch, docs, end to end

**Files:**
- Modify: `sonicpi/strip.rb` (`__mix_base_specs`, globals), `tests/ruby/strip_check.rb`, `README.md`, `CLAUDE.md`, `~/.sonic-pi/config/init.rb` (user's machine), `hybrid/sonic_pi_cmd.py` only if the switch is needed
- Create (conditional on Task 1 Step 5): `hybrid/sonic_pi_audio.py`, `tests/test_sonic_pi_audio.py`

**Interfaces:**
- Produces: `$__mix_loop_out: Integer | nil` (read by `__mix_base_specs`); `__mix_loop_out_for(sound_card_name: String) -> Integer | nil` in `strip.rb` (`"Sonic Pi Out"` → 7, `"Sonic Pi Laptop"` → 3, else nil); init.rb line `$__mix_loop_out = __mix_loop_out_for(File.read(File.expand_path("~/.sonic-pi/config/v5-audio-settings.toml"))[/^sound_card_name\s*=\s*"([^"]*)"/, 1].to_s)`.
- Conditional: `python3 -m hybrid.sonic_pi_audio ddj|laptop` rewrites `sound_card_name` and `num_outputs` in the toml (`ddj` → `"Sonic Pi Out"`, 8; `laptop` → `"Sonic Pi Laptop"`, 4) and prints "restart Sonic Pi".

- [ ] **Step 1: Write the failing Ruby checks** (append to `strip_check.rb`):

```ruby
# ===== M12 loopback copy =====
$__mix_loop_out = nil
raise "no loop node without the global" if __mix_base_specs(:kick).any? { |k, _, _| k == :loop_out }
$__mix_loop_out = 7
specs = __mix_base_specs(:kick)
raise "loop node outermost: #{specs[0].inspect}" unless specs[0] == [:loop_out, :sound_out_stereo, { output: 7, pre_mix: 1 }]
raise "level still right after it" unless specs[1][0] == :m_level
raise "loop out from device name" unless __mix_loop_out_for("Sonic Pi Out") == 7 && __mix_loop_out_for("Sonic Pi Laptop") == 3 && __mix_loop_out_for("DDJ-400 Audio Out").nil?
$__mix_loop_out = nil
puts "m12 ok"
```

- [ ] **Step 2: Run to verify it fails**

Run: `python3 -m pytest tests/test_strip_rb.py -q`
Expected: FAIL at "loop node outermost".

- [ ] **Step 3: Implement in `strip.rb`**: `$__mix_loop_out ||= nil`; `__mix_loop_out_for`; `__mix_base_specs` returns `[[:loop_out, :sound_out_stereo, { output: $__mix_loop_out, pre_mix: 1 }]] + specs` when `$__mix_loop_out`. The node is controlled by nothing (fixed `pre_mix: 1`).

- [ ] **Step 4: Run to verify it passes**

Run: `python3 -m pytest tests/test_strip_rb.py -q`
Expected: PASS with "m12 ok".

- [ ] **Step 5: init.rb.** Add after the `run_file` line the `$__mix_loop_out = __mix_loop_out_for(...)` line from Interfaces (the user's file; show it in README too). Note: `run_file` runs in parallel, so the line must come from a `sleep 1` after it or be evaluated lazily: use `in_thread { sleep 2; $__mix_loop_out = ... }` in init.rb (strips registered later than 2 s after boot see it).

- [ ] **Step 6 (only if Task 1 Step 5 showed Sonic Pi does not work on the aggregate without the DDJ-400):** `tests/test_sonic_pi_audio.py::test_switch_rewrites_toml(tmp_path)` (writes a toml with the two keys, runs `switch(path, "laptop")`, asserts `sound_card_name = "Sonic Pi Laptop"` and `num_outputs = 4`, then `"ddj"` → `"Sonic Pi Out"`, 8; other lines untouched) → RED → implement `hybrid/sonic_pi_audio.py` with `switch(path: Path, mode: str) -> None` and `__main__` → GREEN. User creates the "Sonic Pi Laptop" aggregate (MacBook Pro Speakers first, BlackHole 16ch second).

- [ ] **Step 7: Docs.** README: the M9 section gets a "Sonic Pi too (M12)" subsection: install steps (16ch, default output, the aggregate, deleting the M9 leftover), the toml lines, the init.rb line, "restart Sonic Pi and switch Link on", what becomes real (master meter, CLIP, spectrum, MIX light) and what stays estimated (per strip), the no-controller mode (either "works as is" or the switch command, per Task 1 Step 5); the "Without the DDJ-400" bullet updated. CLAUDE.md: Loopback bullet gains the two pairs, `SideFrame`, `mix_clip`, `$__mix_loop_out`, and a pitfall line: "`sound_out_stereo output:` above `num_outputs` writes to an internal bus: gate on `$__mix_loop_out`; `run_file` in init.rb runs in parallel, set globals in `in_thread { sleep 2; … }`".

- [ ] **Step 8: End to end with the user** (numbered, one action each): Sonic Pi restarted on "Sonic Pi Out" with the init.rb line, Link on; relaunch the mixer. (a) Run `demo_deep_minimal.rb`: master meter moves with the music and follows the deck 2 fader to zero (meter at 0 when the fader is down, CLIP label reads "CLIP" not "CLIP (est.)"); (b) push Sonic Pi's master EQ low shelf up fully: CLIP lights red on kicks, deck 1's CLIP does not; (c) deck 1 loud + Sonic Pi loud: MIX CLIP lights, each side's own may not; (d) Stop: within 3 s the note stays empty (idle, not a fault) and the master meter drops to 0; (e) speakers and headphone cue sound as before, Rekordbox unaffected; (f) set the Mac output to the speakers, relaunch the mixer: "no loopback" note, everything estimated as before. Record outcomes in README results.

- [ ] **Step 9: Run the suite, commit**

Run: `python3 -m pytest -q`
Expected: all pass.

```bash
git add sonicpi/strip.rb tests/ruby/strip_check.rb README.md CLAUDE.md hybrid/sonic_pi_audio.py tests/test_sonic_pi_audio.py
git commit -m "feat(m12): loopback copy per strip, config-derived loop out, docs"
```

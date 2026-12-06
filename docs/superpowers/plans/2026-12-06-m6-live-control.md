# M6 Live Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deck 2 of the DDJ-400 becomes a real deck for Sonic Pi: lights that tell the truth, a tempo slider, quantized on/off, crossfader, a beat FX section, Sonic Pi errors in the window, and a hub that recovers its strips after a restart.

**Architecture:** Everything stays in v1's shape: the hub (Qt thread) owns state and all hardware I/O; it now also writes LEDs to the DDJ-400's MIDI output and sets the Link tempo. Quantized changes are timed by the hub (a single-shot timer at the Link beat) and sent as ordinary `/mix/strip` messages, so `strip.rb` needs no beat math. New master fields (crossfader, beat FX) ride on `/mix/master` with the existing KEEP semantics.

**Tech Stack:** as v1 (Python 3.11, PySide6, mido, python-osc, LinkPython-extern, pytest; Sonic Pi 5 Ruby).

**Spec:** `docs/superpowers/specs/2026-12-06-hybrid-mode-v2-design.md` (M6 section) on top of `docs/superpowers/specs/2026-12-05-hybrid-mode-design.md`.

## Global Constraints

- v1's constraints hold (CLAUDE.md): one state on the Qt thread, OSC in arrival order, 20 Hz coalescing, KEEP for unknown master fields, `127.0.0.1`, nothing kills a Sonic Pi live_loop.
- Rekordbox also drives DDJ-400 LEDs; deck 2 stays empty. LED writes are re-asserted every **2 s**.
- Tempo slider range **±8 %** around a centre tempo = Link tempo when the hub starts; soft takeover applies.
- Quantize: pad = **next beat**, SHIFT+pad = **next bar** (Link quantum 4). Timed by the hub: fire at `time_at_beat(target) - HIT_OFFSET_BEATS worth of seconds`, i.e. the same calibration constant as hits, in the other direction.
- Crossfader: constant-power, deck 2 side: `gain = sin(x * pi/2)`, x = 0 (left) .. 1 (right). Rekordbox's crossfader curve is not readable.
- Master FX types: `echo`, `lpf`, `hpf`, `reverb`, all four nodes always in the chain, selected by wet amount. Echo `phase` is in beats (Sonic Pi), so it follows Link. Beat lengths cycle 1/4, 1/2, 1, 2, 4. The hub acts only with CH SELECT on 2 when the switch is readable.
- Sonic Pi error source: `~/.sonic-pi/log/spider.log`, lines containing `[ruby-error] Exception`.
- Milestone branch `m6-live-control` from `main`.

## Review Focus

1. **No Link peers / Link not enabled** when a pad is pressed → the change applies immediately, never waits forever. Test in Task 5.
2. **SHIFT release never seen** (pressed while the hub was down, or MIDI dropped) → SHIFT state cannot stick: it is only true while a press is held *and seen*; a pad with stale shift just quantizes to the bar, never blocks. Test in Task 1.
3. **Tempo slider far from centre at hub start** → no tempo jump: soft takeover holds until the slider passes the centre value. Test in Task 4.
4. **Rekordbox re-lights or darkens deck 2 LEDs** (it does on track load/unload and on CUE) → within 2 s the hub re-asserts them. Test in Task 2.
5. **spider.log missing, rotated or truncated** (Sonic Pi restarted) → the poller never raises and restarts from the new file. Test in Task 7.

---

## File structure

```
hybrid/
  midi_map.py     # + TEMPO/SHIFT/XF/FX constants, Action kinds, shift tracking (Task 1)
  leds.py         # LedWriter: pads + CUE to DDJ-400 MIDI out (Task 2)
  link_clock.py   # + set_tempo, time_at_beat, now_micros (Task 3)
  state.py        # + MasterState: xf, fx_type, fx_on, fx_mix, fx_beats (Task 4/6)
  osc_proto.py    # + /mix/master extended fields, /mix/hello, /hub/* unchanged (Task 4/6/8)
  quantize.py     # next_beat/next_bar + Scheduler (Task 5)
  sonic_pi_log.py # SonicPiLog poller (Task 7)
  hub.py          # wiring for all of the above (Tasks 2-8)
  ui/window.py    # tempo centre, FX section, errors, pending blink (Task 9)
  ui/strip.py     # pending state on StripWidget (Task 9)
sonicpi/strip.rb  # xf, master fx slot, hello/re-register (Tasks 4/6/8)
spike/m6_leds.py  # throwaway LED test (Task 0)
tests/...
```

---

### Task 0: Capture MIDI and test LEDs (at the rig, ~5 min)

**Files:**
- Create: `spike/m6_leds.py`
- Modify: `README.md` (Spike table: M6 row)

- [ ] **Step 1: Capture.** `python3 hybrid_check.py midi --seconds 60 --log spike/midi_m6.csv --quiet`. User: deck 2 tempo slider full travel; hold and release SHIFT (deck 2) twice; crossfader full travel; BEAT FX: CH SELECT switch to 1, 2, MASTER, back to 2 (does it send anything?); FX ON twice; level/depth knob sweep; BEAT < and BEAT > twice each; LOOP IN, LOOP OUT, 4-BEAT once; then switch deck 2's pad mode to BEAT JUMP and press pads 1-8 (notes for M8 scenes), and back to HOT CUE. Record channel/CC/note for each; note which slider direction gives 127 (DDJ-400 convention: slider **down** = faster).
- [ ] **Step 2: LED test.** `spike/m6_leds.py` opens the `DDJ-400` output with mido and, for pad notes 0-7 on channel 10 and CUE note 84 on channel 2, sends `note_on velocity=127` then after 1 s `velocity=0`, then tries velocities 1..127 in steps on pad 1 for colours. User reports which messages light which pad/colour and whether Rekordbox turns them off again (watch 10 s). If Rekordbox clears them on its own, record how often.
- [ ] **Step 3:** Record results in README's spike table; constants go into Task 1 (`midi_map.py`) and Task 2 (`leds.py`). Commit `spike: M6 MIDI capture and LED results`.

---

### Task 1: Decoder: tempo, shift, crossfader, FX section

**Files:**
- Modify: `hybrid/midi_map.py`
- Test: `tests/test_midi_map.py`

**Interfaces:**
- Produces new `Action` kinds (values 0.0-1.0 unless noted): `"tempo"` (14-bit, already inverted so 1.0 = fastest), `"crossfader"`, `"fx_on"` (press only), `"fx_level"`, `"fx_beat"` (target `-1` or `+1`, press only), `"pad_shift"` (target 0-7, press only; emitted instead of `"pad"` while SHIFT is held).
- Constants: `TEMPO_CC`, `TEMPO_INVERT: bool`, `SHIFT_CH`, `SHIFT_NOTE`, `XF_CH`, `XF_CC`, `FX_ON_CH/NOTE`, `FX_LEVEL_CH/CC`, `FX_BEAT_DOWN_NOTE`, `FX_BEAT_UP_NOTE`, and if the switch sends MIDI `FX_CH_SELECT_CC` with `FX_CH2_VALUE` (values from Task 0). While the switch is known and not on 2, the decoder drops `fx_*` actions (`MidiDecoder.fx_ch2: bool`, default True when the switch is silent).
- `MidiDecoder.shift: bool`.

- [ ] **Step 1: Write failing tests**

```python
def test_tempo_slider_14bit_and_direction():
    d = MidiDecoder()
    d.feed(cc(ch=DECK2_CH, cc=TEMPO_CC, v=0)); a = d.feed(cc(ch=DECK2_CH, cc=TEMPO_CC + 32, v=0))
    assert a.kind == "tempo" and a.value == (1.0 if TEMPO_INVERT else 0.0)

def test_shift_turns_pad_into_pad_shift_and_releases():       # Review Focus 2
    d = MidiDecoder()
    assert d.feed(note_on(ch=SHIFT_CH, n=SHIFT_NOTE, v=127)) is None and d.shift
    assert d.feed(note_on(ch=10, n=2, v=127)) == Action("pad_shift", 2, 1.0)
    d.feed(note_on(ch=SHIFT_CH, n=SHIFT_NOTE, v=0))
    assert not d.shift and d.feed(note_on(ch=10, n=2, v=127)) == Action("pad", 2, 1.0)

def test_shift_cannot_stick_across_decoder_reset():
    d = MidiDecoder(); d.feed(note_on(ch=SHIFT_CH, n=SHIFT_NOTE, v=127))
    d.reset()                                                   # hub calls this on controller reconnect
    assert d.feed(note_on(ch=10, n=0, v=127)).kind == "pad"

def test_crossfader_and_fx():
    d = MidiDecoder()
    assert d.feed(cc(ch=XF_CH, cc=XF_CC, v=127)).kind == "crossfader"
    assert d.feed(note_on(ch=FX_ON_CH, n=FX_ON_NOTE, v=127)) == Action("fx_on", None, 1.0)
    assert d.feed(note_on(ch=FX_ON_CH, n=FX_ON_NOTE, v=0)) is None
    assert d.feed(cc(ch=FX_LEVEL_CH, cc=FX_LEVEL_CC, v=64)).kind == "fx_level"
    assert d.feed(note_on(ch=FX_ON_CH, n=FX_BEAT_UP_NOTE, v=127)) == Action("fx_beat", +1, 1.0)
```

- [ ] **Step 2:** `pytest tests/test_midi_map.py -v` → the new tests FAIL (unknown constants / kinds).
- [ ] **Step 3:** Implement. Also fix the review minor: MSB-only values use `(msb << 7) / 16383` so they never step back when the LSB follows. Add `reset()` (clears shift and MSB cache).
- [ ] **Step 4:** PASS (whole file, including v1 tests). **Step 5: Commit** `feat: decode tempo slider, shift, crossfader and FX section`.

---

### Task 2: LEDs

**Files:**
- Create: `hybrid/leds.py`
- Modify: `hybrid/hub.py` (open output next to input in `check_controller`; call `leds.refresh` on `state_changed` and every `RETRY_SECONDS` from `tick`)
- Test: `tests/test_leds.py`, `tests/test_hub.py`

**Interfaces:**
- `class LedWriter: __init__(send: Callable[[mido.Message], None]); refresh(state: MixerState, cue: bool) -> None; last: dict` — sends pad i note (channel `PAD_CH`, note i) velocity `PAD_ON_VEL`/`0` for strips 0-7 (`state.strip_at(i)`; missing strip = off) and CUE (channel `CUE_CH`, note `CUE_NOTE`) velocity `CUE_ON_VEL`/`0`. `refresh(force=False)` sends only what changed since `last`; `force=True` sends all.
- Hub: `self.leds: LedWriter | None`; `self._out_port`.

- [ ] **Step 1: Write failing tests**

```python
def test_refresh_sends_pads_and_cue_once_then_only_changes():
    out = []; w = LedWriter(out.append)
    m = MixerState(); m.register(["kick", "sub"]); m.strips["sub"].on = False
    w.refresh(m, cue=True)
    notes = {(x.channel + 1, x.note): x.velocity for x in out}
    assert notes[(PAD_CH, 0)] == PAD_ON_VEL and notes[(PAD_CH, 1)] == 0 and notes[(PAD_CH, 7)] == 0
    assert notes[(CUE_CH, CUE_NOTE)] == CUE_ON_VEL
    out.clear(); w.refresh(m, cue=True); assert out == []
    m.strips["sub"].on = True; w.refresh(m, cue=True); assert len(out) == 1

def test_force_reasserts_everything():                         # Review Focus 4
    out = []; w = LedWriter(out.append); w.refresh(MixerState(), cue=False)
    out.clear(); w.refresh(MixerState(), cue=False, force=True); assert len(out) == 9

def test_hub_reasserts_leds_every_2s(hub, monkeypatch):        # in test_hub.py
    sent = []; hub.leds = LedWriter(sent.append); hub._last_led = -10
    hub.tick(); assert len(sent) == 9
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement; in the hub, `check_controller` opens `mido.open_output(name)` with the input and closes it with it; `tick` calls `refresh(force=True)` every `RETRY_SECONDS`; `_changed` calls `refresh()`.
- [ ] **Step 4:** PASS. **Step 5: Commit** `feat: pad and CUE LEDs follow the hub`.

---

### Task 3: Link tempo control

**Files:**
- Modify: `hybrid/link_clock.py`
- Test: `tests/test_osc_proto.py` (LinkSnapshot tests live there) → new `tests/test_link_clock.py`

**Interfaces:**
- `LinkClock.set_tempo(bpm: float) -> None` (`captureAppSessionState`, `setTempo(bpm, clock().micros())`, `commitAppSessionState`).
- `LinkClock.time_at_beat(beat: float) -> int` (micros) and `LinkClock.now_micros() -> int`.
- `class FakeLink` in `tests/fakes.py` with the same three methods plus `read()`, driven by `bpm`, `beat`, `peers`, `micros` attributes and `set_tempo` recording; shared by Tasks 4, 5.
- `tests/conftest.py`: fixture `hub_with_link` → `(hub, FakeLink(bpm=126, beat=0, peers=1, micros=0))`, hub built like the `hub` fixture but with `link=` that fake; `FakeLink.set_calls: list[float]`.

- [ ] **Step 1: Write failing test**

```python
def test_fake_link_contract_matches_real():
    from hybrid.link_clock import LinkClock
    for name in ("read", "set_tempo", "time_at_beat", "now_micros"):
        assert callable(getattr(LinkClock, name)) and callable(getattr(FakeLink, name))

def test_time_at_beat_uses_tempo():
    f = FakeLink(bpm=120, beat=10.0, micros=0)
    assert f.time_at_beat(11.0) == 500_000
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement both. **Step 4:** PASS. Manual: with Rekordbox LINK on, `python3 -c "from hybrid.link_clock import LinkClock; c=LinkClock(); import time; time.sleep(1); c.set_tempo(127); time.sleep(1); print(c.read().bpm)"` → Rekordbox deck 1 shows 127 and the print says 127.
- [ ] **Step 5: Commit** `feat: Link tempo write and beat timing`.

---

### Task 4: Tempo slider and crossfader in the hub

**Files:**
- Modify: `hybrid/state.py` (`MasterState.xf: float = 1.0`), `hybrid/osc_proto.py` (`/mix/master` gains `xf` as 7th arg; `MASTER_FIELDS` += `"xf"`), `hybrid/hub.py`, `sonicpi/strip.rb`
- Test: `tests/test_hub.py`, `tests/ruby/strip_check.rb`

**Interfaces:**
- Hub: `tempo_centre: float` (set in `start()` from `link.read().bpm`, or 120 without Link); `centre_tempo()` resets it to the current Link tempo; `TEMPO_RANGE = 0.08`; takeover key `"tempo"`.
- Action `"tempo"` value v → `link.set_tempo(tempo_centre * (1 + (v - 0.5) * 2 * TEMPO_RANGE))`.
- Action `"crossfader"` x → `m.xf = sin(x * pi/2)`, master field `"xf"` known.
- `strip.rb`: master `:level` amp = `volume * xf`; `__mix_apply_master` takes 7 values; `xf` default 1.0.

- [ ] **Step 1: Write failing tests**

```python
def test_tempo_slider_maps_pm_8_percent(hub_with_link):
    hub, link = hub_with_link; link.bpm = 126; hub.start()
    hub.handle_action(Action("tempo", None, 0.5)); assert link.set_calls[-1] == 126
    hub.handle_action(Action("tempo", None, 1.0)); assert abs(link.set_calls[-1] - 126 * 1.08) < 1e-6
    hub.handle_action(Action("tempo", None, 0.0)); assert abs(link.set_calls[-1] - 126 * 0.92) < 1e-6

def test_tempo_slider_soft_takeover_at_start(hub_with_link):   # Review Focus 3
    hub, link = hub_with_link; link.bpm = 126; hub.start()
    hub.handle_action(Action("tempo", None, 0.9))              # slider was left high
    assert link.set_calls == []                                # no jump
    hub.handle_action(Action("tempo", None, 0.51)); assert link.set_calls

def test_centre_tempo_button(hub_with_link):
    hub, link = hub_with_link; link.bpm = 130; hub.centre_tempo(); assert hub.tempo_centre == 130

def test_crossfader_constant_power(hub, sent):
    hub.handle_action(Action("crossfader", None, 0.5))
    assert abs(sent[-1][1][6] - math.sin(math.pi / 4)) < 1e-6 and sent[-1][1][0] == KEEP
```
Ruby: `__mix_apply_master(0.5, 0, 0, 0, 0, 0.8, 0.5)` → `$__mix_master[:xf] == 0.5`; 6-value messages still accepted (xf keeps).

- [ ] **Step 2:** FAIL. **Step 3:** Implement. The tempo takeover's initial target is 0.5 (slider centre) so a slider left elsewhere waits for pickup. **Step 4:** PASS. **Step 5: Commit** `feat: deck 2 tempo slider sets Link tempo; crossfader`.

---

### Task 5: Quantized on/off

**Files:**
- Create: `hybrid/quantize.py`
- Modify: `hybrid/hub.py`
- Test: `tests/test_quantize.py`, `tests/test_hub.py`

**Interfaces:**
- `next_beat(beat: float) -> float` (`floor(beat) + 1`), `next_bar(beat: float, quantum=4) -> float`.
- `class Scheduler: __init__(link, fire: Callable[[str], None], timer_factory=QTimer.singleShot)`; `schedule(key: str, at_beat: float, action: Callable[[], None]) -> None` replaces any pending action for `key`; fires at `link.time_at_beat(at_beat) - HIT_OFFSET_BEATS * beat_seconds`, immediately if `link is None`, `peers == 0` or the time is in the past; `pending: dict[str, float]` (key → at_beat).
- Hub: pad → `Scheduler.schedule(name, next_beat(now), toggle)`; pad_shift → `next_bar`; signal `pending_changed(dict)`; hub attribute `scheduler`.

- [ ] **Step 1: Write failing tests**

```python
def test_next_beat_and_bar():
    assert next_beat(68.2) == 69 and next_bar(68.2) == 72 and next_bar(72.0) == 76

def test_scheduler_fires_at_link_time_minus_offset():
    link = FakeLink(bpm=120, beat=10.0, micros=0); fired = []; timers = []
    s = Scheduler(link, timer_factory=lambda ms, fn: timers.append((ms, fn)))
    s.schedule("kick", 11.0, lambda: fired.append("kick"))
    assert abs(timers[-1][0] - (500 - HIT_OFFSET_BEATS * 500)) < 1
    timers[-1][1](); assert fired == ["kick"] and s.pending == {}

def test_scheduler_replaces_pending_for_same_key():
    ...schedule("kick", 11.0, a); schedule("kick", 12.0, b); first timer fires → nothing; second → b

def test_no_link_or_no_peers_applies_now():                     # Review Focus 1
    fired = []; Scheduler(None, timer_factory=...).schedule("k", 5, lambda: fired.append(1)); assert fired == [1]
    link = FakeLink(bpm=120, beat=0, micros=0, peers=0); ... assert fired == [1, 1]

def test_pad_is_quantized_and_pad_shift_to_bar(hub_with_link, sent):
    hub, link = hub_with_link; link.beat = 69.3; hub.start(); hub.handle_osc("/hub/register", ["kick", 0])
    hub.handle_action(Action("pad", 0, 1.0)); assert hub.scheduler.pending == {"kick": 70.0}
    hub.handle_action(Action("pad_shift", 0, 1.0)); assert hub.scheduler.pending == {"kick": 72.0}
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement; the hub's pad handler no longer toggles directly. **Step 4:** PASS. **Step 5: Commit** `feat: pads quantize to next beat, SHIFT+pad to next bar`.

---

### Task 6: Master FX section

**Files:**
- Modify: `hybrid/state.py` (`MasterState.fx_type="echo", fx_on=False, fx_mix=0.5, fx_beats=1.0`), `hybrid/osc_proto.py` (`fx_master_msg(m) -> ("/mix/fx_master", [type, on:int, mix, beats])`), `hybrid/hub.py`, `sonicpi/strip.rb`
- Test: `tests/test_osc_proto.py`, `tests/test_hub.py`, `tests/ruby/strip_check.rb`

**Interfaces:**
- `FX_BEATS = (0.25, 0.5, 1, 2, 4)`; `FX_TYPES = ("echo", "lpf", "hpf", "reverb")`.
- Actions: `fx_on` toggles `fx_on`; `fx_level` sets `fx_mix`; `fx_beat` ±1 steps `fx_beats` through `FX_BEATS` (clamped). `Hub.screen_edit(fn, soft_keys=(), master_fields=(), fx=False)`: `fx=True` also sends `fx_master_msg` (used by the window in Task 9). Each sends `fx_master_msg` (not part of `/mix/master`, so KEEP rules don't apply: the hub always knows these; defaults are sent on the first register).
- `strip.rb`: four slots in every strip chain after the master EQ, always present: `[:m_echo, :echo, {mix:, phase: beats, decay: 4}]`, `[:m_lpf, :lpf, {mix:, cutoff: 70}]`, `[:m_hpf, :hpf, {mix:, cutoff: 90}]`, `[:m_reverb, :reverb, {mix:, room: 0.8}]`; only the selected type gets `mix = on ? fx_mix : 0`, the others `mix: 0`. `__mix_apply_fx_master(type, on, mix, beats)` `control`s all four nodes (mix per node, phase on echo): a type change is live, no rebuild. `with_fx :echo, phase:` is in beats, so it tracks Link.

- [ ] **Step 1: Write failing tests**

```python
def test_fx_master_msg():
    assert fx_master_msg(MasterState(fx_on=True, fx_mix=0.3, fx_beats=0.5)) == ("/mix/fx_master", ["echo", 1, 0.3, 0.5])

def test_fx_beat_steps_and_clamps(hub, sent):
    for _ in range(6): hub.handle_action(Action("fx_beat", +1, 1.0))
    assert hub.state.master.fx_beats == 4 and sent[-1][0] == "/mix/fx_master"
    for _ in range(9): hub.handle_action(Action("fx_beat", -1, 1.0))
    assert hub.state.master.fx_beats == 0.25

def test_fx_on_toggle_and_level(hub, sent):
    hub.handle_action(Action("fx_on", None, 1.0)); assert sent[-1][1][1] == 1
    hub.handle_action(Action("fx_level", None, 0.25)); assert sent[-1][1][2] == 0.25
```
Ruby: with `:m_echo` and `:m_lpf` nodes present, `__mix_apply_fx_master("echo", 1, 0.3, 0.5)` → `$controlled` has `[echo, {mix: 0.3, phase: 0.5}]` and `[lpf, {mix: 0}]`; `("lpf", 1, 0.3, 0.5)` → `[echo, {mix: 0, phase: 0.5}]`, `[lpf, {mix: 0.3}]`.

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5: Commit** `feat: deck 2 FX section drives a master effect on Sonic Pi`.

---

### Task 7: Sonic Pi errors in the window

**Files:**
- Create: `hybrid/sonic_pi_log.py`
- Modify: `hybrid/hub.py`
- Test: `tests/test_sonic_pi_log.py`, `tests/test_hub.py`

**Interfaces:**
- `class SonicPiLog: __init__(path: Path = ~/.sonic-pi/log/spider.log); poll() -> str | None` returns the newest `[ruby-error] Exception` line's message (text after `Runtime Error ` or after `Exception job=N line=N: `) that appeared since the last poll; tolerant of a missing file, a file shorter than last time (rotation → restart from 0) and partial lines.
- Hub: signal `sonic_pi_error(str)` (empty string = cleared); polled every second from `tick`; cleared on `/hub/song`.

- [ ] **Step 1: Write failing tests**

```python
def test_poll_returns_new_error_once(tmp_path):
    p = tmp_path / "spider.log"; p.write_text("[23:28:00.093] [ruby-error] Exception job=31 line=13: Runtime Error A function was given the wrong arguments\n")
    log = SonicPiLog(p); assert log.poll() == "A function was given the wrong arguments"; assert log.poll() is None
    p.write_text(p.read_text() + "[23:40:35.659] [ruby-error] Exception job=32 line=-1: Runtime Error Unable to normalise argument\n")
    assert log.poll() == "Unable to normalise argument"

def test_missing_and_rotated_file(tmp_path):                   # Review Focus 5
    log = SonicPiLog(tmp_path / "none.log"); assert log.poll() is None
    p = tmp_path / "none.log"; p.write_text("x" * 100 + "\n"); log.poll()
    p.write_text("[0] [ruby-error] Exception job=1 line=1: Runtime Error short\n"); assert log.poll() == "short"

def test_hub_emits_and_clears_error(hub, tmp_path):
    ...hub.spider_log = SonicPiLog(p); write error; hub.tick() → emitted "…"; hub.handle_osc("/hub/song", ["s"]) → emitted ""
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5: Commit** `feat: show Sonic Pi runtime errors in the mixer`.

---

### Task 8: Hub restart recovery (hello / re-register)

**Files:**
- Modify: `hybrid/hub.py` (`start()` sends `/mix/hello` after the OSC server is up), `sonicpi/strip.rb`
- Test: `tests/test_hub.py`, `tests/ruby/strip_check.rb`

**Interfaces:**
- `strip.rb`: `$__mix_song` (set by `song`), `$__mix_names` (ordered strip names of the current Run; reset by `song`). New control loop `:__mix_in_hello` on `/osc*/mix/hello`: `osc_send` `/hub/song` then `/hub/register` for each name in `$__mix_names`, then `/hub/master_is [volume, low, mid, high, cue, cue_level, xf]` so the hub learns Sonic Pi's current master (the hub stores it as known **display** values but does not mark the fields known for sending, so KEEP semantics stay).
- Hub: `handle_osc("/hub/master_is", …)` updates `state.master` for display and emits `state_changed`.

- [ ] **Step 1: Write failing tests**

```python
def test_start_sends_hello(hub, sent): hub.start(); assert ("/mix/hello", []) in sent
def test_master_is_updates_display_but_not_known(hub, sent):
    hub.handle_osc("/hub/master_is", [0.7, -60, 0, 0, 1, 0.8, 1.0])
    assert hub.state.master.volume == 0.7 and hub.state.master.cue is True and hub.known == set()
```
Ruby: after `song(:s)` and two `strip` registrations (stub `live_loop` to record names), `__mix_hello` → `$sent` contains `/hub/song s`, two `/hub/register`, one `/hub/master_is` with 7 values.

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5: Commit** `feat: hub recovers strips from Sonic Pi after a restart`.

---

### Task 9: Window, README, end-to-end check

**Files:**
- Modify: `hybrid/ui/window.py`, `hybrid/ui/strip.py`, `README.md`
- Test: `tests/test_window.py`, `tests/test_ui_widgets.py`

**Interfaces:**
- Top bar: tempo shows `126.0 BPM (centre 126.0)` + **Centre tempo** button → `hub.centre_tempo()`; red error label bound to `sonic_pi_error`.
- Master strip: FX box: type combo (`FX_TYPES`), **FX ON** checkable, mix dial, beats label with ◀ ▶ buttons; edits go through `hub.screen_edit(..., fx=True)` (new flag: sends `fx_master_msg`).
- `StripWidget.set_pending(at_beat: float | None)`: ON/OFF button blinks (QTimer 250 ms) while pending; window binds `hub.pending_changed`.
- Crossfader position shown in the top bar's deck 2 text (`xf 50%`).

- [ ] **Step 1: Write failing tests**

```python
def test_pending_blinks_and_clears(qapp): w = StripWidget("kick"); w.set_pending(70.0); assert w.is_pending; w.set_pending(None); assert not w.is_pending
def test_window_shows_error_and_centre(qapp): hub, w, _ = make(qapp); hub.sonic_pi_error.emit("boom"); assert "boom" in w.top.error.text(); w.top.centre_button.click()
def test_fx_section_edits_reach_hub(qapp): ...w.master.fx_on.click() → sent[-1][0] == "/mix/fx_master"
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS; full suite green; `QT_QPA_PLATFORM=offscreen timeout 4 python3 -m hybrid` starts.
- [ ] **Step 5: End-to-end at the rig (~15 min)**, Rekordbox LINK on, deck 2 empty, demo song running:
  1. Pads 1-4 light for strips that are on; CUE light matches the sound; both still right 10 s after Rekordbox loads/unloads a track on deck 1.
  2. Deck 2 tempo slider: centre = no change; full down ≈ +8 % on deck 1's BPM; Sonic Pi follows. **Centre tempo** re-centres.
  3. Pad press lands on the next beat (kick enters on the beat); SHIFT+pad on the next bar; the button blinks until it lands.
  4. Crossfader fully left silences Sonic Pi; centre ≈ -3 dB; right = full.
  5. FX ON with echo at 1 beat: audible, in time; BEAT ▶ to 2 beats; level knob; switch to lpf in the window.
  6. Cause a Sonic Pi error (run `boom` in an empty buffer the user picks): it appears red in the window; Run the demo again: cleared.
  7. Quit and relaunch the mixer while the demo plays: strips reappear within a second without pressing Run; master display matches Sonic Pi.
- [ ] **Step 6:** README: update the controls table (tempo slider, SHIFT+pad, crossfader, FX section), "things to know" (CUE light now driven by the hub; LED refresh 2 s). **Commit** `feat: M6 live control window, README`.

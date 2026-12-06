# M13 Deferred Minors Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Clear the eleven minors deferred by the M10-M12 reviews, each with a failing test first.

**Architecture:** No new parts. Sonic Pi fixes in `sonicpi/strip.rb` (Ruby checks), Python fixes in the monitor, hub and switch tool, timeline fixes in the widget plus a scroll area in the window.

**Tech Stack:** Python 3.11, PySide6, numpy/sounddevice; Sonic Pi 5 Ruby (`tests/ruby/strip_check.rb` under Sonic Pi's bundled Ruby).

**Spec:** `docs/superpowers/specs/2026-12-06-m13-deferred-minors-design.md` (item numbers below refer to its table)

## Global Constraints

- Nothing raises in a live_loop: every hook body stays inside `begin/rescue StandardError`; block checks stay inside `__mix_guard`.
- Reports go through `__mix_report` (0.25 s per key).
- Unchanged: songs without blocks, 2-channel BlackHole, no loopback, `/hub/tick [strip, key, value]` wire format.
- `test_window_fits_a_laptop_screen_with_everything_open` stays green (minimum height ≤ 560).
- Commit trailer: `Co-Authored-By: Claude <noreply@anthropic.com>`.

## Review Focus

1. A song whose every strip has blocks that have not started yet, Run after Stop without the hub: bar 1 must be this Run's bar (item 3), but a re-Run while loops play must not move it (Task 1 checks both).
2. `tick` inside the mixer's own control loops or with a non-Symbol key (`tick("a")`, `tick(:a, step: 2)`): the counter hook must report or skip without raising (Task 1 "tick hook never raises").
3. A lambda passed to `with_fx` (`with_fx :reverb, &->() { … }`): called with no args (Task 1 "fx block arity").
4. A toml where `sound_card_name` exists only commented out: the switch tool exits non-zero and leaves the file byte-identical (Task 2).
5. Ten strips in the timeline: every row 14 px, widget taller than its 140 px viewport, window still fits (Task 3).

---

### Task 1: Sonic Pi side (items 2, 3, 6, 10, 11)

**Files:**
- Modify: `sonicpi/strip.rb` (`__mix_blocks`, `strip`, `song`, `__mix_apply_start`, `__mix_base_specs`, `MixHits#with_fx`, `MixHits#tick` removed, new counter hook)
- Test: `tests/ruby/strip_check.rb` (new section "M13")

**Interfaces:**
- Produces: `__mix_blocks(from, to, blocks, name = nil)` (missing `from` with `to` → `[[1, to]]`; on rejection `puts "mixer: blocks ignored for #{name}: #{…inspect}"` and `[]`); `$__mix_hub_start: bool` (true once `/mix/start` arrived); `__mix_cue_out -> Integer | nil` (nil when `$__mix_loop_out == MIX_LOOP_OUTS["Sonic Pi Laptop"]`, else 3); module `MixTickHook` with `tick(k = :___sonic_pi_default_tick_key___, *args)` prepended to `SonicPi::Core::ThreadLocalCounter.singleton_class` when that constant exists; `__mix_report_tick(key, value)`.

- [ ] **Step 1: Write the failing checks** (append one section to `strip_check.rb`; `$puts = []` with `def puts(*a) = ($puts.concat(a.map(&:to_s)); nil)` defined just for this section and removed after with `undef puts` so the final "ok" line prints):

```ruby
# ===== M13 deferred minors =====
# item 2: to: without from: starts at bar 1; rejected options are logged
raise "to without from" unless __mix_blocks(nil, 16, nil) == [[1, 16]]
$puts.clear
raise "bad from logged" unless __mix_blocks("17", nil, nil, :hat) == [] && $puts.any? { |l| l.include?("mixer: blocks ignored for hat") }
$puts.clear; __mix_blocks(nil, nil, nil, :kick)
raise "no blocks: no log" unless $puts.empty?
# item 3: without a hub mark, a Run with no strip loop alive restarts at bar 1; a re-Run while playing keeps it
$__mix_hub_start = false; $__mix_threads.clear; $__mix_start_bar = 3; $link_beat = 80.0
song(:b)
raise "run after stop resets: #{$__mix_start_bar}" unless $__mix_start_bar == 20
$__mix_threads[:kick] = Thread.current; $link_beat = 120.0
song(:b)
raise "re-run while playing keeps" unless $__mix_start_bar == 20
$__mix_threads.clear; __mix_apply_start(1.0); $link_beat = 200.0     # hub marked: start 30, hub is the authority
song(:b)
raise "hub mark survives stop: #{$__mix_start_bar}" unless $__mix_hub_start && $__mix_start_bar == 30
# item 6: no headphone cue node on the laptop aggregate
$__mix_loop_out = 5
raise "laptop: no cue node" if __mix_base_specs(:kick).any? { |k, _, _| k == :cue }
$__mix_loop_out = 7
raise "ddj: cue on 3" unless __mix_base_specs(:kick).any? { |k, _, o| k == :cue && o[:output] == 3 }
$__mix_loop_out = nil
raise "no aggregate: cue on 3" unless __mix_base_specs(:kick).any? { |k, _, o| k == :cue && o[:output] == 3 }
# item 10: the counter hook reports ring/array/plain ticks by name
module FakeCounter; def self.tick(k = :___sonic_pi_default_tick_key___, *args) = 4; end
FakeCounter.singleton_class.prepend(MixTickHook)
Thread.current[:__mix_strip] = :hat; $sent.clear; $now += 10
raise "counter value passes through" unless FakeCounter.tick(:bar) == 4 && FakeCounter.tick == 4
ticks = $sent.select { |m| m[0] == "/hub/tick" }
raise "tick rows: #{ticks.inspect}" unless ticks == [["/hub/tick", "hat", "bar", 4], ["/hub/tick", "hat", "default", 4]]
$now += 10; def __mix_report(*) = raise("boom")
raise "tick hook never raises" unless FakeCounter.tick("a", step: 2) == 4
load File.expand_path("../../sonicpi/strip.rb", __dir__) rescue nil   # restore __mix_report (the file redefines it)
Thread.current[:__mix_strip] = nil
# item 11: the user's fx block is called the way Sonic Pi calls it
got = []
with_fx(:reverb, &->() { got << :zero })
with_fx(:reverb) { |n| got << n.class }
raise "fx block arity: #{got.inspect}" unless got == [:zero, FakeNode]
raise "two-arg block rejected" unless (with_fx(:reverb) { |a, b| } rescue $!.message).to_s.include?("0 or 1 args")
```

Adjust the reload line if `load` re-running the whole library disturbs later sections (it is the last section; a narrower `def __mix_report` copy of the library's body is fine instead).

- [ ] **Step 2: Run to verify it fails**

Run: `python3 -m pytest tests/test_strip_rb.py -q`
Expected: FAIL at "to without from".

- [ ] **Step 3: Implement**

- `__mix_blocks(from, to, blocks, name = nil)`: `from = 1 if from.nil? && !to.nil? && blocks.nil?`; when the input is not empty (`from`, `to` or `blocks` given) and validation fails, log and return `[]`. `strip` passes `name`.
- `$__mix_hub_start ||= false`; `__mix_apply_start` sets it true. `song`: `fresh = !$__mix_hub_start && $__mix_threads.values.none? { |t| t&.alive? }`; `$__mix_start_bar = (__mix_link_beat_logical / MIX_BAR_BEATS).floor if $__mix_start_bar.nil? || fresh`.
- `__mix_cue_out`; `__mix_base_specs` adds the `:cue` spec only when it is non-nil, with `output: __mix_cue_out`.
- `MixTickHook#tick(k = :___sonic_pi_default_tick_key___, *args)`: `r = super`; in `begin/rescue`: `key = k == :___sonic_pi_default_tick_key___ ? "default" : k.to_s`; `__mix_report_tick(key, r) if r.is_a?(Integer)`; return `r`. `__mix_report_tick` is a top-level method doing today's `__mix_report([strip, "tick", key], "/hub/tick", strip, key, value)` (the hook runs with the counter module as `self`, so it calls it through `Object.new.send`-free means: define the report as a lambda in a global, `$__mix_tick_report = ->(key, value) { … }`, and call that). Install: `SonicPi::Core::ThreadLocalCounter.singleton_class.prepend(MixTickHook) if defined?(SonicPi::Core::ThreadLocalCounter) && !SonicPi::Core::ThreadLocalCounter.singleton_class.include?(MixTickHook)`. Delete `MixHits#tick`.
- `MixHits#with_fx`: `raise "with_fx block must only accept 0 or 1 args" if blk && ![0, 1].include?(blk.arity)` before `super`; inside, `blk.arity == 0 ? blk.call : blk.call(node)`.

- [ ] **Step 4: Run to verify it passes**

Run: `python3 -m pytest tests/test_strip_rb.py -q`
Expected: PASS. Existing "m10 hooks ok" tick checks may need their expectations moved to the counter hook (the `tick` stub in the check file no longer reports): move, do not delete, the assertions.

- [ ] **Step 5: Commit**

```bash
git add sonicpi/strip.rb tests/ruby/strip_check.rb
git commit -m "fix(m13): block option feedback, run-after-stop bar 1, no laptop cue node, ring ticks, fx block arity"
```

---

### Task 2: Monitor, hub, switch tool (items 5, 7, 8, 9)

**Files:**
- Modify: `hybrid/sonic_pi_audio.py`, `hybrid/audio_monitor.py` (`open`, `_start_fake`), `hybrid/hub.py` (`tick` emit order)
- Test: `tests/test_sonic_pi_audio.py`, `tests/test_audio_monitor.py`, `tests/test_hub.py`

**Interfaces:**
- Produces: `switch(path, mode)` raises `ValueError("… not found in <path>")` when `sound_card_name` or `num_outputs` has no uncommented line, writing nothing; `__main__` exits with that message. `pick_device(devices: list[dict], substring="BlackHole") -> int` in `audio_monitor.py` (index; raises `ValueError` when none). Hub emits `levels` then `audio_frame`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_sonic_pi_audio.py
def test_switch_fails_when_keys_are_only_commented(tmp_path):      # Review Focus 4
    f = tmp_path / "t.toml"; text = '# sound_card_name = ""\n# num_outputs = 2\n'; f.write_text(text)
    with pytest.raises(ValueError, match="sound_card_name"):
        switch(f, "laptop")
    assert f.read_text() == text

def test_switch_accepts_loose_spacing(tmp_path):
    f = tmp_path / "t.toml"; f.write_text('sound_card_name="x"\nnum_outputs=4\n')
    switch(f, "ddj")
    assert f.read_text() == 'sound_card_name = "Sonic Pi Out"\nnum_outputs = 8\n'

# tests/test_audio_monitor.py
def test_pick_device_prefers_blackhole_16ch():
    from hybrid.audio_monitor import pick_device
    devs = [{"name": "BlackHole 64ch", "max_input_channels": 64}, {"name": "BlackHole 2ch", "max_input_channels": 2},
            {"name": "BlackHole 16ch", "max_input_channels": 16}, {"name": "Mic", "max_input_channels": 1}]
    assert pick_device(devs) == 2
    assert pick_device(devs[:2]) == 0                      # no 16ch: most channels
    with pytest.raises(ValueError):
        pick_device(devs[3:])

def test_sonic_pair_starts_silent():
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(np.zeros((2048, 4), dtype="float32"))
    assert m.read().sonic.silent is True                   # dead from the start, not "live" for 3 s
    m.process(tone4(1000, 200, 48000, 2048))
    assert m.read().sonic.silent is False

# tests/test_hub.py
def test_levels_emitted_before_the_frame(hub):
    _hub_with_frame(hub, _frame())
    order = []
    hub.levels.connect(lambda _: order.append("levels")); hub.audio_frame.connect(lambda _: order.append("frame"))
    hub.tick()
    assert order == ["levels", "frame"]
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m pytest tests/test_sonic_pi_audio.py tests/test_audio_monitor.py tests/test_hub.py -q`
Expected: 5 new failures (no `ValueError`, spacing not matched, `pick_device` missing, silent False, order reversed).

- [ ] **Step 3: Implement**

- `switch`: `re.subn` with `^sound_card_name\s*=\s*".*"$` and `^num_outputs\s*=\s*\d+$`; if either count is 0 raise before writing. `__main__`: catch `ValueError` → `sys.exit(str(e))`.
- `pick_device`: candidates with the substring and inputs > 0; exact name `"BlackHole 16ch"` first, else `max` by channels; `open()` uses it.
- `_start_fake`: `self._last_nonzero1_t = float("-inf")`.
- `Hub.tick`: `self.levels.emit(out)` before `self.audio_frame.emit(frame)`.

- [ ] **Step 4: Run to verify they pass**

Run: `python3 -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add hybrid tests
git commit -m "fix(m13): switch tool fails loudly, BlackHole 16ch preferred, dead pair starts silent, levels before frame"
```

---

### Task 3: Timeline (items 1, 4)

**Files:**
- Modify: `hybrid/ui/timeline.py`, `hybrid/ui/window.py` (layout)
- Test: `tests/test_ui_widgets.py`, `tests/test_window.py`

**Interfaces:**
- Produces: `ROW_H = 14` fixed (no `_row_h`); `TimelineWidget.minimumHeight() == TOP + ROW_H * max(1, rows)`; `TimelineWidget.block_rects() -> list[QRectF]` (the rects `paintEvent` draws, already clipped to `x >= LABEL_W`); `MainWindow.timeline_scroll: QScrollArea` (holds `timeline`, `maximumHeight 140`, `widgetResizable`, no frame, horizontal scrollbar off).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ui_widgets.py
def test_timeline_rows_fixed_and_blocks_clipped(qapp):            # Review Focus 5
    from hybrid.ui.timeline import LABEL_W, ROW_H, TOP, TimelineWidget
    t = TimelineWidget()
    names = [f"s{i}" for i in range(10)]
    t.set_blocks(names, {n: [(1, 8)] for n in names})
    assert ROW_H == 14 and t.minimumHeight() == TOP + 14 * 10
    t.resize(600, t.minimumHeight()); t.set_position(200)         # view scrolled far right of the blocks
    assert t.first_bar() > 8
    assert all(r.left() >= LABEL_W for r in t.block_rects())      # nothing over the names
    t.grab()

# tests/test_window.py
def test_window_timeline_scrolls_with_many_strips(qapp):
    hub, w, _ = make(qapp)
    for i in range(10):
        hub.handle_osc("/hub/register", [f"s{i}", i])
    assert w.timeline_scroll.widget() is w.timeline and w.timeline_scroll.maximumHeight() == 140
    assert w.timeline.minimumHeight() > 140                       # taller than its viewport: it scrolls
    assert w.minimumSizeHint().height() <= 560
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m pytest tests/test_ui_widgets.py tests/test_window.py -q`
Expected: FAIL (`ROW_H == 18`, `block_rects` missing, `timeline_scroll` missing).

- [ ] **Step 3: Implement**

- `timeline.py`: `ROW_H = 14`; `set_blocks` sets `setMinimumHeight(TOP + ROW_H * max(1, rows))`; drop the max height and `_row_h`; `block_rects()` computes each block's rect and intersects it with `QRectF(LABEL_W, 0, width - LABEL_W, height)` (empty ones dropped); `paintEvent` draws those.
- `window.py`: `self.timeline_scroll = QScrollArea()` with the settings in Interfaces, `setMinimumHeight(TOP + ROW_H)`; added to the layout where the timeline was.

- [ ] **Step 4: Run to verify they pass**

Run: `python3 -m pytest -q`
Expected: all pass, including the laptop-fit test and `test_timeline_span_and_scroll`.

- [ ] **Step 5: Commit**

```bash
git add hybrid/ui tests
git commit -m "fix(m13): timeline rows fixed height in a scroll area, blocks clipped to the bar area"
```

---

### Task 4: Docs and live check

**Files:**
- Modify: `README.md` (Blocks section: `to:` alone, the log line, "without the mixer, each Run after Stop starts at bar 1"; Inspector: ring ticks shown; laptop mode: CUE note replaced; Results row), `CLAUDE.md` (Inspector bullet: counter hook instead of `tick`; Blocks bullet: `$__mix_hub_start`)

- [ ] **Step 1: Docs** as listed.

- [ ] **Step 2: Live check with the user** (numbered, one action each; reload `strip.rb` with a standalone `run_file`, relaunch the mixer): (a) a buffer with `strip :x, to: 2 do … end` plays bars 1-2 then stops, and `strip :y, from: "3" do … end` prints `mixer: blocks ignored for y` in Sonic Pi's log; (b) a strip using `(ring 60, 64, 67).tick` shows a `tick :default` row counting in the Inspector, and a plain `tick(:bar)` still shows `tick :bar`; (c) mixer closed, Sonic Pi restarted: Run `demo_blocks.rb`, wait for the hat, Stop, Run: the hat waits two bars again; (d) ten-strip song: the timeline scrolls, names readable; (e) `demo_deep_minimal.rb` plays as before and `with_fx` songs from the user's buffers still run. Record in README results.

- [ ] **Step 3: Run the suite, commit**

Run: `python3 -m pytest -q`
Expected: all pass.

```bash
git add README.md CLAUDE.md
git commit -m "docs(m13): deferred minors cleared, live results"
```

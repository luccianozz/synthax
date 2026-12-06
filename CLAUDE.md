# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Pioneer DDJ-400 setup that mixes Rekordbox (deck 1) with Sonic Pi 5 (deck 2). `hybrid_check.py` + `check3_link.rb` are the feasibility checks (README "Results"). `hybrid/` is the mixer (Python hub + PySide6 window); `sonicpi/strip.rb` is the Sonic Pi side. Design and decisions: `docs/superpowers/specs/2026-12-05-hybrid-mode-design.md`, plan: `docs/superpowers/plans/2026-12-05-hybrid-mode.md`. `spike/` is throwaway test code.

## Commands

```bash
pip3 install -r requirements.txt
python3 -m pytest -q                                   # all tests (Qt runs offscreen via tests/conftest.py)
python3 -m pytest tests/test_hub.py::test_pad_toggles_strip_by_order -v
python3 -m hybrid                                      # the mixer (needs Sonic Pi + Rekordbox running)
python3 hybrid_check.py devices|midi|audio             # hardware checks, see README
```

`tests/test_strip_rb.py` runs `tests/ruby/strip_check.rb` with Sonic Pi's bundled Ruby (`/Volumes/Sonic Pi/Sonic Pi.app/.../native/ruby/bin/ruby`) and skips when no Ruby is found. It loads `strip.rb` outside Sonic Pi with stubs for `control`, `hz_to_midi`, `fx_names` and Sonic Pi's `Numeric#clamp` patch.

## Architecture

```
DDJ-400 MIDI ──▶ Hub (hybrid/hub.py, Qt thread) ◀──▶ MainWindow (hybrid/ui/)
                   │ OSC → 127.0.0.1:4560 (CoalescingSender, 20 Hz/control)
                   ▼                 ▲ OSC ← :4561  /hub/song, /hub/register, /hub/hit
                Sonic Pi + sonicpi/strip.rb ──▶ DDJ-400 outs 1-2 (speakers), 3-4 (headphones)
Rekordbox ◀── Ableton Link ──▶ Sonic Pi, Hub (hybrid/link_clock.py)
```

- **One state, one thread.** `MixerState` (`state.py`) is owned by the Hub on the Qt thread. mido callbacks and the OSC server emit Qt signals (`_midi_in`, `_osc_in`) to cross threads; never touch state from those threads.
- **OSC protocol** is in `osc_proto.py` (docstring lists every address). `/mix/master` carries 6 fields; any field the hub hasn't learned since start is sent as `KEEP` (-1000) so a restarted hub never resets what Sonic Pi plays.
- **Run boundary:** each Sonic Pi Run sends `/hub/song` then one `/hub/register` per strip; the hub resets order on `/hub/song` and resends full strip state on every register. The OSC server must stay single-threaded (`BlockingOSCUDPServer`) to keep that order.
- **Hardware vs screen:** master controls use `SoftTakeover` (a knob takes over only once it passes the screen value). `Hub.screen_edit(fn, soft_keys, master_fields)` sends only what the edit changed.
- **Scenes** (`scenes.py`): snapshots of strips + beat FX in `MixerState.scenes[0-7]`, saved in the mix file; recalled through the `Scheduler` (key `"scene"`) on the next bar/phrase. `sonic_pi_cmd.py` drives Sonic Pi's command port (`/run-code`, `/stop-all-jobs`, port+token re-read from `~/.sonic-pi/log/gui.log` each use) for the song browser and the recorder.
- **Loopback** (`audio_monitor.py`): `AudioMonitor` reads BlackHole on a sounddevice callback thread into rings; the hub calls `read()` per tick (RMS/peak/clip, 32-band dB spectrum, 30 Hz peak envelope with per-step low/mid/high shares) and emits `audio_frame`; without the device the hub keeps estimates and retries every 5 s. Rekordbox feeds BlackHole only via its PC MASTER OUT toggle with BlackHole as the Mac's default output (see README; never put Rekordbox on an aggregate/multi-output device). M12: BlackHole 16ch, 4 channels read as two pairs: 1-2 deck 1 (`AudioFrame`), 3-4 Sonic Pi (`AudioFrame.sonic: SideFrame`), plus `mix_clip` from the sample-wise sum (`DECK1_MIX_GAIN`). Sonic Pi reaches 3-4 through its own aggregate (`Sonic Pi Out` = DDJ-400 + BlackHole, or `Sonic Pi Laptop` = Mac speakers + BlackHole; `python3 -m hybrid.sonic_pi_audio ddj|laptop` switches the toml) and an outermost `:loop_out` `sound_out_stereo` per strip, present only when `$__mix_loop_out` is set (strip.rb derives it once per boot from the toml's `sound_card_name`, `__mix_loop_out_from`). The hub shows real master level/clip (held 1 s) from the pair; silence there counts as a fault ('Sonic Pi silent', estimate shown) only while hits that should be audible (strip on, deck 2 fader and crossfader open) arrived in the last 3 s.
- **Inspector** (`inspector.py`, `ui/inspector.py`): `strip.rb`'s `MixHits` module hooks `synth/sample/play` (`/hub/call`), `control` (`/hub/ctl`, via a node-id registry), `with_fx` (`/hub/fxcode`, skipped for the mixer's own chain through `Thread.current[:__mix_internal]`), `set` (`/hub/set`, replayed on hello from `$__mix_sets`) and every tick through a `MixTickHook` prepended to `SonicPi::Core::ThreadLocalCounter` (`/hub/tick`; rings, arrays and plain `tick` all count there; it reports through the `$__mix_tick_report` lambda because the counter runs outside the library's context); options are JSON (symbols as `":name"`), rate-limited per key to 4/s. The hub keeps `InspectorState` and emits `inspector_changed` once per tick; a window edit sends `/mix/set`.
- **Blocks** (M11): `strip :hat, from: 3, to: 8` / `blocks: [[9, 16], [25, nil]]` (1-based, inclusive). Sonic Pi reads Link itself: the wrapper maps the pass's logical time to a Link beat (`@link_api.link_get_beat_at_clock_time(__get_spider_time + __current_sched_ahead_time)`), `song_bar = floor(beat/4) - $__mix_start_bar + 1`, and outside its blocks sleeps to the next bar in `with_bpm :link` (`__mix_wait_bar`), one wake per bar. The hub only sends `/mix/start pos` (its song position in bars, fractional, so latency cancels) on the mark (`Hub.mark_start`, `PhraseCounter.mark_nearest`) and on every `/hub/song` while marked; it never marks on `/hub/song`. `song` sets `$__mix_start_bar` from its own bar when none is known, or on a Run with no strip loop alive while no hub mark arrived (`$__mix_hub_start`) and sends `/hub/bar_is pos` (also on hello); an unmarked hub adopts it, a marked hub ignores it, and the hub re-sends `/mix/hello` when Link joins. Blocks ride in `/hub/register` as JSON for `TimelineWidget`; never in the mix file. Clicking the timeline calls `Hub.jump_to(n)` (`PhraseCounter.jump`: next bar line = bar n, marked) and sends `/mix/start`.
- **Mix files:** `mixes/<song>.mix.json`, auto-saved (debounced); `load_mix` cleans types/ranges/unknown fx and renames corrupt files to `.bad`. Master volume is never restored (always starts at 0).
- **Sonic Pi side (`strip.rb`):** `strip :name do … end` builds, **once per Run**, a chain around the `live_loop` (`with_fx … do live_loop … end` keeps the nodes alive for the loop's life): master `:level` (deck 2 fader × crossfader) → `:sound_out_stereo` to outs 3-4 (CUE, pre-fader post-EQ, gated by `pre_mix`) → 4 stacked master `:eq` (allows -60 dB kill) → 4 master beat FX nodes (echo/lpf/hpf/reverb, selected by `mix`) → strip `:level` → strip `:eq` → loop body, which rebuilds the user's fx chain each pass. On re-Run the loop keeps its chain (Sonic Pi keeps the thread), so `strip` only redefines the body when the stored nodes aren't `destroyed?`; after Stop it rebuilds. Live values live in Ruby globals `$__mix_*`; guarded control loops (`__mix_in_*`) apply OSC to the nodes via `__mix_apply_*`. `/mix/hello` makes it re-register.

## Sonic Pi pitfalls (each one broke the live test)

- Sonic Pi patches Ruby core: `Numeric#clamp/min/max` take one argument; `fx_names` returns a RingVector (use `.to_a`). Clamp with `[[x, lo].max, hi].min`, use `.to_f` before dividing.
- An exception inside a `live_loop` stops it for good: wrap control code in `__mix_guard`, validate anything that reaches `with_fx`.
- A `define :x` in any buffer replaces a method named `x` for all buffers until restart (the user's toolkit defines `mix`, hence `song`).
- `fx_sound_out_stereo`: headphone copy = in × `pre_amp` × `pre_mix`; pass-through = in × `pre_amp` × `amp`. Gate CUE with `pre_mix` only. Synthdef graphs: `Sonic Pi.app/Contents/Resources/etc/synthdefs/graphviz/`.
- Send OSC to `127.0.0.1`, not `localhost` (resolves to IPv6). `run_file` runs in parallel with the buffer, so don't `run_file` the library from a song.
- Sonic Pi handles about one OSC message per loop pass: rate-limit, don't send per MIDI step.
- `with_fx` waits for the server twice (≈ 50 ms at buffer 1024): a strip's chain costs ≈ 620 ms of real time at Run while logical time stands still, so later strips start seconds late. The wrapper's `__mix_catch_up` skips a pass more than 0.25 s late to the next Link bar; real time there is `Process.clock_gettime(Process::CLOCK_REALTIME)`.
- `sound_out_stereo output:` above `num_outputs` writes to an input or private bus, not a device output: gate on `$__mix_loop_out`. `run_file` in init.rb runs in parallel with the rest of init.rb: put anything that needs strip.rb inside strip.rb, not after the `run_file`. A failed Sonic Pi boot leaves `Sonic Pi - SuperSonic` running and the next boot fights it for the device: `pkill -f "Sonic Pi - SuperSonic"`. Pin `sound_card_sample_rate = 44100` (SuperSonic otherwise opens aggregates at 48 kHz).
- `link` sleeps to the next Link bar boundary at least 0.5 s after *real* time (not logical time): back-to-back calls repeat the same bar and from a pass boundary it can skip one. Strips never call it; `__mix_wait_bar` sleeps in Link beats instead. `beat` is a per-thread sleep counter, not the Link beat. `Time.now` inside a thread is Sonic Pi's logical time.
- `:eq` gains are -1..1 (= ±15 dB), frequencies are MIDI notes (`hz_to_midi`).
- python-osc 1.10 sends a handler's return value back as a reply: OSC handlers must return `None`.

## Working with the live rig

- Sonic Pi errors with full backtraces: `~/.sonic-pi/log/spider.log`. Run diagnostic code without touching the user's buffers by sending `/run-code [token, code]` to the spider port (port and token in `~/.sonic-pi/log/gui.log`, they change each boot); report results with `osc_send` to a spare port (e.g. 4562).
- After editing `strip.rb`, reload it with a standalone `run_file` and Run the song again (running loops keep the old code).
- The user's Sonic Pi buffers (`~/.sonic-pi/store/default/workspace_*.spi`, history in that folder's `.git`) contain their own music; check one is empty before asking them to paste into it.
- Keep Rekordbox deck 2 empty: deck 2's pads (HOT CUE, ch 10 notes 0-7) and fader drive both Rekordbox and the mixer. The CUE LED belongs to Rekordbox and can be out of step with the hub's CUE (realign with the window's CUE button).
- Sonic Pi's Link button must be switched on after each restart (it shows 60 BPM otherwise).

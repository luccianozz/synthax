# M12 Sonic Pi into the loopback (M9b): design

Date: 2026-12-06. Status: draft for approval. Builds on M9 (loopback, `audio_monitor.py`)
and the v2 design's "Next: M9b" note.

## Intent

Since M9 the mixer hears Rekordbox through BlackHole: deck 1's meter, clip light, waveform
and the spectrum are real. Sonic Pi's side is still estimated from `/hub/hit` reports: the
master meter and CLIP are guesses (`Hub._levels`, decayed per tick), and the spectrum behind
the master EQ shows Rekordbox, not what the EQ is shaping. The user wants Sonic Pi in the
loopback too, **kept separate from deck 1** (the user's choice: "separate"), so each side
has a real meter and the sum has a real clip light.

## Goals

- Real **master meter** and **CLIP** for Sonic Pi (post-fader, post-master-EQ and beat FX:
  what leaves the speakers), real **MIX** clip for deck 1 + Sonic Pi summed.
- The spectrum behind the master EQ shows Sonic Pi's audio (it is Sonic Pi's EQ).
- Deck 1 stays as in M9: its meter, clip and the waveform with the beat grid.
- Top-bar note says which side is missing: "deck 1 silent", "Sonic Pi silent", "no loopback".
- Degrades: with only BlackHole 2ch (or no `$__mix_loop_out`) everything behaves as M9;
  without any loopback, estimates as today.
- Headphone cue, speakers and Rekordbox's routing unchanged.

## Non-goals

- Per-strip real meters (one stereo pair for all of Sonic Pi; strips keep their estimates).
- Sonic Pi as an FX unit on Rekordbox (`live_audio`); Rekordbox on the aggregate (M9 trap).
- Recording from the loopback (the recorder stays Sonic Pi's).
- A deck 1 + Sonic Pi summed waveform (the waveform keeps deck 1 so the grid reads the track).

## Anti-goals

- Anything that touches the DDJ-400's audio path: Rekordbox stays on the plain DDJ-400,
  the aggregate is Sonic Pi's only. A mis-clocked aggregate distorted the controller in M9.
- Extra latency or load on Sonic Pi's speaker path: the loopback copy is one `sound_out_stereo`
  node per strip, outermost, nothing else.
- Meters that lie: a real value replaces an estimate only while that side is alive and not
  silent; the master clip light says whether it is real or estimated (it already can).

## How it works

```
Rekordbox ── PC MASTER OUT ──▶ BlackHole 16ch ch 1-2 ─┐
Sonic Pi ── "Sonic Pi Out" aggregate: DDJ-400 ch 1-4   │   hub AudioMonitor (4 input channels)
            (speakers 1-2, headphones 3-4)             ├─▶ pair 0 = deck 1 (as M9)
            BlackHole 16ch = aggregate ch 5-20          │   pair 1 = Sonic Pi (new)
   strip chain, outermost: sound_out_stereo output: 7 ─┘   mix = pair 0 + pair 1 (clip only)
```

- **Install (once).** `brew install blackhole-16ch`, `sudo killall coreaudiod`. Mac default
  output → **BlackHole 16ch** (Rekordbox's PC MASTER OUT then lands on its channels 1-2, as
  with the 2ch device). Audio MIDI Setup → "+" → Create Aggregate Device named
  **Sonic Pi Out**: tick **DDJ-400 Audio Out first** (channels 1-4, clock source), then
  BlackHole 16ch (channels 5-20) with **drift correction** on BlackHole only. The leftover
  "rekordbox Aggregate Device" from M9 is deleted (it is the trap). BlackHole 2ch may stay
  installed; the hub prefers 16ch.
- **Sonic Pi config.** `~/.sonic-pi/config/v5-audio-settings.toml`: `sound_card_name =
  "Sonic Pi Out"`, `num_outputs = 8` (outputs 7-8 = BlackHole 3-4; nothing above 8 is
  needed). Restart Sonic Pi, Link on again.
- **`$__mix_loop_out`.** `~/.sonic-pi/config/init.rb` sets `$__mix_loop_out` after loading
  `strip.rb` by reading `sound_card_name` from `v5-audio-settings.toml`: `"Sonic Pi Out"` →
  7, `"Sonic Pi Laptop"` → 5 (see "Without the controller"), anything else → `nil`. So the
  user never edits init.rb; the toml line is the one switch. `__mix_base_specs`
  prepends `[:loop_out, :sound_out_stereo, { output: $__mix_loop_out, pre_mix: 1 }]`
  only when the global is set, so a Sonic Pi with 4 outputs never addresses bus 7. The
  node is **outermost** (after `:m_level`): the copy is post-fader, post-master-EQ and
  beat FX, i.e. what the speakers get; the pass-through keeps `amp: 1`. *Claude's call*: a
  global set at boot rather than an OSC switch, because the chain is built once per Run
  and the hub's hello arrives after the strips have built.
- **Monitor.** `AudioMonitor` opens the first device whose name contains "BlackHole" with
  the most input channels, requests `min(4, max_input_channels)` channels, and folds
  channels into stereo **pairs**: `process()` keeps today's rings for pair 0 and a second
  set (rms, peak, clip, spectrum, silence) for pair 1 when 4 channels arrive. No envelope
  or band shares for pair 1 (the waveform stays deck 1). `AudioFrame` gains
  `sonic: SideFrame | None` (`rms`, `peak`, `clip`, `spectrum`, `silent`) and
  `mix_clip: bool` (peak of the per-sample sum of the pairs over `CLIP_PEAK`, false with 2
  channels). `silent` per side uses the same 3 s rule as today.
- **Hub.** `tick()`: `out["master"]` = `max(frame.sonic.rms)` when the sonic side is
  present and not silent, else the estimate; `last_clip` likewise real or estimated, and
  `clip` carries `(on, estimated)`; `out["mix_clip"]` from the frame; `deck1` unchanged.
  The hub never adds the two sides itself (sample-level sum lives in the monitor).
- **Window.** Master strip meter from `levels["master"]` as today (now real); its clip
  light uses `set_clip(on, estimated)` (already there: estimated draws hollow). The master
  EQ spectrum takes `frame.sonic.spectrum` when present, else deck 1's as today. A **MIX**
  clip light in the top bar next to the loopback note (`mix_clip`, held `CLIP_HOLD_SECONDS`
  like deck 1's). Loopback note: `"no loopback (meters estimated)"` / `"deck 1 silent: check
  PC MASTER OUT…"` / `"Sonic Pi silent: check Sonic Pi Out and $__mix_loop_out"` / `""`.
- **Without the extra pair** (BlackHole 2ch, or `sonic is None`): exactly M9.
- **Idle is not a fault.** Zeros on Sonic Pi's pair are normal after Stop or between blocks.
  The "Sonic Pi silent" note and the fall-back from real to estimated master values apply
  only while the hub has received a `/hub/hit` in the last 3 s (`Hub` knows; the frame
  does not), so the note means "Sonic Pi plays but nothing arrives". *Claude's call.*
- **MIX gain.** `mix_clip` sums deck 1's pair × `DECK1_MIX_GAIN` (constant, default 1.0)
  with Sonic Pi's pair. Whether PC MASTER OUT carries the same level as Rekordbox's master
  send is unknown: the spike measures it (deck 1 alone to the DDJ's clip point, read pair
  0's peak) and the constant is set from that. *Claude's call.*
- **Without the controller** (the user also plays with the Mac alone). The spike boots
  Sonic Pi on "Sonic Pi Out" with the DDJ-400 unplugged. If Sonic Pi boots, plays on the
  Mac speakers and BlackHole keeps channels 5-20, nothing more is needed. Otherwise a
  second aggregate **Sonic Pi Laptop** (MacBook Pro Speakers 1-2 + BlackHole 16ch 3-18,
  `num_outputs = 6`, `$__mix_loop_out = 5` (= BlackHole 3-4), no headphone cue) and a one-line switch tool
  `python3 -m hybrid.sonic_pi_audio ddj|laptop` that rewrites `sound_card_name` and
  `num_outputs` in the toml (restart Sonic Pi after). The hub's monitor needs no change:
  Sonic Pi's copy lands on BlackHole 3-4 either way.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A** | **BlackHole 16ch, Sonic Pi on its channels 3-4 via an aggregate with the DDJ-400** | Both sides real and separate; one install, one aggregate, one node per strip. **Picked.** |
| B | BlackHole 2ch summed (the v2 note) | Simpler, but the deck 1 view and Sonic Pi's are one signal: no per-side meter, waveform becomes the mix. |
| C | Multi-Output device for Sonic Pi | 2 channels: loses the headphone cue. |
| D | Mix in the hub | The hub never hears Sonic Pi. |

## Constraints

- CLAUDE.md pitfalls: `fx_sound_out_stereo` copy = in × `pre_amp` × `pre_mix`, pass-through
  = in × `pre_amp` × `amp`; nothing raises in a live_loop; one OSC message per loop pass.
- The sounddevice callback thread only writes rings; `read()` on the Qt thread does the math.
- The monitor keeps working with 2 channels and with a device that appears later (5 s retry).
- No new Python dependencies. Mix file schema unchanged. Rekordbox settings unchanged.

## Spike first

`spike/m12_loop_out.py`, with the user at the rig after the install: sends Sonic Pi (command
port) `with_fx :sound_out_stereo, output: 7, pre_mix: 1 do play 60, sustain: 4 end` and reads
BlackHole 16ch channels 1-4 for 5 s. Pass: the tone shows on channels 3-4 only, deck 1's
Rekordbox audio stays on 1-2, the tone is heard clean on the DDJ-400 speakers and the
headphone cue still works, Rekordbox unaffected. Fail (distortion, tone on 1-2, DDJ
dropouts) stops the milestone; fall back to approach B. Two more measurements in the same
session: (2) deck 1 alone, Rekordbox master to the DDJ's clip point: pair 0's peak gives
`DECK1_MIX_GAIN`; (3) DDJ-400 unplugged, Sonic Pi restarted on the aggregate: does it boot,
play on the Mac speakers, and does the tone still land on BlackHole 3-4 (decides the
"Sonic Pi Laptop" switch).

## Left to the builder

- Exact shape of `SideFrame`, how `process()` splits the pairs, the MIX light's widget.
- Tests: monitor with 4-channel blocks (per-side rms/clip/silence, `mix_clip` from the
  sum, 2-channel blocks give `sonic None`), hub master real vs estimated and the `clip`
  tuple, window loopback notes and MIX light, Ruby check that `__mix_base_specs` adds the
  node only with `$__mix_loop_out` and outermost; live check: master meter follows the deck
  2 fader, CLIP lights when Sonic Pi clips and not when deck 1 does, MIX lights on the sum,
  `demo_deep_minimal.rb` sounds as before in speakers and headphones.

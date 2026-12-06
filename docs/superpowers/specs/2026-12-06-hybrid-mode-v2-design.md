# Hybrid mode v2: design (roadmap)

Date: 2026-12-06. Status: draft for approval. Builds on `2026-12-05-hybrid-mode-design.md` (v1, shipped to main).

## Intent

v1 proved the rig: Rekordbox on deck 1, Sonic Pi on deck 2, one mixer window. v2 makes it a real instrument for a live set and a better tool for producing. The user's open question — "why can't I see the track in the deck to align BPMs" — is answered partly by what exists (Link already locks tempo, bar and beat), partly by M6 (a tempo slider, lights that tell the truth, quantized moves) and partly by M9 (a live view of what deck 1 is actually playing).

## Milestones

| | Milestone | Delivers | Needs the user at the rig |
|---|---|---|---|
| M6 | Live control | Pad/CUE lights, deck 2 tempo slider → Link, quantized on/off, crossfader, FX section, errors in the window, re-register after hub restart | 1-min MIDI capture + LED spike, 15-min check |
| M7 | Persistent strips | Effects created once per Run: tails obey mute/fader, far less CPU, chain edits still live | spike + 10-min check |
| M8 | Performance tools | Scenes (SHIFT+pad), song browser, set recording | 10-min check |
| M9 | Hearing Rekordbox | Audio loopback: real meters and clip, deck 1 live waveform, spectrum; experimental: Sonic Pi as an FX unit on Rekordbox | install + spike + 15-min check |

Each milestone ships on its own and is useful alone. Order: M6 first (most live value, smallest risk), M7 before M8 (scenes recall EQ/fx and need tails to behave), M9 last (new driver, biggest unknown).

## Goals / non-goals / anti-goals

Goals: everything a DJ does with a deck 2 record works with Sonic Pi: tempo, cue, bring in, EQ, effects, mute parts on the beat, recall prepared states; the window never lies about what the hardware or Sonic Pi is doing.

Non-goals: reading Rekordbox's track title/key/waveform from its database (deck identity is not published; left for later); editing Sonic Pi code from the window; MIDI mapping for other controllers.

Anti-goals (as v1): sound stops or glitches because of this system; sudden jumps; noticeable lag; the mixer disturbing Rekordbox's deck 1.

## Constraints (carried from v1, plus)

- The deck 2 tempo slider sets the **Link session tempo**: with LINK on, deck 1 follows too (verified in check 3). An independent Sonic Pi tempo would mean leaving Link; not what this design does. (Open with the user, see the M6 plan handoff.)
- Rekordbox also drives the DDJ-400 LEDs. Deck 2 is empty, so Rekordbox should leave deck 2's pads dark and only touch its CUE/PLAY LEDs; the LED spike verifies that Rekordbox doesn't fight our writes.
- Sonic Pi handles ~1 OSC message per loop pass: keep the 20 Hz coalescing.
- Sonic Pi's `with_fx … do live_loop … end` keeps fx nodes alive for the loop's lifetime and gives the node to the block; re-running the buffer does not replace the fx node (known Sonic Pi behaviour, to be confirmed in the M7 spike).
- BlackHole (virtual audio driver) is not installed; M9 needs `brew install blackhole-2ch` and an aggregate/multi-output device so Rekordbox's master also reaches a capture input. The DDJ-400 itself has no audio input.

---

## M6: Live control

### Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | Hub owns all hardware I/O (MIDI in + LED out), Sonic Pi only plays | One place knows the truth; LEDs follow hub state. **Picked (Claude's call)**: continues v1's design. |
| B | Sonic Pi reads MIDI and drives LEDs | Mapping lives among live loops; Run disturbs it. Rejected in v1. |

### What it does

1. **Pad and CUE lights.** The hub opens the DDJ-400 MIDI output. Pad i lit = strip i on; deck 2 CUE lit = hub CUE on. Lights are refreshed on every state change and every 2 s (in case Rekordbox overwrote them). Lights are written after the LED spike confirms the message format (expected: same note/channel as the press, velocity = on/off; Pioneer pads accept a colour velocity).
2. **Deck 2 tempo slider → Link tempo.** Rekordbox locks deck 1's slider while LINK is on; deck 2's is free. Slider range maps to Link BPM ±8% around a centre that is set when the hub starts (the current Link tempo), like a CDJ. The hub sets Link tempo directly (LinkPython: `setTempo`). Soft takeover applies. *Claude's call*: ±8% (DDJ-400's own default range); centre = tempo at hub start, re-centred by a "centre tempo" button in the window.
3. **Quantized on/off.** Pad presses apply on the next beat by default; SHIFT+pad applies on the next bar. (SHIFT+pad belongs to M6; M8 scenes use the BEAT JUMP pad mode instead, see M8.) The hub schedules the change from Link time and sends it so Sonic Pi applies it on the boundary (the message carries the Link beat at which to apply; `strip.rb` uses `at` / `sleep` to the beat). Window shows a pending state (blinking) until it lands. *Claude's call*: beat by default, bar with SHIFT.
4. **Crossfader.** Applied to Sonic Pi as a second gain after the fader, deck 2 side, with the DJ-standard constant-power curve. Rekordbox's crossfader curve setting is not readable; ours is fixed.
5. **BEAT FX section (FX ON button, level/depth knob, BEAT < > buttons, CH SELECT switch 1/2/MASTER).** One master effect on Sonic Pi's output, selectable in the window: echo (beat-synced via Link BPM), low-pass, high-pass or reverb. FX ON toggles it; the knob is wet amount; beat buttons change the echo length (1/4 .. 4 beats). *Claude's calls*: (a) the hub acts only while CH SELECT is on **2** if the switch sends MIDI (the capture checks); if it doesn't, the hub always acts and the README says to keep the switch on 2 when using it, since on 1/MASTER Rekordbox applies its own FX to deck 1 at the same time. (b) All four effect nodes are always present in each strip's chain and the selected one gets the wet amount, the others 0: a type change is then a live `control`, not a rebuild, and the same code survives M7's persistent strips (Sonic Pi can't swap an fx type on a running node). *Outcome:* in M6's per-pass chain the four nodes were too heavy for a 1-beat loop (the kick died of "too far behind time"), so M6 shipped with a single node present only while FX was on; M7's persistent chain restored the four fixed nodes.
6. **Sonic Pi errors in the window.** The hub tails `~/.sonic-pi/log/spider.log`; the last `[ruby-error]` line shows red in the top bar with the time, cleared on the next successful Run (`/hub/song`).
7. **Hub restart recovery.** On start the hub sends `/mix/hello`; `strip.rb`'s control loop answers with `/hub/song` and one `/hub/register` per live strip, so the window fills without a Run.

### MIDI to capture (1 minute at the rig, like the v1 spike)
Deck 2 tempo slider, SHIFT button, crossfader, FX ON / level knob / beat < > on the FX2 side, LOOP IN/OUT (for M8 ideas). Values become constants in `midi_map.py`.

### Left to the builder
Exact LED velocities, the crossfader curve constants, how pending quantized changes are drawn.

---

## M7: Persistent strips

### Why
In v1 every loop pass rebuilds the strip's effect chain (`with_fx` nested inside the `live_loop`). The previous pass's tail (reverb, long release) keeps its old level and EQ, so a mute or fader move is heard "late"; and each pass creates 8+ nodes. The mixer strip should be a channel strip that lives as long as the loop.

### Approaches

| | Approach | Trade-off |
|---|---|---|
| A | Base chain (master level, cue, master EQ, strip level, strip EQ) created once around the `live_loop`; user fx chain still rebuilt per pass inside | Fixes tails for every mixer control; fx chain edits stay live as today. **Picked (Claude's call).** |
| B | Everything persistent, fx chain changes need a re-Run | Simplest nodes, but adding an effect from the window would be heard only after Run. Against "watch and change". |
| C | Persistent chain with N fixed generic slots whose type can't change | Sonic Pi can't swap an fx type in a running node. Rejected. |

### Spike first
Confirm in Sonic Pi 5: (1) `with_fx` around `live_loop` keeps nodes alive and controllable for the loop's life; (2) what happens to those nodes when the buffer is re-Run (expected: old nodes stay, old `|fx|` handles stay valid; the library must keep the first handles and not create a second chain); (3) `Stop` kills them and a fresh Run rebuilds.

### Left to the builder
How `strip` detects "already running" on re-Run (a registry of live strips keyed by name, reset on Stop via the control loop dying).

---

## M8: Performance tools

1. **Scenes.** With deck 2's pads in **BEAT JUMP** mode (its own pad notes; with the deck empty Rekordbox does nothing with them, unlike SAMPLER mode, which fires Rekordbox's samples), pad 1-8 recalls scene 1-8; hold a pad (1 s) saves the current mix (strip on/off, volume, EQ, fx, master fx) as that scene. Recall is quantized to the next bar (phrase with the window's option). Scenes live in the song's mix file. Window: a row of 8 scene buttons with names (editable). Transition between scenes: on/off and levels snap on the bar; EQ and volume can optionally glide over N beats (*Claude's call*: default snap; a per-scene "glide beats" field).
2. **Song browser.** The window lists `sonicpi/*.rb` and any folder the user adds (`songs_dirs` in a small `hybrid.toml`); double-click sends the file to Sonic Pi over `/run-code` (port and token read from `~/.sonic-pi/log/gui.log`, as done during debugging). "Stop all" button sends `/stop-all-jobs`. The currently running song is highlighted (from `/hub/song`).
3. **Set recording.** A record button starts Sonic Pi's recorder (`recording_start` / `recording_stop` / `recording_save` via `/run-code`) to `~/DJMusic/sets/<date>.wav`. Records Sonic Pi only (Rekordbox's audio isn't available until M9).

### Approaches considered
Scenes in the hub (picked: the hub already owns state and quantization) vs scenes in Sonic Pi (would duplicate state). Song browser via `/run-code` (picked: no Sonic Pi changes) vs a Sonic Pi-side loader (`run_file` from a control loop; fragile, see v1 run_file race).

---

## M9: Hearing Rekordbox

### Why
Everything the window says about level is a guess, and nothing shows what deck 1 is doing. With a loopback the hub hears the DDJ-400 master mix.

### Approach
- Install BlackHole 2ch. In macOS Audio MIDI Setup create a Multi-Output Device: DDJ-400 + BlackHole. Rekordbox's audio output stays the DDJ-400 for the controller's mixer; the spike must find whether Rekordbox can output to the multi-output device while still controlling the DDJ-400 (it offers an "rekordbox Aggregate Device" already; if not possible, M9 falls back to capturing only Sonic Pi, which still gives real Sonic Pi meters).
- *Claude's call*: the first cut captures **Rekordbox only** (a config change, no Sonic Pi change): real deck 1 level and waveform, Sonic Pi's own meters stay estimates, and `live_audio :deck1` is possible. A true master meter (Sonic Pi also into the loopback: aggregate device, `num_outputs` 6, one more `sound_out_stereo` per strip, and the experimental FX-unit mode off) is a follow-up, M9b, only if the estimates prove misleading in use.
- The hub opens BlackHole as an input with `sounddevice` (already installed), computes RMS/peak per channel at 30 Hz, a 1024-point FFT for a spectrum, and keeps a 32-bar rolling waveform.
- Window: real master meter and clip; deck 1 live waveform strip under the Deck 1 panel with the Link beat grid drawn on it (so the downbeat alignment is visible); spectrum behind the master EQ curve.
- Experimental, separate switch: Sonic Pi `live_audio :deck1` from BlackHole (Sonic Pi inputs enabled in `v5-audio-settings.toml`) through an fx chain to the master. Off by default. Routing loops (Sonic Pi output → DDJ-400 → BlackHole → Sonic Pi) must be prevented: BlackHole carries Rekordbox only, Sonic Pi outputs to the DDJ-400 directly.

### Left to the builder
FFT sizing and smoothing, waveform downsampling, how the beat grid is drawn.

---

## Next: M9b, Sonic Pi into the loopback (agreed 2026-12-06, not started)

Sonic Pi sends a post-fader copy of each strip to BlackHole (`sound_out_stereo output: 5`
as the outermost node of the chain), so the loopback carries the whole mix and the master
meter, CLIP, spectrum and waveform become real. Sonic Pi's device becomes the Aggregate
Device (DDJ-400 ticked first = channels 1-4, BlackHole = 5-6, `num_outputs = 6`);
Rekordbox stays on the plain DDJ-400 with PC MASTER OUT. The DECK 1 level meter becomes a
MIX meter. Spike first: a tone through the aggregate's channels 5-6 must reach BlackHole
while the DDJ stays clean. Alternatives dropped: a Multi-Output device for Sonic Pi (2
channels, loses its headphone cue); mixing in the hub (it never hears Sonic Pi).

## Order of work and sizing

M6 ≈ v1's size (a project: hub + midi_map + window + strip.rb + LED spike). M7 is small code, risky semantics (spike-led). M8 medium. M9 medium plus an install and a spike with an unknown outcome.

Each milestone gets its own implementation plan from this design; plans are written one at a time, starting with M6, and each ends with a hardware check like v1's.

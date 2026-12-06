# Hybrid mode: design

Date: 2026-12-05. Status: draft for approval.

## Intent

One system for two jobs:

1. **Producing**: write tracks in Sonic Pi and shape them properly, seeing which loops play, how each is EQ'd and what effects it runs through. Today Sonic Pi shows only code, a log and a scope.
2. **Live sets**: mix Sonic Pi's output against a Rekordbox track like a second record on the DDJ-400: preview it in headphones, bring it in on a phrase, EQ it, fade it in.

The same mixer window serves both.

Feasibility is proven (README results table): Rekordbox and another app share the DDJ-400's MIDI (check 1) and audio output (check 2), and Sonic Pi locks to Rekordbox's tempo through Ableton Link (check 3).

## Goals

- Deck 2 of the DDJ-400 behaves like a normal deck whose "record" is Sonic Pi.
- A desktop mixer window shows every Sonic Pi loop as a strip, and every control on it can be changed from the window or the hardware.
- Mixer settings per song are saved and restored.
- Existing Sonic Pi buffers keep working unchanged.

## Non-goals (first version)

- Spectrum analyzer, key display (left for later).
- Exact audio level metering (needs a virtual loopback driver; see Constraints).
- Controlling or reading Rekordbox beyond the DDJ-400's MIDI and Link.
- Crossfader and headphone-mix knob for Sonic Pi (Rekordbox-only).
- Writing settings back into Sonic Pi code.
- Recording or exporting audio.

## Anti-goals (failure even if it "works")

- **Sound stops or glitches mid-set because of this system.** If the hub or window crashes, Sonic Pi keeps playing with its last values.
- **Noticeable lag** between moving the deck 2 fader or EQ and hearing the change (target: under 50 ms).
- **Sudden jumps** in volume or EQ when hardware and screen disagree.
- Pressing Run while live coding disturbs the mixer or MIDI mapping.

## How it fits together

```
DDJ-400 ──MIDI (shared with Rekordbox)──▶ Python hub ◀──Qt signals──▶ Mixer window (PySide6)
                                             │   ▲
                              OSC to :4560   ▼   │  OSC to hub (registrations, hits, beats)
                                          Sonic Pi + strip library ──audio──▶ DDJ-400 outs 1-2 (speakers)
                                             ▲                       └──────▶ DDJ-400 outs 3-4 (headphones, when CUE on)
Rekordbox ◀──────── Ableton Link (tempo, beat, bar) ────────┘
```

- **Python hub** (this repo): reads DDJ-400 MIDI, owns the single shared mixer state, sends changes to Sonic Pi over OSC, receives loop activity back, loads and saves the settings file, feeds the window.
- **Mixer window** (PySide6, same process as the hub): draws the mixer, sends user edits to the hub.
- **Sonic Pi strip library** (Ruby, loaded at Sonic Pi start): turns `strip :name do … end` into a live loop wrapped in controllable EQ, effects and level, routed to speakers and optionally headphones; reports activity to the hub.
- **Sonic Pi** makes all sound. **Link** keeps tempo, beat and bar aligned with Rekordbox.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | Python hub + browser window | Easiest graphics, but a browser tab to manage. |
| B | Logic in Sonic Pi, thin bridge for screen | Mapping runs among live loops: pressing Run can disturb it; hard to debug mid-set. Dropped. |
| **C** | **Python hub + native desktop window** | **Picked by the user.** One app, no browser tab; custom drawing costs more code than A. |

Toolkit for C: PySide6 (Qt). *Claude's call*: mature, good custom drawing (QPainter), MIDI/OSC work runs off the UI thread via signals.

## The mixer window

Layout picked by the user: mixer strips (option A of the mockups) with per-loop EQ curves (from option B). Mockup: `.superpowers/brainstorm/*/content/mixer-v3.html`.

**Top bar**
- Link BPM and peer count, bar and beat.
- Phrase counter: "bar 13 / 16" plus countdown to next phrase.
- Deck 2 status: CUE on/off, fader position.
- Clip warning (red) on the master.

**Deck 1 panel** (user picked): deck 1 fader and 3 EQ positions, drawn next to the Sonic Pi master so it's clear who owns the low end in a transition. Read-only.

**One strip per Sonic Pi loop**
- Name, ON/OFF.
- EQ curve with 3 draggable points: low, mid, high.
- Effect chain with "+ add fx" and remove.
- Step pattern: 16 cells for the current bar, lit where the loop triggered (user picked).
- Level meter (estimated) and volume fader.

**Master strip**
- EQ curve and fader mirror deck 2's hardware EQ knobs and channel fader.
- CUE button mirrors deck 2's headphone cue.

## Controls

| Control | Effect | Source |
|---|---|---|
| Deck 2 channel fader | Sonic Pi master volume (speakers) | Hardware or window |
| Deck 2 EQ hi/mid/low | Sonic Pi master EQ | Hardware or window |
| Deck 2 headphone CUE | Send Sonic Pi master to headphones (outs 3-4) as well | Hardware or window |
| Deck 2 pads 1-8 | Toggle strips 1-8 on/off (strip order = order registered) | Hardware or window |
| Strip EQ, fx, volume, on/off | That loop only | Window |
| Deck 1 fader/EQ | Display only | Hardware |

**Hardware vs screen** (*Claude's call*): last touched wins. When the screen has moved a value away from where a hardware knob sits, the knob takes over only once it passes the current value (soft takeover), so nothing jumps.

**Master EQ range** (*Claude's call*): matches a DJ mixer: knob at minimum fully cuts that band, center is flat, maximum is about +6 dB. Fixed bands like Rekordbox's (low, mid, high).

**Strip EQ curve** (*Claude's call*): for producing, points drag both ways: up/down sets gain, left/right sets frequency.

**CUE** (*Claude's call*, DJ standard): headphones get Sonic Pi **pre-fader, post-EQ**, so you can preview with the deck 2 fader fully down. Rekordbox's headphone mix knob only blends Rekordbox's own signals; Sonic Pi's cue level is the deck 2 fader-independent cue level in the window.

**Strip on/off** (*Claude's call*): mutes instantly; the loop keeps running in time, so turning it back on lands on the groove. Quantizing to the next bar can come later.

**Active song** (*Claude's call*): the most recently run `mix :name` is the active song; one song at a time.

**Pads** (*Claude's call*): only in Hot Cue pad mode (deck 2, channel 10, notes 0-7 in `midi_log.csv`; verify). Other pad modes are left to Rekordbox. With deck 2 empty, hot cue presses do nothing in Rekordbox.

**Known MIDI so far** (from `midi_log.csv`, `midi_log_slow.csv`): deck 2 is channel 2: fader CC 19/51, EQ hi/mid/low CC 7/11/15 with LSB 39/43/47 (14-bit). Deck 1 is expected on channel 1 with the same numbers (CC 19 seen there). Headphone CUE note not yet captured. The builder confirms with `hybrid_check.py midi --log`.

## Phrase counter

Link provides beat and bar (quantum 4) but not where Rekordbox's phrases start. *Claude's call*: phrases are 16 bars counted from a marked start; a "phrase start" button in the window (and a spare control, if one is free) sets bar 1 to the current bar. Default start: Link bar 0.

## Songs and the settings file

- A buffer declares its song at the top: `mix :deep_minimal`. *Claude's call* on the syntax.
- The hub loads `mixes/deep_minimal.mix.json` from this repo (Sonic Pi buffers aren't files, so settings live here). *Claude's call* on the location.
- The file holds, per strip: on/off, volume, EQ low/mid/high, effect chain with parameters; plus master values. Strips found in code but not in the file get defaults; strips in the file but not in code are kept, not shown.
- Saving: automatic on change (debounced), so nothing is lost if the app closes.
- Buffers without `mix` use a scratch mix that is not saved.

## Sonic Pi side

- `strip :name do … end` works like `live_loop` (same body, same `sync`/`sleep` rules) and adds: per-strip EQ, effect chain, level, routing to outs 1-2 and, when CUE is on, 3-4.
- Parameter changes must be heard within the 50 ms target, not at the next loop iteration: effect nodes are controlled live, not rebuilt each pass.
- Changing a strip's effect **chain** (add/remove) may apply at the next loop iteration (*Claude's call*; Sonic Pi can't splice live effects).
- Each strip reports to the hub: registration (name, order), each trigger with its time in the bar and amp (for step pattern and estimated meter).
- A metronome loop reports Link beat and bar to the hub.
- Loaded from `~/.sonic-pi/config/init.rb` via `run_file` of the library in this repo, so it survives Run and Stop.
- Plain `live_loop` buffers run as before and don't appear in the mixer.
- If the hub isn't running, strips play with values from their last update, or defaults.

## Constraints

- macOS, DDJ-400, Rekordbox Performance mode with LINK on, Sonic Pi 5.0.0 (desktop; audio device set in `~/.sonic-pi/config/v5-audio-settings.toml`).
- Sonic Pi listens for OSC on port 4560 (seen in its boot log).
- Headphone routing needs Sonic Pi to open 4 outputs: set `num_outputs = 4` in the v5 audio settings.
- **Meters and clip warning are estimates** from what Sonic Pi plays (trigger amps). Rekordbox's level is invisible. Exact levels need a loopback driver, out of scope.
- Python with `mido`, `python-rtmidi` (installed), plus PySide6 and an OSC library (to add).

## First step: spike before building

A short throwaway test, same style as checks 1-3, to settle the risky parts:

1. **Headphone sharing**: Sonic Pi on outs 3-4 while Rekordbox cues a track: both heard in headphones, no clicks, for 5 minutes.
2. **Live EQ latency**: a strip with live-controlled EQ; moving deck 2's EQ knob changes Sonic Pi's sound with no audible lag.
3. **Link beat to hub**: Sonic Pi reports bar/beat to a Python script that prints it in step with the music.

If 1 fails, CUE falls back to "Sonic Pi in headphones only, not speakers" or is dropped; that decision comes back to the user.

## Left to the builder

- OSC address scheme and message formats.
- Settings file schema details and version field.
- Which Sonic Pi effects appear in "+ add fx" (start with the ones used in the existing buffers: compressor, lpf, hpf, reverb, echo).
- Window styling (dark, readable in a booth), exact meter ballistics.
- Launch script (start hub + window; Rekordbox and Sonic Pi are started by hand).
- Tests: a self-check for the hub's state logic (soft takeover, file load/save, phrase counter).

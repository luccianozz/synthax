# DDJ-400 hybrid checks

Three checks decide whether the hybrid mode (Rekordbox on deck 1, Sonic Pi Studio on deck 2) gets built. Run them in order on the Mac with the DDJ-400 plugged in. Total time is about 30 minutes.

## Setup (once)

```
pip3 install mido python-rtmidi sounddevice numpy
python3 hybrid_check.py devices
```

`devices` should list a MIDI input and an audio output with "DDJ-400" in the name. If the names differ, pass part of the name with `--port` or `--device` below.

## Check 1: MIDI sharing (5 minutes)

1. Open Rekordbox in Performance mode with the DDJ-400 connected. Leave deck 2 empty.
2. Run `python3 hybrid_check.py midi --log midi_log.csv`
3. For two minutes: sweep the deck 2 channel fader slowly from bottom to top several times, turn its three EQ knobs, press a few pads (not in Sampler mode).
4. Watch Rekordbox's screen: deck 2's fader and knobs should move there too.

Pass: the summary says "Swept controls arrived smoothly with no gaps" and Rekordbox reacted during the run.

If nothing shows on channel 2, look at the summary table for the channel that moved and run again with `--channel` set to it. Keep `midi_log.csv`: it becomes the reference for the studio mode mapping.

## Check 2: audio sharing (10 minutes)

1. In Rekordbox, start a track on deck 1 at a normal level.
2. Run `python3 hybrid_check.py audio`
3. Listen on the speakers or headphones for 10 minutes: you should hear the track plus a quiet beep every second.

Pass: the summary reports 0 underflows, and you heard no clicks or dropouts in the track or the beep. If the device cannot be opened only while Rekordbox runs, check 2 fails.

## Check 3: Link sync (10 minutes)

1. In Rekordbox, turn on LINK in the global section, then LINK on deck 1, and play a track with a clear kick.
2. In Sonic Pi, set the audio output to the DDJ-400, paste `check3_link.rb` into a buffer and press Run. Sonic Pi 5 has no device picker: set `sound_card_name = "DDJ-400 Audio Out"` in `~/.sonic-pi/config/v5-audio-settings.toml` and restart it (it fails to boot if it falls back to a monitor's audio).
3. Listen for 10 minutes, and change the tempo once or twice. With deck LINK on, Rekordbox locks the deck's tempo slider: change the Link BPM in Rekordbox's global section, or run `set_link_bpm! 128` in another Sonic Pi buffer.

Pass: the Sonic Pi kick stays on the track's kick and follows tempo changes. If it is steady but on the wrong beat of the bar, uncomment `link_sync 4` (try 16 too). Rekordbox does not send Link start/stop, so `link_sync` may block forever.

## Results

| Check | Result | Notes |
| --- | --- | --- |
| 1. MIDI sharing | Pass | Deck 2 on ch 2. Slow sweeps: max jump 1 (fader), 3-4 (EQ), 0 big jumps. Fast knob turns jump up to 23. Rekordbox reacted. Logs: `midi_log.csv`, `midi_log_slow.csv` |
| 2. Audio sharing | Pass | 10 min, 413550 callbacks, 0 underflows. No clicks heard in track or beep. |
| 3. Link sync | Pass | 10 min at 126 BPM. Kick stayed on the track's kick, tick on beat 1. Tempo changes followed both ways. Worked without `link_sync` (it blocks with Rekordbox). |

All three pass: hybrid mode is built in M5. Any failure: studio mode stays the way to play.

### Spike (hybrid mode build, 2026-12-05)

| Check | Result | Notes |
| --- | --- | --- |
| MIDI capture | Pass | Deck 2 CUE: ch 2 note 84. Deck 2 pads (HOT CUE): ch 10 notes 0-7. Deck 1: ch 1, CC 19 fader, CC 7/11/15 EQ. Log: `spike/midi_capture.csv` |
| Headphone sharing | Pass | Sonic Pi on outs 3-4 and Rekordbox cue both in headphones, no clicks. |
| Strip mechanics | Pass, with fixes | Live EQ control works. Sonic Pi handles about one OSC message per loop pass, so the hub sends at most 20 updates/s per control. Send to `127.0.0.1`, not `localhost` (it resolves to IPv6). |
| Link and hit timing | Pass | Hits arrive 0.13 beat early, steady: `HIT_OFFSET_BEATS` in `hybrid/hub.py`. |
| M6 MIDI capture (2026-12-06) | Pass | Tempo slider ch 2 CC 0/32 (bottom = 127 = faster). SHIFT ch 2 n63. Crossfader ch 7 CC 31/63 (left = 0). BEAT FX on ch 5: CH SELECT n16 = 1, n17 = 2, n20 = MASTER; FX ON n99; level CC 2/34; BEAT ◀ n74, ▶ n75. LOOP IN/OUT/4BEAT ch 2 n77/n16/n17. Log: `spike/midi_m6.csv` |
| M8 BEAT JUMP pads (2026-12-06) | Pass | Deck 2 pads in BEAT JUMP mode: ch 10 notes 32-39 (pad 1 = 32). Log: `spike/midi_m8.csv` |
| M6 LEDs | Pass | Deck 2 CUE: ch 2 n84 vel 127. Deck 2 pads: ch 10 notes 0-7 vel 127 (deck 1 pads: ch 8). SHIFT+pad sends ch 11. With Rekordbox running the hub's 2 s refresh keeps them right; Rekordbox darkens them only while SHIFT is held. Without any host the DDJ-400 starts a demo light show after a while, which confuses LED tests. |
| M11 spike 0: Sonic Pi reads Link (2026-12-06) | Pass | With Sonic Pi's Link button on, `link` wakes one Link bar apart and its OSC lands 10-40 ms before the hub's bar boundary (hub phase 3.96-4.00); `beat` after `link` is the Link beat. `link` targets the next boundary at least 0.5 s after *real* time (back-to-back calls repeat a bar), so strips derive their bar with `@link_api.link_get_beat_at_clock_time(logical time)` and wait with `sleep` to the boundary in `with_bpm :link`. Absolute beat numbers differ per peer, so the hub still sends which bar is bar 1 (`/mix/start`). No per-bar cues; spike 1 dropped. Script: `spike/m11_link_beat.py` |
| M11 MIDI capture (2026-12-06) | Pass | SHIFT + deck 2 CUE: ch 2 note 104 (CUE alone stays note 84). Log: `spike/midi_m11.csv` |
| M11 blocks end to end (2026-12-06) | Pass | `demo_blocks.rb`: timeline rows and blocks, hat enters on the downbeat of bar 3 (by ear), SHIFT + CUE moves bar 1 and the hat re-enters at the new bar 3, re-Run with `from: 2` keeps counting and redraws, Stop + Run resumes from the mark, pads mute inside a block, `demo_deep_minimal.rb` plays as before. Hub restart showed the wrong bar at first: hello was sent before Link had peers, so Sonic Pi's bar answer was dropped; fixed by asking again when Link joins. After the review pass (hub never marks on the hello's `/hub/song`, positions sent as fractional bars) a relaunch mid-song kept the hat in and the bar matched. |
| M12 spike: Sonic Pi loopback (2026-12-06) | Pass | BlackHole 16ch as the Mac's default output, Sonic Pi on the aggregate **Sonic Pi Out** (DDJ-400 1-4 clock, BlackHole 16ch 5-20 with drift correction), `num_outputs = 8`, `sound_card_sample_rate = 44100`. Tone on Sonic Pi output 7: BlackHole 3-4 peak 0.354, BlackHole 1-2 unchanged (deck 1, 0.37-0.39); output 3 reaches the headphones and not BlackHole; speakers clean. Rekordbox had to be restarted after the default output changed (its own "rekordbox Aggregate Device" follows the default output at launch: keep it). Script: `spike/m12_loop_out.py` |
| M12 deck 1 mix gain (2026-12-06) | 1.0 | PC MASTER OUT peaks 0.35-0.37 whether the DDJ-400 MASTER LEVEL knob is at red or at half: the knob acts after the digital stage, so PC MASTER OUT is what Rekordbox sends into the DDJ and the digital sum needs no gain. |
| M12 without the DDJ-400 (2026-12-06) | Needs the switch | Sonic Pi Out without the DDJ-400 never starts its audio thread (no clock). A second aggregate **Sonic Pi Laptop** (MacBook Pro Speakers 1-2 clock, BlackHole 16ch 3-18), `num_outputs = 6`, loop copy on output **5** = BlackHole 3-4: boots, plays on the Mac speakers, tone on BlackHole 3-4 (0.354). Each failed boot leaves its audio server running: `pkill -f "Sonic Pi - SuperSonic"` before the next try. |
| M12 end to end (2026-12-06) | Pass | Sonic Pi rebooted on Sonic Pi Out: init.rb set `$__mix_loop_out = 7`; `demo_deep_minimal.rb` on BlackHole 3-4. Master CLIP lit real (not "est."): Sonic Pi's own mix peaked 1.1-6.2, i.e. up to +15 dB over full scale with deck 2's fader up and EQ centred (the demo's levels are hot); deck 1's CLIP stayed off; MIX CLIP lit. Fader down: master meter to 0. Stop: meter to 0, no "Sonic Pi silent" note. Mac output on the speakers: "deck 1 silent". After Sonic Pi's restart the Link session took its 60 BPM; reset with the mixer's tempo box, and the hat loop died once during that glide (the known tempo-jump pitfall), not again in 2 minutes at steady tempo. |
| M13 deferred minors (2026-12-06) | Pass | Ten-strip check song: `strip :y, from: "3"` logs `mixer: blocks ignored for y`; `strip :x, to: 2` plays bars 1-2 only; `(ring …).tick` shows `tick :default` and `tick(:bar)` shows `tick :bar` in the Inspector; a zero-argument `with_fx` lambda runs; the timeline's ten rows scroll and stay readable. Without the mixer, Stop + Run restarts at bar 1 (181 → 1.6) and a re-Run while playing keeps counting (5.8 → 7.1). Found: a Run that builds many mixer chains at once (ten strips, or any Run while Sonic Pi's audio server has paused after a minute idle) can lose loops to "thread got too far behind time"; a re-Run that builds nothing is clean. Not changed by M13. |
| M14 late loops (2026-12-06) | Pass | Each `with_fx` waits for the server twice (≈ 50 ms at buffer 1024), so a strip's chain costs ≈ 620 ms at Run while the Run's clock stands still (10 strips: 6.2 s). A pass more than 0.25 s late now skips to the next Link bar. Fresh ten-strip Run: 0 timing errors, 10/10 loops alive, all ten joined late (before: 5 died). Run after the audio server's idle pause: 0 errors (before: 1). Demo: all four strips play, kick on Rekordbox's kick. |

## Hearing Rekordbox (M9): the live waveform and real meters

The mixer can hear Rekordbox's master through a virtual loopback and show a live
waveform of deck 1 (coloured by frequency content: dark green = bass, green = mids,
pale = highs) with the Link beat grid, a real DECK 1 level meter, a real CLIP light,
and a spectrum behind the master EQ. Setup, once:

1. `brew install blackhole-2ch`, then `sudo killall coreaudiod` (or reboot) so the
   device appears. Check with `python3 hybrid_check.py devices`.
2. **System Settings → Sound → Output → BlackHole 2ch** (the Mac's default output).
3. **Rekordbox → Preferences → Audio → Configuration**: Audio = **DDJ-400**, and switch
   **PC MASTER OUT** on ("Output audio from the computer's built-in speakers and your DJ
   equipment"). Rekordbox then mirrors its master to the default output, i.e. BlackHole,
   while master and headphones stay on the DDJ-400.

That is the whole recipe. **Do not** route Rekordbox through a Multi-Output or Aggregate
device: Rekordbox only offers the DDJ-400's named channel pairs, a 2-channel device loses
the headphone cue, and a mis-clocked aggregate left the controller distorted until it was
unplugged. If the DDJ-400 ever sounds wrong: Rekordbox Preferences → Audio →
**Reset to defaults**, then unplug and replug the controller.

Without the loopback (PC MASTER OUT off, or another default output) the mixer says
"no loopback (meters estimated)" and keeps working with estimates.

### Sonic Pi too (M12)

With BlackHole **16ch** the loopback carries Sonic Pi on its own pair, so the master
meter, its CLIP light and the spectrum behind the master EQ are real, and a **MIX CLIP**
light shows when deck 1 + Sonic Pi together clip the DDJ-400's input. Per-strip meters
stay estimates. Setup, once:

1. Install the driver: `brew install blackhole-16ch` (if no "BlackHole 16ch" device
   appears, run its installer: `sudo installer -pkg "$(brew --prefix)/Caskroom/blackhole-16ch/*/BlackHole16ch-*.pkg" -target /`),
   then `sudo killall coreaudiod`.
2. **System Settings → Sound → Output → BlackHole 16ch** (replaces BlackHole 2ch), then
   restart Rekordbox so PC MASTER OUT follows it (lands on BlackHole 1-2). Leave the
   "rekordbox Aggregate Device" alone: Rekordbox makes and uses it.
3. **Audio MIDI Setup → + → Create Aggregate Device**, named **Sonic Pi Out**: tick
   **DDJ-400 Audio Out** first, then **BlackHole 16ch**; clock (Sync Source) DDJ-400;
   drift correction on the BlackHole row. Creating it may make it the Mac's default
   output: set the output back to BlackHole 16ch.
4. For playing without the controller, a second one, **Sonic Pi Laptop**: **MacBook Pro
   Speakers** first (clock), then **BlackHole 16ch** with drift correction.
5. `~/.sonic-pi/config/v5-audio-settings.toml`: `sound_card_name = "Sonic Pi Out"`,
   `sound_card_sample_rate = 44100`, `num_outputs = 8`.
6. Quit Sonic Pi, open it again, switch Link on, Run your song.

**With or without the controller:** `python3 -m hybrid.sonic_pi_audio ddj` or `laptop`
switches Sonic Pi between the two aggregates (Sonic Pi Out does not start without the
DDJ-400: it has no clock). Quit and reopen Sonic Pi after switching. In laptop mode there
is no headphone cue (the strips build no CUE node there). If Sonic
Pi then fails to boot, a failed boot left its audio server running: run
`pkill -f "Sonic Pi - SuperSonic"` and open it again.

The top bar says which side is missing: "deck 1 silent" (PC MASTER OUT / Mac output),
"Sonic Pi silent" (only while strips play with the deck 2 fader and crossfader open: check
the aggregate). An idle or faded-out Sonic Pi is not a fault. `strip.rb` reads which
aggregate Sonic Pi runs on from the toml once per boot, so restart Sonic Pi after switching.

**Tempo:** with LINK on, Rekordbox keeps a newly loaded track at the session tempo. Type
the track's BPM in the mixer's top-bar box and click **Set**: the session glides there
over 2 s (a jump would make Sonic Pi's loops fall behind and die).

## Producing: the Inspector (M10)

Click **Inspector** in the top bar. The panel shows, live and without changing your code:

- **SONG**: every `set` key with its value (your `kill_*` / `mix` switch tables). The box
  next to a key is editable: type `1`, `0.5`, `true`, `:sym` or text and press Enter; it
  is applied in Sonic Pi at once (live only, not saved).
- **Per strip**: the last `synth` / `sample` / `play` call with its options, with later
  `control` changes overlaid (the kick reads `note 25` while it plays d1); the code's own
  `with_fx` with their options; tick counters by name (`tick :bar`, and `ring.tick` /
  `[...].tick` as `tick :default` or their key); `play` shows one row per synth with the
  note as an option. Calls outside any strip (plain
  `live_loop` songs, `in_thread`) appear under **(other)**.

Values flash when they change. Reports are rate-limited to 4 per second per setting, so
busy loops aren't slowed. The hooks live in `sonicpi/strip.rb`; after editing it, Stop,
`run_file` it once, and Run your song.

## Arranging: blocks (M11)

A strip can play only between bars of the song, "like blocks in Ableton, but from code":

```ruby
strip :hat, from: 3 do … end                 # from bar 3 on
strip :sub, from: 5, to: 12 do … end         # bars 5 to 12 (inclusive: 8 bars), then silent
strip :drone, blocks: [[9, 16], [25, nil]] do … end   # two blocks, the second open-ended
strip :pad, to: 16 do … end                  # bars 1 to 16
```

A block option Sonic Pi can't use (`from: "17"`, `to:` before `from:`) is ignored, the
strip plays always, and Sonic Pi's log says `mixer: blocks ignored for <strip>: …`.

- Bars are 1-based and count from the **song start**: the **Phrase start** button in the
  window or **SHIFT + deck 2 CUE** on the controller, taken on the nearest bar boundary
  (press just before beat 1 and that bar is bar 1). Until you mark, the first Run marks the
  bar it landed in. Marking again moves bar 1; strips follow on the next bar.
- A block starts on beat 1 of its bar with the pattern at its start (Sonic Pi reads the Link
  grid itself). It ends at the end of the pass that reaches its last bar, so a 2-bar
  pattern finishes.
- Re-Run keeps the arrangement (edit `from:` while playing and Run again). Stop + Run
  resumes from the current bar once you have marked bar 1; before any mark, a Run after
  Stop starts again at bar 1. A strip without blocks plays as before, never waits.
- The **timeline** under the strips shows one row per strip, blocks lit while playing, the
  playhead at the current bar; the top bar shows "bar N"; with many strips it scrolls.
  Without the mixer, bar 1 is the bar the Run started in, and a Run after Stop starts
  again at bar 1 (a re-Run while playing keeps counting); without Link peers the mixer
  neither marks nor sends.
- **Jump:** click a bar in the timeline to play from it: the next bar line becomes that bar (a real mark, so a re-Run keeps it). Needs Link peers.
- Demo: `sonicpi/demo_blocks.rb`.

## Hybrid mode: how to run

1. **Rekordbox**: Performance mode, LINK on (global section). Keep **deck 2 empty and paused**: its pads and fader also drive the Sonic Pi mixer, and a track on deck 2 plays when you press a pad.
2. **Sonic Pi 5**: the strip library loads at start from `~/.sonic-pi/config/init.rb`. After a restart, switch on **Link** in Sonic Pi's toolbar (it shows 60 BPM when off). Audio device and 4 outputs are set in `~/.sonic-pi/config/v5-audio-settings.toml`.
3. **Mixer**: `python3 -m hybrid`.
4. Run a song buffer, e.g. `sonicpi/demo_deep_minimal.rb`.

Write songs with `song` and `strip`:

```ruby
song :my_track            # settings saved in mixes/my_track.mix.json

strip :kick do            # like live_loop; the mixer controls its EQ, effects, volume
  use_bpm :link
  sample :bd_haus
  sleep 1
end
```

| Control | Does |
| --- | --- |
| Deck 2 fader | Sonic Pi master volume (speakers) |
| Deck 2 EQ HI/MID/LOW | Sonic Pi master EQ (LOW fully left = bass kill) |
| Deck 2 headphone CUE | Sonic Pi in headphones (pre-fader) |
| SHIFT + deck 2 CUE | Mark the song start: this bar is bar 1 for blocks and the phrase counter |
| Deck 2 pads 1-8, HOT CUE mode | Strips 1-8 on/off, landing on the next beat (SHIFT + pad: next bar); the ON button blinks until it lands; pad lights show the state |
| Deck 2 tempo slider | Link session tempo, ±8 % around the centre (Rekordbox's deck follows too, since LINK is on). **Centre tempo** in the window re-centres |
| Crossfader | Sonic Pi on the deck 2 side, constant-power curve |
| BEAT FX (CH SELECT on **2**): FX ON, level knob, BEAT ◀ ▶ | Echo / low-pass / high-pass / reverb on Sonic Pi (type chosen in the window). On 1 or MASTER the hub ignores the section and Rekordbox uses it |
| Deck 2 pads in **BEAT JUMP** mode | Scenes: pad = recall on the next bar (or phrase, chosen in the window); **SHIFT + pad** = save the current mix into that slot |
| Window | Per-strip EQ curve, effects, volume, on/off; phrase start; timeline of blocks; deck 1 levels; scenes bar (click recall, right-click save, double-click rename); song browser (double-click runs a song in Sonic Pi, Stop all, Record) |

Things to know:

- **Without the DDJ-400 plugged in**, run `python3 -m hybrid.sonic_pi_audio laptop` and reopen Sonic Pi (it plays on the Mac speakers and still feeds the loopback); `... ddj` when the controller is back.

- **Starting a song** builds each strip's mixer chain (about 0.6 s per strip, so a ten-strip song takes a few seconds). Strips that start late join at the next bar (Sonic Pi's log says `mixer: <strip> started late, joining at the next bar`) instead of stopping with "thread got too far behind time".
- **Lights**: the hub drives deck 2's pad and CUE lights and refreshes them every 2 s, so they always show the mixer's state while it runs.
- **Strips are channel strips**: the mixer chain around each loop is built once per Run and lives with the loop (M7), so mute, fader, EQ and beat FX act instantly, tails included. Effects you add from the window ("+ add fx") are rebuilt each loop pass, so adding or removing one lands at the strip's next pass.
- **Tempo**: never step the Link tempo in one jump (e.g. from code): Sonic Pi's loops throw "thread got too far behind time" and die. The slider is gradual and safe.
- **Scenes** hold each strip's on/off, volume, EQ and effects plus the beat FX, not the physical fader/EQ/CUE/crossfader. They live in the song's mix file.
- **Recording** captures Sonic Pi only (Rekordbox's audio isn't reachable until M9), to `~/DJMusic/sets/<date>.wav`. The song browser lists `sonicpi/*.rb`, Sonic Pi's buffers 0-9 and any folders in a `hybrid.toml` (`songs_dirs = [...]`) next to `mixes/`.
- **After a mixer restart**, Sonic Pi keeps its last master volume until deck 2's fader moves. The window's error label shows Sonic Pi runtime errors; a successful Run clears it.
- **Don't `define :song` or `:strip`** in your own buffers: a Sonic Pi `define` replaces the library function for every buffer until Sonic Pi restarts. (The library avoids `mix` for this reason: your techno toolkit defines it.)
- Strips remember on/off and settings across Run. A strip muted with a pad stays silent after Run until you press its pad again.
- Meters and the clip warning are estimates from what Sonic Pi plays; Rekordbox's level isn't included.
- After editing `sonicpi/strip.rb`, restart Sonic Pi (or `run_file` it once from an empty buffer, then Run your song).

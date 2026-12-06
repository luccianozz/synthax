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

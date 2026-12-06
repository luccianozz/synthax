# M11 Blocks: design

Date: 2026-12-06. Status: draft for approval. Builds on v2 (M6-M9) and M10 (Inspector).

## Intent

Today a `strip` plays from the moment you press Run, forever. The user wants to arrange
in time, "like producing in blocks in Ableton, but still from code": a full track where
every strip has its place, and, while jamming over a Rekordbox track, "the hat comes in
at bar 17". The user's choices: bars count from the hub's song-start mark (not from
Run), and a block starts **exactly on the bar**.

## Goals

- `strip :hat, from: 17, to: 64 do … end`: the strip plays bars 17 to 64 of the song
  and is silent and idle outside. Several blocks: `blocks: [[17, 32], [49, 64]]`.
- Bar 1 is the hub's **song start** mark (today's "Phrase start" button; a controller
  button for it too). Re-Run keeps the arrangement; marking again moves it.
- A block starts on beat 1 of its `from` bar with the strip's pattern at its start
  (same accuracy as the quantized pads, which land on the Link grid).
- A **timeline** in the window: one row per strip, bars across, blocks drawn, a
  playhead at the current song bar; the top bar shows the song bar.
- Works without the hub: bars then count from Run (bar 1 = the Run's first pass).
- Existing songs unchanged: a strip without blocks never waits.

## Non-goals

- Editing blocks from the window (the code is the source of truth; the Inspector
  shows what the code says).
- Blocks on plain `live_loop`s or `in_thread` (strips only).
- Tempo changes, repeats, nested arrangements, bar lengths other than 4 beats.
- Stopping a block in the middle of a pass: a block ends at the pass boundary after
  its `to` bar (a 2-bar pattern finishes its 2 bars). *Claude's call*: keeps patterns
  whole; sub-bar loops are exact anyway.

## Anti-goals

- Anything per beat or per bar over OSC: the hub sends the mark, nothing periodic.
- A strip that is inside its block getting later or jittery because of the check.
- A waiting strip burning CPU (polling with short sleeps): it must block on a cue.
- A strip's loop dying because a block check raised (guard everything).

## How it works

```
Hub (Qt thread)                                   Sonic Pi (strip.rb)
"Phrase start" / controller / first /hub/song
   start_bar = nearest Link bar; song_bar = link_bar - start_bar + 1
   ──OSC──▶ /mix/start pos  (the hub's song position now, in bars, fractional)
                                                   __mix_in_start: $__mix_start_bar = round(link beat now / 4 - pos + 1)
                                                   strip wrapper, each pass:
                                                     no blocks           → body (as today)
                                                     bar(logical time) inside a block → body
                                                     outside             → with_bpm :link { sleep to next bar }, re-check
/hub/register name order blocks_json ◀──OSC──  strip :hat, from:, to:, blocks:
/hub/bar_is n (on hello)             ◀──OSC──  song bar at real now, so a restarted hub adopts the mark
Window: TimelineWidget (rows = strip order, blocks, playhead), top bar "bar 29"
```

- **Spike 0 result (2026-12-06).** Sonic Pi 5 reads Link itself: `link` wakes on the shared
  bar boundary (its OSC lands 10-40 ms before the hub's boundary, sound is scheduled on it
  exactly), and `@link_api.link_get_beat_at_clock_time(t)` gives the Link beat at any wall
  time. So the hub sends **no per-bar cues** and measures no lead; spike 1 is dropped.
  What Link does not share is absolute beat numbers (each peer counts its own), so the hub
  tells Sonic Pi once which bar is bar 1.
- **Which bar a pass is in.** A running strip lives in logical time (`sched_ahead_time`
  ahead of the sound). The wrapper maps its logical time to the Link beat
  (`link_get_beat_at_clock_time(logical time + sched_ahead_time)`, a 0.02-beat tolerance
  for boundary rounding) and `song_bar = floor(beat / 4) - $__mix_start_bar + 1`. Block
  exits are exact at pass boundaries whatever the song's `use_sched_ahead_time`.
- **Waiting.** Outside its blocks the strip sleeps to the next bar boundary from its
  logical time (re-reading its blocks each bar, so a re-Run reaches a waiting strip), inside `with_bpm :link` so the sleep is in Link beats and follows tempo
  changes, then re-checks (one wake per bar, no polling). It never calls `link`: `link`
  targets the next boundary at least 0.5 s after *real* time, which from a pass boundary
  can skip a bar. A waiting strip re-checks every bar, so moving the mark takes effect on
  the next bar.
- **The mark.** The hub keeps `start_bar = None` until marked. Marking takes the nearest
  bar boundary and sends `/mix/start pos`, the hub's song position *in bars, fractional*
  (1.0 = start of bar 1); Sonic Pi sets `start = round(own position in bars - pos + 1)`,
  so the latency between the two readings cancels and the bar is never off by one (whole
  bar numbers would race around the half-bar point). Every `/hub/song` while marked
  re-sends `/mix/start`, so re-Run keeps the arrangement. The hub never marks on a
  `/hub/song` (the hello answer sends one too: marking there would reset Sonic Pi mid-song);
  unmarked, it adopts Sonic Pi's start instead: `song` sends `/hub/bar_is pos` after
  `/hub/song` (so "the first Run's bar is bar 1" is Sonic Pi's call, both sides agree), and
  `/mix/hello` is answered with it too, so a restarted hub adopts `start_bar`. Once marked
  the hub ignores `/hub/bar_is`. Without Link peers the hub neither marks nor sends, and
  asks Sonic Pi again (`/mix/hello`) when Link joins. The mark is session-only.
- **Without the hub.** `song` sets `$__mix_start_bar` to the Link bar of its own logical
  time when no `/mix/start` has arrived, so bars count from the Run. Sonic Pi's Link runs
  alone too (its own tempo), so the same code works with no peers.
- **Register.** `/hub/register name order blocks_json` (JSON list of `[from, to]`,
  `to` may be `null`); the hub keeps blocks per strip for the timeline, never in the mix
  file (they come from the code each Run).
- **Song bar.** 1-based, `to` inclusive (`from: 17, to: 64` plays 48 bars). *Claude's call*:
  reads like "bars 17 to 64" and matches the phrase counter ("bar 3 / 16").
- **Marking the start from the controller.** A deck-2 button the hub does not use yet,
  captured from the DDJ-400 as in M6/M8 (*builder's choice, verified with the user*;
  candidates: SHIFT + CUE on deck 2, or deck 2 PLAY while deck 2 stays empty).

## The window

Below the strips (same order), bars across, 16 bars per phrase as a lighter grid line:

```
bar      1       9       17      25      33      41      49      57      65
kick     ████████████████████████████████████████████████████████████████
hat                      ████████████████████████████████████████████
sub      ████████████████                ████████████████████████████████
drone                                            ████████████████████████
                                  ▲ bar 29
```

Blocks lit while playing, grey outside, a strip without blocks shows a full bar. The
view spans the last block (minimum 32 bars) and scrolls, never zooms out, to keep the playhead visible.
Top bar: "bar 29" next to the phrase counter; "—" before any mark and without Link.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A** | **Sonic Pi enforces blocks on its own Link read; the hub sends the song-start mark once** | Starts on beat 1 with the pattern at its start; no hub timing path at all; works alone with its own count. **Picked** (originally with per-bar hub cues; spike 0 removed them). |
| B | Hub mutes/unmutes strips on schedule (Scheduler + existing mute) | No Sonic Pi change, but the loop runs underneath: a 2-bar pattern can come in mid-pattern; nothing works without the hub. |
| C | Sonic Pi counts bars from Run, no hub involvement | Self-contained, but bar 17 cannot line up with the Rekordbox track and re-Run resets the song. Ruled out by the song-start choice. |

## Constraints

- All CLAUDE.md pitfalls: nothing raises in a live_loop (`__mix_guard`); `Numeric#clamp`
  is one-argument; `define` collisions (names stay `__mix_*`); about one OSC message per
  loop pass; 127.0.0.1.
- Waiting uses `sync` (blocks the thread until the cue), never a sleep-and-poll.
- The Sonic Pi side keeps working after Stop and re-Run exactly as strips do today
  (chain kept, body redefined), including the bar clock loop.
- No change to the mix file schema; no new dependencies.

## Spikes first

0. **Can Sonic Pi read the Link beat itself?** Done 2026-12-06: yes (README results,
   `spike/m11_link_beat.py`). Spikes 1 and 2 (bar-cue lead, cue latency) are moot: no cues.
1. **Logical-time bar read** (live, inside Task 2): confirm a strip's
   `link_get_beat_at_clock_time(logical time + sched_ahead)` lands on an integer bar after
   `sleep` to the boundary, and that `with_bpm :link { sleep }` follows a tempo change.

## Left to the builder

- Exact OSC field shapes, the bar clock loop's "did a cue arrive" test, the timeline
  widget's drawing details, which deck-2 button marks the start.
- Tests: Ruby checks (`strip_check.rb`) for the block check, waiting to the next bar,
  the start mark, blocks in register; hub tests for the mark, `/mix/start`, song bar
  maths and register parsing; offscreen tests for the timeline and top bar;
  end-to-end with the demo: `strip :hat, from: 3` after marking the start, hat enters
  on beat 1 of bar 3 (recording as in M9), re-Run keeps the arrangement, Stop + Run
  still works, a song without blocks plays as before.

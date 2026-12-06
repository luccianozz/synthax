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

- Anything per beat over OSC: one bar cue per bar is the budget.
- A strip that is inside its block getting later or jittery because of the check.
- A waiting strip burning CPU (polling with short sleeps): it must block on a cue.
- A strip's loop dying because a block check raised (guard everything).

## How it works

```
Hub (Qt thread)                                   Sonic Pi (strip.rb)
Link bar b  ──▶ song_bar = b - start_bar + 1
   Scheduler fires at Link's time for the bar,
   early by the measured lead (spike 1)   ──OSC──▶  /mix/bar n  → $__mix_bar = n; cue :__mix_bar
"Phrase start" / controller button ──▶ start_bar = current bar (next cue carries it)
                                                   strip wrapper, each pass:
                                                     no blocks           → body (as today)
                                                     bar inside a block  → body
                                                     outside             → sync :__mix_bar, re-check
/hub/register name order blocks_json ◀──OSC──  strip :hat, from:, to:, blocks:
Window: TimelineWidget (rows = strip order, blocks, playhead), top bar "bar 29"
```

- **Bar cue timing.** The hub schedules the next bar cue after each one fires (key
  `"bar"` in the existing `Scheduler`), early by a measured lead. The pads' lead
  (`HIT_OFFSET_BEATS`) was measured for `use_real_time` control loops; a strip's body
  plays through Sonic Pi's scheduler (`sched_ahead_time`, 0.5 s by default), so the
  lead for bar cues is different and must be **measured in a spike** (spike 1 below),
  then stored as a constant next to `HIT_OFFSET_BEATS`. Without Link peers the hub sends
  no bar cues (it cannot place them) and Sonic Pi counts for itself.
- **Sonic Pi's bar clock.** A `__mix_bar_clock` loop (started by `song`, survives Stop
  like the control loops) sleeps one bar at a time: if a hub cue arrived during the last
  bar it does nothing, otherwise it advances `$__mix_bar` itself and fires
  `cue :__mix_bar`. So with the hub the bars are the hub's, alone they count from Run.
  `song` resets `$__mix_bar` to 1 only when no hub bar is known.
- **Strip wrapper.** `strip` stores the blocks in `$__mix_blocks[name]` (empty = always).
  Each pass: if the pass's bar is inside a block, run the body; else `sync :__mix_bar`
  and check again. The check is a few integer compares inside `__mix_guard`; a strip
  with no blocks skips it entirely.
- **Which bar a pass is in** (*Claude's call*): a running strip lives in logical time,
  `sched_ahead_time` ahead of the sound, while the cue loop sets `$__mix_bar` in real
  time; reading the global mid-run could be a bar off at a block's end. So the strip
  derives its bar from its own logical time: when it wakes on a cue it takes
  `$__mix_bar` and notes its logical time (`vt`); on later passes
  `bar = bar_at_cue + ((vt - vt_at_cue) / 4).floor`. Block exits are then exact at pass
  boundaries whatever the lead or the song's `use_sched_ahead_time` (which the wrapper
  respects, never pins). The global is only read when waking.
- **Register.** `/hub/register name order blocks_json` (JSON list of `[from, to]`,
  `to` may be `null`); the hub keeps blocks per strip in `MixerState` for the
  timeline, never in the mix file (they come from the code each Run).
- **The mark.** The hub keeps `start_bar = None` until marked. Marking takes the
  nearest bar boundary (a press just before beat 1 means that bar, not the one ending).
  If a song registers (`/hub/song`) while unmarked, the hub marks the bar the Run
  landed in, so with the hub and no mark bars still count from the first Run (the
  fallback the user accepted); pressing "Phrase start" later moves bar 1. The mark is
  session-only (not in the mix file); on `/mix/hello` Sonic Pi answers with its current
  bar (`/hub/bar_is n`) and a restarted hub derives `start_bar` from it, so the window
  and the strips agree after a hub restart. *Claude's calls.*
- **Song bar.** `song_bar = link_bar - start_bar + 1`, 1-based: `from: 17` means the
  17th bar after the mark, the start of the second 16-bar phrase. `to` is inclusive
  (`from: 17, to: 64` plays 48 bars). *Claude's call*: 1-based inclusive reads like
  "bars 17 to 64" and matches the phrase counter ("bar 3 / 16").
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
view scrolls to keep the playhead visible and spans the last block (minimum 32 bars).
Top bar: "bar 29" next to the phrase counter; "—" before any mark and without Link.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A** | **Sonic Pi enforces blocks; the hub sends one timed cue per bar** | Starts on beat 1 with the pattern at its start; uses the proven hit timing path; works alone with its own count. **Picked.** |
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

0. **Can Sonic Pi read the Link beat itself?** Check 3 found `link_sync` blocks with
   Rekordbox, which is why the hub sends bar cues; if Sonic Pi 5 exposes a
   non-blocking Link beat/phase read, strips can align on it directly (the hub cue then
   carries only the bar number, the lead constant and spike 1 disappear). Ten minutes
   to try before spending spike 1.
1. **Bar-cue lead** (throwaway, `spike/`): hub-side script sends `/mix/bar` at Link's
   bar time with a candidate lead; a strip with `from: 2` plays a click on its first
   pass; record BlackHole (as in M9) and measure the click against the Rekordbox beat;
   adjust until within the pads' accuracy. Result becomes the constant.
2. **Cue latency inside Sonic Pi**: confirm `sync :__mix_bar` fired from an OSC control
   loop (`use_real_time`) wakes a normal live_loop within a few ms, and what logical
   time the woken thread gets (affects whether the body's first `sleep` lands right).

## Left to the builder

- Exact OSC field shapes, the bar clock loop's "did a cue arrive" test, the timeline
  widget's drawing details, which deck-2 button marks the start.
- Tests: Ruby checks (`strip_check.rb`) for the block check, waiting/resuming on the
  cue, the standalone bar count, blocks in register; hub tests for the bar scheduler,
  song bar maths and register parsing; offscreen tests for the timeline and top bar;
  end-to-end with the demo: `strip :hat, from: 3` after marking the start, hat enters
  on beat 1 of bar 3 (recording as in M9), re-Run keeps the arrangement, Stop + Run
  still works, a song without blocks plays as before.

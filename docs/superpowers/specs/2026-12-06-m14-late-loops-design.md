# M14 Late loops catch up to the next bar: short design

Date: 2026-12-06. Approved in conversation (approach A).

## Problem (measured)

Each `with_fx` creates two node groups and waits for the server to confirm each; the
server answers once per audio buffer (1024 samples at 44.1 kHz ≈ 23 ms), so one effect
costs ≈ 50 ms and a strip's mixer chain (≈ 12 effects) ≈ 620 ms of real time. The Run's
logical clock does not move meanwhile: strip 4 starts ≈ 2.5 s late, strip 10 ≈ 6.2 s.
Sonic Pi raises "thread got too far behind time" when, after a sleep, a thread's logical
time is more than `sched_ahead + 1` (1.5 s) behind real time. Waking the paused audio
server after an idle minute adds to it. A re-Run that keeps the chains costs ≈ 10 ms per
strip and is clean.

## Approaches

| | Approach | Trade-off |
|---|---|---|
| **A** | **A late pass skips forward to the next Link bar ahead of real time** | Fixes any number of strips and the idle wake-up; late strips enter one bar later. **Picked.** |
| B | Smaller audio buffer (256) | 4× cheaper effects, but neither the idle case nor big songs; crackle risk on the aggregate. |
| C | Fewer nodes per strip | Halves the cost; undoes M7's instant FX switching and the -60 dB kill. |

## Design

- In the strip wrapper, first thing each pass, inside `__mix_guard`: if the thread's
  logical time is more than `MIX_LATE_SECONDS = 0.25` behind real time, sleep (in
  `with_bpm :link`) to the first Link bar boundary at or after
  `real-time Link beat + (sched_ahead + 0.1 s) × beats/s`, measured from the pass's own
  logical Link beat. The sleep lands ahead of real time, so Sonic Pi does not raise, and
  the pass starts on a bar line. Then the block wait runs as today.
- Real time from `Process.clock_gettime(Process::CLOCK_REALTIME)` (`Time.now` is Sonic Pi's
  logical time inside threads).
- Each catch-up prints `mixer: <strip> started late, joining at the next bar` once per
  strip per Run (cleared by `song`).
- Unchanged: the chain-building cost; healthy passes (they run ahead of real time).

## Constraints

Nothing raises in a live_loop (inside `__mix_guard`); the check costs two clock reads per
pass, Link is only read when late; songs without blocks or late passes behave as before.

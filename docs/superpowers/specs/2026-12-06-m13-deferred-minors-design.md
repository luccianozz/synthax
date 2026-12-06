# M13 Deferred minors: short design

Date: 2026-12-06. Approved in conversation. Clears the minors deferred by the M10, M11 and
M12 reviews. No new feature; each item is a small fix with its own failing test first.

## Approaches

One sensible way: fix each where it lives. Alternatives (leave them, or fold them into a
later feature milestone) were what "deferred" meant; the user asked to clear them now.

## Items

| # | From | Problem | Fix |
|---|---|---|---|
| 1 | M11 | A block starting left of the timeline's view paints over the strip names | Clip block drawing to the bar area |
| 2 | M11 | Bad block options ignored silently; `to: 16` without `from:` plays always | Missing `from:` = 1; rejected options print `mixer: blocks ignored: …` |
| 3 | M11 | Without the hub, Stop + Run keeps the first Run's bar 1 | `song` resets the start when no hub mark is known and no strip loop is alive |
| 4 | M11 | Timeline rows unreadable past ~7 strips | Fixed 14 px rows; the timeline scrolls vertically inside a 140 px cap |
| 5 | M12 | Switch tool reports success when it changed nothing | Fail with a message when a key line is missing; accept `key=value` spacing |
| 6 | M12 | Laptop mode builds the headphone CUE node on deck 1's loopback pair | No `:cue` node on the laptop aggregate |
| 7 | M12 | A dead Sonic Pi pair reads "live" for its first 3 s | The pair starts silent |
| 8 | M12 | Device pick = most channels among "BlackHole*" | Prefer exactly "BlackHole 16ch", then most channels |
| 9 | M12 | Window reads `sonic_playing` one tick late | Hub emits `levels` before `audio_frame` |
| 10 | M10 | `ring.tick` not shown in the Inspector | Hook `SonicPi::Core::ThreadLocalCounter.tick` (covers ring, array and plain `tick`); replaces the `tick` hook; rows keyed by tick name |
| 11 | M10 | `with_fx` hook always passes the node to the user's block | Call it as Sonic Pi does: arity 0 → no args, 1 → node, else Sonic Pi's own error |

## Constraints

CLAUDE.md pitfalls (nothing raises in a live_loop, hooks rescue everything, one OSC message
per pass via `__mix_report`'s rate limit). Songs without blocks, 2-channel BlackHole and
no-loopback behaviour unchanged. Window still fits the laptop (≤ 560 px minimum height).

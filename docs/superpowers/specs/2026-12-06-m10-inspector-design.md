# M10 Inspector: design

Date: 2026-12-06. Status: draft for approval. Builds on the v2 design (M6-M9 shipped).

## Intent

When producing in Sonic Pi, the settings that shape the sound live inside the code and are
invisible while it plays: `cutoff: 70`, `amp: 0.25`, `release: 0.35`, the `mix` / `kill`
switch tables, which ring step `tick` is on. The user's words: "the main issue was the
lack of visibility of the configurations" — all of them. The Inspector shows them live,
per strip, without changing how songs are written.

## Goals

- Per strip: the last `synth` / `sample` / `play` call with its options, the effects the
  code wraps around it (`with_fx` name and options), its `tick` counters, and **live
  `control` changes** overlaid on the node they target (*Claude's call*: the user's
  own modulation is written with `control`; without it the kick would read `note 37`
  while playing d1). The hook keeps a node → (strip, kind, name) registry for that.
- Song-wide: every `set` key with its current value (switch tables live there), editable
  from the window.
- Works on existing songs: the capture hooks Sonic Pi's own functions, as hits do today.
- Live: a value changes in the window within a beat of the code using it.

## Non-goals

- Editing synth/sample options or code-side fx from the window (synth options only exist
  per note; code fx are rebuilt each pass). The window can edit `set` values only.
- Showing values for plain `live_loop`s that aren't strips (they have no strip identity;
  the song-wide `set` table still shows).
- Parsing the source code.

## Anti-goals

- Slowing Sonic Pi: hooks must be cheap and rate-limited; a busy loop (16th notes) must not
  flood OSC or make loops fall behind.
- Any hook raising inside a loop (it would stop the loop): every hook is wrapped.
- Clutter: the panel can be hidden; a strip with nothing captured shows nothing.

## How it works

```
Sonic Pi (strip.rb hooks on synth/sample/play/with_fx/set/tick)
   └─ OSC → hub :4561  /hub/call  [strip, kind, name, opts_json]
                       /hub/fxcode [strip, fx, opts_json]
                       /hub/tick  [strip, key, value]
                       /hub/set   [key, value_json]
Hub: InspectorState (per strip: calls{kind:name → opts}, fx[], ticks{}; sets{}) → signal
Window: InspectorPanel (right of the strips, collapsible) ← edits `set` → /mix/set [key, value_json] → strip.rb control loop: set key, value
```

- **Hooks**: the library already prepends a module on the runtime's singleton class to
  report hits. The same module gains `with_fx`, `set` and `tick`. `synth`/`sample`/`play`
  report their options; `with_fx` reports the fx name and options when the block starts
  (per pass); `set` reports key and value (song-wide, no strip needed); `tick` reports
  the key and the new value for the current strip.
- **Attribution**: calls with no strip (plain `live_loop` songs, `in_thread` inside a strip)
  are shown under SONG as **(other)**, never dropped (*Claude's call*: the user's toolkit
  buffers are plain live_loops and must still be visible).
- **`set` lifetime** (*Claude's calls*): the hub keeps `set` values across Runs and song
  switches (the user's switch table lives in a separate buffer); the library keeps a
  `$__mix_sets` table and replays it on `/mix/hello`, like `/hub/master_is`; window edits
  are live only, never saved to the mix file (re-sending on Run would race the song's own
  `set` lines).
- **Rate limit** (Sonic Pi side): per strip and kind+name, send only when the options
  changed, and at most every 0.25 s per key; `set` sends on every change (rare).
- **Values**: options are sent as JSON with symbols as strings and notes as numbers; rings
  and other objects as their `to_s`. The window shows them as written.
- **Edit path**: a `set` row in the panel is editable (text); the hub sends `/mix/set`;
  the library's control loop does `set key.to_sym, parsed value` (numbers, true/false,
  `:symbol`, else string), which the song's `get` picks up at its next check, exactly as
  the user's own `set :kill_x, 1` lines do.

## The window

A collapsible **INSPECTOR** column at the right of the strips (toggle in the top bar):

```
INSPECTOR                         [hide]
SONG                                    
  kill_beanbass   0      kill_lavabass 1   (editable)
  mix.kick 1  mix.hat 0 …
kick
  synth :sine   note 37  amp 1.8  release 0.35  note_slide 0.04
  synth :noise  amp 0.2  release 0.008  cutoff 110
  tick :bar 12
sub
  fx :rlpf  cutoff 58  res 0.3
  synth :sine  note 38  amp 1.5
  …
```

Values flash briefly when they change, so a modulated parameter is visible as movement.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A** | **Hook Sonic Pi's functions in the library, stream changes to the hub** | Works on unchanged songs; cheap; the same mechanism as hits. **Picked.** |
| B | Parse the song's source for literal options | Misses computed values, rings, `get` reads; shows what's written, not what plays. |
| C | Ask Sonic Pi for state on demand (`/run-code` queries) | Polling the live runtime; fragile, no per-strip attribution. |

## Constraints

- All the v1-M9 constraints (CLAUDE.md), in particular: nothing raises in a live_loop;
  Sonic Pi handles about one OSC message per loop pass per control loop, so edits are
  rate-limited on the hub side as today.
- `set` keys in Sonic Pi are time-state; values may be any object. Only values the window
  can show (numbers, strings, symbols, booleans, short arrays) are sent verbatim; others as
  `to_s`.
- Hooks attribute calls to a strip through `Thread.current[:__mix_strip]`; code in
  `in_thread` inside a strip is attributed to no strip (shown under SONG as "(other)").

## Left to the builder

- Exact OSC payload shapes and the JSON encoding of Sonic Pi values.
- The panel's layout details, flash timing, how many calls per strip to keep (one per
  kind+name).
- Tests: Ruby checks for the hooks and rate limit (as `strip_check.rb`), hub state tests,
  offscreen panel tests, one end-to-end with the demo and the user's toolkit buffer. Pass
  for the end-to-end: the demo's strips show their synth/sample calls and `tick :bar`;
  the kick's `control` shows `note` moving to d1; the toolkit buffer's `kill_*` rows
  appear under SONG and editing one to 1 stops that loop within its next pass.

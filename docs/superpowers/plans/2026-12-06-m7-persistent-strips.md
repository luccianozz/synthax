# M7 Persistent Strips Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each strip's mixer chain (master level, cue, master EQ, master beat FX, strip level, strip EQ) is created once per Run and lives as long as the loop, so mute/fader/EQ act on tails, FX type switches instantly, and a loop pass costs no mixer nodes.

**Architecture:** `strip` wraps the `live_loop` in the base chain (`with_fx … do live_loop … end`) and keeps the node handles. On a re-Run with the loop alive (`node.destroyed?` false) it only redefines the loop body; after Stop it rebuilds. The user's own fx chain (`/mix/fx`) stays per pass inside the body, so adding/removing effects from the window still lands at the next pass. Hub unchanged except nothing.

**Tech Stack:** Sonic Pi 5 Ruby; pytest-driven Ruby check as in v1/M6.

**Spec:** `docs/superpowers/specs/2026-12-06-hybrid-mode-v2-design.md` (M7). Spike results (this session, via `/run-code`): wrapped fx stays `:running` across passes and is controllable; re-Run keeps the loop in the original chain and destroys the new one; Stop destroys nodes and loop; `destroyed?` tells them apart.

## Global Constraints

- v1/M6 constraints hold (CLAUDE.md). Nothing may raise inside a live_loop; `__mix_guard` where control loops run.
- Base chain order, outermost first: master `:level` (volume × xf) → `:sound_out_stereo` (CUE, `pre_mix`) → 4 × `:eq` (master) → 4 fixed master FX (`:echo`, `:lpf`, `:hpf`, `:reverb`, selected by `mix`) → strip `:level` → strip `:eq` → `live_loop` → per pass: user fx chain → body.
- Per-pass node count after M7: the user's fx chain only (0 in the demo).
- Branch `m7-persistent-strips` from `main`.

## Review Focus

1. **Re-Run while a strip is muted / EQ'd** → the loop keeps its chain and its current settings; no second chain, no double sound. Test in Task 1.
2. **Stop, then Run** → fresh chain built; old handles dropped; control messages after Stop never raise. Test in Task 1.
3. **Strip removed from the code and Run again** → its old loop keeps playing (v1 semantics, not shown in the mixer); the hub's hello must not re-register it. Test in Task 1.
4. **Hub sends `/mix/strip` for a strip whose chain is mid-construction** (register arrives before the chain exists) → values stored, applied when the chain's nodes exist, no raise. Test in Task 1.
5. **FX type switch while the old type is wet** → old node goes dry and the new one wet in the same message. Test in Task 1.

---

### Task 1: Persistent base chain in `strip.rb`

**Files:**
- Modify: `sonicpi/strip.rb`, `tests/ruby/strip_check.rb`
- Test: `tests/test_strip_rb.py` (runs the Ruby check)

**Interfaces:**
- `strip(name, &body)`: if `$__mix_nodes[name]` exists and none of its nodes is `destroyed?`, call `live_loop name, &wrapped` only (re-Run); else build the chain with `__mix_nest(specs, nodes) { live_loop name, &wrapped }`. `wrapped` = set `Thread.current[:__mix_strip]`, build the user fx chain per pass (`__mix_fx_specs`) around `body`.
- `$__mix_names` is reset by `song`; a strip not registered in the current Run is not re-registered on hello (already the case).
- `__mix_master_fx_opts` returns the 4 fixed nodes again (`[:m_echo, …], [:m_lpf, …], [:m_hpf, …], [:m_reverb, …]`, selected one wet); `__mix_apply_fx_master` controls all four live; `$__mix_fx_running` removed.
- `__mix_apply_strip` / `__mix_apply_master` unchanged in behaviour (they already skip missing nodes).
- Ruby check stubs: `with_fx(fx, **opts) { |node| }` yields a `FakeNode` (`destroyed?` false until `kill!`) and records the chain; `live_loop(name, &blk)` records the name and runs the block once (so hits/fx specs can be checked); `kill_all!` simulates Stop.

- [ ] **Step 1: Write the failing checks** (append to `tests/ruby/strip_check.rb`; replace the M6 "fx node exists only while on" block with the four-fixed-nodes expectations):

```ruby
# M7: chain built once; re-Run only redefines the body
$chains = []; $loops = []
FakeNode = Struct.new(:key) { def destroyed? = !!@dead; def kill! = @dead = true }
def with_fx(fx, **opts, &blk) = ($chains << [fx, opts]; blk.call(FakeNode.new(fx)))
def live_loop(name, &blk) = ($loops << name; blk.call)
$__mix_nodes.clear; $chains.clear
strip(:kick) { }
raise "chain once: #{$chains.map(&:first).inspect}" unless $chains.map(&:first) == [:level, :sound_out_stereo, :eq, :eq, :eq, :eq, :echo, :lpf, :hpf, :reverb, :level, :eq]
n1 = $__mix_nodes[:kick]
strip(:kick) { }                              # re-Run with the loop alive
raise "re-Run must not build a second chain" unless $chains.size == 12 && $__mix_nodes[:kick].equal?(n1)
raise "re-Run still redefines the loop" unless $loops == [:kick, :kick]
n1.each_value(&:kill!)                        # Stop
strip(:kick) { }
raise "after Stop a fresh chain is built" unless $chains.size == 24 && !$__mix_nodes[:kick].equal?(n1)

# M7: four fixed master fx nodes, switched live
$controlled.clear
$__mix_master.merge!(fx_type: "echo", fx_on: true, fx_mix: 0.3, fx_beats: 0.5)
__mix_apply_fx_master("lpf", 1, 0.4, 1.0)
raise "switch: old dry, new wet: #{$controlled.inspect}" unless $controlled.include?([$__mix_nodes[:kick][:m_echo], { mix: 0, phase: 1.0 }]) && $controlled.include?([$__mix_nodes[:kick][:m_lpf], { mix: 0.4 }])

# M7: messages for a strip with no chain yet never raise
__mix_apply_strip("ghost2", 1, 0.5, 100, 0, 1000, 0, 8000, 0)
__mix_apply_fx_master("echo", 1, 0.3, 0.5)
puts "m7 ok"
```

- [ ] **Step 2:** `python3 -m pytest tests/test_strip_rb.py -q` → FAIL (chain built per pass / `$__mix_fx_running` expectations).
- [ ] **Step 3:** Implement in `strip.rb`. The `strip` function's structure:

```ruby
def strip(name, &body)
  name = name.to_sym
  register(name)                          # as today: /hub/register, $__mix_names, __mix_listen
  wrapped = proc do
    Thread.current[:__mix_strip] = name
    specs = __mix_fx_specs($__mix_fx[name] || [])
    __mix_nest(specs, {}, &body)          # user fx: per pass, not kept
  end
  nodes = $__mix_nodes[name]
  if nodes && nodes.values.none?(&:destroyed?)
    live_loop name, &wrapped              # re-Run: the loop keeps its chain
  else
    nodes = {}
    $__mix_nodes[name] = nodes
    __mix_nest(__mix_base_specs(name), nodes) { live_loop name, &wrapped }
  end
end
```
`__mix_base_specs(name)` = the Global Constraints order, using the current `$__mix_master` and `$__mix_strips[name]` values (so a strip muted before Stop comes back muted).

- [ ] **Step 4:** PASS; full suite green. **Step 5: Commit** `feat: persistent strip chains; master fx nodes fixed and switched live`.

---

### Task 2: Live verification and docs (at the rig, ~10 min)

**Files:**
- Modify: `README.md` (things to know: tails, FX instant, per-pass cost), `CLAUDE.md` (architecture line for the chain), `docs/superpowers/specs/2026-12-06-hybrid-mode-v2-design.md` (M6 §5(b) note: restored in M7)

- [ ] **Step 1:** Reload `strip.rb` (`run_file` via `/run-code`), Run the demo. In Sonic Pi, confirm with a `/run-code` query that each strip's nodes are the same ids after 10 s (chain persists) and `kick` has 12 nodes.
- [ ] **Step 2 (user):** with the demo playing: (a) add `reverb` to the **drone** strip in the window, press pad 4 to mute the drone: the reverb tail stops with it (before M7 it rang on); (b) pull deck 2's fader down while the tick/echo tail sounds: the tail follows the fader; (c) FX ON with echo, switch the type to lpf in the window: the change is immediate, no wait for the next pass; (d) press Run in buffer |3| twice: no doubling, mutes and EQ kept; (e) Stop, then Run: everything comes back and the window's controls still work; (f) 5 minutes of playing: no "too far behind time" errors (window error label stays empty).
- [ ] **Step 3:** README/CLAUDE/spec notes; `git commit -m "docs: M7 persistent strips"`.

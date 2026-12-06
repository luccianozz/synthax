# Loads sonicpi/strip.rb outside Sonic Pi, with Sonic Pi's core patches that bit us.
class Numeric
  def clamp(other) = [[self, other].min, -other].max   # Sonic Pi: one argument (core.rb:989)
end

RingLike = Struct.new(:to_a)   # Sonic Pi returns a RingVector: to_a, but no include?
def fx_names = RingLike.new(%i[lpf hpf reverb echo compressor level eq sound_out_stereo])
def hz_to_midi(freq) = 69 + 12 * Math.log2(freq / 440.0)

$controlled = []
def control(node, **opts)
  raise ArgumentError, "control on nil node" if node.nil?
  $controlled << [node, opts]
end

$__mix_loop_out = nil   # M12: keep strip.rb from reading the machine's Sonic Pi audio config
load File.expand_path("../../sonicpi/strip.rb", __dir__)
$link_beat = 0.0   # M11: Link stubs, needed as soon as song() runs
$now_beat = nil
def __mix_link_beat_now = $now_beat || $link_beat   # real-time Link beat, replaced for the checks
def __mix_link_beat_logical = $link_beat     # the thread's logical time as a Link beat
$late = 0.0
def __mix_late_by = $late                    # M14: seconds the thread trails real time
$bps = 2.0
def __mix_link_bps = $bps
def current_sched_ahead_time = 0.5

opts = __mix_eq_opts(100, -60, 1000, 0, 8000, 6, MIX_MASTER_EQ_NODES)
raise "low kill split over 4 nodes: #{opts[:low_shelf]}" unless opts[:low_shelf] == -1.0
raise "high +6 dB over 4 nodes: #{opts[:high_shelf]}" unless (opts[:high_shelf] - 0.1).abs < 1e-9
raise "strip clamps at -15 dB: #{__mix_eq_opts(100, -40, 1000, 0, 8000, 0)[:low_shelf]}" unless __mix_eq_opts(100, -40, 1000, 0, 8000, 0)[:low_shelf] == -1.0
puts "strip.rb ok"

raise "song must exist" unless respond_to?(:song, true)
raise "library must not define mix (collides with user defines)" if respond_to?(:mix, true)
puts "names ok"

# A strip whose effects don't exist yet (or whose loop stopped) must be skipped, not crash.
$__mix_nodes[:ghost] = {}
__mix_apply_strip("ghost", 1, 0.8, 100, 0, 1000, 0, 8000, 0)
__mix_apply_master(0.5, 0, 0, 0, 1, 0.8)
raise "nothing to control yet" unless $controlled.empty?
raise "strip values still stored" unless $__mix_strips[:ghost][:volume] == 0.8

$__mix_nodes[:kick] = { s_level: :lvl, s_eq: :eq, m_level: :ml, cue: :cue }
__mix_apply_strip("kick", 0, 0.8, 100, 0, 1000, 0, 8000, 0)
raise "muted strip sets level 0" unless $controlled.include?([:lvl, { amp: 0 }])
__mix_apply_master(MIX_KEEP, 0, 0, 0, 0, 0.8)
raise "KEEP keeps master volume" unless $__mix_master[:volume] == 0.5
raise "cue off closes headphone copy" unless $controlled.include?([:cue, { pre_mix: 0 }])
puts "apply ok"

# review #3: bad fx entries are skipped, never passed to with_fx
specs = __mix_fx_specs([{ "name" => "lpf", "params" => { "cutoff" => 70 } }, { "name" => "bogus", "params" => {} },
                        { "name" => "reverb" }, { "name" => "echo", "params" => { "mix" => "x" } }])
raise "fx specs: #{specs.inspect}" unless specs == [[:fx0, :lpf, { cutoff: 70 }], [:fx2, :reverb, {}]]

# review #2 (v1) / M7 review #1: the user's fx nodes built in the pass are controlled live
$controlled.clear
$__mix_fx[:kick] = [{ "name" => "lpf", "params" => { "cutoff" => 70 } }]
$__mix_fx_nodes[:kick] = { fx0: :lpfnode }    # what a pass through `wrapped` stores (checked below through strip)
__mix_apply_fx("kick", '[{"name": "lpf", "params": {"cutoff": 90}}]')
raise "live fx control: #{$controlled.inspect}" unless $controlled == [[:lpfnode, { cutoff: 90 }]]
__mix_apply_fx("kick", '[{"name": "hpf", "params": {"cutoff": 30}}]')
raise "chain change waits for next pass" unless $controlled.size == 1 && $__mix_fx[:kick][0]["name"] == "hpf"
$__mix_fx_nodes.clear

# review #5: KEEP leaves Sonic Pi's own master values alone
$__mix_master.merge!(volume: 0.7, low: -60.0, cue: true)
__mix_apply_master(0.5, -1000, 0, -1000, -1000, -1000)
m = $__mix_master
raise "keep master fields: #{m.inspect}" unless m[:volume] == 0.5 && m[:low] == -60.0 && m[:mid] == 0 && m[:cue] == true
puts "review fixes ok"

# M6 Task 8: hello -> re-register everything the current Run started
$sent = []
def osc_send(host, port, path, *args) = $sent << [path, *args]
$chains = []; $loops = []
FakeNode = Struct.new(:key) { def destroyed? = !!@dead; def kill! = @dead = true }
def with_fx(fx, opts = {}, &blk) = ($chains << [fx, opts]; blk.call(FakeNode.new(fx)))   # Sonic Pi takes opts positionally
def live_loop(name, &blk)   # control loops (__mix_*) are neither run nor counted here
  return if name.to_s.start_with?("__mix")
  $loops << name
  blk.call
end
def use_osc(*_) = nil
$__mix_nodes.clear          # earlier sections used symbols as stand-in nodes
song(:s)
strip(:kick) {}
strip(:hat) {}
$sent.clear
__mix_hello
raise "hello replies: #{$sent.inspect}" unless $sent[0] == ["/hub/song", "s"] &&
  $sent[1] == ["/hub/register", "kick", 0, "[]"] && $sent[2] == ["/hub/register", "hat", 1, "[]"] &&
  $sent[3][0] == "/hub/master_is" && $sent[3].size == 12
puts "hello ok"

# M6 Task 4: crossfader is the 7th master value; 6-value messages still work
__mix_apply_master(0.5, 0, 0, 0, 0, 0.8, 0.5)
raise "xf stored" unless $__mix_master[:xf] == 0.5
__mix_apply_master(0.5, 0, 0, 0, 0, 0.8)
raise "6 values keep xf" unless $__mix_master[:xf] == 0.5
$controlled.clear
$__mix_nodes[:kick] = { m_level: :ml }
__mix_apply_master(0.5, 0, 0, 0, 0, 0.8, 0.5)
raise "master level = volume * xf: #{$controlled.inspect}" unless $controlled.include?([:ml, { amp: 0.25 }])

# M7: chain built once per Run; re-Run only redefines the body; Stop rebuilds
$__mix_nodes.clear; $chains.clear; $loops.clear; $__mix_fx.clear
strip(:kick) { }
expected = [:level, :sound_out_stereo, :eq, :eq, :eq, :eq, :echo, :lpf, :hpf, :reverb, :level, :eq]
raise "chain once: #{$chains.map(&:first).inspect}" unless $chains.map(&:first) == expected
n1 = $__mix_nodes[:kick]
strip(:kick) { }                              # re-Run with the loop alive
raise "re-Run must not build a second chain (#{$chains.size})" unless $chains.size == 12 && $__mix_nodes[:kick].equal?(n1)
raise "re-Run still redefines the loop" unless $loops == [:kick, :kick]
n1.each_value(&:kill!)                        # Stop
strip(:kick) { }
raise "after Stop a fresh chain is built" unless $chains.size == 24 && !$__mix_nodes[:kick].equal?(n1)

# M7: user fx chain is per pass, inside the loop body, not kept in the strip's nodes
$__mix_fx[:kick] = [{ "name" => "lpf", "params" => { "cutoff" => 70 } }]
$chains.clear
strip(:kick) { }
raise "user fx per pass: #{$chains.map(&:first).inspect}" unless $chains.map(&:first) == [:lpf]
raise "user fx not kept as strip nodes" if $__mix_nodes[:kick].key?(:fx0)
raise "user fx nodes kept in their own registry" unless $__mix_fx_nodes[:kick][:fx0].is_a?(FakeNode)
$controlled.clear
__mix_apply_fx("kick", '[{"name": "lpf", "params": {"cutoff": 95}}]')
raise "dial on a user fx is live: #{$controlled.inspect}" unless $controlled == [[$__mix_fx_nodes[:kick][:fx0], { cutoff: 95 }]]
$__mix_fx[:kick] = []

# M7 review #3: a loop whose thread died (body raised) must rebuild its chain on Run
dead = Thread.new {}; dead.join
$__mix_threads[:kick] = dead
$chains.clear
strip(:kick) { }
raise "dead loop thread: chain rebuilt" unless $chains.size == 12
raise "thread recorded by the pass" unless $__mix_threads[:kick].equal?(Thread.current)

# M7 review #2: control loops iterate a snapshot, so a Run adding a strip meanwhile can't raise
def control(node, **opts)
  raise ArgumentError, "control on nil node" if node.nil?
  $controlled << [node, opts]
  $__mix_nodes[:"new#{$controlled.size}"] = {} if $controlled.size < 3   # a Run inserts during iteration
end
__mix_apply_master(0.5, 0, 0, 0, 0, 0.8, 1.0)
__mix_apply_fx_master("echo", 1, 0.3, 0.5)

# M7: four fixed master fx nodes, switched live in one message
$controlled.clear
$__mix_master.merge!(fx_type: "echo", fx_on: true, fx_mix: 0.3, fx_beats: 0.5)
__mix_apply_fx_master("lpf", 1, 0.4, 1.0)
k = $__mix_nodes[:kick]
raise "switch: old dry, new wet: #{$controlled.inspect}" unless $controlled.include?([k[:m_echo], { mix: 0, phase: 1.0 }]) && $controlled.include?([k[:m_lpf], { mix: 0.4 }])
$controlled.clear
__mix_apply_fx_master("lpf", 0, 0.4, 1.0)
raise "fx off: all dry" unless $controlled.include?([k[:m_lpf], { mix: 0 }])
__mix_apply_fx_master("bogus", 1, 0.3, 0.5)
raise "bad type ignored" unless $__mix_master[:fx_type] == "lpf"
raise "fx_running registry gone" if global_variables.include?(:$__mix_fx_running)

# M7: messages for a strip with no chain yet never raise
__mix_apply_strip("ghost2", 1, 0.5, 100, 0, 1000, 0, 8000, 0)
__mix_apply_fx_master("echo", 1, 0.3, 0.5)
puts "m7 ok"

# ===== M10: inspector hooks =====
require "json"
class FakeNode; def id = object_id; end   # the Struct version has no id
$now = 0.0
def __mix_now = $now                        # the library's clock, replaced for the checks
$osc_default = []                            # `osc` without use_osc goes to Sonic Pi itself, never the hub
def osc(path, *args) = $osc_default << [path, *args]
$ticks = Hash.new(0)
# M13: ticks are reported by a hook on Sonic Pi's counter (rings, arrays and plain tick all land there)
module TickCounter
  def self.tick(k = :___sonic_pi_default_tick_key___, *args) = ($ticks[k] += 1)
end
TickCounter.singleton_class.prepend(MixTickHook) if defined?(MixTickHook)
def tick(*args) = TickCounter.tick(*args)
$set_store = {}
def set(k, v) = $set_store[k] = v
def synth(name, *args) = FakeNode.new(name)
def sample(name, *args) = FakeNode.new(name)
def play(n, *args) = FakeNode.new(n)

# encoding
h = JSON.parse(__mix_enc_opts({ note: :d1, amp: 1.8, ring: [1, 2], pan: nil, big: (1..20).to_a, blk: -> {} }))
raise "enc #{h}" unless h["note"] == ":d1" && h["amp"] == 1.8 && h["ring"] == [1, 2] && h["pan"].nil? && h["big"].is_a?(String) && h["blk"].is_a?(String)

# call hook: reports once per change, rate-limited, registers the node
$sent.clear; $now = 0.0
Thread.current[:__mix_strip] = :kick
calls = -> { $sent.select { |m| m[0] == "/hub/call" } }
n1 = synth(:sine, note: 37, amp: 1.8)
raise "call reported: #{calls.call.last.inspect}" unless calls.call.last[0..3] == ["/hub/call", "kick", "synth", "sine"]
synth(:sine, note: 37, amp: 1.8)
raise "unchanged: not resent" unless calls.call.size == 1
synth(:sine, note: 38, amp: 1.8)
raise "changed but < 0.25 s: held" unless calls.call.size == 1
$now = 0.3
synth(:sine, note: 38, amp: 1.8)
raise "changed after 0.25 s: sent" unless calls.call.size == 2 && JSON.parse(calls.call.last[4])["note"] == 38

# control overlays on the registered node; unknown nodes ignored
$now = 1.0
control(n1, note: 25)
raise "ctl: #{$sent.last.inspect}" unless $sent.last[0..3] == ["/hub/ctl", "kick", "synth", "sine"] && JSON.parse($sent.last[4]) == { "note" => 25 }
before = $sent.size
control(FakeNode.new(:x), amp: 0)
raise "unknown node ignored" unless $sent.size == before

# code fx reported; the mixer's own chain never
$sent.clear; $now = 2.0
with_fx(:hpf, cutoff: 105) { }
raise "fxcode: #{$sent.last.inspect}" unless $sent.last[0..2] == ["/hub/fxcode", "kick", "hpf"] && JSON.parse($sent.last[3]) == { "cutoff" => 105 }
$sent.clear; $__mix_nodes.clear
strip(:kick) { }
raise "mixer fx never reported: #{$sent.select { |m| m[0] == '/hub/fxcode' }.inspect}" if $sent.any? { |m| m[0] == "/hub/fxcode" }

# set and tick
$sent.clear
set(:kill_x, 1)
raise "set: #{$sent.last.inspect}" unless $sent.last == ["/hub/set", "kill_x", "1"] && $__mix_sets[:kill_x] == 1 && $set_store[:kill_x] == 1
tick(:bar)
raise "tick: #{$sent.last.inspect}" unless $sent.last[0..2] == ["/hub/tick", "kick", "bar"] && $sent.last[3] == 1
Thread.current[:__mix_strip] = nil
$now = 5.0
synth(:beep, amp: 1)
raise "no strip -> empty strip name: #{$sent.last.inspect}" unless $sent.last[0..1] == ["/hub/call", ""]

# /mix/set parsing
raise "parse" unless __mix_parse("1") == 1 && __mix_parse('":d1"') == :d1 && __mix_parse('"x"') == "x" && __mix_parse("true") == true
raise "bad json ignored" unless __mix_parse("{nope").nil?

# hello replays sets
$sent.clear
__mix_hello
raise "hello replays set" unless $sent.any? { |m| m[0] == "/hub/set" && m[1] == "kill_x" }
# hello forgets what was reported, so a restarted hub gets unchanged calls again
Thread.current[:__mix_strip] = :kick
$now = 10.0
synth(:sine, note: 40, amp: 1.0)
$sent.clear
synth(:sine, note: 40, amp: 1.0)
raise "unchanged: silent" if $sent.any? { |m| m[0] == "/hub/call" }
__mix_hello
synth(:sine, note: 40, amp: 1.0)
raise "after hello: reported again" unless $sent.any? { |m| m[0] == "/hub/call" && m[1] == "kick" }
Thread.current[:__mix_strip] = nil
puts "m10 hooks ok"

# A plain live_loop (toolkit buffer, no song/strip) must (re)start the control loops:
# after Stop nothing else would, and /mix/set would have no listener.
$listened = 0
def __mix_listen = $listened += 1
live_loop(:plain) {}
raise "plain live_loop starts the listeners" unless $listened == 1
puts "m10 listeners ok"

# ===== review fixes (M10) =====
# I-1: a re-Run clears the strips in the hub, so unchanged calls must be reported again
Thread.current[:__mix_strip] = :kick
$now = 20.0
synth(:sine, note: 40, amp: 1.0)
song(:s2)
$sent.clear
synth(:sine, note: 40, amp: 1.0)
raise "re-Run reports unchanged calls" unless $sent.any? { |m| m[0] == "/hub/call" && m[1] == "kick" }
# I-2: tick is rate-limited like the other reports
$sent.clear
$now = 30.0
tick(:bar); tick(:bar)
raise "tick rate-limited" unless $sent.count { |m| m[0] == "/hub/tick" } == 1
# I-4: play is one row per synth, the note is an option
def current_synth = :beep
$sent.clear
$now = 40.0
play(60); $now = 41.0; play(62, amp: 0.5)
calls = $sent.select { |m| m[0] == "/hub/call" }
raise "play keyed by synth: #{calls.inspect}" unless calls.size == 2 && calls.all? { |m| m[2] == "play" && m[3] == "beep" }
raise "play note in opts: #{calls.last.inspect}" unless JSON.parse(calls.last[4]) == {"note" => 62, "amp" => 0.5}
# I-5: the node registry is bounded
3000.times { |i| $__mix_node_ids[1_000_000 + i] = ["", "synth", "x"] }
synth(:sine, note: 1)
raise "node registry bounded: #{$__mix_node_ids.size}" unless $__mix_node_ids.size <= 1024
Thread.current[:__mix_strip] = nil
# M-2: the live_loop hook never raises
def __mix_listen = raise("boom")
live_loop(:plain2) {}
puts "m10 review fixes ok"

# ===== M11 blocks =====
def __mix_listen = nil                       # the M-2 check above made it raise
$slept = []
def sleep(x) = ($slept << x.round(6); $link_beat = ($link_beat + x).round(6); $on_sleep&.call)
def with_bpm(_b) = yield
$body_runs = 0
raise "no blocks = always" unless __mix_in_block?([], 999)
raise "inclusive range" unless __mix_in_block?([[17, 64]], 17) && __mix_in_block?([[17, 64]], 64) && !__mix_in_block?([[17, 64]], 65) && !__mix_in_block?([[17, 64]], 16)
raise "open end" unless __mix_in_block?([[17, nil]], 1000) && !__mix_in_block?([[17, nil]], 3)
raise "from/to -> blocks" unless __mix_blocks(17, 64, nil) == [[17, 64]] && __mix_blocks(nil, nil, nil) == [] && __mix_blocks(17, nil, nil) == [[17, nil]]
raise "blocks list" unless __mix_blocks(nil, nil, [[17, 32], [49, 64]]) == [[17, 32], [49, 64]]
raise "bad blocks ignored" unless __mix_blocks("17", nil, nil) == [] && __mix_blocks(20, 10, nil) == [] && __mix_blocks(nil, nil, 5) == [] && __mix_blocks(nil, nil, [[1]]) == []
# song bar from a link beat and the start mark
$__mix_start_bar = 10
raise "song bar" unless __mix_song_bar(40.0) == 1 && __mix_song_bar(43.99) == 2 && __mix_song_bar(104.0) == 17   # 43.99 + eps rounds up to bar 11
# /mix/start: the nearest bar boundary now is song bar n
$link_beat = 47.8; __mix_apply_start(5)             # nearest boundary = beat 48 = link bar 12 -> song bar 5 -> start 8
raise "start from hub: #{$__mix_start_bar}" unless $__mix_start_bar == 8
$link_beat = 48.9; __mix_apply_start(5)
raise "start rounds nearest" unless $__mix_start_bar == 8
$link_beat = 49.9; __mix_apply_start(5.35)          # review I3: the hub sends its position in bars; late by 0.1 beat
raise "fractional start: #{$__mix_start_bar}" unless $__mix_start_bar == 8
# song sets the start from its own bar only when none is known, and tells the hub where it is
$__mix_start_bar = nil; $link_beat = 50.0; $sent.clear; song(:b)
raise "song sets start when none known" unless $__mix_start_bar == 12
raise "song reports its position: #{$sent.inspect}" unless $sent[0] == ["/hub/song", "b"] && $sent[1] == ["/hub/bar_is", 1.5]
$__mix_start_bar = 8; song(:b)
raise "song keeps a known start" unless $__mix_start_bar == 8
# register carries the blocks
$sent.clear
strip(:hat, from: 17, to: 64) {}
reg = $sent.find { |m| m[0] == "/hub/register" && m[1] == "hat" }
raise "register blocks: #{reg.inspect}" unless reg && JSON.parse(reg[3]) == [[17, 64]]
$sent.clear; strip(:kick) {}
raise "no blocks -> []" unless JSON.parse($sent.find { |m| m[0] == "/hub/register" }[3]) == []
# waiting: outside its block the strip sleeps to the next bar and re-checks; inside it runs at once
$__mix_start_bar = 10; $link_beat = 45.5; $slept.clear; $body_runs = 0
strip(:hat2, from: 3, to: 4) { $body_runs += 1 }     # song bar 2 now; bar 3 starts at beat 48
raise "slept to the boundary then ran: #{$slept.inspect} #{$body_runs}" unless $slept == [2.5] && $body_runs == 1 && $link_beat == 48.0
$link_beat = 56.0; $slept.clear; $body_runs = 0        # song bar 5 (exactly on the boundary): outside -> a full bar, still outside, another
strip(:hat3, from: 7) { $body_runs += 1 }
raise "full bars from a boundary: #{$slept.inspect}" unless $slept == [4.0, 4.0] && $body_runs == 1 && $link_beat == 64.0
$link_beat = 52.0; $slept.clear; $body_runs = 0
strip(:hat4, from: 3, to: 4) { $body_runs += 1 }     # song bar 4, inside: no sleep
raise "inside: no wait" unless $slept.empty? && $body_runs == 1
# review I2: a re-Run that changes the blocks reaches a strip already waiting
$__mix_start_bar = 10; $link_beat = 56.0; $slept.clear; $body_runs = 0
$on_sleep = -> { $__mix_blocks[:hat5] = [[6, nil]]; $on_sleep = nil }    # the re-Run lands during the first wait (song bar 5 now)
strip(:hat5, from: 40) { $body_runs += 1 }
raise "new blocks seen mid-wait: #{$slept.inspect} #{$body_runs}" unless $slept == [4.0] && $body_runs == 1
# hello reports the song position at real now (bars, fractional)
$sent.clear; $link_beat = 61.0; __mix_hello
raise "hello reports position" unless $sent.include?(["/hub/bar_is", 6.25])
puts "m11 blocks ok"

# ===== M12 loopback copy =====
$__mix_loop_out = nil
raise "no loop node without the global" if __mix_base_specs(:kick).any? { |k, _, _| k == :loop_out }
$__mix_loop_out = 7
specs = __mix_base_specs(:kick)
raise "loop node outermost: #{specs[0].inspect}" unless specs[0] == [:loop_out, :sound_out_stereo, { output: 7, pre_mix: 1 }]
raise "level still right after it" unless specs[1][0] == :m_level
raise "loop out from device name" unless __mix_loop_out_for("Sonic Pi Out") == 7 && __mix_loop_out_for("Sonic Pi Laptop") == 5 && __mix_loop_out_for("DDJ-400 Audio Out").nil?
$__mix_loop_out = nil
puts "m12 ok"
# review I3: strip.rb reads the loop out from the toml itself (no init.rb race)
require "tmpdir"
Dir.mktmpdir do |d|
  t = File.join(d, "v5-audio-settings.toml")
  File.write(t, "# sound_card_name = \"x\"\nsound_card_name = \"Sonic Pi Out\"\nnum_outputs = 8\n")
  raise "loop out from toml" unless __mix_loop_out_from(t) == 7
  File.write(t, "sound_card_name = \"DDJ-400 Audio Out\"\n")
  raise "other device: no copy" unless __mix_loop_out_from(t).nil?
  raise "missing toml: no copy" unless __mix_loop_out_from(File.join(d, "nope.toml")).nil?
end
puts "m12 review ok"

# ===== M13 deferred minors =====
$puts = []
def puts(*a) = ($puts.concat(a.map(&:to_s)); nil)
# item 2: to: without from: starts at bar 1; rejected options are logged
raise "to without from" unless __mix_blocks(nil, 16, nil) == [[1, 16]]
$puts.clear
raise "bad from logged" unless __mix_blocks("17", nil, nil, :hat) == [] && $puts.any? { |l| l.include?("mixer: blocks ignored for hat") }
$puts.clear; __mix_blocks(nil, nil, nil, :kick)
raise "no blocks: no log" unless $puts.empty?
# item 3: without a hub mark, a Run with no strip loop alive restarts at bar 1; a re-Run while playing keeps it
$__mix_hub_start = false; $__mix_threads.clear; $__mix_start_bar = 3; $link_beat = 80.0
song(:b)
raise "run after stop resets: #{$__mix_start_bar}" unless $__mix_start_bar == 20
$__mix_threads[:kick] = Thread.current; $link_beat = 120.0
song(:b)
raise "re-run while playing keeps" unless $__mix_start_bar == 20
$__mix_threads.clear; __mix_apply_start(1.0); $link_beat = 200.0     # hub marked: start 30, hub is the authority
song(:b)
raise "hub mark survives stop: #{$__mix_start_bar}" unless $__mix_hub_start && $__mix_start_bar == 30
# item 6: no headphone cue node on the laptop aggregate
$__mix_loop_out = 5
raise "laptop: no cue node" if __mix_base_specs(:kick).any? { |k, _, _| k == :cue }
$__mix_loop_out = 7
raise "ddj: cue on 3" unless __mix_base_specs(:kick).any? { |k, _, o| k == :cue && o[:output] == 3 }
$__mix_loop_out = nil
raise "no aggregate: cue on 3" unless __mix_base_specs(:kick).any? { |k, _, o| k == :cue && o[:output] == 3 }
# item 10: the counter hook reports ring/array/plain ticks by name, never raises
module FakeCounter; def self.tick(k = :___sonic_pi_default_tick_key___, *args) = 4; end
FakeCounter.singleton_class.prepend(MixTickHook)
Thread.current[:__mix_strip] = :hat; $sent.clear; $now += 10
raise "counter value passes through" unless FakeCounter.tick(:bar) == 4 && FakeCounter.tick == 4
ticks = $sent.select { |m| m[0] == "/hub/tick" }
raise "tick rows: #{ticks.inspect}" unless ticks == [["/hub/tick", "hat", "bar", 4], ["/hub/tick", "hat", "default", 4]]
saved = $__mix_tick_report; $__mix_tick_report = ->(*) { raise "boom" }; $now += 10
raise "tick hook never raises" unless FakeCounter.tick("a", step: 2) == 4
$__mix_tick_report = saved
Thread.current[:__mix_strip] = nil
# item 11: the user's fx block is called the way Sonic Pi calls it
got = []
with_fx(:reverb, &->() { got << :zero })
with_fx(:reverb) { |n| got << n.class }
raise "fx block arity: #{got.inspect}" unless got == [:zero, FakeNode]
raise "two-arg block rejected" unless (with_fx(:reverb) { |a, b| } rescue $!.message).to_s.include?("0 or 1 args")
Object.send(:remove_method, :puts)
puts "m13 ok"

# ===== M14 late loops =====
raise "next boundary after safe point" unless __mix_catch_up_beats(100.0, 105.0, 1.2) == 8.0      # safe 106.2 -> 108
raise "on a boundary" unless __mix_catch_up_beats(100.0, 106.8, 1.2) == 8.0                      # safe 108.0 -> 108, not 112
raise "never negative" unless __mix_catch_up_beats(110.0, 105.0, 1.2) >= 0.0
$puts = []
def puts(*a) = ($puts.concat(a.map(&:to_s)); nil)
$slept.clear; $late = 0.1; __mix_catch_up(:k)
raise "on time: no sleep" unless $slept.empty?
$late = 3.0; $link_beat = 100.0; $now_beat = 105.0; $bps = 2.0; $__mix_late_logged.clear
__mix_catch_up(:k)                                       # lead (0.5 + 0.1) * 2 = 1.2 beats
raise "late: sleeps to bar 108: #{$slept.inspect}" unless $slept == [8.0]
$slept.clear; $link_beat = 100.0; $bps = 3.0; __mix_catch_up(:k)   # 180 BPM: lead 1.8 -> safe 106.8 -> 108; pass at 105 - 2.5*3 = 97.5
raise "tempo scales: #{$slept.inspect}" unless $slept == [10.5]
raise "logged once" unless $puts.count { |l| l.include?("mixer: k started late") } == 1
# M14 review I1: Link RPCs never raise, a failed reading is 0.0
def __mix_link_beat_logical = 0.0
$slept.clear; $link_beat = 100.0; $bps = 2.0; __mix_catch_up(:k)
raise "logical reading lost: still one bar at most, not hours: #{$slept.inspect}" unless $slept == [8.0]
def __mix_link_beat_logical = $link_beat
def __mix_link_beat_now = 0.0
$slept.clear; __mix_catch_up(:k)
raise "now reading lost: no sleep" unless $slept.empty?
def __mix_link_beat_now = raise("link down")
$slept.clear; __mix_catch_up(:k)
raise "link raising: no sleep, no raise" unless $slept.empty?
def __mix_link_beat_now = $now_beat || $link_beat
# late strip with blocks: catch up to beat 108 (link bar 27 = song bar 3 with start 25), then play at once
$__mix_start_bar = 25; $link_beat = 100.0; $now_beat = 105.0; $bps = 2.0; $slept.clear; $body_runs = 0
strip(:late_hat, from: 3) { $body_runs += 1 }
raise "late strip with blocks: #{$slept.inspect} #{$body_runs}" unless $slept == [8.0] && $body_runs == 1
$late = 0.0; $now_beat = nil
song(:b)
raise "song clears the late log" unless $__mix_late_logged.empty?
Object.send(:remove_method, :puts)
puts "m14 ok"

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

load File.expand_path("../../sonicpi/strip.rb", __dir__)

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
  $sent[1] == ["/hub/register", "kick", 0] && $sent[2] == ["/hub/register", "hat", 1] &&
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

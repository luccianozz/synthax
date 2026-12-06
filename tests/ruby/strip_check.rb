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

# review #2: same chain names -> running fx nodes are controlled now, not at the next pass
$controlled.clear
$__mix_fx[:kick] = [{ "name" => "lpf", "params" => { "cutoff" => 70 } }]
$__mix_nodes[:kick][:fx0] = :lpfnode
__mix_apply_fx("kick", '[{"name": "lpf", "params": {"cutoff": 90}}]')
raise "live fx control: #{$controlled.inspect}" unless $controlled == [[:lpfnode, { cutoff: 90 }]]
__mix_apply_fx("kick", '[{"name": "hpf", "params": {"cutoff": 30}}]')
raise "chain change waits for next pass" unless $controlled.size == 1 && $__mix_fx[:kick][0]["name"] == "hpf"

# review #5: KEEP leaves Sonic Pi's own master values alone
$__mix_master.merge!(volume: 0.7, low: -60.0, cue: true)
__mix_apply_master(0.5, -1000, 0, -1000, -1000, -1000)
m = $__mix_master
raise "keep master fields: #{m.inspect}" unless m[:volume] == 0.5 && m[:low] == -60.0 && m[:mid] == 0 && m[:cue] == true
puts "review fixes ok"

# M6 Task 8: hello -> re-register everything the current Run started
$sent = []
def osc_send(host, port, path, *args) = $sent << [path, *args]
$__mix_live_loops = []
def live_loop(name, &blk) = $__mix_live_loops << name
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

# M6 Task 6: master fx node exists only while FX is on (per-pass chain cost); live-controlled when present
$controlled.clear
$__mix_master.merge!(fx_on: false, fx_type: "echo")
raise "fx off: no nodes" unless __mix_master_fx_opts.empty?
$__mix_master.merge!(fx_on: true, fx_mix: 0.3, fx_beats: 0.5)
raise "fx on: one node" unless __mix_master_fx_opts == [[:m_fx, :echo, { decay: 4, mix: 0.3, phase: 0.5 }]]
$__mix_nodes[:kick] = { m_fx: :echo }
$__mix_fx_running[:kick] = "echo"
__mix_apply_fx_master("echo", 1, 0.4, 1.0)
raise "same type: live control: #{$controlled.inspect}" unless $controlled == [[:echo, { mix: 0.4, phase: 1.0 }]]
$controlled.clear
__mix_apply_fx_master("lpf", 1, 0.4, 1.0)
raise "type change: dry the old node, rebuild next pass: #{$controlled.inspect}" unless $controlled == [[:echo, { mix: 0 }]]
__mix_apply_fx_master("bogus", 1, 0.3, 0.5)
raise "bad type ignored" unless $__mix_master[:fx_type] == "lpf"
puts "m6 master ok"

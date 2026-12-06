# Hybrid mode strip library for Sonic Pi 5.
# Loaded at Sonic Pi start from ~/.sonic-pi/config/init.rb:
#   run_file "/Users/lucianozavalazelada/PycharmProjects/synthax/sonicpi/strip.rb"
#
# In a buffer:
#   song :deep_minimal         # names the song (settings: mixes/deep_minimal.mix.json)
#   strip :kick do ... end     # like live_loop, plus EQ, effects, level, headphone cue
#
# Each strip is wrapped, outermost first:
#   master level (deck 2 fader) > headphone copy to outs 3-4 (pre-fader, post-EQ)
#   > master EQ (4 stacked :eq nodes, so a -60 dB kill is possible)
#   > strip level (volume, on/off) > strip EQ > the strip's effect chain > body
# The hub (python -m hybrid) sends values over OSC; they are applied to the
# running effect nodes at once. Without the hub everything plays at defaults,
# with the master at full volume so strips are audible on their own.

$__mix_hub = ["127.0.0.1", 4561]   # IPv4: "localhost" may resolve to ::1, where the hub is not listening
$__mix_order = 0
$__mix_master ||= { volume: 1.0, low: 0.0, mid: 0.0, high: 0.0, cue: false, cue_level: 0.8, xf: 1.0,
                    fx_type: "echo", fx_on: false, fx_mix: 0.5, fx_beats: 1.0 }
$__mix_strips ||= {}
$__mix_fx ||= {}
$__mix_nodes ||= {}      # strip -> its persistent chain nodes
$__mix_fx_nodes ||= {}   # strip -> the user's fx nodes of the current pass (die each pass)
$__mix_threads ||= {}    # strip -> its loop thread, to tell a dead loop from a live one
$__mix_song = nil
$__mix_names = []      # strips registered by the current Run, in order

MIX_EQ_DB = 15.0          # one :eq node spans -1..1 = -15..+15 dB
MIX_MASTER_EQ_NODES = 4
MIX_MASTER_FREQS = [100, 1000, 8000]

def __mix_eq_opts(lo_f, lo_db, mid_f, mid_db, hi_f, hi_db, nodes = 1)
  # Sonic Pi patches Numeric#clamp/min/max to take one argument, so clamp with Array#min/max.
  g = ->(db) { [[db.to_f / nodes / MIX_EQ_DB, -1.0].max, 1.0].min }   # to_f: 6 / 4 is 1 in Ruby
  { low_shelf: g.(lo_db), low_shelf_note: hz_to_midi(lo_f),
    mid: g.(mid_db), mid_note: hz_to_midi(mid_f),
    high_shelf: g.(hi_db), high_shelf_note: hz_to_midi(hi_f) }
end

def __mix_master_eq_opts
  m = $__mix_master
  f = MIX_MASTER_FREQS
  __mix_eq_opts(f[0], m[:low], f[1], m[:mid], f[2], m[:high], MIX_MASTER_EQ_NODES)
end

def __mix_strip_defaults
  { on: true, volume: 0.8, eq: [[100, 0.0], [1000, 0.0], [8000, 0.0]] }
end

def __mix_strip_eq_opts(st)
  __mix_eq_opts(*st[:eq].flatten)
end

# Headphone copy level. In fx_sound_out_stereo's graph the copy to `output` is
# in * pre_amp * pre_mix, while the pass-through to the speakers is
# in * pre_amp * amp (mix does nothing). So only pre_mix gates the headphones.
def __mix_master_amp
  $__mix_master[:volume].to_f * ($__mix_master[:xf] || 1.0).to_f
end

# Master beat FX: all four nodes live in every strip's chain (built once, M7);
# the selected one gets the wet amount, the others 0, so switching type is a
# live control with no wait.
MIX_FX = { "echo" => [:m_echo, :echo, { decay: 4 }], "lpf" => [:m_lpf, :lpf, { cutoff: 70 }],
           "hpf" => [:m_hpf, :hpf, { cutoff: 90 }], "reverb" => [:m_reverb, :reverb, { room: 0.8 }] }

def __mix_master_fx_live(type, key)
  m = $__mix_master
  live = { mix: (m[:fx_on] && m[:fx_type] == type) ? m[:fx_mix].to_f : 0 }
  live[:phase] = m[:fx_beats].to_f if key == :m_echo
  live
end

def __mix_master_fx_opts
  MIX_FX.map { |type, (key, fx, base)| [key, fx, base.merge(__mix_master_fx_live(type, key))] }
end

def __mix_apply_fx_master(type, on, mix, beats)
  return unless MIX_FX.key?(type.to_s)
  $__mix_master.merge!(fx_type: type.to_s, fx_on: on == 1, fx_mix: mix.to_f, fx_beats: beats.to_f)
  $__mix_nodes.values.each do |n|          # snapshot, see __mix_apply_master
    MIX_FX.each { |t, (key, _fx, _base)| control n[key], **__mix_master_fx_live(t, key) if n[key] }
  end
end

def __mix_cue_amp
  $__mix_master[:cue] ? $__mix_master[:cue_level] : 0
end

# Nest with_fx calls from a list of [key, fx, opts], keeping each node by key.
def __mix_nest(specs, nodes, &body)
  return body.call if specs.empty?
  key, fx, opts = specs.first
  Thread.current[:__mix_internal] = true       # the inspector reports only the code's own with_fx
  with_fx fx, opts do |node|
    nodes[key] = node
    __mix_nest(specs.drop(1), nodes, &body)
  end
end

# ---- Inspector (M10): what the code plays, live, without changing the code ----------
require "json"
$__mix_sets ||= {}           # every `set` the songs make: replayed to the hub on hello
$__mix_node_ids ||= {}       # node.id -> [strip, kind, name], so `control` can be attributed
$__mix_last_sent ||= {}      # rate limit per (strip, kind, name)
MIX_REPORT_SECONDS = 0.25
MIX_NODE_IDS_MAX = 1024     # node ids are never reused: forget the oldest

def __mix_now = Time.now.to_f

def __mix_enc(v)
  case v
  when Numeric, true, false, nil then v
  when Symbol then ":#{v}"
  when String then v
  else
    if v.respond_to?(:to_a) && !v.is_a?(Hash) && (a = v.to_a).size <= 8
      a.map { |x| __mix_enc(x) }
    else
      v.to_s
    end
  end
rescue StandardError
  v.to_s
end

def __mix_enc_opts(opts)
  JSON.generate((opts || {}).to_h.map { |k, v| [k.to_s, __mix_enc(v)] }.to_h)
end

def __mix_enc_json(v) = JSON.generate(__mix_enc(v))

def __mix_parse(json)
  v = JSON.parse(json)
  v.is_a?(String) && v.start_with?(":") ? v[1..].to_sym : v
rescue StandardError
  nil
end

# Send `args` on `addr` for `key` only when the payload changed and the key was
# quiet for MIX_REPORT_SECONDS (a 16th-note loop would otherwise flood OSC).
# Always `osc_send` to the hub: `osc` follows the thread's `use_osc`, which only
# strips set, so a plain live_loop's reports would go to Sonic Pi's own port.
def __mix_report(key, addr, *args)
  last, t = $__mix_last_sent[key]
  return if last == args
  return if t && __mix_now - t < MIX_REPORT_SECONDS
  $__mix_last_sent[key] = [args, __mix_now]
  osc_send *$__mix_hub, addr, *args
end

def __mix_strip_name = (Thread.current[:__mix_strip] || "").to_s

# Hooks on the runtime: every hook runs the original call whatever happens.
module MixHits
  %i[sample synth play].each do |m|
    define_method(m) do |*args, **opts, &blk|
      strip = __mix_strip_name
      begin
        osc_send *$__mix_hub, "/hub/hit", strip, (opts[:amp] || 1).to_f unless strip.empty?
        if m == :play   # one row per synth, the note is an option (not one row per note)
          name = current_synth.to_s
          __mix_report([strip, "play", name], "/hub/call", strip, "play", name, __mix_enc_opts({note: args.first}.merge(opts)))
        else
          name = args.first.to_s
          __mix_report([strip, m.to_s, name], "/hub/call", strip, m.to_s, name, __mix_enc_opts(opts))
        end
      rescue StandardError
        nil
      end
      node = super(*args, **opts, &blk)
      begin
        if node.respond_to?(:id)
          $__mix_node_ids[node.id] = [strip, m.to_s, name]
          $__mix_node_ids.shift while $__mix_node_ids.size > MIX_NODE_IDS_MAX   # control targets recent nodes
        end
      rescue StandardError
        nil
      end
      node
    end
  end

  def with_fx(fx, *args, &blk)
    raise "with_fx block must only accept 0 or 1 args" if blk && ![0, 1].include?(blk.arity)   # as Sonic Pi says
    internal = Thread.current[:__mix_internal]
    strip = __mix_strip_name
    super(fx, *args) do |node|
      Thread.current[:__mix_internal] = false
      begin
        unless internal
          opts = args.first.is_a?(Hash) ? args.first : {}
          __mix_report([strip, "fx", fx.to_s], "/hub/fxcode", strip, fx.to_s, __mix_enc_opts(opts))
          $__mix_node_ids[node.id] = [strip, "fx", fx.to_s] if node.respond_to?(:id)
        end
      rescue StandardError
        nil
      end
      next nil unless blk
      blk.arity == 0 ? blk.call : blk.call(node)     # a lambda with no args must not get the node
    end
  end

  def control(*args, **opts)
    begin
      node = args.first
      who = node.respond_to?(:id) ? $__mix_node_ids[node.id] : nil
      if who && !opts.empty?
        strip, kind, name = who
        __mix_report([strip, kind, name, "ctl"], "/hub/ctl", strip, kind, name, __mix_enc_opts(opts))
      end
    rescue StandardError
      nil
    end
    super(*args, **opts)
  end

  def set(k, v)
    r = super(k, v)
    begin
      $__mix_sets[k] = v
      osc_send *$__mix_hub, "/hub/set", k.to_s, __mix_enc_json(v)
    rescue StandardError
      nil
    end
    r
  end

  # Any Run with a live_loop (toolkit buffers have no song/strip) restarts the
  # control loops, which a Stop killed: otherwise /mix/set has no listener.
  def live_loop(name, *args, **opts, &blk)
    begin
      __mix_listen unless name.to_s.start_with?("__mix")
    rescue StandardError
      nil
    end
    super(name, *args, **opts, &blk)
  end

end
singleton_class.prepend(MixHits) unless singleton_class.include?(MixHits)

# Every tick (plain `tick :bar`, `ring.tick`, `[...].tick`) goes through Sonic Pi's
# thread-local counter, so the Inspector hooks that one place. The hook runs with the
# counter as self, where the library's methods are not visible: it reports through a
# lambda that closes over the library's context.
$__mix_tick_report = lambda do |key, value|
  __mix_report([__mix_strip_name, "tick", key], "/hub/tick", __mix_strip_name, key, value)
end

module MixTickHook
  def tick(k = :___sonic_pi_default_tick_key___, *args)
    r = super
    begin
      $__mix_tick_report.call(k == :___sonic_pi_default_tick_key___ ? "default" : k.to_s, r) if r.is_a?(Integer)
    rescue StandardError
      nil
    end
    r
  end
end

if defined?(SonicPi::Core::ThreadLocalCounter)
  c = SonicPi::Core::ThreadLocalCounter.singleton_class
  c.prepend(MixTickHook) unless c.include?(MixTickHook)
end

# Not called `mix`: buffers commonly `define :mix` themselves, and a Sonic Pi
# define replaces any method of the same name for every buffer until restart.
def song(name)
  $__mix_order = 0
  $__mix_song = name.to_s
  $__mix_names = []
  $__mix_last_sent.clear          # the hub clears its strips on /hub/song: report unchanged calls again
  $__mix_late_logged.clear
  # no hub mark: bar 1 = this Run's bar, unless strips are still playing (a re-Run keeps the song going)
  fresh = !$__mix_hub_start && $__mix_threads.values.none? { |t| t&.alive? }
  $__mix_start_bar = (__mix_link_beat_logical / MIX_BAR_BEATS).floor if $__mix_start_bar.nil? || fresh
  osc_send *$__mix_hub, "/hub/song", name.to_s
  osc_send *$__mix_hub, "/hub/bar_is", __mix_song_pos        # an unmarked hub adopts our bar 1
  __mix_listen
end

# ---- blocks (M11): a strip plays only inside its bars, counted from the song start ----
# Sonic Pi reads Link itself; the hub only says which bar is bar 1 (/mix/start).
MIX_BAR_BEATS = 4
MIX_BEAT_EPS = 0.02           # a sleep that lands a hair before the boundary still counts as on it
$__mix_blocks ||= {}
$__mix_start_bar ||= nil      # Link bar index of song bar 1

def __mix_blocks(from, to, blocks, name = nil)
  return [] if from.nil? && to.nil? && blocks.nil?
  given = blocks.nil? ? [[from || 1, to]] : blocks          # to: alone starts at bar 1
  ok = given.is_a?(Array) && given.all? { |b| b.is_a?(Array) && b.size == 2 && b[0].is_a?(Integer) && (b[1].nil? || (b[1].is_a?(Integer) && b[1] >= b[0])) }
  return given if ok
  puts "mixer: blocks ignored for #{name}: #{{ from: from, to: to, blocks: blocks }.compact.inspect} (whole bars, from <= to)"
  []
end

def __mix_in_block?(blocks, bar) = blocks.empty? || blocks.any? { |f, t| bar >= f && (t.nil? || bar <= t) }
def __mix_link_beat_now = @link_api.link_get_now_beat_and_phase[1].to_f
def __mix_link_beat_logical = @link_api.link_get_beat_at_clock_time(__get_spider_time + __current_sched_ahead_time).to_f
def __mix_song_bar(link_beat) = ((link_beat + MIX_BEAT_EPS) / MIX_BAR_BEATS).floor - ($__mix_start_bar || 0) + 1
# Positions in bars (fractional) travel between hub and Sonic Pi: the latency between the
# two readings cancels, so a whole bar is never off by one.
def __mix_song_pos = __mix_link_beat_now / MIX_BAR_BEATS - ($__mix_start_bar || 0) + 1
$__mix_hub_start ||= false    # a hub mark arrived: the hub owns bar 1 from now on

def __mix_apply_start(pos)
  $__mix_hub_start = true
  $__mix_start_bar = (__mix_link_beat_now / MIX_BAR_BEATS - pos.to_f + 1).round
end

# Sleep to the next bar boundary from logical time, in Link beats (follows tempo changes).
# Never `link`: it targets the boundary 0.5 s after *real* time and can skip a bar.
def __mix_wait_bar
  phase = (__mix_link_beat_logical + MIX_BEAT_EPS) % MIX_BAR_BEATS - MIX_BEAT_EPS   # -eps..4-eps: just under a boundary counts as on it
  with_bpm(:link) { sleep MIX_BAR_BEATS - phase }
end

# ---- late passes (M14) ----
# Building a strip's chain costs ~0.6 s of real time at Run (each with_fx waits for the
# server twice) while the Run's logical clock stands still, so later strips start late and
# Sonic Pi kills a thread more than sched_ahead + 1 s behind. A late pass skips forward to
# the first Link bar boundary safely ahead of real time instead.
MIX_LATE_SECONDS = 0.25
MIX_LATE_MARGIN = 0.1
$__mix_late_logged ||= {}

def __mix_late_by = Process.clock_gettime(Process::CLOCK_REALTIME) - __get_spider_time.to_f
def __mix_link_bps = @link_api.link_tempo.to_f / 60.0

def __mix_catch_up_beats(beat_logical, beat_now, lead_beats)
  target = ((beat_now + lead_beats) / MIX_BAR_BEATS).ceil * MIX_BAR_BEATS
  [target - beat_logical, 0.0].max
end

def __mix_catch_up(name)
  late = __mix_late_by
  return unless late > MIX_LATE_SECONDS
  begin
    now, bps, sat = __mix_link_beat_now, __mix_link_bps, current_sched_ahead_time
  rescue StandardError
    return                                    # no Link reading: play as is (Sonic Pi may still warn)
  end
  return unless now > 0 && bps > 0            # Link's RPCs return 0 when they fail: never sleep on a bogus beat
  # The pass's own beat (at its logical time + sched_ahead) from the same reading: one RPC,
  # and the sleep is bounded by the lateness plus one bar whatever Link answers.
  beats = __mix_catch_up_beats(now + (sat - late) * bps, now, (sat + MIX_LATE_MARGIN) * bps)
  unless $__mix_late_logged[name]
    $__mix_late_logged[name] = true
    puts "mixer: #{name} started late, joining at the next bar"
  end
  with_bpm(:link) { sleep beats } if beats > 0
end

def strip(name, from: nil, to: nil, blocks: nil, &body)
  name = name.to_sym
  $__mix_blocks[name] = __mix_blocks(from, to, blocks, name)
  osc_send *$__mix_hub, "/hub/register", name.to_s, $__mix_order, JSON.generate($__mix_blocks[name])
  $__mix_names << name.to_s unless $__mix_names.include?(name.to_s)
  $__mix_order += 1
  __mix_listen
  wrapped = proc do
    use_osc *$__mix_hub
    Thread.current[:__mix_strip] = name
    $__mix_threads[name] = Thread.current
    __mix_guard("late") { __mix_catch_up(name) }
    unless ($__mix_blocks[name] || []).empty?   # read each bar: a re-Run can change the blocks, even mid-wait
      __mix_guard("block") { __mix_wait_bar until __mix_in_block?($__mix_blocks[name] || [], __mix_song_bar(__mix_link_beat_logical)) }
    end
    fx_nodes = {}
    $__mix_fx_nodes[name] = fx_nodes          # the user's fx: rebuilt each pass, controllable meanwhile
    __mix_nest(__mix_fx_specs($__mix_fx[name] || []), fx_nodes, &body)
  end
  nodes = $__mix_nodes[name]
  thread = $__mix_threads[name]
  loop_alive = thread.nil? || thread.alive?    # a body that raised kills its loop; its nodes outlive it briefly
  if nodes && !nodes.empty? && nodes.values.none?(&:destroyed?) && loop_alive
    live_loop name, &wrapped          # re-Run: the loop keeps its chain (Sonic Pi keeps the thread)
  else
    nodes = {}                        # first Run, or after Stop killed the chain
    $__mix_nodes[name] = nodes
    __mix_nest(__mix_base_specs(name), nodes) { live_loop name, &wrapped }
  end
end

# The mixer chain around a strip's loop, outermost first. Built once per Run
# (with_fx keeps its node alive for as long as the loop inside it runs), so
# mute, fader and EQ act on tails and a loop pass builds no mixer nodes.
# M12: a post-fader copy of everything to the loopback (BlackHole 3-4), outermost so it is
# what the speakers get. Only when init.rb set $__mix_loop_out from the audio device: an
# output above num_outputs would write to an internal bus.
MIX_LOOP_OUTS = { "Sonic Pi Out" => 7, "Sonic Pi Laptop" => 5 }   # the aggregates' BlackHole 3-4
MIX_AUDIO_TOML = File.expand_path("~/.sonic-pi/config/v5-audio-settings.toml")

def __mix_loop_out_for(sound_card_name) = MIX_LOOP_OUTS[sound_card_name.to_s]

# Headphones are outputs 3-4 on the DDJ-400; the laptop aggregate has none there (3-4 is
# BlackHole 1-2, deck 1's loopback pair), so no cue node.
def __mix_cue_out = $__mix_loop_out == MIX_LOOP_OUTS["Sonic Pi Laptop"] ? nil : 3

def __mix_loop_out_from(toml)
  __mix_loop_out_for(File.read(toml)[/^sound_card_name\s*=\s*"([^"]*)"/, 1])
rescue StandardError
  nil
end

# Read once per boot (init.rb loads this file): a later run_file keeps it, so switching
# the toml takes effect only with the Sonic Pi restart that switches the device too.
$__mix_loop_out = __mix_loop_out_from(MIX_AUDIO_TOML) unless defined?($__mix_loop_out)

def __mix_base_specs(name)
  st = $__mix_strips[name] || __mix_strip_defaults
  specs = []
  specs << [:loop_out, :sound_out_stereo, { output: $__mix_loop_out, pre_mix: 1 }] if $__mix_loop_out
  specs << [:m_level, :level, { amp: __mix_master_amp }]
  specs << [:cue, :sound_out_stereo, { output: __mix_cue_out, pre_mix: __mix_cue_amp }] if __mix_cue_out
  MIX_MASTER_EQ_NODES.times { |i| specs << [:"m_eq#{i}", :eq, __mix_master_eq_opts] }
  specs.concat(__mix_master_fx_opts)
  specs << [:s_level, :level, { amp: st[:on] ? st[:volume] : 0 }]
  specs << [:s_eq, :eq, __mix_strip_eq_opts(st)]
end

# The strip's effect chain as with_fx specs. An entry Sonic Pi can't run (unknown
# name, params that aren't numbers) is skipped with a log line: with_fx would raise
# inside the strip's live_loop, and that stops the loop for good.
def __mix_fx_specs(chain)
  chain.each_with_index.filter_map do |f, i|
    name = f["name"].to_s.to_sym
    params = (f["params"] || {}).transform_keys(&:to_sym)
    if fx_names.to_a.include?(name) && params.values.all? { |v| v.is_a?(Numeric) }
      [:"fx#{i}", name, params]
    else
      puts "mixer: skipping fx #{f.inspect}"
      nil
    end
  end
end

# A new chain from the hub. Same effects in the same order: control the running
# nodes now. Different effects: rebuilt at the strip's next pass.
def __mix_apply_fx(name, chain_json)
  require "json"
  chain = JSON.parse(chain_json)
  old = $__mix_fx[name.to_sym] || []
  $__mix_fx[name.to_sym] = chain
  return unless chain.map { |f| f["name"] } == old.map { |f| f["name"] }
  n = $__mix_fx_nodes[name.to_sym] || {}
  __mix_fx_specs(chain).each { |key, _fx, params| control n[key], **params if n[key] && !params.empty? }
end

# Apply hub values to the running effects. A strip whose effects don't exist
# yet (loop not started, or stopped) only has its values stored.
def __mix_apply_strip(name, on, vol, *eq)
  st = { on: on == 1, volume: vol, eq: eq.each_slice(2).to_a }
  $__mix_strips[name.to_sym] = st
  n = $__mix_nodes[name.to_sym] || {}
  control n[:s_level], amp: st[:on] ? st[:volume] : 0 if n[:s_level]
  control n[:s_eq], **__mix_strip_eq_opts(st) if n[:s_eq]
end

MIX_KEEP = -1000   # the hub doesn't know this field yet (e.g. just restarted): keep ours

def __mix_apply_master(*values)
  m = $__mix_master
  %i[volume low mid high cue cue_level xf].zip(values).each do |k, v|
    next if v.nil?
    next if v <= MIX_KEEP
    m[k] = k == :cue ? v == 1 : v
  end
  eq = __mix_master_eq_opts
  $__mix_nodes.values.each do |n|          # snapshot: a Run may add a strip while we iterate
    control n[:m_level], amp: __mix_master_amp if n[:m_level]
    control n[:cue], pre_mix: __mix_cue_amp if n[:cue]
    MIX_MASTER_EQ_NODES.times { |i| control n[:"m_eq#{i}"], **eq if n[:"m_eq#{i}"] }
  end
end

# An error inside a live_loop stops it for good, so a bad message must never
# take the mixer down mid-set: log it and keep listening.
def __mix_guard(what)
  yield
rescue StandardError => e
  puts "mixer: #{what} ignored: #{e.message}"
end

# A hub that (re)starts asks who is playing: answer with the current Run's song and
# strips, and with our master values so the window can show them.
def __mix_hello
  $__mix_last_sent.clear          # a (re)started hub needs every call again, changed or not
  osc_send *$__mix_hub, "/hub/song", $__mix_song if $__mix_song
  $__mix_names.each_with_index { |n, i| osc_send *$__mix_hub, "/hub/register", n, i, JSON.generate($__mix_blocks[n.to_sym] || []) }
  m = $__mix_master
  $__mix_sets.each { |k, v| osc_send *$__mix_hub, "/hub/set", k.to_s, __mix_enc_json(v) }
  osc_send *$__mix_hub, "/hub/master_is", m[:volume].to_f, m[:low].to_f, m[:mid].to_f, m[:high].to_f,
           (m[:cue] ? 1 : 0), m[:cue_level].to_f, (m[:xf] || 1.0).to_f,
           (m[:fx_type] || "echo").to_s, (m[:fx_on] ? 1 : 0), (m[:fx_mix] || 0.5).to_f, (m[:fx_beats] || 1.0).to_f
  osc_send *$__mix_hub, "/hub/bar_is", __mix_song_pos if $__mix_start_bar
end

# Control loops: started (or kept) by every song/strip call, so they survive Stop.
def __mix_listen
  live_loop :__mix_in_hello do
    use_real_time
    sync "/osc*/mix/hello"
    __mix_guard("/mix/hello") { __mix_hello }
  end

  live_loop :__mix_in_strip do
    use_real_time
    args = sync "/osc*/mix/strip"
    __mix_guard("/mix/strip") { __mix_apply_strip(*args) }
  end

  live_loop :__mix_in_master do
    use_real_time
    args = sync "/osc*/mix/master"
    __mix_guard("/mix/master") { __mix_apply_master(*args) }
  end

  live_loop :__mix_in_fx_master do
    use_real_time
    args = sync "/osc*/mix/fx_master"
    __mix_guard("/mix/fx_master") { __mix_apply_fx_master(*args) }
  end

  live_loop :__mix_in_set do
    use_real_time
    key, json = sync "/osc*/mix/set"
    __mix_guard("/mix/set") do
      v = __mix_parse(json)
      set key.to_s.to_sym, v unless v.nil?
    end
  end

  live_loop :__mix_in_fx do
    use_real_time
    name, chain = sync "/osc*/mix/fx"
    __mix_guard("/mix/fx") { __mix_apply_fx(name, chain) }
  end

  live_loop :__mix_in_start do
    use_real_time
    n = sync("/osc*/mix/start")[0]
    __mix_guard("/mix/start") { __mix_apply_start(n) }
  end
end

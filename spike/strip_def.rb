# Spike 3 helper, loaded with run_file from spike_strip.rb.
# (a) is a plain Ruby def callable from a buffer?
# (b) can a separate loop control a live :eq node from OSC?
# (c) can sample/synth/play be wrapped to report hits?

module SpikeHits
  def sample(*args, **opts, &blk)
    __spike_hit(opts)
    super
  end

  def synth(*args, **opts, &blk)
    __spike_hit(opts)
    super
  end

  def play(*args, **opts, &blk)
    __spike_hit(opts)
    super
  end

  def __spike_hit(opts)
    name = Thread.current[:spike_strip]
    return unless name
    osc "/hub/hit", name.to_s, (opts[:amp] || 1).to_f
  end
end
singleton_class.prepend(SpikeHits) unless singleton_class.include?(SpikeHits)

def spike_strip(name, &body)
  live_loop name do
    use_osc "127.0.0.1", 4561
    Thread.current[:spike_strip] = name
    with_fx :eq, high_shelf: (get(:"#{name}_mid") || 0), high_shelf_note: 96 do |fx|
      set :"#{name}_eq_node", fx
      body.call
    end
  end
end

live_loop :spike_eq_in do
  use_real_time
  n, g = sync "/osc*/mix/test"
  set :"#{n}_mid", g
  node = get(:"#{n}_eq_node")
  control node, high_shelf: g if node
end

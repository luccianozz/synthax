# Loads sonicpi/strip.rb outside Sonic Pi, with Sonic Pi's core patches that bit us.
class Numeric
  def clamp(other) = [[self, other].min, -other].max   # Sonic Pi: one argument (core.rb:989)
end

def hz_to_midi(freq) = 69 + 12 * Math.log2(freq / 440.0)

load File.expand_path("../../sonicpi/strip.rb", __dir__)

opts = __mix_eq_opts(100, -60, 1000, 0, 8000, 6, MIX_MASTER_EQ_NODES)
raise "low kill split over 4 nodes: #{opts[:low_shelf]}" unless opts[:low_shelf] == -1.0
raise "high +6 dB over 4 nodes: #{opts[:high_shelf]}" unless (opts[:high_shelf] - 0.1).abs < 1e-9
raise "strip clamps at -15 dB: #{__mix_eq_opts(100, -40, 1000, 0, 8000, 0)[:low_shelf]}" unless __mix_eq_opts(100, -40, 1000, 0, 8000, 0)[:low_shelf] == -1.0
puts "strip.rb ok"

raise "song must exist" unless respond_to?(:song, true)
raise "library must not define mix (collides with user defines)" if respond_to?(:mix, true)
puts "names ok"

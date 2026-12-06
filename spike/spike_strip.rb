# Spike 3: strip mechanics. Paste into a Sonic Pi buffer, start
# spike/spike_link.py first, then press Run.
run_file "/Users/lucianozavalazelada/PycharmProjects/synthax/spike/strip_def.rb"

use_bpm :link

spike_strip :hat do
  use_bpm :link
  sample :drum_cymbal_closed, amp: 0.8
  sleep 0.5
end

spike_strip :kick do
  use_bpm :link
  sample :bd_haus, amp: 1.2
  sleep 1
end

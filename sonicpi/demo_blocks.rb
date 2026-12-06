# Deep minimal arranged in blocks (M11). Bars count from the mixer's song start
# ("Phrase start" in the window, SHIFT + deck 2 CUE on the controller); without
# the mixer, bar 1 is the bar this Run started in.
#   from: 3          -> plays from bar 3 on
#   from: 5, to: 12  -> bars 5 to 12 inclusive, then silent
#   blocks: [[9, 16], [25, nil]] -> two blocks, the second open-ended
# A block starts on beat 1 of its bar with the pattern at its start; a block
# ends at the end of the pass that reaches its last bar.

song :blocks_demo
use_debug false

strip :kick do
  use_bpm :link
  4.times do
    k = synth :sine, note: :d4, note_slide: 0.04, attack: 0, sustain: 0.1, release: 0.35, amp: 1.8
    control k, note: :d1
    synth :noise, attack: 0, release: 0.008, cutoff: 110, amp: 0.2
    sleep 1
  end
end

strip :hat, from: 3 do
  use_bpm :link
  4.times do
    sleep 1
    sample :drum_cymbal_closed, amp: 0.25, rate: 1.3
    sleep 1
  end
end

strip :sub, from: 5, to: 12 do
  use_bpm :link
  bar = tick(:bar)
  n = note(:d1) + (ring 0, 0, 0, 0, 1, 0, 0, 3)[bar]
  4.times do
    sleep 0.5
    2.times do |i|
      vel = (ring 1.0, 0.8)[i]
      synth :sine, note: n, attack: 0.004, sustain: 0.08, release: 0.12, amp: 1.5 * vel
      synth :saw,  note: n, attack: 0.004, release: 0.15, amp: 0.5 * vel
      sleep 0.25
    end
  end
end

strip :drone, blocks: [[9, 16], [25, nil]] do
  use_bpm :link
  synth :dark_ambience, note: :d5, attack: 8, sustain: 16, release: 8, amp: 0.6
  sleep 32
end

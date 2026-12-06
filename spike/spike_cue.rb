# Spike 2: headphone sharing. Paste into a Sonic Pi buffer and press Run.
# Rekordbox: deck 1 playing, press its headphone CUE so you hear it in headphones.
# Pass (5 min): kick heard in headphones AND speakers, Rekordbox still in
# headphones, no clicks.

use_bpm :link

live_loop :cue_kick do
  with_fx :sound_out_stereo, output: 3 do
    sample :bd_haus, amp: 0.6
  end
  sleep 1
end

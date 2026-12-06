# Check 3, Link sync: paste into a Sonic Pi buffer and press Run.
#
# Before running:
#   1. Rekordbox in Performance mode, track playing on deck 1.
#   2. Turn on LINK in Rekordbox's global section, then LINK on deck 1.
#   3. Keep the Sonic Pi audio output on the DDJ-400 (Preferences, Audio)
#      so both sounds come out of the same speakers.
#
# Pass: the kick lands on the track's kick for 10 minutes with no drift,
# and follows when you change deck 1's tempo.
# If the kick is steady but on the wrong beat of the bar, change the 4
# in link_sync to 16 and run again.

use_bpm :link
# link_sync 4  # blocks forever with Rekordbox; only uncomment if the bar is off

live_loop :link_kick do
  use_bpm :link
  sample :bd_haus, amp: 1.2
  sleep 1
end

live_loop :link_bar do
  use_bpm :link
  sample :elec_tick, amp: 0.8   # one tick on every bar's first beat
  sleep 4
end

live_loop :link_report do
  use_bpm :link
  puts "Link BPM: #{current_bpm.round(2)}"
  sleep 16
end

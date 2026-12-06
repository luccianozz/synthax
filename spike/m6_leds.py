"""M6 LED spike: which MIDI messages light the DDJ-400's deck 2 pads and CUE?

  python3 spike/m6_leds.py           # pads 0-7 (ch 10) and CUE (ch 2 note 84): on 1 s, off
  python3 spike/m6_leds.py colours   # pad 1: velocities 1..127 in steps of 9, 0.7 s each

Watch whether Rekordbox turns them off again by itself (within 10 s).
Stop the mixer first: it owns the DDJ-400 output.
"""
import sys
import time

import mido

name = next(n for n in mido.get_output_names() if "DDJ-400" in n)
out = mido.open_output(name)


def note(ch, n, vel):
    out.send(mido.Message("note_on", channel=ch - 1, note=n, velocity=vel))


if "colours" in sys.argv:
    for vel in range(1, 128, 9):
        print("pad 1 velocity", vel)
        note(10, 0, vel)
        time.sleep(0.7)
    note(10, 0, 0)
else:
    for n in range(8):
        print("pad", n + 1, "on")
        note(10, n, 127)
        time.sleep(0.4)
    print("CUE on")
    note(2, 84, 127)
    print("all on for 10 s: does Rekordbox clear them?")
    time.sleep(10)
    for n in range(8):
        note(10, n, 0)
    note(2, 84, 0)
    print("all off")
out.close()

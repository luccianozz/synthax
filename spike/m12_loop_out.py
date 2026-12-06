"""M12 spike: does Sonic Pi's `sound_out_stereo output: 7` land on BlackHole 16ch channels 3-4?

  python3 spike/m12_loop_out.py              tone on output 7, print per-channel peaks (BlackHole 1-4)
  python3 spike/m12_loop_out.py --out 3      same, any Sonic Pi output (3 = headphones)
  python3 spike/m12_loop_out.py --measure    no tone: 5 s of peaks (deck 1 level for DECK1_MIX_GAIN)
"""
import argparse
import time

import numpy as np
import sounddevice as sd

from hybrid.sonic_pi_cmd import SonicPiCommand

p = argparse.ArgumentParser()
p.add_argument("--out", type=int, default=7)
p.add_argument("--measure", action="store_true")
a = p.parse_args()
dev = next(i for i, d in enumerate(sd.query_devices()) if "BlackHole 16ch" in d["name"] and d["max_input_channels"] >= 4)
rate = int(sd.query_devices(dev)["default_samplerate"])
print("BlackHole 16ch", dev, rate, "Hz")
blocks = []
with sd.InputStream(device=dev, channels=4, samplerate=rate, dtype="float32", callback=lambda d, f, t, s: blocks.append(d.copy())):
    time.sleep(1.0)
    before = len(blocks)
    if not a.measure:
        print("sent", SonicPiCommand().run_code(f"with_fx :sound_out_stereo, output: {a.out}, pre_mix: 1 do\n  play 72, sustain: 3, release: 0.5, amp: 0.5\nend"))
    time.sleep(5.0)
pre = np.concatenate(blocks[:before]) if before else np.zeros((1, 4))
post = np.concatenate(blocks[before:])
fmt = lambda x: "  ".join(f"ch{c + 1} {np.max(np.abs(x[:, c])):.3f}" for c in range(4))
print("before:", fmt(pre))
print("after: ", fmt(post))

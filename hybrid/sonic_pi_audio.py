"""Switch Sonic Pi's audio device between the DDJ-400 rig and the Mac alone (M12).

  python3 -m hybrid.sonic_pi_audio ddj      Sonic Pi Out: DDJ-400 1-4 + BlackHole, 8 outputs
  python3 -m hybrid.sonic_pi_audio laptop   Sonic Pi Laptop: Mac speakers 1-2 + BlackHole, 6 outputs

Restart Sonic Pi afterwards. init.rb derives $__mix_loop_out from the same line.
"""
import re
import sys
from pathlib import Path

TOML = Path.home() / ".sonic-pi/config/v5-audio-settings.toml"
MODES = {"ddj": ("Sonic Pi Out", 8), "laptop": ("Sonic Pi Laptop", 6)}


def switch(path: Path, mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    name, outs = MODES[mode]
    text = path.read_text()
    text = re.sub(r'^sound_card_name = ".*"$', f'sound_card_name = "{name}"', text, flags=re.M)
    text = re.sub(r"^num_outputs = \d+$", f"num_outputs = {outs}", text, flags=re.M)
    path.write_text(text)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in MODES:
        sys.exit(__doc__)
    switch(TOML, sys.argv[1])
    print(f"Sonic Pi audio: {MODES[sys.argv[1]][0]}. Quit Sonic Pi (Cmd+Q) and open it again.")

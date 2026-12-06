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
    text, n_name = re.subn(r'^sound_card_name\s*=\s*".*"$', f'sound_card_name = "{name}"', text, flags=re.M)
    text, n_outs = re.subn(r"^num_outputs\s*=\s*\d+$", f"num_outputs = {outs}", text, flags=re.M)
    for key, n in (("sound_card_name", n_name), ("num_outputs", n_outs)):
        if n == 0:     # only commented out: nothing would change, so say so instead of claiming success
            raise ValueError(f"{key} not found in {path}: add an uncommented '{key} = …' line first")
    path.write_text(text)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in MODES:
        sys.exit(__doc__)
    try:
        switch(TOML, sys.argv[1])
    except ValueError as e:
        sys.exit(str(e))
    print(f"Sonic Pi audio: {MODES[sys.argv[1]][0]}. Quit Sonic Pi (Cmd+Q) and open it again.")

#!/usr/bin/env python3
"""
DDJ-400 hybrid checks for Sonic Pi Studio (milestone M0).

Check 1, MIDI sharing:  can this script read the DDJ-400's controls while
                        Rekordbox is also using the controller?
Check 2, audio sharing: can this script play to the DDJ-400's master output
                        (outputs 1-2) while Rekordbox plays a track?

Usage:
  python3 hybrid_check.py devices
  python3 hybrid_check.py midi  [--port DDJ-400] [--channel 2] [--seconds 120] [--log midi_log.csv]
  python3 hybrid_check.py audio [--device DDJ-400] [--minutes 10] [--level -24]

Requires: pip3 install mido python-rtmidi sounddevice numpy
"""

import argparse
import csv
import math
import sys
import threading
import time
from collections import defaultdict

# -----------------------------------------------------------------------------
# Check 1: MIDI sharing
# -----------------------------------------------------------------------------

# Pioneer controllers send 14-bit faders and knobs as two CCs: the coarse value
# on CC n (0-31) and the fine value on CC n+32 (32-63). Only the coarse half is
# used to look for gaps, because the fine half wraps around constantly.
COARSE_CC_MAX = 31
JUMP_WARN = 8  # a jump bigger than this on a slow sweep suggests lost messages


class ControlStats:
    """Per-control counters for one MIDI control (channel, kind, number)."""

    def __init__(self):
        self.count = 0
        self.min = None
        self.max = None
        self.last = None
        self.max_jump = 0
        self.big_jumps = 0

    def add(self, value, track_jumps):
        self.count += 1
        self.min = value if self.min is None else min(self.min, value)
        self.max = value if self.max is None else max(self.max, value)
        if track_jumps and self.last is not None:
            jump = abs(value - self.last)
            self.max_jump = max(self.max_jump, jump)
            if jump > JUMP_WARN:
                self.big_jumps += 1
        self.last = value


class MidiSession:
    """Collects statistics for every control seen, keyed by channel and number."""

    def __init__(self, focus_channel):
        self.focus_channel = focus_channel  # 1-based, as printed on the gear
        self.stats = defaultdict(ControlStats)
        self.total = 0

    @staticmethod
    def key_for(msg):
        """Return (channel 1-based, kind, number, value, track_jumps) or None."""
        if msg.type == "control_change":
            track = msg.control <= COARSE_CC_MAX
            return msg.channel + 1, "CC", msg.control, msg.value, track
        if msg.type in ("note_on", "note_off"):
            value = msg.velocity if msg.type == "note_on" else 0
            return msg.channel + 1, "NOTE", msg.note, value, False
        if msg.type == "pitchwheel":
            return msg.channel + 1, "PITCH", 0, msg.pitch, False
        return None

    def add(self, msg):
        info = self.key_for(msg)
        if info is None:
            return None
        channel, kind, number, value, track = info
        self.total += 1
        self.stats[(channel, kind, number)].add(value, track)
        return info

    def report(self, seconds):
        print()
        print(f"Messages received: {self.total} in {seconds:.0f} s")
        if not self.stats:
            print("No messages arrived. FAIL: this app could not read the DDJ-400.")
            return
        print()
        print(f"{'Ch':>3} {'Type':<5} {'No.':>4} {'Count':>6} {'Min':>6} {'Max':>6} {'MaxJump':>8} {'BigJumps':>9}")
        for (channel, kind, number), s in sorted(self.stats.items()):
            mark = "  <- deck 2" if channel == self.focus_channel else ""
            jump = f"{s.max_jump:>8}" if kind == "CC" and number <= COARSE_CC_MAX else f"{'-':>8}"
            big = f"{s.big_jumps:>9}" if kind == "CC" and number <= COARSE_CC_MAX else f"{'-':>9}"
            print(f"{channel:>3} {kind:<5} {number:>4} {s.count:>6} {s.min:>6} {s.max:>6} {jump} {big}{mark}")
        print()
        focus = [k for k in self.stats if k[0] == self.focus_channel]
        swept = [k for k in focus if k[1] == "CC" and k[2] <= COARSE_CC_MAX
                 and self.stats[k].min == 0 and self.stats[k].max == 127]
        gaps = [k for k in swept if self.stats[k].big_jumps > 0]
        if not focus:
            print(f"No messages on MIDI channel {self.focus_channel}. Move deck 2 controls, or try --channel.")
        elif not swept:
            print("Deck 2 messages arrived, but no control was swept fully from 0 to 127.")
            print("Sweep the deck 2 channel fader slowly end to end a few times, then run again.")
        elif gaps:
            print(f"Possible lost messages on {len(gaps)} swept control(s): values jumped by more than {JUMP_WARN}.")
            print("Repeat with a slower sweep. If jumps remain, check 1 FAILS.")
        else:
            print("Swept controls arrived smoothly with no gaps.")
            print("Check 1 PASSES if Rekordbox also reacted to the same moves during this run.")


def find_port(names, wanted):
    wanted = wanted.lower()
    for name in names:
        if wanted in name.lower():
            return name
    return None


def run_midi(args):
    import mido

    names = mido.get_input_names()
    port_name = find_port(names, args.port)
    if port_name is None:
        print(f"No MIDI input matching '{args.port}'. Inputs seen: {names or 'none'}")
        sys.exit(1)

    session = MidiSession(args.channel)
    log_file = open(args.log, "w", newline="") if args.log else None
    writer = csv.writer(log_file) if log_file else None
    if writer:
        writer.writerow(["t_seconds", "channel", "type", "number", "value"])

    print(f"Listening on '{port_name}' for {args.seconds} s.")
    print("Keep Rekordbox open in Performance mode with deck 2 empty.")
    print("Then: sweep the deck 2 channel fader slowly, turn its EQ knobs, press a few pads.")
    print("Watch that Rekordbox reacts too. Ctrl-C stops early.\n")

    start = time.monotonic()
    try:
        with mido.open_input(port_name) as port:
            while time.monotonic() - start < args.seconds:
                for msg in port.iter_pending():
                    info = session.add(msg)
                    if info is None:
                        continue
                    channel, kind, number, value, _ = info
                    t = time.monotonic() - start
                    if writer:
                        writer.writerow([f"{t:.4f}", channel, kind, number, value])
                    if channel == args.channel and not args.quiet:
                        print(f"{t:8.3f}s  ch{channel} {kind} {number:>3} = {value}")
                time.sleep(0.001)
    except KeyboardInterrupt:
        pass
    finally:
        if log_file:
            log_file.close()

    session.report(time.monotonic() - start)


# -----------------------------------------------------------------------------
# Check 2: audio sharing
# -----------------------------------------------------------------------------

SAMPLE_RATE = 44100  # the DDJ-400 runs at 44.1 kHz; opening it at another rate would disturb Rekordbox


class BeepSource:
    """A short 880 Hz beep once per second, quiet enough to sit under a track."""

    def __init__(self, level_db, rate=SAMPLE_RATE, beep_seconds=0.08, freq=880.0):
        self.gain = 10 ** (level_db / 20.0)
        self.rate = rate
        self.beep_len = int(beep_seconds * rate)
        self.freq = freq
        self.pos = 0  # sample position within the current second

    def fill(self, out):
        """Write the next len(out) frames into a (frames, channels) array."""
        import numpy as np

        frames = out.shape[0]
        idx = (self.pos + np.arange(frames)) % self.rate
        on = idx < self.beep_len
        env = np.where(on, np.sin(np.pi * np.clip(idx, 0, self.beep_len) / self.beep_len), 0.0)
        tone = np.sin(2 * np.pi * self.freq * idx / self.rate) * env * self.gain
        out[:] = tone[:, None]
        self.pos = (self.pos + frames) % self.rate


def run_audio(args):
    import numpy as np  # noqa: F401  (imported so a missing package fails early)
    import sounddevice as sd

    device_index = None
    for i, dev in enumerate(sd.query_devices()):
        if args.device.lower() in dev["name"].lower() and dev["max_output_channels"] >= 2:
            device_index = i
            break
    if device_index is None:
        print(f"No output device matching '{args.device}'. Run: python3 hybrid_check.py devices")
        sys.exit(1)

    dev = sd.query_devices(device_index)
    if int(dev["default_samplerate"]) != SAMPLE_RATE:
        print(f"Note: device default rate is {dev['default_samplerate']:.0f} Hz; opening at {SAMPLE_RATE} Hz.")

    source = BeepSource(args.level)
    counters = {"callbacks": 0, "underflows": 0}
    lock = threading.Lock()

    def callback(outdata, frames, time_info, status):
        source.fill(outdata)
        with lock:
            counters["callbacks"] += 1
            if status.output_underflow:
                counters["underflows"] += 1

    seconds = args.minutes * 60
    print(f"Playing a quiet beep every second to '{dev['name']}' outputs 1-2 for {args.minutes} min.")
    print("Start a track on deck 1 in Rekordbox. You should hear both on the master output.")
    print("Listen for clicks or dropouts in either sound. Ctrl-C stops early.\n")

    start = time.monotonic()
    try:
        with sd.OutputStream(device=device_index, samplerate=SAMPLE_RATE, channels=2,
                             dtype="float32", latency="low", callback=callback):
            next_report = 30
            while time.monotonic() - start < seconds:
                time.sleep(0.25)
                elapsed = time.monotonic() - start
                if elapsed >= next_report:
                    with lock:
                        u = counters["underflows"]
                    print(f"{elapsed / 60:5.1f} min  underflows so far: {u}")
                    next_report += 30
    except KeyboardInterrupt:
        pass
    except sd.PortAudioError as exc:
        print(f"Could not open the device: {exc}")
        print("Check 2 FAILS if this happens only while Rekordbox is running.")
        sys.exit(1)

    elapsed = time.monotonic() - start
    with lock:
        u, c = counters["underflows"], counters["callbacks"]
    print()
    print(f"Played {elapsed / 60:.1f} min, {c} audio callbacks, {u} underflows.")
    if u == 0:
        print("No underflows in this app. Check 2 PASSES if you also heard no clicks in the Rekordbox track.")
    else:
        print("This app had underflows (gaps in its own sound). Close other apps and try again;")
        print("if underflows only happen with Rekordbox playing, check 2 FAILS.")


# -----------------------------------------------------------------------------
# Devices
# -----------------------------------------------------------------------------

def run_devices(_args):
    try:
        import mido
        print("MIDI inputs:")
        for name in mido.get_input_names():
            print(f"  {name}")
    except Exception as exc:  # report and continue to audio
        print(f"MIDI listing failed: {exc}")
    print()
    try:
        import sounddevice as sd
        print("Audio outputs:")
        for i, dev in enumerate(sd.query_devices()):
            if dev["max_output_channels"] > 0:
                print(f"  [{i}] {dev['name']}  ({dev['max_output_channels']} out, "
                      f"{dev['default_samplerate']:.0f} Hz)")
    except Exception as exc:
        print(f"Audio listing failed: {exc}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="DDJ-400 hybrid checks for Sonic Pi Studio")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("devices", help="list MIDI inputs and audio outputs")

    p_midi = sub.add_parser("midi", help="check 1: read DDJ-400 controls alongside Rekordbox")
    p_midi.add_argument("--port", default="DDJ-400", help="part of the MIDI input name")
    p_midi.add_argument("--channel", type=int, default=2, help="MIDI channel of deck 2 (1-16)")
    p_midi.add_argument("--seconds", type=int, default=120)
    p_midi.add_argument("--log", help="write every message to this CSV file")
    p_midi.add_argument("--quiet", action="store_true", help="do not print each message")

    p_audio = sub.add_parser("audio", help="check 2: play to DDJ-400 master alongside Rekordbox")
    p_audio.add_argument("--device", default="DDJ-400", help="part of the audio device name")
    p_audio.add_argument("--minutes", type=float, default=10)
    p_audio.add_argument("--level", type=float, default=-24, help="beep level in dBFS")

    args = parser.parse_args(argv)
    {"devices": run_devices, "midi": run_midi, "audio": run_audio}[args.cmd](args)


if __name__ == "__main__":
    main()

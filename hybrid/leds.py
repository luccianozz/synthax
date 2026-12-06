"""Light the DDJ-400: pad i = strip i on, deck 2 CUE = hub cue.

Rekordbox also writes these LEDs, so the hub re-asserts them every few seconds.
"""
import mido

from hybrid.midi_map import CUE_CH, CUE_NOTE, PAD_CH, PAD_NOTES

PAD_ON_VEL = 127     # provisional: Pioneer pads take a colour as velocity (Task 0 LED spike)
CUE_ON_VEL = 127


class LedWriter:
    def __init__(self, send):
        self._send = send       # mido.Message -> None
        self.last = {}          # (channel, note) -> velocity

    def refresh(self, state, cue: bool, force: bool = False) -> None:
        wanted = {(PAD_CH, n): PAD_ON_VEL if (s := state.strip_at(n)) and s.on else 0 for n in PAD_NOTES}
        wanted[(CUE_CH, CUE_NOTE)] = CUE_ON_VEL if cue else 0
        for (ch, note), vel in wanted.items():
            if force or self.last.get((ch, note)) != vel:
                try:
                    self._send(mido.Message("note_on", channel=ch - 1, note=note, velocity=vel))
                except Exception:
                    return          # port gone; the next controller check reopens it
                self.last[(ch, note)] = vel

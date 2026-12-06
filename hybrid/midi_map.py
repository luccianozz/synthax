"""DDJ-400 MIDI messages to mixer actions. Channels here are 1-based, as in midi_log.csv."""
from collections import namedtuple

Action = namedtuple("Action", "kind target value")

DECK1_CH = 1
DECK2_CH = 2
PAD_CH = 10                 # deck 2 pads
PAD_NOTES = range(0, 8)     # Hot Cue mode
CUE_CH = 2                  # deck 2 headphone CUE (provisional, verified in the spike)
CUE_NOTE = 84

FADER_CC = 19
EQ_CC = {7: "high", 11: "mid", 15: "low"}
LSB_OFFSET = 32             # 14-bit: LSB arrives on MSB + 32 (19 -> 51, 7 -> 39, ...)


class MidiDecoder:
    def __init__(self):
        self._msb = {}      # (channel, msb cc) -> last MSB value

    def feed(self, msg):
        ch = msg.channel + 1
        if msg.type == "note_on":
            return self._note(ch, msg.note, msg.velocity)
        if msg.type != "control_change" or ch not in (DECK1_CH, DECK2_CH):
            return None
        if msg.control in (FADER_CC, *EQ_CC):
            self._msb[(ch, msg.control)] = msg.value
            return self._action(ch, msg.control, msg.value / 127)
        msb_cc = msg.control - LSB_OFFSET
        msb = self._msb.get((ch, msb_cc))
        if msb is None:
            return None
        return self._action(ch, msb_cc, (msb << 7 | msg.value) / 16383)

    def _action(self, ch, control, value):
        deck1 = ch == DECK1_CH
        if control == FADER_CC:
            return Action("deck1_volume" if deck1 else "master_volume", None, value)
        return Action("deck1_eq" if deck1 else "master_eq", EQ_CC[control], value)

    def _note(self, ch, note, velocity):
        if velocity == 0:
            return None
        if ch == PAD_CH and note in PAD_NOTES:
            return Action("pad", note, 1.0)
        if ch == CUE_CH and note == CUE_NOTE:
            return Action("cue", None, 1.0)
        return None

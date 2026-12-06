"""DDJ-400 MIDI messages to mixer actions. Channels here are 1-based, as in midi_log.csv."""
from collections import namedtuple

Action = namedtuple("Action", "kind target value")

DECK1_CH = 1
DECK2_CH = 2
PAD_CH = 10                 # deck 2 pads
PAD_NOTES = range(0, 8)     # Hot Cue mode
PAD_SHIFT_CH = 11           # SHIFT + pad: same notes on the next channel (captured 2026-12-06)
SCENE_CH = 10               # deck 2 pads in BEAT JUMP mode (captured 2026-12-06, spike/midi_m8.csv)
SCENE_NOTES = list(range(32, 40))
SCENE_SAVE_CH = 11          # SHIFT + BEAT JUMP pad saves the scene (same notes on the next channel, as HOT CUE)
CUE_CH = 2                  # deck 2 headphone CUE (verified in the v1 spike)
CUE_NOTE = 84
PHRASE_MARK_CH = 2          # M11: SHIFT + deck 2 CUE marks the song start (captured 2026-12-06, spike/midi_m11.csv)
PHRASE_MARK_NOTE = 104
# M6 controls (captured 2026-12-06, spike/midi_m6.csv)
TEMPO_CC = 0                # deck 2 tempo slider, 14-bit (LSB on 32)
TEMPO_INVERT = False        # True if MIDI 0 is the fast end (Pioneer: top = 0 = slow, bottom = 127 = fast)
SHIFT_CH = 2
SHIFT_NOTE = 63
XF_CH = 7
XF_CC = 31
FX_ON_CH = 5
FX_ON_NOTE = 99
FX_LEVEL_CH = 5
FX_LEVEL_CC = 2
FX_BEAT_DOWN_NOTE = 74
FX_BEAT_UP_NOTE = 75
FX_CH_SELECT_NOTES = {16: False, 17: True, 20: False}   # BEAT FX CH SELECT: 1 / 2 / MASTER (note -> is it 2?)

FADER_CC = 19
EQ_CC = {7: "high", 11: "mid", 15: "low"}
LSB_OFFSET = 32             # 14-bit: LSB arrives on MSB + 32 (19 -> 51, 7 -> 39, ...)


class MidiDecoder:
    def __init__(self):
        self.reset()

    def reset(self):
        """Forget held keys and MSBs (controller reconnected)."""
        self._msb = {}      # (channel, msb cc) -> last MSB value
        self.shift = False
        self.fx_ch2 = True  # CH SELECT on 2 (assumed when the switch is silent)

    def feed(self, msg):
        if not hasattr(msg, "channel"):      # sysex, clock, active sensing: nothing for us
            return None
        ch = msg.channel + 1
        if msg.type in ("note_on", "note_off"):
            return self._note(ch, msg.note, msg.velocity if msg.type == "note_on" else 0)
        if msg.type != "control_change":
            return None
        if (ch, msg.control) == (XF_CH, XF_CC):
            return Action("crossfader", None, msg.value / 127)
        if (ch, msg.control) == (FX_LEVEL_CH, FX_LEVEL_CC):
            return Action("fx_level", None, msg.value / 127) if self.fx_ch2 else None
        if ch not in (DECK1_CH, DECK2_CH):
            return None
        if msg.control in (FADER_CC, TEMPO_CC, *EQ_CC):
            self._msb[(ch, msg.control)] = msg.value
            return self._action(ch, msg.control, (msg.value << 7) / 16383)
        msb_cc = msg.control - LSB_OFFSET
        msb = self._msb.get((ch, msb_cc))
        if msb is None:
            return None
        return self._action(ch, msb_cc, (msb << 7 | msg.value) / 16383)

    def _action(self, ch, control, value):
        deck1 = ch == DECK1_CH
        if control == TEMPO_CC:
            return Action("tempo", None, 1 - value if TEMPO_INVERT else value) if not deck1 else None
        if control == FADER_CC:
            return Action("deck1_volume" if deck1 else "master_volume", None, value)
        return Action("deck1_eq" if deck1 else "master_eq", EQ_CC[control], value)

    def _note(self, ch, note, velocity):
        if (ch, note) == (SHIFT_CH, SHIFT_NOTE):
            self.shift = velocity > 0
            return None
        if ch in (SCENE_CH, SCENE_SAVE_CH) and note in SCENE_NOTES:
            if velocity == 0:
                return None
            return Action("scene_save" if ch == SCENE_SAVE_CH else "scene", SCENE_NOTES.index(note), 1.0)
        if velocity == 0:
            return None
        if ch == FX_ON_CH and note in FX_CH_SELECT_NOTES:
            self.fx_ch2 = FX_CH_SELECT_NOTES[note]
            return None
        if ch == PAD_CH and note in PAD_NOTES:
            return Action("pad_shift" if self.shift else "pad", note, 1.0)
        if ch == PAD_SHIFT_CH and note in PAD_NOTES:
            return Action("pad_shift", note, 1.0)
        if ch == FX_ON_CH and note in (FX_ON_NOTE, FX_BEAT_DOWN_NOTE, FX_BEAT_UP_NOTE):
            if not self.fx_ch2:
                return None
            if note == FX_ON_NOTE:
                return Action("fx_on", None, 1.0)
            return Action("fx_beat", -1 if note == FX_BEAT_DOWN_NOTE else 1, 1.0)
        if (ch, note) == (PHRASE_MARK_CH, PHRASE_MARK_NOTE):
            return Action("phrase_mark", None, 1.0)
        if ch == CUE_CH and note == CUE_NOTE:
            return Action("cue", None, 1.0)
        return None

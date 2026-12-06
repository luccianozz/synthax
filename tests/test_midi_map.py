import mido

from hybrid.midi_map import CUE_CH, CUE_NOTE, Action, MidiDecoder


def cc(ch, cc, v):
    return mido.Message("control_change", channel=ch - 1, control=cc, value=v)


def note_on(ch, n, v):
    return mido.Message("note_on", channel=ch - 1, note=n, velocity=v)


def test_14bit_fader():
    d = MidiDecoder()
    d.feed(cc(ch=2, cc=19, v=64))
    a = d.feed(cc(ch=2, cc=51, v=0))
    assert a == Action("master_volume", None, (64 << 7) / 16383)


def test_msb_alone_emits_value():          # Review Focus 5
    d = MidiDecoder()
    a1 = d.feed(cc(ch=2, cc=7, v=100))
    a2 = d.feed(cc(ch=2, cc=7, v=123))      # fast turn, no LSB between
    assert a1.kind == "master_eq" and a1.target == "high"
    assert abs(a2.value - 123 / 127) < 0.01


def test_lsb_without_msb_ignored():
    assert MidiDecoder().feed(cc(ch=2, cc=39, v=5)) is None


def test_eq_bands_and_deck1():
    d = MidiDecoder()
    assert d.feed(cc(ch=2, cc=11, v=0)).target == "mid"
    assert d.feed(cc(ch=2, cc=15, v=0)).target == "low"
    assert d.feed(cc(ch=1, cc=19, v=0)).kind == "deck1_volume"


def test_pads_and_cue_press_only():
    d = MidiDecoder()
    assert d.feed(note_on(ch=10, n=3, v=127)) == Action("pad", 3, 1.0)
    assert d.feed(note_on(ch=10, n=3, v=0)) is None       # release
    assert d.feed(note_on(ch=CUE_CH, n=CUE_NOTE, v=127)).kind == "cue"


def test_unknown_ignored():
    assert MidiDecoder().feed(cc(ch=7, cc=23, v=10)) is None


# ---- M6 Task 1 ----
from hybrid.midi_map import (DECK2_CH, FX_BEAT_UP_NOTE, FX_LEVEL_CC, FX_LEVEL_CH, FX_ON_CH, FX_ON_NOTE,
                             SHIFT_CH, SHIFT_NOTE, TEMPO_CC, TEMPO_INVERT, XF_CC, XF_CH)


def test_tempo_slider_14bit_and_direction():
    d = MidiDecoder()
    d.feed(cc(ch=DECK2_CH, cc=TEMPO_CC, v=0))
    a = d.feed(cc(ch=DECK2_CH, cc=TEMPO_CC + 32, v=0))
    assert a.kind == "tempo" and a.value == (1.0 if TEMPO_INVERT else 0.0)


def test_msb_only_value_never_steps_back():
    d = MidiDecoder()
    a1 = d.feed(cc(ch=2, cc=19, v=127))
    a2 = d.feed(cc(ch=2, cc=51, v=0))
    assert a1.value == a2.value == (127 << 7) / 16383


def test_shift_turns_pad_into_pad_shift_and_releases():       # Review Focus 2
    d = MidiDecoder()
    assert d.feed(note_on(ch=SHIFT_CH, n=SHIFT_NOTE, v=127)) is None and d.shift
    assert d.feed(note_on(ch=10, n=2, v=127)) == Action("pad_shift", 2, 1.0)
    d.feed(note_on(ch=SHIFT_CH, n=SHIFT_NOTE, v=0))
    assert not d.shift and d.feed(note_on(ch=10, n=2, v=127)) == Action("pad", 2, 1.0)


def test_shift_cannot_stick_across_decoder_reset():
    d = MidiDecoder()
    d.feed(note_on(ch=SHIFT_CH, n=SHIFT_NOTE, v=127))
    d.reset()                                                   # hub calls this on controller reconnect
    assert d.feed(note_on(ch=10, n=0, v=127)).kind == "pad"


def test_crossfader_and_fx():
    d = MidiDecoder()
    assert d.feed(cc(ch=XF_CH, cc=XF_CC, v=127)).kind == "crossfader"
    assert d.feed(note_on(ch=FX_ON_CH, n=FX_ON_NOTE, v=127)) == Action("fx_on", None, 1.0)
    assert d.feed(note_on(ch=FX_ON_CH, n=FX_ON_NOTE, v=0)) is None
    assert d.feed(cc(ch=FX_LEVEL_CH, cc=FX_LEVEL_CC, v=64)).kind == "fx_level"
    assert d.feed(note_on(ch=FX_ON_CH, n=FX_BEAT_UP_NOTE, v=127)) == Action("fx_beat", +1, 1.0)


def test_fx_ignored_while_ch_select_not_on_2():
    d = MidiDecoder()
    d.fx_ch2 = False
    assert d.feed(note_on(ch=FX_ON_CH, n=FX_ON_NOTE, v=127)) is None


def test_ch_select_switch_gates_fx():
    from hybrid.midi_map import FX_CH_SELECT_NOTES
    d = MidiDecoder()
    d.feed(note_on(ch=FX_ON_CH, n=16, v=127))                # switch to 1
    assert not d.fx_ch2 and d.feed(note_on(ch=FX_ON_CH, n=FX_ON_NOTE, v=127)) is None
    d.feed(note_on(ch=FX_ON_CH, n=17, v=127))                # back to 2
    assert d.fx_ch2 and d.feed(note_on(ch=FX_ON_CH, n=FX_ON_NOTE, v=127)).kind == "fx_on"
    assert FX_CH_SELECT_NOTES == {16: False, 17: True, 20: False}


def test_shift_pad_arrives_on_its_own_channel():          # captured: DDJ-400 sends SHIFT+pad on ch 11
    from hybrid.midi_map import PAD_SHIFT_CH
    d = MidiDecoder()
    assert d.feed(note_on(ch=PAD_SHIFT_CH, n=1, v=127)) == Action("pad_shift", 1, 1.0)
    assert d.feed(note_on(ch=PAD_SHIFT_CH, n=1, v=0)) is None


# ---- M8 Task 2: scene pads (BEAT JUMP mode): tap = recall, SHIFT+pad = save ----
from hybrid.midi_map import SCENE_CH, SCENE_NOTES, SCENE_SAVE_CH


def test_scene_pad_press_recalls_at_once():
    d = MidiDecoder()
    assert d.feed(note_on(ch=SCENE_CH, n=SCENE_NOTES[2], v=127)) == Action("scene", 2, 1.0)
    assert d.feed(note_on(ch=SCENE_CH, n=SCENE_NOTES[2], v=0)) is None


def test_shift_scene_pad_saves():
    d = MidiDecoder()
    assert d.feed(note_on(ch=SCENE_SAVE_CH, n=SCENE_NOTES[0], v=127)) == Action("scene_save", 0, 1.0)
    assert d.feed(note_on(ch=SCENE_SAVE_CH, n=SCENE_NOTES[0], v=0)) is None


def test_long_press_never_saves():                      # the user's normal taps last over a second
    d = MidiDecoder()
    d.feed(note_on(ch=SCENE_CH, n=SCENE_NOTES[1], v=127))
    assert d.feed(note_on(ch=SCENE_CH, n=SCENE_NOTES[1], v=0)) is None


def test_system_messages_without_channel_are_ignored():
    d = MidiDecoder()
    assert d.feed(mido.Message("sysex", data=[0x7e, 0x7f])) is None
    assert d.feed(mido.Message("clock")) is None


def test_phrase_mark_button():
    from hybrid.midi_map import PHRASE_MARK_CH, PHRASE_MARK_NOTE
    d = MidiDecoder()
    assert d.feed(note_on(PHRASE_MARK_CH, PHRASE_MARK_NOTE, 127)) == Action("phrase_mark", None, 1.0)
    assert d.feed(note_on(PHRASE_MARK_CH, PHRASE_MARK_NOTE, 0)) is None

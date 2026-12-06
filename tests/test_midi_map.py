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

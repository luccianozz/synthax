from hybrid.leds import CUE_ON_VEL, PAD_ON_VEL, LedWriter
from hybrid.midi_map import CUE_CH, CUE_NOTE, PAD_CH
from hybrid.state import MixerState


def test_refresh_sends_pads_and_cue_once_then_only_changes():
    out = []
    w = LedWriter(out.append)
    m = MixerState()
    m.register(["kick", "sub"])
    m.strips["sub"].on = False
    w.refresh(m, cue=True)
    notes = {(x.channel + 1, x.note): x.velocity for x in out}
    assert notes[(PAD_CH, 0)] == PAD_ON_VEL and notes[(PAD_CH, 1)] == 0 and notes[(PAD_CH, 7)] == 0
    assert notes[(CUE_CH, CUE_NOTE)] == CUE_ON_VEL
    out.clear()
    w.refresh(m, cue=True)
    assert out == []
    m.strips["sub"].on = True
    w.refresh(m, cue=True)
    assert len(out) == 1


def test_force_reasserts_everything():                         # Review Focus 4
    out = []
    w = LedWriter(out.append)
    w.refresh(MixerState(), cue=False)
    out.clear()
    w.refresh(MixerState(), cue=False, force=True)
    assert len(out) == 9


def test_send_errors_do_not_raise():
    def boom(_msg):
        raise OSError("port gone")
    LedWriter(boom).refresh(MixerState(), cue=False)

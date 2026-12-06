import time
import math

from hybrid.midi_map import Action
from hybrid.mixfile import load_mix, mix_path
from hybrid.osc_proto import KEEP


def test_deck2_fader_sends_master(hub, sent):
    hub.handle_action(Action("master_volume", None, 0.7))
    assert sent[-1] == ("/mix/master", [0.7, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP])


def test_master_eq_uses_knob_curve(hub, sent):
    hub.handle_action(Action("master_eq", "low", 0.0))
    assert sent[-1][1][1] == -60
    assert sent[-1][1][2] == KEEP and sent[-1][1][4] == KEEP   # mid, cue untouched


def test_cue_before_fader_keeps_sonic_pi_volume(hub, sent):
    hub.handle_action(Action("cue", None, 1.0))
    K = KEEP
    assert sent[-1] == ("/mix/master", [K, K, K, K, 1, K, K])   # only CUE is known


def test_pad_toggles_strip_by_order(hub, sent):
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.handle_osc("/hub/register", ["sub", 1])
    hub.handle_action(Action("pad", 1, 1.0))
    assert hub.state.strips["sub"].on is False
    assert sent[-1] == ("/mix/strip", ["sub", 0, 0.8, 100, 0, 1000, 0, 8000, 0])


def test_register_resends_full_strip_state(hub, sent):   # Review Focus 3
    hub.state.register(["kick"])
    hub.state.strips["kick"].volume = 0.3
    hub.handle_osc("/hub/register", ["kick", 0])
    assert ("/mix/strip", ["kick", 1, 0.3, 100, 0, 1000, 0, 8000, 0]) in sent
    assert any(a == "/mix/fx" for a, _ in sent)
    assert not any(a == "/mix/master" for a, _ in sent)    # master not known yet: don't silence


def test_master_resent_on_register_once_known(hub, sent):
    hub.handle_action(Action("master_volume", None, 0.6))
    sent.clear()
    hub.handle_osc("/hub/register", ["kick", 0])
    assert ("/mix/master", [0.6, KEEP, KEEP, KEEP, KEEP, KEEP, KEEP]) in sent


def test_screen_edit_blocks_hardware_until_pickup(hub):
    hub.screen_edit(lambda s: setattr(s.master, "volume", 0.9), soft_keys=["master_volume"])
    hub.handle_action(Action("master_volume", None, 0.2))
    assert hub.state.master.volume == 0.9
    hub.handle_action(Action("master_volume", None, 0.9))
    hub.handle_action(Action("master_volume", None, 0.5))
    assert hub.state.master.volume == 0.5


def test_song_switch_loads_mix_file_and_saves(hub, tmp_path):
    hub.handle_osc("/hub/song", ["deep_minimal"])
    assert hub.song == "deep_minimal"
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.screen_edit(lambda s: setattr(s.strips["kick"], "volume", 0.4))
    hub.saver.flush()
    assert load_mix(mix_path("deep_minimal", tmp_path)).strips["kick"].volume == 0.4


def test_new_run_resets_order_keeps_settings(hub):          # Review Focus 4
    hub.handle_osc("/hub/song", ["s"])
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.handle_osc("/hub/register", ["hat", 1])
    hub.state.strips["hat"].volume = 0.2
    hub.handle_osc("/hub/song", ["s"])                       # Run pressed again
    hub.handle_osc("/hub/register", ["hat", 0])
    assert hub.state.order == ["hat"]
    assert hub.state.strips["hat"].volume == 0.2


def test_hits_feed_meters_and_clip(hub):
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.state.master.volume = 1.0
    for _ in range(3):
        hub.handle_osc("/hub/hit", ["kick", 1.5])
    hub.tick()
    assert hub.last_clip is True


def test_missing_controller_does_not_raise(monkeypatch, hub):   # Review Focus 1
    monkeypatch.setattr("mido.get_input_names", lambda: [])
    hub.start()
    hub.tick()
    assert hub.controller_connected is False


def test_controller_unplugged_mid_set(monkeypatch, hub):
    names = ["DDJ-400"]
    monkeypatch.setattr("mido.get_input_names", lambda: names)
    monkeypatch.setattr("mido.open_input", lambda name, callback: type("P", (), {"close": lambda self: None})())
    monkeypatch.setattr("mido.open_output", lambda name: type("O", (), {"close": lambda self: None, "send": lambda self, m: None})())
    hub.start()
    assert hub.controller_connected is True
    names.clear()
    hub.check_controller()
    assert hub.controller_connected is False


def test_screen_master_edit_without_takeover_sends_master(hub, sent):
    hub.screen_edit(lambda s: setattr(s.master, "cue_level", 0.5), master_fields=["cue_level"])
    K = KEEP
    assert sent[-1] == ("/mix/master", [K, K, K, K, K, 0.5, K])


def test_hit_timing_offset_applied(qapp, sent, tmp_path):
    from hybrid.hub import HIT_OFFSET_BEATS, Hub
    from hybrid.link_clock import LinkSnapshot
    from hybrid.state import MixerState

    class FakeLink:
        def read(self):
            return LinkSnapshot(126, 8 - HIT_OFFSET_BEATS, 2)    # hit arrives early
    h = Hub(MixerState(), send=lambda a, b: None, mixes_root=tmp_path, link=FakeLink(), osc_port=0)
    got = []
    h.strip_hit.connect(lambda n, b: got.append(b))
    h.handle_osc("/hub/register", ["kick", 0])
    h.handle_osc("/hub/hit", ["kick", 1.0])
    assert abs(got[-1] - 1.0) < 1e-9                             # beat 1 of the bar


def test_tick_flushes_sender(qapp, tmp_path):
    from hybrid.hub import Hub
    from hybrid.state import MixerState
    flushed = []
    h = Hub(MixerState(), send=lambda a, b: None, mixes_root=tmp_path, flush=lambda: flushed.append(1), osc_port=0)
    h.tick()
    assert flushed == [1]


def test_osc_handler_returns_nothing(hub):
    # python-osc 1.10 sends a handler's return value back as a reply; a bool breaks it
    assert hub._on_osc("/hub/song", "x") is None


def test_restarted_hub_does_not_reset_other_master_fields(hub, sent):   # review #5
    hub.handle_action(Action("master_eq", "mid", 0.5))
    args = sent[-1][1]
    assert args[2] == 0                                  # mid known now
    assert args[1] == KEEP and args[3] == KEEP           # low/high: Sonic Pi keeps its own
    assert args[4] == KEEP                               # CUE untouched


def test_screen_edit_sends_only_changed_strip(hub, sent):               # review #6
    for i, n in enumerate(["kick", "sub", "hat"]):
        hub.handle_osc("/hub/register", [n, i])
    sent.clear()
    hub.screen_edit(lambda s: setattr(s.strips["hat"], "volume", 0.3))
    assert [m for m in sent if m[0] in ("/mix/strip", "/mix/fx")] == [("/mix/strip", ["hat", 1, 0.3, 100, 0, 1000, 0, 8000, 0])]


def test_osc_handled_in_arrival_order(hub):                              # review #4
    from pythonosc.osc_server import BlockingOSCUDPServer
    hub.start()
    assert type(hub._server) is BlockingOSCUDPServer


def test_pad_is_quantized_and_pad_shift_to_bar(hub_with_link, sent):
    hub, link = hub_with_link
    link.beat = 69.3
    hub.start()
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.handle_action(Action("pad", 0, 1.0))
    assert hub.scheduler.pending == {"kick": 70.0}
    assert hub.state.strips["kick"].on is True          # not yet
    hub.handle_action(Action("pad_shift", 0, 1.0))
    assert hub.scheduler.pending == {"kick": 72.0}


def test_pending_changed_signal_and_fire(hub_with_link, sent):
    hub, link = hub_with_link
    link.beat = 69.3
    timers = []
    hub.start()
    hub.scheduler.timer_factory = lambda ms, fn: timers.append(fn)
    seen = []
    hub.pending_changed.connect(seen.append)
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.handle_action(Action("pad", 0, 1.0))
    assert seen[-1] == {"kick": 70.0}
    timers[-1]()
    assert hub.state.strips["kick"].on is False and seen[-1] == {}
    assert sent[-1] == ("/mix/strip", ["kick", 0, 0.8, 100, 0, 1000, 0, 8000, 0])


def test_hub_emits_and_clears_error(hub, tmp_path):
    from hybrid.sonic_pi_log import SonicPiLog
    p = tmp_path / "spider.log"
    p.write_text("")
    hub.spider_log = SonicPiLog(p)
    seen = []
    hub.sonic_pi_error.connect(seen.append)
    p.write_text("[0] [ruby-error] Exception job=1 line=1: Runtime Error boom\n")
    hub._last_log_poll = -10
    hub.tick()
    assert seen[-1] == "boom"
    hub.handle_osc("/hub/song", ["s"])
    assert seen[-1] == ""


def test_start_sends_hello(hub, sent):
    hub.start()
    assert ("/mix/hello", []) in sent


def test_master_is_updates_display_but_not_known(hub, sent):
    hub.handle_osc("/hub/master_is", [0.7, -60, 0, 0, 1, 0.8, 1.0])
    assert hub.state.master.volume == 0.7 and hub.state.master.cue is True
    assert hub.known == set()


# ---- M6 Task 4: tempo slider + crossfader ----

def test_tempo_slider_maps_pm_8_percent(hub_with_link):
    hub, link = hub_with_link
    link.bpm = 126
    hub.start()
    hub.handle_action(Action("tempo", None, 0.5))
    assert link.set_calls[-1] == 126
    hub.handle_action(Action("tempo", None, 1.0))
    assert abs(link.set_calls[-1] - 126 * 1.08) < 1e-6
    hub.handle_action(Action("tempo", None, 0.0))
    assert abs(link.set_calls[-1] - 126 * 0.92) < 1e-6


def test_tempo_slider_soft_takeover_at_start(hub_with_link):   # Review Focus 3
    hub, link = hub_with_link
    link.bpm = 126
    hub.start()
    hub.handle_action(Action("tempo", None, 0.9))              # slider was left high
    assert link.set_calls == []                                # no jump
    hub.handle_action(Action("tempo", None, 0.51))
    assert link.set_calls


def test_centre_tempo_button(hub_with_link):
    hub, link = hub_with_link
    link.bpm = 130
    hub.centre_tempo()
    assert hub.tempo_centre == 130


def test_crossfader_constant_power(hub, sent):
    hub.handle_action(Action("crossfader", None, 0.5))
    assert abs(sent[-1][1][6] - math.sin(math.pi / 4)) < 1e-6 and sent[-1][1][0] == KEEP
    hub.handle_action(Action("crossfader", None, 0.0))
    assert sent[-1][1][6] == 0


# ---- M6 Task 6: master FX ----

def test_fx_beat_steps_and_clamps(hub, sent):
    for _ in range(6):
        hub.handle_action(Action("fx_beat", +1, 1.0))
    assert hub.state.master.fx_beats == 4 and sent[-1][0] == "/mix/fx_master"
    for _ in range(9):
        hub.handle_action(Action("fx_beat", -1, 1.0))
    assert hub.state.master.fx_beats == 0.25


def test_fx_on_toggle_and_level(hub, sent):
    hub.handle_action(Action("fx_on", None, 1.0))
    assert sent[-1][1][1] == 1
    hub.handle_action(Action("fx_level", None, 0.25))
    assert sent[-1][1][2] == 0.25


def test_fx_not_sent_on_register_until_known(hub, sent):        # review I1
    hub.handle_osc("/hub/register", ["kick", 0])
    assert not any(a == "/mix/fx_master" for a, _ in sent)   # a restarted hub must not reset a playing FX
    hub.screen_edit(lambda s: setattr(s.master, "fx_type", "lpf"), fx=True)
    assert sent[-1] == ("/mix/fx_master", ["lpf", 0, 0.5, 1.0])
    sent.clear()
    hub.handle_osc("/hub/register", ["sub", 1])
    assert ("/mix/fx_master", ["lpf", 0, 0.5, 1.0]) in sent


def test_master_is_adopts_fx_for_display(hub):
    hub.handle_osc("/hub/master_is", [0.7, 0, 0, 0, 0, 0.8, 1.0, "reverb", 1, 0.3, 2.0])
    m = hub.state.master
    assert (m.fx_type, m.fx_on, m.fx_mix, m.fx_beats) == ("reverb", True, 0.3, 2.0)
    assert not hub.fx_known


# ---- M6 Task 2: LEDs ----

def test_hub_reasserts_leds_every_2s(hub):
    from hybrid.leds import LedWriter
    sent_leds = []
    hub.leds = LedWriter(sent_leds.append)
    hub._last_led = -10
    hub.tick()
    assert len(sent_leds) == 9


def test_hub_updates_leds_on_change(hub):
    from hybrid.leds import LedWriter
    sent_leds = []
    hub.leds = LedWriter(sent_leds.append)
    hub.handle_osc("/hub/register", ["kick", 0])
    assert any(m.note == 0 and m.velocity > 0 for m in sent_leds)


def test_tempo_centres_once_link_has_peers(hub_with_link):
    hub, link = hub_with_link
    link.peers, link.bpm = 0, 120           # Link not joined yet at start
    hub.start()
    assert hub.tempo_centre == 120
    link.peers, link.bpm = 1, 126
    hub.tick()
    assert hub.tempo_centre == 126
    link.bpm = 130
    hub.tick()
    assert hub.tempo_centre == 126          # only the first join centres


def test_centre_tempo_rearms_slider(hub_with_link):             # review C1
    hub, link = hub_with_link
    link.bpm = 126
    hub.start()
    hub.handle_action(Action("tempo", None, 0.5))
    hub.handle_action(Action("tempo", None, 0.75))
    assert abs(link.set_calls[-1] - 131.04) < 0.01
    hub.centre_tempo()
    n = len(link.set_calls)
    hub.handle_action(Action("tempo", None, 0.76))                # one tick after re-centring
    assert len(link.set_calls) == n                               # no jump: slider must pass centre again
    hub.handle_action(Action("tempo", None, 0.5))
    assert abs(link.set_calls[-1] - 131.04) < 0.01               # centre is now the tempo it was re-centred at


def test_outside_tempo_change_rearms_slider(hub_with_link):
    hub, link = hub_with_link
    link.bpm = 126
    hub.start()
    hub.handle_action(Action("tempo", None, 0.5))
    hub.handle_action(Action("tempo", None, 0.75))
    link.bpm = 124                                                # another peer changed the tempo
    n = len(link.set_calls)
    hub.handle_action(Action("tempo", None, 0.76))
    assert len(link.set_calls) == n and hub.tempo_centre == 124


# ---- M8 Task 3: scenes ----

def test_scene_recall_is_quantized_to_bar_and_applies(hub_with_link, sent):
    hub, link = hub_with_link
    link.beat = 69.3
    hub.start()
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.state.strips["kick"].on = False
    hub.save_scene(0, "quiet")
    hub.state.strips["kick"].on = True
    timers = []
    hub.scheduler.timer_factory = lambda ms, fn: timers.append(fn)
    sent.clear()
    hub.handle_action(Action("scene", 0, 1.0))
    assert hub.scheduler.pending == {"scene": 72.0}
    timers[-1]()
    assert hub.state.strips["kick"].on is False
    assert ("/mix/strip", ["kick", 0, 0.8, 100, 0, 1000, 0, 8000, 0]) in sent
    assert any(a == "/mix/fx_master" for a, _ in sent) and hub.fx_known


def test_scene_wins_over_pending_pad(hub_with_link):      # Review Focus 3
    hub, link = hub_with_link
    link.beat = 69.3
    hub.start()
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.save_scene(1, "loud")                               # kick on
    timers = []
    hub.scheduler.timer_factory = lambda ms, fn: timers.append(fn)
    hub.handle_action(Action("pad", 0, 1.0))                # pending: kick -> off at beat 70
    hub.handle_action(Action("scene", 1, 1.0))              # scene at bar 72: kick on
    for fn in timers:
        fn()
    assert hub.state.strips["kick"].on is True


def test_scene_save_from_pad_hold_and_rename(hub):
    seen = []
    hub.scenes_changed.connect(lambda: seen.append(1))
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.handle_action(Action("scene_save", 4, 1.0))
    assert hub.state.scenes[4]["name"] == "scene 5" and seen
    hub.rename_scene(4, "drop")
    hub.handle_action(Action("scene_save", 4, 1.0))         # re-save keeps the name
    assert hub.state.scenes[4]["name"] == "drop"


def test_scene_recall_of_empty_slot_does_nothing(hub_with_link):
    hub, link = hub_with_link
    hub.start()
    hub.handle_action(Action("scene", 7, 1.0))
    assert hub.scheduler.pending == {}


def test_scene_quantize_phrase(hub_with_link):
    hub, link = hub_with_link
    link.beat = 69.3                                        # bar 17
    hub.start()
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.save_scene(0)
    hub.phrase.mark_start(16)                               # phrases start at bar 16: next is bar 32
    hub.scene_quantize = "phrase"
    hub.scheduler.timer_factory = lambda ms, fn: None
    hub.handle_action(Action("scene", 0, 1.0))
    assert hub.scheduler.pending == {"scene": 128.0}


def test_song_switch_loads_scenes_and_keeps_them_on_save(hub, tmp_path):
    from hybrid.mixfile import load_mix, mix_path, save_mix
    from hybrid.scenes import snapshot
    from hybrid.state import MixerState
    m = MixerState()
    m.register(["kick"])
    m.scenes[2] = snapshot(m, "drop")
    save_mix(mix_path("s", tmp_path), m)
    hub.handle_osc("/hub/song", ["s"])
    assert hub.state.scenes[2]["name"] == "drop"
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.screen_edit(lambda s: setattr(s.strips["kick"], "volume", 0.4))
    hub.saver.flush()
    assert load_mix(mix_path("s", tmp_path)).scenes[2]["name"] == "drop"


def test_scene_cancels_pad_pending_on_the_same_beat(hub_with_link):   # review #1
    hub, link = hub_with_link
    link.beat = 71.5                                        # next beat == next bar == 72
    hub.start()
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.save_scene(1, "loud")                               # kick on
    timers = []
    hub.scheduler.timer_factory = lambda ms, fn: timers.append(fn)
    hub.handle_action(Action("pad", 0, 1.0))                # kick -> off at 72
    hub.handle_action(Action("scene", 1, 1.0))              # kick on at 72
    timers[1]()                                             # scene fires first
    timers[0]()                                             # pad timer fires after: must be cancelled
    assert hub.state.strips["kick"].on is True and hub.scheduler.pending == {}


# ---- M9 Task 2: loopback audio ----

def _frame(rms=(0.3, 0.4), peak=0.5, clip=False, sonic=None, mix_clip=False):
    from hybrid.audio_monitor import AudioFrame, SideFrame
    side = SideFrame(spectrum=[0.0] * 32, **sonic) if sonic else None
    return AudioFrame(rms=rms, peak=peak, clip=clip, spectrum=[0.0] * 32, envelope=[0.1], bands=[(0.3, 0.4, 0.3)], rate=48000, dropped=0, silent=False,
                      sonic=side, mix_clip=mix_clip)


def test_real_levels_when_audio_alive(hub):
    class Fake:
        alive = True
        opens = 0
        def open(self):
            self.opens += 1; return True
        def read(self):
            return _frame()
        def close(self):
            pass
    hub.audio = Fake()
    got, frames = [], []
    hub.levels.connect(got.append)
    hub.audio_frame.connect(frames.append)
    hub.tick()
    assert got[-1]["deck1"] == 0.4 and hub.loopback
    assert frames[-1].rms == (0.3, 0.4)


def test_clip_comes_from_the_loopback_when_alive(hub):
    class Fake:
        alive = True
        def open(self):
            return True
        def read(self):
            return _frame(peak=0.995, clip=True)
        def close(self):
            pass
    hub.audio = Fake()
    got = []
    hub.levels.connect(got.append)
    hub.tick()
    assert got[-1]["deck1_clip"] is True                       # deck 1's real clip
    assert hub.last_clip is False                              # the master's clip stays Sonic Pi's estimate


def test_audio_dies_falls_back_and_retries(hub):            # Review Focus 2
    class Fake:
        alive = False
        opens = 0
        def open(self):
            self.opens += 1; return False
        def read(self):
            return None
        def close(self):
            pass
    hub.audio = Fake()
    hub._last_audio_try = -10
    frames = []
    hub.audio_frame.connect(frames.append)
    hub.tick()
    hub.tick()
    assert hub.audio.opens == 1 and not hub.loopback and frames[-1] is None


def test_ramp_tempo_steps_gradually_and_recentres(hub_with_link):
    hub, link = hub_with_link
    link.bpm = 137.0
    hub.start()
    ticks = []
    hub._ramp_timer_factory = lambda ms, fn: ticks.append(fn)
    hub.ramp_tempo(125.0, seconds=1.0)
    assert ticks and link.set_calls                            # first step applied at once
    assert 125 < link.set_calls[-1] < 137                      # not a jump
    for _ in range(60):
        if ticks:
            ticks.pop(0)()
    assert abs(link.set_calls[-1] - 125.0) < 1e-6
    assert hub.tempo_centre == 125.0 and hub.takeover["tempo"].target == 0.5


def test_ramp_tempo_without_link_is_noop(hub):
    hub.ramp_tempo(125.0)                                     # no link: nothing to do, no raise


def test_slider_is_ignored_during_a_ramp_and_rearmed_after(hub_with_link):   # review #1
    hub, link = hub_with_link
    link.bpm = 137.0
    hub.start()
    hub.handle_action(Action("tempo", None, 0.5))              # slider in control
    ticks = []
    hub._ramp_timer_factory = lambda ms, fn: ticks.append(fn)
    hub.ramp_tempo(125.0, seconds=1.0)
    before = list(link.set_calls)
    hub.handle_action(Action("tempo", None, 0.9))              # touched mid-ramp
    assert link.set_calls == before                            # no jump
    while ticks:
        ticks.pop(0)()
    assert abs(link.set_calls[-1] - 125.0) < 1e-6
    n = len(link.set_calls)
    hub.handle_action(Action("tempo", None, 0.9))              # after the ramp: must pass centre first
    assert len(link.set_calls) == n


def test_deck1_clip_is_held_and_master_estimate_stays(hub):          # review #2, #3
    class Fake:
        alive = True
        frames = []
        def open(self):
            return True
        def read(self):
            return self.frames.pop(0) if self.frames else _frame()
        def close(self):
            pass
    hub.audio = Fake()
    hub.audio.frames = [_frame(peak=0.995, clip=True), _frame(peak=0.1, clip=False)]
    got = []
    hub.levels.connect(got.append)
    hub.tick()
    assert got[-1]["deck1_clip"] is True
    hub.tick()
    assert got[-1]["deck1_clip"] is True                       # held ~1 s after the last clipping frame
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.state.master.volume = 1.0
    for _ in range(3):
        hub.handle_osc("/hub/hit", ["kick", 1.5])
    hub.tick()
    assert hub.last_clip is True                               # Sonic Pi's estimate still shows with the loopback alive


# ---- M10: inspector ----

def test_hub_inspector_osc_and_edit(hub, sent):
    hub.handle_osc("/hub/call", ["kick", "synth", "sine", '{"note": 37}'])
    hub.handle_osc("/hub/ctl", ["kick", "synth", "sine", '{"note": 25}'])
    hub.handle_osc("/hub/fxcode", ["kick", "hpf", '{"cutoff": 105}'])
    hub.handle_osc("/hub/tick", ["kick", "bar", 12])
    hub.handle_osc("/hub/set", ["kill_x", "1"])
    seen = []
    hub.inspector_changed.connect(lambda: seen.append(1))
    hub.tick()
    hub.tick()
    assert seen == [1]                                        # once per tick while dirty
    k = hub.inspector.strips["kick"]
    assert k.calls[("synth", "sine")] == {"note": 25} and k.fx["hpf"] == {"cutoff": 105} and k.ticks["bar"] == 12
    assert hub.inspector.sets["kill_x"] == 1
    hub.set_value("kill_x", "0")
    assert sent[-1] == ("/mix/set", ["kill_x", "0"]) and hub.inspector.sets["kill_x"] == 0
    hub.handle_osc("/hub/song", ["s"])
    assert hub.inspector.strips == {} and hub.inspector.sets["kill_x"] == 0


def test_hub_inspector_bad_json_ignored(hub):
    hub.handle_osc("/hub/call", ["kick", "synth", "sine", "{nope"])
    assert "kick" not in hub.inspector.strips


def test_short_inspector_messages_are_ignored(hub):   # review M-6
    hub.handle_osc("/hub/call", ["a"])
    hub.handle_osc("/hub/tick", ["a"])
    hub.handle_osc("/hub/fxcode", ["a", "{}"])
    assert hub.inspector.strips == {}


# ---- M11 blocks: song start mark, blocks from register ----

def test_register_blocks(hub):
    hub.handle_osc("/hub/song", ["b"])
    hub.handle_osc("/hub/register", ["hat", 0, "[[17, 64], [80, null]]"])
    hub.handle_osc("/hub/register", ["kick", 1])            # old 2-field form
    assert hub.blocks == {"hat": [(17, 64), (80, None)], "kick": []}
    hub.handle_osc("/hub/register", ["hat", 0, "{nope"])
    assert hub.blocks["hat"] == []
    hub.handle_osc("/hub/song", ["b"])
    assert hub.blocks == {}


def test_first_song_adopts_sonic_pi_start(hub_with_link, sent):   # review C1: never mark on a /hub/song
    hub, link = hub_with_link
    link.beat = 48.0
    hub.handle_osc("/hub/song", ["b"])
    assert hub.phrase.start_bar is None and not any(m[0] == "/mix/start" for m in sent)
    hub.handle_osc("/hub/bar_is", [1.0])                      # Sonic Pi: this Run's bar is bar 1
    assert hub.phrase.start_bar == 12


def test_hello_sequence_does_not_reset_sonic_pi(hub_with_link, sent):   # review C1: restarted hub mid-song
    hub, link = hub_with_link
    link.beat = 160.0                                         # bar 40
    hub.handle_osc("/hub/song", ["b"])
    hub.handle_osc("/hub/register", ["hat", 0, "[[17, null]]"])
    hub.handle_osc("/hub/bar_is", [33.0])                     # Sonic Pi is at song bar 33
    assert not any(m[0] == "/mix/start" for m in sent)
    assert hub.phrase.start_bar == 8 and hub.phrase.song_bar(40) == 33


def test_bar_is_ignored_once_marked(hub_with_link):
    hub, link = hub_with_link
    link.beat = 48.0
    hub.phrase.mark_nearest(40.0)
    hub.handle_osc("/hub/bar_is", [1.0])                      # Sonic Pi's stale answer must not undo our mark
    assert hub.phrase.start_bar == 10


def test_start_and_bar_is_carry_fractions(hub_with_link, sent):   # review I3: whole bars race on latency
    hub, link = hub_with_link
    link.beat = 49.0                                          # bar 12 + 1 beat
    hub.phrase.mark_nearest(40.0)                             # bar 10 = song bar 1
    hub.handle_osc("/hub/song", ["b"])
    assert sent[-1] == ("/mix/start", [3.25])
    hub.phrase.start_bar, hub.phrase.marked = None, False      # back to unmarked
    hub.handle_osc("/hub/bar_is", [4.25])
    assert hub.phrase.start_bar == 9


def test_song_while_marked_resends_start(hub_with_link, sent):
    hub, link = hub_with_link
    link.beat = 48.0
    hub.phrase.mark_nearest(40.0)                              # bar 10 = song bar 1
    hub.handle_osc("/hub/song", ["b"])
    assert hub.phrase.start_bar == 10 and ("/mix/start", [3]) in sent   # bar 12 -> song bar 3


def test_bar_is_adopts_sonic_pi_bar(hub_with_link):
    hub, link = hub_with_link
    link.beat = 48.0
    hub.handle_osc("/hub/bar_is", [5])                        # Sonic Pi is at song bar 5, hub at bar 12
    assert hub.phrase.start_bar == 8


def test_no_start_without_peers(hub, sent):
    hub.handle_osc("/hub/song", ["b"])
    hub.handle_action(Action("phrase_mark", None, 1.0))
    assert hub.phrase.start_bar is None and not any(m[0] == "/mix/start" for m in sent)


def test_mark_moves_song_bar(hub_with_link, sent):
    hub, link = hub_with_link
    link.beat = 48.0
    hub.phrase.mark_nearest(0.0)
    hub.handle_action(Action("phrase_mark", None, 1.0))
    assert hub.phrase.start_bar == 12 and sent[-1] == ("/mix/start", [1])


def test_hello_again_once_link_joins(hub_with_link, sent):     # E2E: restarted hub asked before Link had peers
    hub, link = hub_with_link
    link.peers = 0
    link.beat = 48.0
    hub.handle_osc("/hub/bar_is", [5])                        # answer to the start-up hello: cannot place it yet
    assert hub.phrase.start_bar is None
    sent.clear()
    hub.tick()
    assert not any(m[0] == "/mix/hello" for m in sent)
    link.peers = 1
    hub.tick()
    assert ("/mix/hello", []) in sent                         # Sonic Pi answers /hub/bar_is again
    hub.handle_osc("/hub/bar_is", [5])
    assert hub.phrase.start_bar == 8


# ---- M12: Sonic Pi's loopback pair ----

def _hub_with_frame(hub, frame):
    class Fake:
        alive = True
        def open(self): return True
        def read(self): return frame
        def close(self): pass
    hub.audio = Fake()


def test_master_real_while_sonic_plays(hub):
    hub.handle_osc("/hub/register", ["kick", 0])
    hub.handle_osc("/hub/hit", ["kick", 0.2])
    _hub_with_frame(hub, _frame(sonic=dict(rms=(0.7, 0.6), peak=0.7, clip=False, silent=False)))
    got, clips = [], []
    hub.levels.connect(got.append); hub.clip.connect(lambda on, est: clips.append((on, est)))
    hub.tick()
    assert got[-1]["master"] == 0.7 and got[-1]["master_real"] is True and clips[-1] == (False, False)


def test_master_clip_real(hub):
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/hit", ["kick", 0.1])
    _hub_with_frame(hub, _frame(sonic=dict(rms=(0.9, 0.9), peak=0.995, clip=True, silent=False), mix_clip=True))
    clips, got = [], []
    hub.clip.connect(lambda on, est: clips.append((on, est))); hub.levels.connect(got.append)
    hub.tick()
    assert clips[-1] == (True, False) and got[-1]["mix_clip"] is True


def test_master_falls_back_when_frame_missing(hub):                # Review Focus 2
    hub.state.master.volume = 1.0                                     # starts at 0 by design: the estimate would be 0
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/hit", ["kick", 0.5])
    _hub_with_frame(hub, _frame(sonic=dict(rms=(0.7, 0.6), peak=0.7, clip=False, silent=False)))
    hub.tick()
    hub.audio.alive = False                                           # device vanished
    hub._last_audio_try = time.monotonic()                            # no reopen this tick
    got, clips = [], []
    hub.levels.connect(got.append); hub.clip.connect(lambda on, est: clips.append((on, est)))
    hub.tick()
    assert 0 < got[-1]["master"] < 0.7 and got[-1]["master_real"] is False and clips[-1][1] is True


def test_sonic_silent_only_counts_while_hits_arrive(hub):         # Review Focus 3
    _hub_with_frame(hub, _frame(sonic=dict(rms=(0.0, 0.0), peak=0.0, clip=False, silent=True)))
    got = []; hub.levels.connect(got.append)
    hub.tick()
    assert hub.sonic_playing() is False and got[-1]["sonic_playing"] is False
    assert got[-1]["master_real"] is True and got[-1]["master"] == 0     # idle: a real zero, not a fault
    hub.state.master.volume = 1.0                                     # fader up: hits mean sound is expected
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/hit", ["kick", 0.5])
    hub.tick()
    assert hub.sonic_playing() is True and got[-1]["sonic_playing"] is True and got[-1]["master_real"] is False


def test_frame_without_sonic_keeps_m9_behaviour(hub):
    _hub_with_frame(hub, _frame())
    got, clips = [], []
    hub.levels.connect(got.append); hub.clip.connect(lambda on, est: clips.append((on, est)))
    hub.tick()
    assert got[-1]["deck1"] == 0.4 and got[-1]["master_real"] is False and got[-1]["mix_clip"] is False and clips[-1][1] is True


def test_muted_sonic_pi_is_not_a_fault(hub):                       # review I1: fader/crossfader down while strips play
    hub.state.master.volume = 0.0                                     # deck 2 fader down
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/hit", ["kick", 0.5])
    _hub_with_frame(hub, _frame(sonic=dict(rms=(0.0, 0.0), peak=0.0, clip=False, silent=True)))
    got, clips = [], []
    hub.levels.connect(got.append); hub.clip.connect(lambda on, est: clips.append((on, est)))
    hub.tick()
    assert hub.sonic_playing() is False and got[-1]["master_real"] is True and got[-1]["master"] == 0.0
    hub.state.master.volume, hub.state.master.xf = 1.0, 0.0           # fader up, crossfader on deck 1
    hub.handle_osc("/hub/hit", ["kick", 0.5])
    hub.tick()
    assert hub.sonic_playing() is False and got[-1]["master_real"] is True


def test_real_master_clip_is_held(hub):                             # review I2
    hub.handle_osc("/hub/register", ["kick", 0]); hub.handle_osc("/hub/hit", ["kick", 0.1])
    frames = [_frame(sonic=dict(rms=(0.9, 0.9), peak=0.995, clip=True, silent=False)),
              _frame(sonic=dict(rms=(0.5, 0.5), peak=0.5, clip=False, silent=False))]
    class Fake:
        alive = True
        def open(self): return True
        def read(self): return frames.pop(0) if len(frames) > 1 else frames[0]
        def close(self): pass
    hub.audio = Fake()
    clips = []; hub.clip.connect(lambda on, est: clips.append((on, est)))
    hub.tick(); hub.tick()
    assert clips == [(True, False), (True, False)]                   # the next quiet tick still shows it


def test_levels_emitted_before_the_frame(hub):                     # M13: the window reads this tick's sonic_playing
    _hub_with_frame(hub, _frame())
    order = []
    hub.levels.connect(lambda _: order.append("levels")); hub.audio_frame.connect(lambda _: order.append("frame"))
    hub.tick()
    assert order == ["levels", "frame"]


def test_adopted_bar_is_not_sent_as_a_mark(hub_with_link, sent):    # M13 review I1
    hub, link = hub_with_link
    link.beat = 48.0
    hub.handle_osc("/hub/song", ["b"])
    hub.handle_osc("/hub/bar_is", [1.0])                      # adopt Sonic Pi's bar 1 (link bar 12)
    assert hub.phrase.start_bar == 12 and hub.phrase.marked is False
    sent.clear()
    hub.handle_osc("/hub/song", ["b"])                        # next Run: Sonic Pi still owns bar 1
    assert not any(m[0] == "/mix/start" for m in sent)
    link.beat = 80.0
    hub.handle_osc("/hub/bar_is", [1.0])                      # Sonic Pi restarted its count (Stop + Run)
    assert hub.phrase.start_bar == 20                         # the window follows
    hub.handle_action(Action("phrase_mark", None, 1.0))       # a real mark: now the hub owns it
    assert hub.phrase.marked is True and sent[-1][0] == "/mix/start"
    hub.handle_osc("/hub/bar_is", [7.0])
    assert hub.phrase.start_bar == 20                         # marked: Sonic Pi's answer is stale


def test_jump_marks_and_sends(hub_with_link, sent):                # M15
    hub, link = hub_with_link
    link.beat = 48.5
    assert hub.jump_to(95) is True
    assert hub.phrase.marked and hub.phrase.song_bar(13) == 95
    assert sent[-1] == ("/mix/start", [48.5 / 4 - hub.phrase.start_bar + 1])


def test_jump_without_peers_does_nothing(hub, sent):
    assert hub.jump_to(95) is False and not any(m[0] == "/mix/start" for m in sent)

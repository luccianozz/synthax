import math

import numpy as np
import pytest

from hybrid.audio_monitor import AudioMonitor, band_edges


def tone(freq, rate, n, amp=1.0):
    t = np.arange(n) / rate
    return np.stack([amp * np.sin(2 * np.pi * freq * t)] * 2, axis=1).astype("float32")


def test_band_edges_follow_rate():                      # Review Focus 5
    e44, e48 = band_edges(44100), band_edges(48000)
    assert e44[0] == 20 and e44[-1] == 20000 and e48[-1] == 20000 and len(e44) == 33
    assert band_edges(22050)[-1] == 11025                 # never above Nyquist


def test_process_levels_and_clip():
    m = AudioMonitor()
    m._start_fake(rate=48000)
    m.process(tone(1000, 48000, 4800, amp=0.5))
    f = m.read()
    assert abs(f.rms[0] - 0.5 / math.sqrt(2)) < 0.02 and f.peak < 0.6 and not f.clip
    assert f.rate == 48000
    m.process(np.full((1024, 2), 0.995, dtype="float32"))
    assert m.read().clip


def test_silence_is_safe():                             # Review Focus 4
    m = AudioMonitor()
    m._start_fake(rate=44100)
    m.process(np.zeros((2048, 2), dtype="float32"))
    f = m.read()
    assert f.rms == (0.0, 0.0) and all(v == 0 for v in f.spectrum) and f.envelope[-1] == 0


def test_spectrum_peaks_in_the_right_band():
    m = AudioMonitor()
    m._start_fake(rate=48000)
    m.process(tone(1000, 48000, 4096))
    bands = m.read().spectrum
    edges = band_edges(48000)
    i = max(range(32), key=lambda k: bands[k])
    assert edges[i] <= 1000 <= edges[i + 1]
    assert max(bands) <= 1.0


def test_spectrum_releases_slowly():
    m = AudioMonitor()
    m._start_fake(rate=48000)
    m.process(tone(1000, 48000, 4096))
    loud = max(m.read().spectrum)
    m.process(np.zeros((4096, 2), dtype="float32"))
    after = max(m.read().spectrum)
    assert 0 < after < loud                                # decays instead of vanishing


def test_overrun_status_counts_and_never_raises():     # Review Focus 3
    m = AudioMonitor()
    m._start_fake(rate=48000)
    m.process(np.zeros((1024, 2), dtype="float32"), status="input overflow")
    assert m.read().dropped == 1


def test_open_without_device_returns_false(monkeypatch):   # Review Focus 1
    monkeypatch.setattr("sounddevice.query_devices", lambda: [])
    m = AudioMonitor()
    assert m.open() is False and m.alive is False and m.read() is None


def test_envelope_length_is_time_based():
    m = AudioMonitor(envelope_hz=30, envelope_seconds=2)
    m._start_fake(rate=48000)
    for _ in range(100):
        m.process(np.zeros((1600, 2), dtype="float32"))    # 100 × 33 ms
    assert len(m.read().envelope) == 60


def test_mono_input_is_accepted():
    m = AudioMonitor()
    m._start_fake(rate=48000)
    m.process(np.full((3000, 1), 0.2, dtype="float32"))   # longer than the 50 ms RMS window
    assert m.read().rms[0] > 0.19 and m.read().rms[1] > 0.19


def test_spectrum_is_in_decibels_so_quiet_music_is_visible():
    m = AudioMonitor()
    m._start_fake(rate=48000)
    m.process(tone(1000, 48000, 4096, amp=0.05))         # -26 dBFS: typical music band level
    assert max(m.read().spectrum) > 0.3
    m2 = AudioMonitor()
    m2._start_fake(rate=48000)
    m2.process(tone(1000, 48000, 4096, amp=1.0))
    assert max(m2.read().spectrum) > max(m.read().spectrum)


def test_envelope_bands_follow_frequency_content():
    m = AudioMonitor(envelope_hz=30, envelope_seconds=2)
    m._start_fake(rate=48000)
    m.process(tone(100, 48000, 4800))            # three envelope steps of bass
    low = m.read().bands[-1]
    m.process(tone(8000, 48000, 4800))           # then highs
    high = m.read().bands[-1]
    assert len(m.read().bands) == len(m.read().envelope) and len(low) == 3
    assert low[0] > low[1] and low[0] > low[2]   # (low, mid, high) shares
    assert high[2] > high[0] and high[2] > high[1]
    assert abs(sum(high) - 1) < 1e-6


def test_stale_stream_marks_monitor_dead():                     # review #4
    t = [0.0]
    m = AudioMonitor(clock=lambda: t[0])
    m._start_fake(rate=48000)
    m.process(tone(1000, 48000, 2048))
    t[0] = 0.3
    assert m.read() is not None
    t[0] = 1.0                                                  # no block for 0.7 s: callbacks stopped
    assert m.read() is None and m.alive is False


def test_long_silence_is_flagged():
    t = [0.0]
    m = AudioMonitor(clock=lambda: t[0])
    m._start_fake(rate=48000)
    m.process(tone(1000, 48000, 2048))
    assert m.read().silent is False
    for i in range(10):
        t[0] = 0.4 * (i + 1)
        m.process(np.zeros((2048, 2), dtype="float32"))
    assert m.read().silent is True                             # > 3 s of exact zeros: routing is off


def test_peak_is_kept_until_read():
    m = AudioMonitor()
    m._start_fake(rate=48000)
    m.process(np.full((1024, 2), 0.995, dtype="float32"))
    m.process(np.full((1024, 2), 0.1, dtype="float32"))        # a later, quiet block
    assert m.read().clip is True
    m.process(np.full((1024, 2), 0.1, dtype="float32"))
    assert m.read().clip is False


# ---- M12: Sonic Pi's pair (channels 3-4) and the MIX sum ----

def tone4(f0, f1, rate, n, amp0=1.0, amp1=1.0):
    return np.concatenate([tone(f0, rate, n, amp0), tone(f1, rate, n, amp1)], axis=1)


def band_of(freq, rate):
    e = band_edges(rate)
    return next(i for i in range(len(e) - 1) if e[i] <= freq < e[i + 1])


def test_four_channels_give_two_pairs():
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(tone4(1000, 200, 48000, 4800, amp0=0.5, amp1=0.25))
    f = m.read()
    assert abs(f.rms[0] - 0.5 / math.sqrt(2)) < 0.02                 # pair 0 as before
    assert abs(f.sonic.rms[0] - 0.25 / math.sqrt(2)) < 0.02 and not f.sonic.clip and not f.sonic.silent
    assert f.sonic.spectrum[band_of(200, 48000)] > max(f.sonic.spectrum[band_of(1000, 48000):])   # pair 1's own spectrum


def test_two_channels_give_no_sonic():
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(tone(1000, 48000, 4800))
    f = m.read()
    assert f.sonic is None and f.mix_clip is False


def test_three_channels_give_deck1_only():                      # Review Focus 1
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(np.ones((4800, 3), dtype="float32") * 0.3)
    f = m.read()
    assert f.sonic is None and abs(f.rms[0] - 0.3) < 1e-6


def test_sonic_clip_and_silence_are_per_side():
    t = [0.0]; m = AudioMonitor(clock=lambda: t[0]); m._start_fake(rate=48000)
    block = np.zeros((2048, 4), dtype="float32"); block[:, 2:] = 0.995
    m.process(block)
    f = m.read()
    assert f.sonic.clip and not f.clip and f.sonic.silent is False
    for i in range(10):
        t[0] = 0.4 * (i + 1); m.process(np.zeros((2048, 4), dtype="float32"))
    assert m.read().sonic.silent is True


def test_mix_clip_sums_pairs():                                    # Review Focus 5
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(np.full((1024, 4), 0.6, dtype="float32"))           # neither side clips, the sum does
    f = m.read()
    assert f.mix_clip and not f.clip and not f.sonic.clip
    m.process(np.full((1024, 4), 0.3, dtype="float32"))
    assert m.read().mix_clip is False


# ---- M13 ----

def test_pick_device_prefers_blackhole_16ch():
    from hybrid.audio_monitor import pick_device
    devs = [{"name": "BlackHole 64ch", "max_input_channels": 64}, {"name": "BlackHole 2ch", "max_input_channels": 2},
            {"name": "BlackHole 16ch", "max_input_channels": 16}, {"name": "Mic", "max_input_channels": 1}]
    assert pick_device(devs) == 2
    assert pick_device(devs[:2]) == 0                      # no 16ch: most channels
    with pytest.raises(ValueError):
        pick_device(devs[3:])


def test_sonic_pair_starts_silent():
    m = AudioMonitor(); m._start_fake(rate=48000)
    m.process(np.zeros((2048, 4), dtype="float32"))
    assert m.read().sonic.silent is True                   # dead from the start, not "live" for 3 s
    m.process(tone4(1000, 200, 48000, 2048))
    assert m.read().sonic.silent is False

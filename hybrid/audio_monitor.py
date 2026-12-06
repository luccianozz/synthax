"""Hear Rekordbox through a loopback device (BlackHole): levels, clip, spectrum, envelope.
M12: with 4 channels, channels 3-4 are Sonic Pi's post-fader mix (its own levels, clip,
spectrum and silence) and the two pairs summed give the MIX clip.

The sounddevice callback runs on its own thread and only writes into ring
buffers; `read()` (called on the Qt thread once per tick) does the math.
"""
import math
import threading
import time
from dataclasses import dataclass

import numpy as np
import sounddevice as sd

BANDS = 32
F_LO, F_HI = 20.0, 20000.0
FFT_N = 2048
RMS_SECONDS = 0.05
CLIP_PEAK = 0.99
SPECTRUM_RELEASE = 0.8
STALE_SECONDS = 0.5      # no block for this long: the stream died (PortAudio rarely tells us)
SILENT_SECONDS = 3.0     # exact zeros for this long: the loopback exists but nothing feeds it
DECK1_MIX_GAIN = 1.0     # deck 1's pair in the MIX sum. Measured 2026-12-06: PC MASTER OUT carries what
                         # Rekordbox sends into the DDJ-400 (same peak with MASTER LEVEL at red or at half)


def band_edges(rate: int, n: int = BANDS) -> list:
    hi = min(F_HI, rate / 2)
    return [F_LO * (hi / F_LO) ** (i / n) for i in range(n + 1)]


def pick_device(devices, substring="BlackHole") -> int:
    """BlackHole 16ch (the loopback the README sets up) first, else the one with most inputs."""
    found = [i for i, d in enumerate(devices) if substring in d["name"] and d["max_input_channels"] > 0]
    if not found:
        raise ValueError(f"no {substring} input device")
    exact = [i for i in found if devices[i]["name"] == f"{substring} 16ch"]
    return exact[0] if exact else max(found, key=lambda i: devices[i]["max_input_channels"])


@dataclass
class SideFrame:
    """Sonic Pi's pair (BlackHole 3-4)."""
    rms: tuple
    peak: float
    clip: bool
    spectrum: list
    silent: bool


@dataclass
class AudioFrame:
    rms: tuple            # (left, right), 0..1
    peak: float
    clip: bool
    spectrum: list        # BANDS values 0..1, smoothed
    envelope: list        # peak per envelope step, oldest first
    bands: list           # per envelope step: (low, mid, high) energy shares, sum 1 (0,0,0 for silence)
    rate: int
    dropped: int
    silent: bool = False  # loopback delivering only zeros for a while (routing is off)
    sonic: SideFrame | None = None   # M12: Sonic Pi's pair, when the device has 4+ channels
    mix_clip: bool = False           # deck 1 + Sonic Pi summed sample by sample reaches full scale


class AudioMonitor:
    def __init__(self, device_substring="BlackHole", envelope_hz=30, envelope_seconds=130, clock=time.monotonic):
        self.device_substring = device_substring
        self.clock = clock
        self._last_block_t = None
        self._last_nonzero_t = None
        self.envelope_hz = envelope_hz
        self.envelope_len = int(envelope_hz * envelope_seconds)
        self.alive = False
        self.rate = 0
        self._stream = None
        self._lock = threading.Lock()
        self._ring = None            # (FFT_N, 2) newest audio
        self._env = None             # envelope ring (oldest first after read)
        self._env_bands = None       # (envelope_len, 3) band shares per step
        self._step_buf = []          # samples of the envelope step in progress (for its band split)
        self._env_acc = 0.0          # peak accumulated for the envelope step in progress
        self._env_samples = 0
        self._spectrum = np.zeros(BANDS)
        self._dropped = 0
        self._peak = 0.0

    # ---- lifecycle -------------------------------------------------------

    def open(self) -> bool:
        self.close()
        try:
            try:
                sd._terminate()          # PortAudio lists devices once; a BlackHole that appeared later needs a rescan
                sd._initialize()
            except Exception:
                pass
            devices = sd.query_devices()
            idx = pick_device(devices, self.device_substring)
            rate = int(devices[idx]["default_samplerate"])
            self._start_fake(rate)
            self._stream = sd.InputStream(device=idx, channels=min(4, devices[idx]["max_input_channels"]),
                                          samplerate=rate, blocksize=1024, dtype="float32",
                                          callback=self._cb, finished_callback=self._finished)
            self._stream.start()
        except Exception:
            self.alive = False
            self._stream = None
            return False
        self.alive = True
        return True

    def close(self):
        self.alive = False
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def _start_fake(self, rate: int):
        """Buffers for `rate` without a stream (tests feed `process` directly)."""
        self.rate = rate
        self._ring = np.zeros((FFT_N, 2), dtype="float32")
        self._env = np.zeros(self.envelope_len, dtype="float32")
        self._env_bands = np.zeros((self.envelope_len, 3), dtype="float32")
        self._step_buf = []
        self._env_acc, self._env_samples, self._dropped, self._peak = 0.0, 0, 0, 0.0
        self._last_block_t = self.clock()
        self._last_nonzero_t = self.clock()
        self._spectrum = np.zeros(BANDS)
        self._ring1 = None           # Sonic Pi's pair: created by the first 4-channel block
        self._peak1 = self._mix_peak = 0.0
        self._last_nonzero1_t = float("-inf")    # silent until it carries something
        self._spectrum1 = np.zeros(BANDS)
        self._edges = band_edges(rate)
        self.alive = True

    def _cb(self, indata, frames, time_info, status):
        try:
            self.process(indata.copy(), status if status else None)
        except Exception:
            self._dropped += 1

    def _finished(self):
        self.alive = False

    # ---- data ------------------------------------------------------------

    def process(self, block: np.ndarray, status=None):
        """Fold a block of samples (frames × channels) into the rings."""
        if block.ndim == 1:
            block = block[:, None]
        if block.shape[1] == 1:
            block = np.repeat(block, 2, axis=1)
        sonic = block[:, 2:4] if block.shape[1] >= 4 else None
        block = block[:, :2]
        with self._lock:
            if sonic is not None and len(sonic):
                self._fold_sonic(block, sonic)
            if status:
                self._dropped += 1
            n = len(block)
            if n == 0:
                return
            now = self.clock()
            self._last_block_t = now
            if np.any(block):
                self._last_nonzero_t = now
            if n >= FFT_N:
                self._ring[:] = block[-FFT_N:]
            else:
                self._ring = np.roll(self._ring, -n, axis=0)
                self._ring[-n:] = block
            self._peak = max(self._peak, float(np.max(np.abs(block))))   # kept until read(): no transient is missed
            # envelope: one peak value per 1/envelope_hz seconds
            step = self.rate / self.envelope_hz
            pos = 0
            while pos < n:
                take = int(min(n - pos, step - self._env_samples))
                take = max(take, 1)
                chunk = block[pos:pos + take]
                self._env_acc = max(self._env_acc, float(np.max(np.abs(chunk))))
                self._step_buf.append(chunk.mean(axis=1))
                self._env_samples += take
                pos += take
                if self._env_samples >= step:
                    self._env = np.roll(self._env, -1)
                    self._env[-1] = self._env_acc
                    self._env_bands = np.roll(self._env_bands, -1, axis=0)
                    self._env_bands[-1] = self._band_shares(np.concatenate(self._step_buf))
                    self._env_acc, self._env_samples, self._step_buf = 0.0, 0, []

    def _fold_sonic(self, deck1, sonic):
        """Sonic Pi's pair and the MIX sum (lock held)."""
        n = len(sonic)
        if self._ring1 is None:
            self._ring1 = np.zeros((FFT_N, 2), dtype="float32")
        if n >= FFT_N:
            self._ring1[:] = sonic[-FFT_N:]
        else:
            self._ring1 = np.roll(self._ring1, -n, axis=0)
            self._ring1[-n:] = sonic
        if np.any(sonic):
            self._last_nonzero1_t = self.clock()
        self._peak1 = max(self._peak1, float(np.max(np.abs(sonic))))
        self._mix_peak = max(self._mix_peak, float(np.max(np.abs(deck1 * DECK1_MIX_GAIN + sonic))))

    def _bands(self, ring, prev):
        """Smoothed dB spectrum of a ring, releasing slowly from `prev`."""
        mono = ring.mean(axis=1)
        mag = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) / (len(mono) / 2)
        freqs = np.fft.rfftfreq(len(mono), 1 / self.rate)
        bands = np.zeros(BANDS)
        for i in range(BANDS):
            sel = (freqs >= self._edges[i]) & (freqs < self._edges[i + 1])
            if sel.any():
                bands[i] = float(np.max(mag[sel]))
        # dB scale: -60 dBFS .. 0 dBFS -> 0 .. 1, so real music (around -30 dB per band) is visible
        bands = np.clip((20 * np.log10(np.maximum(bands, 1e-6)) + 60) / 60, 0, 1)
        out = np.maximum(bands, prev * SPECTRUM_RELEASE)
        out[out < 1e-4] = 0.0
        return out

    def _band_shares(self, mono):
        """Energy shares of lows (<200 Hz), mids, highs (>4 kHz) in one envelope step."""
        if len(mono) < 16 or not np.any(mono):
            return (0.0, 0.0, 0.0)
        mag = np.abs(np.fft.rfft(mono)) ** 2
        freqs = np.fft.rfftfreq(len(mono), 1 / self.rate)
        low = float(mag[freqs < 200].sum())
        high = float(mag[freqs >= 4000].sum())
        mid = float(mag[(freqs >= 200) & (freqs < 4000)].sum())
        total = low + mid + high
        return (low / total, mid / total, high / total) if total > 0 else (0.0, 0.0, 0.0)

    def read(self):
        if not self.alive or self._ring is None:
            return None
        with self._lock:
            now = self.clock()
            if now - self._last_block_t > STALE_SECONDS:
                self.alive = False           # callbacks stopped: device gone or stream dead
                return None
            silent = now - self._last_nonzero_t > SILENT_SECONDS
            ring = self._ring.copy()
            env = self._env.copy()
            env_bands = self._env_bands.copy()
            peak, dropped = self._peak, self._dropped
            self._peak = 0.0
            ring1 = None if self._ring1 is None else self._ring1.copy()
            peak1, mix_peak = self._peak1, self._mix_peak
            self._peak1 = self._mix_peak = 0.0
            silent1 = now - self._last_nonzero1_t > SILENT_SECONDS
        win = max(1, int(self.rate * RMS_SECONDS))
        tail = ring[-win:]
        rms = tuple(float(math.sqrt(np.mean(tail[:, c] ** 2))) for c in (0, 1))
        self._spectrum = self._bands(ring, self._spectrum)
        sonic = None
        if ring1 is not None:
            tail1 = ring1[-win:]
            self._spectrum1 = self._bands(ring1, self._spectrum1)
            sonic = SideFrame(rms=tuple(float(math.sqrt(np.mean(tail1[:, c] ** 2))) for c in (0, 1)), peak=peak1,
                              clip=peak1 >= CLIP_PEAK, spectrum=self._spectrum1.tolist(), silent=silent1)
        return AudioFrame(rms=rms, peak=peak, clip=peak >= CLIP_PEAK, spectrum=self._spectrum.tolist(),
                          envelope=env.tolist(), bands=[tuple(b) for b in env_bands.tolist()], rate=self.rate, dropped=dropped,
                          silent=silent, sonic=sonic, mix_clip=mix_peak >= CLIP_PEAK)

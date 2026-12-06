"""OSC messages between the hub and Sonic Pi.

Hub -> Sonic Pi (port 4560):
  /mix/strip  [name, on, volume, lo_f, lo_db, mid_f, mid_db, hi_f, hi_db]
  /mix/fx     [name, chain_json]
  /mix/master [volume, low_db, mid_db, high_db, cue, cue_level, xf]
  /mix/fx_master [type, on, mix, beats]
  /mix/hello  []   (Sonic Pi answers with /hub/song, /hub/register..., /hub/master_is, /hub/bar_is)
  /mix/start  [pos]  (the hub's song position now, in bars, fractional: 1.0 = start of bar 1)
Sonic Pi -> hub (port 4561):
  /hub/song [song], /hub/register [name, order, blocks_json], /hub/hit [name, amp]
  /hub/bar_is [pos]  (Sonic Pi's song position at real now, in bars, fractional; on song and hello)
"""
import json
import time

SONIC_PI_PORT = 4560
HUB_PORT = 4561
KEEP = -1000   # in /mix/master: "hub doesn't know this field, keep Sonic Pi's value"


def strip_msg(s):
    eq = [v for p in s.eq for v in (p.freq, p.gain_db)]
    return "/mix/strip", [s.name, int(s.on), s.volume, *eq]


def fx_msg(s):
    return "/mix/fx", [s.name, json.dumps(s.fx)]


def master_msg(m):
    return "/mix/master", [m.volume, m.low_db, m.mid_db, m.high_db, int(m.cue), m.cue_level, m.xf]


def fx_master_msg(m):
    return "/mix/fx_master", [m.fx_type, int(m.fx_on), m.fx_mix, m.fx_beats]


class CoalescingSender:
    """At most one message per control every `interval` seconds; the newest value wins.

    Sonic Pi handles about one OSC message per loop pass, so one message per MIDI
    step from a fast knob backs up and the sound lags further and further behind.
    """

    def __init__(self, send, interval=0.05, clock=None):
        self._send = send
        self.interval = interval
        self.clock = clock or time.monotonic
        self._last = {}
        self._held = {}

    @staticmethod
    def _key(addr, args):
        return (addr, args[0]) if addr in ("/mix/strip", "/mix/fx") else (addr,)

    def send(self, addr, args):
        key = self._key(addr, args)
        if self.clock() - self._last.get(key, float("-inf")) >= self.interval:
            self._held.pop(key, None)
            self._emit(key, addr, args)
        else:
            self._held[key] = (addr, args)

    def flush(self):
        now = self.clock()
        for key, (addr, args) in list(self._held.items()):
            if now - self._last[key] >= self.interval:
                del self._held[key]
                self._emit(key, addr, args)

    def _emit(self, key, addr, args):
        self._last[key] = self.clock()
        self._send(addr, args)


def parse_blocks(text) -> list[tuple[int, int | None]]:
    """The register's blocks_json: [[from, to|null], ...]; anything malformed means no blocks."""
    try:
        blocks = json.loads(str(text))
        out = [(int(f), None if t is None else int(t)) for f, t in blocks]
    except (ValueError, TypeError):
        return []
    return out if all(t is None or t >= f for f, t in out) else []

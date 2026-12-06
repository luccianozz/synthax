"""What the code is playing, as reported by the Sonic Pi hooks (strip.rb)."""
import json
from dataclasses import dataclass, field

OTHER = "(other)"       # calls made outside any strip (plain live_loops, in_thread)


@dataclass
class StripInfo:
    calls: dict = field(default_factory=dict)   # (kind, name) -> opts, control changes overlaid
    fx: dict = field(default_factory=dict)      # fx name -> opts (the code's own with_fx)
    ticks: dict = field(default_factory=dict)   # tick key -> value


class InspectorState:
    def __init__(self):
        self.strips: dict[str, StripInfo] = {}
        self.sets: dict[str, object] = {}

    def _strip(self, name):
        return self.strips.setdefault(name or OTHER, StripInfo())

    def call(self, strip, kind, name, opts):
        self._strip(strip).calls[(kind, name)] = dict(opts)

    def ctl(self, strip, kind, name, opts):
        calls = self._strip(strip).calls
        calls.setdefault((kind, name), {}).update(opts)

    def fxcode(self, strip, fx, opts):
        self._strip(strip).fx[fx] = dict(opts)

    def tick(self, strip, key, value):
        self._strip(strip).ticks[key] = value

    def set(self, key, value):
        self.sets[key] = value

    def clear_strips(self):
        """A new Run: the strips start fresh; the song-wide sets stay."""
        self.strips = {}


def parse_set_value(text: str):
    """What the user typed in a set row: number, true/false, ':symbol' (kept as text), else text."""
    t = text.strip()
    if t in ("true", "false"):
        return t == "true"
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        pass
    return t


def encode_set_value(v) -> str:
    return json.dumps(v)

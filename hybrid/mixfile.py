"""Per-song mixer settings: mixes/<song>.mix.json."""
import json
import os
import threading
from dataclasses import asdict
from pathlib import Path

from hybrid.state import EqPoint, MasterState, MixerState, StripState

VERSION = 1


def mix_path(song: str, root: Path = Path("mixes")) -> Path:
    return Path(root) / f"{song}.mix.json"


def save_mix(path: Path, state: MixerState) -> None:
    data = {
        "version": VERSION,
        "master": asdict(state.master),
        "strips": {n: asdict(s) for n, s in state.strips.items()},
        "order": state.order,
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)


def load_mix(path: Path) -> MixerState:
    path = Path(path)
    state = MixerState()
    if not path.exists():
        return state
    try:
        data = json.loads(path.read_text())
        master = {**data.get("master", {}), "volume": 0.0}   # never start loud
        state.master = MasterState(**master)
        for name, s in data.get("strips", {}).items():
            if "eq" in s:
                s = dict(s, eq=[EqPoint(**p) for p in s["eq"]])
            state.strips[name] = StripState(**s)
        state.order = [n for n in data.get("order", []) if n in state.strips]
    except (ValueError, TypeError, KeyError, AttributeError):
        os.replace(path, path.with_name(path.name + ".bad"))   # keep it for a human, start clean
        return MixerState()
    return state


class DebouncedSaver:
    """Calls save_fn once, delay seconds after the last poke()."""

    def __init__(self, save_fn, delay: float = 0.5):
        self.save_fn = save_fn
        self.delay = delay
        self._timer = None
        self._lock = threading.Lock()

    def poke(self):
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(self.delay, self._fire)
            self._timer.daemon = True
            self._timer.start()

    def flush(self):
        with self._lock:
            pending = self._timer is not None
            if self._timer:
                self._timer.cancel()
                self._timer = None
        if pending:
            self.save_fn()

    def _fire(self):
        with self._lock:
            self._timer = None
        self.save_fn()

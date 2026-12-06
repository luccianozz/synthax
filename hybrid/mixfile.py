"""Per-song mixer settings: mixes/<song>.mix.json."""
import json
import os
import threading
from dataclasses import asdict
from pathlib import Path

from hybrid.state import FREQ_RANGE, FX_BEATS, FX_TYPES, KNOWN_FX, STRIP_EQ_DB, EqPoint, MasterState, MixerState, StripState

VERSION = 1


def mix_path(song: str, root: Path = Path("mixes")) -> Path:
    return Path(root) / f"{song}.mix.json"


def save_mix(path: Path, state: MixerState) -> None:
    data = {
        "version": VERSION,
        "master": asdict(state.master),
        "strips": {n: asdict(s) for n, s in state.strips.items()},
        "order": state.order,
        "scenes": {str(i): sc for i, sc in state.scenes.items()},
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
            state.strips[name] = _clean_strip(name, s)
        state.order = [n for n in data.get("order", []) if n in state.strips]
        state.scenes = _clean_scenes(data.get("scenes", {}))
    except (ValueError, TypeError, KeyError, AttributeError):
        os.replace(path, path.with_name(path.name + ".bad"))   # keep it for a human, start clean
        return MixerState()
    return state


def _clamp(v, lo, hi):
    return min(max(float(v), lo), hi)


def _clean_scenes(raw):
    """Scenes from the file: keep well-formed ones in slots 0-7, drop the rest."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for key, sc in raw.items():
        try:
            i = int(key)
        except (TypeError, ValueError):
            continue
        if 0 <= i < 8 and isinstance(sc, dict) and isinstance(sc.get("strips"), dict) and isinstance(sc.get("master"), dict):
            try:
                out[i] = {"name": str(sc.get("name", "")),
                          "strips": {n: _scene_strip(n, d) for n, d in sc["strips"].items() if isinstance(d, dict)},
                          "master": _scene_master(sc["master"])}
            except (TypeError, ValueError, KeyError):
                continue
    return out


def _scene_strip(name, d):
    """A scene's strip entry, through the same cleaning as a strip (scenes.py's dict shape)."""
    if "eq" in d and d["eq"] and isinstance(d["eq"][0], (list, tuple)):
        d = dict(d, eq=[{"freq": f, "gain_db": g} for f, g in d["eq"]])
    s = _clean_strip(name, d)
    return {"on": s.on, "volume": s.volume, "eq": [[p.freq, p.gain_db] for p in s.eq], "fx": s.fx}


def _scene_master(m):
    fx_type = m.get("fx_type", "echo")
    beats = float(m.get("fx_beats", 1.0))
    return {"fx_type": fx_type if fx_type in FX_TYPES else "echo",
            "fx_on": bool(m.get("fx_on", False)),
            "fx_mix": _clamp(m.get("fx_mix", 0.5), 0, 1),
            "fx_beats": min(FX_BEATS, key=lambda b: abs(b - beats))}


def _clean_strip(name, s):
    """A strip from a file someone may have edited by hand: coerce types, clamp
    ranges, and drop effects Sonic Pi can't run, so nothing kills a loop mid-set."""
    st = StripState(name, on=bool(s.get("on", True)), volume=_clamp(s.get("volume", 0.8), 0, 1))
    if s.get("eq"):
        st.eq = [EqPoint(_clamp(p["freq"], *FREQ_RANGE), _clamp(p["gain_db"], -STRIP_EQ_DB, STRIP_EQ_DB))
                 for p in s["eq"]]
    for f in s.get("fx", []):
        if f.get("name") not in KNOWN_FX:
            continue
        try:
            st.fx.append({"name": f["name"], "params": {k: float(v) for k, v in f.get("params", {}).items()}})
        except (TypeError, ValueError):
            continue
    return st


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

"""Scenes: snapshots of the mix (strip on/off, volume, EQ, fx; master beat FX).

The master fader, EQ, CUE and crossfader are physical controls and stay out.
"""
from hybrid.state import EqPoint, MixerState

MASTER_FIELDS = ("fx_type", "fx_on", "fx_mix", "fx_beats")


def _strip_dict(s):
    return {"on": s.on, "volume": s.volume, "eq": [[p.freq, p.gain_db] for p in s.eq],
            "fx": [{"name": f["name"], "params": dict(f["params"])} for f in s.fx]}


def snapshot(state: MixerState, name: str = "") -> dict:
    return {"name": name,
            "strips": {n: _strip_dict(s) for n, s in state.strips.items()},
            "master": {k: getattr(state.master, k) for k in MASTER_FIELDS}}


def apply(state: MixerState, scene: dict) -> set:
    """Set the scene's values; returns the strips whose values changed. Strips
    the song doesn't have are skipped."""
    changed = set()
    for name, d in scene.get("strips", {}).items():
        s = state.strips.get(name)
        if not s:
            continue
        before = _strip_dict(s)
        s.on, s.volume = bool(d["on"]), float(d["volume"])
        s.eq = [EqPoint(float(f), float(g)) for f, g in d["eq"]]
        s.fx = [{"name": f["name"], "params": dict(f["params"])} for f in d["fx"]]
        if _strip_dict(s) != before:
            changed.add(name)
    for k, v in scene.get("master", {}).items():
        if k in MASTER_FIELDS:
            setattr(state.master, k, v)
    return changed

"""What the song browser lists: this repo's songs, Sonic Pi's buffers, extra folders."""
import re
import tomllib
from pathlib import Path

REPO_SONGS = Path(__file__).resolve().parents[1] / "sonicpi"
SONIC_PI_STORE = Path.home() / ".sonic-pi" / "store" / "default"
CONFIG = Path("hybrid.toml")      # optional: songs_dirs = ["~/DJMusic/sonicpi"]
SONG_RE = re.compile(r"^\s*(song|strip|live_loop)\s+:(?!__)\w", re.M)   # names a loop/song; the library's own loops are :__mix_*
WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]


def default_dirs() -> list:
    dirs = [REPO_SONGS, SONIC_PI_STORE]
    try:
        extra = tomllib.loads(CONFIG.read_text()).get("songs_dirs", [])
        dirs += [Path(d).expanduser() for d in extra]
    except (OSError, tomllib.TOMLDecodeError):
        pass
    return dirs


def _label(path: Path):
    if path.suffix == ".rb":
        return path.stem
    if path.suffix == ".spi" and path.stem.startswith("workspace_"):
        word = path.stem.removeprefix("workspace_")
        if word in WORDS:
            return f"Sonic Pi buffer {WORDS.index(word)}"
    return None


def list_songs(dirs) -> list:
    """(label, path) pairs, sorted by label; empty files and unknown names skipped."""
    out = []
    for d in dirs:
        d = Path(d)
        if not d.is_dir():
            continue
        for p in d.iterdir():
            label = _label(p) if p.is_file() else None
            if label and p.stat().st_size and SONG_RE.search(p.read_text(errors="replace")):
                out.append((label, p))
    return sorted(out, key=lambda x: x[0])

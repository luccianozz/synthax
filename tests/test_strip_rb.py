import shutil
import subprocess
from pathlib import Path

import pytest

SONIC_PI_RUBY = "/Volumes/Sonic Pi/Sonic Pi.app/Contents/Resources/app/server/native/ruby/bin/ruby"
RUBY = SONIC_PI_RUBY if Path(SONIC_PI_RUBY).exists() else shutil.which("ruby")


@pytest.mark.skipif(not RUBY, reason="no ruby available")
def test_strip_library_eq_math_under_sonic_pi_patches():
    script = Path(__file__).parent / "ruby" / "strip_check.rb"
    r = subprocess.run([RUBY, str(script)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr + r.stdout

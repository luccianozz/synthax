import pytest

from hybrid.sonic_pi_audio import switch

TOML = '''# comment: sound_card_name = "x"
sound_card_name = "Sonic Pi Out"
sound_card_sample_rate = 44100
# num_inputs = 16
num_outputs = 8
'''


def test_switch_rewrites_toml(tmp_path):
    f = tmp_path / "v5-audio-settings.toml"
    f.write_text(TOML)
    switch(f, "laptop")
    t = f.read_text()
    assert 'sound_card_name = "Sonic Pi Laptop"' in t and "num_outputs = 6" in t
    assert '# comment: sound_card_name = "x"' in t and "sound_card_sample_rate = 44100" in t   # other lines untouched
    switch(f, "ddj")
    assert f.read_text() == TOML


def test_switch_rejects_unknown_mode(tmp_path):
    f = tmp_path / "v5-audio-settings.toml"
    f.write_text(TOML)
    try:
        switch(f, "studio")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown mode accepted")
    assert f.read_text() == TOML


def test_switch_fails_when_keys_are_only_commented(tmp_path):      # Review Focus 4
    f = tmp_path / "t.toml"; text = '# sound_card_name = ""\n# num_outputs = 2\n'; f.write_text(text)
    with pytest.raises(ValueError, match="sound_card_name"):
        switch(f, "laptop")
    assert f.read_text() == text


def test_switch_accepts_loose_spacing(tmp_path):
    f = tmp_path / "t.toml"; f.write_text('sound_card_name="x"\nnum_outputs=4\n')
    switch(f, "ddj")
    assert f.read_text() == 'sound_card_name = "Sonic Pi Out"\nnum_outputs = 8\n'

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

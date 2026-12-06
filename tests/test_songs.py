from hybrid.songs import list_songs


def test_list_songs_labels_and_skips_empty(tmp_path):
    rb = tmp_path / "songs"
    rb.mkdir()
    (rb / "deep_minimal.rb").write_text("song :deep_minimal\n")
    (rb / "empty.rb").write_text("")
    store = tmp_path / "store"
    store.mkdir()
    (store / "workspace_three.spi").write_text("use_bpm 130\nlive_loop :a do\n  sleep 1\nend\n")
    (store / "workspace_zero.spi").write_text("   \n")
    (store / "cached_samples").mkdir()
    songs = list_songs([rb, store, tmp_path / "missing"])
    assert songs == [("Sonic Pi buffer 3", store / "workspace_three.spi"), ("deep_minimal", rb / "deep_minimal.rb")]


def test_list_songs_skips_files_without_a_song(tmp_path):
    (tmp_path / "strip.rb").write_text("# library\n#   strip :kick do\ndef strip(name, &body)\n  live_loop name, &wrapped\nend\nlive_loop :__mix_in_strip do\nend\n")
    (tmp_path / "jam.rb").write_text("live_loop :a do\n sleep 1\nend\n")
    (tmp_path / "set.rb").write_text("song :x\nstrip :k do\nend\n")
    assert [l for l, _ in list_songs([tmp_path])] == ["jam", "set"]

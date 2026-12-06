import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from hybrid.hub import Hub
from hybrid.state import MixerState


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def sent():
    return []


@pytest.fixture
def hub(qapp, sent, tmp_path):
    h = Hub(MixerState(), send=lambda addr, args: sent.append((addr, args)),
            mixes_root=tmp_path, osc_port=0)
    yield h
    h.stop()


@pytest.fixture
def hub_with_link(qapp, sent, tmp_path):
    from tests.fakes import FakeLink
    link = FakeLink(bpm=126, beat=0.0, peers=1, micros=0)
    h = Hub(MixerState(), send=lambda addr, args: sent.append((addr, args)),
            mixes_root=tmp_path, link=link, osc_port=0)
    yield h, link
    h.stop()

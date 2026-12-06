"""python -m hybrid: start the hub and the mixer window."""
import sys

from PySide6.QtWidgets import QApplication
from pythonosc.udp_client import SimpleUDPClient

from hybrid.hub import Hub
from hybrid.link_clock import LinkClock
from hybrid.osc_proto import SONIC_PI_PORT
from hybrid.state import MixerState
from hybrid.ui.window import MainWindow


def main():
    app = QApplication(sys.argv)
    sonic_pi = SimpleUDPClient("127.0.0.1", SONIC_PI_PORT)
    hub = Hub(MixerState(), send=sonic_pi.send_message, link=LinkClock())
    window = MainWindow(hub)
    hub.start()
    window.show()
    code = app.exec()
    hub.stop()
    sys.exit(code)


if __name__ == "__main__":
    main()

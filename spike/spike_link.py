"""Spike 4: Link clock + hit timing. Prints Link state twice a second and every
/hub/hit with the Link beat at arrival. Optional: sweep the :hat strip's mid EQ
from the DDJ-400 deck 2 HI knob (--knob) to test live EQ latency.

  python3 spike/spike_link.py [--knob]
"""
import sys
import threading
import time

import link
from pythonosc import dispatcher, osc_server, udp_client

L = link.Link(120.0)
L.enabled = True


def now_beat():
    s = L.captureSessionState()
    t = L.clock().micros()
    return s.tempo(), s.beatAtTime(t, 4)


def on_hit(_addr, name, amp):
    bpm, beat = now_beat()
    frac = beat - round(beat)
    print(f"HIT {name:5} amp {amp:4.2f}  beat {beat:9.3f}  off-grid {frac:+.3f}")


def on_other(addr, *args):
    print("OSC", addr, args)


def knob_to_sonic_pi():
    import mido
    sp = udp_client.SimpleUDPClient("127.0.0.1", 4560)
    name = next(n for n in mido.get_input_names() if "DDJ-400" in n)
    with mido.open_input(name) as port:
        for msg in port:
            if msg.type == "control_change" and msg.channel == 1 and msg.control == 7:
                gain = msg.value / 63.5 - 1  # -1..1 = -15..+15 dB
                sp.send_message("/mix/test", ["hat", gain])


d = dispatcher.Dispatcher()
d.map("/hub/hit", on_hit)
d.set_default_handler(on_other)
server = osc_server.ThreadingOSCUDPServer(("127.0.0.1", 4561), d)
threading.Thread(target=server.serve_forever, daemon=True).start()
if "--knob" in sys.argv:
    threading.Thread(target=knob_to_sonic_pi, daemon=True).start()

print("Listening for hits on 4561. Ctrl-C stops.")
while True:
    bpm, beat = now_beat()
    print(f"LINK bpm {bpm:6.2f}  peers {L.numPeers()}  bar {int(beat // 4)}  beat {int(beat % 4) + 1}")
    time.sleep(0.5)

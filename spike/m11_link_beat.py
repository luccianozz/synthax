"""Spike 0 (M11): does Sonic Pi's `link` wake on the Link bar, and is `beat` the Link beat?
Sends code to Sonic Pi's command port; Sonic Pi reports (beat, wall time) after each `link`;
we compare with the hub's own Link phase at that wall time. Needs Link peers (Rekordbox playing)."""
import time
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer
from hybrid.link_clock import LinkClock
from hybrid.sonic_pi_cmd import SonicPiCommand

CODE = '''
in_thread do
  use_bpm :link
  4.times do
    link
    osc_send "127.0.0.1", 4562, "/spk", beat.to_f, 0.0, current_bpm.to_f
    sleep 0.5   # `link` returns at once when logical time is already on a boundary
  end
end
'''
link = LinkClock()
time.sleep(1.0)
snap = link.read()
print(f"hub link: peers {snap.peers} bpm {snap.bpm:.1f} beat {snap.beat:.2f}")
rows = []
def on(addr, *args):
    now = time.time()
    s = link.read()
    rows.append((args[0], args[1], now, s.beat, args[2]))
d = Dispatcher(); d.map("/spk", on)
srv = BlockingOSCUDPServer(("127.0.0.1", 4562), d); srv.timeout = 3
cmd = SonicPiCommand(); print("sonic pi reachable", cmd.reachable(), "sent", cmd.run_code(CODE))
t0 = time.time()
while len(rows) < 4 and time.time() - t0 < 20:
    srv.handle_request()
for sp_beat, sp_wall, now, hub_beat, bpm in rows:
    print(f"sonic pi beat {sp_beat:8.2f} (phase {sp_beat % 4:.3f})  hub beat at arrival {hub_beat:8.2f} (phase {hub_beat % 4:.3f})  bpm {bpm:.1f}")

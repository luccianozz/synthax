"""M11 Task 2 live check: a strip with from: 3 enters on beat 1 of song bar 3 after /mix/start 1.
Acts as the hub: marks the nearest bar as song bar 1. Needs Sonic Pi (Link on) + Rekordbox playing."""
import time
from pathlib import Path
from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import BlockingOSCUDPServer
from pythonosc.udp_client import SimpleUDPClient
from hybrid.link_clock import LinkClock
from hybrid.sonic_pi_cmd import SonicPiCommand, ruby_str

LIB = Path(__file__).resolve().parents[1] / "sonicpi" / "strip.rb"
SONG = '''
song :m11live
strip :click, from: 3, to: 4 do
  osc_send "127.0.0.1", 4562, "/blip", __mix_link_beat_logical, beat.to_f, $__mix_start_bar.to_i
  sample :elec_blip, amp: 2
  sleep 4
end
'''
link = LinkClock(); time.sleep(1.0)
cmd = SonicPiCommand()
print("reload lib", cmd.run_code(f"run_file {ruby_str(str(LIB))}")); time.sleep(1.5)
rows = []
def on(addr, *a): rows.append((link.read().beat, *a))
d = Dispatcher(); d.map("/blip", on)
srv = BlockingOSCUDPServer(("127.0.0.1", 4562), d); srv.timeout = 2
print("run song", cmd.run_code(SONG)); time.sleep(0.8)
s = link.read(); start_bar = round(s.beat / 4)
SimpleUDPClient("127.0.0.1", 4560).send_message("/mix/start", [1])
print(f"hub: peers {s.peers} bpm {s.bpm:.1f} beat {s.beat:.2f} -> song bar 1 = link bar {start_bar}; expect first blip at bar {start_bar + 2} (beat {(start_bar + 2) * 4})")
t0 = time.time()
while len(rows) < 3 and time.time() - t0 < 25: srv.handle_request()
cmd.stop_all()
for hub_beat, logical, beat, sp_start in rows:
    print(f"blip: logical link beat {logical:9.3f} (bar {logical / 4:.3f})  sp beat {beat:9.3f}  sp start_bar {sp_start}  hub beat at arrival {hub_beat:8.2f} (phase {hub_beat % 4:.2f})")

"""OSC messages between the hub and Sonic Pi.

Hub -> Sonic Pi (port 4560):
  /mix/strip  [name, on, volume, lo_f, lo_db, mid_f, mid_db, hi_f, hi_db]
  /mix/fx     [name, chain_json]
  /mix/master [volume, low_db, mid_db, high_db, cue, cue_level]
Sonic Pi -> hub (port 4561):
  /hub/song [song], /hub/register [name, order], /hub/hit [name, amp]
"""
import json

SONIC_PI_PORT = 4560
HUB_PORT = 4561


def strip_msg(s):
    eq = [v for p in s.eq for v in (p.freq, p.gain_db)]
    return "/mix/strip", [s.name, int(s.on), s.volume, *eq]


def fx_msg(s):
    return "/mix/fx", [s.name, json.dumps(s.fx)]


def master_msg(m):
    return "/mix/master", [m.volume, m.low_db, m.mid_db, m.high_db, int(m.cue), m.cue_level]

# M15 Jump to a bar: short design

Date: 2026-12-06. Approved in conversation ("put the bar at some point in time and hear from then on").

- Clicking bar N in the window's timeline makes the next bar line song bar N: the hub sets
  `start_bar = next Link bar - N + 1`, marks it as a real mark, and sends `/mix/start` as for
  "Phrase start". Sonic Pi's strips re-check their blocks at each bar line, so sections apply
  from there.
- A jump lands on the next bar line, never mid-bar. Strips' own pass counters (riffs, slow
  sweeps) continue; they are cyclic.
- Without Link peers the hub cannot place a bar: the click does nothing.

Approaches: one sensible way (the mark already moves bar 1; a jump is a mark at a chosen
offset). A transport with play/stop per strip was not asked for.

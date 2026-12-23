#!/usr/bin/env python3
"""DRILL stale-light — kill a block's engine HARD while its harbor is
live; how long does /api/v2/stream/state keep insisting input_main_connected?
(The cc_pref scalars are written by on_disconnect, which a SIGKILL never runs.)"""

import sys, os, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import measure as M

push = M.push_harbor(18101)
time.sleep(25)
st = M.stream_state()
print("with DJ on A:", st)
assert st.get("input_main_connected"), "no connected state to stale - check push"
M.kill_block("liquidsoap")
t0 = time.time()
lie = None
while time.time() - t0 < 120:
    st = M.stream_state()
    if not st.get("input_main_connected"):
        lie = time.time() - t0
        break
    time.sleep(2)
M.stop_push()
if lie is None:
    print(
        "VERDICT: 120 s after kill -9 the UI STILL reports the DJ connected"
        " (until A restarts, disconnects, or a human flips it)."
    )
else:
    print(
        f"VERDICT: stale-light half-life: {lie:.0f}s (someone/something corrected it)"
    )
M.start("liquidsoap")

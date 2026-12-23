#!/usr/bin/env python3
"""DRILL sound-parity — with the SAME source fed to both harbors, the two
mounts must be sonically interchangeable (switching between blocks must not
change the sound). Measures mean/max of both mounts over the same window."""

import sys, os, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import measure as M

pa, pb = M.push_harbor(18101), M.push_harbor(18103)
time.sleep(30)
ma = M.mount_capture("main.mp3", 12)
mb = M.mount_capture("backup.mp3", 12)
M.stop_push()
print(f"  /main   mean {ma[0]}  max {ma[1]}")
print(f"  /backup mean {mb[0]}  max {mb[1]}")
if ma[0] is None or mb[0] is None:
    print("VERDICT: capture failed on at least one mount")
    raise SystemExit(1)
d = abs(ma[0] - mb[0])
verdict = (
    "PASS - interchangeable for switching"
    if d <= 1.0
    else "FAIL - switchers will click/level-jump; compare hook chains/config"
)
print(f"VERDICT: parity delta {d:.1f} dB -> {verdict}")

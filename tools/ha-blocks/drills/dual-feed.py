#!/usr/bin/env python3
"""DRILL dual-feed — the DJ encoder pushes to BOTH blocks' harbors; kill
block A; a listener on /main should survive with ~no gap (fallback carries
to B, which already has the show)."""

import sys, os, time, subprocess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import measure as M

pa, pb = M.push_harbor(18101), M.push_harbor(18103)
print("waiting for both gates to climb...")
time.sleep(30)
la, _ = M.mount_capture("main.mp3", 8)
lb, _ = M.mount_capture("backup.mp3", 8)
print(f"  levels: /main {la}  /backup {lb} dBFS")
assert la and la > -50 and lb and lb > -50, "both blocks must carry the tone"

rec = "/tmp/dualfeed-listener.mp3"
cap = subprocess.Popen(
    [
        "ffmpeg",
        "-nostats",
        "-y",
        "-i",
        f"{M.ICECAST}/main.mp3",
        "-t",
        "60",
        "-c",
        "copy",
        rec,
    ],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
time.sleep(8)
M.kill_block("liquidsoap")
cap.wait()
M.stop_push()
r = subprocess.run(
    [
        "ffmpeg",
        "-nostats",
        "-i",
        rec,
        "-af",
        "silencedetect=noise=-45:d=0.4",
        "-f",
        "null",
        "-",
    ],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.PIPE,
    text=True,
).stderr
sils = [l for l in r.splitlines() if "silence_start" in l]
if not sils:
    print(
        "VERDICT: dual-feed + fallback: listener never heard silence through the kill"
    )
else:
    print(f"VERDICT: listener heard {len(sils)} silence run(s):")
    print("\n".join(sils[:3]))
M.start("liquidsoap")

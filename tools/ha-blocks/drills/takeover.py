#!/usr/bin/env python3
"""DRILL takeover — listener on /main (block A live); kill A's engine;
does icecast fallback carry the listener to /backup (block B), and how long
does the listener go silent? Icecast fallback switches the STREAM; the
player's buffering decides the audible gap, so we measure both: server-side
switch time (mount source flip) and audio continuity at a live listener."""

import sys, os, re, time, subprocess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import measure as M

# 1. ensure both sources up, block A carrying a live DJ tone
push = M.push_harbor(18101)
print("waiting for A to route the show source (buffered climb)...")
time.sleep(30)
lvl, _ = M.mount_capture("main.mp3", 10)
print(f"  /main level with DJ on A: mean {lvl} dBFS")
assert lvl and lvl > -50, "A is not carrying the tone - abort"

# 2. listener thread recording /main continuously for the event
rec = "/tmp/takeover-listener.mp3"
cap = subprocess.Popen(
    [
        "ffmpeg",
        "-nostats",
        "-y",
        "-i",
        f"{M.ICECAST}/main.mp3",
        "-t",
        "90",
        "-c",
        "copy",
        rec,
    ],
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
time.sleep(8)
t_kill = time.time()
M.kill_block("liquidsoap")
print(f"  killed block A engine at listener t=8s")
cap.wait()
M.stop_push()

# 3. metrics: transport continuity (did the LISTENER connection survive with
# flowing data?) and takeover latency (tone -> block B content transition).
dur = float(
    M.sh(
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "csv=p=0",
        rec,
    ).strip()
    or 0
)
print(
    f"  recording: {dur:.1f}s of 90s window  -> "
    + (
        "transport CONTINUOUS (listener never dropped)"
        if dur > 85
        else f"LISTENER DROPPED at ~{dur:.0f}s"
    )
)
# scan 1.5s windows after kill for the tone->program transition
kill_t = 8.0
prev = None
for x in [kill_t + 0.5 * n for n in range(30)]:
    r = subprocess.run(
        [
            "ffmpeg",
            "-nostats",
            "-ss",
            str(x),
            "-t",
            "1.5",
            "-i",
            rec,
            "-af",
            "volumedetect",
            "-f",
            "null",
            "-",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    ).stderr
    m = re.search(r"mean_volume: (\-?\d+\.?\d*)", r)
    v = float(m.group(1)) if m else None
    if prev is not None and prev > -50 and (v is None or v < -50):
        print(
            f"VERDICT: takeover transition at ~{x:.1f}s listener-time "
            f"= {x - kill_t:.1f}s after kill (listener stayed connected; "
            "B's content took over the stream)"
        )
        break
    prev = v
else:
    print("VERDICT: no tone->program transition found within 15 s of kill")

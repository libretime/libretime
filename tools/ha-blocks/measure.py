#!/usr/bin/env python3
"""ha-blocks measurement library: mount capture, harbor pushes, engine
kills, state reads. Every function returns numbers; drills print verdicts."""

import datetime as dt
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request

REPO = subprocess.run(
    ["git", "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE, text=True
).stdout.strip()
HB = os.path.join(REPO, "tools", "ha-blocks")
CF = [
    "-f",
    os.path.join(REPO, "docker-compose.yml"),
    "-f",
    os.path.join(HB, "compose.twins.yml"),
]
ENV = dict(
    os.environ,
    COMPOSE_PROJECT_NAME="hablocks",
    LIBRETIME_CONFIG_FILEPATH=os.path.join(HB, "configs", "block-a.yml"),
)
ICECAST = "http://localhost:18100"
API = "http://localhost:18180"
API_KEY = "hablocks_api_key_0000000000"
TONE = os.path.join(HB, "assets", "tone-18.mp3")  # generated on demand


def sh(*args, **kw):
    return subprocess.run(
        args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw
    ).stdout


def dc(*args):
    return sh("docker", "compose", *CF, *args, env=ENV, cwd=REPO)


def tone_asset():
    if not os.path.exists(TONE):
        os.makedirs(os.path.dirname(TONE), exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=1000:sample_rate=44100:duration=600",
                "-af",
                "volume=-18dB",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                TONE,
            ],
            check=True,
        )
    return TONE


def mount_capture(mount, seconds=12, ss=0.0):
    """mean/max dBFS of `seconds` of a live mount (volumedetect)."""
    r = subprocess.run(
        [
            "ffmpeg",
            "-nostats",
            "-ss",
            str(ss),
            "-t",
            str(seconds),
            "-i",
            f"{ICECAST}/{mount}",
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
    mean = re.search(r"mean_volume: (\-?\d+\.?\d*)", r)
    mx = re.search(r"max_volume: (\-?\d+\.?\d*)", r)
    return (float(mean.group(1)) if mean else None, float(mx.group(1)) if mx else None)


def wait_mount(mount, want="200", timeout=90):
    t0 = time.time()
    while time.time() - t0 < timeout:
        code = sh(
            "curl",
            "-s",
            "-m",
            "2",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            f"{ICECAST}/{mount}",
        ).strip()
        if code == want:
            return time.time() - t0
        time.sleep(1)
    return None


ENGINE = {18101: "hablocks-liquidsoap-1", 18103: "hablocks-liquidsoap-b-1"}
LIQ_IMAGE = sh(
    "docker", "inspect", "hablocks-liquidsoap-1", "--format", "{{.Image}}"
).strip()


def push_harbor(port, seconds=3600, user="main", pw="main"):
    """Field-proven encoder: liquidsoap's OWN output.icecast pushing a sine
    (mksafe'd — sine is fallible on 2.x) into a block's harbor. Runs in a
    one-shot container on the stack network, reaching the engine service on
    its internal 8001 (WSL2 host-network semantics are their own world)."""
    host = ENGINE[port]
    liq = (
        f'output.icecast(%mp3(stereo), id="hb", host="{host}", port=8001, '
        f'user="{user}", password="{pw}", mount="/main", '
        f"mksafe(sine(duration={float(seconds)})))"
    )
    name = f"hbpush-{host}"
    subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    return subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            name,
            "--network",
            "hablocks_default",
            LIQ_IMAGE or "ghcr.io/libretime/libretime-playout:latest",
            "liquidsoap",
            "-v",
            liq,
        ],
        capture_output=True,
    )


def stop_push():
    for h in ENGINE.values():
        subprocess.run(["docker", "rm", "-f", f"hbpush-{h}"], capture_output=True)


def kill_block(container, sig=signal.SIGKILL):
    t0 = time.time()
    sh("docker", "kill", "-s", str(int(sig)), f"hablocks-{container}-1")
    return t0


def start(container):
    sh("docker", "start", f"hablocks-{container}-1")


def stream_state():
    req = urllib.request.Request(f"{API}/api/v2/stream/state")
    req.add_header("Authorization", f"Api-Key {API_KEY}")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)
    except Exception as e:
        return {"error": str(e)}


def psql(sql):
    return sh(
        "docker",
        "exec",
        "hablocks-postgres-1",
        "psql",
        "-U",
        "libretime",
        "-d",
        "libretime",
        "-t",
        "-c",
        sql,
    ).strip()


def icecast_listener_count(mount):
    xml = sh(
        "curl", "-s", "-m", "4", "-u", "admin:hackme", f"{ICECAST}/admin/stats?mode=xml"
    )
    for m in re.finditer(r"<source.*?</source>", xml, re.S):
        if f"<mount>{mount}</mount>" in m.group(
            0
        ) or f"<mount>{mount}?</mount>" in m.group(0):
            mm = re.search(r"<listeners>(\d+)</listeners>", m.group(0))
            return int(mm.group(1)) if mm else 0
    return None


def utcnow():
    return dt.datetime.now(dt.timezone.utc)

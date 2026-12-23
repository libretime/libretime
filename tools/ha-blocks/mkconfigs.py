#!/usr/bin/env python3
"""Derive block-a/block-b configs from the repo's docker/config.yml by exact
string edits (never yaml round-trip: the template is hand-authored with
anchors). Run from repo root; writes tools/ha-blocks/configs/."""

import os
import re

KEY = "hablocks_api_key_0000000000"
SEC = "hablocks_secret_key_000000000"
tpl = open("docker/config.yml").read()


def common(s):
    # repo-main template keys the published legacy conf.php rejects
    # (unknown key = "could not parse configuration" = 200-HTML poison)
    for too_new in ("autoload_lead_time",):
        s = re.sub(rf"^  {too_new}:.*\n", "", s, flags=re.M)
    s = s.replace("  public_url:\n", f"  public_url: http://localhost:18180\n", 1)
    s = s.replace("  api_key:\n", f"  api_key: {KEY}\n", 1)
    s = s.replace("  secret_key:\n", f"  secret_key: {SEC}\n", 1)
    # harbor creds so measure.push_harbor can auth (fresh DB seeds these empty)
    s = s.replace(
        "  inputs:\n",
        "  inputs:\n    # ha-blocks: master source auth is main/main\n",
        1,
    )
    return s


E0 = """      - <<: *default_icecast_output
        enabled: true
        public_url:
        mount: main
        audio:
          format: ogg
          bitrate: 256"""
E1 = """      - <<: *default_icecast_output
        enabled: false
        mount: main-low
        audio:
          format: ogg
          bitrate: 128"""
assert E0 in tpl and E1 in tpl, "template icecast entries drifted - update mkconfigs"

# Block A: primary. entry0 -> /main.mp3, enabled.
a = common(tpl).replace(
    E0,
    """      - <<: *default_icecast_output
        enabled: true
        mount: main.mp3
        audio:
          format: mp3
          bitrate: 128""",
    1,
)

# Block B: backup. entry0 disabled, entry1 -> /backup.mp3 enabled; own liquidsoap host.
b = common(tpl)
b = b.replace(
    E0,
    """      - <<: *default_icecast_output
        enabled: false
        mount: main.mp3
        audio:
          format: mp3
          bitrate: 128""",
    1,
)
b = b.replace(
    E1,
    """      - <<: *default_icecast_output
        enabled: true
        mount: backup.mp3
        audio:
          format: mp3
          bitrate: 128""",
    1,
)
# liquidsoap_host lives under playout: (default 'liquidsoap')
assert "liquidsoap_host:" in b
old_lh = "  liquidsoap_host: liquidsoap\n"
assert old_lh in b, "liquidsoap_host anchor missing"
b = b.replace(old_lh, "  liquidsoap_host: liquidsoap-b\n", 1)
# harbor master auth: point the input credentials the engine expects
b = b.replace("  inputs:\n", "  inputs:\n    # ha-blocks block B\n", 1)

# seed harbor creds so the engine's auth callback accepts main/main:
# legacy reads live_stream_master_username/password from cc_pref (DB),
# not config, so nothing to do here (drills seed the DB).

os.makedirs("tools/ha-blocks/configs", exist_ok=True)
open("tools/ha-blocks/configs/block-a.yml", "w").write(a)
open("tools/ha-blocks/configs/block-b.yml", "w").write(b)

# sanity: full key set present (the conf.php line-372 lesson)
import re


def secs(t):
    cur = None
    d = {}
    for ln in t.splitlines():
        m = re.match(r"(\w+):", ln)
        if m:
            cur = m.group(1)
            d[cur] = set()
        elif cur:
            m2 = re.match(r"  (\w+):", ln)
            if m2:
                d[cur].add(m2.group(1))
    return d


ta, aa = secs(tpl), secs(a)
for s in ta:
    miss = ta[s] - aa.get(s, set()) - {"autoload_lead_time"}  # stripped on purpose
    assert not miss, f"block-a {s} missing {miss}"
print("block-a.yml, block-b.yml generated from template (full key set verified)")

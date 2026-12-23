#!/usr/bin/env python3
"""KLBI-LT Demo: a manufactured radio station for LibreTime.

Seeds a review/demo instance with a deterministic library (stub audio,
shaped from real-station statistics), shows, playlists, album-style
smart blocks, and runnable bug scenarios — so PRs can be demonstrated
by *configuring a station*, not by hand-driving a blank instance.

Everything here is generated locally: audio stubs by ffmpeg, metadata
from a fixed seed. No downloads, no external data, no station archives.

Typical use with the PR review harness:

    ./tools/demo-seed/demo_seed.py --url http://localhost:12800 \
        --user admin --password libretime all
    ./tools/demo-seed/demo_seed.py --url http://localhost:12800 \
        --user admin --password libretime --stack 3375 scenario repeat-filler-hang

Station operators with a real archive: see README.md ("Your own
library") — bulk_import is idempotent by md5 and this tool never needs
your audio, only the shapes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import random
import string
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

API = "/api/v2"
HERE = Path(__file__).resolve().parent
SEED = 20261207  # the station has been broadcasting since this moment, always

# ---------------------------------------------------------------- library spec
# Shape derived from a real (anonymized) community-station library:
# ~5% ids/jingles, ~55% 30s-4m music (album-oriented), ~22% 20-55m talk,
# ~5% long-form. Album-heavy smart-block usage mirrors the top criteria
# rows found in the wild (album is / genre is / limit items / repeat).

WORDS_A = [
    "Velvet",
    "Copper",
    "Paper",
    "Static",
    "Golden",
    "Hollow",
    "Northern",
    "Electric",
    "Marble",
    "Cedar",
    "Amber",
    "Distant",
    "Iron",
    "Silver",
    "Quiet",
    "Burning",
]
WORDS_B = [
    "Signal",
    "Harbor",
    "Machine",
    "Foxglove",
    "Assembly",
    "Lantern",
    "Orbit",
    "Postman",
    "Radio",
    "Tide",
    "Circuit",
    "Choir",
    "Bell",
    "Meadow",
    "Engine",
    "Archive",
]
GENRES = ["Rock", "Electronic", "Jazz", "Folk", "Ambient", "Hip Hop", "World"]
SHOW_COLORS = [
    "292E40",
    "5E7487",
    "643946",
    "795D3B",
    "215973",
    "3A4B2B",
    "9C4E5C",
    "4A3E6B",
    "768C3E",
    "A35E49",
    "86643D",
    "2E6B63",
]


def make_library() -> list[dict]:
    rnd = random.Random(SEED)
    files: list[dict] = []

    # station ids & jingles (the WCRS "under 30s" stratum)
    for i in range(6):
        files.append(
            {
                "title": f"KLBI Imaging {i + 1}",
                "artist": "KLBI Promos",
                "album": "Station IDs",
                "genre": "Promo",
                "track": i + 1,
                "duration": rnd.choice([3, 5, 8, 10, 12, 15]),
            }
        )

    # 12 albums x 5 tracks
    for a in range(12):
        artist = f"{rnd.choice(WORDS_A)} {rnd.choice(WORDS_B)}"
        album = f"{rnd.choice(WORDS_A)} {rnd.choice(WORDS_B)}"
        genre = GENRES[a % len(GENRES)]  # round-robin: every genre has candidates
        for t in range(5):
            files.append(
                {
                    "title": f"{album} Track {t + 1}",
                    "artist": artist,
                    "album": album,
                    "genre": genre,
                    "track": t + 1,
                    "duration": rnd.randint(105, 270),
                }
            )

    # talk shows / podcasts (20-55m)
    for i in range(18):
        topic = f"{rnd.choice(WORDS_A)} {rnd.choice(WORDS_B)}"
        files.append(
            {
                "title": f"{topic} - Episode {rnd.randint(10, 400)}",
                "artist": f"The {topic} Program",
                "album": topic,
                "genre": "Talk",
                "track": 1,
                "duration": rnd.randint(1200, 3300),
            }
        )

    # long-form specials
    for i in range(4):
        files.append(
            {
                "title": f"KLBI Symphony Broadcast {i + 1}",
                "artist": "KLBI Symphony",
                "album": "Symphony Broadcasts",
                "genre": "Classical",
                "track": i + 1,
                "duration": rnd.randint(3600, 5400),
            }
        )

    for idx, f in enumerate(files):
        f["filename"] = f"klbi-{idx + 1:03d}.mp3"
        f["freq"] = 432 + (idx * 37) % 448  # deterministic tone per file
    return files


# ------------------------------------------------------------------ REST bits
class Api:
    """v2 API client. Auth is plain HTTP Basic (SessionAuthentication and
    BasicAuthentication are the configured classes; the playout/analyzer
    system token is not applicable to interactive seeding)."""

    def __init__(self, url: str, user: str, password: str):
        self.url = url.rstrip("/")
        import base64

        self.token = base64.b64encode(f"{user}:{password}".encode()).decode()

    def _req(self, path: str, payload=None, method=None, raw=None, ctype=None):
        req = urllib.request.Request(
            self.url + path, method=method or ("POST" if payload or raw else "GET")
        )
        req.add_header("Authorization", f"Basic {self.token}")
        data = None
        if payload is not None:
            data = json.dumps(payload).encode()
            req.add_header("Content-Type", "application/json")
        elif raw is not None:
            data = raw
            req.add_header("Content-Type", ctype)
        if data is not None:
            req.add_header("Content-Length", str(len(data)))
        try:
            with urllib.request.urlopen(req, data, timeout=120) as resp:
                body = resp.read()
        except urllib.error.HTTPError as e:
            sys.exit(
                f"HTTP {e.code} on {method or ('POST' if payload or raw else 'GET')} {path}: {e.read().decode()[:300]}"
            )
        return (
            json.loads(body)
            if body and "json" in resp.headers.get("Content-Type", "")
            else None
        )

    def _post(self, path, payload):
        return self._req(path, payload) or {}

    def get(self, path):
        return self._req(path)

    def post(self, path, payload):
        return self._req(path, payload) or {}

    def upload_media(self, filename: str, blob: bytes, api_key: str):
        """POST /rest/media — the production ingest endpoint (what
        `libretime-api bulk_import` uses): Basic auth with the general.api_key
        from config.yml, multipart file part. Runs the real pipeline
        (storage + rabbitmq + analyzer), not a metadata shortcut."""
        import base64

        boundary = uuid.uuid4().hex
        parts = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                f'filename="{filename}"\r\nContent-Type: audio/mpeg\r\n\r\n'
            ).encode()
            + blob
            + f"\r\n--{boundary}--\r\n".encode()
        )
        req = urllib.request.Request(self.url + "/rest/media", method="POST")
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        req.add_header(
            "Authorization",
            "Basic " + base64.b64encode(f"{api_key}:".encode()).decode(),
        )
        req.add_header("Content-Length", str(len(parts)))
        try:
            with urllib.request.urlopen(req, parts, timeout=120) as resp:
                resp.read()
        except urllib.error.HTTPError as e:
            sys.exit(
                f"upload of {filename} failed: HTTP {e.code}: {e.read().decode()[:200]}"
            )


# ------------------------------------------------------------------- commands
def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def api_all(api, path):
    """paginate a list endpoint fully"""
    from urllib.parse import urlsplit

    out, url = [], path
    while url:
        page = api.get(url)
        if isinstance(page, list):
            return page
        out += page.get("results", [])
        nxt = page.get("next")
        url = (
            urlsplit(nxt).path
            + ("?" + urlsplit(nxt).query if nxt and "?" in nxt else "")
            if nxt
            else None
        )
    return out


def cmd_gen(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    lib = make_library()[: args.limit]
    manifest = []
    for f in lib:
        target = out / f["filename"]
        if target.exists():
            manifest.append(f | {"path": str(target)})
            continue
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={f['freq']}:duration={f['duration']}",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "48k" if f["duration"] < 600 else "24k",
            "-metadata",
            f"title={f['title']}",
            "-metadata",
            f"artist={f['artist']}",
            "-metadata",
            f"album={f['album']}",
            "-metadata",
            f"genre={f['genre']}",
            "-metadata",
            f"track={f['track']}",
            "-metadata",
            "album_artist=KLBI Demo Library",
            str(target),
        ]
        if subprocess.run(cmd, capture_output=True, text=True).returncode != 0:
            sys.exit(
                "ffmpeg failed — install ffmpeg or use --container <analyzer> (see README)"
            )
        manifest.append(f | {"path": str(target)})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"generated {len(manifest)} stub files -> {out}")


def cmd_upload(args):
    api = Api(args.url, args.user, args.password)
    manifest = json.loads(Path(args.out, "manifest.json").read_text())[: args.limit]
    # idempotency source of truth #1: what WE recorded uploading (manifest)
    ids_path = Path(args.out, "uploaded_ids.json")
    uploaded = json.loads(ids_path.read_text()) if ids_path.exists() else {}
    # source of truth #2: what the SERVER has (self-healing reconciliation —
    # this also adopts files uploaded by interrupted runs)
    rows = api_all(api, f"{API}/files")
    server_stems = {}
    for r in rows:
        base = (r.get("filepath") or "").rsplit("/", 1)[-1]
        if base:
            server_stems.setdefault(base.split("_")[0].rsplit(".", 1)[0], r["id"])
    # a virgin server with a rich local map means the stack was wiped
    # (pr clean / rebuilt volumes): local records are history, not truth
    if not rows and uploaded:
        print("server holds no files - discarding stale local upload state")
        uploaded = {}
    for f in manifest:
        stem = f["filename"].rsplit(".", 1)[0]
        if stem in server_stems:
            uploaded[stem] = server_stems[stem]
    todo = [f for f in manifest if f["filename"].rsplit(".", 1)[0] not in uploaded]
    for f in todo:
        try:
            api.upload_media(f["filename"], Path(f["path"]).read_bytes(), args.api_key)
            uploaded[f["filename"].rsplit(".", 1)[0]] = -1  # id resolved at poll
        except SystemExit as e:  # upload_media exits on HTTPError
            msg = str(e)
            if "400" in msg and f["filename"].rsplit(".", 1)[0] in server_stems:
                uploaded[f["filename"].rsplit(".", 1)[0]] = server_stems[
                    f["filename"].rsplit(".", 1)[0]
                ]
                print(
                    f"  adopted existing row for {f['filename']} (interrupted-run leftover)"
                )
            else:
                raise
    ids_path.write_text(json.dumps(uploaded, indent=1))
    print(
        f"uploaded {len(todo)} new files via /rest/media "
        f"({len(manifest) - len(todo)} already present), waiting for analyzer..."
    )
    expected = len(manifest)
    deadline = time.time() + args.wait
    done = -1
    while time.time() < deadline:
        mine = [
            r
            for r in api_all(api, f"{API}/files")
            if "klbi-" in (r.get("filepath") or "")
        ]
        done = sum(1 for r in mine if r.get("import_status") == 0)  # SUCCESS = 0
        if done >= expected:
            break
        time.sleep(5)
    if done < expected:
        print(f"WARNING: only {done}/{expected} analyzed after {args.wait}s")
    print(f"library ready: {done} files analyzed")


# ---------------------------------------------------------------- 24/7 grid
# Weekly template: (day, start_h, end_h, show, genre, blocks, kind)
# kind: auto = smart-block autoplaylist; static = fixed playlist seeded once
# blocks: names referencing BLOCK_SPECS below.


def _weekly_template():
    T = []
    overnight = [("KLBI-LT Overnight Airwaves", "Ambient", ["ambient"], "auto")]
    weekdays = [
        (0, 6, "KLBI-LT Overnight Airwaves", "Ambient", ["ambient"], "auto"),
        (6, 9, "KLBI-LT Morning Edition", "Various", ["liners", "folk"], "auto"),
        (9, 12, "The Long Read", "Talk", ["talk"], "auto"),
        (12, 15, "KLBI-LT Midday Mix", "Rock", ["rock_depth"], "auto"),
        (15, 18, "KLBI-LT Afternoon Drive", "Electronic", ["electronic"], "auto"),
        (18, 20, "KLBI-LT Community Hour", "Various", ["world"], "auto"),
        (20, 22, "Night Rotation", "Rock", ["rock_depth"], "auto"),
        (22, 24, "KLBI-LT Late Signal", "Electronic", ["electronic"], "auto"),
    ]
    for d in range(5):
        for h1, h2, name, genre, blocks, kind in weekdays:
            T.append((d, h1, h2, name, genre, blocks, kind))
    sat = [
        (0, 3, "Symphony Sunday Late", "Classical", ["classical"], "auto"),
        (3, 6, "KLBI-LT Overnight Airwaves", "Ambient", ["ambient"], "auto"),
        (6, 10, "KLBI-LT Weekend Wakeup", "Jazz", ["jazz"], "auto"),
        (10, 14, "The Long Saturday Read", "Talk", ["talk"], "auto"),
        (14, 18, "Record Row", "Rock", ["rock_depth"], "auto"),
        (18, 22, "Saturday Night Rotation", "Hip Hop", ["hiphop"], "auto"),
        (22, 24, "KLBI-LT Late Signal", "Electronic", ["electronic"], "auto"),
    ]
    for h1, h2, name, genre, blocks, kind in sat:
        T.append((5, h1, h2, name, genre, blocks, kind))
    sun = [
        (0, 3, "Symphony Sunday Late", "Classical", ["classical"], "auto"),
        (3, 6, "KLBI-LT Overnight Airwaves", "Ambient", ["ambient"], "auto"),
        (6, 10, "KLBI-LT Sunday Slow Burn", "Folk", ["folk"], "auto"),
        (10, 13, "KLBI-LT World Sunday", "World", ["world"], "auto"),
        (13, 17, "The Long Read", "Talk", ["talk"], "auto"),
        (17, 21, "KLBI-LT Sunday Night Jazz", "Jazz", ["jazz"], "auto"),
        (21, 24, "KLBI-LT Late Signal", "Electronic", ["electronic"], "auto"),
    ]
    for h1, h2, name, genre, blocks, kind in sun:
        T.append((6, h1, h2, name, genre, blocks, kind))
    # SCN: Maintenance Window is deliberately NOT in the weekly grid: an
    # armed instance inside the lead window deadlocks every legacy
    # piggyback request (that is the bug) and would make the whole UI
    # unusable between demos. cmd_station creates the show, the scenario
    # arms and disarms it explicitly.
    return T


def cmd_station(args):
    from datetime import datetime, timedelta

    api = Api(args.url, args.user, args.password)
    anchor = grid_anchor()
    template = _weekly_template()

    existing = api_all(api, f"{API}/shows")
    by_name = {r["name"]: r["id"] for r in existing}

    def show(name, genre):
        if name in by_name:
            return by_name[name]
        # legacy show builder JS chokes on a null background_color, and the
        # v2 API stores whatever it is given -- assign palette hexes ourselves
        sid = api.post(
            f"{API}/shows",
            {
                "name": name,
                "genre": genre,
                "description": f"KLBI-LT format block ({genre})",
                "background_color": SHOW_COLORS[len(by_name) % len(SHOW_COLORS)],
                "linked": False,
                "linkable": True,
                "auto_playlist_enabled": False,
                "auto_playlist_repeat": False,
                "override_intro_playlist": False,
                "override_outro_playlist": False,
            },
        )["id"]
        by_name[name] = sid
        return sid

    created_shows = {name: show(name, genre) for _, _, _, name, genre, _, _ in template}

    # weekly pattern rows (cc_show_days): the legacy add/edit-show form and
    # instance regeneration read these; v2 show POST alone leaves shows that
    # 500 the edit dialog (getFirstCcShowDay()[0] on an empty relation)
    day_rows = {}
    for day, h1, h2, name, genre, blocks, kind in template:
        sid = created_shows.get(name)
        if sid:
            day_rows[(sid, day, h1)] = h2
    have_days = {
        (d["show"], d["week_day"], str(d["start_time"])[:5])
        for d in api_all(api, f"{API}/show-days")
    }
    for (sid, day, h1), h2 in sorted(day_rows.items()):
        if (sid, day, f"{h1:02d}:00") in have_days:
            continue
        api.post(
            f"{API}/show-days",
            {
                "show": sid,
                "week_day": day,
                "repeat_kind": 0,
                "start_time": f"{h1:02d}:00:00",
                "duration": f"{h2 - h1:02d}:00:00",
                "first_show_on": str((anchor + timedelta(days=day)).date()),
                "timezone": "UTC",
                "record_enabled": 0,
            },
        )

    # let the platform build the calendar itself: clearing the population
    # horizon makes the next task pass generate instances from cc_show_days
    # all the way out (same code path a long-running station uses)
    subprocess.run(
        [
            "docker",
            "exec",
            args.pg,
            "psql",
            "-U",
            "libretime",
            "-d",
            "libretime",
            "-c",
            "DELETE FROM cc_pref WHERE keystr IN ('shows_populated_until','autoPlaylistPollLock','task_manager_lock','autoplaylist_poll_lock')",
            "-c",
            # next_pop_date is the generation cursor: rewind it only on a
            # stack whose instances were wiped, never on a live calendar
            "UPDATE cc_show_days SET next_pop_date = first_show "
            "WHERE NOT EXISTS (SELECT 1 FROM cc_show_instances LIMIT 1)",
        ],
        check=True,
    )
    subprocess.run(
        [
            "docker",
            "cp",
            str(HERE / "trigger.php"),
            f"{args.container}:/tmp/trigger.php",
        ],
        check=True,
    )
    subprocess.run(
        ["docker", "exec", args.container, "timeout", "120", "php", "/tmp/trigger.php"],
        capture_output=True,
        text=True,
    )

    # demo webstream row (direct SQL: v2 POST currently 500s, creator unwired)
    try:
        subprocess.run(
            [
                "docker",
                "exec",
                args.pg,
                "psql",
                "-U",
                "libretime",
                "-d",
                "libretime",
                "-c",
                "INSERT INTO cc_playlist (name, creator_id, mtime, utime, length) "
                "SELECT 'KLBI-LT Relay (demo)', 1, now(), now(), '01:00:00' "
                "WHERE NOT EXISTS (SELECT 1 FROM cc_playlist WHERE name = 'KLBI-LT Relay (demo)')",
            ],
            check=True,
            capture_output=True,
        )
    except subprocess.CalledProcessError:
        pass

    ids = dict(created_shows)
    ids["hang"] = show(
        "SCN: Maintenance Window", "Test"
    )  # show only, never scheduled by default
    Path(args.out).mkdir(parents=True, exist_ok=True)
    Path(args.out, "station_ids.json").write_text(json.dumps(ids, indent=1))
    Path(args.out, "station_template.json").write_text(json.dumps(template))
    n_inst = len(api_all(api, f"{API}/show-instances"))
    print(
        f"station: {len(ids)} shows; horizon reset -> platform generated {n_inst} instances"
    )


BLOCK_SPECS = {
    # slug: [name, criteria rows, sort, limit value, limit unit, repeat, overflow]
    "ambient": [
        "KLBI: Overnight Ambient",
        [("genre", "is", "Ambient"), ("length", "is less than", "00:25:00")],
        "random",
        "6",
        "hours",
        "1",
        "1",
    ],
    "liners": [
        "KLBI: Hour Liners",
        [("genre", "is", "Promo")],
        "random",
        "3",
        "items",
        "0",
        "0",
    ],
    "folk": [
        "KLBI: Folk Mix",
        [("genre", "is", "Folk")],
        "random",
        "10",
        "items",
        "1",
        "1",
    ],
    "talk": [
        "KLBI: Long Form Talk",
        [("genre", "is", "Talk"), ("length", "is greater than", "00:12:00")],
        "oldest",
        "8",
        "items",
        "0",
        "1",
    ],
    "rock_depth": [
        "KLBI: Rock Album Depth",
        [("genre", "is", "Rock")],
        "random",
        "25",
        "items",
        "0",
        "0",
    ],
    "electronic": [
        "KLBI: Electronic Signals",
        [("genre", "is", "Electronic")],
        "random",
        "12",
        "items",
        "1",
        "1",
    ],
    "world": [
        "KLBI: World Window",
        [("genre", "is", "World")],
        "newest",
        "10",
        "items",
        "0",
        "1",
    ],
    "jazz": [
        "KLBI: Jazz Corner",
        [("genre", "is", "Jazz")],
        "random",
        "12",
        "items",
        "1",
        "1",
    ],
    "classical": [
        "KLBI: Symphony Selections",
        [("genre", "is", "Classical")],
        "oldest",
        "8",
        "items",
        "1",
        "1",
    ],
    "hiphop": [
        "KLBI: Beat Street",
        [("genre", "is", "Hip Hop")],
        "random",
        "12",
        "items",
        "1",
        "1",
    ],
    # time limit + repeat + no overflow over a tiny candidate pool: the
    # exact shape that deadlocks fills pre-#3424 (scenario demonstrates)
    "scn_hang": [
        "SCN: Hang Demo (repeat, no overflow)",
        [("track_title", "contains", "KLBI Imaging 1")],
        "oldest",
        "2",
        "minutes",
        "1",
        "0",
    ],
}


def criteria_payload(slug):
    name, rows, sort, lv, lu, rep, ovf = BLOCK_SPECS[slug]
    crit = [
        {"name": "sp_type", "value": "0"},
        {"name": "sp_limit_value", "value": lv},
        {"name": "sp_limit_options", "value": lu},
        {"name": "sp_sort_options", "value": sort},
        {"name": "sp_repeat_tracks", "value": rep},
        {"name": "sp_overflow_tracks", "value": ovf},
    ]
    for i, (field, mod, val) in enumerate(rows):
        crit += [
            {"name": f"sp_criteria_field_0_{i}", "value": field},
            {"name": f"sp_criteria_modifier_0_{i}", "value": mod},
            {"name": f"sp_criteria_value_0_{i}", "value": val},
        ]
    return crit


def cmd_blocks(args):
    """Create smart blocks / per-show playlists / autoplaylists via the legacy
    models (in-container), so criteria rows are byte-identical to UI output."""
    tpl = json.loads(Path(args.out, "station_template.json").read_text())
    used = sorted({slug for row in tpl for slug in row[5]} | {"scn_hang"})
    spec = [
        {
            "name": BLOCK_SPECS[slug][0],
            "purpose": slug,
            "criteria": criteria_payload(slug),
        }
        for slug in used
    ]
    show_blocks = {}
    for row in tpl:
        show_blocks.setdefault(row[3], row[5])
    show_blocks.setdefault("SCN: Maintenance Window", ["scn_hang"])
    here = Path(__file__).resolve().parent
    for fname, obj in (("blocks_spec.json", spec), ("show_blocks.json", show_blocks)):
        Path(args.out, fname).write_text(json.dumps(obj, indent=1))
    for f in (
        str(HERE / "blocks_seed.php"),
        str(Path(args.out, "blocks_spec.json")),
        str(Path(args.out, "show_blocks.json")),
        str(Path(args.out, "station_ids.json")),
    ):
        run(["docker", "cp", f, f"{args.container}:/tmp/"])
    r = subprocess.run(
        ["docker", "exec", args.container, "php", "/tmp/blocks_seed.php"],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        sys.exit("blocks_seed.php failed: " + (r.stderr or r.stdout)[-800:])
    # criteria rows exist now; the platform resolves them into contents ONLY
    # on a UI click - do the click here (see fill_blocks.php header)
    subprocess.run(
        [
            "docker",
            "cp",
            str(HERE / "fill_blocks.php"),
            f"{args.container}:/tmp/fill_blocks.php",
        ],
        check=True,
    )
    rf = subprocess.run(
        [
            "docker",
            "exec",
            args.container,
            "timeout",
            "180",
            "php",
            "/tmp/fill_blocks.php",
        ],
        capture_output=True,
        text=True,
    )
    filled = sum(
        1
        for ln in rf.stdout.splitlines()
        if "filled with" in ln and " 0 items" not in ln
    )
    print(f"smartblocks materialized: {filled} blocks with media")
    created = json.loads(r.stdout[r.stdout.index("{") :])
    # playlist -> block membership via the v2 API (serializer owns the
    # kind/offset semantics)
    api = Api(args.url, args.user, args.password)
    have = api_all(api, f"{API}/playlist-contents")
    seen = {(h["playlist"], h["block"]) for h in have}
    added = 0
    for showname, slugs in show_blocks.items():
        pl = created["playlists"].get(showname)
        if pl is None:
            continue
        for pos, slug in enumerate(slugs):
            blk = created["blocks"][slug]
            if (pl, blk) in seen:
                continue
            api.post(
                f"{API}/playlist-contents",
                {"playlist": pl, "block": blk, "kind": 2, "offset": pos},
            )
            added += 1
    print(
        f"blocks: {len(created['blocks'])}, playlists: "
        f"{len(created['playlists'])}, contents added: {added}"
    )


def cmd_build(args):
    """Fill EVERY live-or-future instance from the (now materialized) blocks.

    Runs last on purpose: instances only exist after the station phase's API
    requests trip the legacy populate hook, and the blocks only have contents
    after the blocks phase. The platform itself fills just the
    autoload_lead_time window; a one-shot seeder must not wait days for each
    window to roll around (see build_all.php header)."""
    subprocess.run(
        [
            "docker",
            "cp",
            str(HERE / "build_all.php"),
            f"{args.container}:/tmp/build_all.php",
        ],
        check=True,
    )
    rb = subprocess.run(
        [
            "docker",
            "exec",
            args.container,
            "timeout",
            "300",
            "php",
            "/tmp/build_all.php",
        ],
        capture_output=True,
        text=True,
    )
    for ln in rb.stdout.splitlines():
        if "instances built" in ln:
            print(ln)
    if "instances built: 0" in rb.stdout:
        sys.exit(
            "build: nothing to fill - no unbuilt live-or-future instances? "
            "(station/blocks phase must run first)"
        )


def cmd_ltime(args):
    """Deterministic 'on-air history': last-played stamps spread over 90 days,
    ~30% never played. md5-based, so it is stable across reruns."""
    subprocess.run(
        [
            "docker",
            "exec",
            args.pg,
            "psql",
            "-U",
            "libretime",
            "-d",
            "libretime",
            "-c",
            "UPDATE cc_files SET lptime = NULL",
        ],
        check=True,
    )
    subprocess.run(
        [
            "docker",
            "exec",
            args.pg,
            "psql",
            "-U",
            "libretime",
            "-d",
            "libretime",
            "-c",
            "UPDATE cc_files SET lptime = now() - ((abs(hashtext(name)) % 90)) * interval '1 day' "
            "WHERE name LIKE 'klbi-%' AND abs(hashtext(name || 'x')) % 10 >= 3",
        ],
        check=True,
    )
    print("last-played stamps spread across 90 days")


def cmd_verify(args):
    """Machine-verify what the README claims: full 24/7 grid, no overlaps,
    single branding, scenario show present and (unless armed) unscheduled."""
    api = Api(args.url, args.user, args.password)
    from datetime import datetime, timedelta
    from collections import defaultdict

    insts = api_all(api, f"{API}/show-instances")
    grid = defaultdict(list)
    for r in insts:
        st = datetime.strptime(
            str(r["starts_at"])[:13].replace("T", " "), "%Y-%m-%d %H"
        )
        en = datetime.strptime(str(r["ends_at"])[:13].replace("T", " "), "%Y-%m-%d %H")
        t = st
        while t < en:
            grid[t.strftime("%Y-%m-%d %H")] += [r["show"]]
            t += timedelta(hours=1)
    if not grid:
        sys.exit("verify: NO INSTANCES — run station first")
    lo = datetime.strptime(min(grid), "%Y-%m-%d %H")
    hi = datetime.strptime(max(grid), "%Y-%m-%d %H")
    gaps = overlaps = hours = 0
    d = lo
    while d < hi:
        n = len(grid.get(d.strftime("%Y-%m-%d %H"), []))
        gaps += n == 0
        overlaps += n > 1
        hours += 1
        d += timedelta(hours=1)
    tpl = json.loads(Path(args.out, "station_template.json").read_text())
    expected = {row[3] for row in tpl} | {"SCN: Maintenance Window"}
    shows = api_all(api, f"{API}/shows")
    strays = sorted({s["name"] for s in shows} - expected)
    files = api_all(api, "/api/v2/files")

    def ftype(f):
        ft = f.get("ftype")
        return (ft.get("name", "") if isinstance(ft, dict) else str(ft or "")).lower()

    badmedia = sum(
        1
        for f in files
        if "klbi-" not in str(f.get("filepath", ""))
        and ftype(f) not in ("webstream", "playlist")
    )
    scn = [
        i
        for i in insts
        if i["show"]
        == json.loads(Path(args.out, "station_ids.json").read_text())["hang"]
    ]
    print(f"grid {lo} -> {hi}: {hours} hours | gaps {gaps} | overlaps {overlaps}")
    print(f"shows: {len(shows)} | foreign-named: {strays or 'none'}")
    print(f"media rows not KLBI-titled (excl. webstreams): {badmedia}")
    print(
        f"scenario instances scheduled: {len(scn)} (0 = disarmed, safe)"
        if scn
        else "scenario show armed? no instances — disarmed"
    )
    # every genre referenced by a block spec must have files — a block with
    # zero candidates silently builds empty shows
    wanted = sorted(
        {v for _, rows, *_ in BLOCK_SPECS.values() for k, _, v in rows if k == "genre"}
    )
    out = subprocess.run(
        [
            "docker",
            "exec",
            args.pg,
            "psql",
            "-U",
            "libretime",
            "-d",
            "libretime",
            "-tAc",
            "SELECT genre || '=' || count(*) FROM cc_files GROUP BY genre",
        ],
        capture_output=True,
        text=True,
    )
    have = dict(
        (l.split("=")[0], int(l.split("=")[1]))
        for l in out.stdout.strip().splitlines()
        if "=" in l
    )
    empty = [g for g in wanted if have.get(g, 0) == 0]
    if empty:
        sys.exit(f"verify: FAIL — blocks reference genres with no files: {empty}")
    if gaps or overlaps:
        sys.exit("verify: FAIL — schedule has holes/overlaps")


def cmd_scenario(args):
    if args.name != "repeat-filler-hang":
        sys.exit(f"unknown scenario: {args.name} (available: repeat-filler-hang)")
    ids = json.loads(Path(args.out, "station_ids.json").read_text())
    if "disarm" in args.args:
        subprocess.run(
            [
                "docker",
                "exec",
                args.pg,
                "psql",
                "-U",
                "libretime",
                "-d",
                "libretime",
                "-c",
                "DELETE FROM cc_show_instances WHERE show_id = " + str(ids["hang"]),
                "-c",
                "DELETE FROM cc_pref WHERE keystr IN ('autoPlaylistPollLock','task_manager_lock','autoplaylist_poll_lock')",
            ],
            check=True,
            capture_output=True,
        )
        print(
            "[scenario] disarmed: armed instance removed, locks cleared. "
            "Restart legacy if a worker is still mid-hang: docker restart <legacy-container>"
        )
        return
    from datetime import datetime, timedelta

    start = datetime.utcnow() + timedelta(minutes=30)  # cc_show_instances is naive UTC
    # reposition the Hang Demo show instance to start inside the autoload
    # window (state-based selector: instance must be future + unbuilt + <= lead)
    subprocess.run(
        [
            "docker",
            "exec",
            args.pg,
            "psql",
            "-U",
            "libretime",
            "-d",
            "libretime",
            "-c",
            "DELETE FROM cc_show_instances WHERE show_id = " + str(ids["hang"]),
            "-c",
            "INSERT INTO cc_show_instances (starts, ends, show_id, time_filled, record, rebroadcast, "
            "modified_instance, autoplaylist_built, created, description)"
            f"VALUES ('{start:%Y-%m-%d %H:%M:%S}', '{start + timedelta(minutes=60):%Y-%m-%d %H:%M:%S}', "
            f"{ids['hang']}, '00:00:00', 0, 0, false, false, now()::timestamp, 'KLBI-LT scenario')",
        ],
        check=True,
    )
    subprocess.run(
        [
            "docker",
            "exec",
            args.pg,
            "psql",
            "-U",
            "libretime",
            "-d",
            "libretime",
            "-c",
            "DELETE FROM cc_pref WHERE keystr IN ('autoPlaylistPollLock', 'task_manager_lock', 'autoplaylist_poll_lock')",
        ],
        check=True,
    )
    subprocess.run(
        [
            "docker",
            "cp",
            str(HERE / "trigger.php"),
            f"{args.container}:/tmp/trigger.php",
        ],
        check=True,
    )
    print(f"[scenario] 'Hang Demo' instance starts {start:%H:%M}; poll lock cleared.")
    print(
        "[scenario] running a populate pass now (timeout 25s)... "
        "while armed, legacy UI requests may spin — that IS the bug.)"
    )
    r = subprocess.run(
        ["docker", "exec", args.container, "timeout", "25", "php", "/tmp/trigger.php"],
        capture_output=True,
        text=True,
    )
    if r.returncode == 124:
        print("[scenario] TIMEOUT — populate hung. This IS the bug (pre-fix behavior).")
        print(
            "[scenario] disarm when done: demo_seed.py scenario repeat-filler-hang disarm"
        )
        print(
            "[scenario] apply the fix branch, restart legacy, re-run: completes in ms."
        )
    elif r.returncode == 0:
        print("[scenario] " + r.stdout.strip())
        n = subprocess.run(
            [
                "docker",
                "exec",
                args.pg,
                "psql",
                "-U",
                "libretime",
                "-d",
                "libretime",
                "-tAc",
                f"select count(*) from cc_schedule s join cc_show_instances i on s.instance_id=i.id"
                f" where i.show_id={ids['hang']}",
            ],
            capture_output=True,
            text=True,
        ).stdout.strip()
        print(
            f"[scenario] populate completed; instance has {n} scheduled items — "
            "the feature still fills, and the loop EXITS where the old code spun forever."
        )
    else:
        sys.exit("trigger failed: " + (r.stderr or r.stdout)[-300:])


def cmd_reset(args):
    print(
        "reset: re-run setup with a fresh stack (pr down -v / up) — seeds are deterministic, "
        "in-place reset is intentionally out of scope for v1"
    )


def grid_anchor():
    """Anchor the weekly grid at TODAY 00:00 UTC - the container's own clock.

    A future anchor (this used to be next Monday, in HOST-local time) makes
    a station that is scheduled 24/7 play silence until the pattern
    starts: a station-shaped hole, sized by what day it runs on. Any date
    anchor works for the grid itself (the seven day-offsets travel with it,
    so the weekday mapping stays self-consistent); only "anchor <= now"
    makes the demo audible the moment seeding finishes."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--url", default="http://localhost:12800")
    p.add_argument("--user", default="admin")
    p.add_argument("--password", default="libretime")
    p.add_argument(
        "--api-key",
        default="some_secret_api_key",
        help="general.api_key from the stack config",
    )
    p.add_argument("--out", default="/tmp/klbi-demo")
    p.add_argument("--limit", type=int, default=200)
    p.add_argument("--weeks", type=int, default=2)
    p.add_argument("--wait", type=int, default=240)
    p.add_argument(
        "--container",
        default="lr-pr-3375-legacy-1",
        help="legacy container for block creation",
    )
    p.add_argument(
        "--php", default="lr-pr-3375-api-1", help="api container (Proseed/PHP seeding)"
    )
    p.add_argument(
        "--pg", default="lr-pr-3375-postgres-1", help="postgres container for seed SQL"
    )
    p.add_argument(
        "command",
        choices=[
            "gen",
            "upload",
            "station",
            "blocks",
            "ltime",
            "verify",
            "scenario",
            "all",
            "build",
            "reset",
        ],
    )
    p.add_argument("args", nargs="*")
    a = p.parse_args()
    a.name = a.args[0] if a.args else "repeat-filler-hang"
    {
        "gen": cmd_gen,
        "upload": cmd_upload,
        "station": cmd_station,
        "blocks": cmd_blocks,
        "ltime": cmd_ltime,
        "reset": cmd_reset,
        "verify": cmd_verify,
        "scenario": cmd_scenario,
        "all": lambda a: [
            c(a)
            for c in (
                cmd_gen,
                cmd_upload,
                cmd_station,
                cmd_blocks,
                cmd_build,
                cmd_ltime,
            )
        ],
    }[a.command](a)


if __name__ == "__main__":
    main()

# ha-blocks — run two playouts side by side, and MEASURE the difference

A "play block" is the pair that puts the schedule on air: one playout
scheduler + one liquidsoap engine. This harness runs two of them (A and
B) against one database and one icecast, with the one twist that is the
whole point:

**each block can run different code.** `hb up --src-a ../libretime-pr-123`
mounts that branch's playout code into block A only (or just run
`tools/pr-review/pr ab 123`, which wires that up for a fetched PR).
Same shows, same DB, same listener chain — only the code differs. So a
claim about a playout change ("takeover is seamless", "loudness
parity", "it rejoins at the right position") becomes a measurement
between two live outputs instead of an argument about logs.

Listeners sit on icecast `/main.mp3`; if block A's source dies, icecast
falls back to `/backup.mp3` (block B). The drills capture that listener
stream and level-scan it with ffmpeg — verdicts are audio, not log
scrapes:

| drill | what it does | what it proves |
|---|---|---|
| sound-parity | pushes the same reference tone into both blocks' harbor, captures both mounts | the two blocks are acoustically interchangeable (Δ dBFS over whole mounts) — the precondition for ever switching between them |
| takeover | one DJ feeds block A, then A is killed with -9 mid-air | the listener is never dropped and audio resumes from B: measures switch latency + transport continuity |
| dual-feed | the same DJ output feeds BOTH blocks (the zero-loss industry pattern), A is killed with -9 | the listener notices nothing: expected gap 0 s, contrast is the single-feed takeover number |
| stale-light | hard-kills A, then polls the UI's source status | the "on air" light lies: status is a plain preference scalar flipped only by graceful disconnect (measured: wrong for >120 s, unbounded) |
| bookkeeping | registers both services, diffs database rows | bookkeeping is instance-blind: both daemons collide into ONE registration row (last writer wins) |

## quick start
```
tools/ha-blocks/hb up                      # both blocks on published images
tools/ha-blocks/hb up --src-a ../libretime-live-gate   # block A runs OUR branch
tools/ha-blocks/hb status                  # mounts / stream-state / row counts
tools/ha-blocks/hb drill sound-parity      # A vs B mounts, same source
tools/ha-blocks/hb drill takeover          # kill -9 A; listener continuity+latency
tools/ha-blocks/hb drill dual-feed         # DJ on both; kill A; expect zero gap
tools/ha-blocks/hb drill stale-light       # kill A hard; UI lie duration
tools/ha-blocks/hb drill bookkeeping       # row-count deltas per instance
tools/ha-blocks/hb down
```
Host window: nginx 18180, icecast 18100, harbor A 18101/18102, B 18103/18104.
Harbor auth in this testbed: user `main`, password `main` (hb up seeds the
cc_pref rows a fresh DB lacks — see "field notes").

## results (measured 2026-12-22, published images + branch fix/playout-live-input-readiness)

| drill | verdict | number |
|---|---|---|
| sound-parity | PASS — blocks acoustically interchangeable | Δ mean **0.0 dB** (-3.9 vs -3.9) |
| takeover (single-feed DJ) | listener NEVER dropped; stream carried to B's programme | **4.5 s** after kill-9; transport continuous 90/90 s |
| dual-feed | listener heard zero silence through a kill-9 | gap **~0 s**, 60/60 s transport |
| stale-light | UI keeps claiming `input_main_connected:true` after a hard kill | **>120 s, unbounded** (cc_pref scalar is written only by on_disconnect) |
| bookkeeping | service registration: both daemons share ONE row (collision confirmed, last-writer-wins) | rows: **1**, not 2 |

The single-feed vs dual-feed contrast (4.5 s of carried silence vs 0 s) is
the quantized version of the HA docs' missing sentence, and the stale-light
result is the evidence for upstream issue "per-block source status" (the
cc_pref scalars assume exactly one engine — ls_script writes them).

## field notes (bugs this harness walked into — each is real)
* **Template/image version skew poisons auth**: main's docker/config.yml has
  keys the published legacy conf.php rejects (`autoload_lead_time`) →
  `could not parse configuration` returned as **HTTP 200 HTML** →
  `libretime-playout-notify live-auth` crashes on `.json()` → harbor rejects
  EVERY DJ with "auth failed". mkconfigs.py strips known-new keys.
  (Same failure family as the `source: program` config-key doctrine.)
* **Fresh DBs lack `live_stream_master_username/password` + `auto_switch`**:
  harbor auth fails / live lane never opens. `hb up` seeds them; upstream
  seeding issue to be filed.
* `output.icecast` on 2.1.3: no `restart=` arg, `sine()` is fallible
  (needs `mksafe`), ffmpeg's own mp3 push mux is rejected by harbor —
  the only reliable field encoder IS liquidsoap (harbor-vm-test/push.sh).
* 500-on-non-ASCII-Authorization-header (`compare_digest` TypeError) → file
  separately: garbage unauthenticated headers must 401, not 500.

## todo (next pass)
* `seed.py`: upload+playlist+show+instance via API -> scheduled items land
  BOTH blocks -> decisive history-row multiplier measurement.
* `drills/cold-rejoin.py`: restart block B mid-show ± our #3406 branch ->
  rejoin position delta = the PR's acceptance table.
* silence-switch drill with tools/silence-watcher (policy+hysteresis).

Pair with `tools/pr-review/pr` (single-PR stack); `pr ab <num>`
brings this rig up with a PR as block A.

---
title: Reviewing pull requests
---

Reviewing a pull request means running its code, not just reading its
diff. Two small harnesses under `tools/` do this in docker — no
virtual machine, no fixtures to maintain by hand. They are contributor
tooling: nothing they contain ships in any image.

Requirements: docker with the compose v2 plugin, `git` 2.30+, `curl`,
and `ffmpeg` (only the loudness drills and demo-station seeding need
it). `tools/pr-review/pr doctor` and `tools/ha-blocks/hb doctor` check
all of it before anything starts building.

## One PR as a full stack

```bash
tools/pr-review/pr fetch 3427   # PR head -> branch pr-3427 + sibling worktree
tools/pr-review/pr diff  3427   # commits + stat vs origin/main — read before building
tools/pr-review/pr up    3427   # build what the PR touches, run the rest as published images
# ... first boot: setup runs automatically (legacy build, migrate, admin) ...
# prints the URL map: web ui, icecast, rabbitmq, mailpit, psql + dev login
tools/pr-review/pr seed  3427   # optional: manufactures a complete 24/7
                                # demo station (KLBI-LT) that starts playing
tools/pr-review/pr test  3427 playout   # CI-identical suite, in this stack
tools/pr-review/pr logs  3427 liquidsoap
tools/pr-review/pr clean 3427   # stack, volumes, worktree, branch — all gone
```

Isolation is by PR number: each review gets its own compose project
(`lr-pr-N`), its own host port window (`10000 + (N % 200) * 16`), its
own volumes and its own git worktree beside the clone
(`../libretime-pr-N`). Several reviews run side by side, and your own
checkout stays untouched. The isolation is per **machine**, not per
clone: two checkouts of the repo reviewing the same PR number share one
stack (`pr up` from the second sees the first's volumes and joins it —
seeding then reports "already present" and self-heals).

## Two branches side by side, measuring the difference

A "play block" is the pair that puts the schedule on air: one playout
scheduler plus one liquidsoap engine. `pr ab` brings up two of them on
one database — block A runs a fetched PR's code, block B runs your
current checkout — behind an icecast fallback mount, so the only
variable is the code itself. The drills capture what a listener actually hears and
level-scan it with ffmpeg, so claims about switching behaviour are
measured, not argued:

```bash
tools/pr-review/pr ab 3427          # A = PR 3427, B = this checkout
tools/ha-blocks/hb status           # both mounts, engine state
tools/ha-blocks/hb drill takeover   # kill A mid-air; measure the gap at a live listener
tools/ha-blocks/hb drill dual-feed  # both engines up; continuity check
tools/ha-blocks/hb down
```

## What is never stale (and what can be)

A PR is fetched exactly as its author pushed it — the harness never
rebases behind your back. But **only services the PR actually touches
are built from its tree**; everything else runs the current published
images. An old branch therefore cannot smuggle old dependencies into
untouched services.

What *can* be old is the PR's own Dockerfile base. If a cold build
fails with an apt error (exit 100), the distro moved to
archive.debian.org and **the PR is not at fault**: use GitHub's
"Update branch", or `pr sync <num>` to merge `origin/main` into the
local review branch and rebuild. `pr fetch` and `pr diff` report how
far behind `origin/main` the PR head is so a merely-old-but-buildable
branch never looks quietly green.

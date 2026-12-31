# Tools

This folder contains scripts/tools to manage the project.

## Review harnesses: `pr` and `hb`

Two docker testbeds, no vagrant, nothing to install beyond
docker(+compose v2), curl, ffmpeg. They never ship in any image and
never touch your checkout's state beyond git worktrees beside it.

    # one PR as a full stack: build only what it touches, per-PR ports
    tools/pr-review/pr fetch 3427      # branch pr-3427 + worktree ../libretime-pr-3427
    tools/pr-review/pr diff  3427      # triage BEFORE building: commits + stat
    tools/pr-review/pr up    3427      # isolated stack (ports 10000+(N%200)*16 +1..+8)
    tools/pr-review/pr ui    3427      # URLs + how to log in
    tools/pr-review/pr seed  3427      # optional: a full 24/7 demo station
                                       # (KLBI-LT) is built and starts playing
    tools/pr-review/pr test  3427 playout   # CI-identical suite, in-container
    tools/pr-review/pr clean 3427      # teardown, including volumes

    # two branches side by side, and MEASURE what switches between them
    tools/pr-review/pr ab 3427         # twin playout blocks: A=PR, B=this checkout
    tools/ha-blocks/hb status          # both mounts, engine state, history rows
    tools/ha-blocks/hb drill takeover  # kill block A mid-air; the listener on
                                       # /main.mp3 must not notice - the drill
                                       # records icecast and level-scans it
    tools/ha-blocks/hb down

First run: `pr doctor` / `hb doctor` check docker, compose, ffmpeg and
the twin-stack port window before anything is built. Cold start is a
docker build (minutes); warm re-runs are seconds. See the per-tool
READMEs for the playbooks (stale-branch builds, seeded demo station,
the full drill list).

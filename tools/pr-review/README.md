# PR review harness (`pr`)

Docker replacement for the old Vagrant review flow. One command per PR,
full stack (api, legacy UI, playout, liquidsoap, analyzer, rabbitmq,
icecast, mailpit) **built from the PR's tree** — not the published
images, which silently exclude api/legacy changes.

## Ritual

```bash
tools/pr-review/pr fetch 3178   # pull/3178 -> branch pr-3178 + ../libretime-pr-3178
tools/pr-review/pr diff  3178   # commits + stat vs merge-base — triage BEFORE building
tools/pr-review/pr up    3178   # compose up -d --build of changed services (first build slow)
tools/pr-review/pr setup 3178   # one-time: legacy build step + api migrate + fixtures
tools/pr-review/pr ui    3178   # URLs + credentials (admin/libretime)
tools/pr-review/pr test  3252 legacy   # CI-identical suite, in-container
tools/pr-review/pr run   3252 legacy 'cd tests && ../vendor/bin/phpunit <file>.php'
tools/pr-review/pr hooks 3178   # pre-commit gates over the PR diff only
tools/pr-review/pr logs  3252 liquidsoap
tools/pr-review/pr sync  3252   # merge current origin/main locally (stale base — see below)
tools/pr-review/pr clean 3252   # down -v + worktree + branch gone
```

## The stale-base playbook (build fails with apt exit 100)

Old branches build against distro images that have since moved to
archive.debian.org — `apt update` fails with exit 100 and the *PR is not
at fault*.

> Old branches, old bases: a long-lived branch may carry an out-of-date
> `Dockerfile` (distro bases move — bullseye was archived at Debian's
> LTS end, 2026-08-31; main migrated to bookworm via #3325). If a cold
> build fails with apt exit 100, compare first: `grep -m1 slim- Dockerfile`
> in the worktree vs `git show origin/main:Dockerfile` — and see the
> dirty-worktree footgun below before concluding "the branch is broken."
Three ways out, in order of preference:

1. **GitHub "Update branch" button** — when you have rights (your own PR,
   or the author enabled `maintainer_can_modify`; check
   `curl -s https://api.github.com/repos/libretime/libretime/pulls/<N>` →
   `maintainer_can_modify`). This merges current main into the PR *for
   real*: CI re-runs on the merged tree, and what you test is what
   GitHub shows. Afterwards: `pr fetch <N>` again (it force-updates the
   ref) and `pr up <N>`.
2. **`pr sync <N>`** — reviewer-local merge of `origin/main` into the
   worktree only, never pushed. Use when you can't (or shouldn't) touch
   the contributor's branch. Say so in your review comment: *"tested
   against a local merge of main"* — and never cite the original head
   hash after syncing, it's no longer what ran.
3. **Unit-level verification, no stack** — for small config/schema PRs,
   copy the changed file into ANY current healthy container and exercise
   the class directly (`docker cp pr-tree/legacy/application/configs/conf.php
   <container>:/tmp/ && pr run <N> legacy php -r '…Processor->processConfiguration…'`).
   Legacy files often have include-time deps (`conf.php` requires
   `/tmp/constants.php` and the `VENDOR_PATH` constant) — stub them, it
   takes one line.

## Footguns (learned the expensive way)

- **The script always operates from the MAIN checkout.** `ROOT` is
  derived from the script's own location, and generated compose
  overrides mount worktree paths from there. So: edit
  `~/Code/libretime/tools/pr-review/pr` (the live copy), then copy it
  into the tools branch worktree and commit — editing the branch copy
  alone changes nothing at runtime (yes, this bit us twice).
- **Compose files live at the repo ROOT**, not `docker/`. Never `cd`
  into a worktree's `docker/` and run compose by hand — everything goes
  through `pr`. The `docker/` dir holds configs + the generated override.
- **Each stack mounts ITS OWN worktree's `dev/config.yml`** (per-PR
  `LIBRETIME_CONFIG_FILEPATH`) — config experiments are contained, but
  edit the file in `../libretime-pr-<N>/dev/`, not the main checkout's.
  If a config edit "does nothing," check the mount with
  `docker inspect lr-pr-<N>-legacy-1 --format '{{json .Mounts}}'` —
  a mis-edited file is indistinguishable from an ignored setting.
- **A dirty worktree silently defeats `pr fetch`.** The ref updates and
  HEAD moves, but files stay stale (the reset skips when `git status`
  isn't clean) — and builds/tests run the FILES, not HEAD. `pr fetch`
  now warns when this happens; without the warning this cost an entire
  wrong theory about a PR resurrecting an EOL base image (it didn't —
  session debris did).
- **Port collisions**: the window is `10000 + (N%200)*16 … +11`. PRs
  whose numbers collide mod 200 (e.g. 3176 & 3376) fight for ports —
  `pr clean` or `pr down` one of them.
- **No `gh` here, by design.** Read GitHub via the public API:
  `curl -s https://api.github.com/repos/libretime/libretime/pulls/<N>`
  (body, mergeable, `maintainer_can_modify`), `/issues/<N>/comments` and
  `/pulls/<N>/reviews` for the conversation. All GitHub *writes* —
  comments, reviews, merges, Update-branch — are done manually by the
  maintainer; the harness drafts text, humans post it.
- **`pr push`** resolves the branch from the target worktree and prints
  it before pushing; `pr push review` targets the tools branch itself.
  Mis-pushing from the wrong shell was the bug this subcommand was born
  from. Add `--dry-run` to rehearse.
- **Cold-start flakes**: nginx can race postgres DNS and the api can
  start before postgres is ready. The harness self-heals nginx once; for
  the api, `docker restart lr-pr-<N>-api-1`. Both are startup-order
  artifacts of the compose network, not review findings.

## Why it's shaped this way

- **Worktree per PR** at `../libretime-pr-<N>` — source-edit mounts in
  the dev compose apply to the PR's code, so `docker compose restart
  api` picks up local tweaks mid-review.
- **Concurrent reviews are safe**: each PR gets its own compose project
  (`lr-pr-<N>`) and port window, so A/B is routine: reproduce a bug on
  one stack, verify the fix on another.
- **The generated `docker-compose.pr-review.yml`** forces *every*
  service to `build:` from the PR tree. The stock dev override only
  builds playout/liquidsoap/analyzer — reviewing an api/legacy PR
  against ghcr `latest` would review the wrong code.
- **`pr test`/`pr run` use the project's own images and targets**, so
  "green here" means "green in CI", not "green on my laptop". The legacy
  container mounts `./api` read-only at `/var/www/api` because
  PHPUnit's bootstrap reads `../api/.../sql/schema.sql` — the CI layout,
  deliberately mirrored.

## Review checklist that pairs with this harness

1. `pr diff` — merge-base stale? Check main moved under it (CI pins,
   distro bases) before blaming the PR for red builds.
2. Read the tests first — do they pin a mechanism, or just exercise code?
3. `pr test <n> <component>` — CI-identical green?
4. A failure is only attributable to the PR if you **A/B it**: run the
   same test on an unmodified main tree in the same environment (a
   second worktree at origin/main works fine) before writing it up.
5. `pr up` + reproduce the PR's *scenario*, not just its tests. For
   playout work: `pr logs <n> liquidsoap` interleaved with
   `pr logs <n> playout` is poor-man's liq-tap; telnet to the liquidsoap
   telnet port for live queue state.
6. Flag generated-file drift (schema.xml/schema.sql/migration stamp,
   assets.json checksums) landing mixed with logic; flag
   migration-number collisions against open PRs early — renumbering is
   free before merge and expensive after.

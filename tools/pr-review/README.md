# PR review harness (`pr`)

Docker replacement for the old Vagrant review flow. One command per PR,
full stack (api, legacy UI, playout, liquidsoap, analyzer, rabbitmq,
icecast, nginx, mailpit) **built from the PR's tree** — not the published
images, which silently exclude api/legacy changes.

## Ritual

```bash
tools/pr-review/pr fetch 3178     # pull/3178 -> branch pr-3178 + ../libretime-pr-3178
tools/pr-review/pr diff  3178     # title, commits, merge-base, stat - triage BEFORE building
tools/pr-review/pr up    3178     # docker compose up -d --build (first build is slow; layers cached)
tools/pr-review/pr setup 3178     # one-time: legacy build + api migrate (+ createsuperuser via `pr run`)
tools/pr-review/pr ui    3178     # URLs (nginx :12848-style window derived from PR number)
tools/pr-review/pr test  3178 playout   # CI-identical unit suite in the libretime-dev image
tools/pr-review/pr hooks 3178           # repo pre-commit gates over the PR diff (venv +
                                        #   hook envs cached in .pr-review-cache)
tools/pr-review/pr logs  3178 liquidsoap
tools/pr-review/pr clean 3178     # down -v + worktree + branch gone
```

## Why it's shaped this way

- **Worktree per PR** at `../libretime-pr-<N>` — same convention as the
  fix branches; source-edit mounts in the dev compose apply to the PR's
  code, so `docker compose restart api` picks up local tweaks mid-review.
- **`!override` on ports is load-bearing**: docker compose *appends* list
  values across `-f` files, so without the tag the dev override's fixed
  ports (5672, 1234, …) stay bound alongside the per-PR window — the
  first stack up wins the raw port and the second review refuses to
  start. Found by exactly this tool trying to run #3178 and #3230 side
  by side.
- **Concurrent reviews are safe**: each PR gets its own compose project
  (`lr-pr-<N>`) and a host-port window `10000 + (N%200)*16 … +11`, so
  #3402 and #3178 can run side by side (nice for A/B: reproduce a bug on
  main's stack, verify the fix on the PR's stack).
- **The generated `docker-compose.pr-review.yml`** (in each worktree,
  disposable) forces *every* service to `build:` from the PR tree. The
  stock dev override only builds playout/liquidsoap/analyzer — reviewing
  an api/legacy PR against ghcr `latest` would review the wrong code.
- **`pr hooks` exists because LibreTime has three separate "generated files must
  be committed" regimes** (Propel artifacts for PHP, `assets.json` checksums for
  legacy JS, the OpenAPI schema) and CI fails each in its own job. This runs the
  pre-commit layer against the PR diff — run it before pushing to convert
  "CI told me to reformat" into a clean first pass. (The php-cs-fixer/rector
  layer is legacy.yml's own `make lint`/`rector-check`; run those with
  `pr run <n> legacy make lint`.)
- **`pr test` uses the project's own CI image and make target**
  (`libretime-dev:bookworm`, `make test`), so "green locally" means
  "green in CI", not "green on my laptop".

## Review checklist that pairs with this harness

1. `pr diff` — is the merge-base stale? (dakriy's long-lived branches
   often are; check whether main moved under it, especially CI pins.)
2. Read the tests first — do they pin a mechanism, or just exercise code?
3. `pr test <n> <component>` — CI-identical green?
4. `pr up` + reproduce the PR's *scenario*, not just its tests — for
   playout work watch the boundary: `pr logs <n> liquidsoap` interleaved
   with `pr logs <n> playout` is poor-man's liq-tap.
5. Review comment musts from our own CI saga: flag any workflow/tooling
   version moves; flag generated-file drift (schema.yml, Propel) landing
   mixed with logic changes.

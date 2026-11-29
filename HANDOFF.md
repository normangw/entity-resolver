# Handoff: Deliverable 3

Read this first when picking the work up on another machine. Last updated 2026-11-28.
The original plan is [docs/plans/d3-plan.md](docs/plans/d3-plan.md); it is history now.

## State

Deliverable 3's software is merged and released as **v0.2.0** (tag `v0.2.0`, GitHub
Release from `CHANGELOG.md`, image `ghcr.io/normangw/entity-resolver:0.2.0`). It runs
on the team's Jetstream2 instance at
<https://team-4-final.cis240466.projects.jetstream-cloud.org/> behind Caddy (HTTPS,
only ports 80 and 443 published).

| Workstream | Issue | Owner | Merged in |
|---|---|---|---|
| A: CI, registry, release | #98 | Norman (normangw) | #108 |
| B: index on a volume, deploy and rollback script, known-good checks | #99 | Norman | #110 |
| C: HTTPS with Caddy, Cache-Control, upload ownership, auth | #100 | Norman | #115 |
| D: observability (loguru, Prometheus, Grafana, SLO) | #102 | Hongjin Zeng (hz475-byte) | #121 |
| E: settings profiles, model swap by .env, 429 retry, time limits | #101 | Norman | #117 |
| F: docstrings | #103 | pangy8869898 | #111 (`src/`), #132 (`scripts/`, `tests/`) |
| G: runbook, architecture, scaling and security docs, README | #105 | Norman | #118 |
| H: every Homework 3 tester issue answered, chosen fixes | #104 | Ken Qin (kenqin0221) | #122 to #125 |
| Jetstream drills: install, deploy, rollback, backup, restore, reboot | #106 | Norman | #119, #126 to #129 |
| Discussion paper | | Norman | #130 (draft for team review) |

The drill results, with the commands and their output, are in
[docs/runbook.md](docs/runbook.md) under each section's **Drill result** (2026-11-27).

## Still open

- Slides (Norman, in progress) and the team's review of `discussion.pdf`.
- `docs/security.md`: the date the team discussed the language-model statement.
- Keep the instance unshelved through the final lecture for the live demo.

## Releases

- `v0.2.0` is the first release with an image; it is the oldest rollback target.
- `v0.1.0` (commit `9031f63`) was never tagged on GitHub and has no image: it is
  history only (see `CHANGELOG.md`).

## Commit identity

GitHub rejects pushes whose commits carry a private email. Use
`git config user.email 201135778+normangw@users.noreply.github.com` in each new clone.
`.mailmap` maps Norman's earlier author names to one identity.

## Setup on a new machine

```
git clone https://github.com/normangw/entity-resolver.git && cd entity-resolver
uv sync --extra dev --frozen
uv run ruff check . && uv run ruff format --check . && uv run mypy src/ && uv run pytest
```

`data/companies.full.json` is git-ignored: rebuild it with `scripts/build_index.py`
or restore it from a backup with `scripts/backup_index.py restore` (see the runbook).

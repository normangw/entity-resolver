# Deployment and demonstration report

[Entity_Resolver_Deployment_Report.pdf](Entity_Resolver_Deployment_Report.pdf) records a full deployment of release
v0.2.0 (image `ghcr.io/normangw/entity-resolver@sha256:87b55d3a…`, the same digest as production) from a fresh
clone, run on 1 December 2026 with `scripts/deploy.sh`, Caddy, Prometheus, Grafana and live Wikidata.

It has 17 steps and 28 figures, each with a snapshot and why the step matters:

- Install and quality gates: `uv sync --frozen`, ruff, mypy, pytest, gitleaks
- Production settings that fail fast, the non-root image, the full index rebuild and load
- Deploy, verify health and published ports
- Web demo (English, Chinese, brand, unknown and junk names) and a spreadsheet upload
- API contract, security and limits (401, 404, 413, 422, 429, upload ownership)
- A Wikidata outage, logs with request ids, metrics, the Grafana dashboard and SLO
- Roll forward and back, recovery after a restart, backup and restore
- CI/CD history, recorded production drills on Jetstream2, findings and a checklist for demo day

The Jetstream2 instance was unreachable on the day of the run, so the deployment ran on a clean Docker host;
section 5 of the report has the team's recorded production results from `docs/runbook.md`.

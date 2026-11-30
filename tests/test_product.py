"""Abuse protection, batch, resilience, persistence and observability."""

import asyncio
import json
import logging
import sys
import threading
import time
import urllib.error
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_main import wait_ready
from test_upload import (  # noqa: F401  (client fixture)
    client,  # noqa: F401,E402  (fixture)
    csv_bytes,
    run_job,
    upload,
)

from entity_resolver import uploads
from entity_resolver.config import settings
from entity_resolver.main import app
from entity_resolver.models import ResolveResponse
from entity_resolver.observability import Metrics, metrics
from entity_resolver.protection import RateLimiter
from entity_resolver.wikidata import CircuitBreaker, WikidataClient, WikidataUnavailable


@pytest.fixture
def api(monkeypatch):
    """A test client whose app has finished loading the index."""
    with TestClient(app) as c:
        wait_ready(c)
        yield c


def resolved(name: str) -> ResolveResponse:
    """A resolved answer for ``name`` from the local index."""
    return ResolveResponse(
        input=name,
        status="resolved",
        wikidata_id="Q1",
        canonical_name=name,
        parent_company=None,
        headquarters=None,
        confidence=1.0,
        source="local",
    )


# --- rate limiting ---------------------------------------------------------


def test_rate_limiter_refills_over_time():
    """Rate limiter refills over time."""
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    assert [limiter.check("s", "a", 2) for _ in range(2)] == [0.0, 0.0]
    wait = limiter.check("s", "a", 2)
    assert wait == pytest.approx(30.0)  # 2 per minute: one token per 30 s
    assert limiter.check("s", "b", 2) == 0.0  # another client is unaffected
    now[0] = 31.0
    assert limiter.check("s", "a", 2) == 0.0
    assert limiter.check("s", "a", 0) == 0.0  # 0 turns the limit off


def test_resolve_is_rate_limited_per_client(api, monkeypatch):
    """Resolve is rate limited per client."""
    monkeypatch.setattr(settings, "rate_limit_resolve_per_min", 3)
    codes = [
        api.post("/resolve", json={"company_name": "Apple Inc."}).status_code
        for _ in range(5)
    ]
    assert codes == [200, 200, 200, 429, 429]
    blocked = api.post("/resolve", json={"company_name": "Apple Inc."})
    assert int(blocked.headers["retry-after"]) >= 1
    assert metrics.value("rate_limited_total", scope="resolve") >= 2


# --- API key ---------------------------------------------------------------


def test_no_api_key_configured_leaves_everything_open(api):
    """No API key configured leaves everything open."""
    assert api.get("/metrics").status_code == 200
    r = api.post("/resolve/batch", json={"company_names": ["Apple Inc."]})
    assert r.status_code == 200


def test_api_key_guards_batch_and_metrics_but_not_the_page(api, monkeypatch):
    """API key guards batch and metrics but not the page."""
    monkeypatch.setattr(settings, "api_key", "s3cret")
    assert api.post("/resolve/batch", json={"company_names": ["x1"]}).status_code == 401
    assert api.get("/metrics").status_code == 401
    ok = {"X-API-Key": "s3cret"}
    assert api.get("/metrics", headers=ok).status_code == 200
    assert (
        api.post(
            "/resolve/batch", json={"company_names": ["Apple"]}, headers=ok
        ).status_code
        == 200
    )
    bad = {"X-API-Key": "nope"}
    assert api.get("/metrics", headers=bad).status_code == 401
    # The single-name page keeps working unless protect_all is on.
    assert api.post("/resolve", json={"company_name": "Apple"}).status_code == 200
    assert api.get("/").status_code == 200


def test_protect_all_requires_the_key_everywhere(api, monkeypatch):
    """Protect all requires the key everywhere."""
    monkeypatch.setattr(settings, "api_key", "s3cret")
    monkeypatch.setattr(settings, "api_key_protect_all", True)
    assert api.post("/resolve", json={"company_name": "Apple"}).status_code == 401
    assert api.post("/upload", files={"file": ("a.csv", b"a\n1")}).status_code == 401
    assert api.get("/health").status_code == 200  # probes stay open
    ok = {"X-API-Key": "s3cret"}
    assert (
        api.post("/resolve", json={"company_name": "Apple"}, headers=ok).status_code
        == 200
    )


# --- body size --------------------------------------------------------------


def test_oversized_json_body_is_refused(api, monkeypatch):
    """Oversized JSON body is refused."""
    monkeypatch.setattr(settings, "max_body_bytes", 200)
    big = {
        "company_name": "A" * 150,
        "language": "en",
        "region": "world",
        "x": "y" * 300,
    }
    r = api.post("/resolve", json=big)
    assert r.status_code == 413
    assert api.post("/resolve", json={"company_name": "Apple"}).status_code == 200


def test_oversized_body_without_content_length_is_refused(api, monkeypatch):
    """Oversized body without content length is refused."""
    monkeypatch.setattr(settings, "max_body_bytes", 200)

    def chunks():
        """Stream a JSON body in pieces, without a Content-Length."""
        yield b'{"company_name": "'
        yield b"A" * 500
        yield b'"}'

    r = api.post(
        "/resolve", content=chunks(), headers={"content-type": "application/json"}
    )
    assert r.status_code == 413


# --- batch ------------------------------------------------------------------


def test_batch_keeps_order_and_resolves_duplicates_once(api, monkeypatch):
    """Batch keeps order and resolves duplicates once."""
    calls: list[str] = []

    async def fake(state, name, region, language="en"):
        """Record the name and resolve it."""
        calls.append(name)
        return resolved(name)

    monkeypatch.setattr("entity_resolver.main.resolve_name", fake)
    r = api.post(
        "/resolve/batch",
        json={"company_names": ["A Co", "B Co", " A Co ", "C Co", "B Co"]},
    )
    body = r.json()
    assert [x["input"] for x in body["results"]] == [
        "A Co",
        "B Co",
        "A Co",
        "C Co",
        "B Co",
    ]
    assert calls == ["A Co", "B Co", "C Co"]
    assert body["unique_names"] == 3 and body["retry"] == 0


def test_batch_reports_retry_per_row_when_wikidata_is_down(api, monkeypatch):
    """Batch reports retry per row when Wikidata is down."""

    async def fake(state, name, region, language="en"):
        """Fail like a busy Wikidata for ``Down Co``; resolve every other name."""
        if name == "Down Co":
            raise HTTPException(503, "Wikidata is unavailable; retry shortly")
        return resolved(name)

    monkeypatch.setattr("entity_resolver.main.resolve_name", fake)
    r = api.post(
        "/resolve/batch", json={"company_names": ["Up Co", "Down Co", "Up Two"]}
    )
    assert r.status_code == 200
    body = r.json()
    assert [x["status"] for x in body["results"]] == ["resolved", "retry", "resolved"]
    assert body["retry"] == 1


def test_batch_limits(api, monkeypatch):
    """Batch limits."""
    monkeypatch.setattr(settings, "batch_max_names", 3)
    assert (
        api.post("/resolve/batch", json={"company_names": list("abcd")}).status_code
        == 422
    )
    assert api.post("/resolve/batch", json={"company_names": []}).status_code == 422
    assert api.post("/resolve/batch", json={"company_names": ["  "]}).status_code == 422
    r = api.post("/resolve/batch", json={"company_names": ["x" * 201]})
    assert r.status_code == 422


# --- Wikidata concurrency cap, retries, breaker -------------------------------


class SlowWikidata:
    """A stand-in client whose lookups take a while."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Start with no lookups in flight."""
        self.active = 0
        self.peak = 0
        self.lock = threading.Lock()

    def lookup(self, name: str, language: str = "en") -> None:
        """Count this lookup as in flight for 0.3 s and track the peak."""
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        time.sleep(0.3)
        with self.lock:
            self.active -= 1


def test_wikidata_lookups_are_capped_and_the_overflow_gets_503(monkeypatch):
    """Wikidata lookups are capped and the overflow gets 503."""
    stub = SlowWikidata()
    monkeypatch.setattr(settings, "wikidata_fallback", True)
    monkeypatch.setattr(settings, "wikidata_max_concurrent", 2)
    monkeypatch.setattr(settings, "wikidata_queue_seconds", 0.05)
    monkeypatch.setattr("entity_resolver.main.WikidataClient", lambda *a, **k: stub)
    codes: list[int] = []
    with TestClient(app) as c:
        wait_ready(c)

        def call(i: int) -> None:
            """Send one lookup of a made-up name and record its status code."""
            r = c.post("/resolve", json={"company_name": f"Zyxwv Quantum {i} Bakery"})
            codes.append(r.status_code)

        threads = [threading.Thread(target=call, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert stub.peak <= 2
    assert codes.count(200) == 2 and codes.count(503) == 3


def http_error(code: int) -> urllib.error.HTTPError:
    """An ``HTTPError`` with status ``code``, as ``urlopen`` raises it."""
    return urllib.error.HTTPError("https://x", code, "err", None, None)  # type: ignore[arg-type]


def test_a_flaky_request_is_retried_with_backoff():
    """A flaky request is retried with backoff."""
    attempts = []
    sleeps: list[float] = []

    def fetch(params: dict[str, str]) -> dict[str, Any]:
        """Fail with a 503 twice, then return an empty search."""
        attempts.append(1)
        if len(attempts) < 3:
            raise http_error(503)
        return {"search": []}

    wd = WikidataClient(fetch=fetch, retries=2, backoff=1.0, sleep=sleeps.append)
    assert wd.lookup("Acme Robotics") is None
    assert len(attempts) == 3
    assert 0.5 <= sleeps[0] <= 1.5 and 1.0 <= sleeps[1] <= 3.0  # jittered, growing


def test_throttling_without_retry_after_is_not_retried():
    """A 429 that says nothing about when to come back ends the lookup at once."""
    attempts = []

    def fetch(params: dict[str, str]) -> dict[str, Any]:
        """Always fail with a 429."""
        attempts.append(1)
        raise http_error(429)

    wd = WikidataClient(fetch=fetch, retries=3, sleep=lambda s: None)
    with pytest.raises(WikidataUnavailable):
        wd.lookup("Acme Robotics")
    assert len(attempts) == 1


def test_circuit_breaker_opens_then_probes_after_the_cooldown():
    """Circuit breaker opens then probes after the cooldown."""
    now = [0.0]
    attempts = []

    def fetch(params: dict[str, str]) -> dict[str, Any]:
        """Fail until the fake clock reaches 100 s, then return an empty search."""
        attempts.append(1)
        if now[0] < 100:
            raise OSError("down")
        return {"search": []}

    breaker = CircuitBreaker(threshold=2, cooldown=30, clock=lambda: now[0])
    wd = WikidataClient(fetch=fetch, breaker=breaker, cache_ttl=0)
    for _ in range(2):
        with pytest.raises(WikidataUnavailable):
            wd.lookup("Acme One")
    assert breaker.is_open and len(attempts) == 2
    with pytest.raises(WikidataUnavailable, match="circuit open"):
        wd.lookup("Acme Two")
    assert len(attempts) == 2  # not called while open
    now[0] = 200.0  # past the cooldown, and Wikidata is back
    assert wd.lookup("Acme Three") is None
    assert not breaker.is_open


# --- job persistence and re-runs ------------------------------------------------


def test_job_state_survives_a_restart(tmp_path):
    """Job state survives a restart."""
    root = tmp_path / "up"
    store = uploads.JobStore(root, ttl=3600, max_running=2)
    done = store.create("a.csv", ".csv")
    done.input_path.write_text("Company\nApple\n", encoding="utf-8")
    done.state, done.total, done.done = "done", 1, 1
    done.output = done.dir / "result.csv"
    done.output.write_text("x", encoding="utf-8")
    done.cache["world\0Apple"] = resolved("Apple")
    store.save(done)
    running = store.create("b.csv", ".csv")
    running.input_path.write_text("Company\nB\n", encoding="utf-8")
    running.state = "running"
    store.save(running)

    again = uploads.JobStore(root, ttl=3600, max_running=2)
    back = again.get(done.id)
    assert back is not None and back.state == "done" and back.filename == "a.csv"
    assert back.cache["world\0Apple"].canonical_name == "Apple"
    interrupted = again.get(running.id)
    assert interrupted is not None and interrupted.state == "error"
    assert "restarted" in (interrupted.error or "")


def test_a_damaged_or_foreign_job_directory_is_ignored(tmp_path):
    """A damaged or foreign job directory is ignored."""
    root = tmp_path / "up"
    store = uploads.JobStore(root, ttl=3600, max_running=1)
    job = store.create("a.csv", ".csv")
    job.input_path.write_text("x", encoding="utf-8")
    store.save(job)
    meta = json.loads((job.dir / "meta.json").read_text())
    meta["input"] = "../../etc/passwd"  # tries to leave the job directory
    (job.dir / "meta.json").write_text(json.dumps(meta))
    assert uploads.load_job(job.dir) is None  # input resolves inside job.dir only
    (job.dir / "meta.json").write_text("{not json")
    assert uploads.load_job(job.dir) is None


def test_graceful_shutdown_saves_running_jobs(tmp_path):
    """Graceful shutdown saves running jobs."""

    async def go() -> None:
        """Close the store with a job running and check the job is saved as failed."""
        store = uploads.JobStore(tmp_path / "up", ttl=3600, max_running=2)
        job = store.create("a.csv", ".csv")
        job.input_path.write_text("Company\nA\n", encoding="utf-8")
        job.state = "running"
        job.task = asyncio.create_task(asyncio.sleep(60))
        await store.aclose()
        assert job.state == "error"

    asyncio.run(go())
    again = uploads.JobStore(tmp_path / "up", ttl=3600, max_running=2)
    (job,) = list(again._jobs.values())
    assert job.state == "error" and "restarted" in (job.error or "")


def test_rerun_only_looks_up_the_rows_that_were_retry(client, monkeypatch):  # noqa: F811
    """Rerun only looks up the rows that were retry."""
    calls: list[str] = []
    wikidata_up = [False]

    async def fake(state, name, region, language="en"):
        """Record the name; fail for ``Beta Co`` while Wikidata is down."""
        calls.append(name)
        if name == "Beta Co" and not wikidata_up[0]:
            raise HTTPException(503, "Wikidata is unavailable; retry shortly")
        return resolved(name)

    monkeypatch.setattr("entity_resolver.main.resolve_name", fake)
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    rows = [["Company"], ["Alpha Co"], ["Beta Co"], ["Alpha Co"]]
    job = upload(client, csv_bytes(rows), "a.csv").json()["id"]
    first = run_job(client, job)["summary"]
    assert first["retry"] == 1 and first["partial"] is True
    wikidata_up[0] = True
    calls.clear()
    second = run_job(client, job)["summary"]
    assert calls == ["Beta Co"]  # Alpha Co was kept from the first run
    assert second["retry"] == 0 and second["partial"] is False
    assert second["resolved"] == 3


async def _no_sleep(_: float) -> None:
    """Return at once instead of sleeping."""
    return None


# --- observability ----------------------------------------------------------------


def test_health_reports_the_build(api, monkeypatch):
    """Health reports the build."""
    monkeypatch.setattr(settings, "build_id", "abc1234")
    body = api.get("/health").json()
    assert body["build"] == "abc1234" and body["version"]


def test_request_id_is_returned_and_a_valid_incoming_one_is_kept(api):
    """Request id is returned and a valid incoming one is kept."""
    assert len(api.get("/health").headers["x-request-id"]) == 32
    mine = api.get("/health", headers={"X-Request-ID": "trace-12345678"})
    assert mine.headers["x-request-id"] == "trace-12345678"
    junk = api.get("/health", headers={"X-Request-ID": "bad id\twith spaces"})
    assert junk.headers["x-request-id"] != "bad id\twith spaces"


def test_metrics_count_resolutions_and_requests(api):
    """Metrics count resolutions and requests."""
    before = metrics.value("resolutions_total", source="local", status="resolved")
    api.post("/resolve", json={"company_name": "Apple Inc."})
    api.post("/resolve", json={"company_name": "Zyxwv Quantum Bakery"})
    text = api.get("/metrics").text
    assert (
        metrics.value("resolutions_total", source="local", status="resolved")
        == before + 1
    )
    assert 'resolutions_total{source="none",status="unresolved"}' in text
    assert 'http_requests_total{method="POST",path="/resolve",status="200"}' in text
    assert "http_request_duration_seconds_count" in text


def test_logs_never_contain_names_or_cells(api, capsys):
    """Logs never contain names or cells."""
    capsys.readouterr()

    api.post(
        "/resolve",
        json={"company_name": "Secretive Holdings Zyxwv"},
    )

    rows = [["Company"], ["Hushhush Industries Qwerty"]]
    uploaded = upload(api, csv_bytes(rows), "hush.csv")
    assert uploaded.status_code < 300

    job = uploaded.json()["id"]
    run_job(api, job)

    text = capsys.readouterr().err

    assert '"request_id"' in text
    assert "Secretive" not in text
    assert "Hushhush" not in text
    assert "hush.csv" not in text

    metrics_text = api.get("/metrics").text

    assert "Secretive" not in metrics_text
    assert "Hushhush" not in metrics_text
    assert "hush.csv" not in metrics_text


def test_json_formatter_emits_one_valid_object_per_line(api, capsys):
    """JSON formatter emits one valid object per line."""
    capsys.readouterr()

    response = api.get("/health")
    lines = capsys.readouterr().err.splitlines()
    records = [json.loads(line) for line in lines if line.startswith("{")]

    access_logs = [record for record in records if record.get("msg") == "request"]

    assert access_logs
    entry = access_logs[-1]

    assert entry["status"] == 200
    assert entry["path"] == "/health"
    assert entry["method"] == "GET"
    assert entry["request_id"] == response.headers["x-request-id"]
    assert entry["duration_ms"] >= 0


def test_application_errors_keep_message_and_traceback(api, capsys):
    """Application errors keep message and traceback."""
    capsys.readouterr()

    try:
        raise RuntimeError("boom")
    except RuntimeError:
        logging.getLogger("entity_resolver.uploads").exception("Job %s crashed", "j1")

    lines = capsys.readouterr().err.splitlines()
    records = [json.loads(line) for line in lines if line.startswith("{")]
    entry = next(r for r in records if r.get("msg") == "Job j1 crashed")

    assert entry["level"] == "ERROR"
    assert "RuntimeError: boom" in entry["exc"]


def test_an_unexpected_error_gets_a_readable_500_with_the_request_id(
    api, monkeypatch, capsys
):
    """A bug gives a message and an id to quote, never a traceback; the log has it."""

    def broken(**_: Any) -> None:
        """Stand in for a bug inside a route."""
        raise RuntimeError("secret internals")

    monkeypatch.setattr("entity_resolver.main.HealthResponse", broken)
    capsys.readouterr()

    response = api.get("/health", headers={"X-Request-ID": "trace-500-0001"})

    assert response.status_code == 500
    body = response.json()
    assert body["request_id"] == "trace-500-0001"
    assert "try again" in body["detail"] and "trace-500-0001" in body["detail"]
    assert "secret internals" not in response.text
    assert response.headers["x-request-id"] == "trace-500-0001"
    assert response.headers["cache-control"] == "no-store"

    records = [
        json.loads(line)
        for line in capsys.readouterr().err.splitlines()
        if line.startswith("{")
    ]
    error = next(r for r in records if r.get("msg") == "Unhandled error")
    assert error["request_id"] == "trace-500-0001"
    assert "RuntimeError: secret internals" in error["exc"]
    access = next(r for r in records if r.get("msg") == "request")
    assert access["status"] == 500


def test_metrics_render_is_prometheus_text():
    """Metrics render is Prometheus text."""
    m = Metrics()

    m.inc("resolutions_total", source="local", status="resolved")
    m.inc("resolutions_total", source="local", status="resolved")

    m.observe(0.02, method="POST", path="/resolve")

    out = m.render()

    assert m.value("resolutions_total", source="local", status="resolved") == 2

    assert 'resolutions_total{source="local",status="resolved"} 2.0' in out

    assert (
        "http_request_duration_seconds_bucket"
        '{le="0.025",method="POST",path="/resolve"} 1.0' in out
    )

    assert (
        "http_request_duration_seconds_bucket"
        '{le="+Inf",method="POST",path="/resolve"} 1.0' in out
    )

    assert "# TYPE resolutions_total counter" in out
    assert "# TYPE http_request_duration_seconds histogram" in out


def test_metrics_count_http_errors_by_route(api):
    """Metrics count HTTP errors by route."""
    before = metrics.value(
        "http_errors_total",
        method="POST",
        path="/resolve",
        status="422",
    )

    response = api.post(
        "/resolve",
        json={"company_name": ""},
    )

    assert response.status_code == 422

    assert (
        metrics.value(
            "http_errors_total",
            method="POST",
            path="/resolve",
            status="422",
        )
        == before + 1
    )


@pytest.mark.skipif(
    sys.platform == "win32", reason="Windows reads the backslash in the name as a path"
)
def test_download_name_cannot_inject_header_characters(client):  # noqa: F811
    """Download name cannot inject header characters."""
    rows = [["Company"], ["Apple Inc."]]
    meta = upload(client, csv_bytes(rows), 'evil"; x=y\\.csv').json()
    summary = run_job(client, meta["id"])["summary"]
    assert '"' not in summary["download_name"] and ";" not in summary["download_name"]
    r = client.get(f"/upload/{meta['id']}/download")
    assert r.status_code == 200
    disposition = r.headers["content-disposition"]
    assert disposition.count(";") == 1 and "evil_" in disposition


def test_unknown_http_methods_do_not_create_metric_labels(api):
    """Unknown HTTP methods do not create metric labels."""
    api.request("BREW", "/health")
    assert 'method="BREW"' not in api.get("/metrics").text


def test_batch_stops_calling_wikidata_when_its_time_budget_is_spent(api, monkeypatch):
    """Batch stops calling Wikidata when its time budget is spent."""
    monkeypatch.setattr(settings, "batch_budget_seconds", 0.05)
    asked: list[str] = []

    async def slow(state, name, region, language="en"):
        """Record the name, wait 0.1 s, then resolve it."""
        asked.append(name)
        await asyncio.sleep(0.1)
        return resolved(name)

    monkeypatch.setattr("entity_resolver.main.resolve_name", slow)
    r = api.post(
        "/resolve/batch",
        json={"company_names": ["Aaa Co", "Bbb Co", "Ccc Co", "Apple Inc."]},
    )
    results = r.json()["results"]
    # After the first name the budget is spent: names the local index cannot settle
    # are not sent on; "Apple Inc." is, because the local index knows it.
    assert asked == ["Aaa Co", "Apple Inc."]
    assert [x["status"] for x in results] == ["resolved", "retry", "retry", "resolved"]


def test_resolution_logs_safe_source_and_scorer(api, capsys, monkeypatch):
    """The result metadata is logged without exposing any answer fields."""

    async def fake(state, name, region, language="en"):
        """Resolve with answer fields that carry private markers."""
        return resolved(name).model_copy(
            update={
                "canonical_name": "PrivateAnswerMarker",
                "parent_company": "PrivateParentMarker",
                "headquarters": "PrivateHQMarker",
            }
        )

    monkeypatch.setattr("entity_resolver.main._resolve_name", fake)
    capsys.readouterr()
    response = api.post("/resolve", json={"company_name": "PrivateInputMarker"})
    assert response.status_code == 200
    assert response.json()["canonical_name"] == "PrivateAnswerMarker"
    text = capsys.readouterr().err
    entries = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
    events = [
        entry for entry in entries if entry.get("msg") in {"request", "resolution"}
    ]
    assert {entry["msg"] for entry in events} == {"request", "resolution"}
    for entry in events:
        assert entry["request_id"] == response.headers["x-request-id"]
        assert entry["source"] == "local"
        assert entry["scorer"] == "ratio"
    exported = api.get("/metrics").text
    for marker in (
        "PrivateInputMarker",
        "PrivateAnswerMarker",
        "PrivateParentMarker",
        "PrivateHQMarker",
    ):
        assert marker not in text
        assert marker not in exported

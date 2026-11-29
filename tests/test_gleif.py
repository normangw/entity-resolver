"""Tests for the optional GLEIF tiebreak and its HTTP client."""

import asyncio
import json
from collections.abc import Sequence

from entity_resolver.gleif import (
    Budget,
    GleifCompany,
    HttpGleifClient,
    parse_response,
    tiebreak,
)
from entity_resolver.resolver import Entity, Match


def match(name: str, lei: str | None, score: float = 0.7) -> Match:
    """A local candidate named ``name`` with LEI ``lei`` and score ``score``."""
    return Match(
        entity=Entity(
            wikidata_id=f"Q-{name}",
            canonical_name=name,
            parent_company=None,
            headquarters=None,
            identifier=lei,
        ),
        score=score,
    )


def record(lei: str, name: str, **entity) -> dict:
    """One GLEIF API record for ``lei`` with legal name ``name``."""
    return {
        "id": lei,
        "attributes": {"entity": {"legalName": {"name": name}, **entity}},
    }


class FakeClient:
    """Answers from a dict of LEI -> legal name; records what it was asked."""

    def __init__(self, names: dict[str, str]) -> None:
        """Answer with ``names`` (LEI to legal name), recording every call."""
        self.names = names
        self.calls: list[list[str]] = []

    async def lookup(self, leis: Sequence[str]) -> dict[str, GleifCompany]:
        """Return the known LEIs among ``leis`` and record the request."""
        self.calls.append(list(leis))
        return {
            lei: GleifCompany(lei, self.names[lei], "ACTIVE")
            for lei in leis
            if lei in self.names
        }


def test_parse_response_reads_name_and_status():
    """Parse response reads name and status."""
    payload = {
        "data": [
            record("LEI1", "Acme Corp", status="ACTIVE"),
            {"id": "LEI2", "attributes": {"entity": {}}},  # no name: skipped
        ]
    }
    found = parse_response(payload)
    assert found == {"LEI1": GleifCompany("LEI1", "Acme Corp", "ACTIVE")}


def test_parse_response_handles_empty_document():
    """Parse response handles empty document."""
    assert parse_response({}) == {}


def test_http_client_builds_one_batched_request(monkeypatch):
    """HTTP client builds one batched request."""
    seen = {}

    class Response:
        """A fake ``urlopen`` response holding one GLEIF record."""

        def __enter__(self):
            """Enter the context; the response is its own handle."""
            return self

        def __exit__(self, *exc):
            """Leave the context without suppressing errors."""
            return False

        def read(self, *args):
            """The response body: one GLEIF record for ``A1``."""
            return json.dumps({"data": [record("A1", "Acme")]}).encode()

    def fake_urlopen(request, timeout):
        """Record the URL and timeout, then return the fake response."""
        seen["url"], seen["timeout"] = request.full_url, timeout
        return Response()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    found = asyncio.run(HttpGleifClient(timeout=3).lookup(["A1", "B2"]))
    assert "filter%5Blei%5D=A1%2CB2" in seen["url"]
    assert seen["timeout"] == 3
    assert list(found) == ["A1"]


def test_tiebreak_picks_candidate_with_closest_legal_name():
    """Tiebreak picks candidate with closest legal name."""
    client = FakeClient({"L-APPLE": "Apple Inc.", "L-WMT": "WALMART INC."})
    candidates = [match("Apple", "L-APPLE"), match("Walmart", "L-WMT")]
    result = asyncio.run(tiebreak("Wal Mart", candidates, client, threshold=0.8))
    assert result is not None
    assert result.match.entity.canonical_name == "Walmart"
    assert len(client.calls) == 1  # both candidates in one request


def test_tiebreak_returns_none_when_no_name_is_close_enough():
    """Tiebreak returns none when no name is close enough."""
    client = FakeClient({"L-WMT": "WALMART INC."})
    result = asyncio.run(
        tiebreak("Totally Different", [match("Walmart", "L-WMT")], client, 0.8)
    )
    assert result is None


def test_tiebreak_ignores_records_for_unrequested_leis():
    """Tiebreak ignores records for unrequested LEIs."""

    class Chatty(FakeClient):
        """A client that answers with a record nobody asked for."""

        async def lookup(self, leis):
            """Return a record for an LEI that was not requested."""
            return {"OTHER": GleifCompany("OTHER", "Wal Mart", "ACTIVE")}

    result = asyncio.run(
        tiebreak("Wal Mart", [match("Walmart", "L-WMT")], Chatty({}), 0.8)
    )
    assert result is None


def test_tiebreak_skips_candidates_without_lei():
    """Tiebreak skips candidates without LEI."""
    client = FakeClient({})
    assert asyncio.run(tiebreak("x", [match("Nolisted", None)], client, 0.8)) is None
    assert client.calls == []


def test_budget_blocks_tiebreak_when_spent():
    """Budget blocks tiebreak when spent."""
    client = FakeClient({"L-WMT": "WALMART INC."})
    budget = Budget(daily_limit=1)
    candidates = [match("Walmart", "L-WMT")]
    assert asyncio.run(tiebreak("Wal Mart", candidates, client, 0.8, budget))
    assert asyncio.run(tiebreak("Wal Mart", candidates, client, 0.8, budget)) is None
    assert len(client.calls) == 1


def test_budget_allows_up_to_the_limit():
    """Budget allows up to the limit."""
    budget = Budget(daily_limit=2)
    assert budget.try_spend(1)
    assert budget.try_spend(1)
    assert not budget.try_spend(1)

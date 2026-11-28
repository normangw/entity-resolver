"""Tests for the Wikidata fallback client, its cache and the endpoint path."""

import os
import urllib.error
import urllib.request
from email.message import Message
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_main import wait_ready

from entity_resolver.config import settings
from entity_resolver.main import app
from entity_resolver.wikidata import WikidataClient, WikidataUnavailable


def statement(qid: str, **extra: Any) -> dict[str, Any]:
    """A minimal item-valued Wikidata statement."""
    return {
        "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": qid}}},
        "rank": "normal",
        **extra,
    }


def fake_wikidata(
    hits: list[dict[str, Any]],
    claims: dict[str, dict[str, Any]],
    labels: dict[str, dict[str, str]],
):
    """A ``fetch`` replacement serving canned search, claims and label calls."""

    def fetch(params: dict[str, str]) -> dict[str, Any]:
        """Answer search, claims and entity requests from the canned data."""
        if params["action"] == "wbsearchentities":
            return {"search": hits}
        if params["action"] == "wbgetclaims":
            return {"claims": {"P31": claims.get(params["entity"], {}).get("P31", [])}}
        ids = params["ids"].split("|")
        if params["props"].startswith("claims"):
            return {"entities": {i: {"claims": claims.get(i, {})} for i in ids}}
        return {
            "entities": {
                i: {"labels": {"en": {"value": v}} if (v := labels.get(i)) else {}}
                for i in ids
            }
        }

    return fetch


def hit(qid: str, label: str) -> dict[str, Any]:
    """One ``wbsearchentities`` hit for ``qid`` labelled ``label``."""
    return {"id": qid, "label": label, "match": {"type": "label", "text": label}}


# Shaped like the real data: YouTube has no P749, only P127 (owned by), with one
# ended owner and Google as the single current one; Beats has P749 pointing at
# Apple.
YOUTUBE = fake_wikidata(
    [hit("Q866", "YouTube")],
    {
        "Q866": {
            "P127": [
                statement("Q112247183", qualifiers={"P582": [{}]}),
                statement("Q95", qualifiers={"P580": [{}]}),
            ]
        }
    },
    {"Q95": "Google"},
)
BEATS = fake_wikidata(
    [hit("Q1961036", "Beats Electronics")],
    {"Q1961036": {"P749": [statement("Q312")], "P127": [statement("Q312")]}},
    {"Q312": "Apple Inc."},
)


def test_youtube_resolves_to_google():
    """YouTube resolves to Google."""
    match = WikidataClient(fetch=YOUTUBE).lookup("YouTube")
    assert match is not None
    assert match.entity.canonical_name == "YouTube"
    assert match.entity.wikidata_id == "Q866"
    assert match.entity.parent_company == "Google"


def test_beats_electronics_resolves_to_apple():
    """Beats Electronics resolves to Apple."""
    match = WikidataClient(fetch=BEATS).lookup("Beats Electronics")
    assert match is not None
    assert match.entity.parent_company == "Apple Inc."


def test_hit_without_company_properties_is_skipped():
    """Hit without company properties is skipped."""
    fetch = fake_wikidata([hit("Q308", "Mercury")], {"Q308": {"P31": []}}, {})
    assert WikidataClient(fetch=fetch).lookup("Mercury") is None


def test_ended_and_deprecated_owners_are_ignored():
    """Ended and deprecated owners are ignored."""
    claims = {
        "Q1": {
            "P749": [
                statement("Q10", qualifiers={"P582": [{}]}),
                statement("Q11", rank="deprecated"),
                statement("Q12"),
            ]
        }
    }
    fetch = fake_wikidata(
        [hit("Q1", "Acme")], claims, {"Q10": "Old", "Q11": "Bad", "Q12": "Current"}
    )
    match = WikidataClient(fetch=fetch).lookup("Acme")
    assert match is not None
    assert match.entity.parent_company == "Current"


def test_search_hit_below_threshold_is_unresolved():
    """Search hit below threshold is unresolved."""
    fetch = fake_wikidata(
        [hit("Q1", "Zyxwv Holdings")], {"Q1": {"P749": [statement("Q2")]}}, {}
    )
    assert WikidataClient(fetch=fetch).lookup("YouTube") is None


def stake(fraction: float) -> dict[str, Any]:
    """A proportion (P1107) qualifier, as Wikidata stores it."""
    return {"P1107": [{"datavalue": {"value": {"amount": f"+{fraction}"}}}]}


def parent_of(name: str, claims: dict[str, dict[str, Any]], labels: dict[str, str]):
    """The parent the client reports for ``name`` given these claims."""
    fetch = fake_wikidata([hit("Q1", name)], {"Q1": {"P159": []}, **claims}, labels)
    match = WikidataClient(fetch=fetch).lookup(name)
    assert match is not None
    return match.entity.parent_company


def test_minority_shareholders_are_not_parents():
    # Shaped like Caterpillar: only 6-9% holders, all of them investment firms.
    """Minority shareholders are not parents."""
    owners = [
        statement("Q10", qualifiers=stake(0.0867)),
        statement("Q11", qualifiers=stake(0.081)),
    ]
    labels = {"Q10": "The Vanguard Group", "Q11": "State Street"}
    assert parent_of("Caterpillar", {"Q1": {"P127": owners}}, labels) is None


def test_several_unqualified_owners_are_ambiguous():
    # Shaped like Foxconn: two owners and nothing to say which one controls it.
    """Several unqualified owners are ambiguous."""
    owners = [statement("Q10"), statement("Q11")]
    labels = {"Q10": "Some Founder", "Q11": "The Vanguard Group"}
    assert parent_of("Foxconn", {"Q1": {"P127": owners}}, labels) is None


def test_a_person_is_never_the_parent():
    """A person is never the parent."""
    human = {"P31": [statement("Q5")]}
    claims = {"Q1": {"P127": [statement("Q10")]}, "Q10": human}
    assert parent_of("Spanx", claims, {"Q10": "Sara Blakely"}) is None


def test_majority_owner_is_the_parent():
    """Majority owner is the parent."""
    claims = {"Q1": {"P127": [statement("Q10", qualifiers=stake(0.72))]}}
    assert parent_of("Acme Works", claims, {"Q10": "Acme Holdings"}) == "Acme Holdings"


def test_parent_organization_beats_owned_by():
    """Parent organization beats owned by."""
    claims = {"Q1": {"P749": [statement("Q10")], "P127": [statement("Q11")]}}
    labels = {"Q10": "Real Parent", "Q11": "Other Owner"}
    assert parent_of("Acme Works", claims, labels) == "Real Parent"


def test_error_body_with_http_200_raises_unavailable(monkeypatch):
    """Error body with HTTP 200 raises unavailable."""

    class Reply:
        """A fake ``urlopen`` reply: HTTP 200 with a rate-limit error body."""

        def __enter__(self):
            """Enter the context; the reply is its own handle."""
            return self

        def __exit__(self, *exc):
            """Leave the context without suppressing errors."""
            return False

        def read(self, *args):
            """The reply body: a Wikidata rate-limit error."""
            return b'{"error": {"code": "ratelimited", "info": "slow down"}}'

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Reply())
    with pytest.raises(WikidataUnavailable, match="ratelimited"):
        WikidataClient().lookup("YouTube")


def test_parent_that_is_the_entitys_own_wrapper_is_skipped():
    # Shaped like WhatsApp: owned by "WhatsApp LLC", whose link to Meta has an
    # end date, so it is only used because the wrapper has nothing current.
    """Parent that is the entity's own wrapper is skipped."""
    fetch = fake_wikidata(
        [hit("Q1", "WhatsApp")],
        {
            "Q1": {"P127": [statement("Q2")]},
            "Q2": {"P749": [statement("Q3", qualifiers={"P582": [{}]})]},
        },
        {"Q2": "WhatsApp LLC", "Q3": "Meta Platforms"},
    )
    match = WikidataClient(fetch=fetch).lookup("WhatsApp")
    assert match is not None
    assert match.entity.parent_company == "Meta Platforms"


def test_wrapper_with_no_owner_leaves_parent_unknown():
    """Wrapper with no owner leaves parent unknown."""
    fetch = fake_wikidata(
        [hit("Q1", "WhatsApp")],
        {"Q1": {"P127": [statement("Q2")]}},
        {"Q2": "WhatsApp LLC"},
    )
    match = WikidataClient(fetch=fetch).lookup("WhatsApp")
    assert match is not None
    assert match.entity.parent_company is None


def test_company_with_no_owner_statement_resolves_without_parent():
    # Shaped like Instagram: Wikidata has a headquarters but no owner at all.
    """Company with no owner statement resolves without parent."""
    fetch = fake_wikidata(
        [hit("Q1", "Instagram")],
        {"Q1": {"P159": [statement("Q2")]}},
        {"Q2": "Menlo Park"},
    )
    match = WikidataClient(fetch=fetch).lookup("Instagram")
    assert match is not None
    assert match.entity.parent_company is None
    assert match.entity.headquarters == "Menlo Park"


def test_network_failure_raises_unavailable():
    """Network failure raises unavailable."""

    def down(params: dict[str, str]) -> dict[str, Any]:
        """Fail like a timed-out request."""
        raise TimeoutError("timed out")

    with pytest.raises(WikidataUnavailable):
        WikidataClient(fetch=down).lookup("YouTube")


def test_http_429_raises_unavailable():
    """HTTP 429 raises unavailable."""

    def throttled(params: dict[str, str]) -> dict[str, Any]:
        """Fail like a throttled request (HTTP 429)."""
        raise urllib.error.HTTPError(
            "https://www.wikidata.org", 429, "Too Many Requests", Message(), None
        )

    with pytest.raises(WikidataUnavailable):
        WikidataClient(fetch=throttled).lookup("YouTube")


def test_resolve_endpoint_falls_back_to_wikidata(monkeypatch):
    """Resolve endpoint falls back to Wikidata."""
    monkeypatch.setattr(settings, "wikidata_fallback", True)
    monkeypatch.setattr(
        "entity_resolver.main.WikidataClient",
        lambda timeout, threshold, **kw: WikidataClient(
            timeout, threshold, fetch=YOUTUBE
        ),
    )
    with TestClient(app) as client:
        wait_ready(client)
        data = client.post("/resolve", json={"company_name": "YouTube"}).json()
    assert data["status"] == "resolved"
    assert data["parent_company"] == "Google"
    assert data["source"] == "wikidata"


def test_resolve_endpoint_does_not_call_wikidata_by_default():
    """Resolve endpoint does not call Wikidata by default."""
    with TestClient(app) as client:
        wait_ready(client)
        data = client.post("/resolve", json={"company_name": "YouTube"}).json()
    assert data["status"] == "unresolved"
    assert data["source"] is None


class Counting:
    """Wraps a fetch and counts how many Wikidata requests it served."""

    def __init__(self, fetch):
        """Wrap ``fetch`` with a call counter at zero."""
        self._fetch = fetch
        self.calls = 0

    def __call__(self, params: dict[str, str]) -> dict[str, Any]:
        """Count the request and pass it on."""
        self.calls += 1
        return self._fetch(params)


def test_repeat_lookup_is_served_from_cache():
    """Repeat lookup is served from cache."""
    fetch = Counting(YOUTUBE)
    client = WikidataClient(fetch=fetch)
    first = client.lookup("YouTube")
    served = fetch.calls
    assert served > 0
    assert client.lookup("youtube") == first  # same normalized name
    assert fetch.calls == served


def test_not_found_is_cached_too():
    """Not found is cached too."""
    fetch = Counting(fake_wikidata([], {}, {}))
    client = WikidataClient(fetch=fetch)
    assert client.lookup("Zyxwv Quantum Bakery") is None
    assert client.lookup("Zyxwv Quantum Bakery") is None
    assert fetch.calls == 1


def test_failures_are_not_cached():
    """Failures are not cached."""
    attempts = 0

    def flaky(params: dict[str, str]) -> dict[str, Any]:
        """Time out on the first attempt, then answer normally."""
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise TimeoutError("timed out")
        return YOUTUBE(params)

    client = WikidataClient(fetch=flaky)
    with pytest.raises(WikidataUnavailable):
        client.lookup("YouTube")
    match = client.lookup("YouTube")
    assert match is not None
    assert match.entity.parent_company == "Google"


def test_cache_entry_expires_after_ttl():
    """Cache entry expires after TTL."""
    now = 1000.0
    fetch = Counting(YOUTUBE)
    client = WikidataClient(fetch=fetch, cache_ttl=60, clock=lambda: now)
    client.lookup("YouTube")
    served = fetch.calls
    now += 59
    client.lookup("YouTube")
    assert fetch.calls == served
    now += 2
    client.lookup("YouTube")
    assert fetch.calls > served


def test_cache_evicts_the_least_recently_used_name():
    """Cache evicts the least recently used name."""
    fetch = Counting(fake_wikidata([], {}, {}))
    client = WikidataClient(fetch=fetch, cache_size=2)
    for name in ("Alpha", "Beta"):
        client.lookup(name)
    client.lookup("Alpha")  # Beta is now the least recently used
    client.lookup("Gamma")  # evicts Beta
    before = fetch.calls
    client.lookup("Alpha")
    assert fetch.calls == before
    client.lookup("Beta")
    assert fetch.calls == before + 1


def test_zero_ttl_disables_the_cache():
    """Zero TTL disables the cache."""
    fetch = Counting(fake_wikidata([], {}, {}))
    client = WikidataClient(fetch=fetch, cache_ttl=0)
    client.lookup("Alpha")
    client.lookup("Alpha")
    assert fetch.calls == 2


@pytest.mark.skipif(not os.environ.get("RUN_LIVE_TESTS"), reason="hits real Wikidata")
@pytest.mark.parametrize(
    ("name", "parent"),
    [("YouTube", "Google"), ("Beats Electronics", "Apple Inc.")],
)
def test_live_wikidata_subsidiary_parents(name: str, parent: str):
    """Live Wikidata subsidiary parents."""
    match = WikidataClient().lookup(name)
    assert match is not None
    assert match.entity.parent_company == parent


def test_resolve_endpoint_returns_503_when_wikidata_is_down(monkeypatch):
    """Resolve endpoint returns 503 when Wikidata is down."""

    def down(params: dict[str, str]) -> dict[str, Any]:
        """Fail like a timed-out request."""
        raise TimeoutError("timed out")

    monkeypatch.setattr(settings, "wikidata_fallback", True)
    monkeypatch.setattr(
        "entity_resolver.main.WikidataClient",
        lambda timeout, threshold, **kw: WikidataClient(timeout, threshold, fetch=down),
    )
    with TestClient(app) as client:
        wait_ready(client)
        r = client.post("/resolve", json={"company_name": "YouTube"})
    assert r.status_code == 503


def test_resolve_endpoint_skips_wikidata_for_a_region_filter(monkeypatch):
    # Wikidata hits have no country, so a region request must not use them.
    """Resolve endpoint skips Wikidata for a region filter."""
    monkeypatch.setattr(settings, "wikidata_fallback", True)
    monkeypatch.setattr(
        "entity_resolver.main.WikidataClient",
        lambda timeout, threshold, **kw: WikidataClient(
            timeout, threshold, fetch=YOUTUBE
        ),
    )
    with TestClient(app) as client:
        wait_ready(client)
        data = client.post(
            "/resolve", json={"company_name": "YouTube", "region": "cn"}
        ).json()
    assert data["status"] == "unresolved"
    assert data["source"] is None


def test_same_name_prefers_most_documented_company_and_flags_ambiguity():
    """Same-name prefers most documented company and flags ambiguity."""
    fetch = fake_wikidata(
        [hit("Q1", "Siemens Limited"), hit("Q2", "Siemens")],
        {"Q1": {"P159": [statement("Q9")]}, "Q2": {"P159": [statement("Q9")]}},
        {},
    )

    def with_sitelinks(params: dict[str, str]) -> dict[str, Any]:
        """Answer normally, giving Q2 many more sitelinks than Q1."""
        out = fetch(params)
        if params["action"] == "wbgetentities" and params["props"].startswith("claims"):
            out["entities"]["Q1"]["sitelinks"] = {"enwiki": {}}
            out["entities"]["Q2"]["sitelinks"] = {f"w{n}": {} for n in range(40)}
        return out

    match = WikidataClient(threshold=0.9, fetch=with_sitelinks).lookup("Siemens")
    assert match is not None
    assert match.entity.wikidata_id == "Q2"
    assert match.ambiguous


def test_generic_word_never_reaches_wikidata():
    """Generic word never reaches Wikidata."""
    calls: list[str] = []

    class Spy:
        """A Wikidata client that records which names it was asked."""

        def lookup(self, name: str, language: str = "en"):
            """Record the name and find nothing."""
            calls.append(name)

    with TestClient(app) as client:
        wait_ready(client)
        app.state.wikidata = Spy()
        try:
            body = client.post("/resolve", json={"company_name": "Bank"}).json()
        finally:
            app.state.wikidata = None
    assert body["status"] == "unresolved"
    assert calls == []


def test_placeholder_cells_never_reach_wikidata():
    # Wikidata's search finds an electrical substation for "N/A" (#85).
    """Placeholder cells never reach Wikidata."""
    calls: list[str] = []

    class Spy:
        """A Wikidata client that records which names it was asked."""

        def lookup(self, name: str, language: str = "en"):
            """Record the name and find nothing."""
            calls.append(name)

    with TestClient(app) as client:
        wait_ready(client)
        app.state.wikidata = Spy()
        try:
            bodies = [
                client.post("/resolve", json={"company_name": junk}).json()
                for junk in ["N/A", "n/a", "#N/A", "n.a.", "NaN", "Null", "T.B.D."]
            ]
        finally:
            app.state.wikidata = None
    assert {b["status"] for b in bodies} == {"unresolved"}
    assert calls == []


def test_translated_name_goes_in_label_and_canonical_stays_english():
    """The label is fetched in the requested language (#113).

    Search runs with ``uselang=en``, so live Wikidata returns the English label on
    the hit and the Chinese text only as the matched alias. The fake does the same.
    """
    claims = {"Q160120": {"P159": [statement("Q9")]}}
    labels = {
        "Q160120": {"en": "Huawei", "zh": "华为"},
        "Q9": {"en": "Shenzhen", "zh": "深圳市"},
    }

    def fetch(params: dict[str, str]) -> dict[str, Any]:
        """Serve the search, claims and labels calls the way live Wikidata does."""
        if params["action"] == "wbsearchentities":
            found = {"type": "label", "language": "en", "text": "Huawei"}
            if params["search"] == "华为":
                found = {"type": "alias", "language": "zh", "text": "华为"}
            return {"search": [{"id": "Q160120", "label": "Huawei", "match": found}]}
        ids = params["ids"].split("|")
        if params["props"].startswith("claims"):
            return {"entities": {i: {"claims": claims.get(i, {})} for i in ids}}
        wanted = params["languages"].split("|")
        return {
            "entities": {
                i: {
                    "labels": {
                        lang: {"value": value}
                        for lang, value in labels.get(i, {}).items()
                        if lang in wanted
                    }
                }
                for i in ids
            }
        }

    for query in ("华为", "Huawei"):
        match = WikidataClient(threshold=0.9, fetch=fetch).lookup(query, "zh")
        assert match is not None
        assert match.entity.canonical_name == "Huawei"
        assert match.entity.label == "华为"
        assert match.entity.headquarters == "深圳市"


def test_label_is_empty_in_english_and_when_no_translation_exists():
    """``label`` is None for English, and for a language Wikidata has no label in."""
    claims = {"Q1": {"P452": [statement("Q2")]}}

    def fetch(params: dict[str, str]) -> dict[str, Any]:
        """Serve one company that has only an English label."""
        if params["action"] == "wbsearchentities":
            return {"search": [hit("Q1", "Acme")]}
        ids = params["ids"].split("|")
        if params["props"].startswith("claims"):
            return {"entities": {i: {"claims": claims.get(i, {})} for i in ids}}
        return {"entities": {i: {"labels": {"en": {"value": "Acme"}}} for i in ids}}

    for language in ("en", "ja"):
        match = WikidataClient(fetch=fetch).lookup("Acme", language)
        assert match is not None
        assert match.entity.canonical_name == "Acme"
        assert match.entity.label is None


def test_search_is_always_english_and_reads_more_hits():
    """Search is always English and reads more hits."""
    seen: list[dict[str, str]] = []
    base = YOUTUBE

    def spy(params: dict[str, str]) -> dict[str, Any]:
        """Record every search request, then answer normally."""
        if params["action"] == "wbsearchentities":
            seen.append(params)
        return base(params)

    WikidataClient(fetch=spy).lookup("YouTube", language="ja")
    assert seen[0]["language"] == "en"
    assert int(seen[0]["limit"]) > 8


def test_buildings_and_universities_are_not_companies():
    """Buildings and universities are not companies."""
    fetch = fake_wikidata(
        [hit("Q9188", "Empire State Building")],
        {"Q9188": {"P127": [statement("Q1")], "P31": [statement("Q11303")]}},
        {"Q1": "Empire State Realty Trust"},
    )
    assert WikidataClient(fetch=fetch).lookup("Empire State Building") is None


def test_a_non_company_name_does_not_fall_through_to_a_related_hit():
    # "georgetown university" found Georgetown University Press and "united
    # nations" found the Security Council once the exact hits were skipped (#78).
    """A non-company name does not fall through to a related hit."""
    fetch = fake_wikidata(
        [
            hit("Q333886", "Georgetown University"),
            hit("Q5547060", "Georgetown University Press"),
        ],
        {
            "Q333886": {"P159": [statement("Q61")], "P31": [statement("Q3918")]},
            "Q5547060": {"P749": [statement("Q333886")]},
        },
        {"Q333886": "Georgetown University", "Q61": "Washington, D.C."},
    )
    assert WikidataClient(fetch=fetch).lookup("georgetown university") is None


def test_a_company_that_matches_best_still_wins_over_a_skipped_hit():
    """A company that matches best still wins over a skipped hit."""
    fetch = fake_wikidata(
        [
            hit("Q5547060", "Georgetown University Press"),
            hit("Q333886", "Georgetown University"),
        ],
        {
            "Q333886": {"P159": [statement("Q61")], "P31": [statement("Q3918")]},
            "Q5547060": {"P749": [statement("Q333886")]},
        },
        {"Q333886": "Georgetown University", "Q61": "Washington, D.C."},
    )
    match = WikidataClient(fetch=fetch).lookup("Georgetown University Press")
    assert match is not None
    assert match.entity.wikidata_id == "Q5547060"


def test_eval_non_companies_are_skipped_by_class():
    # Classes of the non_company eval queries that still resolved (#112, #78).
    """Eval non companies are skipped by class."""
    for qid, name, cls in [
        ("Q458", "European Union", "Q1335818"),
        ("Q7164", "World Bank", "Q1345691"),
        ("Q3112539", "City of Chicago", "Q97234439"),
        ("Q470110", "American Red Cross", "Q1968122"),
    ]:
        fetch = fake_wikidata(
            [hit(qid, name)],
            {qid: {"P159": [statement("Q1")], "P31": [statement(cls)]}},
            {"Q1": "Somewhere"},
        )
        assert WikidataClient(fetch=fetch).lookup(name) is None, name

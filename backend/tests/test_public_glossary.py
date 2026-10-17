"""The public glossary: server-rendered pages without sign-in, searchable in every language, safe against injected text."""

from __future__ import annotations

import json
import re

from app.core.config import settings
from app.seed.terms import TERMS


def test_every_term_has_the_four_languages_and_a_definition_in_two():
    assert len(TERMS) >= 40 and len({t["slug"] for t in TERMS}) == len(TERMS)
    for t in TERMS:
        assert re.fullmatch(r"[a-z0-9-]+", t["slug"]), t["slug"]
        assert re.search("[A-Za-z]", t["en"]) and re.search("[؀-ۿ]", t["ar"]) and re.search("[A-Za-z]", t["de"]) and re.search("[Ѐ-ӿ]", t["ru"]), t["slug"]
        assert len(t["def"]["en"]) > 30 and re.search("[؀-ۿ]", t["def"]["ar"]), t["slug"]


def test_the_index_is_public_lists_the_terms_and_says_it_is_a_draft(client):
    r = client.get("/glossary")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "public" in r.headers["cache-control"]
    assert "Myocardial infarction" in r.text and "احتشاء عضلة القلب" in r.text and "Herzinfarkt" in r.text and "инфаркт миокарда" in r.text
    assert "not been checked by a physician" in r.text and '<link rel="canonical"' in r.text and 'lang="en"' in r.text


def test_the_search_finds_a_term_in_any_language(client):
    assert "Pneumonia" in client.get("/glossary", params={"q": "pneumo"}).text
    arabic = client.get("/glossary", params={"q": "الربو"}).text
    assert "Asthma" in arabic and "Pneumonia" not in arabic
    assert "Schlaganfall" in client.get("/glossary", params={"q": "schlag"}).text
    assert "Sepsis" in client.get("/glossary", params={"q": "сепсис"}).text
    assert "No term found" in client.get("/glossary", params={"q": "zzzzqqq"}).text


def test_a_term_page_shows_all_four_languages_with_the_right_direction_and_structured_data(client):
    r = client.get("/glossary/stroke")
    assert r.status_code == 200
    assert 'lang="ar" dir="rtl"' in r.text and "Schlaganfall" in r.text and "инсульт" in r.text and "السكتة الدماغية" in r.text
    assert "<title>Stroke in Arabic, German and Russian" in r.text and 'href="/register"' in r.text
    block = re.search(r'<script type="application/ld\+json">(.*?)</script>', r.text, re.S).group(1)
    data = json.loads(block)
    assert data["@type"] == "DefinedTerm" and data["name"] == "Stroke" and "Schlaganfall" in data["alternateName"]
    assert client.get("/glossary/not-a-term").status_code == 404


def test_the_search_text_is_escaped(client):
    r = client.get("/glossary", params={"q": '"><script>alert(1)</script>'})
    assert r.status_code == 200 and "<script>alert(1)</script>" not in r.text and "&lt;script&gt;" in r.text


def test_the_sitemap_lists_the_glossary_and_robots_does_not_hide_it(client):
    sm = client.get("/sitemap.xml")
    if sm.status_code == 200:  # the sitemap exists when the web app is built
        assert "/glossary/myocardial-infarction" in sm.text and "<loc>" in sm.text
    robots = client.get("/robots.txt")
    if robots.status_code == 200:
        assert "Disallow: /glossary" not in robots.text


def test_the_public_pages_are_rate_limited_per_address(client, monkeypatch):
    """Found by the stress test: /glossary reads the database and had no limit, so one script could keep the site busy."""
    from app.core.ratelimit import limiter

    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_DEFAULT_PER_MIN", 5)
    limiter.reset()
    try:
        codes = [client.get("/glossary/stroke").status_code for _ in range(8)]
        assert codes[:5] == [200] * 5 and codes[5:] == [429] * 3
        assert client.get("/api/health/live").status_code == 200  # other addresses are not affected by the bucket of the pages
    finally:
        limiter.reset()

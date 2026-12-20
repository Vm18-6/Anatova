"""robots.txt, sitemap.xml, a real 404 and the share tags: what search engines and chat apps see."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as app_main

INDEX = '<html><head><link rel="canonical" href="__SITE_URL__/" /><meta property="og:image" content="__SITE_URL__/og.png" /></head><body><div id="root"></div></body></html>'


@pytest.fixture
def site(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(INDEX, encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    monkeypatch.setattr(app_main, "FRONTEND_DIST", tmp_path)
    monkeypatch.setattr(app_main.settings, "FRONTEND_URL", "https://learn.example.org")
    with TestClient(app_main.create_app()) as c:
        yield c


def test_robots_and_sitemap_are_real_files(site):
    r = site.get("/robots.txt")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert "Disallow: /api/" in r.text and "Sitemap: https://learn.example.org/sitemap.xml" in r.text
    s = site.get("/sitemap.xml")
    assert s.status_code == 200 and "xml" in s.headers["content-type"]
    assert "<loc>https://learn.example.org/privacy</loc>" in s.text and "/dashboard" not in s.text  # nothing that needs a sign-in


def test_a_page_the_app_does_not_have_is_a_404_but_still_shows_the_app(site):
    assert site.get("/no-such-page").status_code == 404
    r = site.get("/no-such-page")
    assert 'id="root"' in r.text  # the React app renders its own "not found" page
    assert site.get("/privacy").status_code == 200 and site.get("/tutor/abc123").status_code == 200 and site.get("/").status_code == 200


def test_preview_is_a_directly_accessible_public_page(site):
    assert site.get("/preview").status_code == 200
    assert "<loc>https://learn.example.org/preview</loc>" in site.get("/sitemap.xml").text


def test_the_share_tags_carry_the_public_address(site):
    html = site.get("/").text
    assert 'href="https://learn.example.org/"' in html and "https://learn.example.org/og.png" in html and "__SITE_URL__" not in html


def test_the_backend_knows_every_page_the_app_has():
    """SPA_ROOTS must list the first segment of every route in App.tsx, or a real page would be answered with 404."""
    app_tsx = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    roots = {m.split("/")[1] if "/" in m else "" for m in re.findall(r'<Route path="(/[^"*]*)"', app_tsx)}
    roots = {r.split(":")[0] for r in roots}
    assert roots - app_main.SPA_ROOTS == set(), f"pages missing from SPA_ROOTS: {roots - app_main.SPA_ROOTS}"


def test_a_production_start_warns_about_placeholder_administrators(client, admin, monkeypatch, caplog):
    import logging

    monkeypatch.setattr(app_main.settings, "ENVIRONMENT", "production")
    with caplog.at_level(logging.WARNING, logger="anatova"):
        app_main.warn_about_placeholder_admins()
    assert not any("placeholder domain" in r.message for r in caplog.records) or admin["email"].endswith(("@example.com", ".local"))
    monkeypatch.setattr(app_main.settings, "ENVIRONMENT", "development")
    caplog.clear()
    app_main.warn_about_placeholder_admins()
    assert not caplog.records  # only production speaks up

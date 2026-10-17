"""Public glossary pages: a medical term in English, Arabic, German and Russian with a short definition, readable without signing in (and by search engines).

Server-rendered HTML (the web app is a single-page app that search engines cannot index well), small and cacheable, with the term as structured data. The texts are a draft
(see app/seed/terms.py) and the page says so; there is no personal data and no tracking. Mounted at /glossary, outside the API.
"""

from __future__ import annotations

import json
import re
import unicodedata
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from app.core.config import settings
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import glossary

router = APIRouter(include_in_schema=False)

LANGS = (("en", "English", "ltr"), ("ar", "العربية", "rtl"), ("de", "Deutsch", "ltr"), ("ru", "Русский", "ltr"))
STYLE = ("body{font-family:system-ui,Segoe UI,Roboto,sans-serif;margin:0;background:#f4f8f7;color:#12302b;line-height:1.55}main{max-width:820px;margin:0 auto;padding:1.2rem 1rem 3rem}"
         "a{color:#0f766e}h1{font-size:1.6rem;margin:.2rem 0 1rem}table{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden}"
         "td,th{padding:.55rem .7rem;border-bottom:1px solid #e2ecea;text-align:start;vertical-align:top}.card{background:#fff;border-radius:12px;padding:1rem 1.2rem;margin:1rem 0}"
         ".muted{color:#5b7470;font-size:.9rem}.cta{display:inline-block;background:#0f766e;color:#fff;padding:.6rem 1.1rem;border-radius:8px;text-decoration:none;margin-top:.5rem}"
         "input{padding:.55rem .7rem;border:1px solid #b9ccc8;border-radius:8px;min-width:220px}button{padding:.55rem 1rem;border:0;background:#0f766e;color:#fff;border-radius:8px}")
DRAFT = "Draft study material: the translations and definitions have not been checked by a physician yet. Not medical advice."


def base(request: Request) -> str:
    return (settings.frontend_url or str(request.base_url)).rstrip("/")


def paths(db: Session) -> list[str]:
    """The public addresses of the glossary (for the sitemap)."""
    return ["/glossary"] + [f"/glossary/{t['slug']}" for t in glossary.all_terms(db)]


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = re.sub("[ً-ٰٟ]", "", s)  # Arabic marks
    return "".join(c for c in s if not unicodedata.combining(c)).replace("ё", "е")


def _page(title: str, description: str, body: str, canonical: str, extra_head: str = "") -> HTMLResponse:
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title>'
            f'<meta name="description" content="{escape(description)}"><link rel="canonical" href="{escape(canonical)}">'
            f'<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(description)}"><meta name="robots" content="index,follow">{extra_head}'
            f"<style>{STYLE}</style></head><body><main>{body}"
            f'<p class="muted">{escape(DRAFT)}</p></main></body></html>')
    return HTMLResponse(html, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/glossary", response_class=HTMLResponse)
def index(request: Request, q: str = "", db: Session = Depends(get_db)):
    q = q.strip()[:60]
    TERMS = glossary.all_terms(db)
    terms = [t for t in TERMS if not q or any(_norm(q) in _norm(t[k]) for k, _, _ in LANGS)]
    rows = "".join(
        f'<tr><td><a href="/glossary/{t["slug"]}">{escape(t["en"])}</a></td><td dir="rtl" lang="ar">{escape(t["ar"])}</td><td lang="de">{escape(t["de"])}</td><td lang="ru">{escape(t["ru"])}</td></tr>'
        for t in terms)
    body = (f'<p><a href="/">ANATOVA</a></p><h1>Medical glossary: English, Arabic, German, Russian</h1>'
            f'<form method="get" action="/glossary"><input name="q" value="{escape(q)}" placeholder="Search a term in any language" aria-label="Search" maxlength="60"> <button>Search</button></form>'
            f'<p class="muted">{len(terms)} of {len(TERMS)} terms.</p>'
            f'<table><thead><tr>{"".join(f"<th>{n}</th>" for _, n, _ in LANGS)}</tr></thead><tbody>{rows or "<tr><td colspan=4>No term found.</td></tr>"}</tbody></table>'
            f'<div class="card"><strong>Practise for free.</strong> ANATOVA has a case of the day, a weekly challenge and study groups.<br><a class="cta" href="/register">Start learning</a></div>')
    return _page("Medical glossary in English, Arabic, German and Russian | ANATOVA", "Medical terms with their English, Arabic, German and Russian equivalents and a short definition.", body, f"{base(request)}/glossary")


@router.get("/glossary/{slug}", response_class=HTMLResponse)
def term(slug: str, request: Request, db: Session = Depends(get_db)):
    t = glossary.get(db, slug)
    if not t:
        raise HTTPException(404, "Term not found")
    rows = "".join(f'<tr><th scope="row">{n}</th><td lang="{c}" dir="{d}">{escape(t[c])}</td></tr>' for c, n, d in LANGS)
    ld = json.dumps({"@context": "https://schema.org", "@type": "DefinedTerm", "name": t["en"], "description": t["def"]["en"], "inDefinedTermSet": f"{base(request)}/glossary",
                     "alternateName": [t["ar"], t["de"], t["ru"]]}, ensure_ascii=False).replace("<", "\\u003c")
    body = (f'<p><a href="/glossary">&larr; Glossary</a></p><h1>{escape(t["en"])}</h1><table><tbody>{rows}</tbody></table>'
            f'<div class="card"><p>{escape(t["def"]["en"])}</p><p lang="ar" dir="rtl">{escape(t["def"]["ar"])}</p></div>'
            f'<div class="card"><strong>Practise this on ANATOVA.</strong> Questions, a case of the day and a weekly challenge.<br><a class="cta" href="/register">Start learning</a></div>')
    title = f'{t["en"]} in Arabic, German and Russian | ANATOVA glossary'
    return _page(title, f'{t["en"]}: {t["ar"]} / {t["de"]} / {t["ru"]}. {t["def"]["en"]}', body, f"{base(request)}/glossary/{slug}", f'<script type="application/ld+json">{ld}</script>')

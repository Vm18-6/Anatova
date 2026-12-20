"""Public glossary, served as HTML. Published language choices do not change stored terms."""
from __future__ import annotations

import json
import unicodedata
from html import escape
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.languages import ACTIVE_LANGUAGES, active_language
from app.db.session import get_db
from app.services import glossary

router = APIRouter(include_in_schema=False)
LANGS = ACTIVE_LANGUAGES
LANG_LABELS = {'en': 'English', 'ru': 'Русский', 'ar': 'العربية', 'de': 'Deutsch'}
STYLE = ("body{font-family:system-ui,Segoe UI,Roboto,sans-serif;margin:0;background:#f4f8f7;color:#12302b;line-height:1.55}main{max-width:820px;margin:0 auto;padding:1.2rem 1rem 3rem}"
         "a{color:#0f766e}h1{font-size:1.6rem;margin:.2rem 0 1rem}table{width:100%;border-collapse:collapse;background:#fff;border-radius:12px;overflow:hidden}"
         "td,th{padding:.55rem .7rem;border-bottom:1px solid #e2ecea;text-align:start;vertical-align:top;overflow-wrap:anywhere}.card{background:#fff;border-radius:12px;padding:1rem 1.2rem;margin:1rem 0}"
         ".muted{color:#4b665e;font-size:.9rem}.cta{display:inline-block;background:#0f766e;color:#fff;padding:.6rem 1.1rem;border-radius:8px;text-decoration:none;margin-top:.5rem}"
         "input{padding:.55rem .7rem;border:1px solid #b9ccc8;border-radius:8px;width:min(18rem,61vw);margin-right:.4rem}button{padding:.55rem 1rem;border:0;background:#0f766e;color:#fff;border-radius:8px}nav{display:flex;justify-content:space-between;margin-bottom:1rem}")
LABELS = {
    'en': {'title': 'Medical glossary: English and Russian', 'search': 'Search', 'placeholder': 'Search in English or Russian', 'en': 'English', 'ru': 'Russian', 'none': 'No term found.',
           'terms': '{count} of {total} terms', 'start': 'Try a practice question', 'draft': 'Study glossary. Translations and definitions are not all clinician-reviewed. Not medical advice.',
           'desc': 'Medical terms in English and Russian.', 'back': 'Glossary', 'definition': 'Definition'},
    'ru': {'title': 'Медицинский словарь: английский и русский', 'search': 'Найти', 'placeholder': 'Введите термин на английском или русском', 'en': 'Английский', 'ru': 'Русский', 'none': 'Термины не найдены.',
           'terms': '{count} из {total}', 'start': 'Попробовать тренировочный вопрос', 'draft': 'Учебный словарь. Не все переводы и определения проверены врачом. Не является медицинской консультацией.',
           'desc': 'Медицинские термины на английском и русском языках.', 'back': 'Словарь', 'definition': 'Определение (на английском)'},
}


def base(request: Request) -> str:
    return (settings.frontend_url or str(request.base_url)).rstrip('/')


def paths(db: Session) -> list[str]:
    return ['/glossary'] + [f"/glossary/{t['slug']}" for t in glossary.all_terms(db)]


def _norm(s: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', s.casefold()) if not unicodedata.combining(c))


def _link(path: str, lang: str, q: str = '') -> str:
    params = {k: v for k, v in [('lang', lang if lang != 'en' else ''), ('q', q)] if v}
    return escape(path + ('?' + urlencode(params) if params else ''), quote=True)


def _nav(path: str, lang: str, q: str = '') -> str:
    links = []
    for code in LANGS:
        current = ' aria-current="page"' if lang == code else ''
        links.append(f'<a lang="{code}" href="{_link(path, code, q)}"{current}>{LANG_LABELS[code]}</a>')
    return f'<nav aria-label="ANATOVA"><a href="/">ANATOVA</a><span>{" · ".join(links)}</span></nav>'


def _term_cell(t: dict, code: str, lang: str) -> str:
    # In the launch configuration English names link to detail rows. When
    # re-enabled, the archived columns keep their own script and direction.
    content = escape(t[code])
    if code == 'en':
        content = f'<a href="{_link("/glossary/" + t["slug"], lang)}">{content}</a>'
    direction = 'rtl' if code == 'ar' else 'ltr'
    return f'<td lang="{code}" dir="{direction}">{content}</td>'


def _page(title: str, description: str, body: str, canonical: str, lang: str, extra_head: str = '') -> HTMLResponse:
    html = (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title>'
            f'<meta name="description" content="{escape(description)}"><link rel="canonical" href="{escape(canonical)}">'
            f'<meta property="og:title" content="{escape(title)}"><meta property="og:description" content="{escape(description)}"><meta name="robots" content="index,follow">{extra_head}'
            f'<style>{STYLE}</style></head><body><main>{body}<p class="muted">{escape(LABELS.get(lang, LABELS["en"])["draft"])}</p></main></body></html>')
    return HTMLResponse(html, headers={'Cache-Control': 'public, max-age=3600'})


@router.get('/glossary', response_class=HTMLResponse)
def index(request: Request, q: str = '', lang: str = 'en', db: Session = Depends(get_db)):
    lang = active_language(lang)
    labels = LABELS.get(lang, LABELS['en'])
    q = q.strip()[:60]
    all_terms = glossary.all_terms(db)
    terms = [t for t in all_terms if not q or any(_norm(q) in _norm(t[k]) for k in LANGS)]
    rows = ''.join('<tr>' + ''.join(_term_cell(t, code, lang) for code in LANGS) + '</tr>' for t in terms)
    table = rows or f'<tr><td colspan="{len(LANGS)}">{escape(labels["none"])}</td></tr>'
    headings = ''.join(f'<th scope="col">{escape(labels.get(code, LANG_LABELS[code]))}</th>' for code in LANGS)
    body = (f'{_nav("/glossary", lang, q)}<h1>{escape(labels["title"])}</h1>'
            f'<form method="get" action="/glossary"><input type="hidden" name="lang" value="{lang}"><input type="search" name="q" value="{escape(q)}" placeholder="{escape(labels["placeholder"])}" aria-label="{escape(labels["search"])}" maxlength="60"><button>{escape(labels["search"])}</button></form>'
            f'<p class="muted">{labels["terms"].format(count=len(terms), total=len(all_terms))}</p>'
            f'<table><thead><tr>{headings}</tr></thead><tbody>{table}</tbody></table>'
            f'<a class="cta" href="/preview">{labels["start"]}</a>')
    return _page(labels['title'] + ' | ANATOVA', labels['desc'], body, f'{base(request)}/glossary', lang)


@router.get('/glossary/{slug}', response_class=HTMLResponse)
def term(slug: str, request: Request, lang: str = 'en', db: Session = Depends(get_db)):
    lang = active_language(lang)
    labels = LABELS.get(lang, LABELS['en'])
    t = glossary.get(db, slug)
    if not t:
        raise HTTPException(404, 'Term not found')
    path = '/glossary/' + slug
    rows = ''.join(f'<tr><th scope="row">{labels.get(c, LANG_LABELS[c])}</th>{_term_cell(t, c, lang)}</tr>' for c in LANGS)
    definition = t['def']['en']
    ld = json.dumps({'@context': 'https://schema.org', '@type': 'DefinedTerm', 'name': t['en'], 'description': definition, 'inDefinedTermSet': f'{base(request)}/glossary', 'alternateName': [t[c] for c in LANGS if c != 'en']}, ensure_ascii=False).replace('<', '\\u003c')
    body = (f'{_nav(path, lang)}<p><a href="{_link("/glossary", lang)}">&larr; {labels["back"]}</a></p><h1>{escape(t[lang])}</h1><table><tbody>{rows}</tbody></table>'
            f'<div class="card"><strong>{labels["definition"]}</strong><p lang="en">{escape(definition)}</p></div><a class="cta" href="/preview">{labels["start"]}</a>')
    return _page(f'{t[lang]} | ANATOVA', f'{t["en"]} / {t["ru"]}. {definition}', body, f'{base(request)}{path}', lang, f'<script type="application/ld+json">{ld}</script>')

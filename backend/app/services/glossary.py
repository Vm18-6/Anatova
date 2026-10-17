"""The public glossary terms, kept in the database so an administrator can add, edit, hide and delete them (the shipped terms in app/seed/terms.py are copied in the first time)."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import GlossaryTerm
from app.seed.terms import TERMS
from app.services import tombstones

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$")
FIELDS = ("en", "ar", "de", "ru")
MAX_TEXT = 300
MAX_DEF = 800


def ensure_seeded(db: Session) -> None:
    have = set(db.scalars(select(GlossaryTerm.slug))) | tombstones.deleted(db, "glossary")
    added = False
    for n, t in enumerate(TERMS):
        if t["slug"] not in have:
            db.add(GlossaryTerm(slug=t["slug"], data=t, published=True, origin="seed", sort_order=n))
            added = True
    if added:
        tombstones.commit_seed(db)


def all_terms(db: Session, *, include_hidden: bool = False) -> list[dict]:
    ensure_seeded(db)
    q = select(GlossaryTerm).order_by(GlossaryTerm.sort_order, GlossaryTerm.slug)
    if not include_hidden:
        q = q.where(GlossaryTerm.published.is_(True))
    return [r.data for r in db.scalars(q)]


def get(db: Session, slug: str) -> dict | None:
    ensure_seeded(db)
    r = db.get(GlossaryTerm, slug)
    return r.data if r and r.published else None


def validate(slug: str, data: dict) -> list[str]:
    if not SLUG_RE.match(slug):
        return ["The term id must be 3-80 characters: lower-case letters, digits and dashes (for example heart-failure)."]
    bad: list[str] = []
    if not isinstance(data, dict):
        return ["The term must be an object"]
    if data.get("slug") != slug:
        bad.append(f"slug must be '{slug}'")
    for f in FIELDS:
        v = data.get(f)
        if not isinstance(v, str) or not v.strip():
            bad.append(f"{f} (the term in that language) is required")
        elif len(v) > MAX_TEXT:
            bad.append(f"{f} is longer than {MAX_TEXT} characters")
    d = data.get("def")
    if not isinstance(d, dict):
        bad.append("def must have en and ar")
    else:
        for f in ("en", "ar"):
            v = d.get(f)
            if not isinstance(v, str) or not v.strip():
                bad.append(f"def.{f} (the definition) is required")
            elif len(v) > MAX_DEF:
                bad.append(f"def.{f} is longer than {MAX_DEF} characters")
    return bad

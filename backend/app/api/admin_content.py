"""Lessons and glossary terms: an administrator can list, read, add, change, hide and delete them.

Both live in the database (the shipped ones are copied in the first time). A lesson can only be published when every one of its claims is backed by its quote
(`lessons.check_offline`); a draft only needs a sound structure. Deleting a shipped item is remembered (see app/services/tombstones.py) so it does not come back."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import audit, require_admin
from app.db.models import GlossaryTerm, Lesson, User
from app.db.session import get_db
from app.services import glossary, lessons, tombstones

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class ItemIn(BaseModel):
    data: dict
    published: bool = False


def _problems(items: list[str]) -> HTTPException:
    return HTTPException(422, {"message": "The content has problems", "problems": items})


# ------------------------------------------------------------------ lessons


@router.get("/lessons")
def list_lessons(db: Session = Depends(get_db)):
    lessons.ensure_seeded(db)
    out = []
    for r in db.scalars(select(Lesson).order_by(Lesson.created_at, Lesson.slug)):
        d = r.data or {}
        steps = d.get("steps") or []
        try:
            issues = len(lessons.validate(r.slug, d, publish=True))
        except Exception:  # noqa: BLE001 - a broken draft is listed, not hidden
            issues = -1
        out.append({"slug": r.slug, "title": d.get("title"), "specialty": d.get("specialty"), "minutes": d.get("minutes"), "steps": len(steps),
                    "checks": sum(len(s.get("checks", [])) for s in steps if isinstance(s, dict)), "published": r.published, "origin": r.origin, "problems": issues, "updated_at": r.updated_at})
    return {"items": out}


@router.get("/lessons/{slug}")
def read_lesson(slug: str, db: Session = Depends(get_db)):
    lessons.ensure_seeded(db)
    r = db.get(Lesson, slug)
    if not r:
        raise HTTPException(404, "Lesson not found")
    return {"slug": r.slug, "data": r.data, "published": r.published, "origin": r.origin}


@router.put("/lessons/{slug}")
def save_lesson(slug: str, body: ItemIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    problems = lessons.validate(slug, body.data, publish=body.published)
    if problems:
        raise _problems(problems)
    lessons.ensure_seeded(db)
    r = db.get(Lesson, slug)
    created = r is None
    data = {**body.data, "published": body.published}
    if created:
        tombstones.unmark(db, "lessons", slug)
        db.add(Lesson(slug=slug, data=data, published=body.published, origin="admin"))
    else:
        r.data, r.published = data, body.published
    db.commit()
    audit(db, request, admin.id, "admin.lesson_created" if created else "admin.lesson_saved", "lesson", slug, published=body.published)
    return {"slug": slug, "published": body.published, "created": created}


@router.delete("/lessons/{slug}", status_code=204)
def delete_lesson(slug: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    lessons.ensure_seeded(db)
    r = db.get(Lesson, slug)
    if not r:
        raise HTTPException(404, "Lesson not found")
    if r.origin == "seed":
        tombstones.mark(db, "lessons", slug)
    db.delete(r)
    db.commit()
    audit(db, request, admin.id, "admin.lesson_deleted", "lesson", slug, origin=r.origin)


# ------------------------------------------------------------------ glossary


@router.get("/glossary")
def list_terms(db: Session = Depends(get_db)):
    glossary.ensure_seeded(db)
    rows = db.scalars(select(GlossaryTerm).order_by(GlossaryTerm.sort_order, GlossaryTerm.slug))
    return {"items": [{"slug": r.slug, "en": (r.data or {}).get("en"), "ar": (r.data or {}).get("ar"), "de": (r.data or {}).get("de"), "ru": (r.data or {}).get("ru"),
                       "published": r.published, "origin": r.origin} for r in rows]}


@router.get("/glossary/{slug}")
def read_term(slug: str, db: Session = Depends(get_db)):
    glossary.ensure_seeded(db)
    r = db.get(GlossaryTerm, slug)
    if not r:
        raise HTTPException(404, "Term not found")
    return {"slug": r.slug, "data": r.data, "published": r.published, "origin": r.origin}


@router.put("/glossary/{slug}")
def save_term(slug: str, body: ItemIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    problems = glossary.validate(slug, body.data)
    if problems:
        raise _problems(problems)
    glossary.ensure_seeded(db)
    r = db.get(GlossaryTerm, slug)
    created = r is None
    if created:
        tombstones.unmark(db, "glossary", slug)
        last = db.scalar(select(GlossaryTerm.sort_order).order_by(GlossaryTerm.sort_order.desc()).limit(1)) or 0
        db.add(GlossaryTerm(slug=slug, data=body.data, published=body.published, origin="admin", sort_order=last + 1))
    else:
        r.data, r.published = body.data, body.published
    db.commit()
    audit(db, request, admin.id, "admin.glossary_created" if created else "admin.glossary_saved", "glossary_term", slug, published=body.published)
    return {"slug": slug, "published": body.published, "created": created}


@router.delete("/glossary/{slug}", status_code=204)
def delete_term(slug: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    glossary.ensure_seeded(db)
    r = db.get(GlossaryTerm, slug)
    if not r:
        raise HTTPException(404, "Term not found")
    if r.origin == "seed":
        tombstones.mark(db, "glossary", slug)
    db.delete(r)
    db.commit()
    audit(db, request, admin.id, "admin.glossary_deleted", "glossary_term", slug, origin=r.origin)

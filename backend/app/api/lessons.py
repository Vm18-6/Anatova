from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.localize import LocalizedRoute
from app.core.deps import get_current_user
from app.db.models import User
from app.services import lessons

router = APIRouter(prefix="/lessons", tags=["lessons"], route_class=LocalizedRoute)


class CheckIn(BaseModel):
    check_id: str = Field(min_length=1, max_length=40)
    choice: str = Field(min_length=1, max_length=2)


def _lesson(slug: str) -> dict:
    lesson = lessons.published().get(slug)
    if not lesson:
        raise HTTPException(404, "Lesson not found")
    return lesson


@router.get("")
def list_lessons(user: User = Depends(get_current_user)):
    return {"items": [
        {"slug": s, "title": x["title"], "summary": x["summary"], "specialty": x["specialty"], "minutes": x["minutes"], "steps": len(x["steps"]),
         "checks": sum(len(st.get("checks", [])) for st in x["steps"]), "source": x["source"]}
        for s, x in lessons.published().items()
    ]}


@router.get("/{slug}")
def get_lesson(slug: str, user: User = Depends(get_current_user)):
    """The lesson with its cited claims; the correct answers of the checkpoints are not included (see POST .../check)."""
    return lessons.public_view(_lesson(slug))


@router.post("/{slug}/check")
def check_answer(slug: str, body: CheckIn, user: User = Depends(get_current_user)):
    for st in _lesson(slug)["steps"]:
        for q in st.get("checks", []):
            if q["id"] == body.check_id:
                return {"check_id": q["id"], "correct": body.choice == q["correct"], "correct_key": q["correct"], "explanation": q["explanation"], "claim": q["claim"]}
    raise HTTPException(404, "Checkpoint not found")

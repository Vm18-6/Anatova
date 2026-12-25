from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.deps import get_current_user
from app.db.models import User
from app.services import guides

router = APIRouter(prefix="/guides", tags=["guides"])


@router.get("/{subject}/{topic}")
def get_guide(subject: str, topic: str, lang: str = Query("en", max_length=5), user: User = Depends(get_current_user)):
    g = guides.view(subject, topic, lang)
    if not g:
        raise HTTPException(404, "Guide not found")
    return g

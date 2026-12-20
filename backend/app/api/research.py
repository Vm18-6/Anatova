from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.languages import ACTIVE_LANGUAGE_PATTERN
from app.ai.prompts import detect_language
from app.core.deps import feature_required, get_current_user
from app.db.models import Citation, MedicalSource, ResearchRun, SearchHistory, User
from app.db.session import get_db
from app.research.engine import ResearchOptions, research_events
from app.research.repo import source_dict
from app.services import entitlements as ent
from app.services.chat import sse
from app.services.personalization import learner_context

router = APIRouter(tags=["research"])

GROUPS = {
    "guidelines": {"guideline"},
    "papers": {"systematic_review", "meta_analysis", "rct", "clinical_trial", "observational", "review", "case_report", "opinion"},
}


class ResearchIn(BaseModel):
    query: str = Field(min_length=3, max_length=2000)
    language: str | None = Field(default=None, pattern=ACTIVE_LANGUAGE_PATTERN)
    live: bool = True


def _group_sources(sources: list[dict]) -> dict:
    groups = {"guidelines": [], "papers": [], "other": []}
    for s in sources:
        key = "guidelines" if s["source_type"] in GROUPS["guidelines"] else "papers" if s["source_type"] in GROUPS["papers"] else "other"
        groups[key].append(s)
    return groups


def _run_events(user_id: str, body: ResearchIn, mode: str) -> Iterator[dict]:
    from app.db import session as dbsession

    with dbsession.SessionLocal() as db:
        user = db.get(User, user_id)
        try:
            ent.consume_quota(db, user, "research")
        except Exception as e:  # noqa: BLE001
            yield {"type": "error", "error": getattr(e, "detail", {"message": str(e)})}
            return
        from app.db.models import Profile

        profile = db.get(Profile, user_id)
        lang = body.language or detect_language(body.query) or (profile.language if profile else "en")
        features = ent.user_features(db, user)
        learner = learner_context(db, user_id)
        opts = ResearchOptions(
            mode=mode, language=lang, allow_live=body.live and "live_literature" in features, plan_tier="PREMIUM" if "advanced_ai" in features else "PRO",
            max_sources=8 if mode == "research" else 10, user_id=user_id, learner=learner, conflicts=True,
        )
        final = None
        try:
            for ev in research_events(db, body.query, opts):
                if ev["type"] == "done":
                    final = ev["result"]
                else:
                    yield ev
        except Exception as e:  # noqa: BLE001
            yield {"type": "error", "error": {"message": f"Internal error: {type(e).__name__}"}}
            return
        if not final:
            return
        run = ResearchRun(
            user_id=user_id, mode=mode, question=body.query, language=lang, plan=final["plan"], answer=final["answer"], evidence=final["evidence"],
            conflicts=final["conflicts"], diagnostics=final["diagnostics"],
        )
        db.add(run)
        db.flush()
        for s in final["sources"]:
            db.add(Citation(research_run_id=run.id, source_id=s["id"], chunk_id=(s.get("chunk_ids") or [None])[0], marker=s["marker"], quote=(s.get("snippets") or [""])[0][:600], relevance=s.get("relevance", 0.0), cited_in_text=bool(s.get("cited"))))
        db.add(SearchHistory(user_id=user_id, query=body.query, mode=mode, research_run_id=run.id, result_count=len(final["sources"])))
        db.commit()
        yield {
            "type": "done",
            "run_id": run.id,
            "result": {
                "id": run.id, "query": body.query, "mode": mode, "answer": final["answer"], "sources": final["sources"], "groups": _group_sources(final["sources"]),
                "evidence": final["evidence"], "conflicts": final["conflicts"], "plan": final["plan"], "provider": final["provider"], "model": final["model"],
                "source_verified": final["source_verified"], "diagnostics": {k: v for k, v in final["diagnostics"].items() if k != "errors" or v},
            },
        }


def _stream(events: Iterator[dict]) -> StreamingResponse:
    def gen():
        for ev in events:
            yield sse(ev)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _collect(events: Iterator[dict]) -> dict:
    last = None
    for ev in events:
        if ev["type"] == "error":
            code = 429 if isinstance(ev["error"], dict) and ev["error"].get("code") == "quota_exceeded" else 400
            raise HTTPException(code, ev["error"])
        if ev["type"] == "done":
            last = ev
    if not last:
        raise HTTPException(500, "No result")
    return last["result"]


@router.post("/search")
def medical_search(body: ResearchIn, user: User = Depends(feature_required("search"))):
    return _collect(_run_events(user.id, body, "search"))


@router.post("/search/stream")
def medical_search_stream(body: ResearchIn, user: User = Depends(feature_required("search"))):
    return _stream(_run_events(user.id, body, "search"))


@router.post("/research")
def research(body: ResearchIn, user: User = Depends(feature_required("research"))):
    return _collect(_run_events(user.id, body, "research"))


@router.post("/research/stream")
def research_stream(body: ResearchIn, user: User = Depends(feature_required("research"))):
    return _stream(_run_events(user.id, body, "research"))


@router.get("/research/history")
def history(limit: int = Query(30, le=100), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(SearchHistory).where(SearchHistory.user_id == user.id).order_by(SearchHistory.created_at.desc()).limit(limit)).all()
    return {"items": [{"id": r.id, "query": r.query, "mode": r.mode, "run_id": r.research_run_id, "result_count": r.result_count, "created_at": r.created_at} for r in rows]}


@router.delete("/research/history", status_code=204)
def clear_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    for r in db.scalars(select(SearchHistory).where(SearchHistory.user_id == user.id)):
        db.delete(r)
    db.commit()


@router.get("/research/{run_id}")
def get_run(run_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    run = db.get(ResearchRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(404, "Not found")
    rows = db.execute(select(Citation, MedicalSource).join(MedicalSource, MedicalSource.id == Citation.source_id).where(Citation.research_run_id == run.id).order_by(Citation.marker)).all()
    sources = []
    for c, s in rows:
        d = source_dict(s)
        d.update(marker=c.marker, relevance=round(c.relevance, 3), cited=c.cited_in_text, snippets=[c.quote] if c.quote else [], citation_id=c.id)
        sources.append(d)
    return {
        "id": run.id, "query": run.question, "mode": run.mode, "answer": run.answer, "sources": sources, "groups": _group_sources(sources),
        "evidence": run.evidence, "conflicts": run.conflicts, "plan": run.plan, "diagnostics": run.diagnostics, "created_at": run.created_at,
    }

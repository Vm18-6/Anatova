"""Moderating the community features: study groups and the weekly challenge leaderboard. An administrator can remove a group or a leaderboard entry (an offensive name, a cheat)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.challenge import week_key
from app.core.deps import audit, require_admin
from app.db.models import ChallengeEntry, GroupMember, StudyGroup, User
from app.db.session import get_db

router = APIRouter(prefix="/admin/community", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/groups")
def groups(db: Session = Depends(get_db)):
    counts = dict(db.execute(select(GroupMember.group_id, func.count()).group_by(GroupMember.group_id)).all())
    owners = {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(select(StudyGroup.owner_id))))}
    rows = db.scalars(select(StudyGroup).order_by(StudyGroup.created_at.desc()).limit(300))
    return {"items": [{"id": g.id, "name": g.name, "code": g.code, "owner": owners.get(g.owner_id, ""), "members": int(counts.get(g.id, 0)), "created_at": g.created_at} for g in rows]}


@router.delete("/groups/{group_id}", status_code=204)
def delete_group(group_id: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    g = db.get(StudyGroup, group_id)
    if not g:
        raise HTTPException(404, "Group not found")
    name = g.name
    db.query(GroupMember).filter(GroupMember.group_id == group_id).delete()
    db.delete(g)
    db.commit()
    audit(db, request, admin.id, "admin.group_deleted", "study_group", group_id, name=name)


@router.get("/challenge")
def challenge(week: str | None = Query(default=None, pattern=r"^\d{4}-W\d{2}$"), db: Session = Depends(get_db)):
    key = week or week_key()
    rows = db.scalars(select(ChallengeEntry).where(ChallengeEntry.week_key == key).order_by(ChallengeEntry.correct.desc(), ChallengeEntry.time_s.asc()).limit(200))
    return {"week": key, "items": [{"id": r.id, "nickname": r.nickname, "correct": r.correct, "total": r.total, "time_s": r.time_s, "finished": r.finished_at is not None} for r in rows]}


@router.delete("/challenge/{entry_id}", status_code=204)
def delete_entry(entry_id: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    e = db.get(ChallengeEntry, entry_id)
    if not e:
        raise HTTPException(404, "Entry not found")
    nickname, week = e.nickname, e.week_key
    db.delete(e)
    db.commit()
    audit(db, request, admin.id, "admin.challenge_entry_deleted", "challenge_entry", entry_id, nickname=nickname, week=week)

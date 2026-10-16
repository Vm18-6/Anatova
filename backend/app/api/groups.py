"""Study groups: a class or a faculty chat creates a group, shares its code, and sees the members' weekly-challenge results under their nicknames.

Privacy: members see only what the leaderboard already shows (the nickname, the score, the time); a learner who has not played does not appear; leaving is always
possible. Limits keep it from becoming a spam tool: groups per owner, groups per learner, members per group.
"""

from __future__ import annotations

import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.challenge import _entry, _rank, week_key
from app.core.deps import feature_required
from app.db.models import ChallengeEntry, GroupMember, StudyGroup, User
from app.db.session import get_db

router = APIRouter(prefix="/groups", tags=["groups"])

MAX_OWNED = 3
MAX_JOINED = 10
MAX_MEMBERS = 200
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L
_NAME = re.compile(r"^[\w .\-&()]{3,60}$", re.UNICODE)


def _code(db: Session) -> str:
    for _ in range(10):
        c = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not db.scalar(select(StudyGroup.id).where(StudyGroup.code == c)):
            return c
    raise HTTPException(503, "Could not make a group code, try again")


def _out(db: Session, g: StudyGroup, user: User) -> dict:
    n = db.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.group_id == g.id)) or 0
    return {"id": g.id, "name": g.name, "code": g.code, "members": int(n), "owner": g.owner_id == user.id}


def _mine(db: Session, user: User, gid: str) -> StudyGroup:
    g = db.get(StudyGroup, gid)
    if not g or not db.get(GroupMember, (gid, user.id)):
        raise HTTPException(404, "Group not found")  # a stranger cannot tell whether the group exists
    return g


@router.get("")
def my_groups(user: User = Depends(feature_required("groups")), db: Session = Depends(get_db)):
    rows = db.scalars(select(StudyGroup).join(GroupMember, GroupMember.group_id == StudyGroup.id).where(GroupMember.user_id == user.id).order_by(StudyGroup.created_at))
    return {"items": [_out(db, g, user) for g in rows]}


class CreateIn(BaseModel):
    name: str = Field(min_length=3, max_length=60)


@router.post("", status_code=201)
def create(body: CreateIn, user: User = Depends(feature_required("groups")), db: Session = Depends(get_db)):
    name = " ".join(body.name.split())
    if not _NAME.match(name):
        raise HTTPException(422, "Group name: 3-60 letters, digits, spaces or . - & ( )")
    if (db.scalar(select(func.count()).select_from(StudyGroup).where(StudyGroup.owner_id == user.id)) or 0) >= MAX_OWNED:
        raise HTTPException(409, f"You can own at most {MAX_OWNED} groups")
    if (db.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.user_id == user.id)) or 0) >= MAX_JOINED:
        raise HTTPException(409, f"You can be in at most {MAX_JOINED} groups")
    g = StudyGroup(name=name, code=_code(db), owner_id=user.id)
    db.add(g)
    db.flush()
    db.add(GroupMember(group_id=g.id, user_id=user.id))
    db.commit()
    return _out(db, g, user)


class JoinIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


@router.post("/join")
def join(body: JoinIn, user: User = Depends(feature_required("groups")), db: Session = Depends(get_db)):
    g = db.scalar(select(StudyGroup).where(StudyGroup.code == body.code.strip().upper()))
    if not g:
        raise HTTPException(404, "No group has this code")
    if db.get(GroupMember, (g.id, user.id)):
        return _out(db, g, user)
    if (db.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.user_id == user.id)) or 0) >= MAX_JOINED:
        raise HTTPException(409, f"You can be in at most {MAX_JOINED} groups")
    if (db.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.group_id == g.id)) or 0) >= MAX_MEMBERS:
        raise HTTPException(409, "This group is full")
    db.add(GroupMember(group_id=g.id, user_id=user.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return _out(db, g, user)


@router.post("/{gid}/leave", status_code=204)
def leave(gid: str, user: User = Depends(feature_required("groups")), db: Session = Depends(get_db)):
    g = _mine(db, user, gid)
    db.delete(db.get(GroupMember, (gid, user.id)))
    db.flush()
    others = list(db.scalars(select(GroupMember).where(GroupMember.group_id == gid).order_by(GroupMember.joined_at)))
    if not others:
        db.delete(g)
    elif g.owner_id == user.id:
        g.owner_id = others[0].user_id  # the oldest member takes over
    db.commit()


@router.delete("/{gid}", status_code=204)
def remove(gid: str, user: User = Depends(feature_required("groups")), db: Session = Depends(get_db)):
    g = _mine(db, user, gid)
    if g.owner_id != user.id:
        raise HTTPException(403, "Only the owner can delete the group")
    db.delete(g)
    db.commit()


@router.get("/{gid}/leaderboard")
def leaderboard(gid: str, week: str | None = Query(default=None, pattern=r"^\d{4}-W\d{2}$"), user: User = Depends(feature_required("groups")), db: Session = Depends(get_db)):
    g = _mine(db, user, gid)
    key = week or week_key()
    members = select(GroupMember.user_id).where(GroupMember.group_id == gid)
    rows = list(db.scalars(select(ChallengeEntry).where(ChallengeEntry.week_key == key, ChallengeEntry.finished_at.is_not(None), ChallengeEntry.user_id.in_(members))
                           .order_by(ChallengeEntry.correct.desc(), ChallengeEntry.time_s.asc(), ChallengeEntry.finished_at.asc()).limit(50)))
    mine = _entry(db, user, key)
    return {
        "group": _out(db, g, user), "week": key,
        "top": [{"rank": i + 1, "nickname": r.nickname, "correct": r.correct, "total": r.total, "time_s": r.time_s, "me": r.user_id == user.id} for i, r in enumerate(rows)],
        "me": ({"correct": mine.correct, "total": mine.total, "time_s": mine.time_s, "global_rank": _rank(db, key, mine)} if mine and mine.finished_at else None),
    }

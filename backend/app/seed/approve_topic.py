"""Record a physician's approval of a teaching summary (topic pack) and release it to retrieval.

    cd backend
    python -m app.seed.approve_topic --list
    python -m app.seed.approve_topic CPH-007 --by "Dr Name, specialty" [--note "checked against the 2023 ESC guideline"]

A summary marked `medical_review_required` is kept out of answers until this runs. The approval is written on the source (who, when, note) and the chunks
are released; `--list` shows every pack and its state. Approve only what a physician has actually read: the line-numbered copies are in
docs/review_packets/. Against the live database, run it with DATABASE_URL pointing at it (the same way as `deploy/gcp.sh migrate`).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.db import session as dbsession
from app.db.models import DocumentChunk, MedicalSource
from app.rag import index as rag_index


def packs(db) -> list[MedicalSource]:  # noqa: ANN001
    return [s for s in db.scalars(select(MedicalSource).order_by(MedicalSource.title)) if (s.extra or {}).get("topic_id")]


def approve(db, topic_id: str, by: str, note: str = "") -> int:  # noqa: ANN001
    """Mark one topic approved and release its chunks. Returns the number of chunks released."""
    if not by.strip():
        raise ValueError("Say who approved it (--by).")
    src = next((s for s in packs(db) if s.extra.get("topic_id") == topic_id), None)
    if not src:
        raise LookupError(f"no topic pack {topic_id}")
    src.extra = {**src.extra, "review_status": "approved", "reviewed_by": by.strip(), "reviewed_on": date.today().isoformat(), "review_note": note}
    flag_modified(src, "extra")
    n = 0
    for c in db.scalars(select(DocumentChunk).where(DocumentChunk.source_id == src.id)):
        c.meta = {**(c.meta or {}), "review_hold": False}
        flag_modified(c, "meta")
        n += 1
    db.commit()
    rag_index.invalidate()
    return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("topic", nargs="?")
    ap.add_argument("--by", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    with dbsession.SessionLocal() as session:
        if a.list or not a.topic:
            for s in packs(session):
                print(f"{s.extra['topic_id']}  {s.extra.get('review_status', '?'):<27} {s.title}")
            sys.exit(0)
        print(f"{a.topic}: approved, {approve(session, a.topic, a.by, a.note)} chunks released")

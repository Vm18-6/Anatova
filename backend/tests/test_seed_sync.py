"""A correction to the authored questions must reach a database that already has them, without overwriting what an administrator changed."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.db.models import Question
from app.seed import questions
from app.seed.run import _content_hash, seed_questions


def _subject_ids(db):
    from app.db.models import Subject

    return {s.slug: s.id for s in db.scalars(select(Subject))}


def _row(db, stem_start: str) -> Question:
    return db.scalar(select(Question).where(Question.stem.like(f"{stem_start}%")))


def test_a_row_seeded_before_the_hash_existed_gets_the_corrected_text(db):
    row = _row(db, "A 72-year-old man presents with cough and fever. He is confused")
    good = row.explanation
    row.explanation = "an older, wrong explanation"
    row.validation = {k: v for k, v in (row.validation or {}).items() if k != "seed_hash"}
    db.commit()
    seed_questions(db, _subject_ids(db))
    db.expire_all()
    row = _row(db, "A 72-year-old man presents with cough and fever. He is confused")
    assert row.explanation == good and row.validation["seed_hash"] == _content_hash(row.options, row.correct_key, row.explanation, row.difficulty)


def test_an_administrators_edit_survives_the_next_seed_run(db):
    row = _row(db, "A 72-year-old man presents with cough and fever. He is confused")
    seeded_hash = _content_hash(row.options, row.correct_key, row.explanation, row.difficulty)
    row.validation = {**(row.validation or {}), "seed_hash": seeded_hash}
    original = row.explanation
    row.explanation = "reworded by the editor"
    db.commit()
    seed_questions(db, _subject_ids(db))
    db.expire_all()
    row = _row(db, "A 72-year-old man presents with cough and fever. He is confused")
    assert row.explanation == "reworded by the editor"
    row.explanation = original  # leave the shared test database as it was
    db.commit()


def test_a_question_written_by_a_person_is_never_touched(db):
    stem = questions.Q[0][3]
    row = _row(db, stem[:40])
    original = row.explanation
    row.origin = "admin"
    row.explanation = "written by an editor"
    db.commit()
    seed_questions(db, _subject_ids(db))
    db.expire_all()
    assert _row(db, stem[:40]).explanation == "written by an editor"
    row = _row(db, stem[:40])
    row.origin, row.explanation = "seed", original  # leave the shared test database as it was
    db.commit()


# ---- drug cards and OSCE stations: refreshed only while nobody has edited them

def test_a_drug_card_nobody_edited_follows_the_corrected_seed_and_stays_refreshable(db):
    from datetime import timedelta

    from app.db.models import Drug
    from app.seed.run import seed_drugs

    d = db.scalar(select(Drug).where(Drug.generic_name == "metformin"))
    right = list(d.contraindications)
    d.contraindications = ["an older, incomplete list"]
    d.updated_at = d.created_at  # as left by the seed
    flag_modified(d, "updated_at")  # same value: without this the column's onupdate stamps now
    db.commit()
    seed_drugs(db)
    db.expire_all()
    d = db.scalar(select(Drug).where(Drug.generic_name == "metformin"))
    assert d.contraindications == right
    assert abs((d.updated_at - d.created_at).total_seconds()) <= 2  # still counts as untouched, so the next correction can be applied too

    d.contraindications = ["edited by the pharmacist"]
    d.updated_at = d.created_at + timedelta(hours=3)  # an administrator's edit
    db.commit()
    seed_drugs(db)
    db.expire_all()
    assert db.scalar(select(Drug).where(Drug.generic_name == "metformin")).contraindications == ["edited by the pharmacist"]
    d = db.scalar(select(Drug).where(Drug.generic_name == "metformin"))
    d.contraindications, d.updated_at = right, d.created_at  # leave the shared test database as it was
    flag_modified(d, "updated_at")
    db.commit()


def test_an_osce_station_nobody_edited_follows_the_corrected_seed(db):
    from app.db.models import OSCEStation
    from app.seed import osce
    from app.seed.run import seed_osce

    title = osce.STATIONS[0]["title"]
    st = db.scalar(select(OSCEStation).where(OSCEStation.title == title))
    st.model_approach = "an outdated approach"
    st.updated_at = st.created_at
    flag_modified(st, "updated_at")
    db.commit()
    seed_osce(db)
    db.expire_all()
    assert db.scalar(select(OSCEStation).where(OSCEStation.title == title)).model_approach == osce.STATIONS[0]["model_approach"]

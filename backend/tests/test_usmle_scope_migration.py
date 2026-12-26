import importlib.util
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.models import Exam, Question, QuestionExam
from app.db.session import Base
from app.seed.question_bank import BANK, load, stable_id, stage
from app.seed.run import seed_curriculum


import pytest


@pytest.mark.parametrize("filename", ["0169_usmle_scope.py", "0171_usmle_scope_b.py", "0174_usmle_scope_c.py", "0175_usmle_scope_d.py"])
def test_usmle_scope_preserves_all_other_links_and_questions(filename):
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / filename
    spec = importlib.util.spec_from_file_location('usmle_scope_migration', path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        assert migration.remove_links(conn) == 0
    with Session(engine) as session:
        seed_curriculum(session)
    with engine.begin() as conn:
        exam_ids = dict(conn.execute(select(Exam.code, Exam.id)).all())
        targets = dict(migration.TARGETS) if hasattr(migration, "TARGETS") else dict.fromkeys(migration.CONCEPTS, "usmle-step2ck")
        found = set()
        for batch in sorted(p.stem for p in BANK.glob('*.json')):
            for row in load(batch):
                if row['concept'] in targets:
                    assert targets[row['concept']] not in row.get('exams', [])
                    found.add(row['concept'])
            stage(conn, batch)
        assert found == targets.keys()
        def links():
            return set(conn.execute(select(QuestionExam.question_id, QuestionExam.exam_id)).all())
        current = links()
        assert any(exam == exam_ids['usmle-step1'] for _, exam in current)
        assert any(exam == exam_ids['usmle-step2ck'] for _, exam in current)
        removed = {(stable_id(concept, 'en'), exam_ids[code]) for concept, code in targets.items()}
        assert not current.intersection(removed)
        for concept in targets:
            assert (stable_id(concept, 'en'), exam_ids['medical-school']) in current
            assert (stable_id(concept, 'ru'), exam_ids['russian-accreditation']) in current
        rows = conn.execute(select(Question.__table__)).all()
        conn.execute(QuestionExam.__table__.insert(), [dict(question_id=q, exam_id=e) for q,e in removed])
        assert links() == current | removed
        assert migration.remove_links(conn) == len(removed)
        assert migration.remove_links(conn) == 0
        assert links() == current
        assert conn.execute(select(Question.__table__)).all() == rows
    engine.dispose()

from sqlalchemy import create_engine, select

from app.db.models import Question
from app.db.session import Base
from app.seed.question_bank import BANK, load, problems, stage
from app.seed.run import seed_curriculum
from sqlalchemy.orm import Session


def test_every_batch_is_sound_and_publishes_once():
    batches = sorted(p.stem for p in BANK.glob('*.json'))
    assert batches
    everything = [q for b in batches for q in load(b)]
    assert problems(everything) == []
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed_curriculum(db)
    with engine.begin() as c:
        for b in batches:
            assert stage(c, b) == 2 * len(load(b))
            assert stage(c, b) == 0
        rows = list(c.execute(select(Question.__table__)))
        assert len(rows) == 2 * len(everything)
        assert {r.status for r in rows} == {'approved'}
    engine.dispose()

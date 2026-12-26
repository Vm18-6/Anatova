"""Remove region-specific seed questions from the USMLE track without deleting content."""
from alembic import op
from sqlalchemy import MetaData, Table, delete, select

from app.seed.question_bank import stable_id

revision = '0169'
down_revision = '0168'
branch_labels = None
depends_on = None

TARGETS = (
    ('ac-dabigatran-age', 'usmle-step2ck'),
    ('af-dabigatran-elderly', 'usmle-step2ck'),
    ('aki-dialysis-stage', 'usmle-step2ck'),
    ('als-adrenaline-shockable', 'usmle-step2ck'),
    ('als-adrenaline-shockable-timing', 'usmle-step2ck'),
    ('dka-first-fluid', 'usmle-step2ck'),
    ('dm-initial-dual-therapy', 'usmle-step2ck'),
    ('epi-focal-first-drug', 'usmle-step2ck'),
    ('epi-status-second-line', 'usmle-step2ck'),
    ('hern-watchful-truss', 'usmle-step2ck'),
    ('hk-severity-grade', 'usmle-step2ck'),
    ('htn-target-general', 'usmle-step2ck'),
    ('hypo-commonest-cause', 'usmle-step1'),
    ('hypo-start-dose-young', 'usmle-step2ck'),
    ('hypo-subclinical-tsh10', 'usmle-step2ck'),
    ('ida-severe-threshold', 'usmle-step2ck'),
    ('panc-commonest-cause', 'usmle-step2ck'),
)


def remove_links(bind) -> int:
    md = MetaData()
    exams = Table('exams', md, autoload_with=bind)
    links = Table('question_exams', md, autoload_with=bind)
    exam_ids = dict(bind.execute(select(exams.c.code, exams.c.id).where(
        exams.c.code.in_(sorted({exam for _, exam in TARGETS})),
    )).all())
    removed = 0
    for concept, code in TARGETS:
        if code not in exam_ids:
            continue
        removed += bind.execute(delete(links).where(
            links.c.question_id == stable_id(concept, 'en'),
            links.c.exam_id == exam_ids[code],
        )).rowcount
    return removed


def upgrade() -> None:
    remove_links(op.get_bind())


def downgrade() -> None:
    # Do not knowingly reintroduce mismatched questions into an exam pool.
    pass

"""Exclude definition, classification and regimen questions that differ from US usage from Step 2 CK."""
from alembic import op
from sqlalchemy import MetaData, Table, delete, select

from app.seed.question_bank import stable_id

revision = '0175'
down_revision = '0174'
branch_labels = None
depends_on = None

CONCEPTS = (
    'ana-observation',
    'sz-duration',
    'mening-empiric-drug',
    'sinus-duration-limit',
    'sinus-antibiotic-indication',
    'htn-grade2-range',
    'gdm-fasting',
    'pph-threshold',
    'tb-intensive-doses-count',
    'tb-diagnosis-wording',
    'hiv-diagnosis-wording',
    'ckd-stage-c3b',
    'biphasic-first-shock',
    'pregnancy-iodine',
    'uc-course-acute',
    'mening-localised-form',
)


def remove_links(bind) -> int:
    md = MetaData()
    exams = Table('exams', md, autoload_with=bind)
    links = Table('question_exams', md, autoload_with=bind)
    step2 = bind.execute(select(exams.c.id).where(exams.c.code == 'usmle-step2ck')).scalar_one_or_none()
    if step2 is None:
        return 0
    return bind.execute(delete(links).where(
        links.c.question_id.in_([stable_id(concept, 'en') for concept in CONCEPTS]),
        links.c.exam_id == step2,
    )).rowcount


def upgrade() -> None:
    remove_links(op.get_bind())


def downgrade() -> None:
    pass

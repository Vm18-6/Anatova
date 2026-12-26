"""Exclude seven dose questions whose answer differs from US guidance from Step 2 CK."""
from alembic import op
from sqlalchemy import MetaData, Table, delete, select

from app.seed.question_bank import stable_id

revision = '0174'
down_revision = '0173'
branch_labels = None
depends_on = None

CONCEPTS = (
    'dm-metformin-max', 'pe-heparin-bolus', 'sepsis-fluid-volume', 'paed-sepsis-bolus',
    'uc-severe-steroid', 'cap-atypical-macrolide-dose', 'cap-outpatient-comorbid',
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

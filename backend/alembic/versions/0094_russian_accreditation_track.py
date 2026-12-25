"""Add the Russian accreditation practice track and link the published Russian questions to it."""
from uuid import uuid4

from alembic import op
from sqlalchemy import MetaData, Table, select

from app.seed.curriculum import EXAMS

revision = '0094'
down_revision = '0093'
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    md = MetaData()
    exams = Table('exams', md, autoload_with=connection)
    questions = Table('questions', md, autoload_with=connection)
    links = Table('question_exams', md, autoload_with=connection)
    spec = next(e for e in EXAMS if e['code'] == 'russian-accreditation')
    exam = connection.execute(select(exams.c.id).where(exams.c.code == spec['code'])).scalar_one_or_none()
    if not exam:
        exam = str(uuid4())
        connection.execute(exams.insert().values(id=exam, active=True, min_plan='PRO', **spec))
    have = set(connection.execute(select(links.c.question_id).where(links.c.exam_id == exam)).scalars())
    rows = connection.execute(select(questions.c.id).where(questions.c.language == 'ru', questions.c.status == 'approved')).scalars().all()
    for question_id in rows:
        if question_id not in have:
            connection.execute(links.insert().values(question_id=question_id, exam_id=exam))


def downgrade() -> None:
    pass

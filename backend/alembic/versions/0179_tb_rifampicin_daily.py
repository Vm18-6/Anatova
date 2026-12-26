"""TB rifampicin question: say that WHO no longer recommends thrice-weekly dosing."""
from alembic import op
from sqlalchemy import MetaData, Table

from app.seed.question_bank import LANGS, load, stable_id

revision = '0179'
down_revision = '0178'
branch_labels = None
depends_on = None

ITEMS = {'bank_26': ['tb-rifampicin-dose']}



def upgrade() -> None:
    bind = op.get_bind()
    questions = Table('questions', MetaData(), autoload_with=bind)
    for batch, concepts in ITEMS.items():
        for item in load(batch):
            if item['concept'] not in concepts:
                continue
            for lang in LANGS:
                bind.execute(questions.update().where(questions.c.id == stable_id(item['concept'], lang)).values(
                    explanation=item[lang]['explanation'], references=item['references']))


def downgrade() -> None:
    pass

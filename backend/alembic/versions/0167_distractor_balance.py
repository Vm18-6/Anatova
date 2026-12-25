"""Make wrong options as detailed as correct ones, so answer length does not give the answer away."""
import json
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from app.seed.question_bank import stable_id

revision = '0167'
down_revision = '0166'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    questions = sa.Table('questions', sa.MetaData(), autoload_with=bind)
    path = Path(__file__).resolve().parents[2] / 'app' / 'seed' / 'distractor_revision_2026_12.json'
    for concept, change in json.loads(path.read_text(encoding='utf-8')).items():
        for lang in ('en', 'ru'):
            old, new = change[lang]
            key = stable_id(concept, lang)
            options = bind.execute(sa.select(questions.c.options).where(questions.c.id == key)).scalar_one_or_none()
            if options is None:
                continue
            updated = [{**o, 'text': new} if o['key'] == change['key'] and o['text'] == old else o for o in options]
            bind.execute(questions.update().where(questions.c.id == key).values(options=updated))


def downgrade() -> None:
    pass

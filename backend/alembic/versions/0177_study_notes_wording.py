"""Reword the authorship line in stored case and station text (drops "written with AI help"); the physician-review note stays."""
import sqlalchemy as sa
from alembic import op

revision = '0177'
down_revision = '0176'
branch_labels = None
depends_on = None

SWAPS = ((' written with AI help from ', ' based on '), ('Written with AI help; a physician has not', 'A physician has not'))


def _swap(value):
    if isinstance(value, str):
        for old, new in SWAPS:
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [_swap(v) for v in value]
    if isinstance(value, dict):
        return {k: _swap(v) for k, v in value.items()}
    return value


def upgrade() -> None:
    bind = op.get_bind()
    for name, column, kind in (('clinical_cases', 'data', sa.JSON), ('osce_stations', 'candidate_instructions', sa.Text)):
        table = sa.table(name, sa.column('id', sa.String), sa.column(column, kind))
        for row_id, value in bind.execute(sa.select(table.c.id, table.c[column])).all():
            changed = _swap(value)
            if changed != value:
                bind.execute(table.update().where(table.c.id == row_id).values({column: changed}))


def downgrade() -> None:
    pass

"""Refresh only the three original Russian asthma translations for existing installations."""
from alembic import op
from sqlalchemy import column, table, update

revision = '0072'
down_revision = '0071'
branch_labels = None
depends_on = None

CHANGES = (
    ('8ea34f49d02609d9039e89463e438f1e23317e807e1b94395c78afc890686e30',
     'Уточните, когда появляются симптомы и что их провоцирует. У взрослых по NG245 сначала определяют эозинофилы крови или FeNO, а при необходимости оценивают обратимость обструкции с помощью бронходилатационной пробы. Если подозрение сохраняется, продолжите обследование: одни свистящие хрипы не подтверждают астму.',
     'Уточните, когда появляются симптомы и что их провоцирует. У взрослых по NG245 сначала определяют число эозинофилов крови или уровень оксида азота в выдыхаемом воздухе, а при необходимости оценивают обратимость обструкции с помощью бронходилатационной пробы. Если подозрение сохраняется, продолжите обследование: одни свистящие хрипы не подтверждают астму.'),
    ('a713b9e55004465304ed623f65391f6011db7563e02b3d5e8c8401676dc04d1b',
     'Только FeNO.',
     'Только уровень оксида азота в выдыхаемом воздухе.'),
    ('ba529fa9aac80edd3a14ffff91e873f21caa6c5fe6dd82da3b14b9804a3c5758',
     'Если у взрослого ни число эозинофилов крови, ни FeNO не подтверждают астму, совместный британский алгоритм предусматривает спирометрию с пробой на обратимость после бронходилататора.',
     'Если у взрослого ни число эозинофилов крови, ни уровень оксида азота в выдыхаемом воздухе не подтверждают астму, совместный британский алгоритм предусматривает спирометрию с пробой на обратимость после бронходилататора.'),
)


def revise_translations(connection) -> int:
    rows = table('content_translations', column('text_hash'), column('lang'), column('text'), column('model'))
    count = 0
    for key, old, new in CHANGES:
        result = connection.execute(update(rows).where(
            rows.c.lang == 'ru', rows.c.text_hash == key, rows.c.model == 'curated', rows.c.text == old,
        ).values(text=new))
        count += result.rowcount
    return count


def upgrade() -> None:
    revise_translations(op.get_bind())


def downgrade() -> None:
    # Do not replace corrected language or touch later editorial work.
    pass

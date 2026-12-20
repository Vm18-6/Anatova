import importlib.util
from pathlib import Path

from sqlalchemy import create_engine, select

from app.db.models import ContentTranslation
from app.services.translate import read_bundle


def test_asthma_migration_only_updates_original_curated_russian_strings():
    path = Path(__file__).resolve().parents[1] / 'alembic/versions/0072_refresh_russian_asthma_terms.py'
    spec = importlib.util.spec_from_file_location('asthma_term_migration', path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine('sqlite://')
    table = ContentTranslation.__table__
    table.create(engine)
    hashes = set()
    with engine.begin() as conn:
        for i, (key, old, new) in enumerate(migration.CHANGES):
            hashes.add(key)
            assert read_bundle('ru')[key]['t'] == new
            conn.execute(table.insert().values(text_hash=key, lang='ru', text=old if i != 2 else 'Редакционная правка', model='curated'))
            conn.execute(table.insert().values(text_hash=key, lang='en', text=old, model='curated'))
        assert len(hashes) == 3
        assert migration.revise_translations(conn) == 2
        assert migration.revise_translations(conn) == 0
        values = {(key, lang): text for key, lang, text in conn.execute(select(table.c.text_hash, table.c.lang, table.c.text))}
        for i, (key, old, new) in enumerate(migration.CHANGES):
            assert values[(key, 'ru')] == (new if i != 2 else 'Редакционная правка')
            assert values[(key, 'en')] == old
    engine.dispose()

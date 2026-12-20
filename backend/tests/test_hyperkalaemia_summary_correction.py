
from sqlalchemy import create_engine, text

from app.seed.hyperkalaemia_summary_2026_12 import AFTER, BEFORE, TITLE
from app.seed.knowledge import DOCS


def test_corrected_copy_only_targets_untouched_seeded_paragraph():
    from pathlib import Path
    from runpy import run_path
    correct = run_path(str(Path(__file__).resolve().parents[1] / 'alembic/versions/0075_correct_hyperkalaemia_summary.py'))['correct_summary']
    with create_engine('sqlite://').begin() as db:
        db.execute(text('CREATE TABLE medical_sources (id integer, title text, origin text)'))
        db.execute(text('CREATE TABLE document_chunks (id integer, source_id integer, section text, text text, token_count integer)'))
        db.execute(text('INSERT INTO medical_sources VALUES (1, :title, :seed), (2, :title, :edited)'), {'title': TITLE, 'seed': 'seed', 'edited': 'manual'})
        db.execute(text('INSERT INTO document_chunks VALUES (1, 1, :section, :before, 10), (2, 2, :section, :before, 10), (3, 1, :section, :edited, 10), (4, 1, :edited, :before, 10)'), {'section': 'Emergency treatment of hyperkalaemia', 'before': BEFORE, 'edited': 'Editor copy'})
        assert correct(db) == 1
        assert correct(db) == 0
        assert db.execute(text('SELECT id, text, token_count FROM document_chunks ORDER BY id')).all() == [(1, AFTER, len(AFTER) // 4), (2, BEFORE, 10), (3, 'Editor copy', 10), (4, BEFORE, 10)]
    summary = next(s['text'] for s in DOCS if s['title'] == TITLE)
    assert AFTER in summary and BEFORE not in summary

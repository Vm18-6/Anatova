"""Write the curated lesson translations (seed/lessons/<slug>.i18n.json) into the shipped bundles, replacing machine translations.

    cd backend
    python -m app.seed.apply_lesson_translations

Refuses to write anything for a language whose list does not line up with the lesson (wrong length, or a number that differs from the English).
"""

from __future__ import annotations

import sys

from app.db import session as dbsession
from app.services import lessons, translate


def main() -> int:
    bad = 0
    for slug, lesson in lessons.load_all().items():
        strings = lessons.strings_for(lesson)
        for lang, texts in lessons.curated(slug).items():
            if len(texts) != len(strings):
                print(f"{slug}/{lang}: {len(texts)} translations for {len(strings)} strings - not applied")
                bad += 1
                continue
            problems = [i for i, (en, t) in enumerate(zip(strings, texts)) if not translate.valid_translation(en, t, lang)]
            if problems:
                print(f"{slug}/{lang}: entries {problems} fail validation (numbers must match, right script) - not applied")
                bad += 1
                continue
            entries = translate.read_bundle(lang)
            for en, t in zip(strings, texts):
                entries[translate.text_hash(en)] = {"en": en, "t": t, "by": "curated"}
            translate.write_bundle(lang, entries)
            print(f"{slug}/{lang}: {len(texts)} curated translations written")
    with dbsession.SessionLocal() as db:
        print("loaded into the database:", translate.load_bundle(db))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

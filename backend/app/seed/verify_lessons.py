"""Check every lesson against the published source document.

    cd backend
    python -m app.seed.verify_lessons

Downloads the document each lesson names, strips the page to plain text and confirms that every quoted sentence (and its recommendation class)
really occurs in it. Exit code 1 when anything does not. Run it before shipping a lesson and again when the source is revised.
"""

from __future__ import annotations

import html
import re
import sys

import httpx

from app.services import lessons


def page_text(url: str) -> str:
    r = httpx.get(url, timeout=60, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", r.text, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", " ", body))


def main() -> int:
    failed = 0
    for slug, lesson in lessons.load_all().items():
        problems = lessons.check_offline(lesson)
        if not problems:
            problems = lessons.check_against_source(lesson, page_text(lesson["source"]["url"]))
        print(f"{slug}: {len(lesson['claims'])} claims - {'OK' if not problems else str(len(problems)) + ' problem(s)'}")
        for p in problems:
            print("  -", p)
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

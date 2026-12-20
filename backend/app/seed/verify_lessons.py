"""Check every lesson against the published source document.

    cd backend
    python -m app.seed.verify_lessons

Downloads the document each lesson names, strips the page to plain text and confirms that every quoted sentence (and its recommendation class)
really occurs in it. Exit code 1 when anything does not. Run it before shipping a lesson and again when the source is revised.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from functools import lru_cache
from pathlib import Path

import httpx

from app.services import lessons


@lru_cache(maxsize=32)
def page_text(url: str) -> str:
    r = httpx.get(url, timeout=60, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", r.text, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", " ", body))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lesson", help="verify one shipped lesson by its slug")
    parser.add_argument("--source-text-dir", type=Path, help="directory of retrieved source text files named by source ID; when omitted, fetch live URLs")
    args = parser.parse_args()
    all_lessons = lessons.load_all()
    if args.lesson and args.lesson not in all_lessons:
        parser.error(f"unknown lesson: {args.lesson}")

    def source_text(sid: str, url: str) -> str:
        if args.source_text_dir:
            if not re.fullmatch(r"[a-z0-9-]+", sid):
                raise ValueError("invalid source ID")
            return (args.source_text_dir / (sid + ".txt")).read_text(encoding="utf-8")
        return page_text(url)

    failed = 0
    for slug, lesson in all_lessons.items():
        if args.lesson and slug != args.lesson:
            continue
        problems = lessons.check_offline(lesson)
        if not problems:
            if any(not c.get("source_id") for c in lesson["claims"].values()):
                problems.extend(lessons.check_against_source(lesson, source_text("default", lesson["source"]["url"])))
            for sid, source in lesson.get("sources", {}).items():
                problems.extend(lessons.check_against_source(lesson, source_text(sid, source["url"]), source_id=sid))
        print(f"{slug}: {len(lesson['claims'])} claims - {'OK' if not problems else str(len(problems)) + ' problem(s)'}")
        for p in problems:
            print("  -", p)
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

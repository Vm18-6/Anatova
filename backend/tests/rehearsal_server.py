"""Local-only browser rehearsal: capture synthetic verification email without a mail provider."""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from sqlalchemy.engine import make_url

from app.core.config import settings
from app.main import app
from app.services import mailer


def main() -> None:
    frontend = urlparse(settings.frontend_url)
    database = make_url(settings.DATABASE_URL)
    if (
        settings.ENVIRONMENT.lower() != "development"
        or frontend.scheme != "http"
        or frontend.hostname != "127.0.0.1"
        or database.host != "127.0.0.1"
        or not settings.REQUIRE_EMAIL_VERIFICATION
        or not mailer.configured()
    ):
        raise SystemExit("Use a disposable local stack with email verification required and a dummy email configuration.")
    mail_dir = Path(os.environ["E2E_CAPTURED_MAIL_DIR"])
    mail_dir.mkdir(mode=0o700, parents=True, exist_ok=True)

    def capture(to: str, subject: str, text: str, html: str) -> bool:  # noqa: ARG001
        if not re.fullmatch(r"launch\.[0-9]+@example\.com", to):
            return False
        path = mail_dir / f"{to}.txt"
        temp = path.with_suffix(".tmp")
        temp.write_text(text, encoding="utf-8")
        temp.replace(path)
        return True

    mailer.send = capture
    uvicorn.run(app, host="127.0.0.1", port=frontend.port or 8010, access_log=False)


if __name__ == "__main__":
    main()

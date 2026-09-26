#!/usr/bin/env python3
"""Check a Neon (or any managed PostgreSQL) connection the way ANATOVA will use it. Prints facts, never the URL or the password.

    NEON_DATABASE_URL='postgresql://...' backend/.venv/Scripts/python.exe deploy/neon_check.py      (run from the repository root)

Reports: endpoint type (direct / pooled), TLS, server version, whether the statement timeout option is accepted, the cold-connect time
(a suspended Neon compute needs a moment to wake), pool recovery after every connection is dropped (what scale-to-zero does), and the schema revision.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
url = os.environ.get("NEON_DATABASE_URL", "").strip()
if not url:
    sys.exit("ERROR: export NEON_DATABASE_URL first")
os.environ["DATABASE_URL"] = url
os.environ.setdefault("ENVIRONMENT", "development")

from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.core.config import normalize_database_url, settings  # noqa: E402
from app.db.session import make_engine  # noqa: E402

u = make_url(normalize_database_url(url))
host = u.host or ""
pooled = "-pooler" in host
ok = True


def line(label: str, value: str, good: bool = True) -> None:
    global ok
    ok &= good
    print(f"  {'OK  ' if good else 'WARN'} {label}: {value}")


print("connection facts (host and credentials are not shown)")
line("driver", u.drivername, u.drivername == "postgresql+psycopg")
line("endpoint", "POOLED (-pooler): migrations and the statement timeout need the DIRECT endpoint" if pooled else "direct", not pooled)
line("host looks like Neon", "yes" if host.endswith(".neon.tech") else "no (fine for other providers)")
eng = make_engine(u.render_as_string(hide_password=False))
t0 = time.time()
with eng.connect() as c:
    cold = time.time() - t0
    ssl = c.execute(text("select ssl from pg_stat_ssl where pid = pg_backend_pid()")).scalar()
    line("TLS in use", str(bool(ssl)), bool(ssl))
    line("server", c.execute(text("show server_version")).scalar())
    timeout = c.execute(text("show statement_timeout")).scalar()
    want = f"{settings.DB_STATEMENT_TIMEOUT_MS // 1000}s" if settings.DB_STATEMENT_TIMEOUT_MS else "0"
    line("statement_timeout", f"{timeout} (expected {want} on a direct endpoint)", pooled or timeout in (want, f"{settings.DB_STATEMENT_TIMEOUT_MS}ms"))
    line("first connection", f"{cold:.2f}s (a suspended Neon compute wakes on the first connection; the app allows {settings.DB_CONNECT_TIMEOUT_SECONDS}s)", cold < settings.DB_CONNECT_TIMEOUT_SECONDS)
    pid = c.execute(text("select pg_backend_pid()")).scalar()
    try:
        rev = c.execute(text("select version_num from alembic_version")).scalar()
        line("schema revision", str(rev))
    except Exception:  # noqa: BLE001
        c.rollback()
        line("schema revision", "no alembic_version table yet (fresh database: run the migration next)")
with make_engine(u.render_as_string(hide_password=False)).connect() as admin:
    try:
        admin.execute(text("select pg_terminate_backend(pid) from pg_stat_activity where usename = current_user and datname = current_database() and pid <> pg_backend_pid()"))
        admin.commit()
    except Exception as e:  # noqa: BLE001
        print("  info could not simulate a dropped connection:", type(e).__name__)
t1 = time.time()
with eng.connect() as c:
    line("pool after all connections were dropped", f"reconnected in {time.time() - t1:.2f}s (pool_pre_ping)", c.execute(text("select pg_backend_pid()")).scalar() != pid)
print("RESULT:", "READY" if ok else "REVIEW THE WARNINGS ABOVE")
sys.exit(0 if ok else 1)

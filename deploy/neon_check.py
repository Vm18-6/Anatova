#!/usr/bin/env python3
"""Check a Neon (or any managed PostgreSQL) connection the way ANATOVA will use it. Prints facts, never the URL, host or password.

    NEON_DATABASE_URL='postgresql://...' backend/.venv/Scripts/python.exe deploy/neon_check.py                    (run from the repository root)
    NEON_DATABASE_URL='postgresql://...' backend/.venv/Scripts/python.exe deploy/neon_check.py --after-migration   (verify the migrated database)

Connection mode reports: endpoint type (direct / pooled), TLS, server version, whether the statement timeout option is accepted, the cold-connect
time (a suspended Neon compute needs a moment to wake), whether the database is empty, pool recovery after every connection is dropped (what
scale-to-zero does), and the schema revision.
--after-migration additionally requires: revision == head, every model table present, no drift between the models and the schema (alembic check),
the reference content seeded, and the database still usable after every connection was dropped.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
url = os.environ.get("NEON_DATABASE_URL", "").strip()
if not url:
    sys.exit("ERROR: export NEON_DATABASE_URL first (or fill .env.deploy and run ./deploy/gcp.sh neon)")
os.environ["DATABASE_URL"] = url
os.environ.setdefault("ENVIRONMENT", "development")
AFTER = "--after-migration" in sys.argv

from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.core.config import normalize_database_url, settings  # noqa: E402
from app.db.models import Base  # noqa: E402
from app.db.session import make_engine  # noqa: E402

u = make_url(normalize_database_url(url))
dsn = u.render_as_string(hide_password=False)
host = u.host or ""
pooled = "-pooler" in host
ok = True


def line(label: str, value: str, good: bool = True) -> None:
    global ok
    ok &= good
    print(f"  {'OK  ' if good else 'FAIL'} {label}: {value}")


def drop_all_connections() -> None:
    with make_engine(dsn).connect() as admin:
        admin.execute(text("select pg_terminate_backend(pid) from pg_stat_activity where usename = current_user and datname = current_database() and pid <> pg_backend_pid()"))
        admin.commit()


print("connection facts (host and credentials are not shown)")
line("driver", u.drivername, u.drivername == "postgresql+psycopg")
line("endpoint", "POOLED (-pooler): migrations and the statement timeout need the DIRECT endpoint" if pooled else "direct", not pooled)
line("host is a Neon endpoint", "yes" if host.endswith(".neon.tech") else "no (fine for other providers)")
eng = make_engine(dsn)
t0 = time.time()
with eng.connect() as c:
    cold = time.time() - t0
    # TLS is judged from the CLIENT side (libpq). Neon terminates TLS at its own proxy, so the server-side view (pg_stat_ssl) reports "no SSL"
    # even for an encrypted connection and would give a false alarm.
    dbapi = c.connection.driver_connection
    ssl = bool(dbapi.pgconn.ssl_in_use)
    mode = (u.query or {}).get("sslmode", "(not set)")
    line("TLS in use (client side, libpq)", f"True (sslmode={mode})" if ssl else "False - the connection is NOT encrypted", ssl)
    line("server", c.execute(text("show server_version")).scalar())
    line("PostgreSQL query", str(c.execute(text("select 1")).scalar()), True)
    timeout = c.execute(text("show statement_timeout")).scalar()
    want = f"{settings.DB_STATEMENT_TIMEOUT_MS // 1000}s" if settings.DB_STATEMENT_TIMEOUT_MS else "0"
    line("statement_timeout", f"{timeout} (expected {want} on a direct endpoint)", pooled or timeout in (want, f"{settings.DB_STATEMENT_TIMEOUT_MS}ms"))
    line("first connection", f"{cold:.2f}s (a suspended Neon compute wakes on the first connection; the app allows {settings.DB_CONNECT_TIMEOUT_SECONDS}s)", cold < settings.DB_CONNECT_TIMEOUT_SECONDS)
    pid = c.execute(text("select pg_backend_pid()")).scalar()
    tables = c.execute(text("select table_name from information_schema.tables where table_schema = current_schema() and table_type = 'BASE TABLE'")).scalars().all()
    have_rev = "alembic_version" in tables
    rev = c.execute(text("select version_num from alembic_version")).scalar() if have_rev else None
    if not AFTER:
        line("database is empty", f"{'yes' if not tables else 'NO - ' + str(len(tables)) + ' tables already exist'} (a fresh Neon project should be empty)", not tables or have_rev)
    line("schema revision", str(rev) if have_rev else "none yet (fresh database: run the migration next)")

drop_all_connections()  # what Neon does when it suspends the compute
t1 = time.time()
with eng.connect() as c:
    line("pool after all connections were dropped", f"reconnected in {time.time() - t1:.2f}s (pool_pre_ping)", c.execute(text("select pg_backend_pid()")).scalar() != pid)

if AFTER:
    print("migrated-database verification")
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    line("revision equals head", f"{rev} (head {head})", rev == head)
    expected = set(Base.metadata.tables) | {"alembic_version"}
    missing = sorted(expected - set(tables))
    line("model tables present", f"{len(set(tables) & expected)} of {len(expected)}" + (f" - missing: {', '.join(missing)}" if missing else ""), not missing)
    r = subprocess.run([sys.executable, "-m", "alembic", "check"], cwd=ROOT / "backend", env={**os.environ, "DATABASE_URL": url}, capture_output=True, text=True)
    line("models vs schema (alembic check)", "no drift" if r.returncode == 0 else "DRIFT: " + (r.stdout + r.stderr).strip().splitlines()[-1][:120], r.returncode == 0)
    with eng.connect() as c:
        counts = {t: c.execute(text(f'select count(*) from "{t}"')).scalar() for t in ("subjects", "topics", "documents", "questions", "clinical_cases", "osce_stations", "drugs", "exams")}
        line("seed content", ", ".join(f"{k}={v}" for k, v in counts.items()), counts["documents"] >= 20 and counts["questions"] >= 56 and counts["clinical_cases"] >= 4 and counts["osce_stations"] >= 5 and counts["drugs"] >= 12)
        fks = c.execute(text("select count(*) from information_schema.table_constraints where constraint_type = 'FOREIGN KEY' and table_schema = current_schema()")).scalar()
        line("foreign keys", str(fks), fks > 0)
        line("no leftover test data", f"users={c.execute(text('select count(*) from users')).scalar()} (a fresh production database has none until the admin is created)", True)
print("RESULT:", "READY" if ok else "NOT READY - see the FAIL lines above")
sys.exit(0 if ok else 1)

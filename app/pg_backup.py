"""Data-only snapshots for the admin UI. Never execute SQL from the archive."""

from datetime import UTC, datetime
from zipfile import ZIP_DEFLATED, ZipFile

from sqlalchemy import text

from app.database import engine
from monitor.coordination import LOCK_KEY

TABLES = ("stores", "store_status", "incidents")


def snapshot(directory, label, connection):
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
    path = directory / f"network_monitor_{label}_{stamp}.zip"
    tmp = path.with_suffix(".part")
    try:
        with ZipFile(tmp, "x", ZIP_DEFLATED) as archive, connection.connection.cursor() as cur:
            archive.writestr("revision", connection.scalar(text("SELECT version_num FROM alembic_version")))
            for table in TABLES:
                with archive.open(table, "w") as target, cur.copy(f"COPY {table} TO STDOUT") as stream:
                    for block in stream:
                        target.write(block)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def create(directory, label):
    with engine.begin() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return snapshot(directory, label, conn)


def restore(directory, source):
    with engine.begin() as conn, ZipFile(source) as archive:
        if archive.read("revision").decode() != conn.scalar(text("SELECT version_num FROM alembic_version")):
            raise RuntimeError("Schema mismatch")
        if not conn.scalar(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY}):
            raise RuntimeError("Stop monitoring before restoring")
        conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
        conn.exec_driver_sql("LOCK TABLE stores, store_status, incidents IN ACCESS EXCLUSIVE MODE")
        previous = snapshot(directory, "pre_restore", conn)
        conn.exec_driver_sql("TRUNCATE stores, store_status, incidents RESTART IDENTITY")
        with conn.connection.cursor() as cur:
            for table in TABLES:
                with archive.open(table) as src, cur.copy(f"COPY {table} FROM STDIN") as stream:
                    while block := src.read(65536):
                        stream.write(block)
            for table in ("stores", "incidents"):
                cur.execute(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                    f"coalesce(max(id), 1), count(*) > 0) FROM {table}"
                )
        return previous

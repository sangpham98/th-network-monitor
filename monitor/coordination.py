"""One database-wide monitoring round, including manual runs and restores."""

from contextlib import contextmanager

from sqlalchemy import text

from app.database import engine

LOCK_KEY = 845021100


@contextmanager
def round_lock():
    # Transaction locks are released on rollback, disconnect and cancellation.
    with engine.begin() as connection:
        yield connection.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": LOCK_KEY})


def busy():
    with engine.connect() as connection:
        return connection.scalar(
            text(
                "SELECT EXISTS (SELECT FROM pg_locks WHERE locktype='advisory' "
                "AND database=(SELECT oid FROM pg_database WHERE datname=current_database()) "
                "AND classid=0 AND objid=:key AND objsubid=1 AND granted)"
            ),
            {"key": LOCK_KEY},
        )

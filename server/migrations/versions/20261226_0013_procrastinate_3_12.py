"""procrastinate 3.12.0 job queue schema (from 3.10.0)

Applies the migration files of the releases 3.11.0 and 3.12.0, vendored unchanged from
``procrastinate/sql/migrations``. The "post" files drop functions that procrastinate 3.10
still calls: stop the Myboxi services before this migration and start them afterwards
(docs/betrieb-debian13.md).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-26
"""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SQL_DIR = Path(__file__).resolve().parents[1] / "sql"
MIGRATION_FILES = (
    "03.11.00_01_pre_fetch_job_skip_null_lock.sql",
    "03.12.00_01_pre_add_lock_mode.sql",
    "03.12.00_02_pre_retry_job_fail_on_queueing_lock_conflict.sql",
    "03.12.00_03_pre_add_todo_doing_lock_index.sql",
    "03.12.00_50_post_add_lock_mode.sql",
    "03.12.00_51_post_drop_id_lock_index.sql",
)


def _execute_script(sql: str) -> None:
    # Multi-statement scripts need asyncpg's simple query protocol, see revision 0002.
    dbapi_conn: Any = op.get_bind().connection.dbapi_connection
    dbapi_conn.run_async(lambda conn: conn.execute(sql))


def upgrade() -> None:
    for name in MIGRATION_FILES:
        sql = (SQL_DIR / "procrastinate_3.12.0_migrations" / name).read_text()
        # CONCURRENTLY cannot run in a transaction. The job table is small, so a short lock
        # is better than a migration that can stop halfway.
        _execute_script(sql.replace("INDEX CONCURRENTLY", "INDEX"))


def downgrade() -> None:
    """Back to the 3.10.0 schema; queued jobs are kept."""
    old_schema = (SQL_DIR / "procrastinate_3.10.0_schema.sql").read_text()
    functions = re.findall(r"^CREATE FUNCTION .*?^\$\$;$", old_schema, re.MULTILINE | re.DOTALL)
    old_type = re.search(
        r"^CREATE TYPE procrastinate_job_to_defer_v1 .*?^\);$", old_schema, re.MULTILINE | re.DOTALL
    )
    old_index = re.search(
        r"^CREATE INDEX procrastinate_jobs_id_lock_idx_v1 .*?;$", old_schema, re.MULTILINE
    )
    assert functions and old_type and old_index
    _execute_script(
        """
        DROP FUNCTION procrastinate_defer_jobs_v2(procrastinate_job_to_defer_v2[]);
        DROP FUNCTION procrastinate_defer_periodic_job_v3;
        DROP TYPE procrastinate_job_to_defer_v2;
        """
    )
    _execute_script(old_type.group())
    for function in functions:
        _execute_script(function.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1))
    _execute_script(
        f"""
        ALTER TABLE procrastinate_jobs DROP COLUMN lock_mode;
        DROP TYPE procrastinate_lock_mode;
        DROP INDEX procrastinate_jobs_todo_doing_lock_idx_v1;
        {old_index.group()}
        """
    )

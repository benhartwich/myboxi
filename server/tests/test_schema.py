"""Schema checks: migrations match the models, round-trip, DB-level tenant isolation (SPEC §3)."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import procrastinate
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import insert, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from myboxi_server.models import Asset, Base, Content, ContentItem, Tenant
from myboxi_server.settings import Settings

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
# Columns that exist only in migrations (maintained by triggers, not mapped in the ORM).
TRIGGER_ONLY_COLUMNS = {
    ("tenant", "config_rev_xact"),
    ("device", "device_rev_xact"),
    ("content", "rev_xact"),
}


def _include(obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any) -> bool:
    if type_ == "table" and name is not None and name.startswith("procrastinate"):
        return False
    if type_ == "column" and reflected and compare_to is None:
        return (obj.table.name, name) not in TRIGGER_ONLY_COLUMNS
    return True


@pytest.mark.filterwarnings("ignore:Did not recognize type 'xid8'")
async def test_models_match_migrations(engine: AsyncEngine) -> None:
    def diff(conn: Connection) -> list[Any]:
        ctx = MigrationContext.configure(
            conn, opts={"include_object": _include, "compare_type": True}
        )
        return compare_metadata(ctx, Base.metadata)

    async with engine.connect() as conn:
        changes = await conn.run_sync(diff)
    assert changes == []


@pytest.fixture
async def scratch_db(settings: Settings) -> AsyncIterator[str]:
    """A throwaway database next to the test database."""
    base, _, _ = settings.async_database_url.rpartition("/")
    name = f"myboxi_mig_{uuid.uuid4().hex[:8]}"
    admin = create_async_engine(settings.async_database_url, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield f"{base}/{name}"
    finally:
        async with admin.connect() as conn:
            await conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        await admin.dispose()


def test_migrations_downgrade_and_upgrade(scratch_db: str) -> None:
    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["database_url"] = scratch_db
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


# Everything in the job queue schema except the column order, which ALTER TABLE cannot match.
_JOB_SCHEMA_QUERY = text(
    """
    SELECT 'function', p.oid::regprocedure::text, pg_get_functiondef(p.oid)
      FROM pg_proc p
     WHERE p.pronamespace = 'public'::regnamespace AND p.proname LIKE '%procrastinate%'
    UNION ALL
    SELECT 'column', c.relname || '.' || a.attname,
           format_type(a.atttypid, a.atttypmod) || ' ' || a.attnotnull || ' '
           || coalesce(pg_get_expr(d.adbin, d.adrelid), '')
      FROM pg_class c
      JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
      LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
     WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'c')
       AND c.relname LIKE '%procrastinate%'
    UNION ALL
    SELECT 'index', indexname::text, indexdef FROM pg_indexes
     WHERE schemaname = 'public' AND tablename LIKE '%procrastinate%'
    UNION ALL
    SELECT 'constraint', conname::text, pg_get_constraintdef(oid) FROM pg_constraint
     WHERE connamespace = 'public'::regnamespace AND conrelid::regclass::text LIKE '%procrastinate%'
    UNION ALL
    SELECT 'trigger', tgname::text, pg_get_triggerdef(oid) FROM pg_trigger
     WHERE NOT tgisinternal AND tgrelid::regclass::text LIKE '%procrastinate%'
    UNION ALL
    SELECT 'enum', t.typname::text, string_agg(e.enumlabel, ',' ORDER BY e.enumsortorder)
      FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid
     WHERE t.typname LIKE '%procrastinate%' GROUP BY t.typname
    """
)


def _job_schema(url: str) -> dict[tuple[str, str], str]:
    async def read() -> dict[tuple[str, str], str]:
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            rows = (await conn.execute(_JOB_SCHEMA_QUERY)).all()
        await engine.dispose()
        return {(kind, name): definition for kind, name, definition in rows}

    return asyncio.run(read())


def _run_script(url: str, sql: str) -> None:
    async def run() -> None:
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            raw: Any = (await conn.get_raw_connection()).driver_connection
            await raw.execute(sql)
        await engine.dispose()

    asyncio.run(run())


def test_job_queue_schema_matches_installed_procrastinate(scratch_db: str) -> None:
    """The vendored migrations end at the schema of the pinned procrastinate release."""
    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["database_url"] = scratch_db
    command.upgrade(cfg, "head")
    migrated = _job_schema(scratch_db)
    command.downgrade(cfg, "base")
    assert _job_schema(scratch_db) == {}
    _run_script(
        scratch_db, (Path(procrastinate.__file__).parent / "sql" / "schema.sql").read_text()
    )
    assert migrated == _job_schema(scratch_db)


def test_procrastinate_3_12_keeps_queued_jobs(scratch_db: str) -> None:
    """Revision 0013: jobs survive the upgrade and the way back, and 0012 is restored exactly."""
    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["database_url"] = scratch_db
    command.upgrade(cfg, "0012")
    before = _job_schema(scratch_db)
    _run_script(
        scratch_db,
        "INSERT INTO procrastinate_jobs (queue_name, task_name, lock, args)"
        " VALUES ('default', 'transcode', 'l', '{\"a\": 1}')",
    )
    count = (
        "DO $$ BEGIN ASSERT (SELECT count(*) FROM procrastinate_jobs"
        " WHERE status = 'todo' AND lock = 'l' AND args = '{\"a\": 1}') = 1; END $$"
    )
    command.upgrade(cfg, "0013")
    _run_script(scratch_db, count)
    command.downgrade(cfg, "0012")
    _run_script(scratch_db, count)
    assert _job_schema(scratch_db) == before


async def test_composite_fk_blocks_cross_tenant_links(engine: AsyncEngine) -> None:
    """CLAUDE.md rule 7: the database refuses to link rows of different tenants."""
    t1, t2 = uuid.uuid4(), uuid.uuid4()
    asset_t2, content_t1 = uuid.uuid4(), uuid.uuid4()
    async with engine.begin() as conn:
        await conn.execute(insert(Tenant), [{"id": t1, "name": "A"}, {"id": t2, "name": "B"}])
        await conn.execute(
            insert(Asset).values(
                id=asset_t2,
                tenant_id=t2,
                sha256="b" * 64,
                mime="audio/ogg; codecs=opus",
                bytes=1,
                storage_path="bb/bb/x.opus",
            )
        )
        await conn.execute(
            insert(Content).values(id=content_t1, tenant_id=t1, kind="collection", title="x")
        )
    with pytest.raises(IntegrityError):
        async with engine.begin() as conn:
            await conn.execute(
                insert(ContentItem).values(
                    tenant_id=t1,
                    content_id=content_t1,
                    position=0,
                    asset_id=asset_t2,
                    title="x",
                    duration_ms=1,
                )
            )

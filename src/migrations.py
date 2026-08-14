from pathlib import Path

import asyncpg
import structlog

log = structlog.get_logger()

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
MIGRATION_LOCK_ID = 8274619203847561


async def apply_migrations(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute("SELECT pg_advisory_lock($1)", MIGRATION_LOCK_ID)
        try:
            await _ensure_registry(conn)
            applied = await _applied_versions(conn)
            pending = [(v, p) for v, p in _discover() if v not in applied]

            if not pending:
                log.info("migrations.up_to_date", applied=len(applied))
                return

            for version, path in pending:
                await _apply_one(conn, version, path)
        finally:
            await conn.execute("SELECT pg_advisory_unlock($1)", MIGRATION_LOCK_ID)


async def _ensure_registry(conn: asyncpg.Connection) -> None:
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version    text PRIMARY KEY,
            applied_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )


async def _applied_versions(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch("SELECT version FROM schema_migrations")
    return {r["version"] for r in rows}


def _discover() -> list[tuple[str, Path]]:
    found: dict[str, Path] = {}
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        version = path.name.split("_", 1)[0]
        if version in found:
            raise RuntimeError(
                f"duplicate migration version {version!r}: "
                f"{found[version].name} and {path.name}"
            )
        found[version] = path
    return sorted(found.items())


async def _apply_one(conn: asyncpg.Connection, version: str, path: Path) -> None:
    sql = path.read_text(encoding="utf-8")
    try:
        async with conn.transaction():
            await conn.execute(sql)
            await conn.execute(
                "INSERT INTO schema_migrations (version) VALUES ($1)", version
            )
    except Exception:
        log.error("migrations.failed", version=version, file=path.name)
        raise
    log.info("migrations.applied", version=version, file=path.name)


# ---------------------------------------------------------------------------
# Design notes
#
# 1. Blocking lock (pg_advisory_lock, not pg_try_advisory_lock)
#    When several app instances boot together, exactly one must run the
#    migrations. The losers block until the winner finishes, then re-read
#    schema_migrations and find nothing pending. The alternative -- skip and
#    continue -- lets an instance start serving traffic against a schema that
#    does not exist yet. Slower boot is cheaper than that race.
#
# 2. One connection for lock + work
#    Advisory locks are session-scoped: they belong to the connection, not the
#    transaction. Taking the lock on one pooled connection and running the
#    migrations on another would leave the work unprotected. Everything here
#    runs inside a single pool.acquire() block, and the unlock sits in finally
#    so a mid-flight exception cannot strand the lock.
#
# 3. Version = numeric filename prefix, not the whole filename
#    Storing "001" instead of "001_init.sql" means a file can be renamed for
#    clarity without the runner treating it as new and re-running it. The cost
#    is that two files sharing a prefix would silently collide, so _discover()
#    raises on duplicates instead of quietly dropping one.
#
# 4. Registry creation is bootstrap, not a migration
#    schema_migrations is created outside any migration transaction. If it were
#    created inside one and that transaction rolled back, the registry itself
#    would vanish -- so every applied migration would look unapplied and rerun.
#
# Note on multi-statement SQL: asyncpg's execute() uses the simple query
# protocol when called without parameters, which accepts several statements in
# one string. Passing parameters switches it to prepared statements, which do
# not. That is why the migration body is executed with no args and the registry
# insert is a separate parameterised call.
# ---------------------------------------------------------------------------
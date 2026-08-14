import asyncpg
import pytest
import pytest_asyncio

from src import migrations
from src.config import settings
from src.migrations import apply_migrations


@pytest_asyncio.fixture
async def pool():
    p = await asyncpg.create_pool(dsn=settings.database_url)
    await p.execute("DROP TABLE IF EXISTS schema_migrations, t999 CASCADE")
    yield p
    await p.execute("DROP TABLE IF EXISTS t999 CASCADE")
    await p.close()


async def test_applies_once(pool):
    await apply_migrations(pool)
    first = await pool.fetchval("SELECT count(*) FROM schema_migrations")

    await apply_migrations(pool)
    second = await pool.fetchval("SELECT count(*) FROM schema_migrations")

    assert first > 0
    assert first == second


async def test_new_migration_applied(pool, tmp_path, monkeypatch):
    (tmp_path / "001_create_t999.sql").write_text("CREATE TABLE t999 (id int);")
    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", tmp_path)

    await apply_migrations(pool)

    versions = await pool.fetch("SELECT version FROM schema_migrations")
    assert [r["version"] for r in versions] == ["001"]

    exists = await pool.fetchval("SELECT to_regclass('public.t999') IS NOT NULL")
    assert exists is True


async def test_duplicate_version_raises(pool, tmp_path, monkeypatch):
    (tmp_path / "001_a.sql").write_text("SELECT 1;")
    (tmp_path / "001_b.sql").write_text("SELECT 1;")
    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", tmp_path)

    with pytest.raises(RuntimeError, match="duplicate migration version"):
        await apply_migrations(pool)
import os

import httpx
import pytest

from vigil.db import Base, connect, create_tables


@pytest.fixture
async def database_url(tmp_path):
    """SQLite by default; set TEST_DATABASE_URL to run against Postgres (CI does)."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        yield f"sqlite+aiosqlite:///{tmp_path}/test.db"
        return
    engine, _ = connect(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()
    yield url


@pytest.fixture
async def db(database_url):
    engine, sessions = connect(database_url)
    await create_tables(engine)
    yield sessions
    await engine.dispose()


@pytest.fixture
async def client():
    async with httpx.AsyncClient() as c:
        yield c

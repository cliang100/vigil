import httpx
import pytest

from vigil.db import connect, create_tables


@pytest.fixture
async def db(tmp_path):
    engine, sessions = connect(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    await create_tables(engine)
    yield sessions
    await engine.dispose()


@pytest.fixture
async def client():
    async with httpx.AsyncClient() as c:
        yield c

import os
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

# app/main.py 를 "import main" 으로 불러올 수 있게 한다
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import meeting


@pytest.fixture
def isolated_db(monkeypatch):
    dsn = os.getenv("TEST_MEETING_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TEST_MEETING_DATABASE_URL for PostgreSQL integration tests")
    schema = "test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        monkeypatch.setenv("DATABASE_URL", make_conninfo(dsn, options="-csearch_path=" + schema))
        monkeypatch.setattr(meeting, "_schema_ready", False)
        try:
            yield
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

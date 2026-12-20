import json
import sqlite3

import pytest

from local_agent import config
from local_agent.agents.chat.tools import list_jobs


@pytest.fixture
def jobs_db(tmp_path, monkeypatch):
    path = tmp_path / "jobs.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE jobs (id INTEGER, title TEXT)")
        db.executemany("INSERT INTO jobs VALUES (?, ?)", [(i, f"job {i}") for i in range(7)])
    monkeypatch.setattr(config, "JOBS_DB_PATH", str(path))
    return path


def test_returns_the_first_five_jobs(jobs_db):
    rows = json.loads(list_jobs.invoke({}))
    assert rows == [{"id": i, "title": f"job {i}"} for i in range(5)]


def test_missing_database_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "JOBS_DB_PATH", str(tmp_path / "nope.db"))
    with pytest.raises(sqlite3.OperationalError):
        list_jobs.invoke({})
    assert not (tmp_path / "nope.db").exists()  # read-only mode doesn't create it

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from local_agent import config, jobs

MID, SENIOR, IC = "Mid Level", "Senior Level", "Individual Contributor"


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "jobs #1.db"  # "#" would cut a path short in a database URI
    rows = [
        # object_id, seniority_level, role_type, description, record_created_date
        ("old", MID, IC, "text", "2026-12-01"),
        ("newest", SENIOR, IC, "text", "2026-12-09"),
        ("manager", SENIOR, "People Manager", "text", "2026-12-08"),
        ("entry", "Entry Level", IC, "text", "2026-12-07"),
        ("no-text", MID, IC, "  ", "2026-12-06"),
        ("unknown", "", "", "text", "2026-12-05"),
        ("middle", MID, IC, "text", "2026-12-04"),
    ]
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE jobs (object_id, title DEFAULT 'Engineer', company DEFAULT 'Acme', apply_url DEFAULT 'url',"
            " seniority_level, role_type, description, record_created_date, resume_points NOT NULL DEFAULT '')"
        )
        db.executemany(
            "INSERT INTO jobs (object_id, seniority_level, role_type, description, record_created_date)"
            " VALUES (?, ?, ?, ?, ?)",
            rows,
        )
    db.close()
    monkeypatch.setattr(config, "JOBS_DB_PATH", str(path))
    return path


def ids(found):
    return [job.id for job in found]


def test_recent_filters_and_sorts_newest_first(db_path):
    found = jobs.recent()
    assert ids(found) == ["newest", "unknown", "middle", "old"]
    assert found[0] == jobs.Job("newest", "Engineer", "Acme", "url", "text")
    assert ids(jobs.recent(2)) == ["newest", "unknown"]


def test_by_id_skips_the_filters_and_keeps_the_order(db_path):
    assert ids(jobs.by_id(["old", "manager"])) == ["old", "manager"]
    with pytest.raises(jobs.JobsError, match="No job with ID nope"):
        jobs.by_id(["old", "nope"])


def resume_points(path):
    with closing(sqlite3.connect(path)) as db:
        return dict(db.execute("SELECT object_id, resume_points FROM jobs WHERE resume_points <> ''"))


def test_saves_a_resumes_full_path_on_its_job_only(db_path, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    jobs.save_resume_path("old", Path("resumes/a/resume.pdf"))
    assert resume_points(db_path) == {"old": str(tmp_path.resolve() / "resumes/a/resume.pdf")}
    # Making it again replaces the path.
    jobs.save_resume_path("old", Path("/b/resume.pdf"))
    assert resume_points(db_path) == {"old": "/b/resume.pdf"}


def test_saving_a_path_can_fail(db_path, monkeypatch):
    with pytest.raises(jobs.JobsError, match="No job with ID nope"):
        jobs.save_resume_path("nope", Path("/b/resume.pdf"))
    db_path.chmod(0o444)
    with pytest.raises(jobs.JobsError, match="Couldn't update"):
        jobs.save_resume_path("old", Path("/b/resume.pdf"))
    assert resume_points(db_path) == {}


def test_missing_database_is_an_error_and_isnt_created(tmp_path, monkeypatch):
    path = tmp_path / "nope.db"
    monkeypatch.setattr(config, "JOBS_DB_PATH", str(path))
    with pytest.raises(jobs.JobsError, match="nope.db"):
        jobs.recent()
    with pytest.raises(jobs.JobsError, match="nope.db"):
        jobs.save_resume_path("old", Path("/b/resume.pdf"))
    assert not path.exists()


def test_unset_path_is_an_error(monkeypatch):
    monkeypatch.setattr(config, "JOBS_DB_PATH", "")
    with pytest.raises(jobs.JobsError, match="JOBS_DB_PATH"):
        jobs.recent()

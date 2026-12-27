"""The resume agent's only access to the jobs database. All it writes is where a job's resume is."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from local_agent import config

# The same filters as profile.yaml in the resume-generator project. A blank value passes, as it does there.
SENIORITY = ("", "Mid Level", "Senior Level")
ROLE_TYPES = ("", "Individual Contributor")

COLUMNS = "SELECT object_id AS id, title, company, apply_url AS url, description FROM jobs"


class JobsError(Exception):
    """The jobs database couldn't be read or updated."""


@dataclass(frozen=True)
class Job:
    id: str
    title: str
    company: str
    url: str
    description: str


def recent(limit: int = 5) -> list[Job]:
    """The newest jobs that pass the filters and have a description, newest first."""
    return query(
        f"{COLUMNS} WHERE seniority_level IN ({marks(SENIORITY)}) AND role_type IN ({marks(ROLE_TYPES)})"
        " AND trim(description) <> '' ORDER BY record_created_date DESC LIMIT ?",
        (*SENIORITY, *ROLE_TYPES, limit),
    )


def by_id(ids: list[str]) -> list[Job]:
    """These jobs, in this order, whether or not they pass the filters."""
    found = {job.id: job for job in query(f"{COLUMNS} WHERE object_id IN ({marks(ids)})", tuple(ids))}
    if missing := [id for id in ids if id not in found]:
        raise JobsError(f"No job with ID {', '.join(missing)}.")
    return [found[id] for id in ids]


def save_resume_path(id: str, pdf: Path) -> None:
    """Put the full path of a job's resume in its resume_points, replacing what was there."""
    with connect("rw") as db, db:  # the second one commits, or undoes the change on an error
        updated = db.execute("UPDATE jobs SET resume_points = ? WHERE object_id = ?", (str(pdf.resolve()), id))
        if updated.rowcount == 0:
            raise JobsError(f"No job with ID {id}.")


def marks(values) -> str:
    return ", ".join("?" for _ in values)


def query(sql: str, values: tuple) -> list[Job]:
    with connect("ro") as db:
        return [Job(*row) for row in db.execute(sql, values)]


@contextmanager
def connect(mode: str) -> Iterator[sqlite3.Connection]:
    """Open the database to read ("ro") or also write ("rw"). Neither creates it if it's missing."""
    if not config.JOBS_DB_PATH:
        raise JobsError("JOBS_DB_PATH must be set in .env.")
    uri = Path(config.JOBS_DB_PATH).expanduser().absolute().as_uri()
    try:
        # If the scraper is writing, sqlite3 waits up to 5 seconds for it.
        with closing(sqlite3.connect(f"{uri}?mode={mode}", uri=True)) as db:
            yield db
    except sqlite3.Error as error:
        raise JobsError(f"Couldn't {'read' if mode == 'ro' else 'update'} {config.JOBS_DB_PATH}: {error}") from error

import os
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime

import psycopg
import pytest

from radar.config import ROOT, Company
from radar.sources import Job
from radar.store import Connection, connect, find_failing, save_crawl, save_failure

ACME = Company("Acme", "lever", "acme", "indian")
NOW = datetime(2026, 1, 1, tzinfo=UTC)
INTERN = Job(
    external_id="1",
    title="Backend Intern",
    url="https://example.com/1",
    department="Engineering",
    employment_type=None,
    description_raw="<p>Build things</p>",
    location_raw="Bengaluru",
    is_remote=False,
    posted_at=NOW,
)
ANALYST = replace(INTERN, external_id="2", title="Data Analyst")


@pytest.fixture
def conn() -> Iterator[Connection]:
    """A fresh copy of the schema that is rolled back after the test."""
    with connect(os.environ["DATABASE_URL"]) as conn, conn.transaction(force_rollback=True):
        conn.execute("CREATE SCHEMA radar_test")
        conn.execute("SET LOCAL search_path TO radar_test")
        conn.execute((ROOT / "schema.sql").read_text())
        yield conn


def crawl(conn: Connection, *jobs: Job) -> str:
    return save_crawl(conn, ACME, NOW, list(jobs), lambda job: True).status


def events(conn: Connection) -> list[tuple[str, str]]:
    rows = conn.execute(
        "SELECT e.type, j.external_id FROM job_events e JOIN jobs j ON j.id = e.job_id ORDER BY e.id"
    )
    return [(row["type"], row["external_id"]) for row in rows]


def pending(conn: Connection) -> list[str]:
    rows = conn.execute("SELECT external_id FROM jobs WHERE alert_status = 'pending'")
    return [row["external_id"] for row in rows]


def test_first_crawl_saves_without_alerting(conn: Connection) -> None:
    crawl(conn, INTERN)
    assert events(conn) == [("opened", "1")]
    assert pending(conn) == []


def test_identical_crawl_changes_nothing(conn: Connection) -> None:
    crawl(conn, INTERN)
    crawl(conn, INTERN)
    assert events(conn) == [("opened", "1")]


def test_new_job_alerts_once(conn: Connection) -> None:
    crawl(conn, INTERN)
    crawl(conn, INTERN, ANALYST)
    crawl(conn, INTERN, ANALYST)
    assert events(conn) == [("opened", "1"), ("opened", "2")]
    assert pending(conn) == ["2"]


def test_job_that_starts_to_match_alerts_once(conn: Connection) -> None:
    def crawl_for_india(*jobs: Job) -> None:
        save_crawl(conn, ACME, NOW, list(jobs), lambda job: job.location_raw == "Bengaluru")

    abroad = replace(ANALYST, location_raw="Singapore")
    crawl_for_india(INTERN, abroad)
    crawl_for_india(replace(INTERN, title="Platform Intern"), abroad)
    assert pending(conn) == []
    crawl_for_india(INTERN, ANALYST)
    assert pending(conn) == ["2"]
    conn.execute("UPDATE jobs SET alert_status = 'sent' WHERE alert_status = 'pending'")
    crawl_for_india(INTERN, abroad)
    crawl_for_india(INTERN, ANALYST)
    assert pending(conn) == []


def test_update_keeps_only_the_changed_values(conn: Connection) -> None:
    crawl(conn, INTERN)
    crawl(conn, replace(INTERN, title="Platform Intern"))
    event = conn.execute("SELECT * FROM job_events WHERE type = 'updated'").fetchone()
    assert event["old_values"] == {"title": "Backend Intern"}
    assert event["new_values"] == {"title": "Platform Intern"}


def test_description_edit_keeps_both_full_texts(conn: Connection) -> None:
    crawl(conn, INTERN)
    crawl(conn, replace(INTERN, description_raw="<p>₹50k a month</p>"))
    crawl(conn, replace(INTERN, description_raw="<p>₹50k a month</p>"))
    updates = conn.execute("SELECT * FROM job_events WHERE type = 'updated'").fetchall()
    assert [(u["old_values"], u["new_values"]) for u in updates] == [
        ({"description_raw": "<p>Build things</p>"}, {"description_raw": "<p>₹50k a month</p>"})
    ]


def test_close_then_reopen(conn: Connection) -> None:
    crawl(conn, INTERN, ANALYST)
    crawl(conn, INTERN)
    crawl(conn, INTERN, ANALYST)
    assert events(conn)[2:] == [("closed", "2"), ("reopened", "2")]
    assert pending(conn) == []


def test_failed_run_closes_nothing(conn: Connection) -> None:
    crawl(conn, INTERN)
    save_failure(conn, ACME, NOW, "timeout")
    assert events(conn) == [("opened", "1")]


def test_failures_in_a_row_are_reported_at_every_multiple(conn: Connection) -> None:
    def fail() -> list[int]:
        save_failure(conn, ACME, NOW, "timeout")
        return [row["runs"] for row in find_failing(conn, 2)]

    crawl(conn, INTERN)
    assert find_failing(conn, 2) == []
    assert [fail() for _ in range(4)] == [[], [2], [], [4]]
    crawl(conn, INTERN)
    assert find_failing(conn, 2) == []
    assert [fail(), fail()] == [[], [2]]


def test_zero_jobs_needs_a_second_empty_crawl(conn: Connection) -> None:
    crawl(conn, INTERN)
    assert crawl(conn) == "suspicious"
    save_failure(conn, ACME, NOW, "timeout")
    assert events(conn) == [("opened", "1")]
    assert crawl(conn) == "ok"
    assert events(conn)[1:] == [("closed", "1")]


def test_jobs_returning_after_a_suspicious_run_stay_open(conn: Connection) -> None:
    crawl(conn, INTERN)
    crawl(conn)
    crawl(conn, INTERN)
    assert crawl(conn) == "suspicious"
    assert events(conn) == [("opened", "1")]


def test_empty_first_crawl_does_not_count_as_the_first(conn: Connection) -> None:
    assert crawl(conn) == "suspicious"
    crawl(conn, INTERN)
    assert pending(conn) == []


def test_events_cannot_be_edited(conn: Connection) -> None:
    crawl(conn, INTERN)
    with pytest.raises(psycopg.errors.RaiseException), conn.transaction():
        conn.execute("DELETE FROM job_events")

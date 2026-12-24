from collections.abc import Callable
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from hashlib import md5
from typing import Any, Literal

import psycopg
from psycopg.rows import DictRow, dict_row
from psycopg.types.json import Jsonb

from radar.config import Company
from radar.locations import locate
from radar.sources import Job

Connection = psycopg.Connection[DictRow]

# Only what the source published. Values we derive can change with our own code.
TRACKED = (
    "title",
    "url",
    "department",
    "employment_type",
    "description_raw",
    "location_raw",
    "is_remote",
    "posted_at",
)
# Descriptions are 95% of the data and Neon caps monthly downloads, so crawls read their hashes.
STORED = ", ".join(
    ["id", "external_id", "closed_at", "alert_status", "md5(description_raw) AS description_md5"]
    + [field for field in TRACKED if field != "description_raw"]
)


@dataclass(frozen=True)
class CrawlResult:
    status: Literal["ok", "suspicious"]
    counts: dict[str, int]


def connect(url: str) -> Connection:
    return psycopg.connect(url, row_factory=dict_row, options="-c timezone=UTC", autocommit=True)


def load_described_jobs(conn: Connection, company: Company) -> dict[str, Job]:
    """Return the open jobs whose description is already saved, by external id."""
    columns = ", ".join(field.name for field in fields(Job))
    rows = conn.execute(
        f"""SELECT {columns} FROM jobs WHERE company = %s AND source = %s
            AND closed_at IS NULL AND description_raw IS NOT NULL""",
        (company.name, company.source),
    )
    return {row["external_id"]: Job(**row) for row in rows}


def save_crawl(
    conn: Connection,
    company: Company,
    started_at: datetime,
    jobs: list[Job],
    should_alert: Callable[[Job], bool],
) -> CrawlResult:
    """Record one successful fetch: the run, every job change and any alerts, or nothing."""
    key = (company.name, company.source)
    counts = dict.fromkeys(("opened", "updated", "closed", "reopened"), 0)
    with conn.transaction():
        stored = {
            row["external_id"]: row
            for row in conn.execute(
                f"SELECT {STORED} FROM jobs WHERE company = %s AND source = %s", key
            )
        }
        first_crawl = not conn.execute(
            "SELECT 1 FROM crawl_runs WHERE company = %s AND source = %s AND status = 'ok' LIMIT 1",
            key,
        ).fetchone()
        previous = conn.execute(
            """SELECT status FROM crawl_runs
               WHERE company = %s AND source = %s AND status <> 'failed' ORDER BY id DESC LIMIT 1""",
            key,
        ).fetchone()

        # Some sources answer a wrong slug with an empty list, so an empty first crawl counts too.
        had_jobs = any(row["closed_at"] is None for row in stored.values())
        confirmed = previous is not None and previous["status"] == "suspicious"
        if not jobs and (had_jobs or first_crawl) and not confirmed:
            _add_run(conn, company, started_at, "suspicious", job_count=0)
            return CrawlResult("suspicious", counts)

        run_id = _add_run(conn, company, started_at, "ok", job_count=len(jobs))

        def add_event(
            job_id: int, kind: str, old: dict[str, Any] | None, new: dict[str, Any]
        ) -> None:
            conn.execute(
                """INSERT INTO job_events (job_id, run_id, type, old_values, new_values, at)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (job_id, run_id, kind, _to_json(old), _to_json(new), started_at),
            )
            counts[kind] += 1

        for job in jobs:
            row = stored.pop(job.external_id, None)
            if row is None:
                alert = not first_crawl and should_alert(job)
                job_id = _insert_job(conn, company, job, started_at, alert)
                add_event(job_id, "opened", None, _tracked(asdict(job)))
                continue
            if row["closed_at"]:
                add_event(row["id"], "reopened", {"closed_at": row["closed_at"]}, {"closed_at": None})
            if row["description_md5"] == _md5(job.description_raw):
                row["description_raw"] = job.description_raw
            else:
                row |= conn.execute(
                    "SELECT description_raw FROM jobs WHERE id = %s", (row["id"],)
                ).fetchone()
            old, new = _tracked(row), _tracked(asdict(job))
            changed = [field for field in TRACKED if old[field] != new[field]]
            if changed:
                add_event(
                    row["id"],
                    "updated",
                    {field: old[field] for field in changed},
                    {field: new[field] for field in changed},
                )
                before = Job(external_id=job.external_id, **old)
                if row["alert_status"] == "none" and should_alert(job) and not should_alert(before):
                    conn.execute(
                        "UPDATE jobs SET alert_status = 'pending' WHERE id = %s", (row["id"],)
                    )
            _update_job(conn, row["id"], job, started_at)

        for row in stored.values():
            if row["closed_at"]:
                continue
            conn.execute("UPDATE jobs SET closed_at = %s WHERE id = %s", (started_at, row["id"]))
            add_event(row["id"], "closed", {"closed_at": None}, {"closed_at": started_at})
    return CrawlResult("ok", counts)


def save_failure(conn: Connection, company: Company, started_at: datetime, error: str) -> None:
    _add_run(conn, company, started_at, "failed", error=error)


def find_failing(conn: Connection, every: int) -> list[DictRow]:
    """Return the companies whose failures in a row just reached a multiple of `every`."""
    return conn.execute(
        """SELECT company, source, count(*) AS runs, max(last_ok) AS last_ok,
                  (array_agg(error ORDER BY id DESC))[1] AS error
           FROM (SELECT *, max(id) FILTER (WHERE status = 'ok') OVER board AS last_ok_id,
                        max(started_at) FILTER (WHERE status = 'ok') OVER board AS last_ok
                 FROM crawl_runs WINDOW board AS (PARTITION BY company, source)) AS runs
           WHERE id > coalesce(last_ok_id, 0)
           GROUP BY company, source HAVING count(*) %% %s = 0 ORDER BY company""",
        (every,),
    ).fetchall()


def _add_run(
    conn: Connection,
    company: Company,
    started_at: datetime,
    status: str,
    job_count: int | None = None,
    error: str | None = None,
) -> int:
    return conn.execute(
        """INSERT INTO crawl_runs
               (company, source, started_at, finished_at, status, job_count, error)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (company.name, company.source, started_at, datetime.now(UTC), status, job_count, error),
    ).fetchone()["id"]


def _insert_job(
    conn: Connection, company: Company, job: Job, now: datetime, alert: bool
) -> int:
    location = locate(job.location_raw, job.is_remote)
    return conn.execute(
        """INSERT INTO jobs
               (company, source, external_id, title, url, department, employment_type,
                description_raw, location_raw, is_remote, posted_at, cities, india_status,
                first_seen, last_seen, alert_status)
           VALUES
               (%(company)s, %(source)s, %(external_id)s, %(title)s, %(url)s, %(department)s,
                %(employment_type)s, %(description_raw)s, %(location_raw)s, %(is_remote)s,
                %(posted_at)s, %(cities)s, %(india_status)s, %(now)s, %(now)s, %(alert_status)s)
           RETURNING id""",
        asdict(job)
        | asdict(location)
        | {
            "company": company.name,
            "source": company.source,
            "now": now,
            "alert_status": "pending" if alert else "none",
        },
    ).fetchone()["id"]


def _update_job(conn: Connection, job_id: int, job: Job, now: datetime) -> None:
    location = locate(job.location_raw, job.is_remote)
    conn.execute(
        """UPDATE jobs SET
               title = %(title)s, url = %(url)s, department = %(department)s,
               employment_type = %(employment_type)s, description_raw = %(description_raw)s,
               location_raw = %(location_raw)s, is_remote = %(is_remote)s,
               posted_at = %(posted_at)s, cities = %(cities)s, india_status = %(india_status)s,
               last_seen = %(now)s, closed_at = NULL
           WHERE id = %(id)s""",
        asdict(job) | asdict(location) | {"id": job_id, "now": now},
    )


def _tracked(values: dict[str, Any]) -> dict[str, Any]:
    return {field: values[field] for field in TRACKED}


def _md5(text: str | None) -> str | None:
    return None if text is None else md5(text.encode()).hexdigest()


def _to_json(values: dict[str, Any] | None) -> Jsonb | None:
    if values is None:
        return None
    return Jsonb(
        {
            key: value.astimezone(UTC).isoformat() if isinstance(value, datetime) else value
            for key, value in values.items()
        }
    )

import argparse
import os
import smtplib
import sys
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial

from radar.alerts import (
    format_place,
    format_time,
    format_years,
    matches,
    send_failing,
    send_pending,
    should_alert,
)
from radar.config import Company, load_companies, load_filters
from radar.http import Http
from radar.locations import find_cities
from radar.setup import run_setup
from radar.sources import REQUEST_INTERVALS, Job, fetch_jobs
from radar.store import (
    Connection,
    connect,
    find_failing,
    load_described_jobs,
    save_crawl,
    save_failure,
)

CRAWL_LOCK = 7_201_500
# Crawls run every 3 hours, so this is about a day of failures, and one reminder a day after that.
WARN_AFTER_FAILURES = 8

type Fetched = tuple[datetime, list[Job]]


def main() -> None:
    parser = argparse.ArgumentParser(prog="radar")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="set everything up, or change your preferences")
    commands.add_parser("crawl", help="check every company once, then send alerts")
    list_parser = commands.add_parser("list", help="show open roles that match filters.yaml")
    list_parser.add_argument("--city")
    list_parser.add_argument(
        "--min-stipend", type=int, help="rupees a month, instead of the one in filters.yaml"
    )
    history_parser = commands.add_parser("history", help="show every change at one company")
    history_parser.add_argument("company")
    args = parser.parse_args()

    if args.command == "setup":
        try:
            if not run_setup():
                return
        except (KeyboardInterrupt, EOFError):
            sys.exit("\nStopped. Run `uv run radar setup` to carry on.")
        args.command = "crawl"
    if not os.getenv("DATABASE_URL"):
        sys.exit("No database yet. Run `uv run radar setup` first.")

    with connect(os.environ["DATABASE_URL"]) as conn:
        if args.command == "crawl":
            crawl(conn)
        elif args.command == "list":
            list_jobs(conn, args.city, args.min_stipend)
        else:
            show_history(conn, args.company)


def crawl(conn: Connection) -> None:
    locked = conn.execute("SELECT pg_try_advisory_lock(%s) AS ok", (CRAWL_LOCK,)).fetchone()["ok"]
    if not locked:
        sys.exit("Another crawl is still running.")

    alert_rule = partial(should_alert, load_filters())
    companies = load_companies()
    # One worker per source keeps its requests in single file while sources run side by side.
    # Workday often answers 429, so its boards take turns too.
    workers = {c.source: ThreadPoolExecutor(max_workers=1) for c in companies}
    clients = {source: Http(REQUEST_INTERVALS[source]) for source in workers}
    fetches = {}
    for c in companies:
        saved = load_described_jobs(conn, c) if c.source == "workday" else {}
        fetches[workers[c.source].submit(_timed_fetch, clients[c.source], c, saved)] = c
    failures = 0
    waiting = set(fetches)
    while waiting:
        finished, waiting = wait(waiting, timeout=60, return_when=FIRST_COMPLETED)
        # Neon drops connections after 5 quiet minutes, and a big board can take that long.
        conn.execute("SELECT 1")
        for fetch in finished:
            failures += not _save(conn, fetches[fetch], fetch, alert_rule)
    print(f"\n{len(fetches) - failures} of {len(fetches)} companies crawled")
    _send_alerts(conn, {(company.name, company.source) for company in companies})


def _timed_fetch(http: Http, company: Company, saved: dict[str, Job]) -> Fetched:
    return datetime.now(UTC), fetch_jobs(http, company.source, company.slug, saved)


def _save(
    conn: Connection,
    company: Company,
    fetch: Future[Fetched],
    alert_rule: Callable[[Job], bool],
) -> bool:
    now = datetime.now(UTC)
    # One broken company must not stop the others, whatever broke.
    try:
        started_at, jobs = fetch.result()
        result = save_crawl(conn, company, started_at, jobs, alert_rule)
    except Exception as error:
        reason = f"{type(error).__name__}: {error}"
        save_failure(conn, company, now, reason)
        print(f"{company.name:28} FAILED  {reason}")
        return False
    changes = ", ".join(f"{count} {kind}" for kind, count in result.counts.items() if count)
    note = "SUSPICIOUS: no jobs returned" if result.status == "suspicious" else changes
    print(f"{company.name:28} {len(jobs):4} jobs  {note or 'no changes'}")
    return True


def _send_alerts(conn: Connection, current: set[tuple[str, str]]) -> None:
    address, password = os.getenv("GMAIL_ADDRESS"), os.getenv("GMAIL_APP_PASSWORD")
    if not address or not password:
        print("Alerts are off: set GMAIL_ADDRESS and GMAIL_APP_PASSWORD in .env")
        return
    try:
        print(f"{send_pending(conn, address, password)} alerts sent")
        failing = [
            row
            for row in find_failing(conn, WARN_AFTER_FAILURES)
            if (row["company"], row["source"]) in current
        ]
        if failing:
            send_failing(failing, address, password)
            print(f"Warned about {len(failing)} companies that keep failing")
    except (smtplib.SMTPException, OSError) as error:
        print(f"Gmail failed ({type(error).__name__}). Unsent alerts go out on the next run.")


def list_jobs(conn: Connection, city: str | None, min_stipend: int | None) -> None:
    wanted = set(find_cities(city)) if city else None
    if wanted == set():
        sys.exit(f"Unknown city: {city}")
    filters = load_filters()
    if min_stipend is not None:
        filters = replace(filters, min_stipend=min_stipend)
    current = {(company.name, company.source) for company in load_companies()}
    rows = conn.execute(
        """SELECT * FROM jobs WHERE closed_at IS NULL AND india_status <> 'no'
           ORDER BY posted_at DESC NULLS LAST"""
    )
    shown = 0
    for row in rows:
        if (row["company"], row["source"]) not in current:
            continue
        if wanted and not wanted & set(row["cities"]):
            continue
        if not matches(
            filters,
            row["title"],
            row["department"],
            row["employment_type"],
            row["description_raw"],
            row["cities"],
            row["is_remote"],
        ):
            continue
        shown += 1
        print(f"{row['company']}: {row['title']}\n  {format_place(row)}")
        print(f"  experience {format_years(row['title'], row['description_raw'])}")
        print(f"  posted {format_time(row['posted_at'])}\n  {row['url']}\n")
    print(f"{shown} open matching roles")


def show_history(conn: Connection, company: str) -> None:
    events = conn.execute(
        """SELECT e.at, e.type, e.old_values, e.new_values, j.title
           FROM job_events e JOIN jobs j ON j.id = e.job_id
           WHERE lower(j.company) = lower(%s) ORDER BY e.id""",
        (company,),
    ).fetchall()
    if not events:
        sys.exit(f"No history for {company}. Use the name from companies.yaml.")
    for event in events:
        print(f"{format_time(event['at'])}  {event['type']:8}  {event['title']}")
        if event["type"] != "updated":
            continue
        for field, new in event["new_values"].items():
            if field == "description_raw":
                print("    description changed")
            else:
                print(f"    {field}: {event['old_values'][field]} -> {new}")

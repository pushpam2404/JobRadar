import html
import re
import smtplib
from datetime import datetime
from email.message import EmailMessage
from typing import Any
from zoneinfo import ZoneInfo

from radar.config import REMOTE, Filters
from radar.locations import locate
from radar.sources import Job
from radar.store import Connection

IST = ZoneInfo("Asia/Kolkata")
_YEARS = r"20\d\d(?:\s*(?:,|/|&|-|–|and|or|to)\s*20\d\d)*"
_BATCH = re.compile(
    rf"\b(?:batch|class|graduating|graduates?|graduation|pass(?:ing|ed)?[ -]?outs?)"
    rf"(?:\s+(?:of|in|year|batch))*\s*[:\-–]?\s*({_YEARS})"
    rf"|\b({_YEARS})\s+(?:batch|graduates?|grads?|pass(?:ed)?[ -]?outs?)\b",
    re.IGNORECASE,
)
_AMOUNT = r"(?:₹|rs\.?|inr)\s*\d[\d,.]*\s*k?"
_STIPEND = re.compile(
    rf"\bstipend\b[^.\n₹]{{0,40}}?(unpaid|{_AMOUNT}(?:\s*(?:-|–|to)\s*(?:₹|rs\.?|inr)?\s*\d[\d,.]*\s*k?)?"
    rf"(?:\s*(?:/|per|a)\s*month)?)",
    re.IGNORECASE,
)
_NOT_MONTHLY = re.compile(
    r"\s*(?:lump|one[ -]time|(?:/|per|an?)\s*(?:hour|day|week|year|annum))", re.IGNORECASE
)
_DURATION = re.compile(r"\bduration:?\s*(\d+\s*(?:weeks?|months?))", re.IGNORECASE)
_COUNT = r"(?<![\d.])(\d{1,2})(?:\.\d)?\s*(?:\+|plus)?\s*(?:(?:-|–|—|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b"
_YEARS_ASKED = re.compile(
    rf"\b(?:experience|exp)\b[^.]{{0,40}}?{_COUNT}|{_COUNT}[^.]{{0,60}}?\b(?:experience|exp)\b",
    re.IGNORECASE,
)


def matches(
    filters: Filters,
    title: str,
    department: str | None,
    employment_type: str | None,
    description: str | None,
    cities: list[str],
    is_remote: bool,
) -> bool:
    if not _is_wanted_place(filters.places, cities, is_remote):
        return False
    # Internshala titles end in the employer, and "Acme Finance" says nothing about the role.
    title = title.partition(" at ")[0]
    words = _normalise(title)
    words_with_team = _normalise(f"{title} {department or ''}")
    if _has_any(words_with_team, filters.exclude):
        return False
    if _has_any(_normalise(f"{title} {employment_type or ''}"), filters.student):
        if filters.looking_for == "jobs" or not _has_any(words_with_team, filters.fields):
            return False
        stipend = monthly_stipend(description)
        return stipend is None or stipend >= filters.min_stipend
    if filters.looking_for == "internships":
        return False
    if _has_any(words, filters.senior) or not _has_any(words, filters.roles):
        return False
    return (years_asked(title, description) or 0) <= filters.max_years


def _is_wanted_place(wanted: set[str], cities: list[str], is_remote: bool) -> bool:
    places = {*cities, REMOTE} if is_remote else set(cities)
    return not wanted or not places or bool(wanted & places)


def monthly_stipend(description: str | None) -> int | None:
    """The most a listing says it pays in rupees a month, 0 if unpaid, None if it doesn't say."""
    text = _plain_text(description or "")
    match = _STIPEND.search(text)
    if not match:
        return None
    if match[1].lower() == "unpaid":
        return 0
    if _NOT_MONTHLY.match(text, match.end()):
        return None
    amounts = [
        float(number.replace(",", "").rstrip(".")) * (1000 if thousands else 1)
        for number, thousands in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(k?)", match[1], re.IGNORECASE)
    ]
    # Anything this small is a typo or in lakhs.
    return int(max(amounts)) if max(amounts) >= 100 else None


def years_asked(title: str, description: str | None) -> int | None:
    """The lowest number of years a listing mentions next to the word experience."""
    text = f"{title} experience. {_plain_text(description or '')}"
    return min((int(match[1] or match[2]) for match in _YEARS_ASKED.finditer(text)), default=None)


def format_years(title: str, description: str | None) -> str:
    years = years_asked(title, description)
    return "not stated" if years is None else f"from {years} years"


def should_alert(filters: Filters, job: Job) -> bool:
    location = locate(job.location_raw, job.is_remote)
    return location.india_status != "no" and matches(
        filters,
        job.title,
        job.department,
        job.employment_type,
        job.description_raw,
        location.cities,
        job.is_remote,
    )


def format_place(row: dict[str, Any]) -> str:
    place = ", ".join(row["cities"]) or row["location_raw"] or "location not stated"
    if row["is_remote"]:
        place += " (remote)"
    if row["india_status"] == "unclear":
        place += " [unclear if open to India]"
    return place


def format_time(value: datetime | None) -> str:
    return f"{value.astimezone(IST):%d %b %Y, %I:%M %p} IST" if value else "not stated"


def send_pending(conn: Connection, address: str, password: str) -> int:
    """Send every unsent alert in one email. If it fails, they all stay pending for the next run."""
    pending = conn.execute(
        "SELECT * FROM jobs WHERE alert_status = 'pending' ORDER BY id"
    ).fetchall()
    if not pending:
        return 0
    _send(_build_email(pending, address), address, password)
    conn.execute(
        "UPDATE jobs SET alert_status = 'sent' WHERE id = ANY(%s)", ([row["id"] for row in pending],)
    )
    return len(pending)


def send_failing(rows: list[dict[str, Any]], address: str, password: str) -> None:
    """Email the companies that have stopped loading."""
    body = "Their saved roles stay open, but new ones are being missed.\n\n" + "\n\n".join(
        f"{row['company']} ({row['source']}): failed {row['runs']} times in a row\n"
        f"Last worked: {format_time(row['last_ok']) if row['last_ok'] else 'never'}\n"
        f"Reason: {row['error']}"
        for row in rows
    )
    names = ", ".join(row["company"] for row in rows)
    _send(_compose(f"Job Radar can't read {names}", body, address), address, password)


def send_test(address: str, password: str) -> None:
    body = "Job Radar can email you. New matches will arrive at this address."
    _send(_compose("Job Radar test email", body, address), address, password)


def _send(message: EmailMessage, address: str, password: str) -> None:
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(address, password)
        smtp.send_message(message)


def _build_email(rows: list[dict[str, Any]], address: str) -> EmailMessage:
    subject = f"{rows[0]['company']}: {rows[0]['title']}"
    if len(rows) > 1:
        companies = dict.fromkeys(row["company"] for row in rows)
        subject = f"{len(rows)} new roles: {', '.join(companies)}"
    return _compose(subject, "\n\n\n".join(_describe(row) for row in rows), address)


def _compose(subject: str, body: str, address: str) -> EmailMessage:
    message = EmailMessage()
    user, domain = address.split("@")
    message["From"] = address
    # The +jobradar tag gives a Gmail filter something exact to match.
    message["To"] = f"{user}+jobradar@{domain}"
    message["Subject"] = " ".join(subject.split())
    message.set_content(body)
    return message


def _describe(row: dict[str, Any]) -> str:
    text = _plain_text(row["description_raw"] or "")
    lines = [
        row["title"],
        row["company"],
        format_place(row),
        f"Experience: {format_years(row['title'], row['description_raw'])}",
        f"Posted: {format_time(row['posted_at'])}",
    ]
    if stipend := _STIPEND.search(text):
        lines.append(f"Stipend: {stipend[1].strip()}")
    if duration := _DURATION.search(text):
        lines.append(f"Duration: {duration[1]}")
    if batch := _BATCH.search(text):
        lines.append(f"Batch: {batch[1] or batch[2]}")
    if row["closed_at"]:
        lines.append("This role has closed since it was found.")
    return "\n".join([*lines, row["url"]])


def _plain_text(description: str) -> str:
    # Greenhouse escapes its HTML once more than the others.
    text = re.sub(r"<[^>]+>", " ", html.unescape(description))
    return re.sub(r"\s+", " ", html.unescape(text))


def _normalise(text: str) -> str:
    return f" {' '.join(re.findall(r'[a-z0-9]+', text.lower()))} "


def _has_any(text: str, terms: list[str]) -> bool:
    return any(_normalise(term) in text for term in terms)

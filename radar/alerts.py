import html
import re
import smtplib
from datetime import datetime
from email.message import EmailMessage
from typing import Any
from zoneinfo import ZoneInfo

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
    rf"\bstipend\b[^.\n₹]{{0,40}}?({_AMOUNT}(?:\s*(?:-|–|to)\s*(?:₹|rs\.?|inr)?\s*\d[\d,.]*\s*k?)?"
    rf"(?:\s*(?:/|per|a)\s*month)?)",
    re.IGNORECASE,
)


def matches(filters: dict[str, list[str]], title: str, department: str | None) -> bool:
    title_words, all_words = _normalise(title), _normalise(f"{title} {department or ''}")
    return (
        _has_any(title_words, filters["levels"])
        and _has_any(title_words, filters["fields"])
        and not _has_any(all_words, filters["exclude"])
    )


def should_alert(filters: dict[str, list[str]], job: Job) -> bool:
    if locate(job.location_raw, job.is_remote).india_status == "no":
        return False
    return matches(filters, job.title, job.department)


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
    """Email every unsent alert. One that fails stays pending for the next run."""
    pending = conn.execute(
        "SELECT * FROM jobs WHERE alert_status = 'pending' ORDER BY id"
    ).fetchall()
    if not pending:
        return 0
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(address, password)
        for row in pending:
            smtp.send_message(_build_email(row, address))
            conn.execute("UPDATE jobs SET alert_status = 'sent' WHERE id = %s", (row["id"],))
    return len(pending)


def _build_email(row: dict[str, Any], address: str) -> EmailMessage:
    text = _plain_text(row["description_raw"] or "")
    lines = [
        row["title"],
        row["company"],
        format_place(row),
        f"Posted: {format_time(row['posted_at'])}",
    ]
    if stipend := _STIPEND.search(text):
        lines.append(f"Stipend: {stipend[1].strip()}")
    if batch := _BATCH.search(text):
        lines.append(f"Batch: {batch[1] or batch[2]}")
    if row["closed_at"]:
        lines.append("This role has closed since it was found.")
    lines += ["", row["url"]]

    message = EmailMessage()
    user, domain = address.split("@")
    message["From"] = address
    # The +jobradar tag gives a Gmail filter something exact to match.
    message["To"] = f"{user}+jobradar@{domain}"
    message["Subject"] = " ".join(f"{row['company']}: {row['title']}".split())
    message.set_content("\n".join(lines))
    return message


def _plain_text(description: str) -> str:
    # Greenhouse escapes its HTML once more than the others.
    text = re.sub(r"<[^>]+>", " ", html.unescape(description))
    return re.sub(r"\s+", " ", html.unescape(text))


def _normalise(text: str) -> str:
    return f" {' '.join(re.findall(r'[a-z0-9]+', text.lower()))} "


def _has_any(text: str, terms: list[str]) -> bool:
    return any(_normalise(term) in text for term in terms)

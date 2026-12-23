import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from radar.http import FetchError, Http
from radar.locations import join_places, locate, says_remote


@dataclass(frozen=True)
class Job:
    external_id: str
    title: str
    url: str
    department: str | None
    employment_type: str | None
    description_raw: str | None
    location_raw: str
    is_remote: bool
    posted_at: datetime | None


def fetch_jobs(http: Http, source: str, slug: str, saved: dict[str, Job]) -> list[Job]:
    """Return every job on a board, or raise. A partial list is never returned.

    Workday takes the details of jobs in `saved` from there instead of asking again.
    """
    if source == "workday":
        jobs = _workday(http, slug, saved)
    else:
        jobs = ADAPTERS[source](http, slug)
    if len({job.external_id for job in jobs}) != len(jobs):
        raise FetchError("The feed repeated a job id")
    if not all(job.title and job.url for job in jobs):
        raise FetchError("The feed has a job without a title or link")
    return jobs


def _greenhouse(http: Http, slug: str) -> list[Job]:
    # This API also serves boards hosted on job-boards.eu.greenhouse.io.
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
    data = http.get_json(url, content="true")
    return [
        Job(
            external_id=str(row["id"]),
            title=row["title"].strip(),
            url=row["absolute_url"],
            department=", ".join(d["name"] for d in row["departments"]) or None,
            employment_type=None,
            description_raw=row["content"],
            location_raw=row["location"]["name"],
            is_remote=says_remote(row["location"]["name"]),
            posted_at=_parse_time(row["first_published"]),
        )
        for row in data["jobs"]
    ]


def _lever(http: Http, slug: str) -> list[Job]:
    jobs = []
    for row in http.get_json(f"https://api.lever.co/v0/postings/{slug}", mode="json"):
        categories = row["categories"]
        places = categories.get("allLocations") or [categories.get("location") or ""]
        location = join_places([_with_country(p, row["country"]) for p in places])
        sections = "".join(f"<h3>{s['text']}</h3>{s['content']}" for s in row["lists"])
        jobs.append(
            Job(
                external_id=row["id"],
                title=row["text"].strip(),
                url=row["hostedUrl"],
                department=categories.get("department") or categories.get("team"),
                employment_type=categories.get("commitment"),
                description_raw=row["description"] + sections + row["additional"],
                location_raw=location,
                is_remote=row["workplaceType"] == "remote" or says_remote(location),
                posted_at=datetime.fromtimestamp(row["createdAt"] / 1000, UTC),
            )
        )
    return jobs


def _ashby(http: Http, slug: str) -> list[Job]:
    data = http.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    jobs = []
    for row in data["jobs"]:
        if not row["isListed"]:
            continue
        location = join_places([_ashby_place(p) for p in [row, *row["secondaryLocations"]]])
        jobs.append(
            Job(
                external_id=row["id"],
                title=row["title"].strip(),
                url=row["jobUrl"],
                department=row["department"],
                employment_type=row["employmentType"],
                description_raw=row["descriptionHtml"],
                location_raw=location,
                is_remote=bool(row["isRemote"]) or says_remote(location),
                posted_at=_parse_time(row["publishedAt"]),
            )
        )
    return jobs


def _ashby_place(row: dict[str, Any]) -> str:
    address = (row.get("address") or {}).get("postalAddress") or {}
    return _with_country(row["location"], address.get("addressCountry"))


def _keka(http: Http, slug: str) -> list[Job]:
    board = f"https://{slug}.keka.com/careers"
    jobs = []
    for row in http.get_json(f"{board}/api/jobs/default/active"):
        places = [
            ", ".join(filter(None, map(place.get, ("name", "city", "countryName"))))
            for place in row["jobLocations"]
        ]
        location = join_places(places)
        jobs.append(
            Job(
                external_id=str(row["id"]),
                title=row["title"].strip(),
                url=f"{board}/jobdetails/{row['id']}",
                department=row.get("departmentName"),
                employment_type=None,
                description_raw=row["description"],
                location_raw=location,
                is_remote=says_remote(location),
                posted_at=_parse_time(row["publishedOn"]),
            )
        )
    return jobs


def _smartrecruiters(http: Http, slug: str) -> list[Job]:
    url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    rows: list[dict[str, Any]] = []
    while True:
        page = http.get_json(url, limit=100, offset=len(rows))
        rows += page["content"]
        if len(rows) >= page["totalFound"]:
            break
        if not page["content"]:
            raise FetchError(f"Got {len(rows)} of {page['totalFound']} postings")

    jobs = []
    for row in rows:
        location = row["location"]["fullLocation"]
        is_remote = row["location"]["remote"]
        # The list has no descriptions. Each one costs a request, so skip jobs abroad.
        description = None
        if locate(location, is_remote).india_status != "no":
            sections = http.get_json(f"{url}/{row['id']}")["jobAd"]["sections"]
            description = "".join(
                f"<h3>{s['title']}</h3>{s['text']}" for s in sections.values() if s.get("text")
            )
        jobs.append(
            Job(
                external_id=row["id"],
                title=row["name"].strip(),
                url=f"https://jobs.smartrecruiters.com/{slug}/{row['id']}",
                department=(row.get("department") or {}).get("label"),
                employment_type=(row.get("typeOfEmployment") or {}).get("label"),
                description_raw=description,
                location_raw=location,
                is_remote=is_remote,
                posted_at=_parse_time(row["releasedDate"]),
            )
        )
    return jobs


def _workday(http: Http, slug: str, saved: dict[str, Job]) -> list[Job]:
    """The slug is host/site, as in postman.wd108/careers."""
    host, site = slug.split("/")
    board = f"https://{host}.myworkdayjobs.com"
    api = f"{board}/wday/cxs/{host.split('.')[0]}/{site}"
    page = _workday_page(http, api, 0)
    # Later pages can report a total of 0, so only the first one counts.
    total, rows = page["total"], page["jobPostings"]
    while len(rows) < total and page["jobPostings"]:
        page = _workday_page(http, api, len(rows))
        rows += page["jobPostings"]
    if len(rows) != total:
        raise FetchError(f"Got {len(rows)} of {total} postings")

    jobs = []
    for row in rows:
        path = row["externalPath"]
        external_id, title = path.rpartition("_")[2], row["title"].strip()
        url = f"{board}/{site}{path}"
        location = row.get("locationsText") or ""
        description = posted_at = None
        known = saved.get(external_id)
        # Each detail costs a request, so skip saved jobs and jobs that are clearly abroad.
        many_places = re.fullmatch(r"\d+ Locations", location)
        if known and (known.title, known.url) == (title, url) and _same_places(known, location):
            location, description = known.location_raw, known.description_raw
            posted_at = known.posted_at
        elif many_places or locate(location, says_remote(location)).india_status != "no":
            detail = http.get_json(f"{api}{path}")["jobPostingInfo"]
            country = detail.get("country", {}).get("descriptor")
            main_place = _with_country(detail.get("location", ""), country)
            location = join_places([main_place, *sorted(detail.get("additionalLocations", []))])
            description = detail["jobDescription"]
            posted_at = datetime.fromisoformat(detail["startDate"]).replace(tzinfo=UTC)
        jobs.append(
            Job(
                external_id=external_id,
                title=title,
                url=url,
                department=None,
                employment_type=row.get("timeType"),
                description_raw=description,
                location_raw=location,
                is_remote=says_remote(location),
                posted_at=posted_at,
            )
        )
    return jobs


def _same_places(saved: Job, listed: str) -> bool:
    """The list names a lone place but only counts several, so a swap at the same count is missed."""
    places = saved.location_raw.split("; ")
    if len(places) == 1:
        return bool(listed) and places[0] in (listed, f"{listed} (India)")
    return listed == f"{len(places)} Locations"


def _workday_page(http: Http, api: str, offset: int) -> dict[str, Any]:
    body = {"limit": 20, "offset": offset, "searchText": "", "appliedFacets": {}}
    return http.post_json(f"{api}/jobs", body)


def _with_country(place: str, country: str | None) -> str:
    return f"{place} ({country})" if country and country not in place else place


def _parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


ADAPTERS: dict[str, Callable[[Http, str], list[Job]]] = {
    "greenhouse": _greenhouse,
    "lever": _lever,
    "ashby": _ashby,
    "keka": _keka,
    "smartrecruiters": _smartrecruiters,
}
# Seconds between requests. Workday answers 429 when asked faster.
REQUEST_INTERVALS = dict.fromkeys(ADAPTERS, 0.2) | {"workday": 2.0}

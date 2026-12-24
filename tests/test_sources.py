"""Each sample keeps the shape the real site returned in December 2026, with made-up content."""

import copy
from datetime import UTC, datetime
from typing import Any

import pytest

from radar.http import FetchError
from radar.sources import Job, fetch_jobs

POSTED = datetime(2026, 12, 1, 10, tzinfo=UTC)
POSTED_TEXT = "2026-12-01T10:00:00.000+00:00"


class FakeHttp:
    """Answers from a dict. A list of answers is used up in order."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = copy.deepcopy(answers)
        self.asked: list[str] = []

    def get_json(self, url: str, **params: str | int) -> Any:
        self.asked.append(url)
        answer = self.answers[url]
        return answer.pop(0) if type(answer) is list and url.endswith("/jobs") else answer

    def get_text(self, url: str) -> str:
        return self.get_json(url)

    def post_json(self, url: str, body: dict[str, Any]) -> Any:
        return self.get_json(url)


def job(external_id: str, url: str, **values: Any) -> Job:
    return Job(
        **{
            "external_id": external_id,
            "title": "Data Intern",
            "url": url,
            "department": "Data",
            "employment_type": None,
            "description_raw": "<p>SQL</p>",
            "location_raw": "Bengaluru, India",
            "is_remote": False,
            "posted_at": POSTED,
        }
        | values
    )


GREENHOUSE = {
    "https://boards-api.greenhouse.io/v1/boards/acme/jobs": [
        {
            "jobs": [
                {
                    "id": 11,
                    "title": "Data Intern ",
                    "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/11",
                    "departments": [{"id": 1, "name": "Data"}],
                    "content": "&lt;p&gt;SQL&lt;/p&gt;",
                    "location": {"name": "Bengaluru, India"},
                    "first_published": "2026-12-01T05:00:00-05:00",
                }
            ]
        }
    ]
}
LEVER = {
    "https://api.lever.co/v0/postings/acme": [
        {
            "id": "a-1",
            "text": "Data Intern",
            "hostedUrl": "https://jobs.lever.co/acme/a-1",
            "categories": {
                "commitment": "Internship",
                "department": "Data",
                "location": "Noida",
                "allLocations": ["Noida", "Mumbai"],
            },
            "country": "IN",
            "workplaceType": "remote",
            "description": "<p>SQL</p>",
            "lists": [{"text": "You need", "content": "<li>Python</li>"}],
            "additional": "<p>Bye</p>",
            "createdAt": 1796119200000,
        }
    ]
}
ASHBY_JOB = {
    "id": "b-1",
    "title": "Data Intern",
    "jobUrl": "https://jobs.ashbyhq.com/acme/b-1",
    "department": "Data",
    "employmentType": "Intern",
    "descriptionHtml": "<p>SQL</p>",
    "location": "Bengaluru",
    "secondaryLocations": [],
    "address": {"postalAddress": {"addressCountry": "India"}},
    "isListed": True,
    "isRemote": None,
    "publishedAt": POSTED_TEXT,
}
ASHBY = {
    "https://api.ashbyhq.com/posting-api/job-board/acme": {
        "jobs": [ASHBY_JOB, ASHBY_JOB | {"id": "b-2", "isListed": False}]
    }
}
KEKA = {
    "https://acme.keka.com/careers/api/jobs/default/active": [
        {
            "id": 21,
            "title": "Data Intern",
            "departmentName": "Data",
            "description": "<p>SQL</p>",
            "jobLocations": [{"name": "HQ", "city": "Pune", "countryName": "India"}],
            "publishedOn": POSTED_TEXT,
        }
    ]
}
SMART_API = "https://api.smartrecruiters.com/v1/companies/acme/postings"
SMART_ROW = {
    "id": "31",
    "name": "Data Intern",
    "department": {"label": "Data"},
    "typeOfEmployment": {"label": "Intern"},
    "location": {"fullLocation": "Bengaluru, India", "remote": False},
    "releasedDate": POSTED_TEXT,
}
SMART_ABROAD = SMART_ROW | {
    "id": "32",
    "department": {},
    "location": {"fullLocation": "Boston, MA, United States", "remote": False},
}
SMARTRECRUITERS = {
    SMART_API: {"totalFound": 2, "content": [SMART_ROW, SMART_ABROAD]},
    f"{SMART_API}/31": {
        "jobAd": {
            "sections": {
                "jobDescription": {"title": "Job", "text": "<p>SQL</p>"},
                "additionalInformation": {"title": "More"},
            }
        }
    },
}
WORKDAY_BOARD = "https://acme.wd1.myworkdayjobs.com"
WORKDAY_API = f"{WORKDAY_BOARD}/wday/cxs/acme/careers"
WORKDAY_ROW = {
    "title": "Data Intern",
    "externalPath": "/job/Bengaluru/Data-Intern_JR1",
    "timeType": "Full time",
    "locationsText": "2 Locations",
}
WORKDAY_LIST = {"total": 1, "jobPostings": [WORKDAY_ROW]}
WORKDAY = {
    f"{WORKDAY_API}/jobs": [WORKDAY_LIST],
    f"{WORKDAY_API}/job/Bengaluru/Data-Intern_JR1": {
        "jobPostingInfo": {
            "jobDescription": "<p>SQL</p>",
            "location": "Bengaluru",
            "additionalLocations": ["Pune"],
            "country": {"descriptor": "India"},
            "startDate": "2026-12-01",
        }
    },
}
WORKDAY_JOB = job(
    "JR1",
    f"{WORKDAY_BOARD}/careers/job/Bengaluru/Data-Intern_JR1",
    department=None,
    employment_type="Full time",
    location_raw="Bengaluru (India); Pune",
    posted_at=datetime(2026, 12, 1, tzinfo=UTC),
)


def internshala_page(total: int, *ids: int) -> str:
    cards = "".join(
        f"""<div class="individual_internship" id="individual_internship_{number}"
            data-href='/internship/detail/data-{number}'>
          <a class="job-title-href" id="job_title" href="/x" target="_blank">Data &amp; AI</a>
          <p class="company-name">
            Acme Labs   </p>
          <div class="row-1-item locations"><i class="ic-16-home"></i>
            <span><a>Work from home</a></span></div>
          <span class='stipend'>₹ 10,000 /month</span>
          <i class="ic-16-calendar"></i> <span>3 Months</span>
          <div class='job_skill'>Python</div><div class='job_skill'>SQL</div></div>"""
        for number in ids
    )
    return f'<h1 class="heading page-heading">{total} Total Internships</h1>{cards}'


INTERNSHALA_URL = "https://internshala.com/internships/data-science-internship/"


def internshala_job(number: int) -> Job:
    return job(
        str(number),
        f"https://internshala.com/internship/detail/data-{number}",
        title="Data & AI at Acme Labs",
        department="Computer Science",
        employment_type="Internship",
        description_raw="Stipend: ₹ 10,000 /month. Duration: 3 Months. Skills: Python, SQL.",
        location_raw="Work from home (India)",
        is_remote=True,
        posted_at=None,
    )


@pytest.mark.parametrize(
    ("source", "slug", "answers", "expected"),
    [
        (
            "greenhouse",
            "acme",
            GREENHOUSE,
            [
                job(
                    "11",
                    "https://job-boards.greenhouse.io/acme/jobs/11",
                    description_raw="&lt;p&gt;SQL&lt;/p&gt;",
                )
            ],
        ),
        (
            "lever",
            "acme",
            LEVER,
            [
                job(
                    "a-1",
                    "https://jobs.lever.co/acme/a-1",
                    employment_type="Internship",
                    description_raw="<p>SQL</p><h3>You need</h3><li>Python</li><p>Bye</p>",
                    location_raw="Noida (IN); Mumbai (IN)",
                    is_remote=True,
                )
            ],
        ),
        (
            "ashby",
            "acme",
            ASHBY,
            [
                job(
                    "b-1",
                    "https://jobs.ashbyhq.com/acme/b-1",
                    employment_type="Intern",
                    location_raw="Bengaluru (India)",
                )
            ],
        ),
        (
            "keka",
            "acme",
            KEKA,
            [
                job(
                    "21",
                    "https://acme.keka.com/careers/jobdetails/21",
                    location_raw="HQ, Pune, India",
                )
            ],
        ),
        (
            "smartrecruiters",
            "acme",
            SMARTRECRUITERS,
            [
                job(
                    "31",
                    "https://jobs.smartrecruiters.com/acme/31",
                    employment_type="Intern",
                    description_raw="<h3>Job</h3><p>SQL</p>",
                ),
                job(
                    "32",
                    "https://jobs.smartrecruiters.com/acme/32",
                    department=None,
                    employment_type="Intern",
                    description_raw=None,
                    location_raw="Boston, MA, United States",
                ),
            ],
        ),
        ("workday", "acme.wd1/careers", WORKDAY, [WORKDAY_JOB]),
        (
            "internshala",
            "data-science",
            {
                INTERNSHALA_URL: internshala_page(3, 41, 42),
                f"{INTERNSHALA_URL}page-2/": internshala_page(3, 41, 43),
            },
            [internshala_job(41), internshala_job(42), internshala_job(43)],
        ),
    ],
)
def test_reads_every_field(
    source: str, slug: str, answers: dict[str, Any], expected: list[Job]
) -> None:
    assert fetch_jobs(FakeHttp(answers), source, slug, {}) == expected


def test_workday_reuses_saved_details() -> None:
    http = FakeHttp(WORKDAY)
    assert fetch_jobs(http, "workday", "acme.wd1/careers", {"JR1": WORKDAY_JOB}) == [WORKDAY_JOB]
    assert http.asked == [f"{WORKDAY_API}/jobs"]


UNLINKED = {"total": 1, "jobPostings": [{"title": "Data Intern"}]}


def test_workday_reads_a_broken_list_again() -> None:
    http = FakeHttp(WORKDAY | {f"{WORKDAY_API}/jobs": [UNLINKED, WORKDAY_LIST]})
    assert fetch_jobs(http, "workday", "acme.wd1/careers", {}) == [WORKDAY_JOB]


@pytest.mark.parametrize(
    ("source", "slug", "answers"),
    [
        ("workday", "acme.wd1/careers", {f"{WORKDAY_API}/jobs": [UNLINKED, UNLINKED]}),
        (
            "internshala",
            "data-science",
            {
                INTERNSHALA_URL: internshala_page(3, 41, 42),
                f"{INTERNSHALA_URL}page-2/": internshala_page(3),
            },
        ),
        ("internshala", "data-science", {INTERNSHALA_URL: "<h1>We have a new look</h1>"}),
    ],
)
def test_incomplete_or_changed_page_is_refused(
    source: str, slug: str, answers: dict[str, Any]
) -> None:
    with pytest.raises(FetchError):
        fetch_jobs(FakeHttp(answers), source, slug, {})

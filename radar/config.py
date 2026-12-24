from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv

from radar.locations import find_cities

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

REMOTE = "Remote"
LOOKING_FOR = ("internships", "jobs", "both")


@dataclass(frozen=True)
class Company:
    name: str
    source: str
    slug: str
    region: str


def load_all_companies() -> list[Company]:
    return [Company(**row) for row in read_yaml("companies.yaml")]


def load_companies() -> list[Company]:
    """Return the companies to crawl: all of them except the ones filters.yaml skips."""
    skipped = {name.lower() for name in read_yaml("filters.yaml")["skip_companies"]}
    return [company for company in load_all_companies() if company.name.lower() not in skipped]


@dataclass(frozen=True)
class Filters:
    looking_for: Literal["internships", "jobs", "both"]
    places: set[str]
    min_stipend: int
    max_years: int
    exclude: list[str]
    student: list[str]
    senior: list[str]
    fields: list[str]
    roles: list[str]


def load_filters() -> Filters:
    chosen, words = read_yaml("filters.yaml"), read_yaml("words.yaml")
    if chosen["looking_for"] not in LOOKING_FOR:
        raise ValueError(f"filters.yaml: looking_for must be one of {', '.join(LOOKING_FOR)}")
    if unknown := set(chosen["areas"]) - set(words["areas"]):
        raise ValueError(f"filters.yaml: words.yaml has no area called {', '.join(unknown)}")
    areas = [words["areas"][name] for name in chosen["areas"]]
    return Filters(
        looking_for=chosen["looking_for"],
        places=parse_places(chosen["places"]),
        min_stipend=chosen["min_stipend"],
        max_years=chosen["max_years"],
        exclude=chosen["exclude"],
        student=words["student"],
        senior=words["senior"],
        fields=[word for area in areas for word in area["fields"]],
        roles=[word for area in areas for word in area["roles"]],
    )


def parse_places(names: list[str]) -> set[str]:
    """Turn typed names such as "bangalore" or "remote" into the ones jobs are stored under."""
    places: set[str] = set()
    for name in names:
        found = [REMOTE] if name.lower() == REMOTE.lower() else find_cities(f"{name}, India")
        if not found:
            raise ValueError(f"Unknown city: {name}")
        places.update(found)
    return places


def read_yaml(name: str) -> Any:
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))

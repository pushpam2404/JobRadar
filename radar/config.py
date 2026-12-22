from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Company:
    name: str
    source: str
    slug: str
    region: str


def load_companies() -> list[Company]:
    return [Company(**row) for row in _read_yaml("companies.yaml")]


def load_filters() -> dict[str, list[str]]:
    return _read_yaml("filters.yaml")


def _read_yaml(name: str):
    return yaml.safe_load((ROOT / name).read_text())

from dataclasses import replace

import pytest

from radar import config, preferences
from radar.alerts import matches, monthly_stipend
from radar.config import ROOT, load_companies, load_filters

FILTERS = replace(load_filters(), places=set(), min_stipend=0, looking_for="internships")


def shows(filters: config.Filters, title: str = "Backend Intern", **values: object) -> bool:
    job = {
        "department": None,
        "employment_type": None,
        "description": None,
        "cities": ["Pune"],
        "is_remote": False,
    }
    return matches(filters, title, **(job | values))


@pytest.mark.parametrize(
    ("places", "cities", "is_remote", "expected"),
    [
        (set(), ["Pune"], False, True),
        ({"Pune"}, ["Mumbai", "Pune"], False, True),
        ({"Mumbai"}, ["Pune"], False, False),
        ({"Mumbai"}, [], False, True),
        ({"Mumbai"}, [], True, False),
        ({"Remote"}, [], True, True),
        ({"Remote"}, ["Pune"], False, False),
    ],
)
def test_places(places: set[str], cities: list[str], is_remote: bool, expected: bool) -> None:
    filters = replace(FILTERS, places=places)
    assert shows(filters, cities=cities, is_remote=is_remote) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Stipend: ₹ 5,000 - 10,000 /month. Duration: 3 Months.", 10000),
        ("Stipend: Unpaid. Duration: 3 Months.", 0),
        ("Stipend: ₹50k per month", 50000),
        ("Stipend: ₹ 2,000 /week.", None),
        ("Stipend: ₹ 5,000 - 8,000 lump sum.", None),
        ("A competitive stipend.", None),
        (None, None),
    ],
)
def test_monthly_stipend(text: str | None, expected: int | None) -> None:
    assert monthly_stipend(text) == expected


def test_minimum_stipend_hides_only_lower_ones() -> None:
    filters = replace(FILTERS, min_stipend=10000)
    assert shows(filters, description="Stipend: ₹ 5,000 - 10,000 /month.")
    assert not shows(filters, description="Stipend: ₹ 9,000 /month.")
    assert shows(filters, description="Good pay.")


def test_looking_for() -> None:
    for looking_for, expected in [
        ("internships", [True, False]),
        ("jobs", [False, True]),
        ("both", [True, True]),
    ]:
        filters = replace(FILTERS, looking_for=looking_for)
        assert [shows(filters), shows(filters, "Backend Engineer")] == expected


def test_employer_name_is_ignored() -> None:
    assert shows(FILTERS, "Backend Internship at Acme Finance")
    assert not shows(FILTERS, "Finance Internship at Acme Software")


def test_answers_are_saved_and_offered_again(tmp_path, monkeypatch) -> None:
    for name in ("filters.yaml", "words.yaml", "companies.yaml"):
        (tmp_path / name).write_text((ROOT / name).read_text())
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(preferences, "ROOT", tmp_path)

    def answer(*typed: str) -> str:
        answers = iter(typed)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
        preferences.ask_preferences()
        assert next(answers, None) is None
        return (tmp_path / "filters.yaml").read_text()

    saved = answer(
        "4", "3", "0", "3, 4", "Atlantis", "bangalore, remote", "10,000", "1", "Unity, -SEO", "2"
    )
    filters = load_filters()
    assert (filters.looking_for, filters.places) == ("both", {"Bengaluru", "Remote"})
    assert (filters.min_stipend, filters.max_years) == (10000, 1)
    assert "data" in filters.fields and "backend" not in filters.fields
    assert "unity" in filters.exclude and "seo" not in filters.exclude
    assert len(load_companies()) == len(config.load_all_companies()) - 1

    assert answer("", "", "", "", "", "", "") == saved

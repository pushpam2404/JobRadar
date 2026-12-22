import pytest

from radar.locations import find_cities, locate


@pytest.mark.parametrize(
    ("raw", "is_remote", "cities", "status"),
    [
        ("Bangalore, Karnataka, India", False, ["Bengaluru"], "yes"),
        ("Gurgaon", False, ["Gurugram"], "yes"),
        ("Vizag", False, ["Visakhapatnam"], "yes"),
        ("Delhi NCR", False, ["Delhi", "Gurugram", "Noida"], "yes"),
        ("Hyderabad/Bangalore (IN)", False, ["Bengaluru", "Hyderabad"], "yes"),
        ("multiple (IN)", False, [], "yes"),
        ("New York; Bengaluru", False, ["Bengaluru"], "yes"),
        ("India or the US", True, [], "yes"),
        ("Remote - India", True, [], "yes"),
        ("Remote - Worldwide", True, [], "yes"),
        ("Remote - US", True, [], "no"),
        ("Remote (US)", True, [], "no"),
        ("PHL - Remote", True, [], "no"),
        ("East Coast (US)", True, [], "no"),
        ("Remote, Germany, EMEA", True, [], "no"),
        ("Sydney, Australia, APAC", False, [], "no"),
        ("Hyderabad, Pakistan", False, [], "no"),
        ("Indianapolis", False, [], "no"),
        ("Remote", True, [], "unclear"),
        ("Remote - APAC", True, [], "unclear"),
        ("", False, [], "unclear"),
    ],
)
def test_locate(raw: str, is_remote: bool, cities: list[str], status: str) -> None:
    location = locate(raw, is_remote)
    assert (location.cities, location.india_status) == (cities, status)


def test_find_cities_accepts_old_names() -> None:
    assert find_cities("bangalore") == find_cities("Bengaluru") == ["Bengaluru"]

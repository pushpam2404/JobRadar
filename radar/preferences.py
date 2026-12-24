import re

import yaml

from radar.config import LOOKING_FOR, REMOTE, ROOT, load_all_companies, parse_places, read_yaml

TEMPLATE = """\
# What Job Radar shows and emails. `uv run radar setup` asks for all of this and rewrites the file.

# internships, jobs or both
looking_for: {looking_for}

# Kinds of work, from words.yaml
areas: {areas}

# Cities and Remote, as in [Bengaluru, Remote]. [] means anywhere in India.
# A role that doesn't name its city still shows.
places: {places}

# Rupees a month. Hides internships that state less. Ones that state nothing still show.
min_stipend: {min_stipend}

# Hides jobs that ask for more years of experience. Internships ignore it.
max_years: {max_years}

# Hides roles with one of these words in the title or team
exclude: {exclude}

# Names from companies.yaml that shouldn't be crawled
skip_companies: {skip_companies}
"""


def ask(question: str, default: str = "") -> str:
    return input(f"{question} [{default}]: " if default else f"{question}: ").strip() or default


def ask_yes(question: str, default: bool = True) -> bool:
    answer = input(f"{question} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
    return answer.startswith("y") if answer else default


def ask_number(question: str, default: int) -> int:
    while True:
        answer = ask(question, str(default)).replace(",", "")
        if answer.isdecimal():
            return int(answer)
        print("Type a whole number, such as 10000.")


def ask_numbers(question: str, count: int, default: list[int]) -> list[int]:
    """Ask for choices from a numbered list. Accepts "1, 3", "all" and "none"."""
    shown = "all" if len(default) == count else ", ".join(map(str, default)) or "none"
    while True:
        answer = ask(question, shown).lower()
        if answer in ("all", "none"):
            return list(range(1, count + 1)) if answer == "all" else []
        numbers = re.split(r"[,\s]+", answer.strip(", "))
        if all(n.isdecimal() and 1 <= int(n) <= count for n in numbers):
            return sorted({int(n) for n in numbers})
        print(f"Type numbers from 1 to {count}, such as 1, 3.")


def ask_preferences() -> None:
    """Ask for every setting in filters.yaml, offering the current one, then save them."""
    now = read_yaml("filters.yaml")
    answers = {
        "looking_for": _ask_looking_for(now["looking_for"]),
        "areas": _ask_areas(now["areas"]),
        "places": _ask_places(now["places"]),
        "min_stipend": now["min_stipend"],
        "max_years": now["max_years"],
    }
    if answers["looking_for"] != "jobs":
        print("\nInternships that state a lower stipend are hidden. 0 shows unpaid ones too.")
        answers["min_stipend"] = ask_number("Lowest stipend, in rupees a month", now["min_stipend"])
    if answers["looking_for"] != "internships":
        print("\nJobs that ask for more experience than this are hidden.")
        answers["max_years"] = ask_number("Most years of experience", now["max_years"])
    answers["exclude"] = _ask_exclude(now["exclude"])
    answers["skip_companies"] = _ask_skipped(now["skip_companies"])
    save_preferences(answers)
    print("\nSaved your preferences in filters.yaml.")


def save_preferences(answers: dict[str, str | int | list[str]]) -> None:
    text = TEMPLATE.format(
        **{
            key: yaml.safe_dump(value, default_flow_style=True, width=1000, allow_unicode=True).strip()
            if isinstance(value, list)
            else value
            for key, value in answers.items()
        }
    )
    (ROOT / "filters.yaml").write_text(text, encoding="utf-8")


def _ask_looking_for(current: str) -> str:
    print("\nWhat are you looking for?")
    for number, name in enumerate(LOOKING_FOR, 1):
        print(f"  {number}. {name.capitalize()}")
    while True:
        answer = ask("Number", str(LOOKING_FOR.index(current) + 1))
        if answer in ("1", "2", "3"):
            return LOOKING_FOR[int(answer) - 1]
        print("Type 1, 2 or 3.")


def _ask_areas(current: list[str]) -> list[str]:
    areas = read_yaml("words.yaml")["areas"]
    names = list(areas)
    print("\nWhat kind of work?")
    for number, area in enumerate(areas.values(), 1):
        print(f"  {number}. {area['label']}")
    while True:
        chosen = ask_numbers(
            "Numbers, or all", len(names), [names.index(name) + 1 for name in current]
        )
        if chosen:
            return [names[number - 1] for number in chosen]
        print("Pick at least one, or nothing will ever match.")


def _ask_places(current: list[str]) -> list[str]:
    print("\nWhere? Type cities separated by commas, and Remote if you want remote roles.")
    print("Type anywhere for remote and all of India.")
    while True:
        answer = ask("Places", ", ".join(current) or "anywhere")
        if answer.lower() == "anywhere":
            return []
        try:
            places = parse_places([name.strip() for name in answer.split(",") if name.strip()])
        except ValueError as error:
            print(f"{error}. Check the spelling, or use the nearest big city.")
            continue
        return sorted(places, key=lambda place: (place == REMOTE, place))


def _ask_exclude(current: list[str]) -> list[str]:
    print("\nRoles with these words in the title or team are hidden:")
    print(f"  {', '.join(current) or 'none'}")
    answer = ask("Words to add, or -word to remove one, separated by commas (Enter keeps the list)")
    words = list(current)
    for change in filter(None, (word.strip().lower() for word in answer.split(","))):
        word = change.removeprefix("-").strip()
        if change.startswith("-"):
            words = [kept for kept in words if kept != word]
        elif word not in words:
            words.append(word)
    return words


def _ask_skipped(current: list[str]) -> list[str]:
    names = sorted((company.name for company in load_all_companies()), key=str.lower)
    print(f"\nJob Radar checks these {len(names)} companies:")
    for start in range(0, len(names), 3):
        row = enumerate(names[start : start + 3], start + 1)
        print("  " + "".join(f"{number:3}. {name[:26]:28}" for number, name in row).rstrip())
    skipped = [number for number, name in enumerate(names, 1) if name in current]
    while True:
        chosen = ask_numbers("Numbers to skip, or none", len(names), skipped)
        if len(chosen) < len(names):
            return [names[number - 1] for number in chosen]
        print("That skips every company. Leave at least one.")

import json
import os
import re
import secrets
import shutil
import smtplib
import subprocess
import sys
from getpass import getpass

import psycopg
from dotenv import set_key

from radar.alerts import send_test
from radar.config import ROOT
from radar.preferences import ask, ask_preferences, ask_yes
from radar.store import connect

ENV = ROOT / ".env"


def run_setup() -> bool:
    """Walk a new user through everything. Returns whether to run the first crawl here."""
    print("Job Radar setup. Press Enter to accept the answer in [brackets].")
    print("You can stop with Ctrl+C and run it again: finished steps are kept.")
    print("\n--- 1 of 4: Preferences")
    ask_preferences()
    print("\n--- 2 of 4: Where it runs")
    online = _set_up_database()
    print("\n--- 3 of 4: Email alerts")
    _set_up_email()
    if online:
        print("\n--- 4 of 4: Run it online")
        if _put_online():
            return False
        print("Run `uv run radar setup` again to finish this step. SETUP.md has the details.")
    else:
        print("\n--- 4 of 4: First crawl")
    print("\nThe first crawl saves every open role and sends no alerts. It takes about 20 minutes.")
    print("After that, `uv run radar list` shows your matches.")
    if not online and sys.platform == "darwin":
        print("To crawl every 3 hours on this Mac, run ./schedule.sh once.")
    return ask_yes("Start the first crawl now?")


def _set_up_database() -> bool:
    """Leave a working database in .env. Returns whether it is a hosted one."""
    url = os.getenv("DATABASE_URL", "")
    if url and _try_database(url):
        online = not _is_local(url)
        print(f"Your {'online' if online else 'laptop'} database already works.")
        if ask_yes("Keep using it?"):
            return online
    print("\n  1. Online: free, and works while your laptop is off. Needs GitHub and Neon accounts.")
    print("  2. This laptop: needs Docker, and only crawls while the laptop is on.")
    while (choice := ask("Number", "1")) not in ("1", "2"):
        print("Type 1 or 2.")
    if choice == "1":
        _set_up_neon()
        return True
    _set_up_docker()
    return False


def _set_up_neon() -> None:
    print("\n1. Sign in at https://neon.com and create a project. Singapore is closest to India.")
    print("2. Click Connect, turn Connection pooling off, and copy the address.")
    while True:
        pasted = getpass("Paste the address here (it stays hidden): ")
        match = re.search(r"postgres(?:ql)?://[^\s'\"]+", pasted)
        if not match:
            print("That isn't a database address. It starts with postgresql://")
            continue
        # The crawl's lock doesn't work through Neon's pooler.
        url = match[0].replace("-pooler.", ".", 1)
        if _try_database(url):
            _save_env("DATABASE_URL", url)
            return


def _set_up_docker() -> None:
    compose = _find_compose()
    if not compose:
        sys.exit("Install Docker first (SETUP.md says how), then run `uv run radar setup` again.")
    password = os.getenv("POSTGRES_PASSWORD", "")
    if password in ("", "change-me"):
        password = secrets.token_hex(16)
        _save_env("POSTGRES_PASSWORD", password)
    print("Starting the database...")
    if subprocess.run([*compose, "up", "-d", "--wait"], cwd=ROOT).returncode:
        sys.exit("Docker couldn't start the database. Check that Docker is running, then try again.")
    url = f"postgresql://radar:{password}@localhost:5433/radar"
    if not _try_database(url):
        sys.exit("The database started but didn't accept the password. See SETUP.md, Problems.")
    _save_env("DATABASE_URL", url)


def _find_compose() -> list[str] | None:
    if shutil.which("docker-compose"):
        return ["docker-compose"]
    if shutil.which("docker") and _run("docker", "compose", "version").returncode == 0:
        return ["docker", "compose"]
    return None


def _try_database(url: str) -> bool:
    """Connect, and create the tables if they aren't there yet."""
    try:
        with connect(url) as conn:
            if conn.execute("SELECT to_regclass('jobs') AS found").fetchone()["found"] is None:
                with conn.transaction():
                    conn.execute((ROOT / "schema.sql").read_text())
                print("Created the tables.")
    except psycopg.OperationalError as error:
        print(f"Can't connect: {str(error).splitlines()[0]}")
        return False
    except psycopg.ProgrammingError as error:
        # The message can quote the address, and that holds a password.
        print(f"The database didn't accept that ({type(error).__name__}).")
        return False
    print("The database works.")
    return True


def _is_local(url: str) -> bool:
    return bool(re.search(r"@(localhost|127\.0\.0\.1)\b", url))


def _set_up_email() -> None:
    if os.getenv("GMAIL_ADDRESS") and os.getenv("GMAIL_APP_PASSWORD"):
        print(f"Alerts go to {os.environ['GMAIL_ADDRESS']}.")
        if ask_yes("Keep that?"):
            return
    elif not ask_yes("Get new matches by email? This needs a Gmail account"):
        print("Skipped. `uv run radar list` still shows your matches.")
        return
    print("\n1. Turn on 2-step verification in your Google account.")
    print("2. Create an app password at https://myaccount.google.com/apppasswords")
    while True:
        address = ask("Gmail address", os.getenv("GMAIL_ADDRESS", ""))
        password = "".join(getpass("App password, 16 letters (it stays hidden): ").split())
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address) and password:
            try:
                send_test(address, password)
                break
            except (smtplib.SMTPException, OSError) as error:
                print(f"Gmail refused that ({type(error).__name__}).")
        else:
            print("Both the address and the app password are needed.")
        if not ask_yes("Try again?"):
            return
    _save_env("GMAIL_ADDRESS", address)
    _save_env("GMAIL_APP_PASSWORD", password)
    print("Sent you a test email. SETUP.md shows how to give these emails their own label.")


def _put_online() -> bool:
    """Save the secrets in the user's GitHub copy, push their preferences and start a crawl."""
    if not shutil.which("gh") or _run("gh", "auth", "status").returncode:
        print("Install the GitHub tool from https://cli.github.com and run `gh auth login`.")
        return False
    repo = _find_own_repo()
    if not repo:
        return False
    name = repo["nameWithOwner"]
    print(f"\nThis saves your database address and Gmail details as secrets in {name},")
    print("then commits and pushes filters.yaml. Secrets stay hidden, but if the repo is public")
    print("anyone can read your preferences.")
    if not ask_yes("Go ahead?"):
        return False
    for key in ("DATABASE_URL", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"):
        value = os.getenv(key)
        if value and _failed(_run("gh", "secret", "set", key, "-R", name, input=value)):
            return False
    if _run("git", "status", "--porcelain", "filters.yaml").stdout.strip() and _failed(
        _run("git", "commit", "-m", "Set my preferences", "--", "filters.yaml")
    ):
        return False
    if _failed(_run("git", "push", "origin", "HEAD")):
        return False
    if repo["isFork"]:
        print("\nGitHub turns workflows off in new copies:")
        print(f"1. Open https://github.com/{name}/actions")
        print("2. Click the green button that enables workflows.")
        input("Press Enter when that's done. ")
        # Fails when it's already on, and then the run below works anyway.
        _run("gh", "workflow", "enable", "crawl.yml", "-R", name)
    if _failed(_run("gh", "workflow", "run", "crawl.yml", "-R", name)):
        return False
    print(f"\nThe first crawl is running: https://github.com/{name}/actions")
    print("It saves every open role without sending alerts, in about 20 minutes. Later crawls email")
    print("you new matches. For a reliable 3-hour schedule, add the free timer from SETUP.md.")
    return True


def _find_own_repo() -> dict[str, str | bool] | None:
    """Return the GitHub repo this folder pushes to, forking it first if it's someone else's."""
    repo = _view_origin()
    if repo and repo["viewerPermission"] != "ADMIN":
        print(f"This folder belongs to {repo['nameWithOwner']}, so you need your own copy.")
        if not ask_yes("Create a copy (fork) in your GitHub account?"):
            return None
        if _failed(_run("gh", "repo", "fork", "--remote")):
            return None
        repo = _view_origin()
        if repo and repo["viewerPermission"] != "ADMIN":
            print("The copy was made, but this folder still points at the original.")
            return None
    return repo


def _view_origin() -> dict[str, str | bool] | None:
    origin = _run("git", "remote", "get-url", "origin")
    if _failed(origin):
        return None
    fields = "nameWithOwner,viewerPermission,isFork"
    view = _run("gh", "repo", "view", origin.stdout.strip(), "--json", fields)
    return None if _failed(view) else json.loads(view.stdout)


def _run(*command: str, input: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=ROOT, input=input, capture_output=True, text=True)


def _failed(result: subprocess.CompletedProcess[str]) -> bool:
    if result.returncode:
        reason = (result.stderr or result.stdout).strip()
        print(f"`{' '.join(result.args[:3])}` failed: {reason}")
    return bool(result.returncode)


def _save_env(key: str, value: str) -> None:
    ENV.touch(mode=0o600)
    set_key(ENV, key, value)
    os.environ[key] = value

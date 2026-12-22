# Job Radar

I'm looking for software, backend and data internships and early-career roles in India, and company career pages are where they show up first. Job Radar reads those pages, remembers every opening, edit and closure, and emails me when a role I'd apply to opens.

It reads public job feeds from Greenhouse, Lever, Ashby, Keka, SmartRecruiters and Workday. The companies are in `companies.yaml`. The ones left out, and why, are in `unsupported.md`.

## Setup

You need Python 3.12, [uv](https://docs.astral.sh/uv/) and Docker. On a Mac: `brew install uv colima docker docker-compose && colima start`.

```sh
cp .env.example .env     # set the same password on both lines
docker-compose up -d --wait     # Postgres on port 5433
docker-compose exec -T db psql -U radar < schema.sql     # once, creates the tables
uv sync
uv run radar crawl       # the first crawl saves every job and sends no alerts
```

### Email alerts

1. Turn on 2-step verification, then create an app password at https://myaccount.google.com/apppasswords.
2. Put your address and the 16 letters, without spaces, in `.env`.
3. In Gmail, create a filter with `To: you+jobradar@gmail.com`. Tick **Skip the Inbox** and **Apply the label**, and pick a new label such as `Job Radar`.

## Commands

| Command | What it does |
|---|---|
| `uv run radar crawl` | Checks every company once, then sends all new matches in one email. Takes about 5 minutes. |
| `uv run radar list --city Bangalore` | Open roles that match `filters.yaml`. Leave out `--city` for all of India. |
| `uv run radar history Paytm` | Every change recorded at one company. |
| `uv run pytest` | Tests for change detection and locations. Needs the database running. |

## Schedule it

```sh
./schedule.sh
```

On a Mac, this crawls every 3 hours from midnight with the built-in scheduler and logs to `~/Library/Logs/job-radar.log`. macOS keeps background jobs out of Documents, so it runs a copy in `~/Library/Application Support/job-radar`. Run it again after changing the code, `.env`, `companies.yaml` or `filters.yaml`.

A run missed during sleep happens when the laptop wakes. Nothing runs while it's shut down or logged out.

To stop it: `launchctl bootout gui/$(id -u)/local.job-radar && rm ~/Library/LaunchAgents/local.job-radar.plist`

## How changes are tracked

- `jobs` holds the current state, `job_events` is append-only, and `crawl_runs` logs every attempt.
- A failed fetch never closes a job. If a company drops to zero jobs, they close only when the next successful crawl is empty too.
- Jobs outside India are stored but hidden, so a wrong location rule can be fixed without losing history.
- A remote role that doesn't say where is shown as unclear.

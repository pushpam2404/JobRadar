# Job Radar

I'm looking for software, backend and data internships in India, and company career pages are where they show up first. Job Radar reads those pages, remembers every opening, edit and closure, and emails me when a role I'd apply to opens.

It reads public job feeds from Greenhouse, Lever, Ashby, Keka, SmartRecruiters and Workday, plus Internshala's computer science, data science and IT listings. The companies are in `companies.yaml`. The ones left out, and why, are in `unsupported.md`.

## Setup

You need Python 3.12, [uv](https://docs.astral.sh/uv/) and git. Then:

```sh
git clone https://github.com/pushpam2404/JobRadar && cd JobRadar
uv run radar setup
```

It asks what kind of work you want, where, the lowest stipend you'd take and which companies to skip. Then it sets up the database, email alerts and the crawl, either online for free or on your laptop. Run it again any time to change your answers.

[SETUP.md](SETUP.md) has every step in detail, how to do them by hand, and fixes for common problems.

## Commands

| Command | What it does |
|---|---|
| `uv run radar setup` | Sets everything up, or changes your preferences. |
| `uv run radar crawl` | Checks every company once, then sends all new matches in one email. Takes about 20 minutes. |
| `uv run radar list --city Bangalore` | Open roles that match `filters.yaml`. Leave out `--city` to see them all. |
| `uv run radar list --min-stipend 5000` | The same list with a lower or higher stipend limit, just this once. |
| `uv run radar history Paytm` | Every change recorded at one company. |
| `uv run pytest` | Tests for change detection, filters, locations and reading each job site. Needs the database running. |

## Schedule it

`.github/workflows/crawl.yml` crawls on GitHub Actions every 3 hours and stores everything in a hosted Postgres on [Neon](https://neon.com), so no laptop has to be on. On a Mac, `./schedule.sh` does the same locally. [SETUP.md](SETUP.md) covers both.

## How changes are tracked

- `jobs` holds the current state, `job_events` is append-only, and `crawl_runs` logs every attempt.
- A failed fetch never closes a job. If a company drops to zero jobs, they close only when the next successful crawl is empty too.
- A company that fails 8 crawls in a row, about a day, is reported by email, then once a day until it works.
- Jobs outside India are stored but hidden, so a wrong location rule can be fixed without losing history.
- A remote role that doesn't say where is shown as unclear.
- Workday refuses frequent requests, so a saved job's page is read again only if its title, link or location changes. Later edits to its description are missed.

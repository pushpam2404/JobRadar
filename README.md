# Job Radar

I'm looking for software, backend and data internships in India, and company career pages are where they show up first. Job Radar reads those pages, remembers every opening, edit and closure, and emails me when a role I'd apply to opens.

It reads public job feeds from Greenhouse, Lever, Ashby, Keka, SmartRecruiters and Workday, plus Internshala's computer science, data science and IT listings. The companies are in `companies.yaml`. The ones left out, and why, are in `unsupported.md`.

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
| `uv run radar list --city Bangalore` | Open roles that match `filters.yaml`. Leave out `--city` for all of India. Set `internships_only: false` there to see jobs too. |
| `uv run radar history Paytm` | Every change recorded at one company. |
| `uv run pytest` | Tests for change detection, locations and reading each job site. Needs the database running. |

## Schedule it

`.github/workflows/crawl.yml` crawls on GitHub Actions and stores everything in a hosted Postgres on [Neon](https://neon.com), so no laptop has to be on.

1. Create a Neon project and copy its address with connection pooling off. The crawl's lock doesn't work through the pooler.
2. Load `schema.sql` into it.
3. Add `DATABASE_URL`, `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD` as Actions secrets in the GitHub repo.

GitHub skips many scheduled runs, so a [cron-job.org](https://cron-job.org) job starts the workflow every 3 hours, using a GitHub token that can only run this repo's Actions. The schedule in the workflow file is the backup.

Put the same `DATABASE_URL` in `.env` to use `radar list` and `radar history` on that data. GitHub pauses the schedule after 60 days without repo activity; the Actions tab has a button to turn it back on.

To run it on a Mac instead, use `./schedule.sh`. Run it again after changing the code, `.env`, `companies.yaml` or `filters.yaml`. To stop it: `launchctl bootout gui/$(id -u)/local.job-radar && rm ~/Library/LaunchAgents/local.job-radar.plist`

## How changes are tracked

- `jobs` holds the current state, `job_events` is append-only, and `crawl_runs` logs every attempt.
- A failed fetch never closes a job. If a company drops to zero jobs, they close only when the next successful crawl is empty too.
- A company that fails 8 crawls in a row, about a day, is reported by email, then once a day until it works.
- Jobs outside India are stored but hidden, so a wrong location rule can be fixed without losing history.
- A remote role that doesn't say where is shown as unclear.
- Workday refuses frequent requests, so a saved job's page is read again only if its title, link or location changes. Later edits to its description are missed.

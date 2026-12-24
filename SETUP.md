# Setting up Job Radar

`uv run radar setup` does nearly all of this for you. This page says what it asks, what it does, and how to do each step by hand.

## Before you start

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and git. uv fetches Python 3.12 if you don't have it.
2. Choose where Job Radar should run:

| | Online | Your laptop |
|---|---|---|
| Crawls while the laptop is off | Yes | No |
| Cost | Free | Free |
| You need | A [GitHub](https://github.com) account with the [gh tool](https://cli.github.com), and a [Neon](https://neon.com) account | Docker |

For online, run `gh auth login` once. For a laptop, install [Docker Desktop](https://www.docker.com/products/docker-desktop/), or on a Mac `brew install colima docker docker-compose && colima start`.

3. For email alerts you need a Gmail account with 2-step verification turned on.

## Run it

```sh
git clone https://github.com/pushpam2404/JobRadar && cd JobRadar
uv run radar setup
```

Press Enter to accept the answer in brackets. Stop any time with Ctrl+C. Running it again offers your earlier answers and keeps what already works.

## Your preferences

The answers are saved in `filters.yaml`, which you can also edit by hand.

| Setting | What it does |
|---|---|
| `looking_for` | `internships`, `jobs` or `both`. |
| `areas` | Kinds of work: `software`, `web`, `data`, `ai`, `cloud`, `security`, `testing`, `hardware`, `product`. |
| `places` | Cities and `Remote`, as in `[Bengaluru, Remote]`. `[]` means remote and anywhere in India. A role that doesn't name its city still shows. |
| `min_stipend` | Rupees a month. Hides an internship when the most it offers is less than this. `0` shows unpaid ones. If the listing doesn't state a monthly stipend, it still shows. `uv run radar list --min-stipend 5000` tries another limit without saving it. |
| `max_years` | Hides jobs that ask for more experience than this. |
| `exclude` | Hides roles with one of these words in the title or team. |
| `skip_companies` | Names from `companies.yaml` that shouldn't be crawled. |

The exact words behind each area are in `words.yaml`. Changing a preference changes `radar list` at once and never sends a burst of old roles by email.

If you run online, push the change so the next crawl uses it:

```sh
git commit -m "Change my preferences" filters.yaml && git push
```

## Online, by hand

1. Fork the repo on GitHub and clone your fork.
2. Create a Neon project. Singapore is closest to India.
3. Click **Connect**, turn **Connection pooling** off and copy the address. The crawl's lock doesn't work through the pooler.
4. Copy `.env.example` to `.env` and put the address in `DATABASE_URL`.
5. Create the tables: `psql "<the address>" < schema.sql`
6. In your fork, open **Settings > Secrets and variables > Actions** and add `DATABASE_URL`, `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD`.
7. Open the **Actions** tab, enable workflows, choose **Crawl** and click **Run workflow**.

### Make the schedule reliable

GitHub skips many scheduled runs and pauses the schedule after 60 days without repo activity. A free timer fixes both.

1. On GitHub, open **Settings > Developer settings > Fine-grained tokens** and create a token for this one repo, with **Actions: Read and write** and nothing else.
2. Sign up at [cron-job.org](https://cron-job.org) and create a job that runs every 3 hours.
3. Use this address with your GitHub name in it: `https://api.github.com/repos/YOUR-NAME/JobRadar/actions/workflows/crawl.yml/dispatches`
4. Under **Advanced**, choose the method `POST`, the body `{"ref":"main"}`, and add the headers `Authorization: Bearer YOUR-TOKEN` and `Accept: application/vnd.github+json`.
5. Click **Test run**. A `2xx` answer means a crawl has started.

## Laptop, by hand

```sh
cp .env.example .env                                     # set the same password on both lines
docker-compose up -d --wait                              # Postgres on port 5433
docker-compose exec -T db psql -U radar < schema.sql     # once, creates the tables
uv run radar crawl                                       # saves every role, sends no alerts
```

With Docker Desktop, write `docker compose` instead of `docker-compose`.

On a Mac with Colima, `./schedule.sh` crawls every 3 hours while the Mac is on. Run it again after changing the code, `.env` or any `.yaml` file. To stop it: `launchctl bootout gui/$(id -u)/local.job-radar && rm ~/Library/LaunchAgents/local.job-radar.plist`

## Email alerts

1. Turn on 2-step verification in your Google account.
2. Create an app password at https://myaccount.google.com/apppasswords.
3. Put your address and the 16 letters, without spaces, in `.env`.

To keep alerts out of your inbox, create a Gmail filter with `To: you+jobradar@gmail.com`, tick **Skip the Inbox** and **Apply the label**, and pick a new label such as `Job Radar`.

## Problems

| What you see | What to do |
|---|---|
| Gmail refused that | Use an app password, not your normal one. It needs 2-step verification. |
| Can't connect, with a Neon address | Copy the address again. The password in it changes if you reset it. |
| The database didn't accept the password | An older Job Radar database is still in Docker with another password. Put that password in `.env`. If you don't need the old data, `docker-compose down -v` deletes it for good. |
| Another crawl is still running | Wait for it. Only one crawl can run at a time. |
| Some companies say `FAILED` | Normal now and then. Their saved roles stay open and the next crawl tries again. You get an email after 8 failures in a row. |
| No emails after the first crawl | Expected. The first crawl only saves what is already open. Use `uv run radar list` to see it. |
| Too many or too few matches | Run `uv run radar setup` again and change the areas, places or words. |

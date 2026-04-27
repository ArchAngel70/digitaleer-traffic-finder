# Running Traffic Finder

This file explains:

- what Traffic Finder does
- why it exists
- how to set it up
- how to run it
- what the main parts of the app are

## What Traffic Finder is

Traffic Finder is a Python web app built with:

- FastAPI
- SQLAlchemy
- Alembic
- Jinja templates
- PostgreSQL or SQLite
- Google Search Console
- Google Analytics 4

It is designed to help you find:

- important page-level organic traffic declines
- long-term declines
- recent declines
- overlapping keyword / page cannibalization
- pages and queries worth prioritizing first

## What the app is for

The app connects one Search Console property and one GA4 property.

It then:

- downloads page-level organic data
- normalizes URLs into a shared page key
- compares long-term and recent performance
- finds meaningful declines
- shows likely causes
- highlights losing queries
- detects cannibalization
- builds a watchlist
- can send watched items to ClickUp

The app is built to help a person or team answer:

- what is declining?
- why is it declining?
- what should we work on first?
- what queries are being lost?
- are multiple pages competing for the same terms?
- what changed after we updated a page?

## Main feature areas

### Setup

Use the setup flow to:

- sign in with Google
- pick a Search Console property
- pick a GA4 property
- save the property connection
- run the initial sync

### Dashboard

The dashboard shows:

- total declining pages
- annual session loss
- annual click loss
- long-term vs recent decline counts
- sync status
- top affected pages
- editable brand terms for segmentation

### Declines

The declines report shows:

- annual sessions and clicks vs comparison
- recent 90-day sessions and clicks vs comparison
- decline type
- diagnosis
- severity
- explanation
- export to CSV

### Page detail

Each page detail view shows:

- annual and recent decline summary
- likely cause
- primary recommendation
- confidence
- recovery potential
- daily charts
- top losing queries
- branded vs non-brand query loss
- query opportunity buckets
- workflow notes
- change annotations
- before/after change impact

### Cannibalization

The cannibalization section includes:

- query-level cannibalization report
- saved views
- contains / does not contain filters
- query clusters
- page-pair cannibalization
- query and page-pair drilldown pages

### Opportunities

The opportunity queue helps the team prioritize:

- page decline work
- cannibalization work
- confidence
- effort
- status
- recommendation

### Watchlist

The watchlist lets you track:

- pages
- cannibalization queries
- page pairs

It also supports:

- workflow stages
- ClickUp sync
- ClickUp list selection
- assignee selection
- due date

### Weekly summary

The weekly summary gives a more executive-style view:

- new issues
- resolved issues
- worsened issues
- top priorities
- ClickUp-linked items
- brand vs non-brand cannibalization counts

## Before you start

Make sure you have:

- Python 3.12
- `pip`
- the project opened in PyCharm

Optional but helpful:

- a virtual environment already created
- Google OAuth credentials if you want live data
- a ClickUp token if you want ClickUp sync

## Step 1: Open the PyCharm terminal

In PyCharm:

1. Open the project
2. Click the `Terminal` tab at the bottom

## Step 2: Make sure your `.env` file exists

You should have a file named `.env` in the project root.

If you do not have one yet:

1. Copy `.env.example`
2. Name the copy `.env`

If Google values are left blank, the app can still run in demo mode.

## Step 3: Fill in the required secrets

Your `.env` file needs at minimum:

```env
APP_NAME=Traffic Finder
APP_ENV=development
SECRET_KEY=put-a-long-random-secret-here
SESSION_SECRET=put-another-long-random-secret-here
TOKEN_ENCRYPTION_KEY=
DATABASE_URL=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/auth/google/callback
CLICKUP_API_TOKEN=
CLICKUP_LIST_ID=
CLICKUP_OPEN_STATUS=to do
CLICKUP_RESOLVED_STATUS=complete
```

### What those values mean

- `SECRET_KEY`: app secret
- `SESSION_SECRET`: session secret
- `TOKEN_ENCRYPTION_KEY`: optional extra token secret
- `DATABASE_URL`: optional Postgres connection string
- `GOOGLE_CLIENT_ID`: needed for live Google login
- `GOOGLE_CLIENT_SECRET`: needed for live Google login
- `GOOGLE_REDIRECT_URI`: local OAuth callback URL
- `CLICKUP_API_TOKEN`: optional ClickUp integration token
- `CLICKUP_LIST_ID`: optional default ClickUp list
- `CLICKUP_OPEN_STATUS`: ClickUp status name for open items
- `CLICKUP_RESOLVED_STATUS`: ClickUp status name for resolved items

## Step 4: Generate the two secret keys

Run:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32)); print(secrets.token_urlsafe(32))"
```

It prints 2 different random values.

Put:

- the first one into `SECRET_KEY=...`
- the second one into `SESSION_SECRET=...`

Important:

- do not leave the default placeholder text
- do not use the same value for both
- do not add spaces around `=`

## Step 5: Install dependencies

Run:

```bash
pip install -e '.[dev]'
```

If you use `zsh`, keep the quotes exactly like that.

Without the quotes, `zsh` may treat `.[dev]` like a pattern and fail.

## Step 6: Run the database migrations

Run:

```bash
alembic upgrade head
```

This creates or updates your local database tables.

## Step 7: Start the app

Run:

```bash
uvicorn app.main:app --reload --reload-dir app --reload-dir alembic --reload-dir tests
```

Then open:

```text
http://127.0.0.1:8000
```

## Easiest option: use one command

If you do not want to type everything each time, run:

```bash
./scripts/run_local.sh
```

That script will:

- install dependencies
- run migrations
- start the app

## First-time app flow

### If you are using demo mode

You can:

- bootstrap demo data
- open the dashboard
- open declines
- open page detail pages

### If you are using live Google data

Do this:

1. Open `/setup`
2. Click the Google login button
3. Pick one Search Console property
4. Pick one GA4 property
5. Save the connection
6. Run the initial sync

The initial sync may take a while because it can pull:

- page-level Search Console data
- page-level GA4 data
- query-level Search Console data

## ClickUp setup

If you want watchlist items to sync into ClickUp:

1. Add `CLICKUP_API_TOKEN` to `.env`
2. Start the app
3. Add an item to the watchlist
4. Open `/watchlist`
5. Click `Load ClickUp lists`
6. Choose a ClickUp list
7. Optionally choose:
- assignee
- due date
8. Click `Save ClickUp settings`
9. Click `Send to ClickUp now`

## Useful commands

### Run tests

```bash
pytest -q
```

### Make sure Python can import the app

```bash
python3 -c "import app.main; print('import ok')"
```

### Re-run migrations

```bash
alembic upgrade head
```

### Stop the app

If it is running in your terminal:

```bash
Ctrl + C
```

If port `8000` is stuck:

```bash
kill $(lsof -ti :8000)
```

## Common problems

### `zsh: no matches found: .[dev]`

Use:

```bash
pip install -e '.[dev]'
```

### The app keeps restarting over and over

Use this exact command:

```bash
uvicorn app.main:app --reload --reload-dir app --reload-dir alembic --reload-dir tests
```

That keeps `uvicorn` from watching `.venv` and `site-packages`.

### `Address already in use`

Something is already using port `8000`.

Run:

```bash
kill $(lsof -ti :8000)
```

Then start the app again.

### The database seems wrong

Run:

```bash
alembic upgrade head
```

### Google login does not work

Check that `.env` contains:

- `GOOGLE_CLIENT_ID`
- `GOOGLE_CLIENT_SECRET`
- `GOOGLE_REDIRECT_URI`

If those are blank, demo mode is expected.

Also make sure in Google Cloud:

- Search Console API is enabled
- Google Analytics Data API is enabled
- Google Analytics Admin API is enabled
- your redirect URI matches exactly
- your Google account is allowed to access the properties

### Watchlist opens slowly

The watchlist now stays fast by default.

If you want ClickUp destinations:

- open `/watchlist`
- click `Load ClickUp lists`

That loads remote ClickUp options only when needed.

### ClickUp says `Task not found, deleted`

The app now recreates deleted tasks when you click:

- `Update ClickUp now`

If that behavior does not appear:

1. restart `uvicorn`
2. try again

## Fast version

If you just want the shortest startup sequence:

```bash
pip install -e '.[dev]'
alembic upgrade head
uvicorn app.main:app --reload --reload-dir app --reload-dir alembic --reload-dir tests
```

Or:

```bash
./scripts/run_local.sh
```

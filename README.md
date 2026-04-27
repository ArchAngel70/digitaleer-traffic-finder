# Traffic Finder

Traffic Finder is a FastAPI MVP for comparing page-level organic traffic declines across Google Search Console and Google Analytics 4. The app prioritizes annual deterioration first and recent 90-day deterioration second.

## Stack

- Python 3.12
- FastAPI
- SQLAlchemy 2.0
- Alembic
- PostgreSQL or SQLite fallback
- Jinja2 templates with Chart.js
- Authlib Google OAuth
- pytest

## Features

- Google OAuth for Search Console and Analytics readonly access
- Search Console page/date sync with pagination
- GA4 landing page organic sync through the Data API
- Deterministic URL normalization into shared `page_key`
- Daily metric storage and upsert
- Decline detection using two lenses only:
  - long-term decline: trailing 365 days vs prior 365 days
  - recent decline: rolling 90 days vs previous 90 days
- Dashboard, declines table, and page detail views
- Watchlist with optional ClickUp task sync
- Demo mode if Google credentials are unavailable

## Local setup

1. Create a virtual environment in PyCharm using Python 3.12.
2. Install dependencies:
   - `pip install -e .[dev]`
3. Copy `.env.example` to `.env` and update values.
4. Run migrations:
   - `alembic upgrade head`
5. Start the app:
   - `uvicorn app.main:app --reload`
6. Open [http://127.0.0.1:8000](http://127.0.0.1:8000)

## PyCharm notes

- Mark the project root as the working directory.
- Run configuration target: `uvicorn`
- Parameters: `app.main:app --reload`
- Environment file: `.env`

## Database

- `DATABASE_URL` can point to PostgreSQL, for example `postgresql+psycopg://user:pass@localhost:5432/traffic_finder`
- If `DATABASE_URL` is empty, the app uses SQLite at `SQLITE_PATH`

## Google setup

Create a Google OAuth client with redirect URI matching `GOOGLE_REDIRECT_URI`.
Requested scopes:

- `https://www.googleapis.com/auth/webmasters.readonly`
- `https://www.googleapis.com/auth/analytics.readonly`
- `openid`
- `email`
- `profile`

Google fields that may need adjustment over time:

- GA4 dimension `landingPage`
- GA4 dimension `sessionDefaultChannelGroup`
- GA4 metrics `sessions`, `screenPageViews`, `engagedSessions`
- Search Console dimensions `page`, `date`

## ClickUp setup

To send watched items into ClickUp automatically, add these values to `.env`:

- `CLICKUP_API_TOKEN`
- `CLICKUP_LIST_ID` (optional default list)
- `CLICKUP_OPEN_STATUS` (optional)
- `CLICKUP_RESOLVED_STATUS` (optional)

The app uses ClickUp's personal token authentication and creates tasks in:

- `POST /api/v2/list/{list_id}/task`

It updates existing watched-item tasks with:

- `PUT /api/v2/task/{task_id}`

Official docs:

- [Authentication](https://developer.clickup.com/docs/authentication)
- [Create Task](https://developer.clickup.com/reference/createtask)
- [Update Task](https://developer.clickup.com/reference/updatetask)

Current MVP behavior:

- adding a page, cannibalization query, or page pair to the watchlist creates a ClickUp task when ClickUp is configured and a ClickUp list is selected for that item
- saving notes on a watched item updates the ClickUp task
- opening the watchlist refreshes watched-item tasks so ClickUp reflects the latest state
- removing an item from the watchlist removes it locally only; the existing ClickUp task is left untouched
- each watched item can pause or resume ClickUp sync individually from the watchlist
- each watched item can choose its own ClickUp destination list from the watchlist page
- when a watched item becomes `resolved`, the app updates the ClickUp task and will also set the task status to `CLICKUP_RESOLVED_STATUS` if you provide one
- for non-resolved watched items, the app will set the task status to `CLICKUP_OPEN_STATUS` if you provide one

## Tests

Run:

- `pytest`

## Demo mode

When `USE_DEMO_DATA=true`, startup creates a demo user, demo property connection, and seeded metrics so the UI is usable without Google credentials.

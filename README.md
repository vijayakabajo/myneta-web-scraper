# MyNeta crawler

Collects election data from [myneta.info](https://www.myneta.info/) into Postgres for Bharat Manthan.
Source: Association for Democratic Reforms (ADR), used with their permission: non-commercial, Bharat Manthan only.

## Run it

Double-click `start.bat`. The crawler page opens at http://127.0.0.1:8000. If the crawler is already running, `start.bat` only opens the page.
Keep the black window open: closing it stops the crawler. Nothing is lost, and nothing starts by itself next time.

| On the page | What it does |
|---|---|
| Top panel | What is running, its speed and when it should finish. With nothing running, it offers the next useful step |
| **Pause everything** | Finishes the page in progress, then stops. **Resume all** restarts the same sections in the same order, even after closing the app |
| **Pause only this** | Stops this section and moves on to the next one waiting |
| Up next | Sections run one at a time. **Run now** swaps the running section for another, which continues afterwards |
| Section list | Pick a kind on the left, or press `/` and type a state, year or name. Click a year or a name for its details |
| Details | What the section holds, its problem pages and **Retry**. **Delete saved pages** frees disk space and keeps your data |
| Activity | What the crawler did, and the pages it is reading now |

On a new database, start **Find all elections** first. It fills in the other sections.

"Not on the site" means the site links to a page it doesn't have. Those are not counted as problems.

## Set up on a new PC

1. Install Python 3.11 or later, Postgres and Microsoft Edge.
2. Create a Postgres database called `myneta`.
3. `python -m venv .venv` then `.venv\Scripts\python -m pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and put your Postgres password in it.

## Folders

```
start.bat            opens the crawler
.env                 your settings and password (never share it)
docs/data-guide.md   what each table holds and how to read it
logs/                app.log, crawl.log, errors.log
myneta/
  config.py          settings from .env
  log.py             logging
  parsers/           HTML in, plain data out
  storage/           Postgres: schema, page queue, sections, loading
  crawler/           downloading, invisible browser, running sections
  ui/                the local web page
    server.py        serves the page and takes its actions
    static/css/      theme (colours, type), layout, components
    static/js/       one file per panel, plus shared helpers
tests/
  unit/              parsers and logging
  integration/       database, crawler, invisible browser, UI server and page
  fixtures/          saved sample pages (ADR data, kept out of git; the parser tests need them)
```

## Logs

| File | Holds |
|---|---|
| `logs/app.log` | Sections started, paused and finished |
| `logs/crawl.log` | One line per page |
| `logs/errors.log` | Warnings and errors from everywhere. Look here first |

Each file is capped at 10 MB with five older copies. Passwords are removed before anything is written.

## Other commands

Run these as `.venv\Scripts\python -m myneta <command>`.

| Command | What it does |
|---|---|
| `check` | Compares candidate counts and asset totals with the site's own |
| `sections` | Lists sections and progress |
| `crawl loksabha2024 --limit 50` | Runs one section without the page |
| `rebuild loksabha2024` | Reads saved pages again after a parser fix, without downloading |

## Tests

`.venv\Scripts\python -m pytest`

The database tests run only if `TEST_DATABASE_URL` points to a throwaway database with "test" in its name. They wipe it.

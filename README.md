# 🤝 Friend Finder

Who in your group thinks like you? Create a **circle**, share its link, and everyone answers ten
questions. You see who you match best, question by question where you differ, and a way to pair
up the whole group.

![Creating a circle, answering the survey and seeing matches and pairs](docs/demo.gif)

> Originally a 2019 bootcamp assignment (Node, Express and an in-memory array), rebuilt in 2026
> in Python.

## What it includes

- **Private circles** with an invite link. No accounts, real names or photos.
- **Matches with reasons**: a percentage for each person and a side-by-side of your answers.
- **Pair everyone up**: a split with low total disagreement, for buddy rotations (exact for even groups up to 12).
- **Try it alone** against six made-up characters. Nothing is stored.
- **Leave any time**, which deletes your answers. Circles expire after 180 days.

**Built with** FastAPI and Pydantic on [Cloudflare Python Workers](https://developers.cloudflare.com/workers/languages/python/),
D1 (SQLite) for storage, and plain HTML, CSS and JavaScript with no front-end build.

## How to start

You need [uv](https://docs.astral.sh/uv/) and Node 24 or later.

```bash
npm ci        # Wrangler
uv sync       # Python and the dev tools
npm run dev   # creates a local database, then serves http://localhost:8787
```

Interactive API docs are at `/api/docs`.

## Checks

| Command                                  | What it covers                                              |
| ---------------------------------------- | ----------------------------------------------------------- |
| `uv run pytest`                          | Matching logic and the API, against SQLite                   |
| `uv run playwright install chromium`     | Once, before the next line                                   |
| `uv run pytest tests/e2e`                | Real browser against the Python Worker and a local D1        |
| `uv run ruff check . && uv run mypy`     | Lint and types                                               |

## How it works

```
browser ──► static files (public/)                  served by Cloudflare, no Python
        └─► /api/* ──► FastAPI (src/friendfinder) ──► D1
```

| File                                                        | Job                                             |
| ----------------------------------------------------------- | ----------------------------------------------- |
| [`matching.py`](src/friendfinder/matching.py)               | Scoring and pairing. Pure functions, no I/O     |
| [`api.py`](src/friendfinder/api.py)                         | Routes, tokens and limits                       |
| [`database.py`](src/friendfinder/database.py)               | A two-method interface and its D1 version       |
| [`schemas.py`](src/friendfinder/schemas.py)                 | Every input rule, as Pydantic types             |

Ideas worth a look if you are learning backend work in Python:

- **Matching** keeps the original rule: add up the differences, question by question (the L1
  distance). 100% means identical answers.
- **Pairing** is dynamic programming over bitmasks: optimal for even groups of up to 12. Larger
  groups use a greedy start improved by swapping partners, because a Worker has a small CPU
  budget per request.
- **The 50-member cap** is checked inside the `INSERT` statement, so two simultaneous joins
  cannot both take the last place.
- **Dependency injection** (`Depends`) lets tests swap D1 for SQLite without mocks of the API.

## Privacy and limits

- Anyone with a circle's link can join it, and members see each other's nicknames and answers.
  Share the link only with the group.
- Your private token stays in your browser's local storage; the database holds only its hash.
  Clearing the browser loses access to your entry until the circle expires.
- Creating and joining are limited to 30 requests per minute per address; checking a code, 120.

## Deploy

The D1 database is already named in [`wrangler.jsonc`](wrangler.jsonc). From your machine:

```bash
npx wrangler login
npm run deploy    # applies migrations, then deploys
```

With **Workers Builds**: connect the repository to a Worker named `friend-finder`, set the deploy
command to `npm run deploy` and the preview command to `npm run preview`, and check that the
build's API token has the **D1: Edit** permission. Previews have no database, so only the home
page and "try it alone" work there.

To run your own copy, create a database with `npx wrangler d1 create friend-finder` and put its
id in `wrangler.jsonc`.

## Author

Paul Xu

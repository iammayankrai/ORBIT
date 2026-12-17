# Orbit

**Upload your Excel or CSV. Get a full interactive dashboard in seconds.** Orbit reads whatever spreadsheet you give it, detects what is in it, and opens a workspace you can slice, compare and question — KPIs, trends, breakdowns, heatmaps, a data-quality profile, and plain-English answers.

> Turn Your Data Into Decisions.

![Orbit landing page](docs/screenshots/hero.png)

## The site

The landing page presents Orbit as a full-service studio, with the analytics product below as its working centrepiece:

- **Services** — eleven services (AI agents, process automation, chatbots, voice agents, WhatsApp automation, n8n, websites, SaaS, CRM tools, data & Power BI, support) on an interactive orbit selector. Content lives in `frontend/src/config/services.js`.
- **Live demos** — six interactive simulations that run entirely in the browser on made-up data: a support chatbot, a WhatsApp flow, a voice-agent call, a lead-routing workflow, an AI-agent trace and a CRM pipeline. Their logic is in `frontend/src/lib/lab.js` (plain, tested functions); the screens are in `frontend/src/components/lab/`. They are labelled as simulations on the page.
- **Dashboards** — the six fully working dashboards and the upload described below.
- **Start a project** — a brief builder that opens the visitor's email app, addressed and filled in. Nothing is sent or stored by the site; the address is `FOUNDER.email` in `frontend/src/config/brand.js`.

## What the analytics workspace does

1. **Upload or open a demo** — drag in a `.xlsx` / `.xls` / `.csv`, or open one of six live demos (Sales, Inventory, Procurement, Finance, HR, Manufacturing). Every demo dataset is **entirely synthetic** — see `backend/scripts/`.
2. **Analyse** — the backend reads the whole file (finding the right sheet, header row, delimiter and encoding), **cleans it** with a logged, switchable set of safe repairs, detects the date column, the numeric measures (and whether each is a total, an average or a point-in-time snapshot) and the categories, scores data quality, and **validates every KPI**.
3. **Explore** — a full-screen workspace opens. Every chart, KPI and insight is computed **in the browser** from the dataset, so filters respond instantly:
   - **Overview** — KPI cards with period-over-period deltas and sparklines, a trend with a dashed previous-period overlay, ranked bars and share donuts that double as slicers, a dimension × month heatmap, "biggest movers", and live insights.
   - **Trends** — stacked / multi-line trend split by any dimension, plus every measure at a glance.
   - **Breakdown** — a matrix of every measure by any dimension, sortable, with totals.
   - **Data** — the underlying rows: search, sort, paginate, export the filtered rows to CSV.
   - **Quality** — the quality score (before and after cleaning) across completeness, validity, uniqueness and consistency; the cleaning log with a switch per step; every issue found with examples; KPI validation; a profile of every column; and a download of the cleaned file.
   - **Ask AI** — plain-language questions answered from the data.
   - **Arena** — two AI models answer the same question side by side, unlabelled; vote, see which was which, and watch the leaderboard.
4. **Light and dark** themes.

![Dashboard workspace — dark](docs/screenshots/results.png)

### Data quality, cleaning and KPI validation

**Cleaning** (`services/cleaning.py`) runs before anything is calculated. Every step records what it found — column, count, before → after examples — and can be switched off or on from the Quality tab, which re-runs the analysis:

| Step | Default | What it does |
|---|---|---|
| Trim stray spaces | on | leading, trailing and doubled spaces |
| Recognise blank markers | on | `N/A`, `-`, `null`, `#N/A`… become missing values |
| Drop empty rows | on | rows with no values at all |
| Remove total rows | on | `Total` / `Subtotal` rows that would be counted twice |
| Convert numbers stored as text | on | `₹1,23,456.50`, `45%`, `(300)`, `45-` |
| Convert dates stored as text | on | text dates (day/month order inferred, ambiguity flagged), spreadsheet serials, `YYYYMMDD` |
| Unify label spelling | on | `north`, `NORTH` → `North` |
| Merge look-alike labels | off | likely typos (`Laptpo` → `Laptop`) — reported, merged only on request |
| Remove duplicate rows | depends | on when rows carry a unique identifier; otherwise identical rows may be real repeat transactions, so they are kept and flagged |

Nothing is ever imputed or guessed, and the uploaded data itself is never modified.

**Quality** (`services/quality.py`) lists every issue as *fixed* (by a cleaning step) or *open* (missing values, values that aren't valid numbers/dates, outliers, repeated identifiers, impossible dates, a file larger than the limit…) and scores the data on four dimensions. Each issue costs points in proportion to how much data it touches, so the score is explainable; the score is shown both for the file as uploaded and after cleaning.

**KPI accuracy.** How each measure is combined is decided once, on the server, and shared by every view: sums; averages for rates and scores; the latest balance for stock-like measures; and a **ratio of totals** for a column that is, row by row, the ratio of two others (Unit Price = PO Value ÷ Order Qty, Margin % = 100 × Profit ÷ Sales) — averaging such a column would weight a 1-unit order the same as a 10,000-unit one. "Previous period" means the same span immediately before, measured in the data's own periods (`services/periods.py`, mirrored in `frontend/src/lib/cube.js`): 6 monthly snapshots are compared with 6, whole calendar months with the same months shifted back, anything else day for day — and Ask AI uses exactly the same windows. Rates change in points (On Time % 85.3% → 86.8% is +1.5 pts), and a partial first or last week or month is drawn dashed and kept out of "peak", "lowest" and "unusual" insights.

**KPI validation** (`services/kpi_validation.py`) checks that the numbers can be trusted:

- every measure is recalculated by a second, exact method on the server, and a third time in the browser — the Quality tab shows all three side by side;
- `tests/test_dashboard_accuracy.py` runs the browser engine itself under Node and checks every KPI, period-over-period change, breakdown, row count, preset and comparison window against pandas, for all six demos and for large files (skipped if Node isn't installed);
- breakdowns and trends are reconciled against the total (rows with a blank category or date silently drop out of charts);
- arithmetic between columns is tested row by row (`Profit = Revenue − Cost`, `Revenue = Quantity × Price`);
- caveats are stated: a partial last month, months with no data, one row dominating a total, kept duplicates, which measures are averaged rather than summed.

### Model arena

Orbit computes every number itself and a model only phrases the explanation, so the arena (`services/arena.py`) compares exactly that: two models get the **same question, the same computed numbers and the same prompt**, their answers are shown as "Model A" and "Model B" in random order, and the names appear only after the vote (A, B, tie, or both bad).

- **Contestants** come from `ARENA_MODELS`, a comma-separated list of `provider:model[=Label]`, for example `gemini:gemini-1.5-flash,anthropic:claude-opus-5-5,openai:some-model=My model`. Providers: `gemini` (`GEMINI_API_KEY`), `anthropic` (`ANTHROPIC_API_KEY`), and `openai` for any OpenAI-compatible server (`OPENAI_API_KEY`, `OPENAI_BASE_URL`). Orbit's own template answer competes as a no-AI baseline unless `ARENA_INCLUDE_TEMPLATE=false`. The arena switches on once two contestants are available.
- **Leaderboard**: an Elo-style rating (start 1000), win rate, average response time, and **numbers grounded** — the share of a model's answers in which every number it quoted was found in the data it was given. That check is automatic and is a flag rather than a verdict (a correct unit conversion is flagged too).
- **No stand-ins**: if a model fails or declines, another contestant takes its place; a failed call is never replaced by a template answer scored under that model's name.
- A comparison counts as one question against `AI_DAILY_LIMIT` and calls two models. Votes are anonymous and one per comparison. Ratings and vote counts are saved to a small SQLite file in `DATASET_DIR`, so the leaderboard survives a restart (on Render's free plan the disk itself is wiped on every deploy and spin-down; attach a persistent disk to keep it).

### Large files and many users

- Uploads up to **25 MB / 300,000 rows** by default (`MAX_UPLOAD_MB`, `MAX_ROWS`, `MAX_CELLS`). The file is read from the disk-spooled upload, never copied into memory whole. A file over the row limit is analysed up to the limit and **says so** — a banner, a failed validation check and a high-severity issue — rather than quietly truncating.
- A 250,000-row, 21 MB CSV analyses in about 4 seconds at roughly 230 MB peak memory on a laptop, and reaches the dashboard as ~29,000 exact summary lines; Excel files use the Rust `calamine` reader.
- Analyses run in worker threads behind a gate (`services/concurrency.py`): a fixed number at once, a short queue, a per-visitor cap, and a clean `503`/`429` with `Retry-After` under overload — the event loop stays free, so one visitor's big file never stalls another's request.
- Each visitor's dataset is reachable only through its own random id; nothing is keyed by file name or IP.
- Parsed data is per-process; the uploaded files on disk are shared. With several workers on one machine, a request that reaches a process that hasn't parsed the id reads the file back from disk. Rate limits, the analysis gate and the arena leaderboard are still per-process, so one worker per instance remains the default.

### Persistent storage, concurrent uploads, expiry and recovery

An upload is kept in two layers behind one random `dataset_id`: the parsed data in memory (`services/dataset_store.py`) and the file as uploaded on disk with a small SQLite index (`services/blob_store.py`). The requirements, and how each is met:

| Requirement | How |
|---|---|
| **Persistence** — an id keeps working after a restart, and after the parsed data has been evicted from memory | The file is read back and parsed again; the visitor sees a slower response, not an error. Reloading the dashboard reopens the upload from the server (the id is kept in the tab's `sessionStorage`; the data never is). A dataset too large for the memory cache is served from disk instead of being re-uploaded for every follow-up. |
| **Durable, atomic writes** — a reader sees a whole file or none | Written to a temporary file, flushed, renamed into place, and only then indexed. A file is stored only after it has parsed successfully. |
| **Concurrent uploads** — any number at once, in several threads or processes, without mixing or exceeding the budget | Each upload writes its own temporary file; the index changes only inside SQLite write transactions, so `DATASET_DISK_MB` holds under races. Every upload gets its own id, even for identical files. Two requests for the same evicted dataset parse it once. The analysis gate still bounds how many run. |
| **Expiry** — nothing is kept indefinitely | Out of memory after `DATASET_TTL_SECONDS` idle; off disk after `DATASET_RETENTION_SECONDS` without use, and at `DATASET_MAX_AGE_SECONDS` however much it is used. When the disk budget is full, the least recently used go first. An expired id answers `410` and the browser re-sends the file if it still has it. |
| **Recovery** — a crash leaves nothing broken behind | At start-up and every `DATASET_SWEEP_SECONDS`: half-written temporary files, files with no index entry and index entries with no file are removed. A stored file is checked against its size and SHA-256 every time it is read back; a mismatch deletes it rather than serving it. If the disk is missing or read-only the server runs in memory only. |
| **Privacy** — a stored file is reachable only by its id | The directory and index hold only the SHA-256 of each id, files are owner-readable only, and only the original bytes are stored — never a pickled or executable form of the parsed data. |

The disk is only as durable as the host makes it: on Render's free plan it is wiped on every deploy and spin-down, so there persistence covers process restarts only (attach a persistent disk and set `DATASET_DIR` for more). Set `DATASET_DISK_MB=0` to keep nothing on disk at all.

![Dashboard workspace — light](docs/screenshots/results-light.png)

![Demos gallery](docs/screenshots/demos.png)

![Ask AI — a plain-language question answered with real numbers](docs/screenshots/ask-your-data.png)

## Motion

The site's animation is one small, consistent system (`frontend/src/motion/`), built on Framer Motion plus [Lenis](https://github.com/darkroomengineering/lenis) for inertial scrolling.

- **One easing language** — everything that appears uses an expo-out curve; things that travel use ease-in-out; small pops use a spring (`motion/tokens.js`).
- **Opening sequence** — the logo draws itself behind a counter, then wipes away as the hero enters (once per session; skipped for direct dashboard links, anchors and reduced motion).
- **Page transitions** — an accent curtain sweeps up, the route is swapped while it covers the screen, then it lifts away.
- **Text** — headlines reveal word by word (rise + de-blur); a scroll-driven statement lights up word by word.
- **Scroll** — smooth inertial scroll on the landing page, scrubbed parallax, an animated process rail, a nav that tucks away on scroll-down and tracks the current section, and a footer revealed from beneath the page.
- **Hover** — cards lift and a soft glow follows the cursor; primary buttons sweep a sheen and lean toward the pointer.
- **Theme switch** — the new theme expands as a circle from the toggle (View Transitions API; falls back to an instant switch).
- **Dashboard** — staggered entrance, KPI numbers count up, charts draw in once (then update instantly when you filter), a tab indicator glides between tabs.

Guard rails: only `transform` / `opacity` are animated (plus a short blur on headline words); reveals fire once; ambient motion (orbit rings, marquees) pauses when off-screen; hover effects are mouse-only; and **`prefers-reduced-motion` turns it all off** (no loader, no smooth-scroll, no curtain, instant content). Smooth-scroll is deliberately off in the dashboard, which is full of nested scroll areas. Set `VITE_DISABLE_INTRO=true` at build time to drop the opening loader.

## Architecture

```
React (Vite)  ──upload / demo id──▶  FastAPI  ──▶  pandas: schema detection, health, columnar payload
      ▲                                                        │
      └──────────── dataset (gzipped columnar JSON) ◀──────────┘
      │
      └─ in-browser "cube": filters, aggregation, period comparison, insights  (src/lib/cube.js)

Ask AI:  React ──▶ FastAPI ──▶ intent detection ──▶ pandas ──▶ AI phrases the answer (optional)
```

**No database server.** An upload is parsed once and kept under a random, unguessable `dataset_id` — the parsed data in memory (30 minutes of inactivity by default, within a fixed memory budget), the uploaded file on local disk (24 hours of inactivity, 7 days at most, within a disk budget) — so follow-up requests — cleaning toggles, questions, the cleaned-file export — don't re-upload it, and a restart doesn't lose it. Once the id has expired, the server answers `410` and the browser silently re-sends the file. `/api/data/analyze` returns the dataset itself — dictionary-encoded dimensions and numeric columns — capped at 60,000 lines so the browser can do all filtering locally. Above that the rows are **summarised** — one line per day and category combination, with sums, counts and a row weight — which is exact for every figure the dashboard computes; only a file with too many combinations falls back to a seeded random sample, flagged as estimates in the UI. Every number is computed deterministically; the AI provider's only job is to phrase a sentence around numbers that already exist.

The AI provider is swappable without touching any route or service code:

```
AIService
  ├── DemoProvider    (default — deterministic templates, zero cost, zero API key)
  └── a live provider (AI_MODE=live — Gemini, Claude or any OpenAI-compatible server via AI_PROVIDER; falls back to DemoProvider on any failure)
```

**Frontend**
```
frontend/src/
  pages/
    Home.jsx              # landing: hero, demos gallery, process, capabilities, work, FAQ
    Workspace.jsx         # /dashboard — top bar, filter bar, tabs; /dashboard?demo=<id> deep-links a demo
  components/
    workspace/            # Overview, Tabs (trends/breakdown/data/quality/ask), FilterBar, charts
    home/                 # UploadPanel, illustration art
    ai/                   # AIChat, AIResponseCard — "Ask AI"
    layout/, ui/          # Navbar, Footer, ThemeToggle, buttons, cards, segmented controls
  lib/
    cube.js               # columnar engine: masks, group-by, time series, comparison, heatmap, CSV
    insights.js           # live "what the data is saying" generation
    fmt.js                # Indian-style ₹ / L / Cr formatting and date helpers
  state/DatasetContext.jsx  # the dataset currently open (demo or upload) + its cube
  theme/ThemeProvider.jsx   # light / dark tokens (CSS variables), circular-reveal switch
  motion/                   # tokens, SplitReveal, Reveal, Magnetic, Spotlight, Marquee, Parallax,
                            # Intro loader, smooth scroll, AnimatedValue, OrbitMark / OrbitRings
  config/demos.js           # demo catalogue, work stories, FAQ copy
  config/brand.js           # change BRAND_NAME here to re-skin the whole site
```

**Backend**
```
backend/
  app/
    main.py                          # FastAPI app, CORS, gzip, rate-limit middleware
    api/routes/
      data.py                        # /api/data/{samples,limits,analyze,ask,export}
      arena.py                       # /api/arena, /api/arena/{battle,vote}
      health.py
    services/
      pipeline.py                    # ingest -> clean -> schema -> quality -> KPIs -> validation
      ingest.py                      # reads CSV/Excel: encoding, delimiter, sheet, header row, limits
      cleaning.py                    # the logged, switchable cleaning steps
      periods.py                     # current vs previous period - shared by the dashboard and Ask AI
      quality.py                     # issues list + the four-dimension quality score
      kpi_validation.py              # recomputation, reconciliation and caveats for every KPI
      data_analysis_service.py       # column-role detection, KPIs, insights and the columnar
                                      # dataset payload — the analytics engine
      dataset_store.py               # per-visitor store of uploads: parsed in memory, recovered from disk
      blob_store.py                  # the uploaded files on disk + SQLite index: atomic writes, expiry, sweep
      concurrency.py                 # worker-thread gate: concurrency, queue, per-client cap
      ai_service.py                  # intent detection + context-building for "Ask AI"
      arena.py                       # blind two-model comparisons, votes, ratings, number check
      providers/                     # base.py (shared prompt), demo, gemini, anthropic, openai-compatible
      rate_limiter.py                # in-memory daily AI limit + short-lived answer cache
    data/sample_*_data.csv           # the six bundled, synthetic demo datasets
  tests/                             # pytest: ingest, cleaning, quality, validation, API, concurrency, persistence
  scripts/
    generate_sample_data.py          # regenerates the Sales demo
    generate_demo_datasets.py        # regenerates the other five (inventory, procurement, ...)
```

## Local Development

### Frontend

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173
npm test             # Vitest: the analytics engine, the demo logic, and the landing page clicked through in jsdom
```

### Backend

No database required. Uploads are kept in `backend/.orbit-data` (git-ignored; see `DATASET_DIR`).

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

uvicorn app.main:app --reload --port 8000
```

Run the tests with `pip install -r requirements-dev.txt && pytest`.

Point the frontend at it with `VITE_API_BASE_URL` (defaults to `/api`, proxied to `localhost:8000` in dev — see `frontend/vite.config.js`).

To regenerate the bundled demo datasets:

```bash
python scripts/generate_sample_data.py          # Sales
python scripts/generate_demo_datasets.py       # Inventory, Procurement, Receivables, Workforce, Manufacturing
```

### Environment variables

**Backend** (`backend/.env`, see `backend/.env.example`):

| Variable | Default | Purpose |
|---|---|---|
| `AI_MODE` | `demo` | `demo` (free, deterministic) or `live` (calls `AI_PROVIDER`) |
| `AI_PROVIDER` | `gemini` | live mode's provider: `gemini`, `anthropic` or `openai` (any OpenAI-compatible server) |
| `AI_MODEL` | — | live mode's model id; required for `anthropic` and `openai`, Gemini falls back to `GEMINI_MODEL` |
| `GEMINI_API_KEY` | — | required for `AI_MODE=live` with the default provider |
| `ARENA_MODELS` | — | arena contestants, `provider:model[=Label]`, comma-separated (see Model arena) |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `OPENAI_BASE_URL` | — | keys for arena contestants from those providers |
| `AI_DAILY_LIMIT` | `5` | "Ask Your Data" questions per client per day |
| `AI_MAX_PROMPT_LENGTH` | `300` | max question length |
| `AI_REQUEST_TIMEOUT_SECONDS` | `15` | timeout for the AI provider call |
| `CORS_ALLOWED_ORIGINS` | localhost | comma-separated allowed frontend origins |
| `MAX_UPLOAD_MB` | `25` | largest accepted upload |
| `MAX_ROWS` / `MAX_CELLS` | `300000` / `4000000` | rows (and rows × columns) analysed; anything beyond is reported, not hidden |
| `MAX_DASHBOARD_ROWS` | `60000` | lines sent to the browser; above this the rows are summarised (exact), or sampled if they can't be |
| `MAX_CONCURRENT_ANALYSES` | `2` | analyses running at once (use `1` on a 512 MB instance) |
| `MAX_QUEUED_ANALYSES` / `MAX_ANALYSES_PER_CLIENT` | `8` / `2` | how many may wait, and how many one visitor may run |
| `DATASET_CACHE_MB` / `DATASET_TTL_SECONDS` | `160` / `1800` | memory budget and idle lifetime of parsed uploads (`0` MB disables the cache) |
| `DATASET_DIR` / `DATASET_DISK_MB` | `backend/.orbit-data` / `512` | where uploaded files are kept, and the disk budget (`0` MB keeps nothing on disk) |
| `DATASET_RETENTION_SECONDS` / `DATASET_MAX_AGE_SECONDS` | `86400` / `604800` | a stored file is deleted after this long unused / at this age regardless |
| `DATASET_SWEEP_SECONDS` | `300` | how often expired and crash-orphaned files are removed |
| `CLIENT_IP_HEADER` | — | a header the platform sets to the client address, overwriting the caller's (Render: `True-Client-IP`); preferred over `X-Forwarded-For` |
| `TRUSTED_PROXY_HOPS` | `1` | reverse proxies in front of the API; the client address is read this many entries from the right of `X-Forwarded-For` (`0` = ignore the header) |
| `ENVIRONMENT` | `development` | `production` turns the API docs off |
| `LOG_LEVEL` | `INFO` | application log level |
| `BRAND_NAME` | `Orbit` | change once, the API identity follows |

**Frontend** (`frontend/.env`, optional):

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `/api` | backend base URL |
| `VITE_BRAND_NAME` | `Orbit` | change once, the whole site follows (see `src/config/brand.js`) |
| `VITE_DISABLE_INTRO` | unset | set to `true` to skip the opening loader |

Never commit `.env`. Only `.env.example` files are tracked.

## Deployment (free tier, $0/month)

Two services, both with permanent free tiers and no credit card: **Render** (FastAPI, via the [`render.yaml`](render.yaml) blueprint in this repo) and **Vercel** (frontend, via [`frontend/vercel.json`](frontend/vercel.json) for SPA routing). No database needed.

1. **Backend — [render.com](https://render.com)**
   New → Blueprint → connect this repo. Render reads `render.yaml` and configures the service automatically. `GEMINI_API_KEY` and `CORS_ALLOWED_ORIGINS` are left out of the blueprint on purpose — set them in the dashboard (Gemini's key is optional, only needed for `AI_MODE=live`; leave `CORS_ALLOWED_ORIGINS` blank for now, come back after step 2).

   Deploy, then note the resulting URL (`https://orbit-api-xxxx.onrender.com`).

2. **Frontend — [vercel.com](https://vercel.com)**
   New Project → import this repo → set **Root Directory** to `frontend`. Add an environment variable `VITE_API_BASE_URL` = `https://orbit-api-xxxx.onrender.com/api` (your Render URL from step 1, with `/api` appended). Deploy, then note the resulting URL.

3. **Close the loop** — back in Render, set `CORS_ALLOWED_ORIGINS` to your Vercel URL from step 2 and save (triggers a redeploy).

4. **Keep the backend warm (optional but recommended)** — Render's free tier sleeps after 15 minutes idle, giving the first visitor after a quiet spell a 30-60s wait. This repo includes [`.github/workflows/keep-alive.yml`](.github/workflows/keep-alive.yml), which pings `/health` every 10 minutes. Add a repository secret named `BACKEND_HEALTH_URL` (Settings → Secrets and variables → Actions) set to `https://orbit-api-xxxx.onrender.com/health` and it starts working immediately — no code change needed. (GitHub Actions minutes are unlimited on public repos.)

> **Already have a Neon Postgres database from an earlier version of this project?** It's no longer used — this build has no database dependency. You can delete the `DATABASE_URL` environment variable from your Render service, and delete or pause the Neon project, with no effect on the site.

## Demo Mode / Live AI Mode

- **`AI_MODE=demo`** (default): the analysis engine (KPIs, charts, insights) is always real, computed from the actual uploaded data. "Ask Your Data" answers are phrased with a deterministic template instead of calling an external model. No API key needed.
- **`AI_MODE=live`**: the same computed numbers are handed to a model to phrase more naturally — Gemini's free tier by default, or Claude / any OpenAI-compatible server with `AI_PROVIDER` and `AI_MODEL`. If that call fails for any reason (quota, network, invalid key), it transparently falls back to the demo template rather than breaking the response.

This is why the live site can sit on a free-tier host indefinitely without an AI bill.

## Security & abuse safeguards

- Server-side only API keys — never exposed to the frontend, never called directly from the browser.
- Per-client daily AI question limit (`AI_DAILY_LIMIT`), plus a general per-IP request-rate limiter.
- The client address comes from a header the platform itself sets (`CLIENT_IP_HEADER`) or from the `X-Forwarded-For` entry written by the proxy in front of the API (`TRUSTED_PROXY_HOPS`), never from the part of that header a caller can forge. Rate-limit records of clients that have gone quiet are swept away.
- Visitors can delete their upload at once (**Remove file** in the dashboard, `POST /api/data/forget`) instead of waiting for it to expire.
- The interactive API docs are off when `ENVIRONMENT=production`.
- Uploaded files are capped (`MAX_UPLOAD_MB`, 25 MB by default) and validated by extension and content before parsing; unreadable or empty files return a clear error instead of a crash.
- Uploads sit behind a random 192-bit id and expire: out of memory after inactivity, off disk after 24 hours unused or 7 days at most. On disk only the hash of the id is recorded, and a file that fails its checksum is deleted, not served. `DATASET_DISK_MB=0` keeps nothing on disk.
- A concurrency gate bounds how many analyses run and queue, per server and per visitor.
- Maximum prompt/response length and request timeout on every AI call.
- Short-lived answer cache, keyed by the specific dataset's content hash plus the question — so repeated questions don't re-invoke the AI provider, and a cached answer for one file is never served for a different one.
- The AI layer only ever explains numbers `data_analysis_service.py` already computed with pandas — it never computes or invents a number itself.
- CORS allowlist, request body size limit, and a generic error response for unhandled exceptions (real errors are logged server-side, never shown to the user). Every response carries an `X-Request-ID`; an unexpected failure shows the visitor that id as a reference, and the server log line carries the same one.

## Tech stack

React · Vite · Tailwind CSS · Recharts · Framer Motion · FastAPI · Python/Pandas · Gemini API

## License

MIT

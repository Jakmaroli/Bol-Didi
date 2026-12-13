# Bol Didi (बोल दीदी)

[![CI](https://github.com/Jakmaroli/Bol-Didi/actions/workflows/ci.yml/badge.svg)](https://github.com/Jakmaroli/Bol-Didi/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**Speak the visit, skip the typing.** A voice-first record keeper for India's anganwadi workers,
in seven Indian languages.

**[▶ Live demo](https://bol-didi.onrender.com/app)** &nbsp;·&nbsp; it's on a free host, so the first
open after a quiet spell takes a few seconds to wake. &nbsp;·&nbsp; _Demo video: add link here._

<p>
  <img src="frontend/shots/confirm.png" alt="Read-back and confirm screen" width="32%">
  <img src="frontend/shots/missing.png" alt="A missing field asks to be re-spoken" width="32%">
  <img src="frontend/shots/supervisor.png" alt="Supervisor centre view" width="32%">
</p>

Theme: **Healthcare access**. Built for *India Runs on Voice* (Scaler x Wispr Flow), Round 2.

## The problem

About 14 lakh anganwadi workers track the growth and vaccines of young children. A peer-reviewed
time study found they spend about 64 minutes a day on record-keeping. They type many fields into
the Poshan Tracker app, often in English and on their own phones, then copy the same facts into
paper registers that supervisors audit.

## What Bol Didi does

One core flow, end to end, by voice, in the worker's own language:

1. **Speak.** She taps one button and says the visit the way she talks:
   *"Sunita ki beti Priya, 18 mahine, 7.2 kilo, BCG aur OPV ho gayi, Pentavalent baaki hai."*
2. **Transcribe.** Sarvam Saaras v4 transcribes it in `codemix` mode with a medical keyterm list
   (BCG, OPV, Pentavalent, MUAC…), so English terms survive inside Hindi, Kannada or Tamil speech.
3. **Extract.** An LLM fills a fixed 8-field record. Anything not said stays empty, never guessed.
4. **Read back.** Sarvam Bulbul speaks the record in her language: *"…क्या यह सही है?"* / *"…ಇದು ಸರಿಯೇ?"*
5. **Confirm.** She taps **yes** to save, or **say again**.
6. **Register.** Visits export as CSV and print as the monthly register supervisors already audit.

```mermaid
flowchart LR
    A["Phone<br/>(installable PWA)"] -->|"POST /api/visits<br/>(audio)"| B["FastAPI"]
    B --> C["Sarvam Saaras v4<br/>speech-to-text (codemix)"]
    C --> D["LLM extraction<br/>JSON mode, temp 0"]
    D --> E["Checks<br/>required + sane ranges"]
    E --> F["Sarvam Bulbul<br/>spoken read-back"]
    F --> A
    A -->|"POST .../confirm<br/>(yes)"| G["Database<br/>SQLite / Turso"]
    G --> H["CSV + monthly register"]
```

### Around the core flow

| Feature | How it works |
| --- | --- |
| **7 languages** | Hindi, Kannada, Tamil, Telugu, Marathi, Bengali, English. Screens, spoken prompts, read-back, speech recognition and the printed register all follow the user's language. One tap to switch. |
| **Login** | Mobile number + 4-digit PIN (no SMS provider, so no key needed). PINs are salted and hashed (PBKDF2); 5 wrong PINs lock the number for 5 minutes. Sessions are HttpOnly cookies. |
| **Roles** | A **worker** records, sees and corrects only her own visits. A **supervisor** sees her centre: visits this month, workers active this week, and a **vaccines-due list** of children whose latest visit still has a vaccine pending, filterable by worker, plus one centre register. |
| **Recording** | A live level meter shows the phone hearing her; if the input stays silent for 3 s she is told, in her language, to speak closer. A soft tone and a short vibration mark start and stop. |
| **Choosing a language by ear** | Each language button has a speaker that says that language's "speak" word, for a worker who can't read the script. |
| **Correcting a saved visit** | Tap it in the list, tap **edit**, fix a row; the same checks apply as on the first save. |
| **Works offline** | An installable web app: the page, words and styles are cached, so `/app` opens with no signal. Recordings wait on the phone and send when signal returns. A failed upload is told apart from no signal: a server error keeps the clip and offers **try again**, rather than pretending it was queued. |
| **Data that lasts** | Visits go to a local SQLite file for development and CI, or to [Turso](https://turso.tech) (hosted libSQL) in production, chosen by env vars — so a free host wiping its disk on restart doesn't lose saved visits. Once a visit is confirmed, its audio clip is deleted from disk. |
| **Wakes the host** | Free hosts sleep when idle. The page pings `/api/health` on load and, if a request is slow, shows a small "Waking up the server…" banner in her language instead of a blank screen. |
| **Larger text** | An **A+** button scales the app to 115%, remembered on the phone. |
| **Landing page** | `/` shows a tilting phone that plays a visit in any of the 7 languages, real screenshots of the app, and **Try the demo**, which opens the app signed in as the demo worker in the chosen language. On a laptop, `/app` sits in a phone frame with a guide panel beside it. |

### When things go wrong

| Situation | What Bol Didi does |
| --- | --- |
| Noisy or unclear audio | Keeps the clip, says "your voice was not clear…" in her language, asks her to speak again |
| A required field is missing (child's name, weight) | Row turns red, asks for **only that field**, merges it in; **yes** stays locked |
| An impossible number (96 kilo for a 2-year-old) | Range check flags it and reads it back; **yes** stays locked until it is fixed |
| Mixed language and English | `codemix` transcription plus keyterms; "बीसीजी", "ಬಿಸಿಜಿ" and "BCG" map to one vaccine |
| No signal | Recording saved on the phone, sent automatically when signal returns, then waits for her review |
| Any field still wrong | She taps the row and fixes it by keyboard |

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Plain HTML, CSS and JS; installable PWA with a service worker and an IndexedDB offline queue |
| Backend | FastAPI + Uvicorn, Python 3.12 |
| Database | SQLite locally; Turso (libSQL) when `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` are set |
| Speech-to-text | Sarvam Saaras v4, `codemix` mode with medical keyterms |
| Extraction | Sarvam `sarvam-105b-conversations` (any OpenAI-compatible model can be set in `.env`) |
| Text-to-speech | Sarvam Bulbul v3 |
| CI | GitHub Actions on every push and pull request to `main`: pytest on SQLite and on the Turso path, the Playwright browser test, and a Docker build with a demo visit |
| Hosting | Render (`render.yaml`), or Docker (`Dockerfile`, `docker-compose.yml`) |

## Run it (no keys needed)

```bash
git clone https://github.com/Jakmaroli/Bol-Didi.git
cd Bol-Didi
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --port 8000
```

Or with Docker: `docker compose up --build`, then open http://localhost:8000. It reads `.env` if there
is one (no key means demo mode) and keeps saved visits in a named volume.

Open http://localhost:8000 for the landing page, or http://localhost:8000/app for the app.
One tap into the demo: http://localhost:8000/app?demo=worker-hi (or `worker-kn`, `worker-ta`, … or `supervisor`).

With no API key the app runs in **demo mode** and nothing leaves your machine. Each worker's
recordings cycle through three sample visits in her language: a complete visit, one with the
**weight missing**, and one with a **misheard weight**. Together they show every recovery path. The
read-back uses the phone's built-in voice.

**Demo accounts** (one tap on the login screen, or type them):

| Who | Mobile | PIN | Language |
| --- | --- | --- | --- |
| Worker | 9000000001 | 1234 | Hindi |
| Worker | 9000000002 | 1234 | Kannada |
| Supervisor | 9000000003 | 1234 | English |

All three are in "Demo Centre, Mysuru". Sign up with any other number to create a real account.

### With real speech

```bash
cp .env.example .env      # put your Sarvam key in SARVAM_API_KEY
uvicorn backend.app.main:app --port 8000
```

`GET /api/health` shows `"mock": false` when the key is loaded. One Sarvam key runs speech-to-text,
extraction and text-to-speech. Extraction can point at any OpenAI-compatible model through `.env`.

### Tests

```bash
pip install pytest
python -m pytest backend/tests   # demo mode, no key, no browser
```

The tests check that pages and offline files are served, that all 7 languages have the same text
keys, and the demo cycle, editing, who can see what, PIN lockout, demo-language isolation, rate-limit
spoofing, input validation, centre matching and audio cleanup on confirm. Sarvam's speech-to-text,
extraction and text-to-speech are tested against a mocked API (success, 4xx, 5xx, timeout).
GitHub Actions runs them on every push and pull request to `main`, once on SQLite and once on the
Turso (libSQL) path. Tests run against a temporary data folder (`DATA_DIR`), never `data/`.

```bash
npm ci && npx playwright install chromium
npx playwright test    # starts the API in demo mode; set PYTHON if your interpreter isn't "python"
```

The browser test opens `/app` in Chromium with a fake microphone, signs in as the demo worker,
records, checks the read-back is shown and spoken, taps yes, and finds the visit in the list.
CI runs it, and also builds the Docker image and runs a demo visit through the container.

**On a phone** the page must be HTTPS, or the browser blocks the microphone. Deploy it (below), or
tunnel it: `npx localtunnel --port 8000`.

## API

Every route in `app.routes` (sessions are an HttpOnly cookie). Everything else under `/` is a static
file from `frontend/` (the landing page, `i18n.json`, icons), and FastAPI serves its own docs at `/docs`.

**Auth**

| Method | Path | Access | What it does |
| --- | --- | --- | --- |
| `POST` | `/api/signup` | Public; 5 per hour per IP; a supervisor needs the invite code | Create an account and start a session |
| `POST` | `/api/login` | Public; 20 per 15 min per IP; 5 wrong PINs lock the number for 5 min | Log in with mobile number + PIN |
| `POST` | `/api/demo-login` | Public, only while `SEED_DEMO` is on (404 otherwise) | One-tap login to a demo account |
| `POST` | `/api/logout` | Public | End the session and clear the cookie |
| `GET` | `/api/me` | Logged in (`?soft=1` answers `{"user": null}` instead of 401) | The current user |
| `PATCH` | `/api/me` | Logged in | Change language (a demo account keeps it on the session only) |

**Visits**

| Method | Path | Access | What it does |
| --- | --- | --- | --- |
| `POST` | `/api/visits` | Worker; 40 per hour | Upload a voice note; returns the record, issues and read-back |
| `POST` | `/api/visits/{vid}/field` | Worker, own visit; 40 per hour | Re-speak one field and merge it in |
| `POST` | `/api/visits/{vid}/confirm` | Worker, own visit | Save the visit (422 if a required field is missing or out of range) |
| `PATCH` | `/api/visits/{vid}` | Worker, own visit | Correct a saved visit (same checks as confirm) |
| `DELETE` | `/api/visits/{vid}` | Logged in, own unconfirmed draft only | Discard a draft and its audio |
| `GET` | `/api/visits` | Logged in: a worker gets her own, a supervisor her centre's | Confirmed visits |

**Supervisor**

| Method | Path | Access | What it does |
| --- | --- | --- | --- |
| `GET` | `/api/team` | Supervisor | Workers in her centre, monthly counts, vaccines-due list |
| `GET` | `/api/export.csv` | Logged in: own visits for a worker, the centre for a supervisor | Confirmed visits as CSV |
| `GET` | `/register` | Logged in: own visits for a worker, the centre for a supervisor | Printable register for this month |

**Pages**

| Method | Path | Access | What it does |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Public | Health check: mock mode, demo login, languages, models |
| `GET` | `/app` | Public | The app (app.html) |
| `GET` | `/manifest.webmanifest` | Public | PWA manifest |
| `GET` | `/sw.js` | Public | Service worker (never cached) |

## Deploy (live link)

**Render (API + app).** **New → Blueprint → this repo** (`render.yaml` is included); a `Dockerfile`
is also included. Leave `SARVAM_API_KEY` unset for a public demo that can't spend credit, or set it
for real speech. Set `SEED_DEMO=0` for any real deployment, which removes the demo accounts and
one-tap demo login. Check `GET /api/health` on the live link: `"mock": false` means the key is set.

**Turso (data that survives a free restart).** Render's free disk is wiped on every sleep, restart
and redeploy, which would erase a local SQLite file. Create a database on [Turso](https://turso.tech)
(free, no card) and set `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` in Render's Environment tab (both
are `sync: false` in `render.yaml`, so they're never committed). With them set, visits are written to
Turso; with them unset, the app falls back to the local SQLite file, so local runs and CI need no account.

**Keep it awake.** A free service sleeps after ~15 min idle and takes ~a minute to wake. A free job on
[cron-job.org](https://cron-job.org) that opens `/api/health` every ~10 minutes keeps it responsive
(Render's 750 free hours/month cover one always-on service).

**Vercel: config included, not deployed yet.** `vercel.json` serves `frontend/` as static files and
rewrites `/api/*`, `/register` and FastAPI's docs to the Render URL, so the browser would see one site
and the login cookie would keep working. It has not been deployed or tested on Vercel.

## How it is built

```
backend/
  server.py                 FastAPI app: auth, visits, supervisor view, pages, Sarvam calls, checks
  requirements.txt
  tests/                    pytest suite, no key and no browser
  app/                      a layered restructure in progress; not used by the commands above yet
frontend/
  index.html                landing page: 3D phone demo in 7 languages, links to /app
  app.html                  the app: language → login → record → confirm → visits / supervisor view
  i18n.json                 every word in 7 languages, shared by server, app and landing
  sw.js, manifest, icons    PWA shell for offline use
render.yaml, Dockerfile     deploy config
vercel.json                 static frontend on Vercel (included, not deployed yet)

phone browser                                backend/server.py (FastAPI + SQLite/Turso)
  record (MediaRecorder) ──POST /api/visits──▶ Sarvam Saaras v4  → transcript (worker's language)
  offline queue (IndexedDB)                    LLM (JSON mode)   → 8-field record → required + range checks
  confirm screen ◀── record + read-back ─────── Sarvam Bulbul v3  → read-back audio in her language
  "yes" ──POST /api/visits/{id}/confirm──────▶ visits (per worker) → /api/export.csv, /register
  login ──POST /api/login (phone + PIN)──────▶ users, sessions; /api/team for supervisors
```

- `backend/server.py`, block **DOMAIN**: fields, vaccine list, keyterms, extraction prompt, checks and the
  read-back builder. This block is the only anganwadi-specific backend code.
- `backend/server.py`, block **ENGINE**: `stt()`, `extract()`, `tts()`, reusable for any voice form.
- `frontend/i18n.json`: add a language by adding one block. Sarvam's speech-to-text covers 22 Indian
  languages, and its text-to-speech covers 11.

## Honest limits

- **Poshan Tracker:** it has no public API for writing data. Bol Didi exports CSV and prints a
  register; direct entry needs a state ICDS partnership.
- **Testing:** tested in demo mode in a phone-size browser (every flow, both roles, several
  languages, offline), and against a stand-in server that checks every request matches Sarvam's
  documented API. Accuracy on real field recordings is not yet measured.
- **Translations:** written for this prototype and need review by native speakers before field use.
- **PIN login:** a 4-digit PIN with lockout suits a shared, low-literacy setting. A real deployment
  would add SMS verification at sign-up and an admin who approves supervisors.
- **Nutrition status:** stored only if the worker says it; the app does not calculate it.
- **Offline fonts:** the app shell is cached, but font files are cached only once the phone has shown them online; until then text falls back to the phone's own font.
- **Start/stop tones:** a browser can't read the phone's silent switch, so the tones follow the media volume.
- **Validation ranges:** sanity checks for misheard numbers, not official ICDS limits.

## Built by voice

Most of the instructions behind this project were dictated with Wispr Flow.

## License

MIT

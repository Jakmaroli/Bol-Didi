<p align="center">
  <img src="docs/logo.svg" alt="Bol Didi logo" width="96">
</p>

<h1 align="center">Bol Didi — Voice-first health records</h1>

<p align="center">
  <b>Speak the visit, skip the typing: child-health records for India's anganwadi workers, by voice, in seven Indian languages.</b>
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12"></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI"></a>
  <a href="https://www.sarvam.ai/"><img src="https://img.shields.io/badge/Sarvam_AI-speech_%2B_LLM-C2255C" alt="Sarvam AI"></a>
  <a href="https://turso.tech/"><img src="https://img.shields.io/badge/SQLite%20%2F%20Turso-003B57?logo=sqlite&logoColor=white" alt="SQLite / Turso"></a>
  <a href="https://web.dev/explore/progressive-web-apps"><img src="https://img.shields.io/badge/PWA-works_offline-5A0FC8?logo=pwa&logoColor=white" alt="PWA"></a>
  <a href="https://github.com/Jakmaroli/Bol-Didi/actions/workflows/ci.yml"><img src="https://github.com/Jakmaroli/Bol-Didi/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0B6B57" alt="MIT License"></a>
</p>

<p align="center">
  <a href="https://bol-didi.onrender.com/app"><img src="https://img.shields.io/badge/Live_Demo-Open_the_app-C2255C?style=for-the-badge" alt="Live Demo"></a>
</p>

## 🌐 Live deployment

| What | Link |
| --- | --- |
| App | https://bol-didi.onrender.com/app |
| Landing page | https://bol-didi.onrender.com/ |
| API docs | https://bol-didi.onrender.com/docs |
| Health check | https://bol-didi.onrender.com/api/health |

It runs on Render's free tier, so the first open after a quiet spell can take a few seconds while the
server wakes; the app shows a "Waking up the server…" banner meanwhile.

## 🎬 Demo

🎬 **Demo video:** _coming soon_

<p>
  <img src="frontend/shots/confirm.png" alt="Read-back and confirm screen" width="32%">
  <img src="frontend/shots/missing.png" alt="A missing field asks to be re-spoken" width="32%">
  <img src="frontend/shots/supervisor.png" alt="Supervisor centre view" width="32%">
</p>

## The problem

About 14 lakh anganwadi workers track the growth and vaccines of young children, and a peer-reviewed
time study found they spend about 64 minutes a day on record-keeping. They type many fields into the
Poshan Tracker app, often in English, then copy the same facts into paper registers that supervisors audit.

## ✨ Features

One core flow, by voice, in the worker's own language: she taps one button and says the visit the way
she talks (*"Sunita ki beti Priya, 18 mahine, 7.2 kilo, BCG aur OPV ho gayi, Pentavalent baaki hai"*),
hears it read back, and taps **yes**.

| Category | Feature | How it works |
| --- | --- | --- |
| **Voice** | Speech-to-text | Sarvam Saaras v4 in `codemix` mode with a medical keyterm list, so English terms (BCG, OPV, MUAC…) survive inside Hindi, Kannada or Tamil speech |
| | Extraction | An LLM fills a fixed 8-field record; anything not said stays empty, never guessed |
| | Read-back | Sarvam Bulbul speaks the record in her language (*"…क्या यह सही है?"*), or the phone's own voice in demo mode |
| | Recording aids | A live level meter, a "speak closer" hint after 3 s of silence, start and stop tones |
| **Languages** | 7 languages | Hindi, Kannada, Tamil, Telugu, Marathi, Bengali, English: screens, prompts, read-back, speech recognition and the printed register |
| | Choosing by ear | Each language button speaks that language's "speak" word, for a worker who can't read the script |
| **Checks** | Required fields and ranges | Child's name and weight are required; misheard numbers (72 kg for 7.2) are flagged, and **yes** stays locked until fixed |
| | Fix one field | Re-speak only the missing or wrong field, or tap the row and type it |
| **Roles** | Worker | Records, sees and corrects only her own visits |
| | Supervisor | Her centre's visits this month, workers active this week, a vaccines-due list, and one centre register |
| **Records** | Register and CSV | A printable monthly register (Print → Save as PDF) and a CSV export |
| **Accounts** | Phone + PIN | No SMS provider needed; PINs hashed with PBKDF2, 5 wrong PINs lock the number for 5 minutes, sessions in HttpOnly cookies |
| **Offline** | Installable PWA | The app shell is cached, so `/app` opens with no signal; recordings wait in IndexedDB and send when signal returns |
| **Data** | SQLite or Turso | A local SQLite file, or Turso (hosted libSQL) in production so a free host's wiped disk loses nothing; audio is deleted once a visit is confirmed |
| **Demo** | No key needed | With no Sarvam key, each worker's recordings cycle through three sample visits that show every recovery path |

### When things go wrong

| Situation | What Bol Didi does |
| --- | --- |
| Noisy or unclear audio | Keeps the clip, says "your voice was not clear…" in her language, asks her to speak again |
| A required field is missing (child's name, weight) | Row turns red, asks for **only that field**, merges it in; **yes** stays locked |
| An impossible number (96 kilo for a 2-year-old) | Range check flags it and reads it back; **yes** stays locked until it is fixed |
| Mixed language and English | `codemix` transcription plus keyterms; "बीसीजी", "ಬಿಸಿಜಿ" and "BCG" map to one vaccine |
| No signal | Recording saved on the phone, sent automatically when signal returns, then waits for her review |
| The server errors on upload | The clip is kept and she is offered **try again**, rather than told it was queued |
| Any field still wrong | She taps the row and fixes it by keyboard |

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph Client["📱 Client: installable PWA"]
        MR["MediaRecorder<br/>webm/opus or mp4"]
        UI["app.html + i18n.json<br/>7 languages"]
        Q["IndexedDB<br/>offline queue"]
        SW["Service worker<br/>offline shell"]
    end
    subgraph API["⚙️ API: FastAPI (backend/app)"]
        R["routers<br/>auth · visits · supervisor · pages"]
        SEC["core<br/>PIN, sessions, lockout, rate limits"]
        DOM["services/domain<br/>normalise · validate · read-back"]
        REP["repositories<br/>all SQL"]
    end
    subgraph AI["🧠 Sarvam AI"]
        STT["Saaras v4<br/>speech-to-text"]
        LLM["sarvam-105b<br/>extraction"]
        TTS["Bulbul v3<br/>text-to-speech"]
    end
    subgraph Data["💾 Data"]
        SQ["SQLite<br/>local and CI"]
        TU["Turso (libSQL)<br/>production"]
    end
    subgraph Infra["🚀 Infra"]
        GH["GitHub Actions<br/>pytest · Playwright · Docker"]
        RE["Render<br/>live app and API"]
        DC["Docker Compose<br/>local"]
        VE["Vercel<br/>config only, not deployed"]
    end
    MR --> UI
    UI -- "POST /api/visits" --> R
    Q -. "when signal returns" .-> R
    SW -.- UI
    R --> SEC
    R --> DOM
    R --> STT
    R --> LLM
    R --> TTS
    R --> REP
    REP --> SQ
    REP --> TU

    style Client fill:#FCE4EE,stroke:#C2255C,color:#0E0C10
    style API fill:#F7F3F5,stroke:#0E0C10,color:#0E0C10
    style AI fill:#E6F4EF,stroke:#7FC8B2,color:#0E0C10
    style Data fill:#E3F0EC,stroke:#0B6B57,color:#0E0C10
    style Infra fill:#FBEFE6,stroke:#8A3500,color:#0E0C10
```

## 🛠️ Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Plain HTML, CSS and JS; installable PWA with a service worker and an IndexedDB offline queue |
| Backend | FastAPI + Uvicorn, Python 3.12, Pydantic request models |
| Database | SQLite locally; Turso (libSQL) when `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` are set; numbered SQL migrations |
| Speech-to-text | Sarvam Saaras v4, `codemix` mode with medical keyterms |
| Extraction | Sarvam `sarvam-105b-conversations` (any OpenAI-compatible model can be set in `.env`) |
| Text-to-speech | Sarvam Bulbul v3 |
| Tests | pytest (API, mocked Sarvam), Playwright (Chromium with a fake microphone) |
| CI | GitHub Actions on every push and pull request to `main`: pytest on SQLite and on the Turso path, the Playwright test, and a Docker build with a demo visit |
| Hosting | Render (`render.yaml`), or Docker (`Dockerfile`, `docker-compose.yml`) |

## 📚 API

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

## 🚀 Getting started

**With Docker** (no keys needed):

```bash
git clone https://github.com/Jakmaroli/Bol-Didi.git
cd Bol-Didi
docker compose up --build
```

Then open http://localhost:8000. Compose reads `.env` if there is one and keeps saved visits in a named volume.

**Without Docker:**

```bash
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --port 8000
```

Open http://localhost:8000 for the landing page or http://localhost:8000/app for the app. One tap into
the demo: http://localhost:8000/app?demo=worker-hi (or `worker-kn`, `worker-ta`, … or `supervisor`).

With no API key the app runs in **demo mode** and nothing leaves your machine. Each worker's recordings
cycle through three sample visits in her language: a complete visit, one with the **weight missing**,
and one with a **misheard weight**. The read-back uses the phone's built-in voice.

**Demo accounts** (one tap on the login screen, or type them), all in "Demo Centre, Mysuru":

| Who | Mobile | PIN | Language |
| --- | --- | --- | --- |
| Worker | 9000000001 | 1234 | Hindi |
| Worker | 9000000002 | 1234 | Kannada |
| Supervisor | 9000000003 | 1234 | English |

**Real speech:** copy `.env.example` to `.env` and put your Sarvam key in `SARVAM_API_KEY`, then start
the app the same way. `GET /api/health` shows `"mock": false` once the key is loaded. One Sarvam key runs
speech-to-text, extraction and text-to-speech.

**On a phone** the page must be HTTPS, or the browser blocks the microphone: use the live link, deploy
it, or tunnel it with `npx localtunnel --port 8000`.

### Deploy

- **Render:** **New → Blueprint → this repo** (`render.yaml`). Leave `SARVAM_API_KEY` unset for a public
  demo that can't spend credit; set `SEED_DEMO=0` for a real deployment, which removes the demo accounts.
- **Turso:** Render's free disk is wiped on every restart. Set `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN`
  in Render's Environment tab (`sync: false` in `render.yaml`, so they're never committed) and visits go
  to Turso. Migrations run on start-up and are recorded in a `schema_migrations` table.
- **Keep it awake:** a free [cron-job.org](https://cron-job.org) job that opens `/api/health` every ~10 minutes.
- **Vercel:** `vercel.json` (static `frontend/`, with `/api/*` and `/register` rewritten to Render) is
  included but not deployed or tested yet.

## 🧪 Tests

```bash
pip install pytest
python -m pytest backend/tests          # API tests: demo mode, no key, no browser

npm ci && npx playwright install chromium
npx playwright test                     # browser test; set PYTHON if your interpreter isn't "python"
```

- **pytest** (`backend/tests/`): pages and offline files are served; all 7 languages have the same text
  keys; the demo cycle, re-speaking a field, confirming and correcting; who can see and change what;
  PIN lockout, rate limits (including a spoofed `X-Forwarded-For`), input validation and centre matching;
  audio deleted on confirm; and Sarvam's speech-to-text, extraction and text-to-speech against a mocked API
  (success, 4xx, 5xx, timeout), including the full non-demo recording pipeline. Tests use a temporary data
  folder (`DATA_DIR`), never `data/`.
- **Playwright** (`frontend/e2e/`): opens `/app` in Chromium with a fake microphone, signs in as the demo
  worker, records, checks the read-back is shown and spoken, taps yes, and finds the visit in the list.
- **CI** runs pytest twice (SQLite and the Turso/libSQL path), the Playwright test, and
  `docker compose up --build` with a demo visit through the container.

<details>
<summary>Project layout</summary>

```
backend/
  app/
    main.py          creates the app, includes the routers, serves frontend/
    core/            config (env settings), security (PIN, sessions, lockout), rate_limit
    db/              client (SQLite or Turso), migrate.py, migrations/NNN_*.sql
    repositories/    all SQL: users, sessions, visits
    schemas/         request bodies
    services/        domain (fields, vaccines, checks, read-back), sarvam (stt, extract, tts)
    routers/         auth, visits, supervisor, pages
  server.py          two-line shim so `uvicorn backend.server:app` still works
  tests/             pytest
frontend/
  index.html         landing page: a phone demo in 7 languages
  app.html           the app: language → login → record → confirm → visits / supervisor view
  i18n.json          every word in 7 languages, shared by server, app and landing
  sw.js, manifest    PWA shell for offline use
  e2e/               Playwright test
```

`services/domain.py` is the only anganwadi-specific backend code; `services/sarvam.py` is reusable for
any voice form. Add a language by adding one block to `frontend/i18n.json`.

</details>

## Honest limits

- **Poshan Tracker:** it has no public API for writing data. Bol Didi exports CSV and prints a
  register; direct entry needs a state ICDS partnership.
- **Accuracy:** tested in demo mode and against a mocked Sarvam API; accuracy on real field recordings
  is not yet measured.
- **Translations:** written for this prototype and need review by native speakers before field use.
- **PIN login:** a 4-digit PIN with lockout suits a shared, low-literacy setting. A real deployment
  would add SMS verification at sign-up and an admin who approves supervisors.
- **Nutrition status:** stored only if the worker says it; the app does not calculate it.
- **Offline fonts:** font files are cached only once the phone has shown them online; until then text
  falls back to the phone's own font.
- **Start/stop tones:** a browser can't read the phone's silent switch, so the tones follow the media volume.
- **Validation ranges:** sanity checks for misheard numbers, not official ICDS limits.

Most of the instructions behind this project were dictated with Wispr Flow.

Built for *India Runs on Voice* (Scaler x Wispr Flow), Round 2, on the theme **Healthcare access**.

## License

[MIT](LICENSE)

---

<p align="center">Built by <a href="https://github.com/Jakmaroli">Janaki</a></p>

# Bol Didi (बोल दीदी)

**Speak the visit, skip the typing.** A voice-first record keeper for India's anganwadi workers,
in seven Indian languages.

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

### Around the core flow

| Feature | How it works |
| --- | --- |
| **7 languages** | Hindi, Kannada, Tamil, Telugu, Marathi, Bengali, English. Screens, spoken prompts, read-back, speech recognition and the printed register all follow the user's language. One tap to switch. |
| **Login** | Mobile number + 4-digit PIN (no SMS provider, so no key needed). PINs are salted and hashed (PBKDF2); 5 wrong PINs lock the number for 5 minutes. Sessions are HttpOnly cookies. |
| **Roles** | A **worker** records and sees only her own visits. A **supervisor** sees every worker in her centre: visits this month, last visit, recent records, one centre register. |
| **Landing page** | `/` is a 3D showcase: a tilting phone that plays a visit in any of the 7 languages. `/app` is the app. |

### When things go wrong

| Situation | What Bol Didi does |
| --- | --- |
| Noisy or unclear audio | Keeps the clip, says "your voice was not clear…" in her language, asks her to speak again |
| A required field is missing (child's name, weight) | Row turns red, asks for **only that field**, merges it in; **yes** stays locked |
| An impossible number (96 kilo for a 2-year-old) | Range check flags it and reads it back; **yes** stays locked until it is fixed |
| Mixed language and English | `codemix` transcription plus keyterms; "बीसीजी", "ಬಿಸಿಜಿ" and "BCG" map to one vaccine |
| No signal | Recording saved on the phone, sent automatically when signal returns, then waits for her review |
| Any field still wrong | She taps the row and fixes it by keyboard |

## Run it (no keys needed)

```bash
git clone https://github.com/Jakmaroli/bol-didi.git
cd bol-didi
pip install -r requirements.txt
uvicorn server:app --port 8000
```

Open http://localhost:8000 for the landing page, or http://localhost:8000/app for the app.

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
uvicorn server:app --port 8000
```

`GET /api/health` shows `"mock": false` when the key is loaded. One Sarvam key runs speech-to-text,
extraction and text-to-speech. Extraction can point at any OpenAI-compatible model through `.env`.

**On a phone** the page must be HTTPS, or the browser blocks the microphone. Deploy it (below), or
tunnel it: `npx localtunnel --port 8000`.

## Deploy (live link)

On Render: **New → Blueprint → this repo** (`render.yaml` is included). Leave `SARVAM_API_KEY`
unset for a public demo that can't spend credit. A `Dockerfile` is also included. Set `SEED_DEMO=0`
for any real deployment, which removes the demo accounts and one-tap demo login.

## How it is built

```
/      landing page (static/index.html)    3D phone demo in 7 languages, links to /app
/app   the app (static/app.html)           language → login → record → confirm → visits / supervisor view
       static/i18n.json                    every word in 7 languages, shared by server, app and landing

phone browser                                server.py (FastAPI + SQLite)
  record (MediaRecorder) ──POST /api/visits──▶ Sarvam Saaras v4  → transcript (worker's language)
  offline queue (IndexedDB)                    LLM (JSON mode)   → 8-field record → required + range checks
  confirm screen ◀── record + read-back ─────── Sarvam Bulbul v3  → read-back audio in her language
  "yes" ──POST /api/visits/{id}/confirm──────▶ visits (per worker) → /api/export.csv, /register
  login ──POST /api/login (phone + PIN)──────▶ users, sessions; /api/team for supervisors
```

- `server.py`, block **DOMAIN**: fields, vaccine list, keyterms, extraction prompt, checks and the
  read-back builder. This block is the only anganwadi-specific backend code.
- `server.py`, block **ENGINE**: `stt()`, `extract()`, `tts()`, reusable for any voice form.
- `static/i18n.json`: add a language by adding one block. Sarvam's speech-to-text covers 22 Indian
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
- **Validation ranges:** sanity checks for misheard numbers, not official ICDS limits.

## Built by voice

The prompts, commits and this submission were dictated with Wispr Flow.

## License

MIT

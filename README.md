# Bol Didi (बोल दीदी)

**Speak the visit, skip the typing.** A voice-first record keeper for India's anganwadi workers.

Theme: **Healthcare access**. Built for *India Runs on Voice* (Scaler x Wispr Flow), Round 2.

## The problem

About 14 lakh anganwadi workers track the growth and vaccines of young children. A peer-reviewed
time study found they spend about 64 minutes a day on record-keeping. They type many fields into
the Poshan Tracker app, often in English and on their own phones, then copy the same facts into
paper registers that supervisors audit.

## What Bol Didi does

One core flow, end to end, by voice:

1. **Speak.** The worker taps one button and says the visit in her own mix of Hindi and English:
   *"Sunita ki beti Priya, 18 mahine, 7.2 kilo, BCG aur OPV ho gayi, Pentavalent baaki hai."*
2. **Transcribe.** Sarvam Saaras v4 transcribes it in `codemix` mode, with a keyterm list
   (BCG, OPV, Pentavalent, MUAC…) so medical terms survive accents.
3. **Extract.** An LLM fills a fixed 8-field record. Anything not said stays empty, never guessed.
4. **Read back.** Sarvam Bulbul speaks the record in Hindi: *"…क्या यह सही है?"*
5. **Confirm.** She taps **हाँ** to save, or **फिर से बोलें** to say it again.
6. **Register.** Saved visits export as CSV and print as a monthly register for the supervisor.

### When things go wrong

| Situation | What Bol Didi does |
| --- | --- |
| Noisy or unclear audio | Keeps the clip, says "आपकी आवाज़ साफ़ नहीं आई…", asks her to speak again |
| A required field is missing (child's name, weight) | Turns the row red, asks for **only that field**, merges the answer in; "हाँ" stays locked until it is filled |
| A misheard number (72 kilo for 7.2) | Range check flags it, reads the number back, asks her to say it again |
| Hindi mixed with English | `codemix` transcription plus keyterms; "बीसीजी" and "BCG" map to the same vaccine |
| No signal | Recording is saved on the phone and sent automatically when signal returns; the visit then waits for her review |
| Any field still wrong | She taps the row and fixes it by keyboard |

## Run it (no keys needed)

```bash
git clone https://github.com/Jakmaroli/bol-didi.git
cd bol-didi
pip install -r requirements.txt
uvicorn server:app --port 8000
```

Open http://localhost:8000.

With no API key the app starts in **demo mode**. Nothing leaves your machine. Each recording
returns one of three sample visits in turn: a complete visit, one with the **weight missing**,
and one with a **misheard weight** (72 kilo). Together they show every recovery path. The
read-back uses the browser's built-in Hindi voice.

### With real speech

```bash
cp .env.example .env      # then put your Sarvam key in SARVAM_API_KEY
uvicorn server:app --port 8000
```

`GET /api/health` shows `"mock": false` when the key is loaded. One Sarvam key runs speech-to-text,
extraction and text-to-speech. Extraction can point at any OpenAI-compatible model through `.env`.

**On a phone** the page must be served over HTTPS, or the browser blocks the microphone. Deploy it
(below), or tunnel it: `npx localtunnel --port 8000`.

## Deploy (live link)

Any host that runs a Python web service works. On Render: **New → Blueprint → this repo**.
`render.yaml` is included. Add `SARVAM_API_KEY` as an environment variable, or leave it out to
serve demo mode. There is also a `Dockerfile`.

## How it is built

```
phone browser (static/index.html)             server.py (FastAPI)
  record (MediaRecorder) ──POST /api/visits──▶ Sarvam Saaras v4  → transcript
  offline queue (IndexedDB)                    LLM (JSON mode)   → 8-field record → range/required checks
  confirm screen ◀── record + Hindi read-back ─ Sarvam Bulbul v3  → read-back audio
  "हाँ" ──POST /confirm──────────────────────▶ SQLite  → /api/export.csv, /register (printable)
```

- `server.py`, block **DOMAIN**: fields, vaccine list, keyterms, extraction prompt, checks and the
  read-back sentence. This block is the only anganwadi-specific backend code.
- `server.py`, block **ENGINE**: `stt()`, `extract()`, `tts()`, reusable for any voice form.
- `static/index.html`: four screens, recorder, offline queue, drafts. No build step.

## Honest limits

- **Poshan Tracker:** it has no public API for writing data. Bol Didi exports CSV and prints a
  register; direct entry needs a state ICDS partnership.
- **Testing:** tested in demo mode, and against a stand-in server that checks every request matches
  Sarvam's documented API. Accuracy on real field recordings and on dialects beyond Hindi is not yet
  measured.
- **Nutrition status:** stored only if the worker says it; the app does not calculate it.
- **Validation ranges:** sanity checks for misheard numbers, not official ICDS limits.
- **Scope:** one device, no login.

## Built by voice

The prompts, commits and this submission were dictated with Wispr Flow.

## License

MIT

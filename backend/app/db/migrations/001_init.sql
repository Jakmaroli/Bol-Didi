CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, phone TEXT UNIQUE NOT NULL,
    pin_hash TEXT NOT NULL, salt TEXT NOT NULL, role TEXT NOT NULL, centre TEXT NOT NULL,
    centre_key TEXT NOT NULL, lang TEXT NOT NULL, demo INTEGER DEFAULT 0, created REAL,
    failed INTEGER DEFAULT 0, locked_until REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS visits (
    id TEXT PRIMARY KEY, created REAL, recorded_at REAL, status TEXT,
    transcript TEXT, record TEXT, audio_file TEXT, user_id INTEGER);

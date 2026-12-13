-- A demo visitor's language choice lives on her session, not on the shared demo account.
ALTER TABLE sessions ADD COLUMN lang TEXT;

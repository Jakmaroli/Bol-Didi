-- user_id: databases made before login existed have none. session_token keeps demo visitors apart.
ALTER TABLE visits ADD COLUMN user_id INTEGER;
ALTER TABLE visits ADD COLUMN session_token TEXT;

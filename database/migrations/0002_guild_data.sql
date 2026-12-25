-- Per-server configuration, see guild_settings.py for the known keys.
CREATE TABLE guild_settings (
  guild_id INTEGER NOT NULL,
  key TEXT NOT NULL,
  value TEXT NOT NULL,
  PRIMARY KEY (guild_id, key)
);

CREATE TABLE klopf_leaderboard (
  guild_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  correct_times INTEGER NOT NULL DEFAULT 0,
  wrong_times INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE self_roles (
  guild_id INTEGER NOT NULL,
  role_id INTEGER NOT NULL,
  PRIMARY KEY (guild_id, role_id)
);

-- youtube_channel is what the user subscribed to (channel ID or @handle),
-- youtube_id the resolved channel ID. last_published is NULL until the feed has
-- been read once, and '' if the channel had no videos back then.
CREATE TABLE youtube_subscriptions (
  guild_id INTEGER NOT NULL,
  youtube_channel TEXT NOT NULL,
  youtube_id TEXT,
  channel_id INTEGER NOT NULL,
  role_id INTEGER NOT NULL,
  last_video_id TEXT,
  last_published TEXT,
  PRIMARY KEY (guild_id, youtube_channel)
);

CREATE TABLE birthdays (
  guild_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  month INTEGER NOT NULL,
  day INTEGER NOT NULL,
  last_announced_year INTEGER,
  PRIMARY KEY (guild_id, user_id)
);

-- Remembers which legacy JSON files were imported already.
CREATE TABLE json_imports (
  source TEXT PRIMARY KEY,
  imported_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE experience (
  guild_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  job_id INTEGER NOT NULL,
  experience INTEGER DEFAULT 0,
  PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE jobs(
  job_id INTEGER NOT NULL,
  job_name TEXT,
  job_description TEXT,
  PRIMARY KEY (job_id)
);

CREATE TABLE user_jobs (
  guild_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  job_id INTEGER NOT NULL,
  job_position INTEGER NOT NULL,
  worked_today BOOLEAN,
  PRIMARY KEY (guild_id, user_id, job_id)
);

-- These IDs used to be hardcoded. Carry them over once so the original server
-- keeps working; from here on they are changed with /settings.
INSERT INTO guild_settings (guild_id, key, value) VALUES
  (746337211074478190, 'join_role', '746355774409670657'),
  (746337211074478190, 'klopf_role', '778977339660697630'),
  (746337211074478190, 'klopf_done_role', '1225212871462355034'),
  (746337211074478190, 'klopf_channel', '778976736296566814');

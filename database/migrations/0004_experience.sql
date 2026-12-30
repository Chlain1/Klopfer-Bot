CREATE TABLE IF NOT EXISTS experience (
  guild_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  job_id INTEGER NOT NULL,
  experience INTEGER DEFAULT 0,
  PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS jobs(
  job_id INTEGER NOT NULL,
  job_name TEXT,
  job_description TEXT,
  PRIMARY KEY (job_id)
);

CREATE TABLE IF NOT EXISTS user_jobs (
  guild_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  job_id INTEGER NOT NULL,
  job_position INTEGER NOT NULL,
  worked_today BOOLEAN,
  PRIMARY KEY (guild_id, user_id, job_id)
);

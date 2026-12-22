CREATE TABLE IF NOT EXISTS users (
 id SERIAL PRIMARY KEY, username VARCHAR(32) UNIQUE NOT NULL, password_hash TEXT NOT NULL,
 role TEXT NOT NULL DEFAULT 'player' CHECK(role IN ('player','admin','viewer')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS games (
 id UUID PRIMARY KEY, user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 bot_elo INT NOT NULL CHECK(bot_elo IN (500,1000,1500,2000,2500)),
 fen TEXT NOT NULL, moves TEXT[] NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'ongoing',
 result TEXT, started_at TIMESTAMPTZ NOT NULL DEFAULT now(), finished_at TIMESTAMPTZ,
 version INT NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS games_owner ON games(user_id,started_at DESC);
CREATE TABLE IF NOT EXISTS speedrun_progress (
 user_id INT REFERENCES users(id) ON DELETE CASCADE, bot_elo INT NOT NULL,
 best_time_ms BIGINT NOT NULL, completed_at TIMESTAMPTZ NOT NULL,
 PRIMARY KEY(user_id,bot_elo)
);
CREATE TABLE IF NOT EXISTS outbox (
 id UUID PRIMARY KEY, event JSONB NOT NULL, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS processed_events (
 id UUID PRIMARY KEY, event JSONB NOT NULL, processed_at TIMESTAMPTZ DEFAULT now()
);

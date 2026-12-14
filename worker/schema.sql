-- One operator per D1 database. Integer units of USD 0.00000001.
CREATE TABLE IF NOT EXISTS grants (
  token_hash TEXT NOT NULL,
  project TEXT NOT NULL,
  PRIMARY KEY(token_hash, project)
);
CREATE TABLE IF NOT EXISTS budgets (
  period TEXT PRIMARY KEY,
  cap INTEGER NOT NULL CHECK (cap > 0)
);
CREATE TABLE IF NOT EXISTS rounds (
  project TEXT NOT NULL,
  review_id TEXT NOT NULL,
  round INTEGER NOT NULL CHECK (round IN (1,2)),
  role TEXT NOT NULL,
  model TEXT NOT NULL,
  digest TEXT NOT NULL,
  ceiling INTEGER NOT NULL CHECK (ceiling > 0),
  reserve INTEGER NOT NULL CHECK (reserve > 0),
  period TEXT NOT NULL REFERENCES budgets(period),
  owner TEXT NOT NULL,
  actual INTEGER CHECK (actual IS NULL OR actual >= 0),
  outcome TEXT,
  settled TEXT,
  decisions TEXT NOT NULL DEFAULT '[]',
  created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(project,review_id,round)
);
CREATE TABLE IF NOT EXISTS review_notes (
  project TEXT NOT NULL,
  id TEXT NOT NULL,
  body TEXT NOT NULL,
  created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(project,id)
);
CREATE INDEX IF NOT EXISTS period_index ON rounds(period);
CREATE INDEX IF NOT EXISTS unresolved ON rounds(project,digest) WHERE actual IS NULL;
CREATE TABLE IF NOT EXISTS memory_grants (
  token_hash TEXT NOT NULL,
  project TEXT NOT NULL,
  PRIMARY KEY(token_hash, project)
);
CREATE TABLE IF NOT EXISTS collections (
  project TEXT NOT NULL,
  digest TEXT NOT NULL,
  bytes INTEGER NOT NULL,
  cases_json TEXT NOT NULL,
  created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(project,digest)
);

CREATE TABLE IF NOT EXISTS grants (
  token_hash TEXT NOT NULL,
  project TEXT NOT NULL,
  PRIMARY KEY(token_hash, project)
);
CREATE TABLE IF NOT EXISTS bank_readers (token_hash TEXT PRIMARY KEY);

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
CREATE TABLE IF NOT EXISTS bank_version (
  id INTEGER PRIMARY KEY CHECK(id=1),
  version TEXT NOT NULL
);
INSERT OR IGNORE INTO bank_version VALUES (1, hex(randomblob(16)));
CREATE TRIGGER IF NOT EXISTS bank_insert AFTER INSERT ON review_notes BEGIN
  UPDATE bank_version SET version=hex(randomblob(16));
END;
CREATE TRIGGER IF NOT EXISTS bank_update AFTER UPDATE ON review_notes BEGIN
  UPDATE bank_version SET version=hex(randomblob(16));
END;
CREATE TRIGGER IF NOT EXISTS bank_delete AFTER DELETE ON review_notes BEGIN
  UPDATE bank_version SET version=hex(randomblob(16));
END;
CREATE INDEX IF NOT EXISTS period_index ON rounds(period);
CREATE INDEX IF NOT EXISTS unresolved ON rounds(project,digest) WHERE actual IS NULL;

CREATE VIEW IF NOT EXISTS project_activity_7d AS
WITH work AS (
  SELECT project, count(DISTINCT owner) AS clients,
    count(outcome) FILTER (WHERE round=1 AND role='develop') AS delegations,
    count(outcome) FILTER (WHERE round=1 AND role<>'develop') AS reviews,
    count(outcome) FILTER (WHERE round=2) AS verifications,
    sum(actual IS NOT NULL AND outcome IS NULL) AS incomplete,
    sum(actual IS NULL) AS pending, total(actual)/1e8 AS spent_usd,
    total(reserve) FILTER (WHERE actual IS NULL)/1e8 AS held_usd
  FROM rounds WHERE created>=datetime('now','-7 days') GROUP BY project
), first_sync AS (
  SELECT project, json_extract(body,'$.summary') AS tag, min(created) AS uploaded
  FROM review_notes
  WHERE json_array_length(body,'$.lessons')=1
  GROUP BY project, tag
), learned AS (
  SELECT project, count(*) AS verified_uploads FROM first_sync
  WHERE uploaded>=datetime('now','-7 days')
    AND tag GLOB 'infertrim/verified/????????????????'
    AND substr(tag,20) NOT GLOB '*[^0-9a-f]*'
  GROUP BY project
), projects AS (
  SELECT project FROM grants UNION SELECT project FROM work UNION SELECT project FROM learned
)
SELECT project, coalesce(clients,0) AS clients, coalesce(delegations,0) AS delegations,
  coalesce(reviews,0) AS reviews, coalesce(verifications,0) AS verifications,
  coalesce(incomplete,0) AS incomplete, coalesce(pending,0) AS pending,
  coalesce(spent_usd,0) AS spent_usd, coalesce(held_usd,0) AS held_usd,
  coalesce(verified_uploads,0) AS verified_uploads
FROM projects LEFT JOIN work USING(project) LEFT JOIN learned USING(project);
CREATE TABLE IF NOT EXISTS memory_grants (
  token_hash TEXT NOT NULL,
  project TEXT NOT NULL,
  PRIMARY KEY(token_hash, project)
);
CREATE TABLE IF NOT EXISTS lesson_sets (
  project TEXT NOT NULL,
  digest TEXT NOT NULL,
  source TEXT NOT NULL,
  body TEXT NOT NULL,
  PRIMARY KEY(project,digest),
  UNIQUE(project,source)
);

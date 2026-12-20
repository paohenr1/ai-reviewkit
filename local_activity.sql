-- Read-only supplement to D1. Run once per device against its existing history.sqlite3.
WITH events AS (
  SELECT project, sum(kind='proposed') AS proposals, sum(kind='rejected') AS rejections,
         sum(kind='recall') AS recalls, sum(kind='included') AS inclusions
  FROM memory_events WHERE created >= datetime('now','-7 days') GROUP BY project
), ratings AS (
  SELECT project, sum(outcome='useful') AS useful, sum(outcome='ignored') AS ignored,
         sum(outcome='missed') AS missed, sum(outcome IS NULL) AS unrated
  FROM recall_results WHERE lesson_id > 0 AND created >= datetime('now','-7 days')
  GROUP BY project
)
SELECT project, coalesce(proposals,0) proposals, coalesce(rejections,0) rejections,
       coalesce(recalls,0) recalls, coalesce(inclusions,0) inclusions,
       coalesce(useful,0) useful, coalesce(ignored,0) ignored,
       coalesce(missed,0) missed, coalesce(unrated,0) unrated
FROM (SELECT project FROM events UNION SELECT project FROM ratings)
LEFT JOIN events USING(project) LEFT JOIN ratings USING(project)
ORDER BY project;

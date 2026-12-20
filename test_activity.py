import json
from pathlib import Path
import sqlite3
import unittest


class Activity(unittest.TestCase):
    def test_combined_ledger(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        schema = Path(__file__).with_name("worker").joinpath("schema.sql").read_text()
        db.executescript(schema)
        db.executescript(schema)
        db.execute("INSERT INTO grants VALUES('client','quiet')")
        for i, (owner, role, n, actual, result) in enumerate([
            ("one", "develop", 1, 10, "{}"), ("two", "code", 1, 20, "{}"),
            ("two", "code", 2, 30, "{}"), ("one", "develop", 1, None, None),
            ("one", "develop", 1, 5, None), ("three", "code", 1, 90, "{}")
        ]):
            db.execute("""INSERT INTO rounds(project,review_id,round,role,model,digest,ceiling,
                reserve,period,owner,actual,outcome,created)
                VALUES('app',?,?,?,'m','d',100,100,'p',?,?,?,datetime('now',?))""",
                (str(i), n, role, owner, actual, result, '-8 days' if i == 5 else '0 days'))
        for i, tag in enumerate(["verified/0123456789abcdef", "verified/0123456789abcdef",
                                 "retired/0123456789abcdef", "verified/0123456789abcdef/2",
                                 "verified/zzzzzzzzzzzzzzzz", "verified/aaaaaaaaaaaaaaaa"]):
            body = json.dumps(dict(summary="reviewkit/" + tag, lessons=["rule"]))
            db.execute("INSERT INTO review_notes VALUES('app',?,?,datetime('now',?))",
                       (str(i), body, '-8 days' if i == 5 else '0 days'))
        self.assertEqual(db.execute("SELECT * FROM project_activity_7d ORDER BY project").fetchall(),
                         [("app", 2, 1, 1, 1, 1, 1, 65/1e8, 100/1e8, 1),
                          ("quiet", 0, 0, 0, 0, 0, 0, 0, 0, 0)])

from pathlib import Path
import tempfile
import unittest

import review
from transfer_pilot import approve, pool, setup


class TransferTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = review.db_open(Path(folder.name))
        self.addCleanup(self.db.close)
        setup(self.db)
        self.db.executemany("INSERT INTO members VALUES(?)", [("source",), ("reader",)])

    def verify(self, text, domain="engineering"):
        proposal = review.propose(self.db, "source", domain, text)
        return review.feedback(self.db, "source", proposal["id"], "verified",
                               "Only the source sees this observation.")["lesson"]

    def test_visible_payload_contains_only_approved_text(self):
        text = "Compare hashes when timestamps can repeat."
        number = self.verify(text)
        self.verify("Private engineering rule.")
        review.propose(self.db, "source", "engineering", "Unconfirmed guess.")
        approve(self.db, self.verify("Finance rule.", "finance"))
        self.assertEqual(pool(self.db, "reader"), [])
        approve(self.db, number)
        approve(self.db, number)
        self.assertEqual(pool(self.db, "reader"), [text])
        self.assertEqual(pool(self.db, "outsider"), [])
        self.assertEqual(review.project_lessons(self.db, "reader"), [])
        self.assertEqual(self.db.execute("SELECT count(*) FROM lessons WHERE project='reader'").fetchone(), (0,))
        self.db.execute("DELETE FROM members WHERE project='source'")
        self.assertEqual(pool(self.db, "reader"), [])

    def test_revocation_retirement_and_edits(self):
        number = self.verify("Check the effective configuration.")
        approve(self.db, number)
        self.assertTrue(pool(self.db, "reader"))
        self.db.execute("DELETE FROM approved")
        self.assertEqual(pool(self.db, "reader"), [])
        approve(self.db, number)
        self.db.execute("UPDATE lessons SET retired=CURRENT_TIMESTAMP")
        self.assertEqual(pool(self.db, "reader"), [])
        self.db.execute("UPDATE lessons SET retired=NULL, text='Unapproved edit.'")
        self.assertEqual(pool(self.db, "reader"), [])

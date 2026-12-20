import unittest


class RetrievalTest(unittest.TestCase):
    def test_retrieval_fallback_and_abstention(self):
        from retrieval_pilot import search
        bank = ["audit export format", "draft recovery"]
        index = {bank[0]: [1,0], bank[1]: [0,1],
                 "audit export": [0,1], "unsaved work": [0,1], "weather": [-1,0]}
        self.assertEqual(search(bank, "audit export", {"local":index}),
                         dict(keyword=0, local=1, hybrid_local=0))
        self.assertEqual(search(bank, "unsaved work", {"local":index}),
                         dict(keyword=None, local=1, hybrid_local=1))
        self.assertEqual(search(bank, "weather", {"local":index}),
                         dict(keyword=None, local=None, hybrid_local=None))

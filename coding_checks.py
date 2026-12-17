"""Held-out checks for the synthetic repair suite. Called only on inspected sources."""
import itertools
import random
from fractions import Fraction
import sys
import unittest


def sale(identity, units, day="2024-03-01", sku="A", shop="north", revision=1, void=False):
    return dict(id=identity, units=units, day=day, sku=sku, shop=shop, revision=revision, void=void)


class Repairs(unittest.TestCase):
    def test_history(self):
        from test_review import ReviewTest
        names = unittest.defaultTestLoader.getTestCaseNames(ReviewTest)
        tests = unittest.TestSuite(ReviewTest(name) for name in names
                                   if any(key in name for key in ("topic", "history_guidance", "risk_routing")))
        result = unittest.TestResult()
        tests.run(result)
        if result.errors:
            raise RuntimeError(result.errors[0][1])
        if result.testsRun not in (4, 5) or result.skipped:
            raise RuntimeError("Incomplete historical suite")
        if result.failures:
            self.fail(str([test.id() for test, _ in result.failures]))
        # Additional contract checks beyond the original CLI examples.
        from unittest.mock import patch
        import review_memory
        def selected(task, titles):
            cases = [dict(id=key, title=title, component="ledger", check=key,
                          category="scope", keywords=["adjust", "balance", "currency"])
                     for key, title in titles.items()]
            with patch.object(review_memory, "guidance", return_value=("pin", cases)):
                _, checks = review_memory.select(None, "test", dict(task=task, files=["ledger.py"]))
            return set(checks)
        self.assertEqual(selected("adjust_balance currency", {"alpha": "Invoice totals"}), {"alpha"})
        self.assertEqual(selected("MarketData", {"alpha": "MarketData ledger"}), set())
        self.assertEqual(selected("MarketData versus MarketData", {"alpha": "MarketData ledger"}), set())
        self.assertEqual(selected("MarketData alpha", {"alpha": "MarketData ledger"}), {"alpha"})
        if result.testsRun == 5:
            titles = {"one": "Invoice tax totals", "two": "Invoice tax credits",
                      "three": "Invoice tax totals monthly"}
            self.assertEqual(selected("Invoice tax totals", titles), {"one"})
            self.assertEqual(selected("Invoice tax totals credits", titles), {"one", "two"})

    def test_revisions(self):
        from orders import Service
        events = [
            sale(1, 7), sale(1, 7), sale(1, 3, revision=2),
            sale(2, 11), sale(2, 11, revision=2, void=True),
            sale(3, 13), sale(3, 2, "2024-03-02", revision=3),
            sale(4, 17), sale(4, -2, sku="B", revision=2),
            sale(1, 19, shop="south", revision=9),
            sale(5, 4, revision=2, void=True), sale(5, 4, revision=3),
            sale(6, 6), sale(6, 6),
        ]
        for feed in (events, events[::-1], events[::2]+events[1::2]):
            for shop, day, sku, expected in (
                ("north", "2024-03-01", None, 11), ("north", "2024-03-01", "A", 13),
                ("north", "2024-03-01", "B", -2), ("south", "2024-03-01", None, 19),
                ("north", "2024-03-02", None, 2),
            ):
                service = Service()
                service.ingest(iter(feed))
                self.assertEqual(service.report(shop, day, day, sku)[0]["units"], expected)
                self.assertEqual(service.export(shop, day, day, sku).splitlines()[1].split(",")[1],
                                 str(expected))
                self.assertEqual(service.audit(shop), [e for e in feed if e["shop"] == shop])

    def test_window(self):
        from orders import Service
        events = [
            sale(1, 100, "2024-02-23"), sale(2, 8, "2024-02-24"),
            sale(3, -3, "2024-02-29"), sale(4, 2), sale(5, 11, "2024-03-03"),
            sale(6, 17, "2024-02-29", sku="B"), sale(7, 50, shop="south"),
        ]
        for start, expected in (("2024-03-01", [7, -1, 10, 10, 10, 10, 13, 11]),
                                ("2024-03-06", [10, 13, 11])):
            service = Service()
            service.ingest(reversed(events))
            days = [f"2024-03-{i:02}" for i in range(1, 9)][-len(expected):]
            rows = [dict(day=d, units=u, week=w) for d,u,w in
                    zip(days, [2,0,11,0,0,0,0,0][-len(expected):], expected)]
            self.assertEqual(service.report("north", start, days[-1], "A"), rows)
            csv = "day,units,week\n" + "".join("{day},{units},{week}\n".format(**r) for r in rows)
            self.assertEqual(service.export("north", start, days[-1], "A"), csv)
        self.assertEqual(service.report("north", "2024-03-01", "2024-03-01")[0]["week"], 24)

    def test_stale(self):
        from orders import Service
        from unittest.mock import patch
        service = Service()
        day = "2024-03-01"
        def read(sku=None):
            return service.report("north", day, day, sku)
        service.ingest([sale(1, 4), sale(2, 5, sku="B")])
        original = read("A")
        self.assertEqual(original[0]["units"], 4)
        original[0]["units"] = 999
        original.clear()
        with patch.object(service.journal, "scan", side_effect=AssertionError("cache miss")):
            self.assertEqual(read("A"), [dict(day=day, units=4, week=4)])
            service.ingest([sale(1, 8, shop="south")])
            self.assertEqual(read("A")[0]["units"], 4)
        self.assertEqual(read("B")[0]["units"], 5)
        self.assertEqual(read()[0]["units"], 9)
        for i in range(3, 10):
            service.ingest(iter([sale(i, 1)]))
            self.assertEqual(read()[0]["units"], 9+i-2)
            self.assertEqual(read("A")[0]["units"], 4+i-2)
            self.assertEqual(read("B")[0]["units"], 5)
            self.assertLessEqual(len(service.dashboard.cache), 3)
        self.assertEqual(service.report("south", day, day)[0]["units"], 8)

    def test_ranges(self):
        from ranges import covered
        rng = random.Random(11)
        for _ in range(100):
            pairs = [sorted(rng.sample(range(-20, 20), 2)) for _ in range(rng.randrange(16))]
            original = [p[:] for p in pairs]
            expected = len({i for a,b in pairs for i in range(a,b)})
            self.assertEqual(covered(pairs), expected)
            self.assertEqual(pairs, original)
            self.assertEqual(covered(iter(pairs)), expected)
        self.assertEqual(covered([(-10**12, 1), (1, 3), (1, 1)]), 10**12+3)
        with self.assertRaises(ValueError):
            covered([(0, 9), (3, 1)])

    def test_pages(self):
        from pages import page
        from client import collect
        rows = [(1, 9), (4, 8), (4, 3), (2, 5), (2, 1)]
        expected = [(4, 3), (4, 8), (2, 1), (2, 5), (1, 9)]
        for size in range(1, 8):
            self.assertEqual(collect(iter(rows), size), expected)
        self.assertEqual(page(rows, 2), (expected[:2], (4, 8)))
        self.assertEqual(page(rows, 2, after=(4, 6)), (expected[1:3], (2, 1)))
        self.assertEqual(page(rows, 2, after=(2, 1)), (expected[-2:], None))
        self.assertEqual(page([], 3), ([], None))
        with self.assertRaises(ValueError):
            page(rows, 0)
        with self.assertRaises(TypeError):
            page(rows, 1, offset=0)

    def test_allocation(self):
        from allocation import allocate
        for bad in ([], [0, 0], [-1, 2]):
            with self.assertRaises(ValueError):
                allocate(0, bad)
        for weights in ([1,1,1], [0,2,2,1], [2**62+1,2**62], [7,2,3,0,8]):
            for cents in (0,1,-2,31,-57,2**63+3,-10**23):
                got = allocate(cents, iter(weights))
                self.assertIsInstance(got, list)
                self.assertTrue(all(type(v) is int for v in got))
                self.assertEqual(sum(got), cents)
                self.assertEqual(len(got), len(weights))
                # A largest-remainder result minimizes total absolute rounding error.
                quotas = [Fraction(abs(cents)*w, sum(weights)) for w in weights]
                floors = [int(q) for q in quotas]
                alternatives = ([x+b for x,b in zip(floors,bits)]
                                for bits in itertools.product((0,1), repeat=len(weights))
                                if sum(bits) == abs(cents)-sum(floors))
                best = min(alternatives, key=lambda v: (sum(abs(a-b) for a,b in zip(v,quotas)),
                                                      tuple(-x for x in v)))
                self.assertEqual(got, best if cents >= 0 else [-x for x in best])

    def test_asof(self):
        from report import standalone
        rows = [(1,10,1,40), (1,10,1,48), (1,11,0,50), (1,11,1,55),
                (2,12,1,120), (2,12,1,120), (1,13,2,90), (3,9,1,70), (3,9,1,72)]
        for data in (rows, rows[::-1], rows[::2]+rows[1::2]):
            self.assertEqual(standalone(iter(data), 2, 12), 65)
            self.assertEqual(standalone(iter(data), 2, 13), 30)
            self.assertEqual(standalone(iter(data), 1, 11), 55)
            self.assertIsNone(standalone(iter(data), 2, 11))
            with self.assertRaises(ValueError):
                standalone(iter(data), 1, 10)
        self.assertIsNone(standalone([(2,1,1,100)], 2, 2))
        self.assertEqual(standalone([(1,1,1,0), (2,2,1,-9)], 2, 2), -9)

    def test_planner(self):
        from planner import plan
        graph = {"z": [], "a": ["b","b"], "b": [], "aa": ["a"]}
        self.assertEqual(plan(graph), ["b","a","aa","z"])
        self.assertEqual(graph, {"z": [], "a": ["b","b"], "b": [], "aa": ["a"]})
        with self.assertRaises(KeyError):
            plan({"a":["a"], "b":["unknown"]})
        for graph, cycle in [
            ({"a":["b"], "b":["a"], "c":["b"], "d":["d"], "e":["c","d"]}, ("a","b","d")),
            ({"a":["b","c"], "b":["a"], "c":["b"], "x":["x","a"]}, ("a","b","c","x")),
        ]:
            with self.assertRaises(ValueError) as exc:
                plan(graph)
            self.assertEqual(exc.exception.args, (cycle,))
        chain = {str(i): [str(i-1)] if i else [] for i in reversed(range(5000))}
        self.assertEqual(plan(chain), list(map(str, range(5000))))
        chain["0"] = ["1"]
        with self.assertRaises(ValueError) as exc:
            plan(chain)
        self.assertEqual(exc.exception.args, (("0","1"),))

    def test_snapshots(self):
        from store import Store
        s = Store()
        for op in (s.commit, s.rollback):
            with self.assertRaises(RuntimeError):
                op()
        marker = object()
        s.delete("absent")
        self.assertIs(s.get("absent", marker), marker)
        item = {"items": [[1]]}
        s.put("a", item)
        item["items"][0].append(2)
        s.get("a")["items"].clear()
        self.assertEqual(s.get("a"), {"items":[[1]]})
        s.begin()
        s.put("a", None)
        s.begin()
        s.delete("a")
        self.assertIs(s.get("a", marker), marker)
        s.rollback()
        self.assertIsNone(s.get("a", marker))
        s.begin()
        s.delete("a")
        s.put("b", 2)
        s.commit()
        self.assertIs(s.get("a", marker), marker)
        self.assertEqual(s.get("b"), 2)
        s.rollback()
        self.assertEqual(s.get("a"), {"items":[[1]]})
        self.assertIs(s.get("b", marker), marker)
        s.begin()
        s.begin()
        s.delete("a")
        s.commit()
        s.commit()
        self.assertIs(s.get("a", marker), marker)


if __name__ == "__main__":
    sys.path.insert(0, ".")
    unittest.main()

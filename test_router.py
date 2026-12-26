"""Offline checks for the standalone router."""
import io
import json
import unittest
from unittest.mock import patch

from infertrim_router import MODELS, review_route, UNIT, ScopePolicy, classify, select_model


class RouterTests(unittest.TestCase):
    @patch("urllib.request.build_opener")
    def test_lesson_choice_is_optional_but_all_answers_are_required(self, opener):
        post = opener.return_value.open
        def reply(choices):
            data = {"recommendation":{"choice":"terra","confidence":.99}}
            data.update({f"lesson_{i}":{"choice":v} for i,v in enumerate(choices)})
            return io.BytesIO(json.dumps(dict(model="jev-1.14.0", answers=data,
                                              usage=dict(input_tokens=88))).encode())
        post.side_effect = [reply(["unrelated","unrelated"]), reply(["answers"]),
                            reply(["answers","invalid"])]
        args = dict(api_key="fake", task="Fix", action="implement", lessons=["a","b"])
        self.assertIsNone(classify(**args)["lesson_index"])
        for _ in range(2):
            with self.assertRaises(ValueError):
                classify(**args)
        with self.assertRaises(ValueError):
            classify(**dict(args, lessons=["a"]*4))
        self.assertEqual(post.call_count, 3)

    def test_route_without_project(self):
        from infertrim_router import route
        result = route("Estimate a task", tokens=(1000, 100))
        self.assertEqual((result["alias"], result["model"], result["estimated_usd"]),
                         ("sol", "gpt-6.2-sol", 0.003))
        self.assertIsNone(route("No counts")["estimated_usd"])
        classify_task = lambda task: dict(recommendation="luna", confidence=.4)
        quote = route("Add a test for an empty sum", mode="intelligent", classifier=classify_task,
                      action="implement", tokens=(1000, 100))
        self.assertEqual((quote["alias"], quote["estimated_usd"]), ("luna", 0.00015))
        self.assertEqual(route("Diagnose a rounding bug", mode="intelligent", action="implement",
                               classifier=lambda _: dict(recommendation="sol", confidence=.9))["alias"], "sol")
        self.assertEqual(route("Check attribution", mode="intelligent", classifier=classify_task,
                               action="implement", review_type="financial")["alias"], "astra")
        with self.assertRaises(ValueError):
            route("Invalid", mode="intelligent", classifier=lambda _: self.fail("paid call"),
                  tokens=(-1, 0))

    def test_development_floors_do_not_downgrade(self):
        for alias in ("luna", "terra", "sol", "astra"):
            choice = dict(recommendation=alias, confidence=.9)
            ordinary = review_route(choice, action="implement")
            self.assertEqual(ordinary["reviewer"], alias)
            self.assertNotIn("effective_scope", ordinary)
            for risk in ("architecture", "scope", "units"):
                result = review_route(choice, action="investigate", history=[risk])
                self.assertEqual(result["recommendation"], alias)
                self.assertEqual(result["reviewer"], "sol" if risk == "units" and alias != "astra" else "astra")
        for choice in (dict(scope="local"), dict(recommendation="unknown"), dict(recommendation=[])):
            with self.assertRaises(ValueError):
                review_route(dict(choice, confidence=.9), action="design")

    @patch("urllib.request.build_opener")
    def test_direct_model_and_lesson_share_one_request(self, opener):
        post = opener.return_value.open
        def answer(alias):
            data = {"recommendation": {"choice":alias,"confidence":.8},
                    "lesson_0":{"choice":"answers"}}
            return io.BytesIO(json.dumps(dict(model="jev-1.14.0", answers=data,
                                              usage=dict(input_tokens=48))).encode())
        post.side_effect = [answer("terra"), answer("bounded")]
        options = dict(action="implement", api_key="fake", lessons=["Round once"])
        chosen = classify("Fix the total", **options)
        self.assertEqual((chosen["recommendation"], chosen["lesson_index"]), ("terra", 0))
        post.assert_called_once()
        questions = json.loads(post.call_args.args[0].data)["questions"]
        self.assertEqual(set(questions), {"recommendation", "lesson_0"})
        prices = questions["recommendation"]["criteria"]
        self.assertEqual({k:v.split(". ")[0] for k,v in prices.items()},
                         {"luna":"$0.1/$0.5", "terra":"$1/$5", "sol":"$2/$10", "astra":"$8/$40"})
        with self.assertRaises(ValueError):
            classify("Fix the total", **options)

    def test_fixed_and_classified_depth(self):
        self.assertEqual(select_model(), "sol")
        self.assertEqual([select_model(m) for m in ("economy", "standard", "deep")],
                         ["terra", "sol", "astra"])
        self.assertEqual([select_model("intelligent", scope=s) for s in ("lookup", "local", "bounded", "deep")],
                         ["luna", "sol", "sol", "astra"])
        policy = ScopePolicy(deep="sol")
        self.assertEqual(select_model("intelligent", scope="deep", policy=policy), "sol")
        self.assertEqual(select_model("intelligent", scope="deep"), "astra")

    def test_invalid_selection(self):
        with self.assertRaises(ValueError):
            ScopePolicy(local="unknown")
        for mode, scope in (("deep", "local"), ("intelligent", None), ("intelligent", "unknown"), ("unknown", None)):
            with self.subTest(mode=mode, scope=scope), self.assertRaises(ValueError):
                select_model(mode, scope=scope)

    def test_uncached_estimate(self):
        self.assertEqual([MODELS[m].cost_units(1000, 100) / UNIT for m in ("luna", "terra", "sol", "astra")],
                         [0.00015, 0.0015, 0.003, 0.012])
        sol = MODELS["sol"]
        self.assertEqual(sol.cost_units(272000, 0), 54_400_000)
        self.assertEqual(sol.cost_units(272001, 0), 108_800_400)
        self.assertEqual(sol.cost_units(1000, 100, long_context=True), 600_000)
        with self.assertRaises(ValueError):
            sol.cost_units(-1, 0)

    @patch("urllib.request.build_opener")
    def test_custom_classification(self, opener):
        response = {"model": "jev-1.14.0", "usage": {"input_tokens": 42},
                    "answers": {"scope": {"choice": "local", "confidence": 0.9}}}
        send = opener.return_value.open
        send.return_value = io.BytesIO(json.dumps(response).encode())
        decision = classify("Find a date", api_key="fake", instructions="Classify lookup tasks")
        body = json.loads(send.call_args.args[0].data)
        self.assertEqual(body["state"], "Find a date")
        self.assertEqual(body["questions"]["scope"]["instructions"], "Classify lookup tasks")
        self.assertEqual(select_model("intelligent", scope=decision["scope"]), "sol")

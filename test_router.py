"""Offline checks for the standalone router."""
import io
import json
import unittest
from unittest.mock import patch

from infertrim_router import MODELS, review_route, UNIT, ScopePolicy, classify, route


class RouterTests(unittest.TestCase):
    def test_each_model_can_be_quoted_and_recommended(self):
        from infertrim_router import development_question
        criteria = development_question("implement")["criteria"]
        self.assertEqual(set(criteria), set(MODELS))
        for alias, model in MODELS.items():
            with self.subTest(alias=alias):
                quote = route("Fix the sum", model=alias, tokens=(1, model.max_output_tokens))
                self.assertEqual(quote["model"], model.name)
                self.assertGreater(quote["estimated_usd"], 0)
                self.assertGreater(model.max_output_tokens, 0)
                self.assertTrue(0 <= model.cache_read_percent <= 100)
                self.assertTrue(model.capability.guidance.strip())
                self.assertIn(model.capability.guidance, criteria[alias])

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
        result = route("Estimate a task", tokens=(1000, 100))
        self.assertEqual((result["alias"], result["model"], result["estimated_usd"]),
                         ("sol", "gpt-6.2-sol", 0.003))
        self.assertIsNone(route("No counts")["estimated_usd"])
        self.assertEqual(result["selection"], "default")
        self.assertIn("No task analysis", result["reason"])
        self.assertEqual(route("Manual", model="sol")["selection"], "manual")
        classify_task = lambda task: dict(recommendation="luna", confidence=.4)
        quote = route("Add a test for an empty sum", classifier=classify_task,
                      action="implement", tokens=(1000, 100))
        self.assertEqual((quote["alias"], quote["estimated_usd"]), ("luna", 0.00015))
        self.assertEqual(route("Diagnose a rounding bug", action="implement",
                               classifier=lambda _: dict(recommendation="sol", confidence=.9))["alias"], "sol")
        self.assertEqual(route("Check attribution", classifier=classify_task,
                               action="implement", review_type="financial")["alias"], "astra")
        with self.assertRaises(ValueError):
            route("Invalid", classifier=lambda _: self.fail("paid call"),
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
        self.assertEqual({k:v.split(". ")[1] for k,v in prices.items()},
                         {"luna":"15.2%/25.2%", "terra":"53.3%/42.1%",
                          "sol":"61.5%/44.4%", "astra":"68.2%/48.4%"})
        instructions = questions["recommendation"]["instructions"]
        self.assertIn("Terminal-Bench 4.1", instructions)
        self.assertIn("FrontierCode-AA 2.0", instructions)
        with self.assertRaises(ValueError):
            classify("Fix the total", **options)

    def test_manual_model_and_conflicting_approval(self):
        quote = route("Check sum", model="terra", tokens=(1000, 100))
        self.assertEqual((quote["alias"], quote["estimated_usd"]), ("terra", 0.0015))
        with self.assertRaises(ValueError):
            route("Check sum", model="unknown")
        with self.assertRaises(ValueError):
            route("Check sum", model="sol", classifier=lambda _: self.fail("paid call"))

    def test_custom_review_policy(self):
        decision = dict(scope="deep", confidence=.9)
        self.assertEqual(review_route(decision, policy=ScopePolicy(deep="sol"))["reviewer"], "sol")
        self.assertEqual(review_route(decision)["reviewer"], "astra")
        with self.assertRaises(ValueError):
            ScopePolicy(local="unknown")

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
        self.assertEqual(review_route(decision)["reviewer"], "sol")

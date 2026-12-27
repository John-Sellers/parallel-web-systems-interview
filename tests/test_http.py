import unittest  # Offline tests for pacing and retry rules.
from unittest.mock import Mock, patch  # Fake HTTP replies and time.

import requests  # Real exception types.

from api.http import RateLimit, limiter_for, post_json, retry_delay  # Actual shared helpers.
from api.llm import ANSWER_MODEL, FRONTIER_MODEL, generate_answer  # Actual model routing.
from utils.evaluation import model_cost  # Costs must account for all HTTP attempts.


class HttpTests(unittest.TestCase):  # Keep network and waiting out of tests.
    def response(self, status: int, body: dict, headers: dict | None = None) -> Mock:  # Reply.
        response = Mock(spec=requests.Response)  # Match a normal requests response.
        response.status_code, response.headers = status, headers or {}  # Controlled metadata.
        response.json.return_value = body  # The helper reads this body once.
        response.text = "test response"  # Fallback error text.
        return response  # No network connection.

    def call(self, responses: list) -> tuple:  # Use the real retry loop with a fake rate gate.
        client = Mock(spec=requests.Session)  # Isolated HTTP session.
        client.post.side_effect = responses  # Each request gets the next reply or exception.
        trace = {}  # Inspect every HTTP attempt afterward.
        with patch("api.http.limiter_for") as factory:  # Keep this test immediate.
            factory.return_value.wait.return_value = 0.0  # No local wait.
            body = post_json(client, "https://example.test", {}, {}, 30, "test", trace)  # Call.
        return body, trace, client, factory.return_value  # Results and shared cooldown mock.

    def test_rate_limit_retry_then_success_keeps_history(self) -> None:  # Common real failure.
        busy = self.response(429, {"error": "busy"}, {"Retry-After-Ms": "1250"})  # Wait 1.25s.
        ok = self.response(200, {"results": []})  # The retry succeeds.
        with patch("api.http.uniform", return_value=0):  # Exact wait for assertions.
            body, trace, client, gate = self.call([busy, ok])  # Exercise actual HTTP loop.
        self.assertEqual(body, {"results": []})  # Preserve the successful response.
        self.assertEqual(client.post.call_count, 2)  # Only the failed step is retried.
        gate.pause.assert_called_once_with(1.25)  # Share Retry-After with other workers.
        self.assertEqual([item["status"] for item in trace["attempts"]], [429, 200])  # History.
        self.assertEqual(trace["attempts"][0]["retry_wait_seconds"], 1.25)  # Saved wait.

    def test_server_and_connection_errors_can_recover(self) -> None:  # Temporary failures.
        for failure in (requests.ConnectionError("offline"), self.response(503, {})):  # Errors.
            with self.subTest(failure=type(failure).__name__):  # Report the failing type.
                _, trace, client, _ = self.call([failure, self.response(200, {})])  # Retry once.
                self.assertEqual(client.post.call_count, 2)  # No full-question replay.
                self.assertEqual(len(trace["attempts"]), 2)  # Keep the failed request too.

    def test_retry_budget_and_permanent_errors(self) -> None:  # Do not burn credits forever.
        cases = [  # Expected HTTP-call counts for different failure types.
            (401, {}, {}, 1),  # Wrong credentials require a fix.
            (429, {"error": {"code": "insufficient_quota"}}, {}, 1),  # No credits.
            (503, {}, {"x-should-retry": "false"}, 1),  # Explicit server instruction.
            (429, {}, {"Retry-After": "61"}, 1),  # Do not retry early after a long delay.
            (429, {}, {}, 3),  # A busy service gets exactly two extra attempts.
        ]  # End failure cases.
        for status, body, headers, expected in cases:  # Each case gets a fresh client.
            with self.subTest(status=status, headers=headers, body=body):  # Identify failures.
                client = Mock(spec=requests.Session)  # No real HTTP calls.
                client.post.return_value = self.response(status, body, headers)  # Repeated error.
                trace = {}  # Saved attempt history even after failure.
                with patch("api.http.limiter_for") as factory:  # No real pacing waits.
                    factory.return_value.wait.return_value = 0.0  # Immediate fake starts.
                    with self.assertRaises(RuntimeError):  # The final failure stays visible.
                        post_json(  # Exhaust retries or stop at a permanent error.
                            client, "https://example.test", {}, {}, 30, "test", trace,  # Inputs.
                        )  # End API call.
                self.assertEqual(client.post.call_count, expected)  # The correct retry budget.
                self.assertEqual(len(trace["attempts"]), expected)  # No lost attempts.

    def test_timeout_stops_after_three_calls(self) -> None:  # Bounded network retries.
        client = Mock(spec=requests.Session)  # Fake transport.
        client.post.side_effect = requests.Timeout("slow")  # Every attempt fails.
        with patch("api.http.limiter_for") as factory:  # No actual waits.
            factory.return_value.wait.return_value = 0.0  # Immediate fake starts.
            with self.assertRaises(requests.Timeout):  # Preserve the original failure type.
                post_json(client, "https://example.test", {}, {}, 30, "test", {})  # Retry loop.
        self.assertEqual(client.post.call_count, 3)  # Initial call plus two retries.

    def test_retry_headers_dates_and_fallback(self) -> None:  # Follow supported HTTP delays.
        headers = {"retry-after-ms": "1500", "retry-after": "9"}  # Milliseconds take priority.
        self.assertEqual(retry_delay(headers, 1), 1.5)  # Follow the preferred header.
        with patch("api.http.time", return_value=0):  # A fixed epoch for HTTP-date math.
            self.assertEqual(  # RFC date form of Retry-After.
                retry_delay({"retry-after": "Thu, 01 Jan 1970 00:00:05 GMT"}, 1), 5,  # Seconds.
            )  # End date assertion.
        with patch("api.http.uniform", return_value=0):  # Ignore random jitter here.
            self.assertEqual(retry_delay({"retry-after": "bad date"}, 2), 2)  # Fallback.

    def test_pacing_uses_headers_and_shared_cooldown(self) -> None:  # Prove requests wait.
        clock = [0.0]  # A virtual monotonic clock.
        gate = RateLimit()  # Use the real lock and scheduling logic.
        gate.update({  # This account permits 100 tokens per second before the safety margin.
            "x-ratelimit-limit-requests": "600", "x-ratelimit-limit-tokens": "6000",  # Limits.
        })  # End reported limits.
        def advance(seconds: float) -> None:  # Simulate sleep without waiting in real time.
            clock[0] += seconds  # Move the virtual clock forward.
        with (  # Let the real rate gate run against a controlled clock.
            patch("api.http.monotonic", side_effect=lambda: clock[0]),  # Current time.
            patch("api.http.sleep", side_effect=advance),  # Advance instead of blocking.
        ):  # End clock patches.
            self.assertEqual(gate.wait(100), 0)  # The first request starts right away.
            self.assertGreaterEqual(gate.wait(100), 1 / 0.85)  # Respect the reserved token pace.
            gate.pause(3)  # A sibling call receives a rate-limit response.
            self.assertGreaterEqual(gate.wait(100), 3)  # Everyone shares the longer cooldown.
        self.assertIs(limiter_for("same-model"), limiter_for("same-model"))  # Shared per model.
        self.assertIsNot(limiter_for("same-model"), limiter_for("other-model"))  # Independent.

    def test_model_pairs_use_supported_settings(self) -> None:  # Actually change answer calls.
        for mode, model in (("fast", ANSWER_MODEL), ("basic", FRONTIER_MODEL)):  # Pair types.
            with self.subTest(mode=mode):  # Identify the wrong pair.
                with patch("api.llm.post_json", return_value={}) as post:  # No paid call.
                    generate_answer(Mock(), "fake-key", "Question", [], mode)  # Build request.
                payload = post.call_args.args[3]  # The real payload passed to the HTTP helper.
                self.assertEqual(payload["model"], model)  # Route by Search mode.
                expected = "medium" if mode == "basic" else "none"  # Supported reasoning.
                self.assertEqual(payload["reasoning_effort"], expected)  # Fixed within pairs.
                self.assertEqual("temperature" in payload, mode == "fast")  # Astra omits it.

    def test_retry_costs_do_not_disappear(self) -> None:  # Cost transparency after recovery.
        response = {  # A known, billed completion.
            "model": ANSWER_MODEL, "usage": {  # Known model and text usage.
                "prompt_tokens": 100, "completion_tokens": 20,  # Input and output counts.
            },  # End usage.
        }  # End token usage.
        trace = {  # Two completed calls, even though only the last response is primary.
            "request": {"model": ANSWER_MODEL}, "response": response,  # Selected model.
            "attempts": [{"response": response}, {"response": response}],  # Both charges.
        }  # End recorded stage.
        self.assertAlmostEqual(model_cost(trace), 0.000088)  # Count both calls once each.
        trace["attempts"][0] = {"status": 429}  # Missing billing after a temporary error.
        self.assertIsNone(model_cost(trace))  # Never silently call the failed request free.


if __name__ == "__main__":  # Support running this test file directly.
    unittest.main()  # Run all checks offline.

import contextlib  # Capture console output during offline runs.
import copy  # Make independent result fixtures.
import io  # In-memory terminal output.
import json  # Fake API response bodies and saved artifacts.
import logging  # Built-in logger handlers for test isolation.
import os  # Verify relative-path output.
import tempfile  # Isolate integration-test files.
import unittest  # Standard-library test runner.
from unittest.mock import MagicMock, Mock, patch  # Replace network and credentials.

import requests  # Real session/response interfaces for mocks.

from api.llm import ANSWER_MODEL, JUDGE_MODEL, generate_answer  # Actual model request builder.
from api.search import build_request, search  # Actual Search integration.
from src.eval import main, run_case  # Whole pipeline and CLI.
from utils.evaluation import (  # Actual scoring and report builders.
    assess_answer, model_cost, render_answers, render_report, total_cost,  # Helpers.
)  # End evaluation imports.
from utils.logger import configure_logging, log_result, logger  # Actual terminal logging.


def sample_case() -> dict:  # A factual question with deliberately different reference URLs.
    return {  # Keep gold labels easy to detect in prompts.
        "id": "concert", "question": "When is the concert?",  # Customer input.
        "objective": "Find the concert date.", "search_queries": ["artist concert date"],  # Search.
        "expected_answer": "GOLD ANSWER: July 4.", "rubric": "GOLD RUBRIC: exact date.",  # Gold.
        "reference_urls": ["https://venue.example/announcement"],  # Not the retrieved source.
    }  # End case.


def evidence() -> list[dict]:  # An alternative source that genuinely supports the answer.
    return [{  # A real retrieval result need not be on the reference URL list.
        "url": "https://artist.example/tour", "title": "Tour",  # Actual source.
        "excerpts": ["Concert: July 4."],  # Evidence preserved in model prompts.
    }]  # End sources.


def candidate() -> dict:  # A valid, cited customer answer.
    return {"answer": "July 4.", "citations": [evidence()[0]["url"]], "abstained": False}  # Answer.


def grade(verdict: str = "correct", supported: bool = True) -> dict:  # Fake grading output.
    return {  # The real judge uses the same small schema.
        "verdict": verdict, "evidence_supported": supported,  # Correctness and support.
        "explanation": "Evidence checked.",  # Short grading assessment.
    }  # End assessment.


def model_body(result: dict, model: str = ANSWER_MODEL) -> dict:  # Fake OpenAI response.
    return {  # Preserve model identity and reported usage.
        "id": "generation-test", "model": model,  # Served model.
        "choices": [{  # One requested completion.
            "finish_reason": "stop",  # Completed structured generation.
            "message": {"role": "assistant", "content": json.dumps(result)},  # Final JSON.
        }],  # End completions.
        "usage": {"prompt_tokens": 100, "completion_tokens": 20},  # Actual token usage.
    }  # End response envelope.


def http_response(body: dict, status: int = 200) -> Mock:  # A network-free HTTP response.
    response = Mock(spec=requests.Response)  # Match the actual response interface.
    response.status_code = status  # HTTP status under test.
    response.headers = {}  # No rate-limit headers unless a test supplies them.
    response.text = json.dumps(body)  # Model helper parses raw JSON text.
    response.json.return_value = body  # Search helper decodes via response.json().
    return response  # Reusable fake response.


def pipeline_responses() -> list[Mock]:  # Responses for one complete successful attempt.
    return [  # Search, then answer, then judge.
        http_response({"results": evidence()}),  # Parallel evidence.
        http_response(model_body(candidate())),  # Grounded answer.
        http_response(model_body(grade(), JUDGE_MODEL)),  # Separate assessment.
    ]  # End sequence.


class EvalTests(unittest.TestCase):  # Test the actual boundaries and failure policies.
    def setUp(self) -> None:  # Each test starts with fresh offline objects.
        logger.handlers.clear()  # Remove any previous test's output handler.
        logger.addHandler(logging.NullHandler())  # Keep direct pipeline tests quiet.
        self.pacing = patch("api.http.limiter_for")  # Avoid real waits in offline pipeline tests.
        self.pacing.start().return_value.wait.return_value = 0.0  # Fake queue duration.
        self.addCleanup(self.pacing.stop)  # Restore real pacing after this test.
        self.client = Mock(spec=requests.Session)  # No network calls.
        self.keys = {  # Fake secrets only; no real credentials in tests.
            "parallel": "fake-parallel-key", "openai": "fake-openai-key",  # Both providers.
        }  # End credentials.

    def tearDown(self) -> None:  # Avoid keeping a handler bound to a captured test stream.
        logger.handlers.clear()  # Each CLI invocation configures its own logger.
        logger.addHandler(logging.NullHandler())  # Keep later standalone helpers quiet.

    def completed_row(self) -> dict:  # Run the real pipeline against fake HTTP responses.
        self.client.post.side_effect = pipeline_responses()  # Supply three recorded outcomes.
        return run_case(self.client, self.keys, sample_case(), "fast", 1)  # Full integration.

    def test_gold_is_only_sent_to_judge(self) -> None:  # Guard the evaluation's central boundary.
        row = self.completed_row()  # Exercise actual request creation, not a mirrored fixture.
        requests_sent = [call.kwargs["json"] for call in self.client.post.call_args_list]  # Bodies.
        for request in requests_sent[:2]:  # Neither retrieval nor answering may see gold labels.
            self.assertNotIn("GOLD", json.dumps(request))  # Reject answer/rubric leakage.
        self.assertIn("GOLD ANSWER", json.dumps(requests_sent[2]))  # Grader gets the gold answer.
        self.assertIn("Concert: July 4.", requests_sent[1]["messages"][1]["content"])  # Evidence.
        self.assertTrue(row["resolved"])  # The artist source is valid despite a different gold URL.
        self.assertEqual(row["outcome"], "Correct")  # A customer-facing correctness verdict.

    def test_search_payload_uses_nested_result_limit(self) -> None:  # API schema.
        payload = build_request(sample_case(), "fast", 10, 100_000)  # Actual request builder.
        self.assertEqual(payload["advanced_settings"]["max_results"], 10)  # Correct nesting.
        self.assertNotIn("max_results", payload)  # Unsupported top-level field stays absent.

    def test_unsupported_partial_and_abstained_are_distinct(self) -> None:  # Honest outcome labels.
        answer = candidate()  # Start with a fully supported candidate.
        answer["citations"] = ["https://invented.example"]  # Not among retrieved URLs.
        result = assess_answer(answer, grade(), evidence())  # Even a positive judge cannot pass it.
        self.assertEqual(result["outcome"], "Unsupported")  # Flag invented citations.
        self.assertFalse(result["resolved"])  # Unsupported correctness is not resolved.
        partial = assess_answer(candidate(), grade("partial"), evidence())  # Incomplete answer.
        self.assertEqual(partial["outcome"], "Partial")  # Keep partial distinct from incorrect.
        self.assertFalse(partial["resolved"])  # All required facts must be present.
        answer["abstained"] = True  # Explicit uncertainty must never become a successful guess.
        abstained = assess_answer(answer, grade(), evidence())  # Guard inconsistent judge output.
        self.assertEqual(abstained["outcome"], "Abstained")  # Preserve the honest abstention.
        self.assertFalse(abstained["resolved"])  # Do not claim the task was answered.

    def test_empty_evidence_can_abstain_without_pipeline_error(self) -> None:  # Valid uncertainty.
        answer = {  # A legitimate abstention.
            "answer": "I cannot verify the date.", "citations": [], "abstained": True,  # Fields.
        }  # End answer.
        self.client.post.side_effect = [  # Still evaluate the final answer, even after no results.
            http_response({"results": []}),  # Successful empty Search response.
            http_response(model_body(answer)),  # Model abstains.
            http_response(model_body(grade("abstained", False))),  # Grade that abstention.
        ]  # End response sequence.
        row = run_case(self.client, self.keys, sample_case(), "fast", 1)  # Actual pipeline.
        self.assertIsNone(row["error"])  # Empty evidence is a valid task outcome.
        self.assertEqual(row["outcome"], "Abstained")  # Visible, unresolved result.

    def test_search_timeout_skips_model_calls(self) -> None:  # Never hide provider failures.
        self.client.post.side_effect = requests.Timeout("Search timeout")  # Fake transport failure.
        row = run_case(self.client, self.keys, sample_case(), "fast", 1)  # Record the failure.
        self.assertEqual(self.client.post.call_count, 3)  # Stop after two timeout retries.
        self.assertEqual(row["error_stage"], "search")  # Attribute the failure correctly.
        self.assertIsNone(row["answer"])  # No unsupported fallback answer.
        self.assertIsNone(row["costs"]["task"])  # Unknown billing is not free.

    def test_answer_failure_skips_judging(self) -> None:  # Save the successful evidence anyway.
        self.client.post.side_effect = pipeline_responses()[:1] + [  # Search then answer failure.
            *[http_response({"error": "Unavailable"}, 503) for _ in range(3)],  # Retry budget.
        ]  # End sequence.
        row = run_case(self.client, self.keys, sample_case(), "fast", 1)  # Full stage policy.
        self.assertEqual(row["error_stage"], "answer")  # Do not blame the Search provider.
        self.assertEqual(row["search"]["response"]["results"], evidence())  # Keep the evidence.
        self.assertIsNone(row["judge"])  # Do not grade an answer that never completed.
        self.assertIsNone(row["costs"]["answer"])  # Error billing is unknown without usage.

    def test_judge_failure_preserves_answer_and_denominator(self) -> None:  # Ungraded isn't wrong.
        self.client.post.side_effect = pipeline_responses()[:2] + [  # Valid answer, failed judge.
            *[http_response({"error": "Rate limited"}, 429) for _ in range(3)],  # Three calls.
        ]  # End sequence.
        failed = run_case(self.client, self.keys, sample_case(), "fast", 1)  # Preserve all stages.
        self.assertEqual(failed["error_stage"], "judge")  # Evaluation-stage failure.
        self.assertEqual(failed["outcome"], "Ungraded")  # Distinguish from an incorrect answer.
        self.assertEqual(failed["answer"]["result"], candidate())  # Keep the completed answer.
        success = self.completed_row()  # A second attempt resolves normally.
        report = render_report([failed, success])  # Both attempts remain in primary metrics.
        self.assertIn("1/2 (50%)", report)  # Never grade only the successful subset.
        self.assertIn("answer check 1", report)  # Keep error attribution visible.

    def test_task_timing_excludes_judging(self) -> None:  # Compare application latency fairly.
        self.client.post.side_effect = pipeline_responses()  # Known stage order.
        with patch("src.eval.perf_counter", side_effect=[10, 12]):  # Two seconds for Search.
            with patch("api.llm.perf_counter", side_effect=[20, 23, 30, 35]):  # Stage clocks.
                row = run_case(self.client, self.keys, sample_case(), "fast", 1)  # Timed pipeline.
        self.assertEqual(row["task_seconds"], 5)  # Search plus answer only.
        self.assertEqual(row["judge"]["latency_seconds"], 5)  # Retain separate judge duration.
        self.assertEqual(  # Application cost includes Search and answering, not judging.
            row["costs"]["task"], row["costs"]["search"] + row["costs"]["answer"],  # Stage totals.
        )  # End cost assertion.

    def test_incomplete_and_bad_output_keep_raw_usage(self) -> None:  # Hosted model failures.
        incomplete = model_body(candidate())  # Preserve token counts after output interruption.
        incomplete["choices"][0]["finish_reason"] = "length"  # Output cap reached.
        malformed = model_body({"answer": "Missing other fields"})  # Wrong schema.
        empty = model_body(candidate())  # An unfinished response is not successful.
        empty["choices"] = []  # No usable completion was returned.
        for body in (incomplete, malformed, empty):  # Each failure must remain inspectable.
            with self.subTest(body=body):  # Identify which case failed.
                self.client.post.side_effect = None  # Use one deterministic response.
                self.client.post.return_value = http_response(body)  # No actual model needed.
                trace = generate_answer(  # Exercise the real hosted-response parser.
                    self.client, self.keys["openai"], "Question", [],  # Test inputs.
                )  # End model call.
                self.assertIsNotNone(trace["error"])  # Bad output does not pass.
                self.assertIsNone(trace["result"])  # No usable structured answer.
                self.assertEqual(trace["response"]["usage"]["prompt_tokens"], 100)  # Keep usage.
                self.assertGreater(model_cost(trace), 0)  # Invalid output still consumes tokens.

    def test_model_cost_uses_actual_tokens_and_cached_discount(self) -> None:  # Billing estimates.
        response = model_body(candidate())  # 100 input tokens and 20 output tokens.
        trace = {"response": response}  # No estimated token counts from prompt text.
        self.assertAlmostEqual(model_cost(trace), 0.000044)  # Luna's published rates.
        response["usage"]["prompt_tokens_details"] = {"cached_tokens": 40}  # Discounted input.
        self.assertAlmostEqual(model_cost(trace), 0.0000368)  # Cache discount applies once.
        response["model"] = JUDGE_MODEL  # A different model has different rates.
        self.assertAlmostEqual(model_cost(trace), 0.00046)  # Grader's input/cache/output prices.
        response["usage"]["prompt_tokens_details"]["cached_tokens"] = 101  # Impossible count.
        self.assertIsNone(model_cost(trace))  # Invalid usage stays unknown.
        self.assertIsNone(model_cost({"response": {}}))  # Missing usage is not zero.
        self.assertIsNone(total_cost([0.001, None]))  # Unknown spend stays unknown.
        report = render_report([self.completed_row()])  # Human cost disclosure.
        self.assertIn("Missing cost data stays unknown", report)  # Explicit billing scope.
        self.assertIn("A second AI checks each answer", report)  # Grader still needs human review.

    def test_long_grading_prompt_uses_published_tier(self) -> None:  # Long-context pricing.
        response = model_body(grade(), JUDGE_MODEL)  # A larger context than the practice set.
        response["usage"] = {"prompt_tokens": 272_001, "completion_tokens": 100}  # Above boundary.
        self.assertAlmostEqual(  # Double input pricing and 1.5x output pricing.
            model_cost({"response": response}), (272_001 * 5 + 100 * 22.5) / 1_000_000,  # USD.
        )  # End tier assertion.

    def test_model_authentication_is_separate_from_saved_request(self) -> None:  # Secret boundary.
        self.client.post.return_value = http_response(model_body(candidate()))  # Valid output.
        trace = generate_answer(self.client, self.keys["openai"], "Question", [])  # Call.
        request = self.client.post.call_args.kwargs  # Actual transport arguments.
        self.assertEqual(  # Authenticate with OpenAI through the HTTP header.
            request["headers"]["Authorization"], "Bearer fake-openai-key",  # Auth header only.
        )  # End header assertion.
        self.assertNotIn("fake-openai-key", json.dumps(trace))  # Never save the auth header.
        self.assertEqual(request["json"]["model"], ANSWER_MODEL)  # A fixed model version.
        self.assertEqual(request["json"]["reasoning_effort"], "none")  # No reasoning budget.
        self.assertEqual(request["json"]["response_format"]["type"], "json_schema")  # Strict JSON.
        self.assertNotIn("provider", request["json"])  # No OpenRouter routing options.

    def test_api_error_redacts_secret_and_preserves_timeout(self) -> None:  # Credential safety.
        response = http_response({"error": "invalid fake-parallel-key"}, 401)  # Echoed fake key.
        self.client.post.return_value = response  # Simulated Search failure.
        with self.assertRaises(RuntimeError) as error:  # Capture the actual helper's error.
            search(self.client, self.keys["parallel"], {})  # Exercise HTTP error handling.
        self.assertNotIn(self.keys["parallel"], str(error.exception))  # Redact the key.
        self.client.post.assert_called_once()  # No hidden retries.
        self.assertEqual(self.client.post.call_args.kwargs["timeout"], 30)  # Search timeout.
        self.assertFalse(self.client.post.call_args.kwargs["allow_redirects"])  # No redirects.

    def test_repeats_summarize_without_repeating_question_rows(self) -> None:  # Compact report.
        first = self.completed_row()  # Successful first repetition.
        second = copy.deepcopy(first)  # Independent second repetition of the same question.
        second.update(repeat=2, resolved=False, outcome="Partial")  # A worse second run.
        second["evaluation"]["explanation"] = "One fact missing."  # Specific issue to inspect.
        report = render_report([first, second])  # Summarize both attempts.
        self.assertIn("0%–100%", report)  # Each repetition contains only one case in this fixture.
        self.assertIn(  # Preserve every attempt's outcome in one question row.
            "| When is the concert? | fast | 1/2 | 1: Passed · 2: Missing details |",  # Results.
            report,  # The saved report.
        )  # End row assertion.
        self.assertIn("Passed on every try:** fast: 0/1 questions", report)  # No all-attempt pass.
        self.assertEqual(report.count("### When is the concert?"), 1)  # One unresolved example.

    def test_simple_labels_and_whole_run_time(self) -> None:  # Keep reports easy to read.
        row = self.completed_row()  # Start with a full test record.
        row.update(resolved=False, outcome="Abstained", run_seconds=12.5)  # Saved data stays valid.
        report = render_report([row])  # Use the simple name in the short report.
        answers = render_answers([row])  # Use the same name in the full answers.
        with contextlib.redirect_stderr(io.StringIO()) as output:  # Capture result logs.
            configure_logging()  # Normal terminal output.
            log_result(row, 1, 1)  # Show this result as the runner would.
        for text in (report, answers, output.getvalue()):  # Check all human-facing output.
            self.assertIn("Not enough information", text)  # Plain-language result.
            self.assertNotIn("Abstained", text)  # Hide the old technical label.
        self.assertIn("All tests took 12.5 seconds", report)  # Actual wait time is shown.
        self.assertEqual(row["outcome"], "Abstained")  # Display names do not rewrite saved data.

    def test_dry_run_does_not_load_credentials_or_open_connections(self) -> None:  # Free preview.
        arguments = [  # Three repetitions across two Search modes.
            "eval", "--limit", "1", "--modes", "fast", "basic",  # Case and modes.
            "--repeats", "3", "--dry-run",  # Preview only.
        ]  # End arguments.
        with patch("sys.argv", arguments), patch("src.eval.api_key") as key:  # No key loading.
            with (  # Neither network connections nor output directories may be created.
                patch("src.eval.requests.Session") as session,  # HTTP session constructor.
                patch("src.eval.os.makedirs") as mkdir,  # Output directory creation.
            ):  # End patched boundaries.
                with contextlib.redirect_stdout(io.StringIO()) as output:  # Capture JSON payloads.
                    with contextlib.redirect_stderr(output):  # Capture budget and progress logs.
                        self.assertEqual(main(), 0)  # Successful preview.
        key.assert_not_called()  # No secrets required.
        session.assert_not_called()  # No API calls.
        mkdir.assert_not_called()  # No output directories.
        self.assertIn("6 Search + up to 12 OpenAI calls", output.getvalue())  # Call budget.

    def test_effort_filter_runs_before_limit_without_network(self) -> None:  # CLI selection.
        cases = [sample_case(), sample_case()]  # Two questions with different effort tags.
        cases[0].update(id="low", effort="low", objective="LOW OBJECTIVE")  # First question.
        cases[1].update(id="high", effort="high", objective="HIGH OBJECTIVE")  # Later question.
        args = ["eval", "--effort", "high", "--limit", "1", "--dry-run"]  # Select then limit.
        with patch("sys.argv", args), patch("src.eval.load_cases", return_value=cases):  # Dataset.
            with patch("src.eval.requests.Session") as session:  # No network during a preview.
                with contextlib.redirect_stdout(io.StringIO()) as output:  # Inspect payloads.
                    with contextlib.redirect_stderr(io.StringIO()):  # Hide routine progress logs.
                        self.assertEqual(main(), 0)  # The second question remains selectable.
        session.assert_not_called()  # Filtering does not require credentials or requests.
        self.assertIn("HIGH OBJECTIVE", output.getvalue())  # Correct question selected.
        self.assertNotIn("LOW OBJECTIVE", output.getvalue())  # Other effort level excluded.

    def test_report_groups_scores_by_question_effort(self) -> None:  # Difficulty visibility.
        first = self.completed_row()  # Start with an actual successful pipeline result.
        first["case"]["effort"] = "low"  # Easy question.
        second = copy.deepcopy(first)  # A harder, unresolved question.
        second["case"].update(id="hard", effort="high")  # Separate question group.
        second.update(resolved=False, outcome="Partial")  # Keep its failure in the denominator.
        report = render_report([first, second])  # Group using case metadata.
        self.assertIn("| fast | low | 1/1 |", report)  # Low-effort score.
        self.assertIn("| fast | high | 0/1 |", report)  # High-effort score.
        self.assertNotIn("| fast | medium |", report)  # Omit groups not run.

    def test_three_attempts_keep_mixed_outcomes_and_failures(self) -> None:  # Complete denominator.
        partial = candidate()  # A different answer from the second pipeline execution.
        partial["answer"] = "July, but I cannot provide the day."  # An incomplete answer.
        self.client.post.side_effect = (  # Nine actual HTTP calls through the real helpers.
            pipeline_responses()  # First attempt resolves.
            + [  # Second attempt returns a partial answer and its separate grade.
                http_response({"results": evidence()}),  # Fresh Search call.
                http_response(model_body(partial)),  # New answer output.
                http_response(model_body(grade("partial"), JUDGE_MODEL)),  # New grading call.
            ]  # End second attempt.
            + pipeline_responses()[:2]  # Third attempt produces evidence and an answer.
            + [  # A temporary judge failure is retried within the same question try.
                http_response({"error": {"message": "Rate limited"}}, 429)  # Still busy.
                for _ in range(3)  # Exhaust the HTTP retry budget.
            ]  # End judge retries.
        )  # End response sequence.
        rows = [  # Repeat the same question, objective, queries, mode, and settings.
            run_case(self.client, self.keys, sample_case(), "fast", repeat)  # Fresh full pipeline.
            for repeat in (1, 2, 3)  # Exactly three attempts, including a failed judge.
        ]  # End recorded attempts.
        self.assertEqual(self.client.post.call_count, 11)  # Nine base calls plus two retries.
        self.assertEqual([row["resolved"] for row in rows], [True, False, False])  # Grade each one.
        report = render_report(rows, answers_file="answers.md")  # No best-of-three scoring.
        self.assertIn("1/3 (33%)", report)  # The failed grade remains in the denominator.
        self.assertIn(  # Keep every try's result visible.
            "1: Passed · 2: Missing details · 3: Could not check", report,  # Simple labels.
        )  # End result check.
        self.assertIn("Passed on every try:** fast: 0/1 questions", report)  # Consistency failed.
        answers = render_answers(rows)  # Inspect every output, including the ungraded answer.
        self.assertIn(partial["answer"], answers)  # Preserve the complete second answer.
        self.assertIn("### Try 3 — Could not check", answers)  # A grading failure is visible.
        self.assertIn("Rate limited", answers)  # Explain the failure in the comparison.

    def test_verbose_error_logs_redact_both_credentials(self) -> None:  # Real error boundary.
        error = {"error": {"message": "fake-openai-key fake-parallel-key"}}  # Echoed fake secrets.
        self.client.post.side_effect = [  # Search succeeds; OpenAI echoes both fake credentials.
            http_response({"results": evidence()}),  # Retrieved evidence.
            http_response(error, 401),  # Authentication failure with an echoed key in its body.
        ]  # End responses.
        with contextlib.redirect_stderr(io.StringIO()) as output:  # Capture real logger output.
            configure_logging(verbose=True)  # Include every stage diagnostic.
            row = run_case(self.client, self.keys, sample_case(), "fast", 1)  # Actual redaction.
            log_result(row, 1, 3)  # Render the result as the CLI does.
        text = output.getvalue()  # Inspect public logs, not only the saved row.
        for secret in self.keys.values():  # Both provider credentials must remain hidden.
            self.assertNotIn(secret, text)  # No secrets in verbose or error output.
        self.assertIn("ERROR", text)  # Errors receive their own severity.
        self.assertIn("answer failed:", text)  # Identify the stage that failed.
        self.assertIn("[REDACTED]", text)  # Keep a useful diagnostic while masking credentials.
        self.assertIn("Search started", text)  # Stage details are available in verbose mode.
        self.assertNotIn("Check started", text)  # A skipped stage must not appear to have run.

    def test_cli_writes_complete_repeated_run_with_relative_paths(self) -> None:  # Saved artifacts.
        root = os.getcwd()  # Restore the caller's working directory afterward.
        clients = []  # Each test must use its own connection.
        session_type = requests.Session  # Keep the real class before patching the constructor.

        def new_session() -> MagicMock:  # Build one private HTTP connection per test.
            client = MagicMock(spec=session_type)  # No real web calls.
            client.__enter__.return_value = client  # Use this client inside the context manager.
            client.post.side_effect = pipeline_responses()  # This test's own Search/answer/check.
            clients.append(client)  # Keep clients so we can check all were closed.
            return client  # No shared response queue between threads.
        with tempfile.TemporaryDirectory() as folder:  # Do not modify project datasets or runs.
            try:  # Always restore the working directory, including after assertion failures.
                os.chdir(folder)  # Exercise the relative-path workflow.
                os.makedirs("data")  # Minimal temporary project structure.
                with open("data/nfc_west.json", "w", encoding="utf-8") as file:  # Fixture dataset.
                    json.dump([sample_case()], file)  # One verified case.
                arguments = ["eval", "--modes", "fast", "basic"]  # Default three attempts per mode.
                with (  # Isolate terminal arguments and credentials.
                    patch("sys.argv", arguments),  # Repeated comparison command.
                    patch("src.eval.api_key", side_effect=self.keys.values()),  # Fake credential.
                ):  # End CLI configuration.
                    with patch("src.eval.requests.Session", side_effect=new_session):  # Clients.
                        with (  # Capture payload output and the colored-logger stream separately.
                            contextlib.redirect_stdout(io.StringIO()),  # Standard output.
                            contextlib.redirect_stderr(io.StringIO()),  # Progress logs.
                        ):  # End terminal capture.
                            self.assertEqual(main(), 0)  # Every fake call succeeded.
                run = "runs/" + os.listdir("runs")[0]  # Auto-created output directory.
                with open(run + "/results.json", encoding="utf-8") as file:  # Saved output.
                    text = file.read()  # Check credentials as well as structure.
                rows = json.loads(text)  # The saved file remains a JSON array of attempts.
                self.assertEqual(len(rows), 6)  # All three attempts and both modes are preserved.
                self.assertEqual({row["repeat"] for row in rows}, {1, 2, 3})  # Attempt numbers.
                self.assertTrue(all(row["resolved"] for row in rows))  # Alternative source works.
                self.assertEqual(len(clients), 6)  # One connection for each try and Search choice.
                calls = sum(client.post.call_count for client in clients)  # Count every call.
                self.assertEqual(calls, 18)  # Three calls per try.
                self.assertTrue(all(client.__exit__.called for client in clients))  # All closed.
                for mode in ("fast", "basic"):  # Same configuration is repeated three times.
                    sample = [row for row in rows if row["mode"] == mode]  # This mode's attempts.
                    self.assertEqual(len(sample), 3)  # No attempt reused as another result.
                    expected_search = sample[0]["search"]["request"]  # The fixed Search payload.
                    question = sample_case()["question"]  # The fixed customer question.
                    for row in sample:  # Verify exact Search payload and question stability.
                        self.assertEqual(row["search"]["request"], expected_search)  # Same inputs.
                        body = row["answer"]["request"]  # This attempt's new answering call.
                        answer_input = json.loads(body["messages"][1]["content"])  # Actual context.
                        self.assertEqual(answer_input["question"], question)  # Same customer task.
                for secret in self.keys.values():  # Neither provider credential may be saved.
                    self.assertNotIn(secret, text)  # No API keys in raw artifacts.
                self.assertTrue(os.path.isfile(run + "/report.md"))  # Human report saved too.
                with open(run + "/answers.md", encoding="utf-8") as file:  # Complete comparison.
                    answers = file.read()  # Each answer remains separately reviewable.
                self.assertEqual(answers.count("### Try"), 6)  # Three answers for each mode.
                self.assertIn("### Try 3 — Passed", answers)  # Final attempt is not omitted.
            finally:  # Leave the surrounding test runner unchanged.
                os.chdir(root)  # Restore the original project root.


if __name__ == "__main__":  # Support running this test module directly.
    unittest.main()  # Execute all offline checks.

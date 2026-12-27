"""Run from the project root: python3 -m src.eval --help."""  # Demo entry point.

import argparse  # Command-line options.
import asyncio  # Let other tests work while one test waits for a reply.
import json  # Saved JSON records.
import os  # Relative output directories.
from datetime import datetime, timezone  # Unique UTC run names.
from time import perf_counter  # Search timing.

import requests  # Shared HTTP session and network errors.

from api.llm import (  # Fixed models and the two model stages.
    ANSWER_MODELS, JUDGE_MODEL, generate_answer, judge_answer,  # Helpers.
)  # End model imports.
from api.search import api_key, build_request, search  # Parallel API helpers.
from utils.evaluation import (  # Scoring, billing estimates, and presentation.
    PRICING_DATE, assess_answer, load_cases, model_cost,  # Data, scoring, and model costs.
    render_answers, render_report, search_cost, total_cost,  # Reports and remaining costs.
)  # End helper imports.
from utils.logger import configure_logging, log_result, logger, test_index  # Indexed logging.

K = 10  # Maximum results per Search call.
MAX_CHARS = 100_000  # Same excerpt budget for every Search mode.


def run_case(  # Execute one controlled Search → answer → grade attempt.
    client: requests.Session, keys: dict, case: dict, mode: str, repeat: int,  # Inputs.
) -> dict:  # Return a complete record, even if a stage fails.
    context = f"{case['id']} | {mode}"  # The logger's index identifies this particular try.
    payload = build_request(case, mode, K, MAX_CHARS)  # Keep gold labels out of Search.
    row = {  # Save exact inputs and settings without credentials.
        "schema_version": 4, "case": case, "mode": mode, "repeat": repeat,  # Identity.
        "settings": {"k": K, "max_chars": MAX_CHARS, "pricing_date": PRICING_DATE},  # Config.
        "search": {"request": payload, "response": {}, "error": None},  # Search trace.
        "answer": None, "judge": None, "evaluation": None,  # Skipped until reached.
        "error": None, "error_stage": None, "resolved": False, "outcome": "Ungraded",  # State.
    }  # End initial record.
    row["settings"]["models"] = {  # Save the actual models even if Search fails.
        "answer": ANSWER_MODELS[mode], "judge": JUDGE_MODEL,  # Fixed pair and common checker.
    }  # End model choices.
    logger.debug("%s | Search started", context)  # Explain a wait when verbose output is enabled.
    started = perf_counter()  # Start immediately before Search.
    try:  # One Search attempt; failures must remain in the denominator.
        row["search"]["response"] = search(  # Retrieve evidence and keep every HTTP attempt.
            client, keys["parallel"], payload, row["search"],  # Request inputs and retry history.
        )  # End Search call.
    except (requests.RequestException, RuntimeError, ValueError) as exc:  # Search-stage failures.
        row["search"]["error"] = str(exc)  # Save failures after bounded HTTP retries finish.
    row["search"]["latency_seconds"] = round(perf_counter() - started, 4)  # Include decoding.

    results = row["search"]["response"].get("results", [])  # Evidence available to both models.
    logger.debug(  # Do not log queries, result contents, credentials, or response bodies.
        "%s | Search finished | %.3fs | sources=%s | ok=%s", context,  # Stage and identity.
        row["search"]["latency_seconds"], len(results), row["search"]["error"] is None,  # Metadata.
    )  # End Search diagnostic.
    if row["search"]["error"] is None:  # Do not invent an answer after a failed Search call.
        logger.debug("%s | Answer started", context)  # Separate generation from retrieval.
        row["answer"] = generate_answer(  # Keep gold labels out of the answering call.
            client, keys["openai"], case["question"], results, mode,  # Use the model/mode pair.
        )  # End answer call.
        logger.debug(  # Keep answer text in artifacts instead of noisy terminal output.
            "%s | Answer finished | %.3fs | ok=%s", context,  # Stage and identity.
            row["answer"]["latency_seconds"], row["answer"]["error"] is None,  # Stage metadata.
        )  # End answer diagnostic.
        if row["answer"]["error"] is None:  # Only valid answers can be graded.
            logger.debug("%s | Check started", context)  # Show when the answer check starts.
            row["judge"] = judge_answer(  # Separate model call with local gold labels.
                client, keys["openai"], case, row["answer"]["result"], results,  # Grade inputs.
            )  # End grading call.
            logger.debug(  # Log grading status without exposing prompts or gold answers.
                "%s | Check finished | %.3fs | ok=%s", context,  # Step and test name.
                row["judge"]["latency_seconds"], row["judge"]["error"] is None,  # Stage metadata.
            )  # End judge diagnostic.
            if row["judge"]["error"] is None:  # Apply citation checks to the returned grade.
                row["evaluation"] = assess_answer(  # Judge actual sources, not reference URLs.
                    row["answer"]["result"], row["judge"]["result"], results,  # Parsed outputs.
                )  # End local checks.
                row["resolved"] = row["evaluation"]["resolved"]  # Primary binary score.
                row["outcome"] = row["evaluation"]["outcome"]  # Human-readable outcome.

    for stage in ("search", "answer", "judge"):  # Attribute errors to the stage that failed.
        trace = row[stage]  # None means the stage was never called.
        if trace is not None and trace["error"] is not None:  # Preserve the first stage failure.
            error = trace["error"]  # Recorded diagnostic text.
            for secret in keys.values():  # Avoid echoed credentials in console or files.
                error = error.replace(secret, "[REDACTED]")  # Redact either API credential.
            row["error"], row["error_stage"] = error, stage  # Save attribution.
            row["outcome"] = (  # Do not label a failed grade as an incorrect answer.
                "Ungraded" if stage == "judge" else f"{stage.capitalize()} error"  # Stage label.
            )  # End error outcome.
            break  # Later stages were skipped or could not finish.

    row["task_seconds"] = row["search"]["latency_seconds"]  # Application time starts with Search.
    if row["answer"] is not None:  # Count answer time whether it succeeded or failed.
        row["task_seconds"] += row["answer"]["latency_seconds"]  # Exclude grading overhead.
    row["task_seconds"] = round(row["task_seconds"], 4)  # Stable numeric presentation.
    row["costs"] = {  # Record dollars separately from the raw token usage in each response.
        "search": search_cost(mode, row["search"]),  # Failed-call billing is unknown.
        "answer": model_cost(row["answer"]) if row["answer"] is not None else 0.0,  # Skipped = $0.
        "judge": model_cost(row["judge"]) if row["judge"] is not None else 0.0,  # Evaluation cost.
    }  # End stage estimates.
    row["costs"]["task"] = total_cost([row["costs"]["search"], row["costs"]["answer"]])  # App cost.
    return row  # Keep every attempt for scoring and inspection.


def run_with_session(keys: dict, case: dict, mode: str, repeat: int) -> dict:  # One test helper.
    with requests.Session() as client:  # Each test owns its connection; helpers do not share it.
        return run_case(client, keys, case, mode, repeat)  # Search, answer, then check.


async def run_tests(  # Let other tests work while one waits for a web reply.
    keys: dict, cases: list[dict], modes: list[str], repeats: int,  # Fixed test choices.
) -> list[dict]:  # Keep the saved rows in the planned order, even if they finish out of order.
    jobs = [  # Queue every try now instead of waiting for a whole pass to finish.
        (case, mode, repeat)  # One question with one Search choice and try number.
        for repeat in range(1, repeats + 1)  # Repeat the same choices three times by default.
        for case in cases  # Include all selected questions.
        for mode in modes  # Keep each Search choice as its own test.
    ]  # End the job list.
    completed = 0  # Only this async loop updates the finished count.

    async def run_one(index: int, case: dict, mode: str, repeat: int) -> dict:  # One full test.
        nonlocal completed  # Share the finished count inside this run.
        token = test_index.set(f"{index}/{len(jobs)}")  # Stable identity, not finish order.
        try:  # The index follows this task into its worker thread and any retries.
            logger.debug("Queued %s | %s", case.get("label", case["id"]), mode)  # Short name.
            row = await asyncio.to_thread(  # Keep requests while other tests keep working.
                run_with_session, keys, case, mode, repeat,  # A private Session per test.
            )  # End threaded pipeline.
            row["index"] = index  # Match saved data to the logger's stable index.
            row["settings"]["execution"] = "asyncio.to_thread"  # Save how tests ran together.
            completed += 1  # Only the async loop updates this progress count.
            log_result(row, completed, len(jobs))  # Log immediately when the test finishes.
            return row  # Keep unsuccessful answers and errors too.
        finally:  # Do not let this test's index leak into later run-level messages.
            test_index.reset(token)  # Restore the previous context.

    return list(await asyncio.gather(  # Save planned order even when completion order differs.
        *(run_one(index, *job) for index, job in enumerate(jobs, 1)),  # One stable ID per try.
    ))  # End all scheduled jobs.


def main() -> int:  # Read options, execute the experiment, and save artifacts.
    parser = argparse.ArgumentParser(  # Explain the command's job.
        description="Check whether Search answers are right and have proof.",  # Help text.
    )  # End command setup.
    parser.add_argument("--cases", default="data/nfc_west.json")  # Relative dataset filename.
    parser.add_argument("--effort", choices=["low", "medium", "high"])  # Optional question group.
    parser.add_argument(  # Hold model settings fixed while comparing Search modes.
        "--modes", nargs="+", choices=["turbo", "fast", "basic", "advanced"],  # Allowed modes.
        default=["fast"],  # Small default run.
    )  # End mode option.
    parser.add_argument("--limit", type=int)  # Maximum questions, not maximum API calls.
    parser.add_argument("--repeats", type=int, default=3)  # Repeat the full pipeline three times.
    parser.add_argument("--dry-run", action="store_true")  # Free preview without credentials.
    parser.add_argument("--verbose", action="store_true")  # Include per-stage DEBUG messages.
    args = parser.parse_args()  # Parse terminal arguments.
    configure_logging(args.verbose)  # Configure the terminal once, before setup or API calls.
    if args.limit is not None and args.limit < 1:  # Reject nonsensical case limits.
        parser.error("--limit must be 1 or more.")  # Stop before any paid calls.
    if args.repeats < 1:  # Require at least one attempt per configuration.
        parser.error("--repeats must be 1 or more.")  # Explain invalid input.
    cases = load_cases(args.cases)  # Validate grading fields before calling either provider.
    if args.effort is not None:  # Select question difficulty independently of Search mode.
        cases = [case for case in cases if case.get("effort") == args.effort]  # Matching questions.
        if not cases:  # Avoid an empty experiment when the dataset has no matching tags.
            parser.error(f"No {args.effort}-effort cases in {args.cases}.")  # Clear filter error.
    if args.limit is not None:  # Optionally select the first N cases.
        cases = cases[:args.limit]  # A larger limit does not create extra questions.
    modes = list(dict.fromkeys(args.modes))  # Avoid duplicate modes without changing their order.
    attempts = len(cases) * len(modes) * args.repeats  # Case × mode × repetition.
    logger.info(  # Expose the maximum paid-call count before executing.
        f"Base calls for {attempts} tries: {attempts} Search + "  # Exclude possible HTTP retries.
        f"up to {attempts * 2} OpenAI calls; "  # Each reached API step may retry twice.
        f"tries per question={args.repeats}; preview only={args.dry_run}",  # Run choices.
    )  # End run summary.
    for mode in modes:  # Make model choices visible before any paid requests.
        logger.info("%s Search → %s answers", mode, ANSWER_MODELS[mode])  # Fixed answer pair.
    logger.info("Checking AI: %s | up to 2 retries per temporary failure", JUDGE_MODEL)  # Policy.
    logger.debug("Search limits | up to %s pages | %s text characters", K, MAX_CHARS)  # Budget.

    if args.dry_run:  # Do not read keys, create files, or contact either API.
        logger.info("Preview only | Search → write an answer → check the answer")  # No API calls.
        for case in cases:  # Show each distinct request template.
            for mode in modes:  # Repeats reuse these inputs with fresh calls.
                print(json.dumps(build_request(case, mode, K, MAX_CHARS), indent=2))  # Payload.
        return 0  # Successful preview.

    keys = {  # Validate both credentials before making API calls.
        "parallel": api_key(), "openai": api_key("OPENAI_API_KEY"),  # Load from .env.example.
    }  # End credentials; values never enter saved request bodies.
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")  # Unique run name.
    output_directory = f"runs/{timestamp}"  # Keep simple relative paths.
    os.makedirs(output_directory)  # Refuse to overwrite an existing run.
    logger.info("Starting tests together; Python will handle the helpers.")  # No extra setting.
    started = perf_counter()  # Measure the time for all tests, including answer checks.
    rows = asyncio.run(run_tests(keys, cases, modes, args.repeats))  # Start the async run.
    elapsed = round(perf_counter() - started, 4)  # Actual wait time, not a sum of overlapping work.
    for row in rows:  # Keep whole-run timing in the saved data as well as the report.
        row["run_seconds"] = elapsed  # The same whole-run time belongs to every row.

    serialized = json.dumps(rows, indent=2) + "\n"  # Save full inputs, outputs, usage, and timing.
    report = render_report(rows, answers_file="answers.md")  # Compact performance summary.
    answers = render_answers(rows)  # Group every answer and grade by question and mode.
    for secret in keys.values():  # Final safeguard for any credential echoed by a provider.
        serialized = serialized.replace(secret, "[REDACTED]")  # Redact raw artifacts.
        report = report.replace(secret, "[REDACTED]")  # Redact rendered diagnostics too.
        answers = answers.replace(secret, "[REDACTED]")  # Protect the answer-comparison file.
    with open(f"{output_directory}/results.json", "w", encoding="utf-8") as file:  # Raw file.
        file.write(serialized)  # Complete experiment record.
    with open(f"{output_directory}/report.md", "w", encoding="utf-8") as file:  # Human report.
        file.write(report)  # Short summary and unresolved examples.
    with open(f"{output_directory}/answers.md", "w", encoding="utf-8") as file:  # Full answers.
        file.write(answers)  # Compare attempts without opening large JSON traces.
    errors = sum(row["error"] is not None for row in rows)  # Count operational failures.
    logger.info(  # Completing a run does not imply that all customer answers were correct.
        "Finished in %.1fs | passed=%s/%s | failed steps=%s",  # Short overall result.
        elapsed, sum(row["resolved"] for row in rows), len(rows), errors,  # Time and counts.
    )  # End run summary.
    logger.info("Saved report: %s/report.md", output_directory)  # Review performance first.
    logger.info("Answers: %s/answers.md", output_directory)  # Deeper answer comparisons.
    logger.info("Full saved data: %s/results.json", output_directory)  # Complete saved evidence.
    return 1 if any(row["error"] is not None for row in rows) else 0  # Nonzero on stage errors.


if __name__ == "__main__":  # Support python3 -m src.eval from the project root.
    try:  # Keep setup errors distinct from per-case failures.
        raise SystemExit(main())  # Pass the experiment's exit status to the shell.
    except (ValueError, OSError) as exc:  # Configuration, JSON, or filesystem failures.
        logger.error("Could not start: %s", exc)  # Clear configuration or filesystem diagnostic.
        raise SystemExit(2)  # No successful experiment was completed.

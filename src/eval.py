"""Run from the project root: python3 -m src.eval --help."""  # Demo entry point.

import argparse  # Command-line options.
import json  # Saved JSON records.
import os  # Relative output directories.
import sys  # Setup-error output.
from datetime import datetime, timezone  # Unique UTC run names.
from time import perf_counter  # Search timing.

import requests  # Shared HTTP session and network errors.

from api.llm import (  # Fixed models and the two model stages.
    ANSWER_MODEL, JUDGE_MODEL, generate_answer, judge_answer,  # Helpers.
)  # End model imports.
from api.search import api_key, build_request, search  # Parallel API helpers.
from utils.evaluation import (  # Scoring, billing estimates, and presentation.
    PRICING_DATE, assess_answer, load_cases, model_cost,  # Data, scoring, and model costs.
    render_answers, render_report, search_cost, total_cost,  # Reports and remaining costs.
)  # End helper imports.

K = 10  # Maximum results per Search call.
MAX_CHARS = 100_000  # Same excerpt budget for every Search mode.


def run_case(  # Execute one controlled Search → answer → grade attempt.
    client: requests.Session, keys: dict, case: dict, mode: str, repeat: int,  # Inputs.
) -> dict:  # Return a complete record, even if a stage fails.
    payload = build_request(case, mode, K, MAX_CHARS)  # Keep gold labels out of Search.
    row = {  # Save exact inputs and settings without credentials.
        "schema_version": 3, "case": case, "mode": mode, "repeat": repeat,  # Identity.
        "settings": {"k": K, "max_chars": MAX_CHARS, "pricing_date": PRICING_DATE},  # Config.
        "search": {"request": payload, "response": {}, "error": None},  # Search trace.
        "answer": None, "judge": None, "evaluation": None,  # Skipped until reached.
        "error": None, "error_stage": None, "resolved": False, "outcome": "Ungraded",  # State.
    }  # End initial record.
    started = perf_counter()  # Start immediately before Search.
    try:  # One Search attempt; failures must remain in the denominator.
        row["search"]["response"] = search(client, keys["parallel"], payload)  # Retrieve evidence.
    except (requests.RequestException, RuntimeError, ValueError) as exc:  # Search-stage failures.
        row["search"]["error"] = str(exc)  # Save the reason without retrying.
    row["search"]["latency_seconds"] = round(perf_counter() - started, 4)  # Include decoding.

    results = row["search"]["response"].get("results", [])  # Evidence available to both models.
    if row["search"]["error"] is None:  # Do not invent an answer after a failed Search call.
        row["answer"] = generate_answer(  # Keep gold labels out of the answering call.
            client, keys["openai"], case["question"], results,  # Credential and task inputs.
        )  # End answer call.
        if row["answer"]["error"] is None:  # Only valid answers can be graded.
            row["judge"] = judge_answer(  # Separate model call with local gold labels.
                client, keys["openai"], case, row["answer"]["result"], results,  # Grade inputs.
            )  # End grading call.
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


def main() -> int:  # Read options, execute the experiment, and save artifacts.
    parser = argparse.ArgumentParser(description="Evaluate supported customer answers.")  # CLI.
    parser.add_argument("--cases", default="data/nfc_west.json")  # Relative dataset filename.
    parser.add_argument("--effort", choices=["low", "medium", "high"])  # Optional question group.
    parser.add_argument(  # Hold model settings fixed while comparing Search modes.
        "--modes", nargs="+", choices=["turbo", "fast", "basic", "advanced"],  # Allowed modes.
        default=["fast"],  # Small default run.
    )  # End mode option.
    parser.add_argument("--limit", type=int)  # Maximum questions, not maximum API calls.
    parser.add_argument("--repeats", type=int, default=3)  # Repeat the full pipeline three times.
    parser.add_argument("--dry-run", action="store_true")  # Free preview without credentials.
    args = parser.parse_args()  # Parse terminal arguments.
    if args.limit is not None and args.limit < 1:  # Reject nonsensical case limits.
        parser.error("--limit must be a positive integer.")  # Stop before any paid calls.
    if args.repeats < 1:  # Require at least one attempt per configuration.
        parser.error("--repeats must be a positive integer.")  # Explain invalid input.
    cases = load_cases(args.cases)  # Validate grading fields before calling either provider.
    if args.effort is not None:  # Select question difficulty independently of Search mode.
        cases = [case for case in cases if case.get("effort") == args.effort]  # Matching questions.
        if not cases:  # Avoid an empty experiment when the dataset has no matching tags.
            parser.error(f"No {args.effort}-effort cases in {args.cases}.")  # Clear filter error.
    if args.limit is not None:  # Optionally select the first N cases.
        cases = cases[:args.limit]  # A larger limit does not create extra questions.
    modes = list(dict.fromkeys(args.modes))  # Avoid duplicate modes without changing their order.
    attempts = len(cases) * len(modes) * args.repeats  # Case × mode × repetition.
    print(  # Expose the maximum paid-call count before executing.
        f"{attempts} attempts: {attempts} Search + up to {attempts * 2} OpenAI calls; "  # APIs.
        f"repeats={args.repeats}; dry_run={args.dry_run}",  # Selected execution settings.
    )  # End run summary.
    print(f"Answer: {ANSWER_MODEL}; judge: {JUDGE_MODEL}")  # Keep model identity visible.

    if args.dry_run:  # Do not read keys, create files, or contact either API.
        print("Workflow: authored queries → Search → answer → grade")  # Explain planned stages.
        for case in cases:  # Show each distinct request template.
            for mode in modes:  # Repeats reuse these inputs with fresh calls.
                print(json.dumps(build_request(case, mode, K, MAX_CHARS), indent=2))  # Payload.
        return 0  # Successful preview.

    keys = {  # Validate both credentials before making API calls.
        "parallel": api_key(), "openai": api_key("OPENAI_API_KEY"),  # Load from .env.example.
    }  # End credentials; values never enter saved request bodies.
    rows = []  # Collect every attempt, including stage failures.
    with requests.Session() as client:  # Reuse HTTP connections.
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")  # Unique run name.
        output_directory = f"runs/{timestamp}"  # Keep simple relative paths.
        os.makedirs(output_directory)  # Refuse to overwrite an existing run.
        for repeat in range(1, args.repeats + 1):  # Run the same experiment repeatedly.
            for case in cases:  # Keep the dataset and question order fixed.
                for mode in modes:  # Only Search mode changes between configurations.
                    row = run_case(client, keys, case, mode, repeat)  # Full controlled pipeline.
                    row["settings"]["models"] = {  # Keep selected model versions with the run.
                        "answer": ANSWER_MODEL, "judge": JUDGE_MODEL,  # Same across modes.
                    }  # End model settings.
                    rows.append(row)  # Preserve errors as well as successes.
                    print(  # Keep console output short and focused on the customer result.
                        f"{case['id']} / {mode} / repeat {repeat}: {row['outcome']}; "  # Outcome.
                        f"task={row['task_seconds']:.3f}s; error={row['error']}",  # Duration/error.
                        flush=True,  # Show each completed attempt immediately.
                    )  # End progress output.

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
    print(f"Saved results and report to {output_directory}")  # Show the artifact directory.
    return 1 if any(row["error"] is not None for row in rows) else 0  # Nonzero on stage errors.


if __name__ == "__main__":  # Support python3 -m src.eval from the project root.
    try:  # Keep setup errors distinct from per-case failures.
        raise SystemExit(main())  # Pass the experiment's exit status to the shell.
    except (ValueError, OSError) as exc:  # Configuration, JSON, or filesystem failures.
        print(f"Setup error: {exc}", file=sys.stderr)  # Clear setup diagnostic.
        raise SystemExit(2)  # No successful experiment was completed.

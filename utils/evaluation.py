"""Score supported answers, estimate costs, and render a compact report."""  # Eval helpers.

import json  # Read case files.
from statistics import median  # Summarize completed task latency.

from api.llm import ANSWER_MODEL, JUDGE_MODEL  # Pinned models used in this comparison.

PRICING_DATE = "2026-12-27"  # Recheck published prices before a later interview.
SEARCH_PRICES = {"turbo": 0.001, "fast": 0.001, "basic": 0.005, "advanced": 0.005}  # USD/call.
MODEL_PRICES = {  # Standard USD per million tokens: input, cached input, output.
    ANSWER_MODEL: (0.75, 0.075, 4.50),  # GPT-5.4 mini.
    JUDGE_MODEL: (2.50, 0.25, 15.00),  # GPT-5.4; long prompts adjusted below.
}  # End verified model prices.


def load_cases(path: str) -> list[dict]:  # Read a relative dataset filename.
    with open(path, encoding="utf-8") as file:  # Use the project-root working directory.
        cases = json.load(file)  # Decode the dataset.
    if not isinstance(cases, list) or not cases:  # Reject an empty or malformed dataset.
        raise ValueError("Dataset must be a nonempty JSON array.")  # Explain the fix.
    seen = set()  # Avoid ambiguous case identities in repeated-run summaries.
    for case in cases:  # Validate labels before making paid calls.
        if not isinstance(case, dict):  # Each array entry must describe a case.
            raise ValueError("Each case must be a JSON object.")  # Reject malformed entries.
        for name in ("id", "question", "objective", "expected_answer", "rubric"):  # Required text.
            if not isinstance(case.get(name), str) or not case[name].strip():  # Nonempty text.
                raise ValueError(f"Each case needs a nonempty {name}.")  # Name the bad field.
        if case["id"] in seen:  # Grouping requires distinct identifiers.
            raise ValueError(f"Duplicate case ID: {case['id']}")  # Reject duplicate cases.
        seen.add(case["id"])  # Remember this identifier.
        if "effort" in case and case["effort"] not in ("low", "medium", "high"):  # Optional tag.
            raise ValueError("Case effort must be low, medium, or high.")  # Reject unknown groups.
        queries = case.get("search_queries")  # Authored queries remain the controlled input.
        if not isinstance(queries, list) or not 1 <= len(queries) <= 3:  # Search API contract.
            raise ValueError("Each case needs one to three search queries.")  # Fail before calls.
        if any(not isinstance(query, str) or not query.strip() for query in queries):  # Text only.
            raise ValueError("Search queries must be nonempty strings.")  # Reject invalid inputs.
    return cases  # Preserve authored search inputs and local gold labels.


def model_cost(trace: dict) -> float | None:  # Estimate standard billing from actual token usage.
    body = trace.get("response", {})  # Error responses may omit usage.
    usage = body.get("usage", {}) if isinstance(body, dict) else {}  # Guard malformed bodies.
    if not isinstance(usage, dict):  # A malformed usage envelope is not a zero-cost call.
        return None  # Keep missing billing unknown.
    prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")  # Counts.
    details = usage.get("prompt_tokens_details") or {}  # Cached tokens are part of prompt tokens.
    cached = details.get("cached_tokens", 0) if isinstance(details, dict) else None  # Cache count.
    counts = (prompt, completion, cached)  # Validate before doing arithmetic.
    if any(type(count) is not int or count < 0 for count in counts):  # Missing or invalid usage.
        return None  # Do not invent token counts after a provider failure.
    if cached > prompt:  # Cached tokens must be a subset of prompt tokens.
        return None  # Reject inconsistent usage metadata.
    model = body.get("model") or trace.get("request", {}).get("model")  # Served model version.
    if model not in MODEL_PRICES:  # Prices are only established for the selected models.
        return None  # Do not guess an unknown model's price.
    input_rate, cached_rate, output_rate = MODEL_PRICES[model]  # USD per million tokens.
    if model == JUDGE_MODEL and prompt > 272_000:  # GPT-5.4's published long-context tier.
        input_rate *= 2  # Long-context input rate.
        cached_rate *= 2  # Long-context cached-input rate.
        output_rate *= 1.5  # Long-context output rate.
    return (  # Cached input is discounted; completion tokens already include reasoning tokens.
        (prompt - cached) * input_rate + cached * cached_rate + completion * output_rate  # USD.
    ) / 1_000_000  # Convert per-million rates into this call's estimated dollars.


def search_cost(mode: str, trace: dict) -> float | None:  # Estimate a completed Search call.
    if trace["error"] is not None:  # Error billing is not established by this harness.
        return None  # Keep failed-call spend unknown.
    extra = max(0, len(trace["response"].get("results", [])) - 10)  # First ten are included.
    return SEARCH_PRICES[mode] + extra * 0.001  # Published per-result surcharge above ten.


def assess_answer(answer: dict, grade: dict, results: list[dict]) -> dict:  # Apply local checks.
    urls = {result.get("url") for result in results if result.get("url")}  # Actual sources.
    citations = answer["citations"]  # URLs claimed by the answering model.
    valid = bool(citations) and all(url in urls for url in citations)  # No invented citations.
    supported = grade["evidence_supported"] and valid  # Support also needs real citations.
    verdict = "abstained" if answer["abstained"] else grade["verdict"]  # Respect abstention.
    resolved = verdict == "correct" and supported  # Full correctness plus grounded claims.
    outcome = verdict.capitalize()  # Default human-readable verdict.
    if verdict == "correct" and not supported:  # Correctness alone does not resolve a task.
        outcome = "Unsupported"  # Grounding failed local or model checks.
    explanation = grade["explanation"]  # Brief, human-readable grading feedback.
    if not valid and not answer["abstained"]:  # Explain a locally rejected citation list.
        explanation += " Citations are missing or outside the retrieved sources."  # Cause.
    return {  # Keep the original model grade in its separate raw trace.
        "verdict": verdict, "supported": supported, "resolved": resolved,  # Score components.
        "outcome": outcome, "explanation": explanation,  # Presentation fields.
    }  # End assessment.


def total_cost(values: list[float | None]) -> float | None:  # Sum known stage estimates.
    return None if any(value is None for value in values) else sum(values)  # No fake zeros.


def money(value: float | None) -> str:  # Format small estimated dollar amounts.
    return "Unknown" if value is None else f"${value:.4f}"  # Explicitly mark missing usage.


def table_text(text: str) -> str:  # Keep generated text from breaking Markdown tables.
    return " ".join(text.split()).replace("|", "\\|")  # Flatten lines and escape separators.


def preview(text: str, limit: int = 240) -> str:  # Keep long history answers out of the summary.
    text = " ".join(text.split())  # Flatten list formatting into a short paragraph.
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"  # Clip long text.


def render_answers(rows: list[dict]) -> str:  # Group full answers without extra model calls.
    lines = [  # Keep the full answers separate from the compact performance summary.
        "# Answers across attempts", "",  # Title and spacing.
        "[Performance summary](report.md) · [Full traces](results.json)", "",  # Evidence links.
        "Each attempt uses the same configured inputs and makes fresh API calls.", "",  # Scope.
    ]  # End introduction.
    groups = {}  # One section for each question and Search mode.
    for row in rows:  # Keep the experiment's original case order.
        groups.setdefault((row["case"]["id"], row["mode"]), []).append(row)  # Group attempts.
    for (_, mode), attempts in groups.items():  # Compare the same configuration together.
        case = attempts[0]["case"]  # Shared question and verified answer key.
        label = case.get("label", case["question"])  # Short heading for long research questions.
        lines.extend([f"## {label} — {mode}", "", case["question"], ""])  # Full task once.
        for row in sorted(attempts, key=lambda item: item["repeat"]):  # Attempt-number order.
            trace = row["answer"]  # Missing after a Search failure.
            answer = trace["result"] if trace is not None else None  # Missing after answer errors.
            note = row["evaluation"]["explanation"] if row["evaluation"] else row["error"]  # Grade.
            lines.extend([  # Preserve each full answer, including failed or ungraded attempts.
                f"### Attempt {row['repeat']} — {row['outcome']}", "",  # Identify this attempt.
                answer["answer"] if answer else "No answer was produced.", "",  # Full answer.
                f"**Assessment:** {note}", "",  # Grade or stage failure.
            ])  # End attempt details; citation URLs remain in the full traces.
    return "\n".join(lines) + "\n"  # Human-readable comparison without changing any scores.


def render_report(  # Compact performance report with optional detailed-answer link.
    rows: list[dict], raw_file: str = "results.json", answers_file: str | None = None,  # Artifacts.
) -> str:  # Return Markdown without changing the saved experiment records.
    modes = sorted({row["mode"] for row in rows})  # One summary per Search configuration.
    case_count = len({row["case"]["id"] for row in rows})  # Count questions, not repetitions.
    repeats = len({row["repeat"] for row in rows})  # Actual completed experiment repetitions.
    lines = [  # Summary first; full traces remain in the linked JSON file.
        "# Answer evaluation", "",  # Title and spacing.
        f"Cases: {case_count} · Attempts: {len(rows)} · Repeats: {repeats}", "",  # Scope.
        "**Resolved = fully correct and supported by retrieved evidence.**", "",  # Main metric.
        f"[Open full responses]({raw_file}): questions, answers, grades, evidence.", "",  # Details.
        "Long answers and assessments below are shortened previews.", "",  # Keep scope explicit.
        "## Performance at a glance", "",  # Compact mode comparison.
        "| Mode | Resolved | Errors | Median task (s) | Task cost | Cost/resolved |",  # Metrics.
        "| --- | ---: | ---: | ---: | ---: | ---: |",  # Table alignment.
    ]  # End report opening.
    ranges = []  # Repeated-run score ranges, when available.
    consistent = []  # Cases that resolved on every attempt, rather than just once.
    for mode in modes:  # Aggregate every attempted case, including errors.
        subset = [row for row in rows if row["mode"] == mode]  # This mode's records.
        resolved = sum(row["resolved"] for row in subset)  # Fully supported correct answers.
        errors = sum(row["error"] is not None for row in subset)  # Errors at any stage.
        times = [  # A task finishes when an answer, including an abstention, is returned.
            row["task_seconds"] for row in subset  # Search plus answer-generation time.
            if row["answer"] is not None and row["answer"]["error"] is None  # Completed answers.
        ]  # End latency sample; failed attempts remain in the primary score denominator.
        latency = f"{median(times):.3f}" if times else "n/a"  # No zero-latency successes.
        cost = total_cost([row["costs"]["task"] for row in subset])  # All application spend.
        per_resolved = cost / resolved if cost is not None and resolved else None  # Efficiency.
        per_task = money(per_resolved) if resolved else "n/a"  # Division by zero is undefined.
        lines.append(  # Show success counts as well as a percentage.
            f"| {mode} | {resolved}/{len(subset)} ({resolved / len(subset):.0%}) | "  # Success.
            f"{errors} | {latency} | {money(cost)} | {per_task} |"  # Time and spend.
        )  # End mode summary.
        rates = []  # Resolution rates for individual repetitions.
        for repeat in sorted({row["repeat"] for row in subset}):  # Keep repetitions comparable.
            sample = [row for row in subset if row["repeat"] == repeat]  # One repetition.
            rates.append(sum(row["resolved"] for row in sample) / len(sample))  # Include errors.
        if len(rates) > 1:  # One repetition cannot establish run-to-run variance.
            ranges.append(f"{mode}: {min(rates):.0%}–{max(rates):.0%}")  # Observed score range.
            case_ids = {row["case"]["id"] for row in subset}  # Unique questions in this mode.
            always = sum(  # A case passes this stricter check only when every attempt resolved.
                all(row["resolved"] for row in subset if row["case"]["id"] == case_id)  # Attempts.
                for case_id in case_ids  # Count each question once.
            )  # End consistency count; failed attempts prevent an all-attempt pass.
            consistent.append(f"{mode}: {always}/{len(case_ids)} cases")  # Clear denominator.
    if ranges:  # Keep repeated-run context outside the compact summary table.
        lines.extend(["", "**Resolution range across repeats:** " + "; ".join(ranges)])  # Variance.
        lines.extend(["", "**Correct on every attempt:** " + "; ".join(consistent)])  # Reliability.
    if answers_file is not None:  # Only link a comparison artifact the caller will actually save.
        lines.extend(["", f"[Compare all answers and grades]({answers_file})", ""])  # Details.
    if any(row["case"].get("effort") for row in rows):  # Show question difficulty when supplied.
        lines.extend(["", "| Mode | Effort | Resolved |", "| --- | --- | ---: |"])  # Group table.
        for mode in modes:  # Compare each Search mode on the same question groups.
            for effort in ("low", "medium", "high"):  # Use an intuitive difficulty order.
                sample = [  # Include errors in each group's denominator.
                    row for row in rows  # Inspect every attempt.
                    if row["mode"] == mode and row["case"].get("effort") == effort  # Group filter.
                ]  # End group sample.
                if sample:  # Omit groups that were not run.
                    resolved = sum(row["resolved"] for row in sample)  # Supported correct answers.
                    lines.append(f"| {mode} | {effort} | {resolved}/{len(sample)} |")  # Score.
    overhead = total_cost([row["costs"]["judge"] for row in rows])  # Evaluation-only charges.
    judge_time = sum(  # Separate total benchmarking overhead from customer-task time.
        row["judge"]["latency_seconds"] for row in rows if row["judge"] is not None  # All calls.
    )  # End grading-time total.
    lines.extend([  # Separate customer-task measurements from judging overhead.
        "", f"**Grading overhead:** {money(overhead)}, {judge_time:.1f}s; separate.",  # Scope.
        f"Search prices checked {PRICING_DATE}; USD estimates, not an invoice.", "",  # Pricing.
        "Model costs use token usage and standard rates; missing usage stays unknown.", "",  # USD.
        "## Case overview", "",  # One row per question/mode, even with repetitions.
        "| Question | Mode | Resolved | Attempt outcomes |",  # One score per attempt.
        "| --- | --- | ---: | --- |",  # Column alignment.
    ])  # End comparison context.
    groups = {}  # Collect repetitions without repeating whole questions in the report.
    for row in rows:  # Preserve the experiment's original case order.
        groups.setdefault((row["case"]["id"], row["mode"]), []).append(row)  # Group attempts.
    failures = []  # Save one unresolved example per case/mode for closer inspection.
    for (_, mode), attempts in groups.items():  # Summarize each case once per mode.
        outcomes = " · ".join(  # Show all attempt outcomes without repeating the question.
            f"{row['repeat']}: {row['outcome']}"  # The grade belongs to this specific attempt.
            for row in sorted(attempts, key=lambda item: item["repeat"])  # Stable order.
        )  # End attempt outcome list.
        resolved = sum(row["resolved"] for row in attempts)  # Successes across repetitions.
        case = attempts[0]["case"]  # Repeated attempts share one question.
        question = table_text(case.get("label", case["question"]))  # Prefer a short display name.
        lines.append(f"| {question} | {mode} | {resolved}/{len(attempts)} | {outcomes} |")  # Row.
        unresolved = [row for row in attempts if not row["resolved"]]  # Keep poor outcomes visible.
        if unresolved:  # Inspect one example; the JSON contains every repetition.
            failures.append((unresolved[0], len(unresolved)))  # Representative failure and count.
    lines.extend(["", "## Needs a closer look", ""])  # Details only where needed.
    if not failures:  # Avoid filling successful reports with repeated source text.
        lines.extend(["All attempts resolved. Spot-check grades before deciding.", ""])  # Audit.
    for row, count in failures:  # Show concise diagnostic context.
        case = row["case"]  # Local verified answer and rubric.
        question = case.get("label", case["question"])  # Full instructions remain in JSON.
        candidate = row["answer"]["result"] if row["answer"] is not None else None  # May be absent.
        assessment = row["evaluation"]  # None when the judge failed or was skipped.
        note = assessment["explanation"] if assessment else row["error"]  # Assessment or error.
        if row["error_stage"] in ("answer", "judge"):  # Keep provider errors human-readable.
            body = row[row["error_stage"]]["response"]  # Full error body stays in JSON.
            error = body.get("error") if isinstance(body, dict) else None  # Provider error field.
            if isinstance(error, dict):  # OpenAI errors contain a message field.
                error = error.get("message")  # Display the short provider diagnostic.
            if isinstance(error, str):  # Retain compatibility with simple text diagnostics.
                note = error  # Avoid dumping an API envelope into the report.
        answer_text = preview(candidate["answer"] if candidate else "No answer.")  # Answer preview.
        expected_text = preview(case["expected_answer"])  # Full gold labels stay in the raw file.
        lines.extend([  # Keep each issue to the essential comparison.
            f"### {question} — {row['mode']}", "",  # Human-readable case heading.
            f"**{row['outcome']}** · {count} unresolved; repeat {row['repeat']}.", "",  # Run.
            f"**Answer:** {answer_text}", "",  # Customer-answer preview.
            f"**Expected:** {expected_text}", "",  # Verified-answer preview.
            f"**Assessment:** {preview(note, 360)}", "",  # More room for a specific diagnosis.
        ])  # End issue context.
        citations = candidate["citations"] if candidate else []  # Prefer the answer's citations.
        results = row["search"]["response"].get("results", [])  # Actual retrieved sources.
        urls = {result.get("url") for result in results}  # Never link to invented citations.
        sources = [url for url in citations if url in urls][:2]  # Exclude invented citations.
        if not sources:  # Still provide starting points after an answer-generation failure.
            sources = [result.get("url", "") for result in results[:2]]  # Two starting points.
        for url in sources:  # Link out instead of dumping long excerpts into the report.
            lines.append(f"- [Source](<{url}>)")  # Actual retrieved URL.
        lines.append("")  # Separate issues.
    stages = {  # Attribute operational failures without blaming the wrong provider.
        name: sum(row["error_stage"] == name for row in rows)  # This stage's failures.
        for name in ("search", "answer", "judge")  # All pipeline stages.
    }  # End error counts.
    lines.extend([  # Brief interpretation rules and model identity.
        "---", "",  # Methodology footer.
        (  # Keep stage attribution explicit.
            f"**Errors:** Search {stages['search']}, answer {stages['answer']}, "  # Task errors.
            f"judge {stages['judge']}."  # Evaluation errors.
        ),  # End attribution.
        "All attempts count. Judge errors are ungraded, not wrong answers.",  # Denominator.
        "Partial, unsupported, and abstained answers remain unresolved.",  # Outcome semantics.
        "Grades are automated. Audit successes and failures (at least 10%).",  # Human check.
        "A separate grading model helps, but automated grades still need human review.",  # Limit.
        f"Answer model: `{ANSWER_MODEL}`. Judge: `{JUDGE_MODEL}`.",  # Fixed model snapshots.
    ])  # End interpretation notes.
    return "\n".join(lines) + "\n"  # Return the complete report.

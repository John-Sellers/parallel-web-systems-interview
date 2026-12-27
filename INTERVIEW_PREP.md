# Prepare for the customer eval interview

## What to demonstrate

The invitation explicitly asks you to build a small eval, demo it, recommend an approach, extend it live, and explain every line. My preparation advice is to practice those as one connected story: **customer decision → representative cases → evidence → tradeoff → next experiment**. The criteria below are preparation hypotheses, not a disclosed Parallel scoring rubric.

Practice explaining how a customer would use the output. A support assistant needs different evidence than a sales-enrichment workflow. A strong opening names the decision, the cost of a wrong result, and the constraint that drives your recommendation.

Example: “The customer's hotel concierge needs accurate museum-entry advice. I tested whether one Search call returns enough evidence to distinguish free admission from required reservations, at the correct location. I compared two modes while keeping questions, queries, result count, and excerpt budget fixed. I reviewed the excerpts against a rubric and will show both a useful result and a limitation.”

The current pipeline generates a cited answer and grades it against the verified answer, rubric, and retrieved evidence. Explain that GPT-5.6 Luna answers for fast/turbo, GPT-6 Astra answers for basic/advanced, and the separate GPT-5.4 checker stays fixed for every pair. Inspect its grades yourself; a model agreeing with an answer is not independent verification. Keep each pair fixed across repeats. Since a pair can change both Search and the answer model, do not credit Search alone for a score change. Fast versus turbo, or basic versus advanced, keeps the answer model fixed.

## Before interview day

1. Run the one-case API check from the README on the machine and network you will use. Confirm account credits in the platform. A successful historical call is useful evidence, but run a fresh check before the exercise.
2. Read each implementation file. Explain each function without AI assistance, then change one query and rerun a single case.
3. Review flagged cases and spot-check successes in the saved report. Confirm both answer correctness and citation support. A useful source does not have to match the dataset's reference URL.
4. Rehearse one mock brief below under a real 30-minute timer. Close the AI chat afterward and explain the resulting code aloud.
5. Keep a saved report ready for the demo if network access fails. Clearly identify saved results and live calls.

## The 30-minute independent window

| Minutes | Deliverable |
| --- | --- |
| 0–3 | Write the customer decision, constraints, and assumptions in a short note. Decide whether the brief asks for retrieval evidence or final answers. |
| 3–8 | Write 4–6 cases with expected outcomes and rubrics. Include common work, a hard constraint, an ambiguous input, and a case requiring rejection or uncertainty. Manually verify reference facts where possible. |
| 8–12 | Adapt requests to the scenario. Validate with `--dry-run`, then run one live case. Inspect actual URLs, excerpts, errors, and warnings before batching. |
| 12–19 | Run a baseline and one deliberate change. Mode is an easy choice. Keep the other request fields and evaluation rules fixed. |
| 19–24 | Review evidence using the rubric. Identify at least one useful result and one limitation. Record errors, latency, and call counts. |
| 24–28 | Write a short recommendation: choice, measured evidence, tradeoff, uncertainty, and next experiment. |
| 28–30 | Rehearse the first two minutes, open key files and report, and stop adding features. |

If you discover bad configuration, fix it and rerun both conditions. Keep development cases separate from at least one untouched case so your improvement is not only tuning to examples you already saw. If time is short, one reviewed baseline is more useful than several configurations you cannot assess.

For an ambiguous customer brief, write down your assumptions and make reasonable progress during the independent window. At the start of the live session, explain which clarification would most affect your recommendation.

## Turn a scenario into an eval

Fill in this short customer note before writing cases:

```text
User and workflow:
Decision this eval will inform:
What counts as a correct result:
Acceptable sources and time period:
Hard constraints (latency, budget, geography, entity/version):
Most costly failure:
Assumptions I could not confirm:
What this experiment will and will not measure:
```

Each dataset row separates the customer question from the API inputs and evaluation labels:

```json
{
  "id": "case-01",
  "question": "A realistic customer question",
  "objective": "Find evidence for the customer's specific information need, with relevant context.",
  "search_queries": ["entity topic key constraint"],
  "expected_answer": "A manually checked answer, or an explicit description of acceptable uncertainty.",
  "reference_urls": [],
  "rubric": "The facts and source requirements needed for sufficient evidence."
}
```

Write actual keyword queries, usually 3–6 words, with the entity named. Do not copy the full question into both request fields. Gold labels guide grading, not search or answer generation. Reference URLs document the expected answer; they do not determine whether the generated answer is correct.

For time-sensitive facts, record the date and reference source. The publication date of a page alone does not prove the relevant claim is current. If you cannot verify a reference answer, mark it provisional in your note and avoid presenting the result as accuracy against verified truth.

## Metrics you should be able to defend

| Metric | Meaning | Common mistake |
| --- | --- | --- |
| Reference hit@k | At least one listed page was retrieved in the first k results | Calling it correctness or web recall |
| Sufficient-evidence rate | Fraction of reviewed cases meeting the full evidence rubric | Counting a title or keyword mention as support |
| Precision@k | Fraction of the first k results manually labeled relevant | Substituting domain matches for relevance; decide how to handle fewer than k results |
| Known-item recall | Fraction of a finite verified target set found | Claiming recall without a defined target set |
| Answer correctness | Generated answer meets checked reference requirements | Scoring retrieval instead of the actual answer |
| Citation support | Claims are supported by cited excerpts | Checking only that a citation exists |
| Latency | Observed elapsed request or end-to-end time, labeled explicitly | Claiming a meaningful p95 from five examples |
| Cost | Paid calls and verified unit prices, plus any LLM usage | Reporting Search cost as the cost of a full agent |

A try passes only when all needed facts are right and the search results back them up. Missing details, wrong answers, missing proof, and not enough information do not pass. Errors count too. If the checking AI fails, the report says “Could not check.” Review some AI checks yourself. Repeating a question shows whether its results vary; it does not test more kinds of questions.

When a result disappoints, distinguish the failure: bad query, wrong entity/version, missing page, missing excerpt detail, stale fact, synthesis mistake, grading mistake, or API/network error. The distinction determines the next change.

## A concise demo

Plan a five-minute opening; let the interviewer steer afterward.

For a rehearsal of the full 45-minute session, reserve roughly five minutes for that opening, ten for questions about the eval and code, twenty for an extension and validation, and ten for discussion and your questions. This is a practice allocation, not a schedule provided by Parallel.

1. **Customer and decision, 45 seconds:** explain what useful output means and name your assumptions.
2. **Experiment, 60 seconds:** show cases and rubric. Name the baseline and the single variable you changed.
3. **Evidence, 90 seconds:** show the comparison and inspect a strong example and a weak one. Separate automatic diagnostics from your manual review.
4. **Recommendation, 45 seconds:** connect the measured tradeoff to the customer constraint.
5. **Code and extension, 60 seconds:** show the request builder, runner, and grader. Point out where the next change belongs.

Recommendation template:

> I recommend [configuration or next pilot] for [workflow], because [reviewed result: X/Y cases] within [observed latency/cost constraint]. The main limitation is [specific failure and consequence]. This small experiment supports [narrow conclusion]. Before broader rollout, I would test [held-out workload or failure-focused experiment] against [explicit acceptance criterion].

If results are inconclusive, recommend the next experiment and explain why. Do not invent a winner. Keep any customer acceptance threshold separate from a threshold you selected for practice.

## Live extension drills

Practice each change in 5–8 minutes, explaining its purpose before coding.

| Request | Small implementation | What to explain |
| --- | --- | --- |
| “The latency budget is tighter.” | Add `turbo` to a fresh run; keep the dataset and rubric fixed. | Reassess quality and errors under the new constraint. |
| “Only official sources are allowed.” | Add `source_policy.include_domains` inside `advanced_settings` in the request builder. Log it with the request and rerun. | This is a hard corpus restriction; it may exclude useful pages. |
| “We need recent announcements.” | Add `source_policy.after_date` with a specific date; add date-sensitive gold cases. | Distinguish publication filtering from fresh page contents and current claim validity. |
| “Measure source quality.” | Add manual relevance/authority labels for each returned page. | State the label definition and denominator; do not equate a trusted domain with a supported claim. |
| “A correct page lacks the needed details.” | Increase `MAX_CHARS` in `src/eval.py` as a separate experiment, or add a bounded Extract step. | Keep retrieval failure separate from excerpt insufficiency. Verify Extract's current schema first. |
| “Improve answer quality.” | Inspect an incorrect answer against its cited excerpts; test one prompt change separately. | Distinguish missing evidence from synthesis mistakes; keep the gold answer out of answering prompts. |
| “We hit rate limits.” | Inspect the existing shared limiter, saved HTTP attempts, and Retry-After waits. | Each step has at most two retries; API failures stay visible if those retries fail. |
| “Process 100 cases.” | Use the existing worker pool and check failures and total run time. | Explain that running tests together reduces waiting, while account rate limits still apply. |

The harness runs tries together using `asyncio.to_thread()` and Python's built-in worker pool. Each try has its own `requests.Session`, then does Search → answer → check in that order. There is no extra setting for the number running at once. Shared request/token pacing and cooldowns keep workers from repeatedly hitting the same rate limit. Results appear as they finish; files keep the planned order.

Each selected question and mode runs three times by default, with the same inputs and fresh API calls. Compare each try's result and count questions that pass all three times. Use `answers.md` to read every full answer. The report's whole-run time shows the wait for all tests; answer time shows Search plus writing one answer, including pacing and retries. Added check times can overlap and are not whole-run time.

Explain it aloud: “We ask the same question three times. Each try searches, writes an answer, and checks it. While one waits, others keep going. Each keeps its own work, so they do not copy answers from one another.”

## Mock briefs

**A — NFC West fan research (start here).** A sports desk needs accurate answers about the 49ers, Seahawks, Cardinals, and Rams. Use low-effort questions for current head coaches, medium effort for completed-season winners and records, and high effort for complete head-coach histories and career honors. Explain the fixed season windows, regular-season-only records, and full-career Pro Bowl ranking rule. Show why a short stint can make Jerry Rice eligible for Seattle, why interim/co-head coaches matter, and why Pro Bowl season years differ from game calendar years. Start with `--effort low`, then inspect a high-effort failure instead of assuming one Search call can support an exhaustive history.

**B — Account research.** A sales team wants evidence that a company sells a B2B product, serves a specified market, and announced a relevant development in a defined time window. Create five company questions, including a similar-name company and one non-match. Keep discovery and verification distinct; a retrieved company is not automatically a qualified lead. Record source URLs and dates. If asked to assess Search, keep that as the experiment even if another product might later suit the workflow.

**C — Competitive monitoring.** A product manager wants evidence of recent competitor launches, excluding reprints and old announcements. Define the time window, event date versus publication date, and how to deduplicate multiple stories about one launch. Include a stale announcement and an ambiguous product name. Recommend how to validate monitoring coverage beyond a few manually selected examples.

## Questions to rehearse

- Why does this dataset represent the customer's workflow? Which important cases are missing?
- What stayed fixed, and what changed between runs?
- Why is your metric aligned with the decision? Show a case where the metric is misleading.
- What would make you change your recommendation?
- How would you distinguish retrieval failure from bad answer generation?
- What happens on a timeout, an empty response, a 401, a 422, or a 429?
- How do you avoid answer leakage, judging bias, and tuning only to visible examples?
- Which part did AI help write, and how did you verify it?
- If you had one more hour, what uncertainty would you resolve first?

Be precise about this implementation: each API step can retry twice after temporary failures. It follows Retry-After or uses a growing delay, shares the cooldown with sibling workers, and records every HTTP attempt. Bad credentials and missing credits stop immediately. An answer failing the fact check is never retried to raise the score.

A fixed test index follows every step in Python's built-in logging output; completion count is separate. The model and inputs stay fixed during retries. The harness still searches once per try, apart from retries; it does not follow up on missing evidence. A stronger model cannot use facts that Search never returned.

## Questions for the team

Choose two or three that interest you:

- What separates a strong initial customer eval from a successful production deployment here?
- How do deployed engineers turn customer failure cases into improvements for search and research teams?
- How is the role divided between customer discovery, implementation, and ongoing ownership?
- What does a deployed engineer own in the first 90 days?
- What commonly blocks a technically promising customer pilot from reaching production?

Official background: [Parallel careers](https://parallel.ai/careers), [Search quickstart](https://docs.parallel.ai/search/search-quickstart), and [Search evaluation guide](https://docs.parallel.ai/search/evaluating-search). Use the invitation as the source of truth for this interview's format.

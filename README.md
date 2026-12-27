# Parallel Deployed Engineer interview practice

A small customer-answer evaluation you can explain during the interview:

**Authored search queries → Parallel Search → OpenAI answer model → judge → report.**

The default dataset contains **14 NFC West questions**: four low-effort coach lookups, two medium-effort season comparisons, and eight high-effort history/honors investigations. The teams are the 49ers, Seahawks, Cardinals, and Rams.

## Run it

Run commands from the project root. Python 3.10+ is required; this workspace uses Python 3.12.3.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The workspace already has a `.venv`; activate it with `source .venv/bin/activate` before running the commands below. Keep `PARALLEL_API_KEY` and `OPENAI_API_KEY` in `.env.example`. Your OpenAI API account needs credits. Never paste keys into source code or reports.

The answer model is `gpt-5.4-mini-2026-03-17`; the separate grader is `gpt-5.4-2026-03-05`. These fixed versions preserve your selected GPT-5.4 mini / GPT-5.4 setup across Search comparisons. No local model download or additional SDK is needed.

```sh
python3 -m src.eval --limit 1 --dry-run
python3 -m src.eval --limit 1 --repeats 1
python3 -m src.eval --modes fast basic
```

Existing environment variables take precedence over `.env.example`. If an older `OPENAI_API_KEY` is already exported in your terminal, run `unset OPENAI_API_KEY` before starting the evaluation to use the file's value. The same rule applies to `PARALLEL_API_KEY`. An IDE may also provide environment variables to its run process.

`OPENROUTER_API_KEY` is not used. Credentials and authentication headers are excluded from saved artifacts, and `.env.example` is ignored by Git. The runner checks that both keys are present before API calls; a one-case run verifies account access and the complete workflow.

## Options and call counts

| Option | Meaning | Default |
| --- | --- | --- |
| `--cases` | Relative filename containing customer cases | `data/nfc_west.json` |
| `--effort` | Choose `low`, `medium`, or `high` question effort | All levels |
| `--modes` | Space-separated Parallel Search modes | `fast` |
| `--limit` | First N cases, not N API calls | All cases |
| `--repeats` | Full Search → answer → grade attempts per case and mode | `3` |
| `--dry-run` | Preview Search payloads and planned call counts | Off |

Each attempt makes one Search call, one OpenAI answer call, and one grading call. Every selected configuration runs **three times by default**. Failed stages skip later stages but still count as one of the three attempts. A one-case default run uses three Search calls and up to six OpenAI calls. Fourteen cases in the default `fast` mode use 42 Search calls and up to 84 OpenAI calls; selecting both `fast` and `basic` uses 84 Search calls and up to 168 OpenAI calls. Use `--repeats 1` for a single-attempt smoke test.

For a comparison across two Search modes:

```sh
python3 -m src.eval --modes fast basic
```

That plans 84 Search calls and up to 168 OpenAI calls. Start with one case before a comparison. Both services consume credits; the generated report separates application cost from grading overhead.

The same question, objective, authored search queries, Search mode, result/excerpt limits, model versions, prompts, output cap, and grading rules are reused across the three attempts. Each attempt makes fresh API calls and keeps its own evidence, answer and grade. An answer does not see earlier attempts. Search results and answers can vary even with fixed settings; matching wording alone does not establish correctness.

`--dry-run` prints each distinct Search request template once and shows the full repeated call count. It requires no credentials or connections and writes no files. The runner does not retry failed requests or change models automatically.

## What gets scored

The answer model receives only the question and retrieved titles, URLs, and excerpts. It must cite supplied URLs, preserve qualifications, and abstain when evidence is insufficient. It never sees the expected answer, rubric, or reference URLs.

The judge receives the generated answer, verified expected answer, rubric, and retrieved evidence. Its structured output contains a correctness verdict, an evidence-support flag, and a short assessment.

| Outcome | Meaning | Resolved? |
| --- | --- | --- |
| Correct | Fully correct and supported by cited retrieved evidence | Yes |
| Partial | Some required facts are missing | No |
| Incorrect | The answer contradicts the verified answer or rubric | No |
| Unsupported | Correctness was judged positively, but evidence/citations do not support it | No |
| Abstained | The model explicitly could not verify an answer | No |
| Search/Answer error | The corresponding stage failed | No |
| Ungraded | An answer was produced but its judge call failed | No |

Citation URLs must appear in the actual search results. They do **not** need to match `reference_urls`; those links document the gold answer's provenance rather than determine the score. An official team biography can support a coaching fact even when the dataset references a historical media guide.

**A larger, separate model grades the answers. Automated grades still need human review.** Manually check successes and failures against their excerpts before making a recommendation. Review examples from every effort level; the high-effort questions have more ways to be incomplete.

## Read the report

Open `runs/<timestamp>/report.md` in Markdown Preview. It shows resolution rates, errors, median customer-task latency, and estimated API spend by Search mode. Repeated runs also show the range of per-repeat resolution rates and how many questions resolved on **every** attempt. A small effort table separates low-, medium-, and high-effort results. A compact case table lists each attempt's outcome, such as `1: Correct · 2: Partial · 3: Incorrect`; unresolved cases show short answer, expected-answer and assessment previews. Full questions and uncut responses remain in the linked JSON.

Follow **Compare all answers and grades** for `answers.md`. It groups the complete answers and assessments for all three attempts under each question and Search mode, including successes, abstentions and errors. This file is for deeper inspection; `report.md` stays compact.

A question that resolves twice out of three counts as **2/3 attempts resolved**, and it does not count as correct on every attempt. Three matching wrong answers still count as **0/3 resolved**. There is no majority vote, best-answer selection, or extra model call to reconcile answers.

Follow **Open full responses** for `results.json`. Every attempt preserves the case, Search inputs and response, model prompts and responses, selected and served model versions, token usage and estimated costs, stage timings, verdict, and error attribution. Nothing is silently regraded or overwritten.

Customer-task time includes Search and answer generation. Grading time is recorded separately as evaluation overhead. API queuing is included in model-call timing. Search settings, model versions, prompts, and generation settings stay fixed within a run.

Cost estimates use published Search and OpenAI standard rates checked on December 27, 2026. OpenAI estimates use actual prompt/output token counts and cached-input discounts, including GPT-5.4's long-context tier when applicable. Missing usage or failed-Search billing remains **Unknown**. These are estimates rather than invoices. Customer-task cost includes Search and answering; grading cost is separate overhead. Zero resolved tasks have no meaningful cost-per-resolved figure. See [OpenAI pricing](https://developers.openai.com/api/docs/pricing).

The runner returns `0` when all stages completed, even if some answers were partial or incorrect; `1` when a per-case stage failed; and `2` for setup problems. Every attempted case stays in the resolution denominator, including errors and ungraded answers. A judge error does not mean the customer answer was wrong or that Parallel failed.

Files are saved after the run completes; interruption before then loses collected results. There are no automatic retries. Search uses a 30-second connect/read timeout. OpenAI calls use a 10-second connect timeout and a 120-second read timeout. These are not total-run deadlines.

## Understand the code

| File | Job |
| --- | --- |
| `src/eval.py` | Options, controlled pipeline, timing, and saved records |
| `api/search.py` | Credential loading and one Parallel Search call |
| `api/llm.py` | Answer/judge prompts, JSON schemas, and OpenAI calls |
| `utils/evaluation.py` | Citation checks, resolution policy, cost estimates, and report |

Functions retain type hints and brief inline comments. Files use relative string paths, `open()`, and `os.makedirs()`. Both HTTP APIs use `requests`; no additional model SDK is needed.

`K = 10` and `MAX_CHARS = 100_000` are in `src/eval.py`. The answer/judge model versions and 3,000-token output cap are in `api/llm.py`. Both use `reasoning_effort="none"`, temperature zero, and standard service pricing. Keep these settings fixed while comparing Search modes.

This is a controlled single-search pipeline with authored queries. It has no autonomous query generation, Extract loop, concurrency, closed-book baseline, or dashboard. It applies the answer-grading and experiment-control principles in [Parallel's evaluation guide](https://docs.parallel.ai/search/evaluating-search) without adopting a larger benchmark framework.

## NFC West practice cases

| Effort | Cases | What they test |
| --- | ---: | --- |
| Low | 4 | Current head coach of each team as of December 27, 2026 |
| Medium | 2 | Division winners for 2016–2025; each team's 2021–2025 regular-season records and combined totals |
| High | 4 | Each franchise's complete head-coach history, including former cities, interim/co-head coaches and return tenures |
| High | 4 | Each franchise's most decorated eligible player and the years of their honors |

Run one group:

```sh
python3 -m src.eval --effort low --modes fast basic
python3 -m src.eval --effort medium --modes fast
python3 -m src.eval --effort high --limit 1 --modes fast
```

`--effort` selects questions; `--modes` selects Parallel Search settings. `--limit` applies after the effort filter. An effort tag is authored metadata, not an API feature or a measured difficulty score.

Season windows are frozen: **2016–2025** for ten completed seasons and **2021–2025** for five. Records include all regular-season games, not just division games or playoffs. The unfinished 2026 season is excluded even if its division winner is already known.

Player ranking follows your chosen rule: **full-career Pro Bowl selections**, with **AP first-team All-Pro selections** breaking ties. A player must have appeared in a regular-season game for that franchise; honors with other teams count. Annual honors run through the completed 2025 season, and lifetime honors include those awarded by December 27, 2026. This allows Jerry Rice to qualify for Seattle through his 2004 appearances.

“All accolades” uses the explicit checklist in each question: Pro Bowls, AP All-Pro teams and major AP player awards, Walter Payton Man of the Year, Super Bowl wins/MVP, Bert Bell/PFWA MVP, NFL All-Decade/Anniversary teams, and the Pro Football Hall of Fame. College, weekly, team-specific and statistical-record honors are outside this checklist. Pro Bowl years refer to NFL seasons; a game played the following January or February has a different calendar year.

Each case contains a verified answer, grading rubric and reference URLs. The historical cases require complete lists, so the output cap is 3,000 tokens for every question and Search mode. One Search call may still fail to retrieve enough evidence for a full history or award list; an incomplete answer is a useful measured limitation.

See [dataset scope and source notes](data/NFC_WEST.md). NFC West is the only included dataset. Existing saved reports keep their original datasets and settings.

## Validation and references

```sh
python3 -m unittest discover -s tests -v
```

Tests are offline and cover label isolation, alternative sources, invented citations, abstentions, malformed model output, stage failures, repetition summaries, pricing boundaries, relative file output, and credential-free previews.

- [Parallel Search API](https://docs.parallel.ai/api-reference/search/web) and [pricing](https://docs.parallel.ai/getting-started/pricing).
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini), and [GPT-5.4](https://developers.openai.com/api/docs/models/gpt-5.4).
- [Interview rehearsal guide](INTERVIEW_PREP.md).
- [Historical developer-support review](PRACTICE_REVIEW.md). Existing retrieval-only reports remain historical and do not contain the new answer grades.

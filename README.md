# Parallel Deployed Engineer interview practice

A small customer-answer evaluation you can explain during the interview:

**Authored search queries → Parallel Search → OpenAI answer model → judge → report.**

The six fictional customer scenarios use verified facts about concerts, festival travel, museum visits, outdoor equipment, product care, and eclipse holidays.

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
python3 -m src.eval --limit 1
python3 -m src.eval --modes fast basic
```

Existing environment variables take precedence over `.env.example`. If an older `OPENAI_API_KEY` is already exported in your terminal, run `unset OPENAI_API_KEY` before starting the evaluation to use the file's value. The same rule applies to `PARALLEL_API_KEY`. An IDE may also provide environment variables to its run process.

`OPENROUTER_API_KEY` is not used. Credentials and authentication headers are excluded from saved artifacts, and `.env.example` is ignored by Git. The runner checks that both keys are present before API calls; a one-case run verifies account access and the complete workflow.

## Options and call counts

| Option | Meaning | Default |
| --- | --- | --- |
| `--cases` | Relative filename containing customer cases | `data/practice.json` |
| `--modes` | Space-separated Parallel Search modes | `fast` |
| `--limit` | First N cases, not N API calls | All cases |
| `--repeats` | Attempts per case and mode | `1` |
| `--dry-run` | Preview Search payloads and planned call counts | Off |

Each attempt makes one Search call, one OpenAI answer call, and one grading call. Failed stages skip later calls. A one-case default run uses one Search call and up to two OpenAI calls. Six cases and two modes use twelve Search calls and up to twenty-four OpenAI calls.

For a repeated comparison:

```sh
python3 -m src.eval --modes fast basic --repeats 3
```

That plans 36 Search calls and up to 72 OpenAI calls. Start with one case before a comparison. Both services consume credits; the generated report separates application cost from grading overhead.

`--dry-run` requires no credentials or connections and writes no files. The runner does not retry failed requests or change models automatically.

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

Citation URLs must appear in the actual search results. They do **not** need to match `reference_urls`; those links document the gold answer's provenance rather than determine the score. An artist's official tour page can support a concert date even when the dataset references a venue announcement.

**A larger, separate model grades the answers. Automated grades still need human review.** Manually check successes and failures against their excerpts before making a recommendation. For this six-case practice set, reviewing all six questions is practical.

## Read the report

Open `runs/<timestamp>/report.md` in Markdown Preview. It shows resolution rates, errors, median customer-task latency, and estimated API spend by Search mode. Repeated runs also show the range of per-repeat resolution rates. A compact case table groups repetitions; only unresolved cases get detailed answer/expected-answer comparisons.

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

`K = 10` and `MAX_CHARS = 100_000` are in `src/eval.py`. The answer/judge model versions and 1,500-token output cap are in `api/llm.py`. Both use `reasoning_effort="none"`, temperature zero, and standard service pricing. Keep these settings fixed while comparing Search modes.

This is a controlled single-search pipeline with authored queries. It has no autonomous query generation, Extract loop, concurrency, closed-book baseline, or dashboard. It applies the answer-grading and experiment-control principles in [Parallel's evaluation guide](https://docs.parallel.ai/search/evaluating-search) without adopting a larger benchmark framework.

## Practice cases

| Workflow | Decision | Verified source |
| --- | --- | --- |
| Concert listings | Both Oasis Cardiff dates and the venue | [Principality Stadium](https://www.principalitystadium.wales/2026/04/16/principality-stadium-shortlisted-for-two-awards-at-thestadiumbusiness-awards-2026/) |
| Festival holidays | A fallow year and the next scheduled festival | [Glastonbury](https://www.glastonburyfestivals.co.uk/info/) |
| Hotel concierge | Free admission versus required reservations | [Smithsonian](https://www.si.edu/visit/museums) |
| Camera rental | Whether a planned depth exceeds the camera's rating | [GoPro](https://gopro.com/en/us/shop/cameras/learn/hero13black/CHDHX-131-master.html) |
| Retail support | Material-specific bottle care and qualified advice | [Owala](https://owalalife.com/pages/faq) |
| Stargazing holidays | The right eclipse date, type, and region | [NASA](https://science.nasa.gov/eclipses/future-eclipses/) |

Each case records `verified_on`. Reference facts were checked on December 27, 2026. The Oasis and 2026 festival cases are historical audits; the eclipse case concerns a planned 2027 event. Recheck changing policies and guidance before an interview. This cross-industry sampler is not representative production traffic for any single customer.

## Validation and references

```sh
python3 -m unittest discover -s tests -v
```

Tests are offline and cover label isolation, alternative sources, invented citations, abstentions, malformed model output, stage failures, repetition summaries, pricing boundaries, relative file output, and credential-free previews.

- [Parallel Search API](https://docs.parallel.ai/api-reference/search/web) and [pricing](https://docs.parallel.ai/getting-started/pricing).
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini), and [GPT-5.4](https://developers.openai.com/api/docs/models/gpt-5.4).
- [Interview rehearsal guide](INTERVIEW_PREP.md).
- [Historical developer-support review](PRACTICE_REVIEW.md). Existing retrieval-only reports remain historical and do not contain the new answer grades.

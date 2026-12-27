# Parallel Deployed Engineer interview practice

A small customer-answer evaluation you can explain during the interview:

**Authored search queries → Parallel Search → OpenAI writes an answer → OpenAI checks it → report.**

The default dataset contains **14 NFC West questions**: four low-effort coach lookups, two medium-effort season comparisons, and eight high-effort history/honors investigations. The teams are the 49ers, Seahawks, Cardinals, and Rams.

## Run it

Run commands from the project root. Python 3.10+ is required; this workspace uses Python 3.12.3.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The workspace already has a `.venv`; activate it with `source .venv/bin/activate` before running the commands below. Keep `PARALLEL_API_KEY` and `OPENAI_API_KEY` in `.env.example`. Your OpenAI API account needs credits. Never paste keys into source code or reports.

Answer models follow [Parallel's recommended pairings](https://docs.parallel.ai/search/evaluating-search):

| Search mode | Answer model | Reasoning setting | Maximum output tokens |
| --- | --- | --- | ---: |
| `fast`, `turbo` | `gpt-5.6-luna` | `none` | 3,000 |
| `basic`, `advanced` | `gpt-6-astra` | `medium` | 8,000 |

The separate checker stays `gpt-5.4-2026-03-05` for every pair. Its reasoning setting is `none`, with a 3,000-token output cap. Astra needs room for both reasoning and the final answer; its request omits temperature. Each pair keeps the same settings across all three tries.

This compares whole Search-and-model pairs. A better score may come from Search, the model, or both. Comparing `fast` with `turbo`, or `basic` with `advanced`, keeps the answer model fixed. New models use the documented API IDs rather than dated snapshots; saved responses record the served model too. No model download or extra SDK is needed.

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
| `--repeats` | Full Search → answer → check tries per question and mode | `3` |
| `--dry-run` | Preview Search payloads and planned call counts | Off |
| `--verbose` | Show more detail for Search, answers, and checks | Off |

Each try starts with one Search call, one answer call, and one answer-check call. These are base counts; temporary failures may add up to two HTTP retries per reached API step. Every selected configuration runs **three times by default**. Failed stages skip later stages but still count as one of the three attempts. A one-case default run uses three Search calls and up to six OpenAI calls. Fourteen cases in the default `fast` mode use 42 Search calls and up to 84 OpenAI calls; selecting both `fast` and `basic` uses 84 Search calls and up to 168 OpenAI calls. Use `--repeats 1` for a single-attempt smoke test.

For a comparison across two Search modes:

```sh
python3 -m src.eval --modes fast basic
```

That plans 84 Search calls and up to 168 OpenAI calls. Start with one case before a comparison. Both services use credits. The report shows Search and answer costs separately from answer-check costs.

The same question, objective, authored search queries, Search mode, result/excerpt limits, model versions, prompts, output cap, and grading rules are reused across the three attempts. Each attempt makes fresh API calls and keeps its own evidence, answer and grade. An answer does not see earlier attempts. Search results and answers can vary even with fixed settings; matching wording alone does not establish correctness.

`--dry-run` prints each distinct Search request template once and shows the full repeated call count. It requires no credentials or connections and writes no files. The preview lists the selected answer-model pairs too. Temporary API failures are retried in a real run; a failed fact check is not. Models never change during retries.

## Tests run together

All selected tries are queued at once. Python's built-in worker pool starts the next try as soon as a helper is free. There is no setting for how many run at once.

Within one try, the steps stay in order: **Search → write an answer → check the answer**. While that try waits for a web reply, other tries keep working. We keep `requests`: `asyncio.to_thread()` runs its blocking calls in worker threads. Each try owns and closes its own `requests.Session`.

Results appear in the terminal as they finish. Saved files keep the planned question, mode, and try order. Running together does not change the three-try scoring rules. Rate-limit waits reduce bursts; retries can add HTTP calls.

## Rate limits and retries

Workers share one rate limiter for Search and one for each OpenAI model. The limiter spaces request starts using the API's reported request and token limits, with 15% room left over. Before headers arrive, it uses conservative starting values. Estimated text size is only used for pacing; bills use the API's actual token counts.

A temporary failure can retry **twice**, giving at most **three HTTP attempts per step**. This includes timeouts, connection failures, and HTTP 408, 409, 429, 500, 502, 503, and 504. The failed step retries with the same inputs and model; earlier successful steps are kept.

The retry loop follows `retry-after-ms` or `Retry-After`, including HTTP dates. Otherwise it waits longer between retries and adds a small random delay. A cooldown applies to other workers using the same service/model. Each retry may wait up to 60 seconds; if the server asks for more, the step stops instead of retrying early. Bad credentials, missing credits, and `x-should-retry: false` stop immediately.

Every HTTP attempt, reported limit, wait, status, and returned usage is saved. Missing retry billing stays **Unknown**. Retries are separate from asking each question three times. Wrong or incomplete answers are never rerun just to get a passing score. The limiter coordinates this process; other programs sharing the account can still cause rate limits.

## Terminal logging

Python's built-in `logging` package shows a fixed test index in the header. `[17/126]` means test 17 in the planned run. The same index follows its Search, answer, check, and retry messages, even if tests finish out of order. `done=20/126` separately counts finished tests. There is no extra “try 1” field in the message. Run-level messages use `[-]`.

```text
16:18:29 | INFO    | [17/126] Seahawks: current head coach | fast | Passed | answer time=2.100s | done=20/126
```

| Color | Meaning |
| --- | --- |
| Cyan — INFO | Run choices and saved file paths |
| Green — INFO | An answer passed |
| Yellow — WARNING | An answer did not pass, or an API is busy and will retry |
| Red — ERROR | Setup, Search, answer, or answer-check failure |

For detailed stage starts, completion times and retrieved-source counts:

```sh
python3 -m src.eval --effort low --limit 1 --verbose
```

Normal output stays short. `--verbose` shows when each step starts and ends, how long it takes, and how many sources Search finds. Full questions, answers, and responses stay in the saved files. Keys are kept out of both logs and files.

Colors appear in interactive terminals. Redirected log output is plain text, and `NO_COLOR=1` disables colors explicitly. Logs go to standard error; dry-run JSON payloads stay on standard output. To preview the logging without making API calls, add `--dry-run`.

## What gets scored

The answer model receives only the question and retrieved titles, URLs, and excerpts. It must cite the supplied URLs, keep important details, and say when there is not enough information. It never sees the expected answer, rubric, or reference URLs.

The checking AI receives the answer, checked answer key, scoring rules, and search results. It returns a result, says whether the sources back it up, and explains why.

| Result | Meaning | Passed? |
| --- | --- | --- |
| Passed | All needed facts are right and the cited sources back them up | Yes |
| Missing details | Some needed facts are missing | No |
| Wrong answer | The answer has wrong facts | No |
| Missing proof | The sources do not back up the answer | No |
| Not enough information | The AI says it cannot check enough facts to answer | No |
| Search failed / Answer failed | That step failed | No |
| Could not check | An answer was made, but its check failed | No |

The full JSON keeps the original score names, such as `Correct` and `Abstained`, so older saved data still works. Reports and terminal logs show the simpler names above.

Citation URLs must appear in the actual search results. They do **not** need to match `reference_urls`; those links document the gold answer's provenance rather than determine the score. An official team biography can support a coaching fact even when the dataset references a historical media guide.

**A separate AI checks each answer. Automated checks still need human review.** Manually check successes and failures against their excerpts before making a recommendation. Review examples from every effort level; the high-effort questions have more ways to be incomplete.

## Read the report

Open `runs/<timestamp>/report.md` in Markdown Preview. Start with **Quick results**: the answer model for each mode, passed tries, errors, middle answer time, and estimated cost. Answer cost includes Search and writing; total cost adds the checks. Extra HTTP calls and busy replies stay visible, even when retries recover. The report also shows how long the whole run took, scores for each effort level, and questions that passed on **every** try.

**Each question** lists all three results in one row, such as `1: Passed · 2: Missing details · 3: Wrong answer`. **What needs work** shows one short example for each question and mode that did not always pass.

Follow **Read each answer and why it passed or failed** for `answers.md`. It groups every full answer and check under its question and Search mode. A question that passes twice counts as **2/3**, not as a full pass on every try. Three matching wrong answers still count as **0/3**. No extra AI call picks a winner.

Follow **Open full saved data** for `results.json`. It keeps each question, exact Search request and response, AI prompts and responses, model versions, text usage, costs, step times, and errors.

Answer time counts Search plus writing the answer. It includes rate-limit waits, retries, and writing the answer, but excludes waiting for a local worker to start the try and checking the answer. Whole-run time includes waiting for all tries and checks to finish. Check times can overlap, so their sum is extra work, not extra time you waited. Search settings, models, prompts, and scoring rules stay fixed within each selected pair.

Cost estimates use Search and OpenAI prices checked on December 27, 2026. AI cost uses the amount of text each API reports, including discounts for reused input and higher rates for very long input. Missing cost data stays **Unknown**. These are estimates, not bills. Answer cost includes Search plus writing the answer. Checking costs are separate. If no tries pass, cost per pass is shown as `n/a`. See [OpenAI pricing](https://developers.openai.com/api/docs/pricing).

The command returns `0` when all steps finished, even if some answers did not pass; `1` when an API step failed; and `2` for setup problems. Every try counts in the score, including failures. A failed answer check does not prove the answer was wrong or that Parallel failed.

Files are saved after the run completes; interruption before then loses collected results. Temporary failures have bounded retries. Each Search HTTP attempt has a 30-second connect/read timeout. Each OpenAI HTTP attempt has a 10-second connect timeout and a 120-second read timeout. These are not total-run deadlines.

## Understand the code

| File | Job |
| --- | --- |
| `src/eval.py` | Options, controlled pipeline, timing, and saved records |
| `api/search.py` | Credential loading and one Parallel Search call |
| `api/llm.py` | Model/mode pairs, prompts, JSON schemas, and OpenAI calls |
| `api/http.py` | Shared rate limits, temporary-failure retries, and HTTP history |
| `utils/evaluation.py` | Source checks, pass rules, cost estimates, and reports |
| `utils/logger.py` | Shared terminal logger, colors, and short results |

Functions retain type hints and brief inline comments. Files use relative string paths, `open()`, and `os.makedirs()`. Both HTTP APIs use `requests`; no additional model SDK is needed.

`K = 10` and `MAX_CHARS = 100_000` are in `src/eval.py`. Model pairs and output budgets are in `api/llm.py`. Retry bounds and pacing are in `api/http.py`; no new command options are needed. All models use standard service pricing.

Each try uses one Search call with queries we wrote. Tries run together through Python's worker pool. The project does not write its own queries, fetch extra pages with Extract or include a dashboard. It applies the answer-grading and experiment-control principles in [Parallel's evaluation guide](https://docs.parallel.ai/search/evaluating-search) without adopting a larger benchmark framework.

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

Each case contains a verified answer, grading rubric and reference URLs. Historical cases require complete lists. Luna has a 3,000-token output cap; Astra has 8,000 tokens for reasoning and its answer. One Search call may still fail to retrieve enough evidence for a full history or award list; an incomplete answer is a useful measured limitation.

See [dataset scope and source notes](data/NFC_WEST.md). NFC West is the only included dataset. Existing saved reports keep their original datasets and settings.

## Validation and references

```sh
python3 -m unittest discover -s tests -v
```

Tests run offline. They check that tries overlap, use separate connections, and save results in order. They also cover scoring, simple display names, timing, colors, hidden keys, fixed repeated inputs, API failures, cost math, and previews without API calls.

- [Parallel Search API](https://docs.parallel.ai/api-reference/search/web) and [pricing](https://docs.parallel.ai/getting-started/pricing).
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [GPT-5.6 Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna), [GPT-6 Astra](https://developers.openai.com/api/docs/models/gpt-6-astra), and [rate limits](https://developers.openai.com/api/docs/guides/rate-limits).
- [Interview rehearsal guide](INTERVIEW_PREP.md).
- [Historical developer-support review](PRACTICE_REVIEW.md). Existing retrieval-only reports remain historical and do not contain the new answer grades.

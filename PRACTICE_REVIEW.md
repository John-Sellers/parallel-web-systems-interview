# Worked practice review

This review documents the previous Python/SQLite practice dataset. The default dataset now contains six non-developer customer scenarios; the figures below do not apply to those new cases.

Run: December 27, 2026. Raw artifacts: [report](runs/practice-comparison/report.md), [per-call results](runs/practice-comparison/results.jsonl), and [configuration snapshot](runs/practice-comparison/config.json).

This historical run used the earlier runner with mode-order rotation and separate configuration/JSONL files. The simplified runner now uses the supplied mode order and saves `results.json` plus `report.md`. The original observations and files below are preserved.

These are real API results using the existing `.env` key. One preflight request and ten comparison requests succeeded. Six offline checks also passed. This review was prepared by the AI assistant after inspecting returned excerpts and the gold labels; it is not a blinded or independent human evaluation. Regrade it yourself as interview practice.

## Observations

Same five cases, hand-authored search inputs, five-result cap, 8,000-character excerpt budget, and one request per case per mode. Only the mode changed. Mode order rotated across cases. Each mode ran once per case; there is no estimate of run-to-run variance.

| Observation | fast | basic |
| --- | ---: | ---: |
| Successful requests | 5/5 | 5/5 |
| Automatic reference hit@5 | 3/5 | 3/5 |
| Assistant-reviewed sufficient evidence under the supplied rubrics | 5/5 | 5/5 |
| Median observed request latency | 0.361 s | 0.494 s |
| Observed latency range | 0.325–0.455 s | 0.485–0.595 s |

The evidence grades below assess factual sufficiency. Official sources are preferred in the practice scenario; they are not a mandatory condition in the dataset's grading rubrics. The first fast result uses a secondary tutorial. If official sources become mandatory, change the rubric before the next experiment and reassess the existing observations under that separate rule.

| Case | Mode | Grade (0–2) | Evidence and justification |
| --- | --- | ---: | --- |
| python-toml-read | fast | 2 | First result, [Real Python](https://realpython.com/python311-tomllib): excerpts establish Python 3.11 standard-library availability, `tomllib.load`, and binary file input. Adequate factual evidence; secondary source. |
| python-toml-read | basic | 2 | First result, [Python 3.11.11 docs](https://docs.python.org/release/3.11.11/library/tomllib.html): binary file requirement and reading example are present. Version is compatible with 3.11. |
| python-toml-false-premise | fast | 2 | First result, [Python docs with an alternate URL](https://docs.python.org/3.11//library/tomllib.html): explicitly states that writing is unsupported and names alternatives. |
| python-toml-false-premise | basic | 2 | First result contains the same explicit writing limitation and alternatives from Python's documentation. |
| sqlite-returning-version | fast | 2 | First result, [SQLite documentation](https://sqlite.org/lang_returning.html): identifies introduction in 3.35.0, enough to rule out support in 3.34. |
| sqlite-returning-version | basic | 2 | First result contains the same introduction version and date. |
| sqlite-returning-order | fast | 2 | First result, [SQLite documentation](https://sqlite.org/lang_returning.html): explicitly says RETURNING output order need not match mutation order. |
| sqlite-returning-order | basic | 2 | First result contains that ordering limitation, including the arbitrary-order caveat. |
| python-toml-input-types | fast | 2 | First result, [Python docs](https://docs.python.org/3.11/library/tomllib.html?highlight=toml): distinguishes a binary file object for `load` from a string for `loads` and states both return dictionaries. |
| python-toml-input-types | basic | 2 | First result contains both input requirements and return types. |

## The most useful demo example

The automatic reference metric misses two cases in each mode, even though the excerpt review finds enough evidence. There are distinct explanations:

- For `python-toml-read`, fast finds a useful tutorial. Basic finds the official page under a `/release/3.11.11/` path, while the listed reference uses `/3.11/`.
- For `python-toml-false-premise`, both modes return official documentation with a doubled slash in the page path. The simple matcher preserves that path and therefore records a miss.

The metric has a deliberately explicit page-matching rule. These observations expose its limitations. Keep the original run unchanged. An appropriate next step would be to curate verified equivalent reference URLs, version the labels, and rescore both modes consistently. Do not collapse arbitrary versions or all repeated slashes globally: document identity and URL semantics can differ across sites.

Show the raw URL, the matching function, and the supporting excerpt. Explain why retrieval quality and matching-policy failures need different fixes.

## A defensible practice recommendation

> For the next developer-support pilot, I would start with fast mode: both modes returned sufficient factual evidence on these five practice cases, and fast had lower observed request latency. This experiment does not establish a general quality advantage. Basic returned official evidence for the TOML-reading case where fast relied on secondary sources. Before choosing a production configuration, I would expand to independent, representative questions, set an explicit source-authority requirement, and repeat the comparison. If the workflow generates answers, I would then evaluate that complete path.

The most valuable next experiment is a broader held-out set, including genuinely ambiguous questions, missing evidence, current-version changes, and source-authority constraints. This small dataset is correlated and all cases received full evidence grades, so it does not discriminate difficult failure modes well.

## Rehearsal task

Explain the reference-matching discrepancy aloud in two minutes. Then write two harder cases, choose a success criterion before running them, and compare the two modes without changing your existing questions or grading rules mid-run. Finally, inspect the flagged cases in a fresh report and record your evidence grades in your notes.

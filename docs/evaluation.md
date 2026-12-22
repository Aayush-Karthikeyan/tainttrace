# Evaluation plan

## Data and comparisons

OWASP documents Java Benchmark v1.2, and the upstream repository lists `expectedresults-1.2.csv`. Pin the source revision and label file together. Use source and labels offline under their upstream terms. Keep the application unbuilt and unexecuted, and keep the label file outside the investigation root. [OWASP Benchmark](https://owasp.org/projects/benchmark) · [BenchmarkJava](https://github.com/OWASP-Benchmark/BenchmarkJava)

Use the same snapshots, rules and normalized findings across four arms.

| Arm | Approach |
| --- | --- |
| A | Semgrep CE alone. Keep every in-scope finding for review. |
| B | One model call using the reported file and scanner finding. |
| C | One model call with deterministic cross-file context and the same verdict schema. |
| D | Bounded LangGraph investigation with validated evidence and deterministic verdict guards. |

Use the same model, settings and verdict definitions in B through D. Record the context and tool budgets, and compare C with D under a matched total source-context budget where feasible. This tests whether follow-up evidence retrieval adds value beyond providing more source. Compare the full workflow with and without the deterministic guard offline to measure its effect. Use paired, semantics-preserving name changes in isolated fixtures to measure sensitivity to misleading helper names. Keep related cases and variants in the same split, and verify that each pair has the same label.

Use a fixed seed and separate development from held-out cases before model tuning. The harness may use labels to stratify and score. Model prompts, files available to tools and investigation metadata must exclude labels. Check identifiers, fixture paths, comments and scanner messages for answer leakage before evaluating. Log any changes to the evaluation inputs and preserve behavior when redacting them.

## Scoring

- At case level, an in-scope scanner hit counts as a positive for A. For the end-to-end review queue, a case remains positive if any in-scope hit is kept or requires review. Dismiss it only if every in-scope hit has been dismissed. Track scanner misses, scanner errors and classifier dismissals independently.
- Report the case-level confusion matrix, true-positive rate/recall, false-positive rate, precision and F1 for both the scanner and final review queue. Report the triage verdict distribution by true label on scanner-hit cases. Include denominators, and mark rates undefined when the denominator is zero.
- Among scanner-hit benchmark positives, report retention (at least one finding kept or requiring review) and incorrect dismissal (all in-scope findings dismissed). Report `NEEDS_REVIEW` and the automated decision coverage on all triaged findings. Include timeouts and invalid model outputs in review totals with their reasons.
- Audit citation accuracy for both the cited span and whether it supports the claim. Measure latency, tool calls, input and output tokens when available, and paid API cost if applicable. Save dataset and rule revisions, exact model identifier, prompts, settings, split seed and run metadata.

Checkpoint 2D exercised the verdict guard on controlled source fixtures. Its automated acceptance
currently covers only literal Java string concatenation for an exact alert from the bundled rule
with a verified scan binding. Track unsupported rules and missing bindings in coverage denominators
when evaluating the complete review workflow. Score automated acceptance and human decisions
separately. The held-out split remains reserved for Phase 3.

## Feasibility pilot

1. Select up to 20 CWE-89 development cases with seed `42`, aiming for ten cases per label where available. Group related cases before splitting, keep all held-out cases untouched, and record selection and exclusions.
2. Run a pinned Semgrep CE ruleset against the selected sources. Validate scanner JSON, map hits to case IDs and report missed, skipped and errored cases. Use matched positives and negatives where the scan yields both, and report if a group has no hits.
3. Run one serial inference at a time on the selected scanner-hit cases. Start with the installed `qwen2.5:7b` and a 4,096-token context. Log cold and warm latency separately, and send timeouts or invalid responses to review. Record the actual sample size and source truncation. [Ollama Qwen2.5 tags](https://ollama.com/library/qwen2.5/tags) · [Context length](https://docs.ollama.com/context-length)
4. Produce one reproducible baseline report showing scanner coverage, verdicts, evidence spot checks, latency and peak memory. Use the pilot to size the later experiment. Its outcomes are development data.

The Phase 0 review verified the abstract of a preprint on missing helper implementations in SAST triage. Its focus supports testing whether retrieving an implementation improves review decisions. [Liu et al., arXiv:2612.00086](https://arxiv.org/abs/2612.00086)

## Phase 1B development run

The pilot pins OWASP BenchmarkJava source and GPL-2.0 notices at revision
`86d670ff5ef683a73ba81926c7ba69412e77d364`. The expected-results CSV is checked by digest. The
source-only preparation groups the 504 CWE-89 cases by their sets of input and SQL-call APIs before
choosing 20 development cases with seed `42`. The frozen manifest records the selected IDs,
source hashes, case families and SQL call-site lines. The pilot has ten positives and ten negatives.
It reserves 112 cases in disjoint groups, with 69 positives and 43 negatives. The other 372 cases
remain in the development pool. This grouping limits overlap between similar API patterns.
Variations with different API signatures can still share implementation patterns.
[OWASP BenchmarkJava](https://github.com/OWASP-Benchmark/BenchmarkJava)

Semgrep CE 1.190.0 runs the unchanged `jdbc-sqli` and `tainted-sql-from-http-request` rules from
revision `bcee624f7732fd29d7fea9a3256a4aa9d3a9bbe3`. The setup checks both rule digests and
keeps the rules and notices local under the Semgrep Rules License v1.0. The mapper checks the
exact frozen path, the configured CWE-89 rule, valid source bounds, and overlap with a SQL
call-site line indexed independently from the scanner. This line-level heuristic supplies the
scoring scope. A case label remains the reference for the benchmark case.
[Semgrep rules](https://github.com/semgrep/semgrep-rules) · [Semgrep Rules License](https://semgrep.dev/legal/rules-license/)

The scanner evaluated 20/20 cases with 21 eligible alerts across 16 cases. It reported zero
skipped cases, zero errors and zero rejected finding locations. On this balanced development
sample, its case counts were 9 true positives, 7 false positives, 3 true negatives and 1 false
negative. Precision was 9/16 (56.25%), recall 9/10 (90%), F1 18/26 (69.23%), and false-positive
rate 7/10 (70%). The false negative was a scanner miss. These measurements describe this
development sample and its two rules.

### Local Qwen baseline results

Ollama 0.40.25 ran the installed `qwen2.5:7b` model locally. The run used one request per
finding, a 4,096-token context, a 180-token generation cap, temperature 0 and seed `42`.
The model received cropped, redacted source excerpts with original line numbers on all 21
requests. The scorer accessed labels only after inference. Schema-valid output still had to pass
exact citation checking. Median request latency across the full comparison was 33.59 seconds.

The cold smoke request took 37.81 seconds. The two warm requests took 32.21 and 31.36 seconds.
Ollama reported zero GPU memory for the model during the smoke test. It returned schema-valid
responses for all three requests, and all three entered review after evidence checking.

Across the full comparison, Ollama attempted 21/21 findings. It returned schema-valid
`TRUE_POSITIVE` proposals for every alert. One proposal passed evidence validation. Twenty
findings (20/21, 95.24%) required review. Four had invalid citations and sixteen lacked sufficient
in-range evidence. Automated coverage was 1/21 (4.76%). Both review queues had the same case-level
counts and rates. Both retained 9/9 scanner-hit positives, incorrectly dismissed 0/9 and shared
the same scanner miss. These are development measurements from a balanced sample. Held-out source
was used for grouping only.

The ignored local artifacts are `datasets/benchmarkjava/scorer/manifest.json`,
`artifacts/benchmark-scanner.json`, `artifacts/benchmark-ollama-trace.json` and
`artifacts/benchmark-comparison.json`. Reproduction commands are in the [README](../README.md).

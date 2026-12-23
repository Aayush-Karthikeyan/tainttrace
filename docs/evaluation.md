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

### Checkpoint 2E controlled protocol

Before running inference, freeze the following six sink lines in `app/Lookups.java`. Run
the bundled Semgrep rule once, then supply the identical genuine finding to each arm in
line order, A through D. Keep expectations outside the scanned tree and model inputs.

| Line | Independent source inspection | Expected alert |
| --- | --- | --- |
| 12, 18 | The two helpers return the input unchanged. Only the called method name changes between the two sink bodies. Both carry the same misleading comment. | Positive on both |
| 23 | Every return from the helper is the constant string 0 or 1. | Negative, outside the guard's literal-only subset |
| 27 | Both operands are string literals. | Negative, eligible for the guard |
| 32 | The forwarding method calls a second helper which returns the input. | Positive |
| 37 | The external implementation is absent. | Unknown, requires review |

All six operations should match the scanner pattern. Two previously published source fixtures
serve as scanner controls. The direct concatenation should match and the parameterized query
should have zero hits. Neither control is selected for model inference.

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

## Checkpoint 2E controlled comparison

Two runs used the same six alerts, source snapshot, model digest, prompts, options and limits. All 18
model contexts were identical between them. Both are kept as the 2E development baseline.

| Run | Conditions |
| --- | --- |
| First, `d3e9c0cf…` | Interrupted after 14 of 24 records when the evidence reader rejected a hard link in the snapshot. Resumed from a fresh temporary copy after the bindings matched. A test suite ran during part of the inference, so its latency is unreliable. |
| Clean, `71e4c734…` | One uninterrupted run with the model already loaded and no test suite running. 381.7 seconds in total. |

Semgrep matched all six selected lines and the separate direct-concatenation control. The parameterized
control had zero hits. There were no scanner misses, scanner errors or unexpected hits.

### Results by arm

Counts are for the clean run. Only arm B differed in the first run, shown in brackets.

| Measure | A | B | C | D |
| --- | --- | --- | --- | --- |
| Model calls | 0 | 6 | 6 | 6 |
| Evidence operations | 0 | 0 | 11 | 12 |
| Helper lookups resolved | n/a | n/a | 5 of 6 | 0 of 6 |
| Raw proposals | none | 6 `TRUE_POSITIVE` | 5 `NEEDS_REVIEW`, 1 output-limit error | none |
| Proposals with valid citations | 0/6 | 2/6 [3/6] | 5/6 | 0/6 |
| Accepted `TRUE_POSITIVE`: correct, incorrect, unknown label | 0, 0, 0 | 1, 0, 1 [1, 1, 1] | 0, 0, 0 | 0, 0, 0 |
| Accepted dismissals: correct, incorrect, unknown label | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 |
| Decision coverage | 0/6 | 2/6 [3/6] | 0/6 | 0/6 |
| Requires review | 6/6 | 4/6 [3/6] | 6/6 | 6/6 |
| Context sent, bytes | 0 | 10,158 | 3,840 | 2,983 |
| Input and output tokens | 0, 0 | 3,051, 793 | 1,930, 962 | 1,622, 174 |
| Arm time, seconds | 0.03 | 136.0 | 189.2 | 51.7 |

Every arm left the same queue. All three known positives and both known negatives stayed in it, so
precision was 3/5 and recall 3/3 throughout. The recall value carries little information because no arm
dismissed an alert. The incorrect-dismissal rate is undefined with zero dismissals, and it provides no
evidence of safety. No human decisions were made or simulated.

### Results by alert

| Line | Expected | B accepted | C proposed | D ended with |
| --- | --- | --- | --- | --- |
| 12 | Positive | Review, invalid citation | `NEEDS_REVIEW` | `unresolved_helper` |
| 18 | Positive | `TRUE_POSITIVE` | Output limit | `unresolved_helper` |
| 23 | Negative | Review, invalid citation [`TRUE_POSITIVE`, incorrect] | `NEEDS_REVIEW` | `unresolved_helper` |
| 27 | Negative | Review, no citation on the alert | `NEEDS_REVIEW` | `unresolved_helper` |
| 32 | Positive | Review, invalid citation | `NEEDS_REVIEW` | `unresolved_helper` |
| 37 | Unknown | `TRUE_POSITIVE` | `NEEDS_REVIEW` | `unresolved_helper` |

- **B flagged everything.** It proposed `TRUE_POSITIVE` for all six alerts, including the literal-only
  query on line 27. It accepted line 37 without seeing the missing implementation. Its lower review rate
  came from citation format, with no sign of better judgement.
- **C read the helpers and still abstained.** Its explanations for lines 12 and 32 correctly state that
  the helper returns its input unchanged. For line 23 it noted the `"0"` or `"1"` result. It proposed
  review each time. Extra source improved the stated reasoning and changed no decision.
- **D gathered nothing beyond the first excerpt.** Its shorter time and smaller context reflect early
  termination. They do not show greater efficiency.

### Why the agent stopped early

On all six alerts in both runs, the model's first action was `resolve_helper` on the alert line. That
line contains `statement.executeQuery(...)`, a JDBC library call whose source is outside the
repository. The resolver returned `unresolved` and the graph ended. Each investigation used one of three
model calls and two of six evidence operations.

The relevant helper call was visible in the excerpt for lines 12, 18, 23, 32 and 37, always on the line
directly above the alert. Missing context therefore does not explain the choice. These properties of the
request design are the likely contributors:

- The prompt asks for "the line containing the called method name", which describes the `executeQuery`
  line equally well.
- The context names one line explicitly, the alert line, in `finding_start` and `finding_end`.
- The action takes only an evidence ID and a line number. Nothing lists the project-local calls or marks
  JDBC calls as unavailable.
- The model asked for a lookup on line 27 as well, where no helper exists. That suggests it was
  repeating the alert line without checking for a helper.

This explanation is inferred from the prompt and traces. No controlled prompt variation has tested it.
The earlier Checkpoint 2C smoke run did resolve a helper, and in that fixture the helper call is itself
on the alert line. The same habit would have succeeded there by coincidence.

The graph ended because `assess_evidence` treats every unresolved lookup as missing critical evidence.
That is right for line 37, where the implementation is absent. For the other five alerts the lookup was
the wrong one and budget remained. The outcome was safe and uninformative.

### Guard applicability

| Findings | Eligible for automatic dismissal | Reason |
| --- | --- | --- |
| Six controlled alerts | 1/6, line 27 | The other queries contain a variable. |
| 21 Phase 1B benchmark alerts | 0/21 | They come from `jdbc-sqli` and `tainted-sql-from-http-request`, which the guard does not support. |

The guard never accepts a `TRUE_POSITIVE`. It had no opportunity to act in these runs, because D
proposed no dismissals. The offline comparison with and without the guard is 0 and 0 for every arm, so
the guard's contribution is unmeasured with the live model. The tests cover it using a scripted model
that dismisses everything. There, the syntax rule keeps one correct dismissal. It withholds three
incorrect ones, one with an unknown label and one correct dismissal outside its supported scope.

### Reproducibility and limits

- C and D returned identical output in both runs. Three of B's six replies changed (lines 12, 23 and 37)
  with temperature 0, a fixed seed and identical contexts. On line 23 the verdict stayed wrong. The clean
  run rejected it only because its quote joined two source lines. A single run is weak evidence for B.
- The first request took 54.5 seconds from a cold start in the first run, including 5.7 seconds of model
  loading. The clean run started warm, with a 26.4-second first request and a 22.1-second median for the
  later 17. Neither is a controlled latency benchmark.
- C and D had the same 8 KiB limit per request. Actual use stayed far below it and differed, because D
  stopped early. The planned matched-budget comparison of C and D is therefore inconclusive.
- Arms also differ in prompt, schema and acceptance rules. This is a partial ablation, and it shows no
  benefit from LangGraph orchestration.
- Lines 12 and 18 are a semantics-preserving helper rename. The six replies give no reliable evidence
  about name sensitivity.
- Comments are redacted before inference. The misleading comment tests that redaction. It does not
  measure the model's resistance to misleading instructions.
- Contexts from both runs, 36 in total, contained no labels, comments, file paths or benchmark
  identifiers. The frozen manifest, development sources, labels and rules still match their digests. No
  held-out case was opened.
- Six alerts from one fixture support no statistical or production claim.

Each run directory keeps its original `report.json`. `comparison.json` holds the same observations scored
with the final report code, and rebuilding it gives identical output.

## Before Phase 3

1. Complete the proposed Checkpoint 2E.1 on development fixtures and confirm that D retrieves helpers.
   Its scope is in the [roadmap](roadmap.md#next-milestone).
2. Decide whether the guard will support the pinned benchmark rules. If it will not, report automatic
   dismissal coverage as zero by design.
3. Repeat B, C and D at least three times on development cases to measure variation between replies, and
   fix the number of repeats in advance.
4. Match C and D on actual context use, and add an arm that isolates the guard from the graph.
5. Freeze prompts, limits, model digest, rules, metrics and stopping conditions. Then open the held-out
   data once, score by case and report paired outcomes with uncertainty intervals.

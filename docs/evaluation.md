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

## Checkpoint 2E.1 evidence requests

**Result.** Helper implementations are now retrieved, because the graph requires it. The model never asked
for one on its own. No arm D decision was accepted, and classification accuracy did not improve.

### Runs

Five new runs used the same Qwen model digest, options and base limits as Checkpoint 2E. All are kept,
including the two designs that failed. The 2E runs are unchanged.

| Run | Alerts | Agent design | Conditions |
| --- | --- | --- | --- |
| `5feb8d8d…` | Original six, all arms | 1. Candidate list | Battery at 28% falling to 21%, cold model start, 616 s |
| `44ed9295…` | New eight, A and D | 1. Candidate list | Battery, 261 s |
| `d437c7ea…` | Original six, A and D | 2. Early verdict returned once | Battery at 15% falling to 9%, 345 s |
| `336f1811…` | Original six, A and D | 3. Return offers only the missing evidence | Mains power, cold model start, 336 s |
| `171f1d1d…` | New eight, A and D | 3. Return offers only the missing evidence | Mains power, 489 s |

Configuration changes from 2E: a new agent prompt, the candidate list in the agent's context, an action
schema built for each request, and one bounded recovery. Designs 2 and 3 add `evidence_follow_ups=1`. The
runs of designs 1 and 2 predate the agent source digest, so this table identifies them. Designs 2 and 3
were each written after seeing the previous result. No held-out case was opened, and no further change was
made after design 3 ran.

### Agent results

| Arm D measure | 2E, six | Design 1, six | Design 2, six | Design 3, six | Design 1, new eight | Design 3, new eight |
| --- | --- | --- | --- | --- | --- | --- |
| Alerts with a relevant helper listed at the start | n/a | 4 | 4 | 4 | 5 | 5 |
| Helper selections directed by the model | 0 | 0 | 0 | 0 | 0 | 0 |
| Helper selections enforced by the graph | 0 | 0 | 0 | 3 | 0 | 4 |
| Alerts where helper source was read | 0 | 0 | 0 | 3 | 0 | 4 |
| Lookups spent on the JDBC call | 6 | 0 | 0 | 0 | 0 | 0 |
| Alerts with a proposal | 0 | 6 | 5 | 5 | 7 | 4 |
| Final proposals with valid citations | 0 | 6 | 5 | 4 | 7 | 3 |
| Replies cut off at the output limit | 0 | 0 | 1 | 1 | 1 | 4 |
| Decisive proposals, right or wrong | 0 | 0 | 0 | 0 | 0 | 0 |
| Accepted decisions | 0 | 0 | 0 | 0 | 0 | 0 |
| Requires review | 6/6 | 6/6 | 6/6 | 6/6 | 8/8 | 8/8 |
| Model calls, evidence operations | 6, 12 | 6, 12 | 14, 11 | 12, 14 | 8, 15 | 18, 17 |
| Context sent, bytes | 2,983 | 4,586 | 11,826 | 10,090 | 6,236 | 15,174 |
| Input and output tokens | 1,622, 174 | 2,484, 822 | 6,012, 1,572 | 5,204, 1,396 | 3,416, 1,209 | 8,000, 2,208 |
| Arm time, seconds | 52 | 176 | 332 | 331 | 248 | 482 |

No arm dismissed an alert, so the queue is unchanged. Precision and recall stay at 3/5 and 3/3 on the
original alerts, and are 3/7 and 3/3 on the new ones. The incorrect-dismissal rate is undefined. Latency is
not a controlled comparison, because power state and model start differed.

### Three kinds of evidence retrieval

| Kind | Who decides | Seen here |
| --- | --- | --- |
| Deterministic | Code fetches the helper before any prompt | Arm C, 4 of 4 alerts with a readable helper |
| Graph-enforced | The model gives a verdict, the graph refuses it and offers only the missing evidence | Design 3, 7 of 9 |
| Model-directed | The model asks for the helper while free to give a verdict | 0 of 22 first requests with a relevant helper listed |

Of those 22 first requests, 19 were `NEEDS_REVIEW` verdicts and 3 reached the output limit. The 22 cover nine
distinct alerts, and repeats of an alert had identical first contexts, so they are not 22 independent
observations. In design 2 the retry still allowed source reading. All four retries asked for lines already
in the evidence.

The model had one real choice in design 3. On line 36 two relevant helpers were listed, and it chose
`Keys.escaped`, the one that feeds the query, over `Audit.note`. One correct choice is an anecdote.

### Did the evidence help the verdict?

No. Seven alerts had helper source in the final request. Five produced a verdict, all `NEEDS_REVIEW`, and
two reached the output limit.

- On line 23 the reply quotes `return value == null ? "0" : "1";` and also states that the helper's body is
  not available. Lines 18 and 46 show the same contradiction.
- On line 32 the reply correctly says that `sanitizeForSql` returns its input unchanged, and still asks for
  review because `executeQuery` cannot be read.
- Two replies, lines 18 and 36, joined several source lines into one quote and failed citation checks.

Arm C shows the same pattern. It had the source from the start and never gave a decisive verdict. This
points to the model's judgement, or to instructions that make abstaining easy, as the current limit. These
runs do not separate the two.

### Controls

All B and C contexts in `5feb8d8d…` match the clean 2E run. C's outcomes match on 6 of 6 alerts and B's on 5
of 6. B again accepted a wrong `TRUE_POSITIVE` on line 23, as in the first 2E run. The change in B is
reply variation and unrelated to the agent. D varies too: identical first requests for line 12 gave a
verdict in two runs and a cut-off reply in a third. B and C were not repeated for designs 2 and 3, since their
inputs could not change. The saved model contexts contain no labels, comments or file paths.

### Remaining failures

| Failure | Where | Consequence |
| --- | --- | --- |
| The model abstains before reading listed evidence | All nine alerts with a relevant helper | Retrieval depends on the graph rule |
| Output limit of 180 tokens | Line 12 in both suites, plus lines 16, 25 and 30 in design 3 | Review. The limit was left unchanged to stay comparable |
| Three calls are too few to read a line and then a helper | Line 25 | The line was read and the helper was not |
| Joined quotes fail exact citation checks | Lines 18 and 36 | Review |
| Bounded recovery from a refused lookup | Never helped a live run | Tests show it works. In design 2 it was used four times and the model then abstained |

Fourteen alerts from two small fixtures support no statistical or production claim. The new eight alerts
were unseen when design 1 was written, but their design 1 result was known before design 3.

## Benchmark compatibility

The candidate finder and the guard rule were applied to the 21 eligible alerts from the 20 development
cases. This used no model and no labels.

| Check | Result |
| --- | --- |
| Alerts with a readable project helper | 0/21 |
| Alerts with a relevant call that cannot be resolved | 21/21 |
| Alerts from a rule the guard supports | 0/21 |

There are two separate causes.

- **Inheritance.** Every benchmark class extends `HttpServlet`. The resolver uses one flag for two questions:
  whether a class is safe as a call *target*, and whether calls *inside* it can be examined. A superclass
  fails both, so every call in the file is `unsupported`.
- **Missing helper sources.** The snapshot holds only the case files. `DatabaseHelper`,
  `SeparateClassRequest` and the `Thing` classes were never captured. All 20 cases mention
  `DatabaseHelper`.

### Proposed solution

This proposal was approved and implemented on December 23, 2026. See the
[measured result](#phase-3-development-evaluation). The figures below come from a throwaway prototype on development
source with a wider excerpt than the agent uses.

1. **Split the flag.** Examine calls inside a class that has a superclass, and keep treating that class as
   an unsupported target. Alone, this classifies library calls and exposes 0 helpers.
2. **Allow one kind of target in such a class:** a `private static` method called by its simple name from the
   same class, with exact argument types. A private static method cannot be overridden, and an inherited
   overload cannot be a closer match than exact types. This reaches the `doSomething` method that carries the
   data flow in 9 of 21 alerts.
3. **Capture the pinned benchmark helper sources** at the same revision, with digests, after download approval.

Everything else stays unresolved: inherited methods, `super`, calls to overridable methods and interface
dispatch. One assumption needs a test and a recorded note. A superclass outside the snapshot could declare a
field or nested type that hides an imported class name. The rule should therefore apply only to an exact,
explicitly imported superclass on a short reviewed list, starting with `javax.servlet.http.HttpServlet`.

| Alternative | Gain | Cost |
| --- | --- | --- |
| **Narrow rule above (recommended)** | Reaches 9 of 21 alerts. Small, testable and conservative | Leaves 12 alerts without a helper. Six of those use an inner class |
| Also support `new Test().doSomething(...)` | An object created in place has a known type. Could reach six more cases | Needs inner-class indexing. Better as a second step |
| Read same-file source only, without resolution | No resolver change | The model must find the method, which these runs show it does not do |
| Use a Java compiler or a symbol solver | Full name and type rules | A new toolchain, classpath and dependency. A major redesign |
| Choose a different benchmark | Might suit the current resolver | Discards the pinned split and earlier results |
| Leave it unchanged | No work | Arm D cannot use its main feature in Phase 3 |

## Phase 3 development evaluation

**Result: negative.** The agent read a data-carrying helper on 0 of 9 alerts where one was reachable, and the
gate required 6. The held-out checkpoint is blocked and the 112 held-out cases remain unopened. All figures
come from 21 alerts in 20 development cases. 12 alerts are in vulnerable cases and 9 are not.

### Compatibility change

The [approved change](#proposed-solution) is implemented. Calls inside a class that directly extends an
explicitly named `javax.servlet.http.HttpServlet` can be examined. Such a class is a target only for its own
unqualified calls to a `private static` method with exact argument types. Interfaces, type parameters, wildcard
imports and a snapshot that declares `HttpServlet` itself all disable the rule. Six helper files were captured
from the pinned revision (about 20 KB, GPL-2.0) with digests and provenance.

| Reachability, without a model | Before | After |
| --- | --- | --- |
| A readable project helper in the agent's first excerpt | 0/21 | 13/21 |
| Of those, zero-argument database boilerplate | | 13/13 |
| A helper that takes an argument, anywhere in the reported file | 0/21 | 9/21, from 6 cases |

### Rules fixed before the model runs

- **Gate.** D must read a helper that takes at least one argument on at least 6 alerts. The protocol's wording
  could be met by boilerplate such as `getSqlStatement()`.
- **Settings.** Four settings were compared with arm C. The choice was the most decisive verdicts with valid
  citations, then the fewest failures, then the lowest number. Labels played no part.

**The argument test is only a proxy.** A helper that accepts an argument is not shown to carry request data to
the query, and a helper without arguments can still return tainted data through a field or global state. Passing
the gate would have shown retrieval of plausible evidence, not of relevant evidence.

**Correction.** The threshold of 6 was set as about half of 11 reachable alerts. That count wrongly included two
alerts that reach only `ThingFactory.createThing()`, which takes no argument. The correct count is 9. The
threshold was not changed, and the result fails under either count.

### Settings, arm C

| Setting | Proposals | Decisive with valid citations | Output-limit failures |
| --- | --- | --- | --- |
| S0: current, 180 output tokens | 9 `NEEDS_REVIEW` | 0/21 | 12 |
| S1: 400 output tokens (**selected**) | 21 `NEEDS_REVIEW` | 0/21 | 0 |
| S2: added decision guidance | 19 `TRUE_POSITIVE`, 10 correct | 0/21 | 2 |
| S3: both | 21 `TRUE_POSITIVE`, 12 correct | 0/21 | 0 |

S3 gave one answer to every alert, so it is no better than a constant. The replies under S2 and S3 failed the
citation check because they did not cite the alert line or misquoted the source. The protocol's rule for no
usable verdicts therefore applies: this phase can describe retrieval and review load, and not verdict accuracy.

### Gate, arm D with S1

| Measure | D | D without the graph follow-up |
| --- | --- | --- |
| Helper with an argument read, of 9 | **0** | 0 |
| Any helper read, of 21 | 0 | 0 |
| Evidence requests the model made before giving a verdict | 0/21 | 0/21 |
| Source reads forced by the graph | 21/21 | 0/21 |
| Decisive verdicts | 0 | 0 |
| Invalid citations | 10 | 14 |
| Median time per alert | 85 s | 30 s |

Every alert stayed in review, so there were no dismissals, correct or wrong. Zero dismissals is not evidence of
safety.

### Why the gate failed

Two causes combine, and this run cannot separate them.

1. **The model did not investigate.** Its first reply was `NEEDS_REVIEW` on all 21 alerts, although unread lines
   were listed.
2. **The call budget then ruled the helper out.** The returned verdict used the first of three calls and the
   forced read used the second. On all 9 alerts the helper was first listed on the third call, which may only give
   a verdict. Once the first reply was a verdict, D could not pass.

So the result supports "this agent design, with this model, does not retrieve the helper". It does not show that
the model would refuse a helper it was able to select. By comparison, C's fixed retrieval supplied a helper with
an argument on 9 of 9 alerts in one call, and C still gave no usable verdict. Better retrieval alone is therefore
unlikely to be enough.

### Not run

The gate stops the protocol, so these were not run: arms B and D-replay with S1, three repeats, name-change
robustness pairs, paired arm comparisons and held-out evaluation. The scoring code for Wilson intervals, exact
McNemar tests and family bootstrap exists and is unit tested, but has no evaluation result to report.

### Limits

- One repeat of 21 alerts from one synthetic benchmark. No statistical or production claim is supported.
- Settings were chosen with C and applied to D. D was not tried under S2 or S3.
- The guard does not support the benchmark's rules, so automatic dismissal is zero by design. The guard, prompts
  and graph are unchanged. The resolver change cannot widen dismissals, as
  [checked in Phase 3.1](#guard-applicability-after-the-resolver-change).
- Twelve alerts still have no reachable helper with an argument. Interface dispatch, overridable methods and
  inner classes stay unresolved.

### Reproduce

Generated files stay under the ignored `artifacts/phase3/` folder.

```
python -m tainttrace.phase3 artifacts/phase3/settings-S1 --setting S1 --arms C
python -m tainttrace.phase3 artifacts/phase3/dev-S1 --setting S1 --arms D
python -m tainttrace.phase3 artifacts/phase3/dev-S1-nofollow --setting S1 --arms D --follow-ups 0
python -m tainttrace.phase3_score artifacts/phase3/dev-S1
```

A run directory resumes where it stopped and refuses changed code, settings, model or snapshot.
The next step is proposed in [Phase 3.1](phase-3.1-proposal.md) and needs approval.

## Phase 3.1

**Result: the gate failed for both models, on citations.** No gate verdict from either model passed the citation check,
and 11 of 21 were required. Stage 2, the retrieval comparison, did not run and the held-out cases stay closed.
Ignoring citations, `gpt-oss:20b` told safe and vulnerable code apart far better than Qwen, which gave one answer to
every alert. The [protocol](phase-3.1-protocol.md) was written before any `gpt-oss:20b` inference and committed before
stage 1.

### Guard applicability after the resolver change

Phase 3 warned that the resolver change might let more alerts reach the guard. A review found that it cannot widen
dismissals. The guard parses the reported file itself, accepts only a query built entirely from string literals, and
never reads candidate or resolution results. Any helper lookup sends the case to review. New tests cover a servlet
class with a resolved helper, a variable query without a lookup, and a literal query with the servlet rule on and off.
The last one gives the same result both ways.

### Stage 0: feasibility of `gpt-oss:20b`

Four alerts per effort level, one call each, on CPU. Labels were not used.

| Measure | Limit | Low | Medium |
| --- | --- | --- | --- |
| Valid replies | 4/4 | 4/4 | 4/4 |
| Slowest call | under 180 s | 78 s | 131 s |
| Output tokens per call | 2,048 | 174 to 269 | 391 to 647 |
| Lowest free memory | above 1 GB | 5.4 GB | 5.4 GB |
| Page file growth | under 2 GB | 14 MB | 8 MB |
| Replies passing the citation check | not a limit | 0/4 | 0/4 |

Both levels are feasible, so the protocol selects **medium** for stage 1. Reasoning made up about 21 to 47% of the
output text at low effort and 66 to 75% at medium. The model uses 13.8 GB of memory. Six of the eight citation faults were a
missing citation on the reported line. The others were a quote from the wrong line and a quote joined from two lines.

### Stage 1: gate

Both models received identical evidence, prompts and budgets for the 21 development alerts. 12 are in vulnerable
cases and 9 in safe ones.

| Condition | Required | Qwen 2.5 7B | `gpt-oss:20b` |
| --- | --- | --- | --- |
| Decisive verdicts with valid citations | at least 11 of 21 | **0** | **0** |
| Safe alerts dismissed with valid citations | at least 3 of 9 | **0** | **0** |
| Vulnerable alerts dismissed with valid citations | at most 2 of 12 | 0 | 0 |
| Result | | **Fail** | **Fail** |

### Reasoning apart from citations

These verdicts failed the citation check and could not be accepted. They show where the difficulty lies.

| Verdicts as proposed | Qwen | `gpt-oss:20b` | Qwen, rule stated | `gpt-oss:20b`, rule stated |
| --- | --- | --- | --- | --- |
| Correct | 12/21 | 15/21 | 12/21 | 18/21 |
| Wrong | 9 | 3 | 9 | 2 |
| `NEEDS_REVIEW` | 0 | 3 | 0 | 1 |
| Safe alerts called `FALSE_POSITIVE` | 0/9 | 6/9 | 0/9 | 8/9 |
| Vulnerable alerts called `FALSE_POSITIVE` | 0/12 | 0/12 | 0/12 | **1/12** |
| Verdicts with valid citations | 0 | 0 | 2, one wrong | 2, one wrong |
| Median time per alert | 49 s | 88 s | 50 s | 97 s |

The last two columns are the secondary run that could not affect the gate. Qwen's 12 correct verdicts equal the score
of always answering `TRUE_POSITIVE`. The paired comparison of correct verdicts is not significant: exact McNemar
p = 0.51 for the gate prompt and p = 0.11 with the rule stated. `gpt-oss:20b` changed its verdict on 5 of 21 alerts
between the two prompts.

### Why citations fail

| First fault per reply | `gpt-oss:20b` | With the rule stated |
| --- | --- | --- |
| Reported line not cited | 16 | 16 |
| No citation, or a quote that does not match its line | 5 | 3 |
| Valid | 0 | 2 |

The reported line was in the evidence every time. `gpt-oss:20b` mostly copied source exactly and cited the line that
*builds* the query instead of the line that *runs* it. Stating the rule did not change that. The check was not relaxed.

### A wrong dismissal caused by incomplete evidence

In the secondary run `gpt-oss:20b` called one vulnerable alert a false positive. The fixed excerpt ends 24 lines after
the alert, which cut an inner-class method in half just after a line that adds the constant `"safe"`. The model judged
the visible fragment and did not say that the method was incomplete. The runner's truncation flag did not report this
either, because it covers only the size cap. Three of the 21 alerts have an inner-class method cut this way. The
citation check failed and the guard does not support the rule, so the alert would have stayed in review.

This matters more than the score. A stronger model gives more persuasive wrong answers when the evidence is
incomplete.

### Deviation: memory

Free memory fell to 0.6 GB when the runs switched models, below the 1 GB feasibility limit. The runner freed only its
own model, so both stayed loaded for up to five minutes. The page file grew by about 1 GB and no call failed. With one
model loaded, free memory stayed above 5 GB. The runner now frees every loaded model first, and a test covers it.

### Limits

- One repeat of 21 alerts that earlier work had already used. The better reasoning is a lead and not a finding.
- `gpt-oss:20b` wrote about three times as many tokens as Qwen within the same limit.
- The 40 new validation cases were scanned and not used for inference, so they remain available.

### Reproduce

```
python -m tainttrace.phase3 artifacts/phase3.1/stage1-G-medium-guided --setting G-medium-guided --arms C
python -m tainttrace.phase3_score artifacts/phase3.1/stage1-G-medium-guided
```

The other settings are `Q-guided`, `Q-cited` and `G-medium-cited`. The saved runs used the code at commit `8a1be60`.

## Phase 3.2

**Result: `gpt-oss:20b` passed the development gate and failed the validation gate.** It gave 22 supported verdicts
and needed 26. Phase 3.2 stops here, as its protocol requires.

Phase 3.2 tests two approved changes: complete methods as evidence, and a scanner location attached by the
application. The [protocol](phase-3.2-protocol.md) was frozen before any inference. The gate counts **supported**
verdicts: the model's own quotes are exact and relevant, and no evidence is missing. A supported verdict is still only
a proposal for a person to review.

### Development stage

One run per model on the 21 existing development alerts, on December 24, 2026.

| Supported view, 21 alerts | Needed | `qwen2.5:7b` | `gpt-oss:20b` |
| --- | --- | --- | --- |
| Decisive verdicts | 11 | 12 | 16 |
| Safe alerts identified, of 9 | 3 | 0 | 7 |
| Vulnerable alerts wrongly proposed for dismissal, of 12 | At most 2 | 0 | 1 |
| Supported and correct | Not a condition | 5 | 15 |
| Median seconds per alert | Not a condition | 44 | 77 |
| **Gate** | | **Fail** | **Pass** |

Wrong dismissals by view, which must not be added together:

| Vulnerable alerts answered `FALSE_POSITIVE`, of 12 | `qwen2.5:7b` | `gpt-oss:20b` |
| --- | --- | --- |
| Proposed by the model | 1 | 1 |
| Cited: the model's quotes are valid | 0 | 1 |
| Supported: and no evidence is missing | 0 | 1 |
| Accepted by the guard | 0 | 0 |

The guard accepted no dismissals at all, right or wrong, because it does not support the benchmark rules.

- **Citations now work.** In Phase 3.1 no decisive verdict had valid citations. Here 15 of Qwen's and 18 of GPT-OSS's
  did. Most of this comes from the new design, which no longer asks the model to cite the reported line. The remaining
  faults are quotes that join two source lines.
- **Qwen still does not separate safe from vulnerable code.** It answered `TRUE_POSITIVE` to 20 of 21 alerts.
- **GPT-OSS made one wrong dismissal with complete evidence** (alert 10). The query uses the *name* of a request
  parameter, which a sender also controls. The model said that only the value would count as request data. Its quotes
  were real and relevant, so exact citations do not show that the reasoning is right.
- **The sample is small and has been used before.** GPT-OSS's one error in 12 has a 95% Wilson interval of 1% to 35%.
  These 21 alerts were used in every earlier phase and shaped the design, so this result shows that the change works
  and does not estimate performance on new code.

Free memory stayed above 3.8 GB and Windows reported no throttling. The sampler began about two minutes after the
run.

### Validation stage

One run of `gpt-oss:20b` on the 40 unused cases, on December 24, 2026, with the code and protocol at commit
`3c8c9c9`. The code hash matched the protocol before the run. Qwen was not run because it failed the development gate.

| Supported view, 52 alerts | Needed | Result | |
| --- | --- | --- | --- |
| Every alert has a saved row | Yes | 52 of 52 | Met |
| Decisive verdicts | 26 | 22 | **Not met** |
| Safe alerts identified, of 24 | One third (8) | 13 | Met |
| Vulnerable alerts wrongly proposed for dismissal, of 28 | One in ten (2) | 0 | Met |
| **Gate** | | | **Fail** |

Wrong dismissals, reported apart from accepted ones:

| View | Decisive | Safe alerts identified, of 24 | Vulnerable alerts dismissed, of 28 |
| --- | --- | --- | --- |
| Proposed | 49 | 22 | 0 |
| Cited | 29 | 17 | 0 |
| Supported | 22 | 13 | 0 |
| Accepted by the guard | 0 | 0 | 0 |

- **The verdicts were better than the evidence behind them.** Of 49 decisive proposals, 48 matched the label. The one
  error called a safe alert vulnerable, and it went to review because evidence was missing. All 22 supported verdicts
  were correct.
- **Zero wrong dismissals is not proof of safety.** With 0 of 28, the 95% Wilson interval reaches 12%. The same model
  made one wrong dismissal in 12 on the development alerts, with complete evidence and exact quotes.
- **The alerts are not independent.** Some cases have two alerts, and all cases come from the same synthetic benchmark,
  which was written long before the model. The model may have seen it in training.

### Why too few verdicts were supported

| Outcome | Complete evidence, 31 alerts | Evidence gap, 21 alerts |
| --- | --- | --- |
| Supported | 22 | 0 |
| A quote is not on its line | 8 | 10 |
| No citation | 1 | 1 |
| Valid citations, but evidence is missing | 0 | 7 |
| The model asked for review | 0 | 3 |

1. **Missing source.** 21 of 52 alerts (40%) had a gap, against 4 of 21 in development. Most were the same two kinds:
   objects made by a factory through reflection, and a third-party Base64 library that is not in the snapshot. These
   alerts could not count, whatever the model answered.
2. **Quotes that fail the exact check.** 18 replies had one. In 11 of them, the first fault came from **the
   application, not the model**. Source is redacted before the model sees it, so a benchmark file name becomes
   `SourceCase`. The check asks for the quote in both the redacted and the original text, and a quote that holds a
   redacted name can never match both. The other seven gave the wrong line number (5) or joined two lines (2).

The second cause is a defect in the check, and development did not reveal it. As a diagnostic after the run, the saved
replies were checked against only the text that the model saw. That gives 25 supported verdicts, all correct, which is
still below 26. **The gate fails with or without the defect.** The recorded result was not changed.

### Run conditions

The median was 75 seconds per alert, the longest was 166 seconds, and the run took 70 minutes. There were no timeouts,
output limits or invalid replies. Free memory stayed above 5.6 GB, page file use grew by 22 MB, and Windows reported no
throttling. Processor temperature itself could not be read.

### Correction after the evaluation

The quote defect was fixed on December 24, 2026, after the result above was final. A quote is now compared with the text
that the model saw, and then mapped to its exact place in the original file. The redacted text is computed again from
the source at its recorded hash, so a changed file or altered saved text is rejected. The guard was not changed.

> **Exploratory only. This is not a validation result.** Applying the corrected check to the saved replies, with no new
> model run, gives 25 supported verdicts on the 52 validation alerts, all correct, with 13 of 24 safe alerts identified
> and no vulnerable alert dismissed. The development counts do not change. The official result stays 22 of the 26
> needed, and the gate stays **failed**. It would also fail with 25.

The saved official files were compared before and after the correction and are identical. **The Phase 3 evaluation is
closed.** The 112 held-out cases were never opened.

### Reproduce Phase 3.2

```
python -m tainttrace.phase3 artifacts/phase3.2/dev-G-methods --setting G-methods --arms E
python -m tainttrace.phase3_score artifacts/phase3.2/dev-G-methods
python -m tainttrace.phase3_score artifacts/phase3.2/validation-G-methods --stage validation \
  --dataset datasets/benchmarkjava-validation --scanner artifacts/phase3.1/validation-scanner.json
```

The saved runs used the code at commit `3c8c9c9`. Later code has the corrected check, so the runner refuses to continue
those directories.

The 40 validation cases have now been used once. They can no longer serve as unseen data for a changed design.

## Proposed Phase 3 protocol

This protocol was approved on December 23, 2026. Its development gate
[failed](#phase-3-development-evaluation), so it was never frozen and no held-out case has been opened. Freeze it
in a commit before downloading held-out source. Any later change to code, prompts,
limits, rules or metrics ends the frozen evaluation and must be reported.

### Blockers found on development data

D cannot read a helper or dismiss an alert on any development case, for the reasons in
[Benchmark compatibility](#benchmark-compatibility). Running the held-out evaluation now would spend the
reserved data to measure nothing. Complete these on development data first:

1. Implement and test the approved compatibility change, and capture the helper sources.
2. Decide on guard rules, as described under *Unsupported rules* below.
3. Decide whether abstaining is a limit of this model or of the instructions, using a small set of settings
   fixed in advance. If no setting gives decisive verdicts, Phase 3 can measure retrieval and review load
   only.
4. Continue only if D reads a relevant helper on at least half of the development alerts that have one.
   Otherwise report the development result and leave the held-out data closed.

### Arms

| Arm | Evidence | Purpose |
| --- | --- | --- |
| A | Scanner alert | Queue baseline |
| B | Caller file excerpt, one prompt | Value of a model alone |
| C | Every relevant project helper from the same candidate finder, one prompt | Value of helper source |
| D | Model-directed requests through the graph | Value of choosing evidence |
| D-replay | D's final evidence in one prompt with C's instructions | Separates the evidence D gathered from the turns it took |

C currently finds helpers through a naming convention in the fixtures. Replace that with the candidate
finder so that C and D can reach the same source.

**Context budget.** Give C, D and D-replay the same cap of 8 KiB of *unique* source per alert, and the same
helper depth of two. D sends earlier source again on each turn, so also report total bytes and tokens
transmitted. Apply the cap in the same order for every arm and count truncated alerts.

### Isolating the guard

The guard needs no extra inference. Score these on the same saved proposals from B, C and D:

- the proposal as given
- the proposal with valid citations
- the proposal accepted by the guard
- the guard's syntax rule applied to every alert with no model at all

The last row matters most. If it matches the guarded agent, the rule earned the dismissals and the model
did not. Also report D with `evidence_follow_ups=0` on development data, to separate the model's own
requests from retrieval that the graph enforces. Report the two counts separately in every result.

### Unsupported rules

The guard accepts only the bundled concatenation rule. The benchmark alerts come from `jdbc-sqli` and
`tainted-sql-from-http-request`. The recommended choice is to leave the guard as it is, report automatic
dismissal coverage of zero by design, and score model proposals separately. Unsupported alerts stay in
every denominator. Extending the guard is a separate checkpoint, developed and tested on development cases
only, before the freeze.

### Repeats

Temperature 0 and a fixed seed did not make B repeatable. Run B, C, D and D-replay three times. Rotate the
arm order between repeats and restart the model before each one. The first repeat is the primary result.
Report the range over all three and the share of alerts whose verdict changed. Never pick the best repeat.

### Scoring and uncertainty

- **Unit.** One benchmark case. A case stays in the queue if any eligible alert is kept, needs review or
  fails. Scanner misses are reported separately and cannot be recovered by any arm.
- **Primary measure.** Wrong dismissals among true positives that the scanner found. Report the number of
  dismissals beside it. Zero dismissals is no evidence of safety.
- **Secondary measures.** False positives removed, precision and recall of the queue, review rate,
  decision coverage, citation validity, helper retrieval, latency and tokens.
- **Intervals.** Use 95% Wilson intervals for single rates. Compare arms on the same cases with an exact
  McNemar test. Repeat the interval with a bootstrap over case families, because related cases are not
  independent.
- **What the sample can show.** The reserve has 69 positives and 43 negatives. If the scanner finds about
  90% of positives, as in development, about 62 remain. Zero wrong dismissals among 62 would still allow a
  true rate of nearly 5%. Small differences between arms will not be detectable.
- **Failures.** Timeouts, invalid output and output limits count as review and stay in the denominators.

### Time and computing limits

The hardware is one laptop CPU with serial inference and CAD $0 of spending. Development gave about 1.05
eligible alerts per case, so expect about 118 held-out alerts.

| Arm | Time per alert | One repeat |
| --- | --- | --- |
| B | 34 s | 1.1 h |
| C | 32 s | 1.0 h |
| D, up to three calls | 75 s | 2.5 h |
| D-replay | 32 s | 1.0 h |
| Total | | about 5.7 h, or 17 h for three repeats |

Run on mains power with sleep disabled and nothing else active. Split each repeat into resumable batches of
about 20 cases, with a time limit fixed in advance from a development rehearsal. Stop for a snapshot, model
digest or configuration mismatch. Stop after the third repeat whatever the result.

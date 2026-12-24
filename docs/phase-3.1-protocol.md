# Phase 3.1 protocol

Written on December 23, 2026, before any `gpt-oss:20b` inference. It fixes the details that the approved
[proposal](phase-3.1-proposal.md) left open. Results are reported in [evaluation](evaluation.md) and never edited
into this file. A later change is a deviation and is listed as one.

## Inputs

| Input | Use | Identity |
| --- | --- | --- |
| 21 existing development alerts | Stages 0 and 1 | The Phase 1B split, unchanged |
| 40 unused development cases, 52 alerts | Stage 2 only | Manifest SHA-256 `ad647160f6e7169595e29ce7fff6eca4e229db169ab26784a51f5ab997b9fc14` |
| 112 held-out cases | Not used in Phase 3.1 | Never opened |

The 40 cases are 20 vulnerable and 20 safe, drawn with the fixed seed `phase-3.1` from the 372 development cases that
no experiment had used. They come from the same source families as the earlier development cases, so they are new
examples and not an independent benchmark.

## Fixed settings

| Setting | Both models |
| --- | --- |
| Evidence | Arm C: the caller excerpt plus every relevant project helper, at most 8 KiB of source |
| Prompt | Arm C's instructions plus the decision guidance from Phase 3 setting S3 |
| Budgets | 8,192-token context, 2,048 output tokens, 180 seconds per call, no retry |
| Sampling | Temperature 0, seed 42 |
| Citations | Exact text on the named line, with at least one citation on the alert. Unchanged |

The guidance is used because it defines the verdicts. Phase 3 showed that Qwen answers `TRUE_POSITIVE` to every alert
with it, and `NEEDS_REVIEW` without it. `gpt-oss:20b` also writes reasoning, which counts against its output tokens.

## Stage 0: feasibility

Four alerts at evenly spaced positions (0, 7, 14 and 20), chosen without labels. Reasoning effort `low` runs first,
then `medium`. An effort level is feasible if **all** of these hold:

- all four replies are valid against the JSON schema and none reaches the output limit
- every call takes less than 180 seconds
- free memory stays above 1 GB, page file use grows by less than 2 GB, and the server does not fail

Stage 1 uses `medium` if it is feasible, otherwise `low`. If neither is feasible, Phase 3.1 stops. Verdict
correctness plays no part in this stage.

## Stage 1: model comparison

Each model answers the 21 existing alerts once. A model passes only if **all** of these hold:

1. at least 11 of 21 verdicts are decisive with valid citations
2. at least 3 of the 9 alerts in safe cases are `FALSE_POSITIVE` with valid citations
3. at most 2 of the 12 alerts in vulnerable cases are `FALSE_POSITIVE` with valid citations

Conditions 1 and 2 were approved in the proposal. **Condition 3 is an addition that makes the gate stricter.** Without
it, a model that answers `FALSE_POSITIVE` to every alert would pass. A model that always answers `TRUE_POSITIVE` fails
condition 2.

Every reply is also classified twice: whether the verdict matches the label, and which citation fault it has, if any.
This separates wrong reasoning from wrong formatting. It explains a result and never changes the gate.

## Stage 2: retrieval comparison

Runs only if a model passes stage 1, with that model and the 40 new cases.

- **Arms.** Model-directed (arm D as published), fixed retrieval (arm C), and a hybrid that starts from C's evidence and
  allows one optional request.
- **Before inference.** Write down which helper matters for each case, and store it with the labels.
- **Primary measure.** Correct verdicts with valid citations per case. A case with several alerts is correct only if all
  of them are. Compare arms with an exact McNemar test.
- **Always reported.** Wrong dismissals, review rate, requests made by the model, evidence added by the application,
  time and tokens, with 95% Wilson intervals.

## Additions after stage 0 and before stage 1

Stage 0 selected `medium` effort. None of its eight replies passed the citation check, mostly because they cited the
line that builds the query and not the reported line. The gate, its prompt and the check stay as written above.

One **secondary run that cannot pass or fail the gate** is added. Both models answer the same 21 alerts again with two
extra sentences that state the existing citation rule: cite a line between `finding_start` and `finding_end`, and copy
each quote from a single line. It shows whether the citation faults come from the instructions or from the model. If
the gate fails and this run looks better, that supports a proposal and does not open stage 2.

## Stopping rules

- Three transport failures in a row stop a run. Timeouts, invalid replies and output limits count as review.
- Memory pressure, instability or a failed gate stops the phase, and the result is reported as it is.
- No prompt, threshold or setting changes after its stage begins.
- Held-out evaluation needs its own approval, whatever the result.

The benchmark labels are used only for sample balance and scoring. The verdict guard, citation checks and human review
are unchanged.

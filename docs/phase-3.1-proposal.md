# Phase 3.1 proposal: evidence retrieval and model choice

**Status: approved on December 23, 2026.** The [protocol](phase-3.1-protocol.md) fixes the details.

## Question

Phase 3 left two possible bottlenecks: how evidence is gathered, and how well the model reasons over it. The
[results](evaluation.md#phase-3-development-evaluation) already point to the second. Fixed retrieval supplied the
target helper on 9 of 9 alerts, and the model still gave no usable verdict on any of 21.

**Recommendation:** test the model first, with fixed evidence. Compare retrieval strategies only if a model can
reach usable verdicts. If none can, stop and report it.

## Options

Times are per alert on the current laptop: Core Ultra 7 155U, 31 GB memory, CPU inference.

| | 1. Model-directed (current D) | 2. Fixed retrieval, then model (C) | 3. Hybrid | 4. Stronger local model |
| --- | --- | --- | --- | --- |
| How it works | The model asks for each piece of evidence | The application collects every relevant helper, then one prompt | Fixed retrieval first, then at most one optional request | Same evidence as option 2, different model |
| Evidence so far | Target helper on 0 of 9 | Target helper on 9 of 9, no usable verdict | Not measured | Not measured |
| Expected benefit | Low with this model | Reliable retrieval, simple to audit | Retrieval at least equal to option 2. Extra value only if the model asks for something useful | The most likely route to usable verdicts, but uncertain |
| Complexity | None | Low. Arm C exists. Moving it into the reviewed workflow is extra | Medium. New graph start and a small request budget | Low in code. New digest, memory check and output format check |
| Hardware | Current | Current | Current | 14 GB download, about 16 GB of memory in use |
| Time | 85 s measured | 55 s measured | 55 to 120 s, estimated | Unknown until measured |

**Option 1** stays as the control. Its three-call budget cannot reach the helper after an early verdict, so any
change to that budget must be reported as a new design.

**Option 3** has a specific risk. Qwen made no unprompted request in 21 alerts, so the optional request may go
unused and the hybrid would then behave like option 2 at higher cost.

## Option 4: candidate models

| Model | Download | Fit on this laptop | View |
| --- | --- | --- | --- |
| `qwen2.5:7b` (current) | Installed, 4.4 GB | Good | Control |
| [`gpt-oss:20b`](https://ollama.com/library/gpt-oss:20b) | 14 GB | Feasible. Its publisher states it [runs within 16 GB](https://huggingface.co/openai/gpt-oss-20b). Close other applications | **Recommended candidate** |
| [`qwen3-coder:30b`](https://ollama.com/library/qwen3-coder:30b) | 19 GB | Tight. Free memory was 13 GB with the current model loaded. Paging is likely | Not recommended first |

Both candidates are Apache 2.0 and use a mixture of experts, so only part of the model runs per token
([3.6 billion of 21 billion](https://developers.openai.com/api/docs/models/gpt-oss-20b) parameters for
`gpt-oss:20b`). That helps CPU speed, but no published figure was found for this processor. `gpt-oss:20b` also
writes reasoning before its answer, which needs a larger output limit and adds time. Both must be shown to follow
the JSON schema through Ollama. All options cost CAD $0.

## Experiment design

**Data.** The 21 alerts have now shaped several designs and cannot confirm a new one. The split has 372 unused
development cases that are separate from the 112 held-out cases. Freeze a label-balanced sample of 40 as a new
validation set. The original split and the held-out reserve do not change.

| Stage | Compare | Alerts | Estimated time | Continue only if |
| --- | --- | --- | --- | --- |
| 0. Check | Memory, speed and JSON validity of the candidate | 3 | Under 30 minutes | No paging, valid output, under 180 s per alert |
| 1. Model | Current model and candidate on option 2's evidence | 21, existing | 20 minutes for Qwen, up to about 1 hour for the candidate | At least half the verdicts are decisive with valid citations, **and** at least 3 of the 9 false alerts are identified |
| 2. Retrieval | Options 1, 2 and 3 with the better model | About 40, new | 2 to 6 hours | Report whatever the result. Hold-out needs separate approval |

**Validity controls**

- Fix prompts, budgets, thresholds and the primary measure in a commit before stage 1.
- Compare with a constant "always `TRUE_POSITIVE`" baseline. Setting S3 showed that accuracy alone hides this.
- Give every option the same 8 KiB source cap, verdict definitions and output limit.
- Report requests made by the model separately from evidence added by the application.
- Replace the argument proxy with a hand-checked list of which helper matters for each new case. Write it before any
  model run and keep it with the labels, outside model input.
- With about 40 alerts, only large differences will be visible.

**Unchanged.** The guard, citation checks, read-only access, human review of every unsupported alert, CAD $0
spending and maintainer control of Git.

## Approvals needed

1. Download `gpt-oss:20b` (14 GB, one model).
2. Download about 40 unused development cases from the pinned revision (about 0.2 MB).
3. The stages and stopping rules above.

If only one is approved, stage 1 with the 14 GB model gives the most information.

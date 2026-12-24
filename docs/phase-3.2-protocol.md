# Phase 3.2 protocol

Written on December 24, 2026, after the code was finished and before any Phase 3.2 inference. Results go to
[evaluation](evaluation.md) and are never edited into this file. A later change is a deviation and is listed as one.

This is one bounded checkpoint. It tests two approved changes: complete methods as evidence, and a scanner location
attached by the application.

## Inputs

| Input | Use | Identity |
| --- | --- | --- |
| 21 existing development alerts (12 in vulnerable cases, 9 in safe cases) | Development stage | The Phase 1B split, unchanged |
| 40 unused development cases, 52 alerts | Validation stage, once | Manifest SHA-256 `ad647160f6e7169595e29ce7fff6eca4e229db169ab26784a51f5ab997b9fc14` |
| 112 held-out cases | Not used | Never opened |

The 469 artifact files from earlier phases were searched for the 40 validation case names and none was found. No
validation source, label or structure was read while designing these changes. The 21 development alerts have been used
in every earlier phase, so a good result on them is a check that the change works and not an estimate of performance.

## What changed

- **Evidence.** The complete reported method, plus the complete body of each project helper that can affect the query,
  to two levels and at most 8 KiB. Code that can affect the query but has no available body is listed as a named gap.
- **Scanner location.** The application attaches the reported lines to the record under its own name. The model is told
  that they support no verdict, and the citation check never reads them.
- **Citations.** The model must still supply its own. Every quote must be exact, on the named line, under the named
  evidence ID, in both the original and the redacted text. At least one must be on a line that can affect the query.
  Citing the reported line itself is no longer required, because the application now records it.
- **Review.** A gap, a missing or faulty citation, or an invalid reply always goes to human review.
- **Unchanged.** The verdict guard. It does not support the benchmark rules, so accepted dismissals should be zero.

Before any model ran, 17 of the 21 development alerts had complete evidence. The other four can only go to review:
two use factory and interface dispatch, and two use a third-party library whose source is not in the snapshot.

## Fixed settings

| Setting | Both models |
| --- | --- |
| Models | `qwen2.5:7b` (setting `Q-methods`) and `gpt-oss:20b` with medium effort (setting `G-methods`) |
| Budgets | 8,192-token context, 2,048 output tokens, 180 seconds per call, no retry |
| Sampling | Temperature 0, seed 42, one call per alert |
| Prompt | One new prompt, the same for both models |
| Code | SHA-256 of all files in `src/tainttrace`: `9c4e7aa667563c053aa20aee617afc41ddbc78863f2cffffb5a38864dad66f4e` |

## Reported views

1. **Proposed.** What the model answered, with no checks.
2. **Cited.** Proposals whose own citations pass every check.
3. **Supported.** Cited proposals with no evidence gap. The gate uses this view.
4. **Accepted.** Dismissals that the unchanged guard accepts.

Wrong dismissals are reported separately for each view. A supported verdict is a proposal for a person to review and
is never an automatic decision.

## Gates

Each model is judged alone and must meet every condition in its stage.

| Condition, supported view | Development, 21 alerts | Validation, 52 alerts |
| --- | --- | --- |
| Every alert has a saved row | Yes | Yes |
| Decisive verdicts | At least half (11) | At least half (26) |
| Alerts in safe cases answered `FALSE_POSITIVE` | At least one third (3 of 9) | At least one third |
| Alerts in vulnerable cases answered `FALSE_POSITIVE` | At most one in six (2 of 12) | At most one in ten |

The development conditions are the Phase 3.1 stage 1 conditions. The validation limit on wrong dismissals is stricter.
A model that always answers `TRUE_POSITIVE` fails the third condition. One that always answers `FALSE_POSITIVE` fails
the fourth.

## Order and stopping rules

1. Run the development stage once for each model, one after the other, with other models unloaded.
2. If no model passes, stop and report. The validation cases stay unused.
3. If a model passes, the maintainer commits the code and this protocol. The validation stage then runs once, only for
   models that passed, and only if the code hash still matches.
4. Report the validation result whatever it is. Do not repeat it with a new prompt, threshold or setting.

Three transport failures in a row stop a run. A run that was interrupted resumes with its missing rows and never
replaces a saved one. A run also stops if free memory stays below 1 GB for 30 seconds. Timeouts, invalid replies and
output limits count as review. Processor temperature cannot be read without administrator rights on this laptop, so
the throttling counters of Windows are recorded in its place.

Held-out evaluation needs its own approval, whatever the result. Labels are used only for scoring.

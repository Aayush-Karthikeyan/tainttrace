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

## Feasibility pilot

1. Select up to 20 CWE-89 development cases with seed `42`, aiming for ten cases per label where available. Group related cases before splitting, keep all held-out cases untouched, and record selection and exclusions.
2. Run a pinned Semgrep CE ruleset against the selected sources. Validate scanner JSON, map hits to case IDs and report missed, skipped and errored cases. Use matched positives and negatives where the scan yields both, and report if a group has no hits.
3. Run one serial inference at a time on the selected scanner-hit cases. A small local candidate is `qwen2.5:3b`. Start with a 4,096-token context, log cold and warm latency separately, and send timeouts or invalid results to review. Stop or reduce the pilot size if memory pressure or repeated timeouts make results impractical. Record the actual sample size and source truncation. [Ollama Qwen2.5 tags](https://ollama.com/library/qwen2.5/tags) · [Context length](https://docs.ollama.com/context-length)
4. Produce one reproducible baseline report showing scanner coverage, verdicts, evidence spot checks, latency and peak memory. Use the pilot to size the later experiment. Its outcomes are development data.

The Phase 0 review verified the abstract of a preprint on missing helper implementations in SAST triage. Its focus supports testing whether retrieving an implementation improves review decisions. [Liu et al., arXiv:2612.00086](https://arxiv.org/abs/2612.00086)

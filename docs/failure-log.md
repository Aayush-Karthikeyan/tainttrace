# Failure log

| Check | Observation | Resolution |
| --- | --- | --- |
| Phase 1A Windows setup | The restricted process could neither bootstrap pip in temporary directories nor access the Windows certificate store during native Semgrep startup. | Used approved normal Windows permissions for the project-local environment and fixture scans. No WSL2 or Docker setup was needed. |
| Phase 1A Java fixtures | Semgrep initially applied ignore patterns from outside the intended scan root and analyzed zero files. CE also returned `requires login` in the finding's `lines` field. | Set the requested directory as the Semgrep project root, verified both fixture paths in live output and treat the placeholder as missing source text. |
| Phase 1B source acquisition | The full archive exceeded the 12 MiB transfer cap. | Fetched only the pinned CWE-89 Java files, about 1.8 MB of source, for label-independent family grouping. Retained only the 20 frozen development files. |
| Phase 1B Ollama smoke | All three responses matched the JSON schema. One citation failed exact source checking and two responses lacked a citation on the alert range. | Retained all three for review. Structured output validation and source evidence checks are separate. |
| Phase 1B Ollama comparison | The model proposed retaining all 21 alerts. Only one proposal had valid, in-range evidence. | Routed 20 alerts to review and recorded the failure reasons. The baseline left the Semgrep review queue unchanged. |
| Phase 2C loopback smoke | Two trial requests picked an incorrect source line or method-name column. Both runs stopped in review. | Keyed excerpts by original line number and restricted model requests to line-based lookups. Multi-call lines stay ambiguous. |
| Phase 2C final loopback smoke | Qwen resolved `sanitizeForSql` and then asked for more evidence at the two-call smoke limit. The run took 19.26 seconds. | The graph stopped with `model_call_budget` and `NEEDS_REVIEW`. The deterministic fixture test covers the full proposal path. |
| Phase 2D stale review | Changing a cited file, changing another Java file, or adding a Java file after interruption invalidated the snapshot digest. | The test submissions remained pending and recorded `source_unverified`. |
| Phase 2D late work | A blocked operation can still hold a thread after its waiter times out. | Hold a shared worker slot until the operation exits. A saturated pool routes new work to review and discards results from operations whose wait expired. |

Benchmark evaluation begins in Phase 1B. For each verified failure, record the run and case IDs, expected and observed outcomes, affected evidence or tools, cause, remediation and regression check. Record unresolved failures alongside fixes and redact private references.

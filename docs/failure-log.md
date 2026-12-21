# Failure log

| Check | Observation | Resolution |
| --- | --- | --- |
| Phase 1A Windows setup | The restricted process could neither bootstrap pip in temporary directories nor access the Windows certificate store during native Semgrep startup. | Used approved normal Windows permissions for the project-local environment and fixture scans. No WSL2 or Docker setup was needed. |
| Phase 1A Java fixtures | Semgrep initially applied ignore patterns from outside the intended scan root and analyzed zero files. CE also returned `requires login` in the finding's `lines` field. | Set the requested directory as the Semgrep project root, verified both fixture paths in live output and treat the placeholder as missing source text. |

Benchmark evaluation begins in Phase 1B. For each verified failure, record the run and case IDs, expected and observed outcomes, affected evidence or tools, cause, remediation and regression check. Record unresolved failures alongside fixes and redact private references.

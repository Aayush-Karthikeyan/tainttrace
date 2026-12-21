# TaintTrace

**Evidence-Driven Agentic Security Investigator**

Don't dismiss a vulnerability until you understand it.

TaintTrace is a planned defensive tool for reviewing static analysis findings. It will import Semgrep Community Edition findings, retrieve source evidence from an authorized repository snapshot, and explain each assessment with file and line citations. Findings with insufficient evidence will go to human review.

Phase 0 establishes the design and evaluation plan. The first milestone is a local, reproducible baseline for Java SQL injection (CWE-89). The scanner integration, investigator and application are planned.

- [Architecture and MVP scope](docs/architecture.md)
- [Roadmap and prerequisites](docs/roadmap.md)
- [Evaluation and feasibility pilot](docs/evaluation.md)
- [Failure log](docs/failure-log.md)

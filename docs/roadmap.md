# Roadmap

| Phase | Deliverable | Status |
| --- | --- | --- |
| 0. Foundations | Workspace and tool inventory, MVP design and feasibility plan | Complete |
| 1A. Scanner integration | Isolated Python environment, Semgrep CE runner, JSON importer, normalized schema and local fixtures | Complete. Verified with live Windows scans. |
| 1B.1. Benchmark scoring | Pinned Java CWE-89 development pilot, coverage-aware case mapper and scorer | Complete. Scored all 20 frozen cases. |
| 1B.2. Local baseline | Single-prompt Ollama classifier, source-citation validation and measured comparison | Complete. Reviewed all 21 eligible alerts. |
| 2A. Evidence retrieval | Bounded Java inventory, source spans, candidate search and evidence integrity checks | Complete |
| 2B. Java method resolution | Parser-backed cross-file lookup and bounded caller-to-callee evidence | Complete |
| 2C. Investigation workflow | Typed LangGraph state, bounded evidence loop and deterministic test doubles | Published in `5d935cc`. Controlled graph tests and loopback Ollama smoke verified. |
| 2D. Verdict safeguards and review | Deterministic verdict acceptance, persistence and human review interrupts | Published in `1ddebc9`. SQLite recovery and stale-source rejection verified. |
| 2E. Integration experiments | Controlled comparisons and a measured feasibility run | Published in `266909a` and `b55e408`. Four arms measured on six controlled alerts. The agent retrieved no helper bodies. |
| 2E.1. Evidence request reliability | Parser-backed helper candidates and bounded recovery from incorrect lookups | Complete. Helper source is read when the graph requires it. The model did not request it and accuracy did not improve. |
| 3. Evaluation | Held-out baseline comparisons, robustness tests, failure analysis and reproducible results | Closed with a negative result. The agent read the target helper on 0 of 9 alerts. The held-out cases were never opened. |
| 3.1. Evidence and model comparison | Fixed, model-directed and hybrid retrieval, and a stronger local model | [Approved](phase-3.1-proposal.md). Stopped at the model gate with a [negative result](evaluation.md#phase-31). `gpt-oss:20b` reasoned better than Qwen, and neither model met the citation check. |
| 3.2. Complete evidence | Complete methods, explicit evidence gaps and an application-attached scanner location | Complete with a [negative result](evaluation.md#phase-32). `gpt-oss:20b` passed the development gate and failed validation, with 22 supported verdicts of the 26 needed. No vulnerable alert was dismissed in validation. The evaluation is closed. |
| 4A. Engine workflow | Complete methods, `gpt-oss:20b`, crash recovery and human decisions in one saved workflow, with a command line | Complete. [Design](architecture.md#persistent-review) and [walkthrough](review-walkthrough.md). |
| 4B. PostgreSQL | A private database with migrations, restricted roles, append-only history and recovery from checkpoints | Complete. [Design](architecture.md#postgresql-store) and [walkthrough](database-walkthrough.md). |
| 4C. Local API and worker | FastAPI routes, PostgreSQL job queue with leases and fences, session security, OpenAPI | Complete. [Design](architecture.md#local-api-and-worker) and [walkthrough](api-walkthrough.md). Verified with 48 application tests and a live smoke run. |
| 4C.1. Reliability and security corrections | Corrections after an independent review of 4C, stronger tests, a complete API description | Complete. [Result](phase-4-plan.md#checkpoints). Every finding is corrected and the tests were checked with mutation probes. |
| 4D. Local frontend | Findings, investigation and status pages, tested through the local API | Complete. [Walkthrough](frontend-walkthrough.md). |
| 4E. Hardening | Local setup, accessibility, defensive corrections and live fixture verification | Complete. The maintainer [accepted Phase 4](phase-4e-review.md#maintainer-acceptance) on December 26, 2026. Open advisories moved to 5A. |
| 5A. Dependency and platform security | Review of every open advisory, then approved upgrades | Complete and [accepted](phase-5a-review.md#maintainer-acceptance) on December 26, 2026. pip, PostgreSQL and Node.js are [upgraded and verified](phase-5a-review.md#remediation-record). CPython is deferred. Two Semgrep dependencies are [accepted risks](phase-5a-review.md#accepted-risks). |
| 5B. Container images | Hardened images for the API, the worker and the website, hashed Linux lockfiles | Accepted for isolated local use. [Results, scan findings and limits](phase-5b-review.md) |
| 5C. Docker Compose | One-command scripted demonstration, separate networks, own database volume, memory safeguard, risk register | Accepted for restricted local scripted demonstration use. [Results, risks and limits](phase-5c-review.md) |
| 5D. CI | Hosted Python, frontend, browser, container and security checks | [Accepted](phase-5d-review.md#acceptance-record) on December 28, 2026 for restricted local scripted use and CI only. The deliberate hosted Frontend failure is [waived](phase-5d-review.md#waived-criterion), not met |
| 5E and 5F. Delivery | Optional approved cloud study and final verification | [Planned](phase-5-plan.md). Azure is the preferred platform, as a [proposal](phase-5e-azure-proposal.md). All cloud resources are deferred. Each checkpoint needs approval. |
| 6. Advanced infrastructure | Local kind, Terraform, load and recovery tests, observability | Stretch |
| 7. Release | Measured results, limitations, demonstration and licensing review | Planned |

## Phase 1 prerequisites

- Use the verified CPython 3.13 x64 Windows environment and `requirements-win.lock`. Semgrep CE 1.190.0 runs natively using the bundled Java rule. Review and pin the evaluation ruleset for the benchmark pilot. WSL2, Docker and the frontend runtime are outside the baseline requirements. Keep benchmark input as source text.
- Use the installed Ollama client with a local server. Check installed models first. Select a small quantized Qwen model only after checking disk, memory and model terms and obtaining any download approval. Plan for CPU inference until GPU offload is measured. Keep the context small and run serially. [Ollama on Windows](https://docs.ollama.com/windows) · [Hardware support](https://docs.ollama.com/gpu)
- Pin the OWASP BenchmarkJava revision, label file and rule set. Record licenses and provenance before retaining or redistributing any third-party material. Keep local benchmark source outside tracked project files. [BenchmarkJava](https://github.com/OWASP-Benchmark/BenchmarkJava)

## Next milestone

Phases 2E and 2E.1 are published. The Phase 3 development evaluation is finished and its gate failed, so the
held-out cases stay closed. See the [results](evaluation.md#phase-3-development-evaluation).

[Phase 3.1](evaluation.md#phase-31) stopped at its model gate. [Phase 3.2](evaluation.md#phase-32) fixed the two causes
it found and then failed its single validation run on coverage. The phase is closed and the held-out cases stay closed.

The maintainer closed the Phase 3 evaluation on December 24, 2026. One correction followed: the
[citation check](architecture.md#citation-check) now accepts a quote that holds a hidden name. It changed no official
result.

The maintainer accepted Phase 4 on December 26, 2026, after a live review and a restart check. The [acceptance record](phase-4e-review.md#maintainer-acceptance) lists what was verified.

The [Phase 5 plan](phase-5-plan.md) has six checkpoints. 5A and 5B are accepted. [5C](phase-5c-review.md) starts the application in containers with one command, as a scripted demonstration. Real reviews stay on Windows. The maintainer accepted the open Debian, mcp and wcmatch findings for restricted local use only, not for a public or AWS deployment. The fourth hosted runs exposed Windows PowerShell module loading during ACL setup and a PostgreSQL image advisory. The ACL follow-up has passed complete local Windows validation, including Edge. The fifth hosted runs confirmed the complete Windows regression suite and native Edge with axe. The maintainer then approved a [not-affected review](phase-5d-review.md#checkpoint-5d4b) of the PostgreSQL image advisory for one exact artifact until January 11, 2027. All four hosted workflows then passed on one commit.

The maintainer [accepted 5D](phase-5d-review.md#acceptance-record) on December 28, 2026 for restricted local scripted use and CI only. One criterion was waived: nobody has seen the Frontend workflow report a failure on GitHub. The `less` review ends on **January 11, 2027**. The other accepted advisories must be reviewed by **January 26, 2027**.

Also decided on December 28, 2026:

- **Azure is the preferred first cloud platform instead of AWS.** The final architecture, security, quota and cost must still be verified. The [proposal](phase-5e-azure-proposal.md) has estimates only. No cloud resource is approved.
- **The first public presentation is a recorded, labeled scripted demonstration.** A genuine local AI demonstration stays a goal.
- **MIT is the preferred license**, after a review of third-party obligations. None is added yet. The [release readiness review](release-readiness.md) lists what is missing.

## Cost and deployment

Target CAD $0. The total planned out-of-pocket ceiling is CAD $30 with explicit approval. Use free local tooling and keep the MVP off cloud infrastructure. Before deployment, review the CAD estimate, resource inventory, credit terms, security configuration, budget alerts and teardown procedure. Alerts do not cap spending. Never assume credits apply or can be combined.

If deployment is justified, prefer Azure and pick one execution model and one job queue. Use least-privilege access, short-lived deployments and verified teardown. Require explicit approval for charges. Exclude managed Kubernetes, paid GPU instances, NAT gateways and costly managed databases.

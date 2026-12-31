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
| 5E. Azure demonstration | One private session of at most three hours, then complete deletion | **[Deferred](phase-5e1-readiness.md#deferral)** on December 30, 2026, not completed. The review and the runbook are ready, but the price could not be confirmed. Nothing was created or spent |
| 5F. Code quality | Audit of structure, types, errors, unused code, efficiency and tests, then justified improvements | [Accepted](phase-5f-review.md#phase-5-closure) on December 30, 2026, together with the closure of Phase 5. The [audit](phase-5f-review.md) found nothing critical and recommended ten improvements. Eight are done, in [round A](phase-5f-review.md#round-a-result) and [round B](phase-5f-review.md#round-b-result). One moved to 6A, and one is [deferred](phase-5f-review.md#round-c) |
| 6. Infrastructure engineering | Local and free exercises, each with a documented purpose, in six checkpoints from 6A to 6F | **6A accepted. The source of 6B is ready, and its two images wait for a [security decision](phase-6b-security-review.md).** [Scope](#phase-6-infrastructure-engineering) |
| 7. Frontend and product identity | Original brand, landing page and professional investigation workspace | Planned. [Scope](#phase-7-frontend-and-product-identity) |
| Final release | Last verification, licenses, documents, demonstrations and GitHub release | Planned. [Scope](#final-release) |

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

- **Azure is the preferred first cloud platform instead of AWS.** The [proposal](phase-5e-azure-proposal.md) compares the options. No cloud resource is approved.
- **The first public presentation is a recorded, labeled scripted demonstration.** A genuine local AI demonstration stays a goal.
- **MIT is the preferred license**, after a review of third-party obligations. None is added yet. The [release readiness review](release-readiness.md) lists what is missing.

**5E is deferred.** On December 30, 2026 the portal showed no price for the two reviewed machine sizes in Denmark East, so the maintainer [deferred the cloud deployment](phase-5e1-readiness.md#deferral) without a new date. The application never ran in Azure, no resource was created, and nothing was spent. The [readiness document](phase-5e1-readiness.md) keeps the security review, the checklist, the runbook and all safeguards for a later session. The preparation was still useful: it found a [defect in the recovery after a crash](phase-5e1-readiness.md#defect-an-unfinished-case-after-a-crash), which is repaired, and it led to a [weekly rhythm](../SECURITY.md#advisory-maintenance) for new advisories.

**5F is accepted, and Phase 5 is [closed](phase-5f-review.md#phase-5-closure).** The [audit](phase-5f-review.md) of December 30, 2026 found nothing critical and recommended ten improvements in three rounds. [Round A](phase-5f-review.md#round-a-result) is done: tests for unprotected safeguards, the place of an error in the logs, a job list that does not load reports, complete status texts, and light health checks that separate "running" from "ready". [Round B](phase-5f-review.md#round-b-result) is done too: the first agent loop is separated from the application, 9 instead of 33 private names are shared, and a type check runs in CI. All four hosted workflows then passed on [`54ba44a`](phase-5f-review.md#final-hosted-results). [Round C](phase-5f-review.md#round-c) was not carried out: the page for settings and logs moved to 6A, and a newer Python for Windows stays deferred. The closing record lists the [known limits](phase-5f-review.md#known-limits), the [dates](phase-5f-review.md#dates) and the [open privacy checks](phase-5f-review.md#open-privacy-checks).

**Next:** decide on the [two monitoring images of 6B](phase-6b-security-review.md#decisions-for-the-maintainer). New advisories are reviewed every Monday. The `less` review is due before **January 11, 2027**, and all other approvals before **January 26, 2027**.

## After Phase 5E

The maintainer set this order on December 28, 2026. Each phase needs its own approval and starts only after the one before it has ended. 5E is the exception: it is deferred, and 5F does not wait for it.

### Phase 5F: code quality and maintainability

**Goal.** Code that a new developer can read, change and trust. An audit with evidence comes first. A change follows only when it has a clear engineering benefit.

The audit covers:

- single responsibility and separation of concerns, large files, functions and components
- repeated business logic, strong coupling and circular dependencies
- type safety in Python and TypeScript, and error handling
- unused code and dependencies, run time and memory
- test quality, readability and how a new developer finds the way

Starting points, measured on December 28, 2026. [Round B](phase-5f-review.md#before-and-after) shows the present state:

- [investigation.py](../src/tainttrace/investigation.py) has 831 lines, and its class `_Run` has 465. The file holds the first agent loop, and also types and helpers that the present review workflow imports.
- [app/api.py](../src/tainttrace/app/api.py) has 410 lines. One function, `create_app`, has 262 lines and holds all 11 routes.
- Several modules import private names from each other, such as `_walk_calls` and `_finding_hash`.
- The deferred Windows Python upgrade is due for review before this phase, as an [accepted risk](phase-5a-review.md#accepted-risks) says. The maintainer deferred it again.

**Rules.** No file is split only to reach a line limit. Tested behavior stays the same. The verdict guard, the official evaluation results and the closed held-out cases do not change.

### Phase 6: infrastructure engineering

**Goal.** Learn infrastructure tools on this project, where the exercise is justified: Kubernetes, Terraform and infrastructure as code, observability, deployment automation, and improvements to CI/CD where they are needed.

**State.** The maintainer [accepted 6A](phase-6-plan.md#6a-acceptance-record) on `2b40d2356cc5b903031d2e5dbaabb8f68e2bf628`. All four hosted workflows passed, including both Python jobs, the isolated Compose outage exercise, Chromium and cleanup. The maintainer approved 6B subject to a security review. Its source is ready, and it was [tested without Prometheus and Grafana](phase-6-plan.md#6b-status), because their images have never run. The next milestone is the decision on the [security review](phase-6b-security-review.md#decisions-for-the-maintainer). The live tests and the hosted workflows follow after it.

| Checkpoint | Content |
| --- | --- |
| 6A | One page for all settings, and structured logs. This takes over item 9 of the 5F audit |
| 6B | Local metrics, dashboards and alert rules |
| 6C | Automated deployment, rollback, backup and restore |
| 6D | A local Kubernetes cluster, as a practical exercise |
| 6E | Terraform with a useful target, if it is feasible and free |
| 6F | All parts together, and the final verification |

**Rules.** Each technology needs a written purpose before it is added. Without one, it is left out and the reason is recorded. Everything runs locally and free of charge: no Azure resources, no paid service, no managed Kubernetes cluster and no infrastructure that the project does not need. The behavior of the application, the evaluation evidence and the security safeguards stay as they are.

### Phase 7: frontend and product identity

**Goal.** A deliberately designed cybersecurity product, not a generic dashboard.

- **Identity:** an original logo and brand, chosen typography, consistent color theory and design tokens
- **Product:** a premium landing page, a professional investigation workspace, reusable components that can be maintained on their own, meaningful animation and responsive layouts
- **Proof:** WCAG 2.2 AA as the target, performance measurements, and visual and functional regression tests

**Inspiration:** Apple for typography, space and product storytelling, Porsche and other luxury car makers for premium identity, Linear for a calm workspace, Vercel for precise developer interfaces, and [CampusLens](https://github.com/Aayush-Karthikeyan/CampusLens), an earlier project of the maintainer, for its landing page, branding and scroll-based storytelling. The maintainer will name more design repositories when the phase begins.

**Rules.** The backend, the API contracts, the database and the security controls stay as they are. A backend change that is truly necessary needs its own reason and approval.

### Final release

TaintTrace is complete when all of this is done:

- A new clone works by following the guide, natively and with Compose. All suites and workflows pass on the final commit, and advisories are checked again that week.
- The final security, functional and performance checks pass. Backup and restore of the private database are practised on a copy.
- Licenses and third-party attribution are reviewed, and the project license is added.
- The complete Git history is scanned for secrets.
- README, architecture diagrams, security notes and limits match the product.
- Benchmark and evaluation results are reported as measured, including the missed Phase 3.2 target.
- The scripted demonstration and a real local AI demonstration are clearly told apart, with screenshots and a video.
- A GitHub release is published, followed by a public announcement.

**Publishing the project and hosting the application are separate decisions.** The application is built for one trusted user and is not opened to the public. The [release readiness review](release-readiness.md) lists the present gaps. Any tag or release needs the maintainer's approval.

CampusLens 2.0 is a separate project. It waits until TaintTrace is finished, released and announced.

## Engineering principles

These apply to every phase:

- **No personal spending.** Computing resources and student credit are used sparingly.
- Clean, modular and understandable code. No unnecessary dependency or abstraction, and no tangled generated code.
- Technical claims need evidence. Test results, benchmarks and contribution history are never invented.
- Maintainability and accessibility are requirements.
- The maintainer must be able to understand and explain the architecture.

## Cost and deployment

Personal spending stays at CAD $0. Approved cloud sessions use Azure student credit, at most CAD $5 each and as little as possible. Use free local tooling. Before deployment, review the CAD estimate, resource inventory, credit terms, security configuration, budget alerts and teardown procedure. Alerts do not cap spending. Never assume credits apply or can be combined.

If deployment is justified, prefer Azure and pick one execution model and one job queue. Use least-privilege access, short-lived deployments and verified teardown. Require explicit approval for charges. Exclude managed Kubernetes, paid GPU instances, NAT gateways and costly managed databases.

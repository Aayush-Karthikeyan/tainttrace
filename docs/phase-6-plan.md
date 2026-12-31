# Phase 6 plan: infrastructure engineering

**Status.** The maintainer accepted 6A on commit `2b40d2356cc5b903031d2e5dbaabb8f68e2bf628` and approved 6B and its pinned downloads, subject to a security review. **The source of 6B is ready and tested without Prometheus and Grafana. Both of their images [stay blocked](phase-6b-security-review.md) until the maintainer decides**, so 6B is [not finished](#6b-status). The [roadmap](roadmap.md#phase-6-infrastructure-engineering) tracks progress. [Phase 5 is closed](phase-5f-review.md#phase-5-closure).

Phase 6 practises the tools that run software in real teams, on an application whose behavior is known and tested. **6A to 6C also improve TaintTrace itself. 6D and 6E are labeled exercises:** one user on one computer needs neither Kubernetes nor Terraform. 6F joins the parts and proves that they work together.

## Overview

| Checkpoint | The question it answers | Main tools | Needs first | Estimated effort |
| --- | --- | --- | --- | --- |
| [6A. Settings and logs](#6a-settings-and-structured-logs) | What can be set, and what happened when? | Python's standard library | Approval of this plan | 45 to 75 minutes |
| [6B. Dashboards](#6b-local-metrics-and-dashboards) | Is it working, is work piling up, what fails? | Prometheus, Grafana | 6A and proposal approval | 3 to 4½ hours |
| [6C. Deployment](#6c-deployment-rollback-backup-and-restore) | Can a version be replaced, taken back, and its data restored? | Docker Compose, `pg_dump`, GitHub Actions | 6A and a privacy check | 75 to 120 minutes |
| [6D. Kubernetes](#6d-local-kubernetes) | How does the same application run in a cluster? | kind, kubectl, Kustomize | 6A and 6C | 2 to 3 hours |
| [6E. Terraform](#6e-terraform) | Can the platform be rebuilt from files alone? | Terraform or OpenTofu | 6D | 1 to 2 hours |
| [6F. Integration](#6f-integration-and-final-verification) | Does everything work together, from an empty folder? | All of them | 6A to 6E | 60 to 90 minutes |

**Effort: about 9 to 15 hours in total.** It counts assisted implementation with local tests and documentation. 6B, 6D and 6E bring tools this project has never used, so their estimates are less certain. Allow additional time for maintainer reviews, exercises, downloads and hosted checks.

**A good place to stop is after 6C.** Everything with a direct benefit for TaintTrace is done by then. 6D and 6E can be shortened or left out without any loss for the product.

## Rules for every checkpoint

- **Zero personal spending.** No Azure, no paid service, no managed Kubernetes, no payment method. Everything runs on the maintainer's computer or on the free runners for public repositories.
- **Off by default.** Dashboards, the cluster and Terraform are additions. Without them, the native Windows application and the Compose demonstration start with the same containers, networks and ports as today.
- **Fixed versions.** Images are pinned by digest and programs by checksum. Each download is approved first, with its size, and is scanned before it is used. New findings need the maintainer's decision. The [Security workflow](../SECURITY.md#advisory-maintenance) keeps blocking everything that is not approved.
- **Own names.** Tests use their own Compose project and their own cluster. A cleanup removes only what carries these names. The two private databases are not opened, and no test runs next to the real model.
- **Honest results.** The first failure of a check is recorded, also when a later run passes. A check is never repeated automatically to make it pass.
- **Few documents.** The whole phase adds five: this plan, a settings page, the security review of the monitoring images, a runbook and one review.
- Each checkpoint ends with a report, green hosted workflows, an exercise for the maintainer and an update of the maintainer's private project guide, which stays outside Git. The next one waits for approval. The maintainer runs all Git commands.

**The unchanged list.** These facts are proved at the end of every checkpoint:

| Must stay the same | Proof |
| --- | --- |
| The verdict rules, the evaluation code and results, the closed held-out cases | Comparison with commit `54ba44a`, byte for byte |
| The API, the database tables and the reason codes | Comparison of the API description, the migrations and the lists of codes |
| All behavior | The complete suites on Windows and Linux, both browser tests and the 109 Compose checks |
| The safeguards | No new right and no weaker check. No new network path and no new published port, except those named below |

## 6A: settings and structured logs

**Purpose.** One place shows every setting, and every log line can be read by a person and by a program. Dashboards, deployments and the cluster all build on this. It takes over [item 9 of the audit](phase-5f-review.md#9-one-page-for-settings-and-logs). Today nine environment variables exist, five of them are in no document, and the log lines have no time.

**Skills.** Documented configuration, structured logging, keeping secrets out of logs.

**Tools.** Python's `logging` module with a small formatter. No new package.

**Deliverables**

- `docs/configuration.md`: every setting with its place, reader, default, effect and whether it is secret.
- A test that compares this page with the code, the Dockerfiles, `compose.yaml` and the website.
- One log format with time in UTC, level, service, event, and where they apply job, outcome, duration and the place of an error. Containers write one JSON object per line. The Windows programs write the same facts as readable text, and `compose.ps1 logs` shows them as readable text too.
- Remove `.env.example` after checking runtime code, build and test configuration, launchers and onboarding. The old Ollama variables appeared only in the template. The references to the filename were historical or part of the Git ignore exception. The Windows launchers, direct CLI, website, CI and Compose commands do not depend on the template.

**Dependencies.** Approval of this plan. No download.

**Acceptance tests**

1. A variable that is used but not on the page fails the test. So does one that is on the page and not used. The test suite deliberately introduces both kinds of drift in memory.
2. During all Compose checks, every line of the API, the worker, the preparation step and the scripted model is valid JSON with time, level, service and event. PostgreSQL and Next.js keep their own formats, and the page says so.
3. Marked words in a source file, a password, the startup token and an error message appear in no log line.
4. A killed worker, a missing database and a failed job can each be recognized from the logs alone.

**Exercise.** In the disposable Compose demonstration, keep the authenticated System status page open while stopping and restarting its database. Use the API and worker event timestamps to identify which service observed the outage first and when each observed recovery. The API observes database health through authenticated requests. The worker observes health as it polls and registers.

**Trade-off.** Tests that compare exact log lines must be adapted. No other expectation changes.

**Estimated effort.** 45 to 75 minutes. For the maintainer: one review, one push and the exercise.

### 6A acceptance record

The maintainer formally accepted 6A on commit [`2b40d2356cc5b903031d2e5dbaabb8f68e2bf628`](https://github.com/Aayush-Karthikeyan/tainttrace/commit/2b40d2356cc5b903031d2e5dbaabb8f68e2bf628). GitHub Actions confirmed all four workflows on that commit.

| Hosted check | Result |
| --- | --- |
| [Python Windows](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52891339165) | Passed the regression suite, Ruff, mypy, OpenAPI check and native Edge accessibility test. |
| [Python Ubuntu](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52891339165) | Passed the pinned test-image regression suite, temporary PostgreSQL checks and OpenAPI check. |
| [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52891339141) | Passed. |
| [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52891339129) | Passed under the existing advisory policy. |
| [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52891339136) | Passed the isolated Compose exercise, including outage and recovery, Chromium and fixture cleanup. |

The Linux runner supplies the live Compose evidence that was unavailable locally. The outage exercise used the disposable scripted demonstration. The API observes database recovery on an authenticated health request, while the worker observes it through its existing polling and registration loop. PostgreSQL and Next.js retain their own log formats. The Phase 5 advisory deadlines and the open synchronized-folder privacy check still apply. [Configuration and service logs](configuration.md#read-service-logs), [Phase 5 limitations](phase-5f-review.md#known-limits)

### 6A verification record

- All four hosted workflows succeeded on the accepted Phase 5 commit `54ba44a`. The local starting commit `0bf1e94` contains documentation changes since that baseline. The 6A hosted results are recorded above.
- The final full Windows suite passed 944 tests and skipped 3, with zero failures. The skips cover two symbolic-link cases and a Linux-only connection-table check. The focused 6A run passed 31 checks, including a real database outage and recovery for both API and worker, graceful worker shutdown, failed-job diagnostics, log redaction, configuration drift and the Compose log viewer. The generated OpenAPI matched the committed artifact. Ruff, mypy, `pip check`, and the rendered Compose configuration passed. The frontend's generated API check, TypeScript, ESLint, 22 unit tests and production build passed.
- The first local baseline attempt hit the Windows sandbox's temporary directory permissions. With permission to run in the isolated directory, the long-path baseline reported 911 passed, 3 skipped, 6 failed and 19 setup errors. The failed checks all involved Semgrep. Native Edge's first attempt also reached a failed Semgrep job. On a shorter path the installed scanner passed, and the Edge workflow passed its single test with the accessibility checks. A short snapshot on `D:` exposed hard links in checked-in fixture copies, and the evidence reader rejected them. For the final Python run, a short private directory on `C:` was used with copied fixtures checked for a single link.
- The initial 6A checks also caught an environment-name matcher that omitted a digit, two typing issues, and older tests still asserting the previous log text. The first full run on `C:` passed 943 tests and failed one. A reason-code test had counted log event names as browser-facing reasons. The test now distinguishes the event argument from reason-code literals, and all nine tests in that module passed after the fix. The Linux Docker engine was unavailable, which leaves live Compose log validation and the container browser unverified locally.

## 6B: local metrics and dashboards

**Proposal.** Add one dashboard and five alerts for the local scripted Compose demonstration. Keep the 6A logs as the source for individual cases and native Windows reviews. Add `compose.observability.yaml`, a small Python metrics module, provisioning and rule files, and focused tests. Record any new settings in `docs/configuration.md` and extend its consistency test. Prometheus evaluates the rules and Grafana displays their state. Notification delivery and host monitoring are outside this checkpoint.

### Versions and budget

Download figures are compressed `linux/amd64` registry sizes and the published universal wheel size. The authorized downloads were completed and matched the published image digests and wheel hash. The approved proposal gave 101.30 and 276.71 MB. Those numbers were mebibytes, so the correct ones are 5% higher.

| Tool | Recommended artifact | Download |
| --- | --- | --- |
| Prometheus **3.13.7** (Apache-2.0) | `prom/prometheus-linux-amd64:v3.13.7-distroless`, manifest `sha256:4d8daef6a5637305980a935df94f4b329dbcdbc022a64b35a7c584fa2a2c83de`. The 3.13 LTS line is supported through July 31, 2027. [Release](https://github.com/prometheus/prometheus/releases/tag/v3.13.7), [image](https://hub.docker.com/layers/prom/prometheus-linux-amd64/v3.13.7-distroless/images/sha256-4d8daef6a5637305980a935df94f4b329dbcdbc022a64b35a7c584fa2a2c83de), [LTS schedule](https://prometheus.io/docs/introduction/release-cycle/) | 106.2 MB |
| Grafana OSS **13.4.1** (AGPL-3.0) | `grafana/grafana:13.4.1-distroless-slim`, manifest `sha256:7cc76953fd56a686f504fe3457bad766db2d2178285a087cb6c24c2b96502a0f`. Use it as a separate, unmodified service. The proposal expected a built-in Prometheus data source, but [the slim image has none](phase-6b-security-review.md#the-grafana-image-does-not-fit). [Edition and image variants](https://grafana.com/docs/grafana/latest/setup-grafana/configure-docker/), [image](https://hub.docker.com/layers/grafana/grafana/13.4.1-distroless-slim/images/sha256-7cc76953fd56a686f504fe3457bad766db2d2178285a087cb6c24c2b96502a0f) | 290.2 MB |
| Python `prometheus-client` **0.27.0** (Apache-2.0 and BSD-2-Clause) | Pin the universal wheel and its published SHA-256 `1698cdc725dec6256cc9e7080217907ac8dd6cc7fa580eefd11af72c9db10b78`. [PyPI release files](https://pypi.org/project/prometheus-client/0.27.0/#files) | 68.5 kB |

**Approval envelope.** CAD $0, about **396 MB** for those three artifacts. Reuse the existing pinned application build inputs and relay image. Recheck the manifest digests and sizes at implementation. A different artifact or additional downloads require approval.

**Resource estimates.** Allow **2 GiB of free disk** for image layers and two local named volumes. Estimate **300–650 MiB RAM** and **0.05–0.25 vCPU** in typical steady use. Start with limits of 384 MiB and 0.5 vCPU for Prometheus, 512 MiB and 0.5 vCPU for Grafana, and 128 MiB and 0.2 vCPU for the relay. Measure all three services on the fixture workload. Retain Prometheus data for **7 days or 256 MB**, whichever limit is reached first, and allow extra volume space for the write-ahead log and compaction. [Prometheus 3.13 storage](https://prometheus.io/docs/prometheus/3.13/storage/)

### Metrics and dashboard

| Signal | Collection and allowed application labels |
| --- | --- |
| API requests and latency | `tainttrace_http_requests_total` and `tainttrace_http_request_duration_seconds`, labeled by allowlisted route identifier and status class (`2xx` through `5xx`). Use a fixed `unmatched` bucket for unknown routes. |
| Job run duration | `tainttrace_job_run_duration_seconds`, labeled by `kind` and dispatch outcome (`done`, `failed`, `queued`, `waiting`, `stale`, `unrecorded`). Reuse the 6A monotonic duration. Investigation duration is worker run time per dispatch. Queue time and earlier runs are excluded. |
| Outcomes, attempts and retries | `tainttrace_job_outcomes_total{kind,outcome}` counts committed `done`/`failed` transitions, including lease reconciliation. `tainttrace_job_attempts_total{kind}` counts committed attempt starts. `tainttrace_job_retries_total{kind,cause}` counts committed requeues after errors and reclaims after expired leases. Waking an ordinarily deferred job is part of its wait cycle. These process counters reset on restart and can miss the last observation if a process dies immediately after commit. |
| Queue depth and waiting | `tainttrace_queue_jobs{kind,state}` counts active jobs (`queued`, `running`, `waiting`). `tainttrace_waiting_jobs{kind,reason}` uses `model_unavailable`, `model_capacity`, `investigation_busy` or `other`. Show the age of the oldest job currently waiting and, separately, the time since the oldest unclaimed job became due. |
| Availability | Prometheus `up` for each metrics listener. The API's optional sampler exposes `tainttrace_database_ready`, `tainttrace_worker_present` and the last successful queue sample time. Worker presence uses the existing registration check. |

`kind` is `scan`, `import` or `investigation`. Use fixed histogram buckets and predeclare finite label values. A schema test checks metric names, labels and allowed values, with a ceiling of 1,000 application series across the two targets. Exclude project and user names, IDs, worker owners, paths, query strings, SQL, source, model replies, error details and exemplars. Use fixed service aliases for Prometheus target labels. The API uses its existing database access for one read-only sampling cycle every 15 seconds, with at most one cycle in flight and a one-second SQL statement timeout. Aggregate only active jobs and use the existing state index. Scrapes serve cached measurements and omit queue gauges after a failed refresh or a sample age over 45 seconds. Request paths and the worker poll loop gain zero database queries.

Provision one read-only dashboard and one data source for Prometheus from checked-in files with stable UIDs. The dashboard shows availability and alert state, request rate and 5xx errors, p50/p95 durations and sample counts, active queue depth and wait reasons, and job outcomes and retries. Scrape the two static `/metrics` endpoints every 15 seconds with a 3-second timeout and limits of 600 samples and 1 MB per target. Evaluate rules every 15 seconds. [Prometheus configuration](https://prometheus.io/docs/prometheus/latest/configuration/configuration/), [Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/)

### Compose isolation and lifecycle

The override enables a dedicated metrics listener in the API and worker. It attaches Prometheus and both listeners to an isolated scrape network. Each listener binds to its scrape interface and authenticates its own generated scrape token from a secret file. With the override active, bind API HTTP only to its existing `app`, `data` and `model` interfaces and loopback. This preserves the current Compose reachability matrix and health probe and keeps port 8000 off the scrape interface. Prometheus serves its query interface only on a separate network shared with Grafana. A second instance of the existing fixed-destination relay publishes only Grafana on `127.0.0.1:3001`, using a separate frontend and edge with the existing isolation pattern. Prove reachability from both names and direct addresses. [Existing relay](../containers/door.py), [Docker isolated and loopback networking](https://docs.docker.com/engine/network/port-publishing/)

Applying or removing the override requires one explicit reconfiguration of the demo. With the override active, start and stop only `prometheus`, `grafana` and the Grafana relay, without Compose dependencies. API, worker, website and PostgreSQL keep running and retain their volumes. The base Compose file and native launch get no metrics listener, socket, query or published port. Check for network and port conflicts when enabling the override.

Run the observability containers as non-root, drop all capabilities, use read-only root filesystems, forbid privilege gain and cap process counts and logs. Mount provisioning read-only, and keep writes in the named data volumes and bounded temporary filesystems. The observability services receive neither application volumes nor database or startup credentials. Generate a random local Grafana admin password in a private, ignored file and read it with Grafana's built-in file provider. Disable anonymous access, sign-up, reports, update checks, preinstalled plugin downloads and external alert contact points. Keep the Prometheus admin and lifecycle APIs disabled. [Grafana file provider](https://grafana.com/docs/grafana/latest/setup-grafana/configure-grafana/#file-provider)

### Rules and fault tests

| Alert | Condition | Fault and recovery in disposable fixtures |
| --- | --- | --- |
| `ApiScrapeDown` | API target down for 1 minute | Stop the fixture API, restart it, verify the alert clears. |
| `WorkerUnavailable` | Worker target down, or database checks succeed while worker registration is absent, for 1 minute | Stop and restart the fixture worker. Verify queue work continues after recovery. |
| `DatabaseUnavailable` | API scrape works and its database check fails or its most recent successful sample is older than 45 seconds, for 1 minute | Stop and restart the synthetic PostgreSQL instance. Verify API liveness still answers, readiness fails, and stale queue data is absent. |
| `QueueStalled` | With working API, database and worker, a due job remains unclaimed for more than 2 minutes and the condition persists for 1 minute | Keep the fixture worker registered while a test double pauses claims. Restore claims and verify the job runs and the alert clears. A future scheduled wait stays below this alert. One worker takes one job at a time, so more than about three minutes of queued work fires it as well. The counter of attempts tells a busy worker from a stuck one. |
| `ApiServerErrors` | At least 3 additional 5xx responses over 5 minutes while the API is reachable and the database check passes | Inject a failure of a known route in the fixture API test harness, then restore the route. Verify successful requests and alert resolution after the window elapses. |

### Approval and acceptance

1. On approval, add the exact wheel pin to Windows, API, worker and Linux test locks using the existing lock workflow. Recheck release advisories, attribution, license notices and published digests. Scan the two images and rebuilt runtimes with the existing Security policy, plus review the pinned images' bundled Go modules and runtime components against upstream advisories that package scans can miss. Record versions, results and any coverage gaps. Review the data source for Prometheus and the direct file-secret setup on the approved image. Each new finding needs a fix or the maintainer's specific decision before acceptance. Existing approvals retain their current scope and deadlines.
2. Compare base Compose service, network and port definitions and prove the normal Windows and base Compose launches have no metrics side effects. With the overlay enabled, only `127.0.0.1:3001` is newly published. Prove scrape authentication, private network isolation, denial of access from the LAN and from containers to host services or the internet, and that starting or stopping observability leaves the application container start times, jobs and volumes intact.
3. Prove both targets scrape successfully and the provisioned dashboard renders fixture activity. Check exact observed counts for success, terminal failure, retry, expired lease recovery, and a normal wait. Verify timing buckets, the series budget, and that seeded private markers never appear in exposition, labels, alert annotations, dashboards or service logs.
4. Every rule passes `promtool test rules` for pending, firing and resolved states. A deliberately altered threshold fails a rule test. The five live fault cases fire within the specified `for` duration plus two evaluation intervals after their predicates become true, and clear within two intervals after the predicates become false. Record the dashboard-only outage exercise from the isolated project. [Prometheus rule tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/)
5. Compare with the accepted 6A baseline for protected verdict and evaluation files, the generated OpenAPI, migrations, browser reason codes, 6A log samples and existing safeguards. On the same warmed runner, compare 200 fixture reads and 10 scripted investigation runs with the overlay off and on. The API p95 may increase by at most the larger of 5 ms or 10%, and median worker run duration by at most the larger of 250 ms or 10%. Measure against the resource limits above. Complete relevant Windows and Linux Python, frontend, Compose, browser and Security checks on one commit.

**Estimated effort.** 3 to 4½ hours of implementation and local verification. This includes the instrumentation, isolated networking, provisioning, alert and fault tests, and measurement. Allow additional time for the maintainer's advisory review and hosted checks.

### 6B status

**State on December 30, 2026: the source is ready and tested. Prometheus and Grafana have never run, so 6B is not finished.** The [security review](phase-6b-security-review.md) explains why their images are blocked and which decisions are open. Until then, `observe-start` refuses.

| Part | State | How it was checked |
| --- | --- | --- |
| Metrics, protected listener, queue sampler, counting only after a commit | Ready | 28 focused tests on Windows and Linux, with a real PostgreSQL |
| The commands `observe-*`, their secrets and the second relay | Ready | Tests, and real containers with stand-ins |
| Closed networks, token, independent start and stop | Works **with stand-ins** | [Real containers](#results-with-stand-ins) |
| The signals behind the five alert rules | Correct **with stand-ins** | [Five real faults](#results-with-stand-ins) |
| Cost for the application | Within the limits **with stand-ins** | [Comparison](#results-with-stand-ins) |
| The alert rules in Prometheus: pending, firing, resolved | **Open** | The rule tests are written. `promtool` has never run |
| The dashboard in Grafana | **Open** | Every metric in it exists. The approved image has no data source for Prometheus |
| Memory and processor time of Prometheus and Grafana | **Open** | Nothing was measured |
| Hosted workflows | **Open** | They have not run on this source |

**What a stand-in is.** A small test program ran in this project's own API image, at the place of Prometheus or Grafana. It had the same networks, addresses, user, limits and secrets. It proves the surroundings and the numbers, and nothing about Prometheus or Grafana themselves.

#### Results with stand-ins

All of this ran on December 30, 2026 in the separate project `tainttrace-observe` with synthetic data.

- **Isolation.** The place of Prometheus reached only the two metrics listeners, the place of Grafana only Prometheus, and the relay only Grafana. None of them reached the database, the API, the website, the internet or this computer. The only new port was `127.0.0.1:3001`, and it did not answer under the computer's network addresses.
- **Token.** A request without a token, or with the token of the other service, got the answer 401.
- **Independence.** Starting and stopping the monitoring services left the application containers untouched: the same containers, start times and restart counts.
- **Off by default.** Without the overlay there was no listener, secret, setting, network or port for metrics.
- **Exact numbers.** The counters equalled the database: two scans, one investigation, and one import that failed after one retry. No identifier, file name, project name or alert text appeared in the output. The two services show 506 and 231 values, and 600 each are allowed.
- **Faults.** Each fault made only its own condition true:

| Fault | Condition | Seen after | Over after the repair |
| --- | --- | --- | --- |
| Worker stopped | `WorkerUnavailable` | At once | 3 seconds. A scan that was queued meanwhile then ran |
| A due scan is locked, and the worker runs | `QueueStalled` | 12 seconds. The scan's due time had been moved back by 110 seconds | 14 seconds. The scan then ran |
| Database stopped | `DatabaseUnavailable` | 14 seconds. The API was live and not ready, and no old queue number was shown | 13 seconds. All jobs were still there |
| Six reads without the database | `ApiServerErrors` | Six server errors were counted | The five-minute window needs Prometheus |
| API stopped | `ApiScrapeDown` | At once | 3 seconds. Its counters began at zero again |

An investigation that waited for the model was counted as waiting and not as stalled. Prometheus will add its own delay: up to 15 seconds until it reads, the 60 seconds of the rule, and up to 15 seconds until it decides.

- **Cost.** Four runs in the order on, off, off, on, each with 1,000 reads and 10 scripted investigations:

| | Without metrics | With metrics | Allowed increase |
| --- | --- | --- | --- |
| Reads: 95 of 100 are faster than | 94.5 ms | 93.0 ms | 9.5 ms |
| Investigation, middle value of 20 | 3,252 ms | 3,262 ms | 325 ms |
| Memory of the API | 113 and 116 MiB | 115 and 115 MiB | Its limit is 512 MiB |
| Memory of the worker | 108 and 111 MiB | 112 and 110 MiB | Its limit is 1,536 MiB |

For comparison: two runs with the same setting differed by up to 12 ms for reads and 9 ms for investigations. So any cost is small, and this test cannot separate it from chance.

#### Repaired before the first commit

- Prometheus would have run as a user who cannot write into its data folder.
- `observe-disable` would have reported success and left Prometheus, Grafana and port 3001 running, because Compose ignores the services of a profile that is not named.
- The metrics listener looked up the name of its own address, which could have delayed the start of a service.
- Grafana had functions switched on that the dashboard does not need: SQL expressions, snapshots, public dashboards and news.

#### Failures on the way

- The first complete run of the source as it was found: 950 passed, 3 skipped, **3 failed**. A check still expected the old number of locked packages.
- The first type check after the repairs found one error in a new function.
- 14 defects were put into copies of the code on purpose. The first run noticed 13. A test for the labels was missing and was added.
- The live run stopped twice because of its own test data: ten alerts at one place in one report, and ten imports at the same time. The application refuses both.
- The first complete Linux run of the final source: 986 passed, 5 skipped, **1 failed**. Other checks overloaded the computer at that moment. This older test of the first agent loop allows 0.35 seconds until the model is asked. That took 0.1 seconds on the quiet computer and 0.5 to 0.7 seconds under load. The test was not changed, and the complete run was repeated on the quiet computer.

#### Final checks

| Check | Result |
| --- | --- |
| All Python tests on Windows | 988 passed, 3 skipped |
| All Python tests in the Linux test image, with the command of the Python workflow | 987 passed, 5 skipped. The five are for Windows only |
| Complete Compose check of the normal demonstration, with a database outage and a restart | 128 checks passed |
| Image check of the rebuilt images | No problem |
| Style, types, API description, links | No problem |
| Known advisories of the locked Python packages | None that needs a review |
| Contents of the rebuilt API and worker images | The same 87 Debian packages as in the reviewed base. `prometheus-client` 0.27.0 is the only new Python package |
| Verdict logic, evaluation, database migrations, API contract and website | No file changed since `54ba44a` |

Two checks did not run here. The Security workflow scans the rebuilt images for known advisories. The browser tests were not repeated, because no website file changed.

## 6C: deployment, rollback, backup and restore

**Purpose.** Replace a running version without losing data, return from a bad one, and get the data back after a loss. Today a new build replaces the old images, nothing records which version runs, there is [no automatic backup](phase-5f-review.md#known-limits), and a restore was never practised.

**Skills.** Release process, rollback, disaster recovery, and measuring how long a recovery takes.

**Tools.** Docker Compose, PostgreSQL's own `pg_dump` and `pg_restore`, the existing launcher and GitHub Actions. No new tool and no download.

**Deliverables**

- **Releases.** Images carry the commit they were built from. A private list records each release with its images, table version, time and result.
- **`deploy`:** check, back up, prepare the tables, start, wait until healthy, run a short test, record. If a step fails, the previous images return, and the failed release stays in the list with its reason.
- **`rollback`:** returns to the previous images. If the table version differs, it stops and names the restore as the only way. It never undoes a migration, because that deletes review data.
- **`backup` and `restore`:** a backup has a checksum, the table version and the number of rows. A restore goes into a new, empty volume and is compared with the saved checkpoints. The old volume stays until the maintainer deletes it.
- The same two commands for the native database, tested only on temporary servers.
- `docs/runbook.md`: what to do in each case, with measured times.
- A rehearsal of all of this in the Containers workflow, on the disposable runner.

**Dependencies.** 6A. A folder for backups that no cloud drive synchronizes, because backups hold review data. The maintainer first finishes the [privacy check of the project folder](phase-5f-review.md#open-privacy-checks).

**Acceptance tests**

1. Deploying the same commit twice changes nothing the second time.
2. A deliberately broken release returns to the previous one by itself. No decision is lost.
3. After the volume is lost, a restore brings back every case, decision and history entry. The rules that protect the history still work.
4. A damaged backup is refused before anything changes.
5. A deployment that is interrupted at any step can be repeated.
6. No password appears in a log, a process list or the release list.
7. The times for deployment, rollback and restore are measured, on this computer and on the runner.

**Exercise.** Decide on a case in the demonstration, make a backup, delete the volume of the demonstration, restore it and find the decision again.

**Limits.** Each computer builds its own images from the same locked inputs. The usual way is to build once and publish, but that waits for a license and a review of third-party terms. A deployment interrupts the application for a short time.

**Estimated effort.** 75 to 120 minutes. For the maintainer: the privacy check before the start, a folder for backups, one or two pushes and the exercise.

## 6D: local Kubernetes

**Purpose.** Practise the common platform for running containers, with an application whose correct behavior is already tested. **TaintTrace does not need Kubernetes, and Compose stays the supported way.**

**Skills.** Workloads, health checks, limits, network rules, updates without a gap, and finding faults in a cluster.

**Tools**

| Tool | Version today | License | Download |
| --- | --- | --- | --- |
| [kind](https://github.com/kubernetes-sigs/kind/releases/tag/v0.33.0), runs a cluster inside Docker | 0.33.0 | Apache 2.0 | 11 MB |
| Kubernetes node image for kind | 1.37.0. The line 1.37 is supported until October 28, 2027 | Apache 2.0 | 388 MB |
| kubectl with Kustomize | 1.36.1, already installed with Docker Desktop. [One version of difference is allowed](https://kubernetes.io/releases/version-skew-policy/#kubectl) | Apache 2.0 | None |

**Step 1 is a proof with a limit of 30 minutes.** A small cluster must start, load our images, run them with a read-only root, and block a forbidden connection. Loading images from Docker's present storage is a [known open problem of kind](https://github.com/kubernetes-sigs/kind/issues/3795), also on Windows. The plan is to build without extra build records, export each image for one platform and load that file. If the proof fails, the checkpoint stops with a report.

**Deliverables**

- `deploy/kubernetes`: a base and two small variants, for this computer and for CI.
- The database as a StatefulSet with its own volume, the migration as a Job, and Deployments for the API, the worker, the website and the scripted model. The services keep the names that the program already uses, so no application code changes.
- The [light health questions of 5F](phase-5f-review.md#5-make-the-health-checks-light-and-honest) decide about restarts ("live") and about traffic ("ready").
- The limits from Compose, the strictest [Pod security level](https://kubernetes.io/docs/concepts/security/pod-security-standards/#restricted), passwords created by a script and never stored in Git, and network rules that allow the same connections as the Compose networks.
- A script to create, deploy, check and delete. It has its own access file and refuses to work on any other cluster.
- A hosted workflow that runs the same check.

**Dependencies.** 6A for the logs and 6C for the release names. Approval of both downloads.

**Acceptance tests**

1. The script builds the cluster from nothing, a scripted review works from the scan to the decision, and everything is removed again. Twice in a row.
2. Forbidden connections fail when they are tried: website to database, worker to website, and everything to the internet. A network rule without a network plugin that enforces it [has no effect](https://kubernetes.io/docs/concepts/services-networking/network-policies/), so the rules must be tested and not only written.
3. A container that asks for more rights is refused.
4. A release that never becomes ready does not replace the running website, and `kubectl rollout undo` cleans it up.
5. A worker is deleted in the middle of a job, and the job still ends exactly once. Two workers share the queue, and no job runs twice.
6. The database container is deleted, and the data is still there.
7. Other Docker projects and other clusters on this computer are unchanged.

**Exercise.** Deploy an image name with a typing error. Find the cause with `kubectl get`, `describe` and `logs`, and repair it.

**Risks and limits**

- **The cluster runs in one privileged container.** Compose needs no such right. Docker's virtual machine is the boundary, and the cluster exists only during the exercise.
- **The node image is not part of TaintTrace, and it will have many findings of its own.** It is also behind Kubernetes 1.37.4, the newest correction. The proposal is to scan it once, record the result and use it only on this computer and on the disposable runner. That needs its own decision, and nothing is added to the list of exceptions for it.
- The website port listens on `127.0.0.1` only. This must be set, because kind [opens such ports to the network by default](https://kind.sigs.k8s.io/docs/user/configuration/#extra-port-mappings).
- **The API can have only one copy.** It keeps sessions in memory, and every start creates a new token. An update of the API therefore ends all sessions. The website can be updated without a gap. Changing this would change the application, so it is only documented.
- The example projects must be copied into place. Kubernetes mounts such files through links, and TaintTrace refuses links. That protection stays.
- The cluster and the real model need too much memory together. They never run at the same time.

**Estimated effort.** 2 to 3 hours, including the proof. For the maintainer: approval of the downloads, a decision after the proof, one or two pushes and the exercise.

## 6E: Terraform

**Purpose.** Describe infrastructure in files, see each change before it happens, and rebuild everything from nothing. The target must exist, must otherwise be made by hand, and an unnoticed change to it must matter.

**Skills.** Infrastructure as code, state, differences between plan and reality, and tests for infrastructure.

| Target | Meaningful? | Feasible and free? | Recommendation |
| --- | --- | --- | --- |
| **A. The local cluster and its platform layer:** the cluster itself, namespaces, limits, basic network rules and a deployment account with few rights | Yes. It replaces manual steps of 6D and can be destroyed and rebuilt in minutes | Yes, CAD $0. Nothing leaves this computer | **Yes** |
| **B. The rules of the GitHub repository,** for example no forced push to `main`. Today `main` has no such rule | Yes, and it is the only target that stays | Free for [public repositories](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets). It needs a token that may administer the repository, and it changes something outside this computer | Not in this phase. The maintainer can set the same rule by hand |
| **C. The deferred Azure design,** checked against invented answers | Little. Nothing would ever be created | Free, but no proof that it works | No |

**Tools.** Two open-source plugins, for kind and for Kubernetes, and one of these programs:

| | Terraform 1.17 | OpenTofu 1.13 |
| --- | --- | --- |
| License | [Business Source License 1.1](https://github.com/hashicorp/terraform/blob/main/LICENSE). Free for this use, but **not open source** | [MPL 2.0](https://github.com/opentofu/opentofu/blob/main/LICENSE), open source |
| Files and commands | The same | The same |
| State file, which holds the key of the cluster | [Plain text](https://developer.hashicorp.com/terraform/language/state/sensitive-data) on this computer | [Can be encrypted](https://opentofu.org/docs/language/state/encryption/) |
| Name | The better-known one, and the one this checkpoint names | A separate version of Terraform. What is learned with one applies to the other |

**Deliverables**

- `infrastructure/cluster` and `infrastructure/platform`, applied one after the other. The [documentation of the Kubernetes plugin](https://registry.terraform.io/providers/hashicorp/kubernetes/latest/docs) warns against doing both in one step.
- **A clear border:** Terraform owns the cluster and the platform layer. Kustomize owns the application. Nothing is managed twice.
- Values for two sizes: this computer and CI.
- Tests with [simulated plugins](https://developer.hashicorp.com/terraform/language/tests/mocking), which need no cluster, in the hosted workflow.
- The state stays in the private folder. It never goes into Git or into a workflow file.

**Dependencies.** 6D. The choice between the two programs, and approval of the download (about 35 MB for OpenTofu; the size of Terraform is checked before 6E).

**Acceptance tests**

1. From nothing to a working cluster with the application, and back to nothing. The time is measured.
2. A second run right after the first one reports no change.
3. Somebody changes a limit by hand. The next plan shows exactly this difference, and applying it repairs it.
4. The tests refuse a port that is open to the network, an image without a digest and an account with too many rights.
5. No state file, key or password is in Git. A search for secrets proves it.

**Exercise.** Change a limit with `kubectl`, find the difference with `plan`, repair it, then destroy and rebuild the cluster.

**Risk.** The [plugin for kind](https://github.com/tehcyx/terraform-provider-kind) comes from the community and not from the makers of kind. If it is not reliable, the script of 6D creates the cluster, and Terraform manages only the platform layer with the official plugin.

**Estimated effort.** 1 to 2 hours. For the maintainer: the choice of the program, approval of the download, one push and the exercise.

## 6F: integration and final verification

**Purpose.** Show that the parts form one system, that somebody else can repeat it, and that everything from Phase 5 still holds.

**Skills.** Runbooks, planned failure drills, and explaining a whole system.

**Tools.** Those of 6A to 6E. Nothing new.

**Deliverables**

- One documented path from a new clone: create the platform, deploy, watch, break, repair, destroy.
- The dashboard and the alert rules of 6B also run in the cluster, from the same files.
- One table of drills with measured times: worker lost, database lost, bad release, volume lost, complete rebuild.
- `docs/phase-6-review.md` with results, limits and an honest comparison of Compose and Kubernetes for this project. An updated [architecture page](architecture.md) and runbook.

**Dependencies.** 6A to 6E. If 6D or 6E was left out, 6F covers the parts that exist.

**Acceptance tests**

1. The whole path works twice in a row from a new clone outside the project folder.
2. The four existing workflows and the new one pass on the same commit.
3. Every line of the unchanged list is proved against `54ba44a`.
4. The maintainer runs one drill with only the runbook, and can explain each part.
5. Afterwards the computer has no cluster, container, volume or network that was not there before.

**Exercise.** The complete path, without help.

**Estimated effort.** 60 to 90 minutes. For the maintainer: the complete path, one push and the decision about the acceptance of Phase 6.

## Left out, and why

| Left out | Reason |
| --- | --- |
| Azure, managed Kubernetes, paid services | Excluded by the maintainer |
| Helm | One application with two small variants. Kustomize is part of kubectl |
| Argo CD, Flux | They need a cluster that always runs |
| Service mesh, ingress controller, certificates | One entrance, on this computer only |
| Loki, OpenTelemetry, Alertmanager | One command shows all logs, a request passes only three programs, and nobody is on call |
| Image registry and signatures | Nothing is published before the license and the third-party terms are settled. This belongs to the [final release](roadmap.md#final-release) |
| Vault | A few generated passwords on one computer |
| Redis, Kafka, automatic scaling | The queue in PostgreSQL serves one user |

## Dates that do not wait for this plan

The Security workflow turns red when an approval ends or a new advisory appears, and every checkpoint needs it green.

| Date | What is due |
| --- | --- |
| Every Monday, next on January 4, 2027 | New low and medium advisories |
| Before January 11, 2027, 00:00 UTC | The review of `less` |
| Before January 26, 2027, 00:00 UTC | All other approvals |

## Decisions for the maintainer

| | Decision | Recommendation | Needed before |
| --- | --- | --- | --- |
| 1 | Content and order of this plan | 6A accepted. Review each later checkpoint separately | 6A |
| 2 | Remove `.env.example` | Removed after checking references and supported execution modes | 6A |
| 3 | `prometheus-client`, Prometheus and Grafana, about 396 MB in total | Approved and downloaded. [Three decisions](phase-6b-security-review.md#decisions-for-the-maintainer) are open before the two images may run | The live part of 6B |
| 4 | A folder for backups that is not synchronized | The maintainer names it | 6C |
| 5 | kind and its node image, about 400 MB, with one privileged container and unrepaired findings during the exercise | Yes to the download. The findings of the scan are a second decision | 6D |
| 6 | Terraform or OpenTofu | Terraform, because the checkpoint names it and the name is better known. It is an exception to "open source wherever possible", so only the maintainer can decide this. The files avoid everything that only one of the two understands, so a later change stays easy | 6E |

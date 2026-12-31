# Phase 6 plan: infrastructure engineering

**Status.** The maintainer approved implementation of 6A. Acceptance and the later checkpoints require separate review. The [roadmap](roadmap.md#phase-6-infrastructure-engineering) tracks progress. [Phase 5 is closed](phase-5f-review.md#phase-5-closure).

Phase 6 practises the tools that run software in real teams, on an application whose behavior is known and tested. **6A to 6C also improve TaintTrace itself. 6D and 6E are labeled exercises:** one user on one computer needs neither Kubernetes nor Terraform. 6F joins the parts and proves that they work together.

## Overview

| Checkpoint | The question it answers | Main tools | Needs first | Estimated effort |
| --- | --- | --- | --- | --- |
| [6A. Settings and logs](#6a-settings-and-structured-logs) | What can be set, and what happened when? | Python's standard library | Approval of this plan | 45 to 75 minutes |
| [6B. Dashboards](#6b-local-metrics-and-dashboards) | Is it working, is work piling up, what fails? | Prometheus, Grafana | 6A | 75 to 120 minutes |
| [6C. Deployment](#6c-deployment-rollback-backup-and-restore) | Can a version be replaced, taken back, and its data restored? | Docker Compose, `pg_dump`, GitHub Actions | 6A and a privacy check | 75 to 120 minutes |
| [6D. Kubernetes](#6d-local-kubernetes) | How does the same application run in a cluster? | kind, kubectl, Kustomize | 6A and 6C | 2 to 3 hours |
| [6E. Terraform](#6e-terraform) | Can the platform be rebuilt from files alone? | Terraform or OpenTofu | 6D | 1 to 2 hours |
| [6F. Integration](#6f-integration-and-final-verification) | Does everything work together, from an empty folder? | All of them | 6A to 6E | 60 to 90 minutes |

**Effort: about 7 to 12 hours in total.** It counts the assisted implementation with all local tests and documents. Earlier checkpoints are the measure: 5B took about 40 minutes, 5C about 60, and the two rounds of 5F about 40 and 65. 6B, 6D and 6E bring tools that this project has never used, so their estimates are less certain. The maintainer's review, the exercises, the downloads and about 10 minutes of hosted checks for each push come on top.

**A good place to stop is after 6C.** Everything with a direct benefit for TaintTrace is done by then. 6D and 6E can be shortened or left out without any loss for the product.

## Rules for every checkpoint

- **Zero personal spending.** No Azure, no paid service, no managed Kubernetes, no payment method. Everything runs on the maintainer's computer or on the free runners for public repositories.
- **Off by default.** Dashboards, the cluster and Terraform are additions. Without them, the native Windows application and the Compose demonstration start with the same containers, networks and ports as today.
- **Fixed versions.** Images are pinned by digest and programs by checksum. Each download is approved first, with its size, and is scanned before it is used. New findings need the maintainer's decision. The [Security workflow](../SECURITY.md#advisory-maintenance) keeps blocking everything that is not approved.
- **Own names.** Tests use their own Compose project and their own cluster. A cleanup removes only what carries these names. The two private databases are not opened, and no test runs next to the real model.
- **Honest results.** The first failure of a check is recorded, also when a later run passes. A check is never repeated automatically to make it pass.
- **Few documents.** The whole phase adds four: this plan, a settings page, a runbook and one review.
- Each checkpoint ends with a report, green hosted workflows and an exercise for the maintainer. The next one waits for approval. The maintainer runs all Git commands.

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

### 6A verification record

- All four hosted workflows succeeded on the accepted Phase 5 commit `54ba44a`. The local starting commit `0bf1e94` contains documentation changes since that baseline. 6A still needs its own hosted run and the maintainer exercise.
- The final full Windows suite passed 944 tests and skipped 3, with zero failures. The skips cover two symbolic-link cases and a Linux-only connection-table check. The focused 6A run passed 31 checks, including a real database outage and recovery for both API and worker, graceful worker shutdown, failed-job diagnostics, log redaction, configuration drift and the Compose log viewer. The generated OpenAPI matched the committed artifact. Ruff, mypy, `pip check`, and the rendered Compose configuration passed. The frontend's generated API check, TypeScript, ESLint, 22 unit tests and production build passed.
- The first local baseline attempt hit the Windows sandbox's temporary directory permissions. With permission to run in the isolated directory, the long-path baseline reported 911 passed, 3 skipped, 6 failed and 19 setup errors. The failed checks all involved Semgrep. Native Edge's first attempt also reached a failed Semgrep job. On a shorter path the installed scanner passed, and the Edge workflow passed its single test with the accessibility checks. A short snapshot on `D:` exposed hard links in checked-in fixture copies, and the evidence reader rejected them. For the final Python run, a short private directory on `C:` was used with copied fixtures checked for a single link.
- The initial 6A checks also caught an environment-name matcher that omitted a digit, two typing issues, and older tests still asserting the previous log text. The first full run on `C:` passed 943 tests and failed one. A reason-code test had counted log event names as browser-facing reasons. The test now distinguishes the event argument from reason-code literals, and all nine tests in that module passed after the fix. The Linux Docker engine was unavailable, which leaves live Compose log validation and the container browser unverified locally.

## 6B: local metrics and dashboards

**Purpose.** Answer four questions from numbers instead of log lines: does it work, how much does it do, how long does it take, and what fails. Today nobody can see how long a job ran, or that work is piling up.

**Skills.** Metrics, dashboards and alert rules as code, and finding a fault from its signals.

**Tools**

| Tool | Version today | License | Download |
| --- | --- | --- | --- |
| [Prometheus](https://prometheus.io/docs/introduction/release-cycle/), collects and stores the numbers | 3.13, long-term support until July 31, 2027 | Apache 2.0 | About 106 MB |
| [Grafana](https://github.com/grafana/grafana), draws the dashboard | 13.0 to 13.4, all corrected in December 2026 | AGPL 3.0, used unchanged as a separate program | 344 to 517 MB, by version |
| [`prometheus-client`](https://pypi.org/project/prometheus-client/), publishes the numbers from Python | 0.27.0 | Apache 2.0 and BSD | Small, needs no other package |

**Deliverables**

- A second Compose file adds both programs on request. It has its own closed network. Only Grafana gets a port, `127.0.0.1:3001`, through a second copy of the existing [door](../containers/door.py).
- The API and the worker offer their numbers on a separate internal port, and only while the dashboards are switched on. The API itself does not change.
- **Numbers:** requests, errors and response time by route, jobs by state and waiting reason, age of the oldest waiting job, duration and attempts by kind of job, presence of the worker and the database.
- One dashboard and about five alert rules as files in the repository. The rules have [tests of their own](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
- Grafana gets a random password as a secret file. Its usage reports, update checks and plugin downloads are switched off.

**Dependencies.** 6A. Approval of the package, both downloads and the scan results.

**Acceptance tests**

1. Without the second file, containers, networks, ports and all Compose checks are the same as before.
2. Each alert fires after a real fault and ends after the recovery: worker stopped, database stopped, job stuck, requests failing.
3. Every alert rule has a test. A deliberately wrong rule fails it.
4. No number carries the name of a project, a path, an identifier or source text. The names of all numbers and labels are compared with a fixed list.
5. Neither program can reach the internet or this computer. Port 3001 answers only on `127.0.0.1`.

**Exercise.** Let a small command stop one service without naming it. Find out from the dashboard alone which one it was, and since when.

**Risks and limits.** Neither image has been scanned yet, so the number of findings is unknown. Both also exist without a shell and package manager, and that variant is tried first. If the findings of Grafana are not acceptable, the pages built into Prometheus must do. The new package enters the lockfiles of Windows, the API and the worker. The worker opens its first port, reachable only for Prometheus. The dashboard shows the container demonstration only. Real reviews on Windows are measured through their log lines.

**Estimated effort.** 75 to 120 minutes. For the maintainer: approval of the downloads, a decision about the findings, one or two pushes and the exercise.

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
| 1 | Content and order of this plan. Approval starts 6A only | 6A implementation approved. Review each later checkpoint separately | 6A |
| 2 | Remove `.env.example` | Removed after checking references and supported execution modes | 6A |
| 3 | `prometheus-client`, Prometheus and Grafana, about 450 to 625 MB | Yes to the downloads. The findings of the scan are a second decision | 6B |
| 4 | A folder for backups that is not synchronized | The maintainer names it | 6C |
| 5 | kind and its node image, about 400 MB, with one privileged container and unrepaired findings during the exercise | Yes to the download. The findings of the scan are a second decision | 6D |
| 6 | Terraform or OpenTofu | Terraform, because the checkpoint names it and the name is better known. It is an exception to "open source wherever possible", so only the maintainer can decide this. The files avoid everything that only one of the two understands, so a later change stays easy | 6E |

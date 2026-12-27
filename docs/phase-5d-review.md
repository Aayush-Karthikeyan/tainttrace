# Checkpoint 5D review

**Status:** CI workflows are implemented. The [first hosted runs](#first-hosted-runs) passed for Frontend and Security and failed for Python and Containers. The corrections of checkpoint 5D.1 passed local checks only. **No hosted run has confirmed them yet.** Maintainer acceptance is pending. The prior published commit is `189367ed46459ca3e029bc2db9bd716f1e635f5a` on `main`. The [5C maintainer acceptance](phase-5c-review.md#maintainer-acceptance) covers the restricted local scripted demonstration.

## First hosted runs

All four workflows ran on December 27, 2026 for commit `3425a0f0e571bbef0813ac4bdfeb2bfa66446260`.

| Workflow | Result | Job time |
| --- | --- | --- |
| Frontend | Passed | 40 s |
| Security | All three jobs passed | 80 s for the longest |
| [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52072914899), Windows | Failed: 534 passed, 1 skipped, 228 setup errors. The browser step did not run | 3 min 52 s |
| Python, Linux | Failed: 655 passed, 2 skipped, 106 failed | 2 min 57 s |
| [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52072915003) | Builds and image checks passed. The Compose check and the browser test failed | 7 min 1 s |

**Where the evidence comes from.** GitHub shows job logs only to signed-in people. This work used no GitHub account. The test counts and the Python error texts come from the maintainer's reading of the logs. Step results, times and the log line number of each failure are public. Every cause below was reproduced on the development computer. The Containers logs have not been compared line by line.

### Causes and corrections

The failures have four causes. One of them is a real isolation gap on native Linux.

| Failed | Cause | Correction | Regression test |
| --- | --- | --- | --- |
| 228 Windows setup errors | `initdb` could not create its data folder below pytest's private folders | `Cluster.create` makes the empty data folder first | A real server below folders that only administrators may open |
| 106 Linux tests | The test image had no package metadata for TaintTrace | The image installs the metadata of the wheel that it builds | The installed metadata must name the version in `pyproject.toml` |
| Compose check | Containers could open connections to the Linux host | Internal networks use Docker's `isolated` mode. A small relay replaces the website on the open network | The check runs a harmless program on the Linux host and tries it from every service, on Docker Desktop too |
| Container browser test | An earlier check had already investigated the alert that the test looks for | The browser test gets a new fixture project | The order of the workflow steps is tested |

### Windows: PostgreSQL setup

Hosted Windows jobs run as an administrator. PostgreSQL's `initdb` gives up administrator rights before it works. Since Python 3.12.4, a folder made with mode `0o700` admits only the system, administrators and its owner, and a folder that an administrator makes usually belongs to the administrators group. pytest nests three such folders. `initdb` checks every parent of a missing data folder, cannot see the inner ones, tries to create one and stops:

```text
initdb: error: could not create directory ".../pytest-0": File exists
```

A normal Windows account owns pytest's folders itself, so the fault never appeared locally. It was reproduced with three nested folders that admit only the system and administrators. The data folder now exists before `initdb` starts, so no parent is checked. It inherits the three access entries of the server folder: this account, the system and administrators. No protection changed. Locale, missing libraries and the PostgreSQL files were not the cause.

The logs of the failed server were deleted with its folder. A failed setup now prints their last lines, without passwords, account name and personal folders.

### Linux: package metadata

TaintTrace stores its own version with every case and reads it from the installed package metadata. The test image mounts the source and never installed the package. Local runs passed because the mounted `src` folder also held `tainttrace.egg-info`, an ignored leftover of the local Windows installation. A clean checkout has no such folder.

The workflow's own command gave the same result on an exported copy of the commit: 655 passed, 2 skipped, 106 failed. The wrong states, the HTTP 409 answers and the timeouts were consequences: the worker could not store a case, so its job was retried or failed. With only the metadata added, all 320 tests that use the database passed, with two processors for each of nine parallel parts. The whole suite then passed with the corrected image. No state, retry or timing code changed.

**Memory rule.** The scripted fixtures bring their own memory value, and the production rule is unchanged. The worker, API, record and workflow tests also ran on Windows with the real reading fixed at 8 GB. The only failure was the test of the replaced reading function itself.

### Website and host on native Linux

On native Linux the bridges of Docker belong to the host. The host owns an address on each network, also on an internal one, and a program that listens on every address can be reached there. [Docker documents this](https://docs.docker.com/engine/network/port-publishing/). With a listener in the network of Docker Desktop's Linux machine, the API reached the host on three networks, the worker and the website on two, and the scripted service on one. Those are the eight combinations that the hosted check had to report. The assertion was right, and it stays.

- `front`, `app`, `data` and `model` now use the gateway mode `isolated`. The host has no address on them. This needs Docker 28, and the launcher checks it.
- A published port needs an address of the host. The website therefore left that network. The new service `door` passes bytes between the published port and the website. [Its program](../containers/door.py) has one fixed destination. The container has no password, source code or connection to the API and database.
- **What remains:** on native Linux, `door` can reach the host at the address of the network `edge`. Docker offers no setting against this, only a firewall rule on the host. The check states this result openly and allows nothing else. Docker Desktop on Windows is the supported way, and there `door` reaches no Windows program.

### Container browser test

The step before it investigates the same fixture alerts. The button "Start investigation" was gone, and the test waited until its time limit of 200 seconds. The same order reproduced it. The workflow now deletes the fixture project and starts a new one first. Missing buttons are reported after 30 seconds.

### Precaution

The native browser test on Windows has never run on GitHub. Its website build and start took 54 of the allowed 60 seconds on the busy development computer. The start may now take 240 seconds. No assertion changed.

### Local results for the corrections

| Check | Result on December 27, 2026 |
| --- | --- |
| Python on Windows | 779 passed, 2 skipped (781 tests, 18 new) |
| Python in the Linux test image, from a clean copy | 778 passed, 3 skipped |
| Compose check, all parts | 0 problems |
| Compose check without the `isolated` mode, in a copy | 9 problems, as intended |
| Container browser test on a new project, native browser test | Both passed in Edge |
| Ruff, `pip check`, TypeScript, ESLint for the changed files, workflow syntax | No problem found |

### Still uncertain

- Docker 28.0.4 and Compose 2.38.2 on Ubuntu run the new networks for the first time on GitHub. The mode `isolated` was confirmed in the source code of that Docker version.
- The Windows cause was reproduced with the same access rights, not as an administrator. If the setup still fails, the log now says why.
- The native browser test on the Windows runner is new territory.

## CI and delivery

- **Continuous integration (CI)** runs the same checks for changes so defects can surface before merging.
- **Continuous delivery (CD)** keeps a tested, buildable version ready for a separate release decision.
- **GitHub Actions** runs repository automation. A **workflow** is one YAML file. Its **triggers** say when it runs.
- A **job** is a sequence of **steps** on a **runner**, the machine that executes each command. Jobs can run independently.
- A **matrix** repeats a job across combinations such as operating systems and runtime versions. The Python checks cover a Windows and Linux matrix with separate job definitions because installation and test tooling differ.
- A **quality gate** is a check with a failing status when a required condition is unmet. A security gate can fail even if the build and tests pass.
- A **cache** reuses downloaded inputs. An **artifact** is a saved output, such as a screenshot. Jobs reuse only their own runner-local build or download state. Dependency inputs come from the relevant lockfile and Linux wheels are hash-verified. Screenshots and scanner scratch files live on temporary runners. Persistent caches and artifact uploads are disabled to avoid storage charges.
- **Workflow permissions** limit what the job token can do. **Supply-chain security** checks the actions, tools, packages and base images that the build brings in.
- **Automated vulnerability scanning** looks up known advisories for exact dependencies and reports them. An unavailable service or incomplete scan fails the gate.

```mermaid
flowchart LR
    Change["Push to main, pull request, or manual dispatch"] --> Python["Python / Windows and Ubuntu"]
    Change --> Frontend["Frontend / Ubuntu"]
    Change --> Containers["Containers and Chromium / Ubuntu"]
    Change --> Security["Security / Ubuntu"]
    Weekly["Weekly schedule"] --> Security
    Python --> Checks["GitHub Actions results"]
    Frontend --> Checks
    Containers --> Checks
    Security --> Checks
    Checks --> Review["Maintainer reviews the commit"]
```

| Workflow | Standard runner | Checks |
| --- | --- | --- |
| `python.yml` | `windows-2025` | CPython 3.13.7, Windows pins, Ruff lint and format, `pip check`, full pytest including Windows-only and PostgreSQL tests, Python OpenAPI contract, and native Playwright with Edge |
| `python.yml` | `ubuntu-24.04` | Pinned `Dockerfile` test target with CPython 3.13.18, Linux wheel hashes, `pip check`, full pytest including Linux-only and PostgreSQL tests, and Python OpenAPI contract |
| `frontend.yml` | `ubuntu-24.04` | Node 24.24.0, `npm ci`, OpenAPI generated types, TypeScript, ESLint, Vitest and Next.js production build |
| `containers.yml` | `ubuntu-24.04` | Build contexts, all three application images, pinned bases and Linux hashes, image privileges and package separation, Compose controls, native Linux networking, recovery, persistence, graceful shutdown, and container Playwright with Chromium |
| `security.yml` | `ubuntu-24.04` | PyPI lockfile hashes, Python and npm advisories, runtime security releases, Gitleaks and four pinned-image scans |

Both Playwright suites use fixtures and scripted answers. They exercise sign-in, project selection, scanner results, evidence and citations, human decisions, persistence, accessibility and responsive layout. Windows gets field-tested PostgreSQL 17.12 from the checksum-pinned EDB archive on each runner. Linux gets the same PostgreSQL version from the digest-pinned test image. Tests create temporary clusters. Compose uses only `tainttrace-check` and its fixture volume, removed by a cleanup step after a run.

Docker Desktop bridges live inside a VM. Native Linux bridges belong to the runner itself. The check starts a temporary program in the network of the Linux host. It listens on every address and never answers. The host must have no address on an internal network, and no service may connect to the program. Only `door` reaches it, at the published network, which also shows that the program can be reached. The other checks verify service reachability, unpublished ports and blocked internet connections.

## Actions and spending

All jobs use `contents: read` and checkout does not retain token credentials. Pull requests use `pull_request`. No job receives repository secrets, publishes images, or deploys. Runs for the same event and ref cancel older runs. Jobs have 10–40 minute timeouts. The schedule runs Mondays at 08:37 UTC on the default branch. GitHub can delay scheduled runs or disable them for an inactive public repository. [Scheduled event documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

| Action | Upstream release | Full commit |
| --- | --- | --- |
| `actions/checkout` | [v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1) | `3d3c42e5aac5ba805825da76410c181273ba90b1` |
| `actions/setup-python` | [v7.1.0](https://github.com/actions/setup-python/releases/tag/v7.1.0) | `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` |
| `actions/setup-node` | [v7.2.0](https://github.com/actions/setup-node/releases/tag/v7.2.0) | `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` |

The [repository](https://github.com/Aayush-Karthikeyan/tainttrace) was verified public. Standard GitHub-hosted runner minutes for public repositories are free. Estimated compute is 30–70 total runner minutes for a push or pull request, and 8–25 for a weekly security run. Those are estimates, and parallel jobs reduce elapsed time. Docker layers and one temporary scanner archive may consume a few GB per Ubuntu image job. Gitleaks downloads about 8 MB and OSV-Scanner about 63 MB on hosted runners. The workflows request zero persistent cache or artifact storage. **Estimated additional spend: CAD $0.** [GitHub billing rules](https://docs.github.com/en/billing/concepts/product-billing/github-actions), [OSV-Scanner release](https://github.com/google/osv-scanner/releases/tag/v2.8.1), [Gitleaks release](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1)

## Advisory exceptions

The gate queries OSV for exact Python pins. Every Linux pin is checked against the Windows lockfile and PyPI wheel metadata before installation is exercised in the Linux build. The Windows lock preserves exact versions and has no hashes. The frontend uses the existing lockfile and audits all npm severities. Gitleaks scans the committed tree with redacted output. Full history scanning is outside this checkpoint. Runtime checks report releases beyond the reviewed CPython 3.13.18, PostgreSQL 17.12 and Node 24.24.0 security baselines. The Windows historical fixture runtime retains the known CPython 3.13.7 risks recorded in 5A, including CVE-2026-4224, CVE-2026-2297, CVE-2026-15806 and CVE-2026-114583. Windows testing uses trusted fixtures on a disposable runner. [5A risk register](phase-5a-review.md#accepted-risks), [CPython release index](https://www.python.org/ftp/python/), [PostgreSQL release feed](https://www.postgresql.org/versions.json), [Node release feed](https://nodejs.org/dist/index.json)

The [exception manifest](../.github/advisory-exceptions.json) identifies each accepted advisory by package version, and each image finding by image, pinned base and versioned package URL. The gate prints every match as open and reviewed. A new advisory, package version or base digest requires review even at low severity. Recheck by **January 26, 2027**, or sooner when a fix is available, Semgrep relaxes its pins, the image or isolation changes, exposure changes, or before any work on 5E. The gate treats expired entries as unapproved. The reasons below apply to the exact rows they describe.

| Findings | Reason and mitigation | Scope |
| --- | --- | --- |
| Debian entries for `api`, `worker`, `web` and `postgres` | The 5B/5C register records fixes, reachability and uncertainty. Use the locked Debian 13 builds with the restricted service network, least privilege, read-only roots and trusted fixtures. | The four listed image scopes for the 5C local scripted demonstration |
| Go findings in `postgres` | The pinned `gosu` binary contains affected libraries. The database starts as its own user, so `gosu` is unused in the demonstration. | The listed PostgreSQL image and package identities |
| `mcp==1.29.0` and `wcmatch==8.5.2` | The current Semgrep pins constrain the upgrades. TaintTrace starts no MCP client or server, and scanner work uses authorized fixture files and deadlines. | Historical native fixture checks and the listed worker image, as covered by 5A/5C |

There are 222 API, 229 worker, 217 web and 494 PostgreSQL advisory/package pairs from the 5C reports. Multiple binaries can share one source advisory, so pair counts differ from the 5C severity table. None of these exceptions authorizes hosting the application publicly. [5B findings](phase-5b-review.md#critical-and-high-findings), [5C risk register](phase-5c-review.md#risk-register)

## Local verification before the first hosted runs

On December 27, 2026, 111 focused Python tests and 17 frontend unit tests passed. Ruff lint and formatting, Windows pip consistency, the frontend generated OpenAPI check, TypeScript without emission and ESLint for the changed Playwright files passed. The four workflow files parsed, including 21 Bash and five PowerShell command blocks. The reviewed exception pairs matched the four 5C scanner reports, and all four Linux lockfiles passed the offline consistency check. Isolated failing assertions returned exit code 1 in pytest and Vitest. Fixtures also exercised the missing PostgreSQL tag, missing digest, wrong image and advisory-service and scanner failures.

The PostgreSQL preflight remains read-only. If Docker resolves the combined Compose reference by digest and returns the exact pinned image, a separate tag is optional on that engine. If the engine needs the tag, the setup guide shows the manual repair. [Docker 28 image reference handling](https://github.com/moby/moby/blob/v28.0.4/reference/store.go), [Setup commands](setup.md#container-demonstration)

The heavy Windows and Linux suites, browsers, image builds and live security checks are scheduled for hosted runners. No local Docker download or build was needed for these checks.

## Look up the first hosted runs

After committing locally and running `git push origin main`, open the repository's **Actions** tab. Pick **Python**, **Frontend**, **Containers**, or **Security** and open the run for that commit. Select a job and expand the step with the failing or skipped status to read its log. On a pull request, the **Checks** tab links to the same results. The README badge reports the latest result of the linked `main` workflow.

The first review must confirm the live dependency feeds, Windows provisioning, the two full Python suites and expected skips, the frontend build, both browsers, all image and Compose checks, and in particular reachability from native Linux containers to their host. Record actual runner times and the commit SHA. Validate failed-check reporting with controlled fixture inputs or a separately approved temporary branch. Resolve unexpected results and have the maintainer review all four workflows on one commit before accepting 5D or considering 5E.

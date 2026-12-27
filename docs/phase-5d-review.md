# Checkpoint 5D review

**Status:** CI workflows are implemented. Maintainer acceptance is pending the actual GitHub-hosted runs. The prior published commit is `189367ed46459ca3e029bc2db9bd716f1e635f5a` on `main`. The [5C maintainer acceptance](phase-5c-review.md#maintainer-acceptance) covers the restricted local scripted demonstration.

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

Docker Desktop bridges live inside a VM. Native Linux bridges can expose an address on the runner itself. The new test puts a temporary TCP listener on each fixture bridge gateway, checks from the host that it is listening, and requires service containers to be unable to connect. The existing checks still verify service reachability, unpublished ports and blocked internet connections. Docker documents that a bridge address can permit connections to host services. A failure in the hosted test needs investigation before 5D acceptance. [Docker network documentation](https://docs.docker.com/engine/network/port-publishing/)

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

## Local verification

On December 27, 2026, 111 focused Python tests and 17 frontend unit tests passed. Ruff lint and formatting, Windows pip consistency, the frontend generated OpenAPI check, TypeScript without emission and ESLint for the changed Playwright files passed. The four workflow files parsed, including 21 Bash and five PowerShell command blocks. The reviewed exception pairs matched the four 5C scanner reports, and all four Linux lockfiles passed the offline consistency check. Isolated failing assertions returned exit code 1 in pytest and Vitest. Fixtures also exercised the missing PostgreSQL tag, missing digest, wrong image and advisory-service and scanner failures.

The PostgreSQL preflight remains read-only. If Docker resolves the combined Compose reference by digest and returns the exact pinned image, a separate tag is optional on that engine. If the engine needs the tag, the setup guide shows the manual repair. [Docker 28 image reference handling](https://github.com/moby/moby/blob/v28.0.4/reference/store.go), [Setup commands](setup.md#container-demonstration)

The heavy Windows and Linux suites, browsers, image builds and live security checks are scheduled for hosted runners. No local Docker download or build was needed for these checks.

## Look up the first hosted runs

After committing locally and running `git push origin main`, open the repository's **Actions** tab. Pick **Python**, **Frontend**, **Containers**, or **Security** and open the run for that commit. Select a job and expand the step with the failing or skipped status to read its log. On a pull request, the **Checks** tab links to the same results. The README badge reports the latest result of the linked `main` workflow.

The first review must confirm the live dependency feeds, Windows provisioning, the two full Python suites and expected skips, the frontend build, both browsers, all image and Compose checks, and in particular reachability from native Linux containers to their host. Record actual runner times and the commit SHA. Validate failed-check reporting with controlled fixture inputs or a separately approved temporary branch. Resolve unexpected results and have the maintainer review all four workflows on one commit before accepting 5D or considering 5E.

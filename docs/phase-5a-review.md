# Checkpoint 5A: dependency and platform security review

**Status: review complete. No package, runtime or lockfile was changed. Each upgrade below waits for the maintainer's
approval.** Advisory data was read on December 26, 2026.

## In simple English

A *security advisory* says "this version has this hole". It does not say that TaintTrace can be attacked through it. For
each one, this review asks two questions. Can an attacker reach the affected code in TaintTrace? Is there a fixed version
that fits?

- **PostgreSQL 17.9 is the most important update.** It is three security releases behind.
- **Node.js 24.13.1 is also behind.** The 4E review checked the npm packages and did not check Node.js itself.
- **CPython 3.13.7 is behind** too. The affected parts matter little here.
- **pip 25.2** is easy to fix. It is used only to install packages.
- **Semgrep's two flagged packages cannot be fixed yet.** A normal scan does not use the affected parts.
- **npm packages, Docker Desktop, WSL and Ollama need no update** today.

## Method

- The 113 Python pins and 386 npm packages were checked with the [OSV API](https://google.github.io/osv.dev/api/). The npm
  packages were also checked with the npm registry. Only public package names and versions were sent.
- PostgreSQL, Node.js, CPython and Docker were checked against their own security pages and release notes.
- The installed Python environment equals `requirements-win.lock`.
- One real scan of the Java fixtures was measured to see which flagged code runs.

## Summary

"Risk here" is this review's judgement for one trusted user on one computer. It is not the published severity.

| ID | Component | Installed | Fixed version | Published severity | Risk here | Proposal |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | PostgreSQL | 17.9 | 17.12 | 82 CVEs, 56 of them 7.0 or higher | Medium | Upgrade, beside the personal installation |
| S2 | Node.js | 24.13.1 | 24.24.0 | About 70 CVEs, several High | Medium | Upgrade |
| S3 | CPython | 3.13.7 | 3.13.17 for Windows, 3.13.18 as source | Several CVEs | Low | Upgrade after S1 and S2 |
| S4 | pip | 25.2 | 26.3.1 | 5 Moderate, 1 Low | Low | Upgrade and change one lockfile entry |
| S5 | mcp, through Semgrep | 1.29.0 | 1.30.0, which Semgrep does not accept | 1 High, 4 Moderate | Low, not used | Accept and watch |
| S6 | wcmatch, through Semgrep | 8.5.2 | 13.0.0, which Semgrep does not accept | 2 Moderate | Low, not used | Accept and watch |

S5 and S6, with the six pip advisories, are the 13 advisories that 4E reported.

## Findings

### S1. PostgreSQL 17.9

- **Advisories.** The [PostgreSQL 17 security page](https://www.postgresql.org/support/security/17/) lists 82 CVEs fixed
  after 17.9: 10 in 17.10, 25 in 17.11 and 47 in 17.12. They cover the server (63), client programs (11) and optional
  modules (8).
- **What an attacker needs.** Most need a database login that can run its own SQL. CVE-2026-6479 (7.5) needs no login: a
  client that can reach the port can crash its own connection process with endless startup requests.
- **Does TaintTrace use it?** Partly. The server listens on `127.0.0.1` only and uses SCRAM passwords. The application
  sends fixed SQL through a restricted role and installs no optional module. It does use the affected core server.
- **Correction.** Use 17.12 programs from a separate folder. TaintTrace already accepts one through `TAINTTRACE_PG_BIN`, so
  the personal installation in `C:\Program Files` and its data stay unchanged.
- **Steps.** Finish active jobs, stop TaintTrace, copy the stopped private cluster, start it with the new programs, and
  check it. The [release notes](https://www.postgresql.org/docs/release/17.12/) say that no dump and restore is needed
  within version 17. They describe index faults that can call for `REINDEX`. The special index types they name are not
  used here. Rebuilding the private indexes once is a cheap precaution and changes no stored row.
- **Tests.** The complete database, queue, worker, recovery and API suites on 17.12. `db verify`, row counts and the saved
  live case with its decision, before and after. The browser test. The personal installation's file fingerprint.
- **Download.** The [EDB archive](https://www.enterprisedb.com/download-postgresql-binaries) is 386 MB. Allow about 1 GB on
  `D:` once unpacked. The backup needs less than 0.1 GB.
- **Remaining risk.** The personal installation stays at 17.9. Its service is stopped. Any program that runs under the
  same Windows account can still read the private password files.

### S2. Node.js 24.13.1

- **Advisories.** Security releases [24.14.1, 24.17.0, 24.18.1, 24.22.1](https://github.com/nodejs/security-wg/tree/main/vuln/core),
  [24.22.3](https://nodejs.org/en/blog/release/v24.22.3) and [24.24.0](https://nodejs.org/en/blog/release/v24.24.0) came
  later. Together they fix about 70 CVEs.
- **What an attacker needs.** Most need HTTP/2, TLS, the permission model or a hostile server. A few concern plain HTTP
  input. In CVE-2026-21710 (High), a request header named `__proto__` can stop a server that reads
  `headersDistinct`. Next.js contains code that names this property. It was not tested whether a request reaches it.
- **Does TaintTrace use it?** The frontend serves plain HTTP/1.1 on `127.0.0.1` and calls one fixed local address. The
  HTTP/2, TLS and permission faults do not apply. The plain HTTP faults may apply to a local program.
- **Correction.** Install 24.24.0. It is inside the supported range `>=24.13.1 <25`. Then raise the minimum in
  `package.json`, the launcher and the setup guide.
- **Tests.** TypeScript, ESLint, Vitest, OpenAPI check, production build, browser test, `npm ci` from the unchanged lock.
- **Download.** 33 MB. The new version replaces the old one.
- **Remaining risk.** Node.js 24 gets frequent security releases. Check again before each release of TaintTrace.

### S3. CPython 3.13.7

- **Advisories.** The [3.13 changelog](https://docs.python.org/3.13/whatsnew/changelog.html) lists security fixes up to
  3.13.18, for example CVE-2026-4224, CVE-2026-2297, CVE-2026-15806 and CVE-2026-114583. They concern XML, `tarfile`,
  `zipfile`, cookies, compression, TLS and the HTTP client.
- **What an attacker needs.** Mostly a crafted archive, XML document or hostile web server.
- **Does TaintTrace use it?** It reads no archives or XML. It uses the HTTP client only for Ollama on this computer.
- **Correction.** 3.13.17 is the last version with a Windows installer. 3.13 now gets source-only security releases, so
  Windows cannot simply follow 3.13.18. The Linux container image already has 3.13.18.
- **Tests.** The full Python suite, one real scan compared with the saved fixture result, and `pip check`.
- **Download.** 30 MB. It updates the Python 3.13 that other projects on this computer may share.
- **Remaining risk.** Windows will fall behind again. A later move to a newer Python needs its own compatibility review.
  The Phase 3 results were made with 3.13.7, and the documents keep saying so.

### S4. pip 25.2

| Advisory | CVE | Severity | Fixed in | Needs |
| --- | --- | --- | --- | --- |
| [GHSA-4xh5-x5gv-qwph](https://github.com/advisories/GHSA-4xh5-x5gv-qwph) | CVE-2025-8869 | Moderate | 25.3 | A crafted source package, and a Python without safe archive extraction. Python 3.13.7 has it |
| [GHSA-6vgw-5pg2-w6jp](https://github.com/advisories/GHSA-6vgw-5pg2-w6jp) | CVE-2026-1703 | Low | 26.0 | A crafted wheel |
| [GHSA-58qw-9mgm-455v](https://github.com/advisories/GHSA-58qw-9mgm-455v) | CVE-2026-3219 | Moderate | 26.1 | A crafted archive that is both tar and ZIP |
| [GHSA-jp4c-xjxw-mgf9](https://github.com/advisories/GHSA-jp4c-xjxw-mgf9) | CVE-2026-6357 | Moderate | 26.1 | A malicious wheel that is being installed |
| [GHSA-wf93-45jw-7689](https://github.com/advisories/GHSA-wf93-45jw-7689) | CVE-2026-8643 | Moderate | 26.1.2 | A crafted package entry point |
| [GHSA-qwm4-qh6w-59xr](https://github.com/advisories/GHSA-qwm4-qh6w-59xr) | CVE-2026-13346 | Moderate | 26.2.0 | A malicious package index |

- **Does TaintTrace use it?** Only during installation. The running application never calls pip. Hashes in the lockfile
  and `--only-binary` reduce the risk.
- **Correction.** pip 26.3.1. OSV lists no advisory for it. `requirements-win.lock` pins pip 25.2, so every new setup
  installs the old version again until that one entry changes.
- **Tests.** `pip check`, a dry-run install of the lock with hashes, and a comparison that shows pip as the only change.
- **Download.** 2 MB. **Remaining risk.** Installing any package still means trusting its publisher.

### S5. mcp 1.29.0, required by Semgrep

| Advisory | CVE | Severity | Needs |
| --- | --- | --- | --- |
| [GHSA-qx49-fqc8-xw99](https://github.com/advisories/GHSA-qx49-fqc8-xw99) | CVE-2026-115563 | High | An OAuth client connected to a hostile MCP server |
| [GHSA-5h93-6whr-6q8j](https://github.com/advisories/GHSA-5h93-6whr-6q8j) | CVE-2026-116685 | Moderate | An HTTP client connected to a hostile endpoint |
| [GHSA-rwrf-2pqf-9j8j](https://github.com/advisories/GHSA-rwrf-2pqf-9j8j) | CVE-2026-116686 | Moderate | A client connected to a hostile MCP server |
| [GHSA-84m7-p3x7-pcfv](https://github.com/advisories/GHSA-84m7-p3x7-pcfv) | CVE-2026-59951 | Moderate | A running MCP server that others can reach |
| [GHSA-w4fh-qvv9-3v23](https://github.com/advisories/GHSA-w4fh-qvv9-3v23) | CVE-2026-116684 | Moderate | A running MCP server with bearer tokens |

- **Does TaintTrace use it?** No. The `semgrep scan` command loads the package's code each time. In the measured scan it
  created no MCP client or server, and Semgrep's Python code opened no network connection.
- **Compatible fix.** None. Semgrep 1.190.0 is the newest release, and it requires exactly `mcp==1.29.0`. Its
  [development branch](https://github.com/semgrep/semgrep/blob/develop/cli/setup.py) still has that pin. Forcing 1.30.0
  would break the declared requirement, and removing the package would break the scan.
- **Mitigation.** Never run `semgrep mcp`. Keep Semgrep out of the API container. Check each Semgrep release.
- **Tests, when a fix exists.** The scanner tests, and equal results on the fixtures.
- **Download.** None. **Remaining risk.** The affected code stays installed.

### S6. wcmatch 8.5.2, required by Semgrep

- **Advisories.** [GHSA-53pm-wgxf-c6qf](https://github.com/advisories/GHSA-53pm-wgxf-c6qf) (CVE-2026-132276, fixed in 11.2)
  and [GHSA-5fhc-4v76-7q52](https://github.com/advisories/GHSA-5fhc-4v76-7q52) (CVE-2026-141598, fixed in 13.0.0). Both
  are Moderate.
- **What an attacker needs.** A crafted file name, checked against a pattern with several wildcards. It wastes time and
  reveals nothing.
- **Does TaintTrace use it?** No. Semgrep's Python code calls the matcher for rules that have a `paths` filter. The bundled
  rule has none. In the measured scan the matcher ran zero times.
- **Compatible fix.** None. Semgrep requires `wcmatch~=8.3`.
- **Mitigation.** Already present: one bundled rule, a 60-second limit for each scan, and authorized folders only. A rule
  with a `paths` filter needs this check again.
- **Tests, download and remaining risk.** As for S5.

## Checked, with no update needed

| Component | Installed | Result |
| --- | --- | --- |
| npm packages | 386 locked | No advisory in OSV or the npm registry |
| Other Python packages | 110 pins | No advisory. The bundled database client library is 18.4, which has the fix for CVE-2026-6477 |
| Docker Desktop | 4.103.0 with Engine 29.10.2 | The newest release in the [release notes](https://docs.docker.com/desktop/release-notes/). It includes the BuildKit fixes of December 2026 |
| WSL | 3.0.5 | The newest stable release |
| Ollama | 0.40.26 | The newest release. OSV lists nine older records without a fixed version. One is [missing authentication](https://osv.dev/vulnerability/GO-2025-4251), so Ollama must stay on loopback |

Two Docker facts shape Phase 5. A published port opens on every network interface unless the address `127.0.0.1` is
written, and access to the Docker engine is equal to full control of its virtual machine.

## Separate the evaluation from the application

`requirements-win.lock` describes the environment that produced the Phase 3 results. The proposal is to stop using one
file for everything.

| Environment | File | Content |
| --- | --- | --- |
| Evaluation and native Windows | `requirements-win.lock` | Unchanged, except pip if S4 is approved |
| API container | New Linux lock | 54 packages, 22 MB of wheels. No Semgrep, mcp or wcmatch |
| Worker container | New Linux lock | 102 packages, 107 MB of wheels. Adds Semgrep 1.190.0 |

Every pinned package has a Linux wheel for Python 3.13, except `pywin32`, which only Windows needs. A newer Semgrep can later
go into the worker alone, after its fixture results are compared.

pip, Node.js, PostgreSQL and CPython do not decide verdicts. Semgrep, tree-sitter, LangGraph, the model and its settings
stay as evaluated.

## Approval requests

| Request | Exact version | Download | SHA-256 or source |
| --- | --- | --- | --- |
| A1. pip, and its entry in `requirements-win.lock` | 26.3.1 | 2 MB | `5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb` |
| A2. Node.js for Windows x64 | 24.24.0 | 33 MB | `50f26ad6f4edf20c2e85800d344addc9c8173b174c2920cb926d4514282622c6` |
| A3. PostgreSQL programs in a separate folder on `D:` | 17.12-1 | 386 MB | EDB archive. Record its hash on download |
| A4. CPython for Windows x64, optional | 3.13.17 | 30 MB | python.org installer. Check its signature |
| A5. Accept S5 and S6 until Semgrep changes | None | None | Review at each Semgrep release |

Recommended order: A1, A3, A2, then A4. Each one is a separate step with its own tests, so a problem has one cause. All of
it is free.

## Verification of this review

| Check | Result |
| --- | --- |
| Citation, scanner, evidence and API contract tests, run one at a time | 215 passed, 1 skipped (Windows symlink permission) |
| Ruff, formatting, `pip check`, both OpenAPI consistency checks | Passed |
| Official Phase 3.2 result hashes | Unchanged |
| Full suite, browser test, live model | Not run. No code or dependency changed |

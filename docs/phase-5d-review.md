# Checkpoint 5D review

**Status: accepted by the maintainer on December 28, 2026, for restricted local scripted use and CI only.** One acceptance criterion was not fully met and is [waived](#waived-criterion). The acceptance covers no public and no cloud deployment.

## Acceptance record

The maintainer checked the hosted results on GitHub and accepted Checkpoint 5D on December 28, 2026. The accepted commit is [`01019ff1810a213452065c62e9591c192ed60cc0`](https://github.com/Aayush-Karthikeyan/tainttrace/commit/01019ff1810a213452065c62e9591c192ed60cc0). Its runs are from the same day, in UTC. Later commits have their own runs.

| Workflow | Hosted result |
| --- | --- |
| [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52218111928), Windows | Passed. 824 passed, 2 skipped. The native Edge step with its axe accessibility checks passed |
| [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52218111928), Ubuntu | Passed. 822 passed, 5 skipped |
| [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52218111880) | Passed: types, lint, unit tests and production build. The frontend is unchanged since the fifth runs, which counted 20 unit tests |
| [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52218111923) | Passed: image checks, Compose checks, the Chromium test and the fixture cleanup |
| [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52218111972) | Passed: dependencies, runtimes, secrets and all four images |

The pytest counts are public notices on the run page. The other logs were not read, because GitHub shows them only after a sign-in. Their step results are public. Shortly after the run, OSV still returned `DEBIAN-CVE-2026-158802` with the reviewed modification time. The Security job can therefore only have passed because the [not-affected review](#checkpoint-5d4b) applied.

| Acceptance criterion of the [plan](phase-5-plan.md#5d-github-actions) | State |
| --- | --- |
| All workflows pass on one commit | Met |
| A deliberate failure in each group is reported | **Not fully met.** The failures reported in Python, Containers and Security were real, not deliberate. Frontend has never failed on GitHub. [Waived](#waived-criterion) for Frontend |
| Skipped tests are listed | Met. Each job prints its reasons. Windows skips tests for Linux or for links, and Linux skips tests for Windows |
| No job contacts Ollama or downloads a model | Met. The answers are scripted |
| An advisory without a fix has a written exception with a review date | Met |

### Waived criterion

The maintainer waived the deliberate failure of the hosted Frontend workflow. No one has seen this workflow report a failure on GitHub: all seven runs up to the accepted commit passed.

What supports the waiver is local evidence. On December 27, 2026, an isolated failing assertion made Vitest [return exit code 1](#local-verification-before-the-first-hosted-runs). The [workflow](../.github/workflows/frontend.yml) runs Vitest in a Bash step that stops at the first failing command, and no step is allowed to fail. Deliberate failures of the OpenAPI, TypeScript, ESLint and build commands are not recorded for this checkpoint.

### Remaining risks

- The accepted Debian, Go, `mcp` and `wcmatch` findings stay open, for restricted local use only. They must be reviewed by January 26, 2027.
- The review of `less` ends on January 11, 2027, or when OSV changes its record. The Security workflow then fails until someone looks again.
- Debian has not confirmed that `less 668-1` is not affected. A report is drafted and not sent.
- The deferred Windows Python 3.13.7 keeps its [known risks](phase-5a-review.md#accepted-risks).
- On Windows, the port check does not notice a program that listens on all addresses.
- None of this approves a public or cloud deployment.

## Checkpoint 5D.4B

**Decision.** On December 27, 2026 the maintainer conditionally approved a not-affected review of `DEBIAN-CVE-2026-158802` for one exact artifact, provided that the evidence held. It was checked again from the original sources and it held. The approval ends on **January 11, 2027 at 00:00 UTC**. It covers the restricted local demonstration and its CI checks. It does not cover a public or cloud deployment.

**Not affected is not the same as accepted.** An accepted finding is a vulnerability that is present, with a reason to live with it. Here the vulnerable code is missing from the reviewed program. The gate keeps the two apart: the advisory has its own section in the [exception manifest](../.github/advisory-exceptions.json) and its own label in the report, and it is never counted as accepted.

### Evidence

The CVE describes "less 669 before 715". Debian 13 ships less 668.

| Checked again on December 28, 2026 UTC | Result |
| --- | --- |
| Image index, its Linux amd64 manifest and that manifest's configuration | Each content matches its digest. The scanned image has this configuration |
| `/usr/bin/less` in the image | SHA-256 `27dccb9e…d82d7f7`, the program of the official Debian package `less 668-1 amd64` |
| Debian package and source archives | They match the reviewed checksums. The source archives also match Debian's source descriptor |
| Debian's changes to less | One patch. It touches `main.c` and `opttbl.c` only |
| `line.c` | Identical in Debian's source and in upstream v668 |

The flaw is an overflow while less reads the type number of an OSC terminal sequence. A wrapped number then passes a list of allowed types. The [fix in v715](https://github.com/gwsw/less/commit/84ffeea7805a6f9babeef2dc1cbe93d094adbef4) changes `ansi_step2()`. In [v668](https://github.com/gwsw/less/blob/v668/line.c) this function, the number and the list do not exist. It compares the input with the fixed text `]8;` and rejects everything else. [v669](https://github.com/gwsw/less/blob/v669/line.c) added all three. Version 668 uses checked arithmetic in other files, which this advisory does not concern.

[Debian](https://security-tracker.debian.org/tracker/CVE-2026-158802) still lists Trixie as vulnerable, with the note "might be not-affected and only introduced in 669". OSV copies Debian. No upstream decision exists yet. A report to Debian is drafted and not sent.

### What the gate checks

The review applies only when all of these are true. Otherwise the finding blocks, and the log gives the reason.

- OSV reports the advisory exactly once, for this package, version, architecture and ecosystem, in a complete scan.
- The OSV record has the reviewed modification time. **Any** change of the record ends the review.
- The operating system, the image index and the Linux amd64 manifest are the reviewed ones. The registry content must match both digests.
- The scanned archive has the configuration named by that manifest, every layer matches that configuration, and `/usr/bin/less` has the reviewed checksum.
- The approval has not expired, and the finding is not also listed as accepted.

Every other finding follows the old rules. There are 32 new tests: wrong and missing identities, expiry at the exact time, unrelated findings next to a valid review, a changed or damaged image, and a registry that is offline or returns something else. Removing any single check in a copy makes a test fail.

| Local check | Result |
| --- | --- |
| Complete Windows suite with the runner's PostgreSQL variables | 822 passed, 3 skipped. One test was added afterwards and passed |
| Image gate with OSV-Scanner 2.8.1 | API 222, worker 229, web 217 and PostgreSQL 494 open findings, all reviewed. One PostgreSQL finding reviewed as not affected |

### Limits

- The Security workflow fails again on January 11, 2027, or earlier if OSV edits the record. This is intended. Someone must then look again.
- The gate now asks Docker Hub for the index and the manifest. If Docker Hub does not answer, the finding blocks.
- Interactive `psql` in the database container can still start `less`. The image and its 494 other findings are unchanged.
- The gate reads the scanner report as UTF-8, the default on Linux. On Windows, set `PYTHONUTF8=1` to run it by hand.

**Test counts in public.** GitHub shows complete logs only to signed-in people. Pytest now also writes its counts as a notice on the public run page.

### Renewal on December 30, 2026

OSV changed the record on December 29, 2026 at 10:00:31 UTC, so the review ended as designed. The maintainer approved preparing a renewal. What the review depends on was checked again:

| Check | Result |
| --- | --- |
| What changed | The official CVE record has one public [change](https://github.com/CVEProject/cvelistV5/commits/main/cves/2026/158xxx/CVE-2026-158802.json) since it was created. On December 28 CISA added its assessment: no known exploitation, not automatable, partial impact. Versions, description and score are the same. OSV publishes no history, so this is the likely reason for its new date, not a proven one |
| Affected versions | Still 669 up to, but not including, 715 |
| Source code | The [fix](https://github.com/gwsw/less/commit/84ffeea7805a6f9babeef2dc1cbe93d094adbef4) repairs the code that reads the OSC type number. That code does not appear in `line.c` of v668, and it does in v669 |
| Pinned artifact | The gate compared the image index, the manifest, the configuration, every layer and `/usr/bin/less` with the reviewed values. All match |
| Debian | Still lists 668-1 as vulnerable, with the same note that this may be wrong |

Only `advisory_modified` changed in the policy. The end stays **January 11, 2027 at 00:00 UTC**, and the approval still covers only local use and CI.

## Fifth hosted runs for 5D.4A

These results are from GitHub Actions for [commit b2522dc](https://github.com/Aayush-Karthikeyan/tainttrace/commit/b2522dc73d86fa82f578415879482a06851478f0) on December 28, 2026 UTC. The local regression results are recorded separately in [Checkpoint 5D.4A](#checkpoint-5d4a).

| Workflow or job | Hosted result |
| --- | --- |
| [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52208698623) | Passed. All 20 Vitest tests and the production build passed. |
| [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52208698570) | Passed. Compose reported zero problems, the Chromium test passed, and fixture cleanup succeeded. |
| [Python, Ubuntu](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52208698758/job/161447186540) | 790 passed, 5 skipped. |
| [Python, Windows](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52208698758/job/161447186928) | 792 passed, 2 skipped. The separate native Edge step ran Playwright and passed one test. Its axe accessibility assertions ran as part of that test. |
| [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52208698513) | Failed on the PostgreSQL image finding `DEBIAN-CVE-2026-158802` for Debian 13 `less 668-1 amd64`. The dependency, runtime and redacted secret checks passed. |

The Windows skips were the platform-specific folder-link case and the Linux connection-table test. The compatibility correction worked on the hosted runner. The precise incompatible module in the fourth run remains unidentified. The PostgreSQL image finding requires a separate 5D.4B decision before overall acceptance.

## Fourth hosted runs for 5D.3

GitHub ran the four workflows on December 28, 2026 UTC for [commit 50f058b](https://github.com/Aayush-Karthikeyan/tainttrace/commit/50f058bd5307a230ced7a88142a7f3d66833344f).

| Workflow or job | Hosted result |
| --- | --- |
| [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52203946655) | Passed. 20 Vitest tests and the production build passed. |
| [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52203946627) | Passed. Compose reported zero problems, Chromium passed one test, and fixture cleanup succeeded. |
| [Python, Ubuntu](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52203946660/job/161431972383) | 790 passed, 5 skipped. |
| [Python, Windows](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52203946660/job/161431972661) | 549 passed, 6 failed, 2 skipped, 237 setup errors. The native Edge and accessibility step was skipped. |
| [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52203946552) | Failed the PostgreSQL image advisory check. Dependency, runtime and redacted secret checks passed. |

### Windows PowerShell module loading

The Windows job reached the Python suite. The ACL helper's PowerShell child exited with `CouldNotAutoloadMatchingModule` while PostgreSQL fixtures were being prepared, and GitHub skipped the later browser step. The log excerpt does not establish the exact runner module search path. Locally, the published helper reproduced a module lookup failure when PowerShell auto-loading was disabled. [Windows job log](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52203946660/job/161431972661)

The initial local follow-up passed 89 focused tests. The [5D.4A review](#checkpoint-5d4a) records the full suite and the module-loading reproduction.

### PostgreSQL image advisory

OSV flagged `DEBIAN-CVE-2026-158802` in `less 668-1` for Debian 13 amd64 inside the pinned PostgreSQL image. The PostgreSQL scan reported 495 advisory/package pairs, with this one requiring review. Debian currently lists the package as vulnerable and notes that the version at which the issue was introduced needs confirmation. The finding remains open and requires separate review before 5D acceptance. [Image advisories job](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52203946552/job/161431972827), [Debian security tracker](https://security-tracker.debian.org/tracker/CVE-2026-158802)

## Checkpoint 5D.4A

**Windows ACL compatibility.** The Windows log identifies PowerShell 7 as the workflow shell, Python as its child and Windows PowerShell 5.1 as the ACL subprocess. Python inherited the workflow environment and passed it through to 5.1. PowerShell 7 cleans its module paths for direct Windows PowerShell launches. With Python in between, 5.1 could search PowerShell 7 module directories before its own. The published helper used module-backed `Get-Acl` and `Select-Object`. The error identifier `CouldNotAutoloadMatchingModule` means a candidate module was found but could not be loaded. Pytest printed only a shortened stderr representation. Module shadowing fits the documented behavior and the local reproduction. The precise incompatible module on the hosted runner remains unidentified. The full import error and search path were not logged. [Windows job log](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52203946660/job/161431972661), [Microsoft PowerShell module path behavior](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_psmodulepath?view=powershell-5.1)

A disposable local Windows fixture put a deliberately unloadable module advertising `Get-Acl` first on `PSModulePath`. The published helper returned the same error identifier and left the fixture descriptor intact. The replacement succeeded in that same environment. It disables module auto-loading and uses the .NET directory security APIs for the owner and discretionary ACL. PowerShell language constructs build the same trusted-SID list and protected, inheritable DACL. An injected untrusted-owner result exited before any ACL write. A missing path also returned failure. These probes were confined to a temporary directory. [Read the Windows directory ACL](https://learn.microsoft.com/en-us/dotnet/api/system.io.directory.getaccesscontrol?view=netframework-4.8.1), [Write the Windows directory ACL](https://learn.microsoft.com/en-us/dotnet/api/system.io.directory.setaccesscontrol?view=netframework-4.8.1)

| Local verification | Result |
| --- | --- |
| Complete Windows suite with pinned CPython 3.13.7 and PostgreSQL 17.12, hosted PostgreSQL defaults, and the failing module fixture on `PSModulePath` | 791 passed, 3 skipped |
| Native Edge, including axe accessibility checks, with an isolated database and scripted responses | 1 passed |
| Clean Linux tests for database, tools, Compose, container mode, images and CI advisories | 140 passed, 3 Windows-only skips |
| Ruff lint and formatting, Windows and Linux `pip check` | Passed |

The Linux checks used the cached test image, its wheel metadata from the cached API image, and a clean read-only native volume. The Windows skips are the two existing link cases and the Linux-only connection-table test. The existing Windows fixtures still verify the trusted owner, exact SIDs, access masks and inheritance on directories, PostgreSQL data and credentials. Restricted-token tests still prove that explicit Everyone and Users grants allow fixture reads before repair and are removed by repair. The runtime checks used temporary databases and generated fixture credentials. The local code diff is limited to `tools.py` and exposing the existing ACL regression to an altered `PSModulePath`. The [fifth hosted runs](#fifth-hosted-runs-for-5d4a) record the subsequent successful Windows and Edge checks.

## Third hosted runs and Checkpoint 5D.3

The runs used `3f4a97e84368ea693f3311daa800ad1ed154e08a` on December 27, 2026.

| Workflow | Result |
| --- | --- |
| [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52081311545) | Passed |
| [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52081311542) | Passed |
| [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52081311517) | Passed, including the container browser restart |
| [Python, Ubuntu](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52081311530) | 790 passed, 3 skipped |
| [Python, Windows](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52081311530/job/161038480773) | 788 passed, 2 failed, 2 skipped. The native Edge step was skipped after pytest failed. |

Both Windows assertions counted ACL entries. The job log shows an explicit `OWNER RIGHTS:(OI)(CI)(F)` entry on the server directory and `OWNER RIGHTS:(I)(OI)(CI)(F)` on the data directory. `OI` and `CI` pass the entry to files and subdirectories, `I` identifies inheritance, and `F` is full access. The log did not capture the owner SID or an access check for another user. [Windows job log](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52081311530/job/161038480773)

**What the entry grants.** `S-1-3-4` applies to the object's current owner. CPython 3.13.7 creates protected `0o700` directories with inheritable full access for SYSTEM, Administrators and that owner. On the local NTFS fixture, a deliberately preexisting `0o700` directory retained the explicit owner entry under the old `restrict()`. The old command removed inherited entries, yet left explicit grants to principals it did not name. A test grant to Everyone survived it. These are two distinct observations. The owner entry is legitimate when the owner is trusted. The explicit Everyone grant was a real gap for a preexisting directory. The hosted log does not establish exactly how its owner entry became explicit. [Microsoft SID reference](https://learn.microsoft.com/en-us/windows/security/identity-protection/access-control/security-identifiers), [CPython 3.13.7 source](https://github.com/python/cpython/blob/v3.13.7/Modules/posixmodule.c#L5282-L5295), [icacls reference](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/icacls)

**Correction.** `restrict()` checks the directory owner against the current account SID, SYSTEM (`S-1-5-18`), and built-in Administrators (`S-1-5-32-544`). It replaces only the discretionary ACL with a protected, inheritable allowlist for those principals. A directory owned by an unrelated principal is refused. A separate owner-only entry is redundant under this policy. The tests check the owner, SIDs, access masks and inheritance flags on the server folder, the data directory, `PG_VERSION` and all three password files. They also prove that Windows denies directory listing and file reads with a restricted Users token. The two added fixtures demonstrate that explicit Everyone and Users grants enable reads of the same test file before repair and that the reads are denied afterwards. The existing administrator-only parent test still initializes a PostgreSQL cluster and connects as the restricted SQL role.

The change applies when a folder is protected. It does not recursively audit or rewrite explicitly protected ACLs on files in an existing database. The tests use freshly provisioned fixtures. Local checks used restricted Windows tokens and the administrator-only ancestor fixture. The hosted runner's actual owner SID and the results of its native Edge step still need verification. The 5D.1/5D.2 fixes, SCRAM authentication and PostgreSQL role boundaries remain in place.


### 5D.3 local verification

| Check | Result |
| --- | --- |
| Focused Windows ACL, SCRAM and administrator-only parent tests | 5 passed |
| Full Windows Python with the runner's PostgreSQL environment | 791 passed, 3 skipped |
| Full clean Linux Python using the cached image and pinned PostgreSQL | 790 passed, 5 skipped |
| Native Edge with an isolated cluster and scripted responses | 1 passed |
| Ruff lint and formatting, Windows and Linux package consistency | Passed |

The cached Linux test image predates the 5D.1 metadata layer. The validation supplied the installed wheel metadata from the cached API image. Docker Desktop's Windows file sharing reported link counts that tripped the fixture hard-link guard, and a preliminary native copy with stripped write bits affected tests that edit copied fixtures. The final run unpacked tracked inputs and the two Python edits into a native Linux volume and mounted it read-only with original file modes. The fixture and verdict checks stayed in place. No images, packages or models were downloaded for local validation.

## Second hosted runs

All four workflows ran on December 27, 2026 for commit `44d6fe681f9720e23ed6d0ea313512a6789b77ad`.

| Workflow | Result | Job time |
| --- | --- | --- |
| Frontend, Security | Passed | 91 s for the longest Security job |
| [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52078331396), Linux | Passed: 778 passed, 3 skipped | 1 min 59 s |
| Python, Windows | Failed: 551 passed, 1 failed, 1 skipped, 228 errors. PostgreSQL started, and then refused the password. The browser step did not run | 2 min 52 s |
| [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52078331443) | All Compose checks passed in 111 s, with the network isolation. The browser test failed at its restart | 4 min 13 s |

The test counts and error texts come from the maintainer's reading of the logs. Step results, times and log line numbers are public.

### Windows: PostgreSQL password

**Cause: `PGPASSWORD`.** The [setup script of the runner image](https://github.com/actions/runner-images/blob/main/images/windows/scripts/build/Install-PostgreSQL.ps1) sets `PGUSER=postgres` and `PGPASSWORD=root` for the whole machine. They are public defaults for its own server. PostgreSQL's client library reads a password file only when it has no other password, so it sent `root` instead of the generated password. With these two values, a temporary server on the development computer gave the same message for `tainttrace_admin`. Without them it accepted the password file. The file, its encoding and `initdb` were correct.

Other inherited settings also interfered. Each was tried alone:

| Inherited setting | Effect before the correction |
| --- | --- |
| `PGPASSWORD`, or `PGSERVICE` with a password | Wrong password |
| `PGHOSTADDR` | Another address was asked |
| `PGSERVICE` with an unknown name, `PGCHANNELBINDING`, `PGSSLNEGOTIATION`, `PGTARGETSESSIONATTRS` | Connection refused by the client |
| `PGCLIENTENCODING`, `PGDATESTYLE`, `PGTZ` | Other text encoding, unreadable times, other time zone |
| `PGUSER`, `PGHOST`, `PGPORT`, `PGDATABASE`, `PGPASSFILE`, `PGOPTIONS`, `PGSSLMODE`, `PGREQUIREAUTH`, `PGGSSENCMODE`, `PGDATA` | None. TaintTrace names them itself |

**Correction.** TaintTrace removes every `PG…` variable from its own process before it connects or starts a PostgreSQL program. The terminal and other programs keep theirs. SCRAM, the restricted roles, the password files and the folder permissions are unchanged. Nine tests cover the settings, the database shell, and that an inherited password cannot replace a wrong password file.

### Container browser test: restart

**Cause: a port check that was too strict on Linux.** Before a start, TaintTrace checks that nothing uses port 3000. A closed connection keeps its port reserved for about a minute (`TIME_WAIT`) on the side that closed first. On native Linux, [Docker's own proxy program](https://github.com/moby/moby/blob/v28.0.4/cmd/docker-proxy/tcp_proxy_linux.go) holds the connections to `127.0.0.1` and closes first when the project stops. The browser still had connections open, so the check called the free port occupied.

What supports this:

- The check gave the wrong answer in a Linux container after such a connection, and the right one when the client closed first. The Compose check script always closes first, and the same restart passed there minutes earlier.
- The whole hosted step printed 58 lines. Stopping prints 38, and a start more than 60. So it ended before any container started. Only the preflight can do that, and the port is the only part of it that a browser changes.
- Memory limits, exit codes, saved records and ended sessions are not the cause. A problem there is recorded and the restart goes on, so the start would have been in the log.
- Docker Desktop redirects these connections without a proxy program. With three open connections the port was free at once, which is why the fault never appeared locally.

The hosted message itself was not in the log, so this is a conclusion and not a quotation.

**Correction.** On Linux the check now sets `SO_REUSEADDR`. Docker, PostgreSQL and the API set the same option when they open a port, so the check agrees with them. Linux still refuses a port on which any program listens, and tests cover this for `127.0.0.1` and for all addresses. Nothing waits and no program is stopped. Windows is unchanged.

**Better messages.** A failed command in this browser test now shows its exit code and the end of both outputs. Text with the length of a TaintTrace password, token or session is replaced, and so is the home folder.

### Local results for 5D.2

| Check | Result on December 27, 2026 |
| --- | --- |
| Python on Windows, with the PostgreSQL variables of the runner | 789 passed, 3 skipped (792 tests) |
| Python in the Linux test image, from a clean copy | 790 passed, 3 skipped (793 tests) |
| New tests without the corrections, in a copy | They fail, as intended |
| Native browser test with the runner's variables, container browser test with restart | Both passed in Edge |
| Vitest, TypeScript, ESLint for the tests | 20 passed, no problem found |

### Still uncertain

- Only the next hosted run can show the browser restart on native Linux.
- The native browser test has still never run on a Windows runner.
- On Windows, the port check does not notice a program that listens on all addresses (`0.0.0.0`). The new tests showed this. It is older than 5D and does not affect the hosted jobs. It is left for a separate decision.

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

A normal Windows account owns pytest's folders itself, so the fault never appeared locally. It was reproduced with three nested folders that admit only the system and administrators. The data folder now exists before `initdb` starts, so no parent is checked. It inherits the access entries of the server folder. Grants to the current account, SYSTEM and Administrators are required. No protection changed. Locale, missing libraries and the PostgreSQL files were not the cause.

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

### Uncertain at that time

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

The [exception manifest](../.github/advisory-exceptions.json) identifies each accepted advisory by package version, and each image finding by image, pinned base and versioned package URL. The gate prints every match as open and reviewed. A finding whose vulnerable code is absent has a separate section with [stricter conditions](#what-the-gate-checks). A new advisory, package version or base digest requires review even at low severity. Recheck by **January 26, 2027**, or sooner when a fix is available, Semgrep relaxes its pins, the image or isolation changes, exposure changes, or before any work on 5E. The gate treats expired entries as unapproved. The reasons below apply to the exact rows they describe.

| Findings | Reason and mitigation | Scope |
| --- | --- | --- |
| Debian entries for `api`, `worker`, `web` and `postgres` | The 5B/5C register records fixes, reachability and uncertainty. Use the locked Debian 13 builds with the restricted service network, least privilege, read-only roots and trusted fixtures. | The four listed image scopes for the 5C local scripted demonstration |
| Go findings in `postgres` | The pinned `gosu` binary contains affected libraries. The database starts as its own user, so `gosu` is unused in the demonstration. | The listed PostgreSQL image and package identities |
| `mcp==1.29.0` and `wcmatch==8.5.2` | The current Semgrep pins constrain the upgrades. TaintTrace starts no MCP client or server, and scanner work uses authorized fixture files and deadlines. | Historical native fixture checks and the listed worker image, as covered by 5A/5C |

There are 222 API, 229 worker, 217 web and 494 PostgreSQL advisory/package pairs from the 5C reports. Multiple binaries can share one source advisory, so pair counts differ from the 5C severity table. None of these exceptions authorizes hosting the application publicly. [5B findings](phase-5b-review.md#critical-and-high-findings), [5C risk register](phase-5c-review.md#risk-register)

### Two Perl advisories added on December 28, 2026

The scheduled [Security run](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52367855528) failed on commit `3a4cee3`. It reported 14 entries for two advisories that OSV had linked to Debian's `perl` that day. All other checks of the run passed. **The maintainer conditionally accepted both for restricted local use and CI only.** This section records how the conditions are met. It covers no cloud use.

| | `DEBIAN-CVE-2026-147836` and `DEBIAN-CVE-2026-147837` |
| --- | --- |
| Fault | A crafted YAML text makes a Perl program work for a very long time. It gives no access and shows no data. Neither has an official score yet |
| Affected version | Debian source package `perl` 5.40.1-6+deb13u1, with the module `CPAN::Meta::YAML` 0.018 |
| Debian 13 | Vulnerable, "Minor issue", no security update planned ([147836](https://security-tracker.debian.org/tracker/CVE-2026-147836), [147837](https://security-tracker.debian.org/tracker/CVE-2026-147837)) |
| Fixed elsewhere | YAML::Tiny 1.78, [CPAN::Meta::YAML 0.022](https://metacpan.org/dist/CPAN-Meta-YAML/changes) and `perl` 5.44.0-4 in Debian unstable. None can be used in Debian 13 without replacing its Perl |

| Image and pinned base | Packages, both advisories each | Is the module there? | Can it be reached? |
| --- | --- | --- | --- |
| `api`, `python:3.13.18-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f` | `perl-base` | **No.** `perl-base` does not contain it | No |
| `worker`, the same base | `perl-base` | **No** | No |
| `web`, `node:24.24.0-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6` | `perl-base` | **No** | No |
| `postgres:17.12-trixie@sha256:00bac32e99d4924150fa2a55aa5ae7ef0cea493b04f9484af55219ca20152a57` | `perl-base`, `libperl5.40`, `perl-modules-5.40`, `perl` | **Yes**, in `perl-modules-5.40` | Not in our use. The start scripts call no Perl. Only Perl's own packaging tools, such as `cpan`, load the module, and nothing starts them |

All packages have version 5.40.1-6+deb13u1, for `amd64`, and `perl-modules-5.40` for `all`. The scanned local builds were `api` `sha256:27c72d12f50172a00915f2bc4d36a9b654b5964da762f285e23cb26d71da7673`, `worker` `sha256:423f004d479d68e06e94763288f632dc055be325af886daf2ec42073e9c10b0c`, `web` `sha256:318d1c69bee406f11c41ee75358af9f741a1c2d492492170ed1fe30565c8d878`. GitHub builds its own images from the same bases. The files were searched in the images that were scanned. "Not reached" is a reading of the image and its start scripts, not a proof. If it were wrong, the result would be a busy database container, limited to one processor.

**Two ways to count.** An *advisory ID* names one flaw. An *entry* is one ID for one exact package version in one image, and the gate compares entries. One flaw in `perl` therefore needs seven entries: one each for `api`, `worker` and `web`, and four for `postgres`.

| | Distinct advisory IDs | Entries | `api` | `worker` | `web` | `postgres` |
| --- | --- | --- | --- | --- | --- | --- |
| Before | 257 | 1,162 | 222 | 229 | 217 | 494 |
| Added | 2 | 14 | 2 | 2 | 2 | 8 |
| **After this update** | **259** | **1,176** | **224** | **231** | **219** | **502** |

The `less` finding is not in these numbers. It has its own [not-affected review](#checkpoint-5d4b).

| Check on December 28, 2026 | Result |
| --- | --- |
| The unchanged policy with OSV-Scanner 2.8.1 on the local images | Blocks with exactly the 14 entries of the hosted run |
| The updated policy with the unchanged gate | Passes: 1,176 open and reviewed, 0 need review, `less` reviewed as not affected |
| Python and runtime gates | Pass |
| Policy and workflow tests | 47 passed |
| Each of the 14 entries removed, one at a time | The gate blocks each time, so none is superfluous |
| A new advisory, or one of the two in another package, version or architecture | Blocks |
| January 26, 2027 | All 1,176 entries block. On January 25 they still pass |
| `less` review at January 11, 2027, 00:00 UTC, or removed | Blocks |

The review date, the scanner, the gate and all other exceptions are unchanged. The hosted [Security run](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52388071222) passed with the new policy on December 28, 2026, on commit `6e36335`. The other three workflows passed on the same commit.

**What the gate cannot see.** It reads the package lists of Debian, Python, npm and Go. Compiled libraries inside a package are not on these lists. The largest case is Semgrep, with 26 libraries. They were [examined by hand](phase-5e1-readiness.md#libraries-inside-the-semgrep-package) on the same day.

### Two SQLite advisories added on December 30, 2026

OSV linked two new advisories to Debian's `sqlite3` on December 29, 2026, after the last hosted run. **The maintainer approved preparing this update for local use and CI only.** It covers no cloud use.

| | `DEBIAN-CVE-2026-161338` | `DEBIAN-CVE-2026-161339` |
| --- | --- | --- |
| Severity | Medium: 6.9 in CVSS 4.0, 6.6 in CVSS 3.1 | Medium: 4.8 in CVSS 4.0, 4.4 in CVSS 3.1 |
| Fault in FTS5, SQLite's text search | Use of freed memory, and writing past its end | Use of freed memory |
| What an attack needs | SQL of the attacker's own that creates and writes FTS5 tables | SQL of the attacker's own that searches an FTS5 table |
| Affected versions | SQLite up to 3.55.0, the newest release | The same |
| Debian 13 | `sqlite3` 3.46.1-7+deb13u2 is [vulnerable](https://security-tracker.debian.org/tracker/CVE-2026-161338), no fix in any Debian release | The [same](https://security-tracker.debian.org/tracker/CVE-2026-161339) |
| Repair | Only as [source code](https://github.com/sqlite/sqlite/commit/775866a8b0cc2640e487c8cea2eefb084a642273) | Only as [source code](https://github.com/sqlite/sqlite/commit/106755d1166e88aeb9bb2e97647514871af46204) |
| Official record | [CVE-2026-161338](https://www.cve.org/CVERecord?id=CVE-2026-161338) | [CVE-2026-161339](https://www.cve.org/CVERecord?id=CVE-2026-161339) |

Neither is in CISA's list of exploited flaws.

**The faulty code is present.** All four images have the same library file, and it is built with FTS5. So both are accepted as open findings, not reviewed as "not affected". The question is whether anything reaches the code. The images were searched, and a separate copy of the application ran a scan, an investigation and a decision while the loaded libraries of its programs were recorded about 70 to 90 times per service.

| Image | Package | Does a running program load the library? | Can FTS5 be reached? |
| --- | --- | --- | --- |
| `api` | `libsqlite3-0` | Yes, because one of our modules imports it | No. It opened no SQLite database |
| `worker` | `libsqlite3-0` | Yes, for the same reason. Semgrep's own processes did not load it | No. The worker opens one [lock file](../src/tainttrace/review_store.py) and only starts and rolls back a transaction. The file has 0 bytes and no table. An add-on of `peewee` that can use FTS5 is installed. Neither our code nor Semgrep imports it |
| `web` | `libsqlite3-0` | No | No |
| `postgres` | `libsqlite3-0` | No. Only `gpg`, `keyboxd` and a login library are linked to it, and none of them ran | No |

The package is `libsqlite3-0` 3.46.1-7+deb13u2 for `amd64` in each image. The images and bases are the ones of the Perl update above. No visitor can send SQL to any of these programs. "Not reached" is a reading of the code and one observed run, not a proof.

| | Distinct advisory IDs | Entries | `api` | `worker` | `web` | `postgres` |
| --- | --- | --- | --- | --- | --- | --- |
| Before | 259 | 1,176 | 224 | 231 | 219 | 502 |
| Added | 2 | 8 | 2 | 2 | 2 | 2 |
| **After this update** | **261** | **1,184** | **226** | **233** | **221** | **504** |

| Local check on December 30, 2026 | Result |
| --- | --- |
| The old policy with OSV-Scanner 2.8.1 on the four images | Blocks with exactly 9 findings: these 8 entries and `less` |
| The new policy with the unchanged gate | Passes: 1,184 open and reviewed, 0 need review, `less` reviewed as not affected |
| Python and runtime gates | Pass |
| Each of the 8 entries removed, one at a time | Blocks each time |
| An unknown SQLite advisory, in each image | Blocks |
| Another version, architecture, Debian release or package name, or one of the two in another package | Blocks |
| January 26, 2027 | All entries block. On January 25 they still pass |
| `less` at January 11, 2027, 00:00 UTC, with the old date, with another artifact, or without a review | Blocks |

The review date, the scanner, the gate and all other exceptions are unchanged. The hosted [Security run](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52707938307) on `fc32538` accepted these entries and the `less` renewal. It failed only because of the four OpenSSL advisories below.

**A limit of the gate.** Node 24.24.0 in `web` contains its own SQLite 3.54.1, which is also an affected version. The gate reads package lists and does not see it. No file of the website uses it.

### Four OpenSSL advisories added on December 30, 2026

OSV published them on December 29, 2026 at 20:19 UTC. The hosted [Security run](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52707938307) on `fc32538` accepted the SQLite and `less` update above and then blocked these four, with 44 findings. **The maintainer approved exactly these 44 entries for local use and CI only.** They cover no cloud use.

| Advisory | Flaw | What a program must do to be affected |
| --- | --- | --- |
| [CVE-2026-72896](https://www.cve.org/CVERecord?id=CVE-2026-72896) | Part of a CCM nonce is ignored | Use CCM encryption directly, and set its options after the key |
| [CVE-2026-107495](https://www.cve.org/CVERecord?id=CVE-2026-107495) | Part of the extra data of a CCM message is not protected | Use CCM directly, and pass the extra data in several calls |
| [CVE-2026-133887](https://www.cve.org/CVERecord?id=CVE-2026-133887) | Crash while a signature is checked | Check RSA signatures in the X9.31 format |
| [CVE-2026-136763](https://www.cve.org/CVERecord?id=CVE-2026-136763) | A client certificate is accepted without proof | Run a TLS server with GOST encryption, the GOST engine and client certificates |

- **Rating:** OpenSSL rates all four Low. CISA gives CVE-2026-133887 a score of 5.9, medium, and notes no exploitation. None is in CISA's list.
- **Fix:** none can be installed. OpenSSL repaired the source code and [plans the releases for January 26, 2027](https://openssl-library.org/news/secadv/20261229.txt). Debian lists every release as [vulnerable](https://security-tracker.debian.org/tracker/source-package/openssl), and the pinned base images are still the newest ones.
- **Loaded, but not reached.** `api`, `worker`, `door`, the scripted model and the database load OpenSSL, so all entries are accepted as open findings and not reviewed as "not affected". A search of every file in the four images found the names of these functions only in OpenSSL itself, in other cryptography libraries, in language bindings and in Semgrep's own program, apart from accidental matches. Our code does not use them. There is no GOST engine, and OpenSSL offers no GOST encryption here. The database runs with `ssl = off`. "Not reached" is a reading and one observed run, not a proof.

| Image | Packages, all version 3.5.10-1~deb13u1 for `amd64` | New entries | Entries after this update |
| --- | --- | --- | --- |
| `api` | `libssl3t64`, `openssl`, `openssl-provider-legacy` | 12 | 238 |
| `worker` | the same three | 12 | 245 |
| `web` | `libssl3t64`, `openssl-provider-legacy` | 8 | 229 |
| `postgres` | the same three as `api` | 12 | 516 |
| **Together** | | **44** | **1,228**, for 265 advisories instead of 261 |

**Copies of OpenSSL that the gate does not see.** They come inside other packages, and a Debian update does not repair them:

| Copy | Image | Version | Affected by | Use |
| --- | --- | --- | --- | --- |
| Inside Node 24.24.0 | `web` | 3.5.10 | All four | No JavaScript file in the image names CCM or X9.31 encryption |
| Inside `psycopg_binary` | `api`, `worker` | 3.5.10 | All four | Our database connections switch [TLS off](../src/tainttrace/app/cluster.py) |
| Inside Semgrep | `worker` | 3.5.9 | All four | Two logged scans [never called it](phase-5e1-readiness.md#libraries-inside-the-semgrep-package) |
| Inside `cryptography` 51.0.1 | `worker` | 4.1.1 | The first three | Loaded while Semgrep starts. No other package in the image uses its CCM function |

| Local check on December 30, 2026 | Result |
| --- | --- |
| The old policy with OSV-Scanner 2.8.1 on the four images | Blocks with exactly these 44 findings |
| The new policy with the unchanged gate | Passes: 1,228 open and reviewed, 0 need review, `less` reviewed as not affected |
| Python and runtime gates | Pass |
| Each of the 44 entries removed, one at a time | Blocks each time, with exactly one finding |
| An unknown OpenSSL advisory, in each image | Blocks |
| Another version of each package in each image, another architecture, Debian release or package name | Blocks |
| One of the four in another package, or approved only for the other images | Blocks |
| January 26, 2027 | All entries block. On January 25 they still pass |
| `less` at January 11, 2027, 00:00 UTC, with another date or artifact, or without a review | Blocks |

Every end date, the scanner, the gate and all other exceptions are unchanged. **The end date is also the day on which OpenSSL plans its releases**, and Debian needs some days after that. So these entries will need a decision in the week before, like all others. New advisories now follow the [maintenance rhythm](../SECURITY.md#advisory-maintenance). The hosted [Security run](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52714285644) confirmed this update on December 30, 2026, on commit `59d5046`.

### Four SQLite advisories added on December 30, 2026

OSV linked them to Debian's `sqlite3` on December 30, 2026 at 09:00 UTC. The hosted [Security run](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720693062) on `e477bcb` then failed in its image check. **The maintainer approved exactly these four advisories, 16 entries, for local use and CI only, until January 26, 2027.** They cover no cloud use.

| Advisory | Score in CVSS 4.0 and 3.1 | Fault | Repair in the source code |
| --- | --- | --- | --- |
| [CVE-2026-162305](https://www.cve.org/CVERecord?id=CVE-2026-162305) | 6.9 and 6.1, medium | R-Tree, an index for areas: reading past the end of a list | [ed87e3c](https://github.com/sqlite/sqlite/commit/ed87e3c0f2c4b880f4fdfdcef80a1e073b90d051) |
| [CVE-2026-162306](https://www.cve.org/CVERecord?id=CVE-2026-162306) | 4.8 and 4.4, medium | FTS5, text search: use of freed memory | [932afe8](https://github.com/sqlite/sqlite/commit/932afe8238c0ff7c665c6ec16d75119a6b361a18) |
| [CVE-2026-162307](https://www.cve.org/CVERecord?id=CVE-2026-162307) | 6.9 and 6.1, medium | FTS3 and FTS4, text search: writing past the end of a buffer | [2845f9e](https://github.com/sqlite/sqlite/commit/2845f9e77b8bbea9927bc3aca028824df69145ac) |
| [CVE-2026-162312](https://www.cve.org/CVERecord?id=CVE-2026-162312) | 4.8 and 4.4, medium | JSON functions: reading past the end of a buffer | [7d7f091](https://github.com/sqlite/sqlite/commit/7d7f091ddeed8278646a999fd3c3e97cd189031a) |

- **Fix:** none can be installed. SQLite up to 3.55.0, the newest release, is affected, and Debian lists `sqlite3` 3.46.1-7+deb13u2 as [vulnerable](https://security-tracker.debian.org/tracker/source-package/sqlite3).
- **Exploitation:** none is in CISA's list of exploited flaws.
- **Present, but not reached.** An attack needs SQL of the attacker's own or a crafted database file, and no visitor can send either. The review of the [two earlier SQLite advisories](#two-sqlite-advisories-added-on-december-30-2026) still holds: the library file is the same in all four images, and the application uses SQLite only for one empty lock file. The [repair of the recovery](phase-5e1-readiness.md#the-repair) added no use of it. So the entries are accepted as open findings and not reviewed as "not affected". "Not reached" is a reading of the code and one observed run, not a proof.
- **Not seen by the gate:** Node 24.24.0 in `web` contains its own SQLite 3.54.1 with the same flaws. No file of the website uses it.

| | Distinct advisory IDs | Entries | `api` | `worker` | `web` | `postgres` |
| --- | --- | --- | --- | --- | --- | --- |
| Before | 265 | 1,228 | 238 | 245 | 229 | 516 |
| Added | 4 | 16 | 4 | 4 | 4 | 4 |
| **After this update** | **269** | **1,244** | **242** | **249** | **233** | **520** |

| Local check on December 30, 2026 | Result |
| --- | --- |
| The old policy with OSV-Scanner 2.8.1 on the four images | Blocks with exactly these 16 findings |
| The new policy with the unchanged gate | Passes: 1,244 open and reviewed, 0 need review, `less` reviewed as not affected |
| Python and runtime gates | Pass |
| Each of the 16 entries removed, one at a time | Blocks each time, with exactly one finding |
| An unknown SQLite advisory, or another version of the package, in each image | Blocks |
| Another architecture, Debian release or package name | Blocks |
| One of the four in another package, or approved only for the other images | Blocks |
| January 26, 2027 | All entries block. On January 25 they still pass |
| `less` at January 11, 2027, 00:00 UTC, or without its review | Blocks |

Every end date, the scanner, the gate and all other exceptions are unchanged. The hosted [Security run](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52813717132) confirmed this update on December 30, 2026, on commit `6616847`.

### Two more SQLite advisories added on December 30, 2026

Both were published on December 30, 2026, after the last green run. The hosted [Security run](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52856601567) on `241c1df` then failed in its image check, with exactly these findings. No code change caused it. **The maintainer approved exactly these two advisories, 8 entries, for local development and CI only, until January 26, 2027.** They cover no cloud use.

| Advisory | Score in CVSS 4.0 and 3.1 | Fault | Repair in the source code |
| --- | --- | --- | --- |
| [CVE-2026-162442](https://www.cve.org/CVERecord?id=CVE-2026-162442) | 6.8 and 5.5, medium | Deeply nested generated columns use up the stack, and the program crashes | [318e80e](https://github.com/sqlite/sqlite/commit/318e80e8f8a1c16476597e17ad268405f91e638c) |
| [CVE-2026-162672](https://www.cve.org/CVERecord?id=CVE-2026-162672) | 4.8, medium, and 3.3, low | A trigger can overwrite the internal tables of text search and R-Tree, although the "defensive" setting forbids it | [d2708a6](https://github.com/sqlite/sqlite/commit/d2708a67f8a10270ad563b2f21933a4caf580bcb) |

- **Fix:** none can be installed. Debian lists `sqlite3` 3.46.1-7+deb13u2 as vulnerable to [the first](https://security-tracker.debian.org/tracker/CVE-2026-162442) and [the second](https://security-tracker.debian.org/tracker/CVE-2026-162672), and no Debian release has a repaired version. For the first one, the official record names only SQLite 3.55.0. Debian's answer counts here.
- **Exploitation:** example code is public for both. Neither is in CISA's list of exploited flaws of December 30, 2026.
- **Present, but not reached.** An attack needs SQL of the attacker's own or a crafted database file. No visitor can send either, and in the containers the application uses SQLite only for one empty lock file. It never uses the "defensive" setting. The review of the [first two SQLite advisories](#two-sqlite-advisories-added-on-december-30-2026) still holds. "Not reached" is a reading of the code and one observed run, not a proof.
- **Not seen by the gate:** Node 24.24.0 in `web` contains its own SQLite 3.54.1. No file of the website uses it.

| | Distinct advisory IDs | Entries | `api` | `worker` | `web` | `postgres` |
| --- | --- | --- | --- | --- | --- | --- |
| Before | 269 | 1,244 | 242 | 249 | 233 | 520 |
| Added | 2 | 8 | 2 | 2 | 2 | 2 |
| **After this update** | **271** | **1,252** | **244** | **251** | **235** | **522** |

| Local check on December 30, 2026 | Result |
| --- | --- |
| The old policy with OSV-Scanner 2.8.1 on the four images | Blocks with exactly these 8 findings |
| The new policy with the unchanged gate | Passes: 1,252 open and reviewed, 0 need review, `less` reviewed as not affected |
| Python and runtime gates | Pass |
| 31 test cases with a missing, wrong, misplaced or expired entry | Each gives the expected result. In the first run, 13 failed because the test script still expected the totals of the update before |

Every end date, the scanner, the gate and all other exceptions are unchanged. The hosted [Security workflow](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52872359481) confirmed this update on `54ba44a`.

## Local verification before the first hosted runs

On December 27, 2026, 111 focused Python tests and 17 frontend unit tests passed. Ruff lint and formatting, Windows pip consistency, the frontend generated OpenAPI check, TypeScript without emission and ESLint for the changed Playwright files passed. The four workflow files parsed, including 21 Bash and five PowerShell command blocks. The reviewed exception pairs matched the four 5C scanner reports, and all four Linux lockfiles passed the offline consistency check. Isolated failing assertions returned exit code 1 in pytest and Vitest. Fixtures also exercised the missing PostgreSQL tag, missing digest, wrong image and advisory-service and scanner failures.

The PostgreSQL preflight remains read-only. If Docker resolves the combined Compose reference by digest and returns the exact pinned image, a separate tag is optional on that engine. If the engine needs the tag, the setup guide shows the manual repair. [Docker 28 image reference handling](https://github.com/moby/moby/blob/v28.0.4/reference/store.go), [Setup commands](setup.md#container-demonstration)

The heavy Windows and Linux suites, browsers, image builds and live security checks are scheduled for hosted runners. No local Docker download or build was needed for these checks.

## Look up the first hosted runs

After committing locally and running `git push origin main`, open the repository's **Actions** tab. Pick **Python**, **Frontend**, **Containers**, or **Security** and open the run for that commit. Select a job and expand the step with the failing or skipped status to read its log. On a pull request, the **Checks** tab links to the same results. The README badge reports the latest result of the linked `main` workflow.

The first review must confirm the live dependency feeds, Windows provisioning, the two full Python suites and expected skips, the frontend build, both browsers, all image and Compose checks, and in particular reachability from native Linux containers to their host. Record actual runner times and the commit SHA. Validate failed-check reporting with controlled fixture inputs or a separately approved temporary branch. Resolve unexpected results and have the maintainer review all four workflows on one commit before accepting 5D or considering 5E.

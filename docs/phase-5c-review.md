# Checkpoint 5C: Docker Compose

**Status: [accepted for restricted local scripted use](#maintainer-acceptance).** One command starts TaintTrace in containers as a **scripted demonstration**. No AI
model runs in it. Real reviews with GPT-OSS still use the native Windows application.

| | Native Windows application | Container demonstration |
| --- | --- | --- |
| Start | `.\scripts\local.ps1 start` | `.\scripts\compose.ps1 start` |
| Recommendation | GPT-OSS 20B in Ollama | A fixed rule that quotes the reported line |
| Scanner, evidence, citation checks, guard, decisions | The same code | The same code |
| Projects | Folders that you authorize | Two Java test fixtures |
| Database | Private PostgreSQL cluster on Windows | A Docker volume of its own |
| Use it for | Real reviews | Trying the application and testing delivery |

Both use `127.0.0.1:3000`, so only one can run at a time.

## In simple English

- **Docker Compose.** A tool that reads one file, [compose.yaml](../compose.yaml), and starts several containers as one application.
- **Service and container.** A service is the description: image, limits, networks. The container is the running copy.
- **Network.** A private cable between containers. Containers on different networks cannot talk to each other.
- **Service discovery.** Inside a network, Docker answers for the service name. The API connects to `db`, and no address has to be
  written down.
- **Port publishing.** Containers are closed from outside. Publishing connects one port of the computer to one port of a
  container. We publish one, and only for this computer.
- **Volume.** Storage that lives longer than a container. The database is in a volume, so its records survive a new container.
- **Secret.** A password that Compose hands to a container as a file. It is not in the image, in Git or in the settings that
  `docker inspect` shows.
- **Health check.** A small question that Docker asks regularly, for example "does the database accept connections?".
  "Started" is not the same as "ready".
- **Startup order.** The API waits until the database is healthy and its tables are up to date.
- **Resource limit.** The most memory, processor time and processes that a container may use. A fault then cannot fill the computer.
- **Restart recovery.** Docker starts a crashed service again. TaintTrace then continues the interrupted job from its last
  saved step.

## How it fits together

Checkpoint 5D.1 added `door` and closed the internal networks to the host. [Why](phase-5d-review.md#website-and-host-on-native-linux)

```mermaid
flowchart LR
    Browser["Edge on this computer"] -- "127.0.0.1:3000" --> Door
    subgraph edge["Network edge: one published port, no way out"]
        Door["door · fixed relay"]
    end
    subgraph front["Network front, internal"]
        Web["web · Next.js"]
    end
    subgraph app["Network app, internal"]
        API["api · FastAPI"]
    end
    subgraph data["Network data, internal"]
        Migrate["migrate · runs once"]
        DB[("db · PostgreSQL 17.12")]
        Worker["worker · Semgrep, LangGraph"]
    end
    subgraph model["Network model, internal"]
        Scripted["scripted-model · fixed rule, no AI"]
    end
    Door --> Web --> API --> DB
    Migrate --> DB
    Worker --> DB
    API -- "status only" --> Scripted
    Worker --> Scripted
    Volume[("Volume database")] --- DB
    Java["Two Java fixtures, read-only"] --> API
    Java --> Worker
```

`door` is on `edge` and `front`. `web` is on `front` and `app`. `api` is on `app`, `data` and `model`. `worker` is on `data` and `model`.

| Service | Image | Passwords it receives | Limits: memory, processors |
| --- | --- | --- | --- |
| `db` | `postgres:17.12-trixie`, by digest | Administrator | 512 MB, 1 |
| `migrate` | `tainttrace-api` | All three. It creates the roles and tables, then ends | 256 MB, 1 |
| `scripted-model` | `tainttrace-api` | None | 256 MB, 0.5 |
| `api` | `tainttrace-api` | Restricted application role | 512 MB, 1 |
| `worker` | `tainttrace-worker` | Restricted application role | 1536 MB, 2 |
| `web` | `tainttrace-web` | None | 512 MB, 1 |
| `door` | `tainttrace-api`, only its Python, with [containers/door.py](../containers/door.py) | None | 128 MB, 0.5 |

Order: `db` is healthy, `migrate` ends without an error, `api` is healthy, then `worker` and `web` start. `door` opens the port when
`web` is healthy.

Since Phase 5F, `api` and `worker` are healthy only while they can use the database. Docker never restarts a service for that reason.
The [measurements](phase-5f-review.md#measurements) show what the lighter checks save.

## Commands

Docker Desktop must run. Start with the images of 5B, rebuilt for 5C. On this computer they are already built.

| Command | What it does |
| --- | --- |
| `.\scripts\compose.ps1 check` | Reads versions, images and port 3000. Changes nothing |
| `.\scripts\compose.ps1 build` | Builds the three images one after the other. Needed after a code change only |
| `.\scripts\compose.ps1 start` | Creates passwords once, starts everything and waits until it is healthy. Builds and downloads nothing |
| `.\scripts\compose.ps1 status` | Shows the health of each service |
| `.\scripts\compose.ps1 token` | Copies the startup token to `.local/compose/startup-token.txt` again. Never prints it |
| `.\scripts\compose.ps1 logs [service]` | Shows the last 100 lines. The programs log short codes only |
| `.\scripts\compose.ps1 stop` | Stops in reverse order and removes the containers. **The volume stays** |
| `.\scripts\compose.ps1 restart` | `stop`, then `start`. The records stay, and the token is new |

If another program uses port 3000, `start` stops with a message before it creates anything. It never ends another program. The
native launcher refuses in the same way while the demonstration runs.

The [setup guide](setup.md#container-demonstration) has the reset steps, which are the only way to delete the volume.

## Memory safeguard

The 5A review found that the 16 GB check did nothing on Linux: "unknown" counted as enough. This is fixed for every system.

| Free Windows memory | Result |
| --- | --- |
| Unknown | Refused with `memory_unknown`, also when the model is already loaded. No other model is unloaded |
| Below 16 GiB | Refused with `insufficient_memory`, as before |
| 16 GiB or more | Allowed, as before |

- **A container never uses the real model.** The images set `TAINTTRACE_RUNTIME=container`. The model check then answers
  `real_model_disabled`, and the one function that can contact Ollama refuses. This covers the evaluation commands too.
- **Memory seen in a container is not used.** It belongs to Docker's virtual machine and says nothing about Windows.
- If the setting is removed, a container still cannot measure Windows memory and refuses.
- Any other value of the setting is an error. It never means "native".
- The threshold, the model, its settings and its prompt are unchanged.

The relay to a real model from the 5C plan is **not built**. It stays optional and needs its own approval.

## Scripted answers cannot pass as AI

The scripted service is a small program with one rule. It quotes the reported line, or asks for a review when evidence is missing.

- Its name, `scripted-demonstration`, and the text `not-a-model` are saved with every case in place of the model and its digest.
- Every page has the notice "Scripted demonstration. No AI model runs here.", also before the login.
- The case page says "Scripted demonstration answer". The words "AI recommendation", the digest and the inference time are absent.
- The client checks the identity of the server first. It sends nothing to a real model server at that address.

## Four faults found by the tests

**The website could reach Windows.** The first version of the file switched off address translation for the published network. On
Docker Desktop that has no effect. The website container could open connections to the internet and even to programs that listen
only on Windows' own `127.0.0.1`. The native database and Ollama do that. A break-in to the website could then have reached them. The network now
has a default route to an address that no machine has. Answers to the published port need no route, so the website still works. A test tries
the internet, public names and a harmless program on Windows from every container.

**One project could not be scanned.** The second fixture was put together from two mounts. TaintTrace refuses a project that continues on
another file system, which is a protection. The protection stayed. The fixture is now one mount, and its file with the expected
answers is covered, so no container can read it.

**A very fast click could scan the previous project.** This one is older than 5C and also in the Windows application. After another project
is chosen, the page needs a moment to change. "Scan project" still used the old project in that moment. The browser test failed once because of
it, after it had passed before. The buttons now wait until the page has changed, and the test makes the change slow on purpose.

**The scripted service was sometimes ended by force.** Its first limit was 128 MB. Each health check starts a second Python process there, and
the container then reached the limit so often that a normal stop took longer than the allowed 10 seconds. The limit is 256 MB now, and 20 of 20
stops during a health check were clean. The check script reports a service that reaches its limit.

## Verification

All results are from December 26, 2026, with fixture source and scripted answers.

[scripts/check_compose.py](../scripts/check_compose.py) runs a separate test project with its own volume and passwords, and then
deletes that project. The final run from a clean start passed all 84 checks in 148 seconds.

| Area | Result |
| --- | --- |
| Clean start | About 21 seconds, in the planned order. The database was created and migrated |
| Settings of each container | Non-root, `CapEff` 0, `NoNewPrivs` 1, read-only root, memory, processor and process limits. PostgreSQL starts as user 999, so `gosu` does not run |
| Writing | Refused everywhere except temporary memory folders and the database volume. Source mounts refuse too |
| Published ports | One: `127.0.0.1:3000`. The network address of this computer does not answer |
| Networks | Each container reaches only its planned services. `web` cannot find or reach `db`. None reaches the internet or Windows |
| Requests | Wrong Host, wrong Origin, another website, missing or invented session, wrong token, missing CSRF header, unknown route, unknown project, climbing path and too large import: all refused |
| Source folders | `/etc`, a link to it, a climbing path and the parent folder are refused as projects. Files outside a project are refused |
| Real model | Refused in the worker, even with invented enough memory |
| Workflow | Login, two Semgrep scans, evidence with a helper file, matched quotation, human decision, refused old revision |
| Worker killed during a job | Docker started it again. The same job finished on its second and last attempt, 64 seconds later. The old claim must expire first, which takes 60 seconds |
| Stop and start | Exit codes 0, or 143 for `api` and `web`, which means "ended by the stop signal". Every finding, case, decision and job was identical. New token, old session refused |
| Start twice | The same containers continue |
| Secrets | No password, token or source line in logs or container settings. No real local secret in any image layer |

A second test uses the website in Edge: scan, investigation, page refresh, decision, a complete stop and start, a new login, the saved decision,
system status, 390 pixel width and the accessibility rules. It passed.

### Regression tests

| Suite | Windows | Linux container |
| --- | --- | --- |
| Python, 751 tests | 749 passed, 2 skipped | 749 passed, 2 skipped |
| Skipped | Two symlink tests. This Windows account cannot create links | The junction and Ctrl+Break tests, which are for Windows only |
| Ruff, format, `pip check`, OpenAPI, TypeScript, ESLint | Passed | Not repeated |
| Vitest | 17 passed | Not repeated |
| Native production build and browser workflow in Edge | Passed | Not repeated |

64 Python tests and 6 website tests are new. Existing tests that used "unknown memory" as a shortcut now name an amount. Tests that unknown
is refused were added. No other expectation was relaxed.

## Resources

| | Estimate | Measured |
| --- | --- | --- |
| Growth of Docker's disk file | 1.5 GB of the allowed 3 GB | **0 bytes.** It stayed at 10,522,460,160 bytes after every build and test. New data used space that was already free inside the file |
| Build cache inside the file | | 4.8 GB before, 5.7 GB after |
| Downloads | None | None. All layers with downloads came from the cache |
| Memory | | About 340 MB at rest. The largest service, the worker, used 205 MB at most |
| Database volume | 60 MB | 47 MB |
| Cost | CAD $0 | CAD $0 |

Builds ran one at a time under a guard that stops a build before the limit. The packages and the application are separate layers now, so
a code change adds a few megabytes and not another copy of all packages. The processor temperature could not be measured. No AI model ran.

## Risk register

OSV-Scanner 2.8.1 read the rebuilt images again on December 26, 2026. **The result is the same as in 5B, entry for entry.** The critical entries were compared with
the [Debian security tracker](https://security-tracker.debian.org/tracker/) on the same day. Every entry stays open. **A missing correction is not a proof
of safety**, and "not reached" is a reading of our code.

| Image | Critical | High | Other |
| --- | --- | --- | --- |
| `api` and `web`, each | 3 | 29 | 87 |
| `worker` | 3 | 31 | 92 |
| `postgres` | 5 | 49 | 196 |

### Critical

| Advisory and score | Package, images | Debian's assessment for Debian 13 | Correction | Could it be reached? | Remaining uncertainty |
| --- | --- | --- | --- | --- | --- |
| [CVE-2019-1010022](https://security-tracker.debian.org/tracker/CVE-2019-1010022), 9.8 | glibc 2.41-12+deb13u6, all | Vulnerable, "unimportant". "Not treated as a security issue by upstream" | None, also not in unstable | It weakens a protection after another memory fault. It is not an entry by itself | A second, unknown fault would be easier to use |
| [CVE-2026-151128](https://security-tracker.debian.org/tracker/CVE-2026-151128), 9.8 | perl 5.40.1-6+deb13u1, all | Vulnerable. No rating yet, Debian bug 1157740 | Module 0.40 upstream. None in Debian | TaintTrace starts no Perl program. The module `Module::Load` is absent from our three images. It is in `postgres` | Debian scripts in `postgres` were not all read |
| [CVE-2026-151129](https://security-tracker.debian.org/tracker/CVE-2026-151129), 9.1 | The same | The same | The same | The same | The same |
| [CVE-2026-6653](https://security-tracker.debian.org/tracker/CVE-2026-6653), 9.8 | libxml2 2.9.14, `postgres` | Vulnerable, "Minor issue", no security update planned | 2.14.5 in newer Debian | Only through XML functions in SQL. TaintTrace uses none, and only its own database roles can run SQL | A stolen database password would allow such SQL |
| [CVE-2026-129483](https://security-tracker.debian.org/tracker/CVE-2026-129483), 9.3 | cyrus-sasl2 2.1.28, `postgres` | "Unimportant". Debian builds the package without the faulty SRP part | None in Debian | The faulty part is not in the package. LDAP login is also not configured | Low |

### High, and packages outside Debian

| Group | Images | Correction | Could it be reached? | Remaining uncertainty |
| --- | --- | --- | --- | --- |
| glibc (5), openssl, gcc-14 (2) | All | None for Debian 13 | Unusual character sets, hostile certificates or unusual C++ calls. No container makes a TLS connection in normal use | gcc-14 is not proven for every binary package |
| sqlite3 (8) | All | Newer Debian only | The worker keeps one small lock file. The faulty features are not used | The library is loaded by Python |
| perl (3), util-linux (4), ncurses, pam (2), acl (2), attr | All | Some in newer Debian | Command-line programs and login modules that nothing starts. Without added rights, mounting is impossible | An attacker who already runs code in a container could start them |
| libxml2 (7), krb5 (7), cyrus-sasl2, openldap (2), gnupg2, libgcrypt20, icu | `postgres` | Some in newer Debian | XML functions, Kerberos and LDAP are not used. Login needs a password | As for the critical libxml2 entry |
| mcp 1.29.0: [GHSA-84m7-p3x7-pcfv](https://github.com/advisories/GHSA-84m7-p3x7-pcfv), [GHSA-qx49-fqc8-xw99](https://github.com/advisories/GHSA-qx49-fqc8-xw99) and three medium | `worker` | 1.30.0, but Semgrep 1.190.0 requires 1.29.0 | TaintTrace starts no MCP server or client. The worker has no way to the internet | A future Semgrep could use it |
| wcmatch 8.5.2: two medium, slow patterns | `worker` | 11.2 and 13.0.0, not allowed by Semgrep | File names of an authorized project. A scan ends after 60 seconds | Slow scans are possible |
| Go library in `gosu`, 66 entries without a score | `postgres` | Newer Go | PostgreSQL starts as its own user, and `gosu` never runs. A test checks this | Low while that stays true |

The [5B review](phase-5b-review.md#critical-and-high-findings) names each high advisory. The 201 entries below "high" are counted and not judged one by one.

**Protections for all entries.** No published port except the website, no way to the internet, non-root users without added rights, read-only
roots, limits, separate passwords, and trusted fixture source only.

**Accepted by the maintainer on December 26, 2026** for restricted local use. The acceptance covers no public and no AWS deployment. Look
again when one of these happens:

- Debian publishes a correction, or a base image gets a new digest.
- A new critical or high entry appears. 5D should check this every week.
- Semgrep allows newer mcp or wcmatch versions.
- The containers get source from other people, a new network path or a real model.
- **Before any AWS work: every entry, without exception.**

### Would another base image help?

This is a study of published information. Nothing was downloaded, and nothing was changed.

| Option | Advantage | Problem | Opinion |
| --- | --- | --- | --- |
| Newer digest of the same images | No change to our files | No correction exists for Debian 13 today | Do it as soon as one appears |
| [Distroless](https://github.com/GoogleContainerTools/distroless) `python3-debian13` and `nodejs24-debian13` | Python 3.13 without shell and package manager. Entries for programs such as perl, util-linux, tar and apt should disappear | Also based on Debian 13, so glibc, sqlite3 and openssl entries stay. Semgrep, the health checks and our tests need checking without a shell | The best candidate for `api` and `web`. Decide before AWS |
| Alpine | Few packages | Another C library, musl. New lockfiles and complete tests are needed, and Semgrep would need its own check | Not now |
| PostgreSQL on Alpine | Fewer libraries | Another C library under the database | Not now. AWS may use a managed database instead |

A smaller base would remove unused programs. It would not remove the glibc entries. The real gain can only be measured by a scan, which
needs an approved download.

## Limits

- Tested on one computer, `linux/amd64` only. "Another device" was tested with this computer's own network address.
- A program on this computer can open the website, as with the native application. The startup token is the protection.
- The API and the worker share two networks and can reach each other. Both need the database. The scripted service can reach the API on
  their shared network, but has no session.
- Everyone who may use Docker on this computer can read the volume and the passwords. Docker rights are like administrator rights.
- Compose secrets are files in `.local/compose`, limited to your account. They are not encrypted.
- The network for the port uses the fixed range `172.31.253.0/29`. If a VPN uses it, Docker reports a conflict and nothing starts.
- The volume has no automatic backup. It should hold demonstration data only.
- The projects are fixed. Reviewing your own code in containers would need a new mount and a decision.

## Repeat the checks

The first command needs a free port 3000 and takes about three minutes. The second needs the running test project.

```powershell
.\.venv\Scripts\python.exe scripts/check_compose.py
.\.venv\Scripts\python.exe scripts/check_images.py images

. .\scripts\use-tools.ps1
.\.venv\Scripts\python.exe scripts/check_compose.py remove start  # the browser test needs a new project
cd frontend; npx.cmd playwright test --config playwright.compose.config.ts; cd ..
.\.venv\Scripts\python.exe scripts/check_compose.py remove
```

The Python tests on Linux use the test image from the [5B review](phase-5b-review.md#repeat-the-checks).

## Before 5D

The maintainer accepted 5C and approved the [5D GitHub checks](phase-5d-review.md).

## Maintainer acceptance

Akk manually tested the Docker Desktop scripted demonstration for case
`97e2975d-36e7-4a8f-91c8-42fe2cb0991d`. Docker storage was at `E:\Docker\DockerDesktopWSL`. The maintainer observed startup and healthy database, API, worker, scripted model and frontend services, startup-token authentication, and clear scripted-demo labels. A real Semgrep scan of the cross-file Java fixtures returned eight alerts. The maintainer observed evidence from `Orders.java` and `Keys.java`, exact citation validation, and a human decision recorded as **Retained**. The Compose stop and restart preserved the original findings, closed investigation and completed jobs.

The checkpoint reported 749 Python tests passed and two skipped on each of Windows and Linux, 17 Vitest tests passed, both browser suites passed, and 84 Compose security and integration checks passed. It also reported successful interrupted-worker recovery, the unknown-memory safeguard, disabled real inference in containers, zero Docker virtual-disk growth and CAD $0 additional spending. These are reported results.

The maintainer reviewed all six published 5C commits and accepted 5C for restricted local scripted demonstration use under the [risk register](#risk-register). The temporary vulnerability acceptance is limited to that use. [Checkpoint 5D](phase-5d-review.md) covers the next approved work on CI.

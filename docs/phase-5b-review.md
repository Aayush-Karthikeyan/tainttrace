# Checkpoint 5B: container images

**Status: accepted on December 26, 2026** for isolated local development. Three images are built, checked and tested on one computer.
[5C](phase-5c-review.md) starts them together. This page describes the state at the end of 5B.

## In simple English

- **Image and container.** An image is a packed, read-only folder with a program and everything it needs. A container is one
  running copy of it. Deleting a container does not change the image.
- **Dockerfile.** The recipe for an image. Each step is one line, so a reviewer can read how the image was made.
- **Base image and digest.** We start from an official image, for example Python on Debian. A name such as
  `python:3.13.18` can point to a different image tomorrow. A *digest* is a fingerprint of the exact content, so we always
  get the same one.
- **Layer.** Each step stores its file changes as a layer. A file that is deleted in a later step is still in the earlier
  layer. A secret must therefore never enter any step.
- **Build context.** The files that Docker may see during a build. Our list starts with "nothing" and then names the few
  allowed file types.
- **Multi-stage build.** The first stages hold tools such as pip and npm. The last stage copies only the results.
- **Non-root.** The programs run as user 10001, who owns almost nothing. A fault in the program can then do less harm.
- **Dependency hash.** A fingerprint for each package file. Installation stops if a downloaded file is not the expected one.
- **Two Python images.** The API answers the browser and needs no scanner. The worker needs Semgrep, which brings two packages
  with known advisories. Two images keep those packages away from the service that answers requests.
- **Data stays outside.** Images can be deleted and built again. Reviews cannot. PostgreSQL data will live in its own Docker
  volume in 5C, and never in an image.

## Architecture

```mermaid
flowchart TB
    subgraph Build["Build stages, thrown away"]
        Locks["Linux lockfiles<br>versions and SHA-256"] --> Py["api-packages and worker-packages<br>pip checks every hash"]
        Source["src/tainttrace"] --> Wheel["wheel"] --> Py
        Npm["package-lock.json"] --> Next["Next.js standalone build"]
    end
    Py --> Api["api image<br>54 packages, no Semgrep"]
    Py --> Worker["worker image<br>102 packages, Semgrep 1.190.0"]
    Next --> Web["web image<br>Node.js, no npm, no source"]
    Pg["Official postgres 17.12<br>unchanged"]
    Web -. "5C" .-> Api
    Api -. "5C" .-> Pg
    Worker -. "5C" .-> Pg
```

Solid arrows exist now. Dotted arrows are the connections that 5C will make.

| File | Purpose |
| --- | --- |
| `Dockerfile` | The `api` and `worker` images, and a `test` image that is never deployed |
| `frontend/Dockerfile` | The `web` image |
| `.dockerignore`, `frontend/.dockerignore` | The allowlists for the build context |
| `containers/requirements-*-linux.lock` | Hashed lockfiles for building, the API, the worker and the tests |
| `scripts/linux_locks.py` | Writes and checks the lockfiles |
| `scripts/check_images.py` | Inspects build contexts and finished images |
| `scripts/smoke_images.py` | Ran the images together once, isolated and with a scripted model. 5C replaced it with `scripts/check_compose.py` |
| `tests/test_containers.py` | 12 checks of these files that need no Docker |

## Base images

All three names were available for `linux/amd64` on December 26, 2026, come from the Docker Official Images program and carry a
build attestation. The digest names the multi-platform index.

| Image | Digest | Compressed |
| --- | --- | --- |
| `python:3.13.18-slim-trixie` | `sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f` | 43 MB |
| `node:24.24.0-trixie-slim` | `sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6` | 83 MB |
| `postgres:17.12-trixie` | `sha256:00bac32e99d4924150fa2a55aa5ae7ef0cea493b04f9484af55219ca20152a57` | 167 MB |

`postgres --version` in the last one answers `17.12 (Debian 17.12-1.pgdg13+1)`. A fixed digest also means that security updates
do not arrive alone. Somebody must change the digest on purpose, and rebuild.

## Results

| Image | Unpacked | Compressed | Base |
| --- | --- | --- | --- |
| `tainttrace-api:local` | 359 MB | 82 MB | Python |
| `tainttrace-worker:local` | 807 MB | 175 MB | Python |
| `tainttrace-web:local` | 413 MB | 103 MB | Node.js |

Build them one at a time from the repository root:

```powershell
docker build --target api -t tainttrace-api:local .
docker build --target worker -t tainttrace-worker:local .
docker build -t tainttrace-web:local frontend
```

### Linux lockfiles

`requirements-win.lock` is unchanged. It has versions and no hashes. The new files have both.

| Lockfile | Packages | Difference |
| --- | --- | --- |
| `build` | 1 | setuptools, to pack the application |
| `api` | 54 | No Semgrep, mcp, wcmatch or test tools |
| `worker` | 102 | The API packages plus Semgrep and its needs |
| `test` | 108 | The worker packages plus pytest and the SQLite checkpoint store |

- Every version equals the Windows lockfile. No application dependency was upgraded.
- Every entry is one binary wheel with one SHA-256 value. pip runs with `--require-hashes` and refuses source packages.
- All hashes were compared with the ones that PyPI publishes. No file is withdrawn.
- `pip check` runs inside both builds.

```powershell
.\.venv\Scripts\python.exe scripts/linux_locks.py --check   # compare with pyproject, Windows and PyPI
.\.venv\Scripts\python.exe scripts/linux_locks.py           # resolve again in the pinned base image
```

A hash proves that the file is the published one. It does not prove that the published package is harmless.

### Security checks

| Check | Result |
| --- | --- |
| Build context | 46 files with private names were planted in a temporary copy. Docker accepted none. The real contexts hold 51 and 25 files, all from the repository |
| User | 10001 in the API, worker and web images. The database test ran as the image's `postgres` user, 999 |
| Read-only root | All containers ran with it. Only `/tmp`, and the project's private data folder when a volume is mounted there, could be written |
| Rights | No capabilities, `no-new-privileges` on, memory and process limits set |
| Contents | No secret, `.env` file, Java source, database file, handbook, pip, pytest or Ruff. No npm or TypeScript in `web` |
| API without the scanner | It imports the application and all four migrations. Semgrep, mcp and wcmatch are absent |
| Secrets in layers | The startup token, the database passwords and the Windows user name were searched in every layer. No match |
| Stop signal | All containers stopped in under a second when idle. The worker and PostgreSQL ended with code 0. The API shuts down cleanly and then ends with 143, which is how Uvicorn reports the stop signal. Node.js also ends with 143 |
| Logs | Unbuffered. The token and the administrator password of the test did not appear |

These limits were given on the command line of each test. An image cannot enforce them. Compose must set them in 5C.

### Windows and Linux compared

The containerized Semgrep 1.190.0 scanned the Java fixtures. The normalized result is **identical** to the one saved on Windows:
the same finding, position, rule, message and scanned files. This is one rule and one small fixture, not a general proof.

### The images together

`scripts/smoke_images.py` starts PostgreSQL, the API, the worker and the website for about 20 seconds. They share one private
network without a route outside, and no port is published. A small scripted server replaces Ollama.

The run logs in through the website, scans the fixture, investigates the finding, stores the decision "retain" and compares the
case with its checkpoint. A missing session, a wrong token, a foreign Host and a foreign Origin were refused. The database
was new and temporary.

### Regression tests

| Suite | Windows | Linux container |
| --- | --- | --- |
| Python, 687 tests | 685 passed, 2 skipped | 685 passed, 2 skipped |
| Skipped | Two symlink tests. This Windows account cannot create links, and the junction test covers folders | The junction test and the Ctrl+Break test. Both features exist only on Windows |
| Ruff, format, `pip check`, both OpenAPI checks, TypeScript, ESLint | Passed | Not repeated |
| Vitest | 11 passed | Not repeated |
| Production build, Playwright in Edge | Passed, 1 workflow | Not repeated |

The symlink tests ran for the first time, on Linux, and passed. No real model was started.

### Changes for Linux

- `next.config.ts` asks for the standalone output only during an image build. The Windows workflow keeps `next start`.
- `cluster.py` knows the Debian folder of the PostgreSQL programs, limits password files to their owner and opens no Unix
  socket. Windows behaviour is unchanged.
- The permission test checks Unix modes on Linux and `icacls` on Windows.

## Vulnerability scan

[OSV-Scanner 2.8.1](https://github.com/google/osv-scanner) read every image on December 26, 2026. It is free, and its file
matched the publisher's checksum. It sends package names and versions to osv.dev, and no source code. The full lists stay
private in `.local/checkpoint-5b`, because they are long and soon outdated.

| Image | Critical | High | Other | Fix available for Debian 13 |
| --- | --- | --- | --- | --- |
| `api` | 3 | 29 | 87 | None |
| `web` | 3 | 29 | 87 | None. The same Debian packages as `api` |
| `worker` | 3 | 31 | 92 | None for Debian. The mcp and wcmatch entries are explained below |
| `postgres` | 5 | 49 | 196 | None for Debian. 66 entries concern one helper program |

The scanner reads npm packages badly in a standalone build, so `package-lock.json` was scanned directly: 386 packages, no
advisory. The Python packages have no advisory except mcp and wcmatch. The 5A review checked CPython, Node.js and PostgreSQL
themselves.

**No image is free of findings.** Debian has not released a corrected package for any of the 184 Debian entries, so rebuilding
today changes nothing. Severity is the general score of the advisory and does not consider TaintTrace.

### Critical and high findings

"All" means the four images. Fixed versions are from newer Debian or upstream releases, not from Debian 13.

| Package | Images | Critical and high advisories | Fixed elsewhere | Can TaintTrace reach it? |
| --- | --- | --- | --- | --- |
| glibc | All | CVE-2019-1010022 (9.8), CVE-2019-1010023, CVE-2019-9192, CVE-2018-20796, CVE-2026-146838, CVE-2026-146837 | 2.43-10 for CVE-2026-146838 | Every program uses this library. Debian calls the first four unimportant. The other two need an unusual character set or a hostile `LANG` value. Neither comes from a visitor or from source code |
| perl | All | CVE-2026-151128 (9.8), CVE-2026-151129 (9.1), CVE-2026-9538, CVE-2026-82560, CVE-2026-148636 | 5.42.3-1 for CVE-2026-9538 | Part of Debian. TaintTrace runs no Perl program. The module of the two critical entries, `Module::Load`, is not even present in the API image |
| sqlite3 | All | CVE-2026-119373, -119374, -119379, -119586, -154739, -154740, -159452, CVE-2025-70873 | 3.54.1-1 and 3.55.0-1. None for two | Python loads the library. The worker uses it for one small lock file of its own. The faults need full-text search, sessions, the shell or ZIP functions, which are not used |
| util-linux | All | CVE-2026-76642, -78408, -78410, -78409 | 2.42.4-1 | Mount and namespace commands for administrators. Not started, and the containers have no rights to mount |
| acl, attr | All | CVE-2026-54369, -54370, -54371 | acl 2.4.0-1, attr 2.6.0-1 | Command-line and path functions. Not used |
| gcc-14 | All | CVE-2026-95619, CVE-2026-102010 | 14.4.0-3 | The C++ runtime library. It needs unusual calls in a C++ program. **Not proven** for every binary package |
| ncurses | All | CVE-2025-69720 | 6.6 | The `infocmp` command. Not started |
| openssl | All | CVE-2026-120664 | None listed | Checking a hostile certificate. No TaintTrace container makes a TLS connection in normal use |
| pam | All | CVE-2025-8941, CVE-2026-137898 | None listed | Login modules. Nobody logs in to a container |
| libxml2 | postgres | CVE-2026-6653 (9.8), CVE-2026-74860, -86138, -86140, -86142, -86143, -86144, -11979 | 2.15.4 | Only through XML functions in SQL. TaintTrace uses none |
| krb5 | postgres | CVE-2026-137717, -144713, -144714, -144715, -107778, CVE-2024-26461, CVE-2018-5709 | 1.22.3-1 for some | Kerberos login. TaintTrace allows only password login |
| cyrus-sasl2, openldap | postgres | CVE-2026-129483 (9.3), CVE-2026-107161, CVE-2017-17740, CVE-2015-3276 | cyrus-sasl2 2.1.28+dfsg1-12 for one | LDAP login. Not configured |
| gnupg2, libgcrypt20, icu | postgres | CVE-2026-24882, CVE-2018-6829, CVE-2026-137326 | gnupg2 2.4.9-4 | Not started, or a text converter that is not used. The database uses the built-in locale |
| mcp 1.29.0 | worker | GHSA-84m7-p3x7-pcfv, GHSA-qx49-fqc8-xw99, and three medium ones | 1.30.0 | [Accepted in 5A](phase-5a-review.md#accepted-risks). Semgrep 1.190.0 requires this version |
| wcmatch 8.5.2 | worker | Two medium: GHSA-53pm-wgxf-c6qf, GHSA-5fhc-4v76-7q52 | 11.2 and 13.0.0 | [Accepted in 5A](phase-5a-review.md#accepted-risks), for the same reason |
| Go library in `gosu` 1.20.0 | postgres | 65 entries such as GO-2026-6809, and GO-2026-5024. The database gives no score | Go 1.26.12 | `gosu` changes the user when the container starts as root. We start as `postgres`, so it does not run |

The medium and low entries are in the same packages and in apt, bzip2, coreutils, dash, diffutils, dpkg, shadow, systemd and tar,
and for PostgreSQL also in gnutls28, less, libxslt, llvm and p11-kit. They were counted and not judged one by one.

"Not reached" is a reading of our code and configuration. It is not a proof.

### Proposed risk acceptance

**Decided on December 26, 2026:** accepted for restricted local use only. It covers no public and no AWS deployment. The current list is
the [risk register](phase-5c-review.md#risk-register) of 5C.

The proposal was to accept these findings **for local use only**, for these reasons: no fix exists for
Debian 13, the containers have no added rights and a read-only root, and no port is published.

- Scan again before 5C is accepted, before every new digest, and weekly once 5D has the workflow.
- Take a new base digest as soon as Debian publishes a correction. The images need no other change.
- Review everything again before AWS. That includes mcp and wcmatch.
- Compose must start PostgreSQL as `postgres`, so that `gosu` stays unused.

Nothing is suppressed or hidden in the scanner. A passed build or scan does not mean "ready for production".

## Resources

| | Plan | Measured |
| --- | --- | --- |
| Download | 550 MB, revised to 630 MB before the start | **About 820 MB**, calculated from published file sizes: base images 294, npm 213, Python 248, scanner 64 |
| Docker storage on `E:` | 3 to 5 GB, with 5C | **The disk file grew by 8.7 GB**, from 1.8 to 10.5 GB. Docker reports 3.2 GB of images and 4.8 GB of build cache, which partly overlap |
| Lowest free memory | | 9.1 GB of 31 GB, with short peaks of 94% processor load |
| Temperature | | Not measurable. The Windows sensor always answers 10.1 °C |
| Cost | CAD $0 | CAD $0 |

**Both estimates were too low.** The npm build packages were underestimated, and the test image downloads the worker packages a
second time. The disk file also holds build cache and the space of deleted test databases. Docker reuses that space, but the
file does not shrink alone. Docker Desktop and WSL settings were not changed.

## Limits

- The images were tested for minutes, on one computer, on `linux/amd64` only.
- The base images hold more Debian packages than TaintTrace needs. A smaller base could be studied later.
- The images are local. They are not published, signed or built twice to compare the results byte for byte.
- pip and npm check hashes. The Debian packages come with the base image and are covered by its digest.
- Semgrep and the packages in the worker still trust the source folder that the maintainer authorizes.

## Required in 5C

These were the acceptance criteria for the next checkpoint. The [5C review](phase-5c-review.md#verification) has the results.

- **Unknown available memory must prevent real model inference in containers.** Today `free_memory()` returns "unknown" on Linux
  and the application accepts that.
- The 16 GB threshold is not lowered.
- Only the website publishes a port, and only on `127.0.0.1`. PostgreSQL, the API and the worker stay private.
- Docker uses a new database volume of its own. The Windows cluster is never mounted.
- Ollama stays outside Docker and is not opened to the network.
- Login, Host, Origin and header checks and the deterministic guards stay as they are.
- Compose sets the read-only root, the dropped rights, the users, the limits and the init process.

**Deferred by 5B, not passed at that time:** containers with separate networks, a published port, health checks and start order, recovery after a
stop during a job, stored data after a restart, and any contact with Ollama. Inside its own container the website listens
only on `127.0.0.1`, so it cannot be reached from outside until 5C.

## Repeat the checks

Docker Desktop must run. The commands use no model and no private data.

```powershell
.\.venv\Scripts\python.exe scripts/check_images.py context
.\.venv\Scripts\python.exe scripts/check_images.py images
.\.venv\Scripts\python.exe scripts/check_compose.py
```

For the Python tests on Linux, build the test image and mount only what the tests read:

```powershell
docker build --target test -t tainttrace-test:local .
$paths = '.github','src','tests','docs/api','scripts','containers','pyproject.toml','requirements-win.lock','Dockerfile','.dockerignore','compose.yaml',
  'frontend/src','frontend/next.config.ts','frontend/Dockerfile','frontend/.dockerignore'
$mounts = $paths | ForEach-Object { '--mount'; "type=bind,source=$PWD/$_,target=/work/$_,readonly" }
docker run --rm --init --network none --read-only --cap-drop ALL --security-opt no-new-privileges -v /tmp @mounts tainttrace-test:local
```

The image brings the package metadata of TaintTrace itself. Build it again after a change of the version in `pyproject.toml`.

To remove only these images: `docker image rm tainttrace-api:local tainttrace-worker:local tainttrace-web:local tainttrace-test:local`.
Do not use `docker system prune`. It also deletes things of other projects.

# Windows setup

TaintTrace uses CPython 3.13, Node.js 24.24.0 or a newer Node 24 release, and PostgreSQL 17 tools. It is tested with CPython 3.13.7, Node.js 24.24.0 and PostgreSQL 17.12. Use PostgreSQL 17.12 or a newer 17 release, because earlier ones have known security faults. [Security review](phase-5a-review.md)

The [configuration reference](configuration.md) lists defaults, supported overrides, secret files and service log events.

## Choose the program folders

PostgreSQL and Node.js can live in folders of their own, beside other installations. TaintTrace then uses these folders and leaves the others alone. Download the [PostgreSQL archive](https://www.enterprisedb.com/download-postgresql-binaries) and the [Node.js ZIP archive](https://nodejs.org/dist/latest-v24.x/), compare each file with the publisher's SHA-256 checksum, and unpack them. Then create `.local/app/tools.json`:

```json
{
  "TAINTTRACE_PG_BIN": "D:/tainttrace-tools/postgresql-17.12-4/pgsql/bin",
  "TAINTTRACE_NODE_BIN": "D:/tainttrace-tools/node-v24.24.0-win-x64"
}
```

- The file stays on this computer and is read in every new terminal. Run TaintTrace commands from the repository folder.
- An environment variable with the same name wins for that terminal.
- Without the file, TaintTrace uses `C:/Program Files/PostgreSQL/17` and the Node.js on `PATH`.
- A wrong folder is an error. TaintTrace does not switch to another version silently.

The launcher finds both programs itself. Before you type `npm.cmd` commands by hand, run this in the same terminal. The dot at the start matters:

```powershell
. .\scripts\use-tools.ps1
```

## Install once

Open PowerShell in the TaintTrace repository. If the pinned environments already exist, start with the checks below.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-win.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e .
npm.cmd --prefix frontend ci --ignore-scripts --strict-peer-deps
```

`requirements-win.lock` pins exact versions. It holds no package hashes, so pip does not compare the packages with recorded checksums. The [Linux lockfiles](phase-5b-review.md#linux-lockfiles) for the container images do hold hashes.

Create `.local/app/projects.json` with the project's authorized source roots. For practice, use only the checked-in Java fixtures. The configuration stays local.

```json
{
  "projects": {
    "demo": {
      "label": "Local Java fixtures",
      "path": "D:/tainttrace/tests/fixtures/java"
    }
  }
}
```

## Run from one terminal

```powershell
.\scripts\local.ps1 check
.\scripts\local.ps1 start -Initialize
```

Use the `-Initialize` flag on the first launch only. For later runs, use `.\scripts\local.ps1 start`. You can also run `.\.venv\Scripts\python.exe -B scripts/local.py start` directly from PowerShell if scripts are restricted.

1. Open `http://127.0.0.1:3000` in Edge.
2. Paste the startup token from `.local/app/startup-token.txt` into the login form. The token is regenerated each time FastAPI starts.
3. Select the fixture project and scan. Open an investigation and inspect the source before entering a reviewer decision.
4. Press Ctrl+C in the launcher terminal to stop. If the worker has an active job, let it finish. A job interrupted after the shutdown timeout is recovered by the existing lease and checkpoint rules.

Run `.\scripts\local.ps1 status` in another terminal to see the private database status and the two application ports. Use System status in the browser to check the worker's database connection and model readiness. The Ollama process is managed separately. The automatic tests use scripted responses.

## What the launcher does

| Command | Behavior |
| --- | --- |
| `check` | Checks the project environment, installed Node and PostgreSQL tools, Semgrep, Next.js, and the authorized project configuration. |
| `start` | Refuses occupied application ports. Reuses a current production build, starts the named private cluster if needed, applies migrations, and starts FastAPI, the worker, and Next.js on loopback. |
| `start -Initialize` | Also permits creating the named private cluster if it does not exist. It keeps existing data. |
| `start -Rebuild` | Forces a production build. Normal startup rebuilds when the build is missing or a frontend input is newer. |
| `status` | Reports the named private cluster and whether a loopback listener is present. A listener alone does not establish service identity or health. |
| Ctrl+C | Closes the launcher's private shutdown pipes in reverse order. Only the children started by this launcher receive the shutdown request. PostgreSQL is stopped if this launcher started it. |

The launcher installs nothing. If a port is in use, identify the existing listener in the terminal that started it. The private PostgreSQL cluster uses `.local/postgres` and port 54329. It is distinct from your personal PostgreSQL service. `.\.venv\Scripts\python.exe -m tainttrace db status` shows which PostgreSQL programs and version are in use. The [manual walkthrough](frontend-walkthrough.md#start-the-four-local-processes) keeps all four process commands visible.

When TaintTrace creates its private Windows database folder, the folder must belong to the current account, SYSTEM or Administrators. TaintTrace installs a protected access list for those three SIDs before creating password and database files. Those files inherit the private access list. If setup reports an unauthorized owner, check that the folder is the intended private location and use a correctly owned empty directory for a new installation. Keep any existing database intact. [Windows ACL review](phase-5d-review.md#third-hosted-runs-and-checkpoint-5d3)

## Verify a clean application setup

The Edge integration test creates a fresh temporary configuration and PostgreSQL cluster, runs the same database preparation and managed-process helpers, and serves a separate production build from the ignored .next-e2e directory on test-only loopback ports 13000 and 18000. It uses the installed Edge and authorized Java fixtures, including a cross-file case. The worker checks a scripted model during the tests.

```powershell
npm.cmd --prefix frontend run test:e2e
```

## Container demonstration

**Real reviews use the Windows application above.** The containers are a demonstration. A fixed rule writes every recommendation, and no AI
model runs. The rest is the same: scan, evidence, citation checks, guard and your decision. It has a database of its own and never opens
the private Windows one.

You need Docker Desktop with Linux containers (Docker 28 or later), about 10 GB of free disk space, and about 650 MB of downloads for the first build.

```powershell
.\scripts\compose.ps1 build     # once, and after a code change
.\scripts\compose.ps1 check     # changes nothing
.\scripts\compose.ps1 start     # takes about 20 seconds
```

The Compose examples above use **PowerShell**. From the repository root, use the command for your shell to run the read-only preflight.

| Shell | Command |
| --- | --- |
| PowerShell | `.\scripts\compose.ps1 check` |
| CMD | `powershell.exe -NoProfile -File scripts\compose.ps1 check` |
| Git Bash | `"/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe" -NoProfile -File scripts/compose.ps1 check` |

If preflight finds the pinned PostgreSQL digest locally and says its tag is missing, apply the tag in the same shell and then run preflight again.

```text
docker tag postgres@sha256:00bac32e99d4924150fa2a55aa5ae7ef0cea493b04f9484af55219ca20152a57 postgres:17.12-trixie
```

If the pinned digest is missing, the preflight prints the exact download command for that digest. If an application image is missing, it prints the build command for that service. See the [5D review](phase-5d-review.md#look-up-the-first-hosted-runs) for the equivalent hosted checks and their results page.

1. Open `http://127.0.0.1:3000`. Every page says "Scripted demonstration".
2. Paste the token from `.local/compose/startup-token.txt`. It is never printed, and each start makes a new one.
3. Choose a project, scan it, open an investigation and record a decision.

```powershell
.\scripts\compose.ps1 status    # health of each service
.\scripts\compose.ps1 logs api  # or db, migrate, scripted-model, worker, web, door
.\scripts\compose.ps1 restart
.\scripts\compose.ps1 stop      # your demonstration records stay
```

If port 3000 is in use, `start` says so and changes nothing. Stop the Windows application in its own terminal first.

**Delete the demonstration data.** This is the only way to lose its records, and nothing can bring them back. Stop first, then delete the volume and the passwords together:

```powershell
.\scripts\compose.ps1 stop
docker volume rm tainttrace_database
Remove-Item -Recurse .local\compose
```

Never use `docker system prune`. It also deletes things of other projects. The [5C review](phase-5c-review.md) explains networks, limits and
risks, and the [5B review](phase-5b-review.md) explains the images.

### Optional metrics and dashboards

> **Not ready to use.** The Prometheus and Grafana images wait for the maintainer's decision on the
> [image review](phase-6b-security-review.md), and `observe-start` refuses until then. `observe-enable` and `observe-disable` work. They use
> only the images of the normal demonstration.

The commands work on a second scripted demonstration, `tainttrace-observe`. It has its own database, passwords and containers, and never
touches the other one. Stop the normal demonstration first, because both use port 3000. Port 3001 must be free too. Choose a private folder
that no program synchronizes:

```powershell
$env:TAINTTRACE_OBSERVABILITY_HOME = Join-Path $env:LOCALAPPDATA 'TaintTrace'
.\scripts\compose.ps1 observe-enable        # the demonstration, now with metrics listeners
.\scripts\compose.ps1 observe-start         # Prometheus, Grafana and the relay
.\scripts\compose.ps1 observe-logs grafana  # or prometheus, grafana-door, api, worker
.\scripts\compose.ps1 observe-stop          # only the three monitoring services
.\scripts\compose.ps1 observe-disable       # everything, the records stay
```

- **Sign in.** Open `http://127.0.0.1:3001` with the user `admin`. The password is in `tainttrace-observe\metrics-secrets\grafana` below
  your private folder. It is never printed.
- **The application does not depend on it.** Starting or stopping the three monitoring services leaves the application containers running.
- **Addresses.** The overlay uses the Docker networks 172.30.241.0 to 172.30.247.7. If Docker reports an overlap, another Docker network
  uses one of them, and nothing is started.
- **A listener that does not start** is reported as `metrics_unavailable` in the log of the API or the worker. The application keeps working.

The [alert rules](phase-6-plan.md#rules-and-fault-tests) and the open live exercises are in the plan.

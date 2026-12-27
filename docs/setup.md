# Windows setup

TaintTrace uses CPython 3.13, Node.js 24.13.1 or a newer Node 24 release, and PostgreSQL 17 tools. Use the locked versions in the project. The security review found that PostgreSQL 17.9 is behind the supported 17.12 release. It also found that Node.js 24.13.1 is behind the 24.24.0 security release. For a fresh setup, choose the patched PostgreSQL 17 and Node.js 24 releases. TaintTrace itself has been tested with PostgreSQL 17.9 and Node.js 24.13.1. [Security review](phase-5a-review.md)

## Install once

Open PowerShell in the TaintTrace repository. If the pinned environments already exist, start with the checks below.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-win.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e .
npm.cmd --prefix frontend ci --ignore-scripts --strict-peer-deps
```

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

The launcher installs nothing. If a port is in use, identify the existing listener in the terminal that started it. The private PostgreSQL cluster uses `.local/postgres` and port 54329. It is distinct from your personal PostgreSQL service. The [manual walkthrough](frontend-walkthrough.md#start-the-four-local-processes) keeps all four process commands visible.

## Verify a clean application setup

The Edge integration test creates a fresh temporary configuration and PostgreSQL cluster, runs the same database preparation and managed-process helpers, and serves a separate production build from the ignored .next-e2e directory on test-only loopback ports 13000 and 18000. It uses the installed Edge and authorized Java fixtures, including a cross-file case. The worker checks a scripted model during the tests.

```powershell
npm.cmd --prefix frontend run test:e2e
```

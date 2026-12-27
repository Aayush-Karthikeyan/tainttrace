# Use the TaintTrace web application

Use the [one-terminal launcher](setup.md) for normal use. The manual sequence below remains available for troubleshooting and learning.

## Start the four local processes

Use PowerShell in the TaintTrace repository. Install the Python environment from the [README](../README.md) first. This application uses its private PostgreSQL cluster at `127.0.0.1:54329`.

1. In the first terminal, start and migrate the private cluster. Run `db init` once if the private cluster does not exist.

   ```powershell
   .\.venv\Scripts\python.exe -m tainttrace db start
   .\.venv\Scripts\python.exe -m tainttrace db migrate
   .\.venv\Scripts\python.exe -m tainttrace db status
   ```

2. Configure an authorized Java source directory in `.local/app/projects.json`. For a fixture-only walkthrough, use the existing Java fixtures.

   ```json
   {
     "projects": {
       "demo": { "label": "Local Java fixtures", "path": "D:/tainttrace/tests/fixtures/java" }
     }
   }
   ```

3. Start FastAPI in the second terminal. Leave it open. It writes a fresh startup token to `.local/app/startup-token.txt`.

   ```powershell
   .\.venv\Scripts\python.exe -m tainttrace app serve
   ```

4. Start the worker in a third terminal. For a manual investigation with the installed GPT-OSS model, run the existing local Ollama server. The system status page shows model readiness and waiting jobs.

   ```powershell
   .\.venv\Scripts\python.exe -m tainttrace app worker
   ```

5. In a fourth terminal, use the locked npm dependencies and start the production build. The first line selects the project's Node.js from the [tool settings](setup.md#choose-the-program-folders). Skip it if Node.js 24.24.0 or a newer Node 24 is already on your `PATH`.

   ```powershell
   . .\scripts\use-tools.ps1
   Set-Location frontend
   $env:NEXT_TELEMETRY_DISABLED = '1'
   npm.cmd ci --ignore-scripts --strict-peer-deps
   npm.cmd run build
   npm.cmd run start
   ```

Open `http://127.0.0.1:3000` in Edge. Use that same hostname when returning to the app. The frontend scripts disable Next.js telemetry.

## Work through an investigation

1. Open `.local/app/startup-token.txt` and paste the token on the sign-in page.
2. Select the configured project and press **Scan project**. The tracked job updates while queued, running, or waiting. A saved Semgrep report can also be imported as JSON up to 2 MiB.
3. Open a scanner alert and start its investigation. The case URL can be reopened after a refresh. Filters and search apply to one page and scan groups identify the report that produced the alerts.
4. Read the reported location and every missing-evidence warning. Use the evidence selector to switch between the reported method and any helpers. The code viewer uses original line numbers and shows unusual controls as Unicode codes.
5. Read the model recommendation and the deterministic guard as separate results. The quote links move keyboard focus to the cited source line. Passing evidence checks supports the recommendation. The reviewer still owns the conclusion.
6. Choose retain, dismiss, or defer and explain why. Dismissal requires confirmation. Your optional reviewer label is recorded as supplied. The history shows the reason and outcome.
7. Stop and restart FastAPI. Sign in again with the new token while keeping the same case URL. The history comes from PostgreSQL.

## Stop the application

Press Ctrl+C in the frontend and FastAPI terminals. Press Ctrl+C in the worker terminal and wait for its current job to finish. Then run this from the repository root.

```powershell
.\.venv\Scripts\python.exe -m tainttrace db stop
```

## Read the implementation

- **Next.js App Router.** Folders under `frontend/src/app` define pages and server endpoints. The bracketed folder in the investigation route supplies a case ID. The root layout provides the shell.
- **Server and client components.** The server sends a layout and identifiers. React client components handle the login form, filters, polling, keyboard interactions, and decisions. The sensitive API data is fetched on demand after login.
- **TypeScript.** Strict types tell contributors which fields can be missing. Regenerate the API types from FastAPI's OpenAPI document whenever the backend contract changes.
- **Tailwind CSS.** Small utility classes compose the layout. `globals.css` defines shared typography, colors, focus treatment, panels, tables, and the code viewer.
- **Same-origin proxy.** The browser uses the Next.js address for page requests and API calls. A route handler forwards approved requests to FastAPI on loopback. FastAPI still authorizes sessions and writes.
- **Session cookie.** After the startup token is exchanged, Edge sends the HttpOnly cookie automatically. The login form clears the token after exchange. FastAPI stores session state in process memory, so restarting it ends active sessions.
- **Polling.** A page asks for an update about every three seconds while work is active. Requests run one at a time and are cancelled when you leave the page. Repeated connection failures lengthen the interval.
- **Accessibility.** Semantic forms, headings and tables support keyboard navigation. Focus, text labels and reduced-motion support complement the visual design. Automated axe checks cover the tested pages and dialog. Playwright also exercises keyboard entry, focus and dismissal confirmation.

## Run the checks

Run the backend checks from the repository root, then change to `frontend` for the frontend checks. The browser suite builds into the ignored .next-e2e directory and uses ports 13000 and 18000. Use the launcher to rebuild the regular production app after stopping its existing frontend process. Edge is already installed and the test does not download another browser.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs
.\.venv\Scripts\ruff.exe check src tests frontend/tests/e2e/services.py
.\.venv\Scripts\ruff.exe format --check src tests frontend/tests/e2e/services.py
.\.venv\Scripts\python.exe -m pip check

. .\scripts\use-tools.ps1
Set-Location frontend
$env:NEXT_TELEMETRY_DISABLED = '1'
npm.cmd audit --audit-level=low
npm.cmd run check:api
npm.cmd run check:types
npm.cmd run lint
npm.cmd test
npm.cmd run build
npm.cmd run test:e2e
```

Vitest runs the decision, polling and evidence component tests. Playwright starts the real production Next.js app, FastAPI, a fresh local PostgreSQL cluster and a worker with scripted model responses. The launcher is explicit test code, uses temporary Java fixtures, and cleans up the processes and database. It does not start real inference. Sanitized browser screenshots are saved in `frontend/test-results/`.

To update the contract, run these commands from the root.

```powershell
.\.venv\Scripts\python.exe -m tainttrace app openapi --out docs/api/openapi.json
npm.cmd --prefix frontend run generate:api
```

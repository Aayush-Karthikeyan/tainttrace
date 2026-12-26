# API walkthrough

**Written for:** the maintainer, running the local API on Windows. It matches Checkpoint 4C.1.

This walkthrough starts the private database, the API and the worker, makes authenticated calls, and checks that the
history survives a restart. It uses a small demo folder that has no alerts, so no model runs here. The full review
path needs an alert and a model reply. The scripted test in `tests/test_app_api.py` runs that path over HTTP, as
described in [step 9](#9-review-a-case).

## The words

- **API.** The part of a program that other programs call over HTTP. Here, the API is the set of web addresses that the
  future Next.js page will use.
- **REST.** A style for APIs. Each address names a thing, such as a project or an investigation, and the HTTP method says
  what to do with it.
- **HTTP methods.** `GET` reads, `POST` creates or starts something, `PUT` and `DELETE` would replace or remove a record.
  TaintTrace never allows `PUT` or `DELETE` on stored records, so those return 405.
- **Status codes.** A short number that says what happened. `200` is success, `202` means the work was accepted and
  will run later, `401` means no valid session, `403` means a rule was broken such as a wrong header, `404` means not
  found, `409` means a conflict with the current state, `413` means too large, `415` means the wrong content type,
  `422` means the input did not match the schema, `500` means an unexpected failure, and `503` means the database or the
  project folder is not available.
- **Pydantic.** A library that checks each request and response against a schema, which is a written description of its
  fields and types. A wrong field is refused before any code runs.
- **Session cookie.** After you log in, the server gives your browser a small cookie. The cookie is HttpOnly, so page
  scripts cannot read it, and SameSite=Strict, so other websites cannot send it. It expires after 8 hours. A restart
  of the API ends every session.
- **Startup token.** A random secret written to a local file when `serve` starts. You use it once, to log in.
- **Worker and queue.** Long work, such as a scan or an investigation, is written to a queue table. A separate worker
  process takes the work from the queue, so the API always answers quickly.
- **Lease.** A worker that takes a job holds a 60-second lease. It renews the lease while it works. If it dies, the lease
  runs out and another worker can take the job.
- **Transaction.** A group of database changes that happen together or not at all. Claiming a job is one transaction, so
  two workers cannot take the same job.
- **Idempotency.** Doing the same request twice has the same result as doing it once. Asking to scan a project twice
  returns the same job the second time.
- **Crash recovery.** When a process stops in the middle, the next run continues from the last saved step. A saved model
  reply is reused and is never asked for again.

## The routes

Every address starts with `http://127.0.0.1:8000/api/v1`. All routes except the first need the session cookie. Every
`POST` also needs the header `X-TaintTrace-Request: 1`.

| Route | What it does |
| --- | --- |
| `POST /session` | Exchanges the startup token for a session cookie |
| `GET /projects` | Lists the projects from your local file, without their folders |
| `POST /projects/{key}/scans` | Queues a scan |
| `POST /projects/{key}/imports` | Queues a Semgrep JSON report of at most 2 MiB |
| `GET /projects/{key}/jobs` | Lists the jobs of a project, newest first |
| `GET /findings?project={key}` | Lists the alerts of a project |
| `POST /findings/{finding_id}/investigations` | Queues an investigation, or continues the open one |
| `GET /investigations/{investigation_id}` | Shows a case |
| `POST /investigations/{investigation_id}/reviews` | Records a person's decision |
| `GET /jobs/{job_id}` | Shows one job |
| `GET /health` | Shows the state of the database, the model and the queue |

The [OpenAPI description](api/openapi.json) lists every field and every answer.

## Before you start

Open a PowerShell window in the project folder `D:\tainttrace`. Use the environment from `requirements-win.lock`, with the
`api` and `database` extras installed. Only the private cluster in `.local\postgres` is used here. Your installed
PostgreSQL service is never started or changed.

## 1. Start the private database

```powershell
.\.venv\Scripts\python.exe -m tainttrace db start
.\.venv\Scripts\python.exe -m tainttrace db migrate
.\.venv\Scripts\python.exe -m tainttrace db status
```

Expected: the server runs on `127.0.0.1:54329`, and `db migrate` says the tables are up to date. `db status` lists the
tables, including `jobs`. Run `db migrate` again after any update.

## 2. Create the local projects file

The file is `.local\app\projects.json`. Git ignores it, so put your real folder here. Replace the path with a folder that
holds Java source files.

```json
{
  "projects": {
    "demo": { "label": "Demo project", "path": "C:/Users/you/demo-java/src" }
  }
}
```

The path must be absolute. The name must be lowercase letters and digits. The API never accepts a path from a request.

## 3. Start the API

In the first window:

```powershell
.\.venv\Scripts\python.exe -m tainttrace app serve
```

Expected: the server prints `API on http://127.0.0.1:8000` and the location of the token file. It listens on loopback only.
Leave this window open.

## 4. Start the worker

In a second window, in the same folder:

```powershell
.\.venv\Scripts\python.exe -m tainttrace app worker
```

Expected: the worker waits quietly. When a job runs, it prints one line with the job's first eight characters and its
outcome, such as `scan 5192add2: done`. Stop either process with Ctrl+C. The worker finishes its current job first, which
can take minutes when the model is answering. Press Ctrl+C again to stop it at once.

## 5. Read the token and log in

In a third window:

```powershell
$token = (Get-Content .local\app\startup-token.txt -Raw).Trim()
$body = Join-Path $env:TEMP "tt-session.json"
[IO.File]::WriteAllText($body, ('{"token":"' + $token + '"}'), (New-Object Text.UTF8Encoding $false))
curl.exe -s -c "$env:TEMP\tt-cookies.txt" -H "X-TaintTrace-Request: 1" -H "Content-Type: application/json" --data-binary "@$body" http://127.0.0.1:8000/api/v1/session
Remove-Item $body
```

The body is written to a temporary file so that PowerShell does not change the quotes. The file is deleted after the call.

Expected: `{"expires_in":28800}`, and the cookie is written to the cookie file. The custom header is a simple protection
against forged requests from other pages. The next calls use the saved cookie with `-b`.

Check that the server refuses calls without a session:

```powershell
curl.exe -s -w " %{http_code}" http://127.0.0.1:8000/api/v1/health
```

Expected: `{"error":{"code":"session_required",...}} 401`. Then check the health with the cookie:

```powershell
curl.exe -s -b "$env:TEMP\tt-cookies.txt" http://127.0.0.1:8000/api/v1/health
```

Expected: `"database":"ok"`. The `model` field says `checking` at first and then `model_server_unavailable`, because
Ollama is not running. That is expected here.

## 6. Queue a scan

```powershell
curl.exe -s -b "$env:TEMP\tt-cookies.txt" -H "X-TaintTrace-Request: 1" -X POST http://127.0.0.1:8000/api/v1/projects/demo/scans
```

Expected: status `202` and `"created":true`, with a job in state `queued`. Send the same command again. The answer is
`200`, `"created":false`, and the same job ID. That is idempotency. Within about ten seconds the worker window prints
`done`.

While this scan is active, an import of the same project is refused with `409 project_busy`. Nothing is queued, so send
the import again later.

Check the job:

```powershell
curl.exe -s -b "$env:TEMP\tt-cookies.txt" http://127.0.0.1:8000/api/v1/jobs/<job-id>
```

Replace `<job-id>` with the ID from the answer.

## 7. List the findings

```powershell
curl.exe -s -b "$env:TEMP\tt-cookies.txt" "http://127.0.0.1:8000/api/v1/findings?project=demo"
```

Expected: an empty `items` list for the demo folder, because it has no alerts. A project with alerts lists each one with
its identifier. Pages hold at most 100 items. Use `limit` and the returned `next_cursor` to move through them.

## 8. Queue an investigation

When a finding exists, queue its investigation with its ID:

```powershell
curl.exe -s -b "$env:TEMP\tt-cookies.txt" -H "X-TaintTrace-Request: 1" -X POST http://127.0.0.1:8000/api/v1/findings/<finding-id>/investigations
```

Expected: status `202`. The job holds the investigation ID from the start. You can read the job and the investigation
before the worker runs. Asking again while the case is open returns `200` with the same investigation, so nothing is asked
twice. If you edited the project after the scan, the job fails with `source_changed`: scan again and use the new finding.
A real investigation needs `gpt-oss:20b` running in Ollama, which takes minutes on this laptop.
This walkthrough does not start it.

## 9. Review a case

Once an investigation is `awaiting_review`, read it to get its `revision`:

```powershell
curl.exe -s -b "$env:TEMP\tt-cookies.txt" http://127.0.0.1:8000/api/v1/investigations/<investigation-id>
```

Then send one decision. The rationale is required and must not be empty:

```powershell
$body = Join-Path $env:TEMP "tt-review.json"
[IO.File]::WriteAllText($body, '{"request_id":"decision-1","revision":0,"action":"defer","rationale":"Checked the quoted lines. Needs a second look."}', (New-Object Text.UTF8Encoding $false))
curl.exe -s -b "$env:TEMP\tt-cookies.txt" -H "X-TaintTrace-Request: 1" -H "Content-Type: application/json" --data-binary "@$body" -X POST http://127.0.0.1:8000/api/v1/investigations/<investigation-id>/reviews
Remove-Item $body
```

Expected: `200` and one new entry in `history`. Sending the same `request_id` and body again returns the same answer and
adds nothing. Sending the same `request_id` with a different body returns `409`. A stale `revision` returns `409`, and a
changed source file returns `409 source_changed`.

Because a real model reply takes minutes, this walkthrough does not run one. The scripted test does the same HTTP steps
with a scripted model. Run it from the project folder:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_app_api.py -k lifecycle -q
```

Expected: `1 passed`. It queues a scan, runs the worker, queues an investigation, reads it, sends a defer and a retain,
and checks the history.

## 10. Restart and check the history

Press Ctrl+C in the API and worker windows, and wait for both to end. Then start both again with steps 3 and 4.

Check that the old cookie is no longer accepted, because a restart ends every session:

```powershell
curl.exe -s -w " %{http_code}" -b "$env:TEMP\tt-cookies.txt" http://127.0.0.1:8000/api/v1/projects
```

Expected: `401`. Log in again with the new token (step 5). Then check that the saved records are still there:

```powershell
curl.exe -s -b "$env:TEMP\tt-cookies.txt" "http://127.0.0.1:8000/api/v1/projects/demo/jobs"
```

Expected: the scan job is still listed as `done`. Any investigation keeps its `history`, because the decisions were saved
in PostgreSQL and not in memory.

## 11. Stop everything

Press Ctrl+C in the API and worker windows. Then stop the private database:

```powershell
.\.venv\Scripts\python.exe -m tainttrace db stop
```

Delete `$env:TEMP\tt-cookies.txt` when you finish. It holds a session cookie, and a session is valid for 8 hours.

## Troubleshooting

- `database_unavailable`: run `db status`, then `db start`. The private cluster must be running.
- `does not fit this version of TaintTrace`: run `db migrate`. The program is newer than the tables.
- `project_unavailable`: the project folder is missing or cannot be read. Restore it. Saved cases can still be read.
- `project_busy`: another scan or import of the project is active. Try again when it has finished.
- `403 host_not_allowed`: the request did not use `127.0.0.1` or `localhost`. Use the addresses in this walkthrough.
- `403 request_header_missing`: a state-changing request needs `-H "X-TaintTrace-Request: 1"`.
- A job shows `waiting` with `model_missing` or `model_server_unavailable`: the worker is waiting for Ollama. Nothing is
  lost, and the job runs when the model is ready.
- A job shows `failed`: its `last_error` says why. It ran at most two times. Ask for the investigation again to continue
  from its last saved step.
- An investigation shows `source_current: false`: the project changed after the case was opened, so the AI result is
  hidden. Restore the files, or scan again and investigate the new alert.

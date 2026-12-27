# Phase 4 plan: a local review application

**Status. Complete. The maintainer [accepted Phase 4](phase-4e-review.md#maintainer-acceptance), including Checkpoint 4E, on December 26, 2026. Open dependency findings continue in the [5A review](phase-5a-review.md).** The maintainer approved the plan's direction on December 25, 2026 with these decisions:

- A separate private PostgreSQL cluster in 4B. The existing PostgreSQL data is not touched.
- A person confirms every final decision, including alerts that the guard accepts. The guard's code does not change.
- No downloads in 4A.

### Result of 4A

Delivered: the [persistent review](architecture.md#persistent-review), the `review` command and a
[walkthrough](review-walkthrough.md). Differences from the text below:

- When the reported method itself cannot be read, the model is not asked. No answer could have been supported.
- A run lock allows one investigation at a time, ahead of the worker planned for 4C.
- `review_events` in 4B should include the reviewer name, which decisions now store.

### Result of 4B

Delivered: the [PostgreSQL store](architecture.md#postgresql-store), the `db` command, `review --postgres` and a
[walkthrough](database-walkthrough.md). Differences from the text below:

- `record` is `json` and not `jsonb`, which refuses some characters that a model can produce.
- `request_id` is unique within a case, as in the engine, and not across all cases.
- A job names its finding. The case is added when the investigation starts, because the workflow creates its identifier.
- The start-up check also compares old rows with the checkpoint that they came from before it moves them forward.
- `scans` cannot be changed either.
- Importing Semgrep reports stays in 4C.

## Objective

Turn the evaluated engine into an application that one developer runs on their own computer. It scans an authorized
Java project, gathers evidence for each SQL injection alert, asks a local model for a recommendation, and records what
the person decides.

The Phase 3 results set the shape of the product:

| Measured result | What it means for the application |
| --- | --- |
| 48 of 49 decisive answers were correct in validation, but the [gate failed](evaluation.md#phase-32) | The model may recommend. It never decides. |
| One vulnerable alert was dismissed with complete evidence and exact quotes | Valid quotes must not be shown as proof that the answer is right |
| 40% of validation alerts had code missing | Missing code is a main part of the screen, not a footnote |
| Asking the model to choose its evidence read a useful helper on 0 of 9 alerts | The application gathers evidence itself |
| About 75 seconds per alert on this laptop | Work runs in the background and survives a restart |

### Included

One local user, Java, CWE-89, the bundled Semgrep rule and imported Semgrep JSON, and `gpt-oss:20b` through the local
Ollama server.

### Not included

Hosting, several users, other languages or weaknesses, automatic fixes, changes to the reviewed source, writes to
external systems, cloud services, Redis, Kubernetes and any new evaluation. The 112 held-out cases stay closed.

## Architecture

```
Browser ── 127.0.0.1:3000 ──> Next.js ── 127.0.0.1:8000 ──> FastAPI ──> PostgreSQL 127.0.0.1:54329
                                                                            ^
                              Ollama 127.0.0.1:11434 <── Worker ────────────┘
                                                            │ read only
                                                            └──> authorized Java project
```

There are three processes besides PostgreSQL and Ollama. The API answers quickly and never calls the model. One worker
runs one investigation at a time, because the model needs about 14 GB of memory. The browser talks only to Next.js,
which forwards `/api` to FastAPI. There is one origin, so no cross-origin access is opened.

Code stays in one Python package. `src/tainttrace/app/` holds the API, worker and database code and `frontend/` holds
the web application. The engine does not import from `app`. Moving the engine to `backend/`, as an earlier note
suggested, would change every import for no benefit.

### Where LangGraph stays

| Part | Decision | Reason |
| --- | --- | --- |
| Review pause and resume (`ReviewWorkflow`) | Keep and extend | It already survives restarts, rejects outdated decisions and handles repeated submissions. |
| Checkpoints between steps | Keep, and add steps | A crash after a 75-second model call should not lose the answer. Today `start` runs the whole investigation before the first checkpoint. |
| Model-directed graph (`investigate`) | Keep for experiments, not in the application | It added cost and no measured benefit. Its tests and results stay. |
| Job queue | Not LangGraph | A PostgreSQL table is enough for one worker. |

The application uses one graph for each investigation, and the investigation ID is the thread ID:

```
collect_evidence ──> recommend ──> check_citations ──> guard ──> await_review ──> closed
        │                                                             │  ▲
        └── evidence cannot be read: skip the model ─────────────────>┘  └─ defer
```

- `collect_evidence` runs `collect_methods` and saves the evidence and the gaps.
- `recommend` makes one call to `gpt-oss:20b`. A timeout, an invalid reply or a missing model still reaches review, with
  no recommendation. The application never swaps in another model without saying so.
- `check_citations` runs `check_citations` and `check_support` as they are today.
- `guard` runs the unchanged `validate_verdict`.
- `await_review` pauses for a person. LangGraph runs a node again from its beginning when it resumes, so nothing before
  the pause may have an effect that cannot be repeated.

When gaps exist the model is still asked, as it was in the evaluation, but the recommendation is marked unsupported.

### Which record is authoritative

LangGraph saves its checkpoints through its own connection, so a checkpoint and an application row cannot share one
transaction. The rule is therefore fixed in advance:

1. The checkpoint decides the state of an investigation. The tables hold a copy for lists, search and history.
2. The copy is written after each step with a key of investigation and revision, so writing it twice changes nothing.
3. When the worker or API starts, it copies forward any checkpoint that is ahead of its rows.
4. Any other disagreement blocks decisions on that investigation and is shown. It is never repaired silently.

## Data model

| Table | Main columns | Notes |
| --- | --- | --- |
| `scans` | project key, snapshot SHA-256, source (`local` or `imported`), scanner version, bound finding hashes | An imported report has no binding, so the guard can never accept its alerts |
| `findings` | scan, engine finding ID, rule, path, range, severity, message | Unique for each scan and finding ID. Never updated |
| `investigations` | finding, status, recommendation, support result, gap count, model digest, prompt version, engine version, `record` (JSONB) | `record` is the validated engine record. The other columns exist for filters |
| `review_events` | investigation, revision, request ID, action, rationale, reviewer name, outcome, time | Append only. Unique by investigation and revision, and by request ID |
| `jobs` | investigation, state, lease expiry, attempts, last error code | One active job for each investigation |

Evidence, citations and gaps stay inside the JSONB record, because they are written once and always read together.
LangGraph manages its own tables in a separate `langgraph` schema through `PostgresSaver.setup()`. Alembic manages only
the application's schema.

Two database roles are used. The owner runs migrations. The application role has no `UPDATE` or `DELETE` on
`review_events` and `findings`, so history cannot be rewritten through the application.

Database code is synchronous. FastAPI runs it in its thread pool. This suits one user, and
[Psycopg's async mode does not support the default Windows event loop](https://www.psycopg.org/psycopg3/docs/advanced/async.html).

### Job rules

The worker claims a job with [`FOR UPDATE SKIP LOCKED`](https://www.postgresql.org/docs/current/sql-select.html) and a
lease, and renews the lease while it works. If it stops, the lease expires and the job resumes from the last
checkpoint. A job gets at most two attempts and then goes to review with the failure shown. Before loading the model
the worker frees other loaded models and checks that 16 GB of memory is free. If not, the job waits and the page says
why.

## API

All routes are under `/api/v1`. Responses are separate types, so an engine field is never exposed by accident.

| Route | Purpose |
| --- | --- |
| `POST /session` | Exchange the start-up token for a session cookie |
| `GET /projects` | Projects from the local configuration file, by key. Paths are not accepted from the browser |
| `POST /projects/{key}/scans` | Queue a scan |
| `POST /projects/{key}/imports` | Import Semgrep JSON, 2 MiB at most |
| `GET /findings` | List and filter, paged by cursor |
| `POST /findings/{id}/investigations` | Queue an investigation. A repeated request returns the active one |
| `GET /investigations/{id}` | Recommendation, evidence, citations, gaps, guard result and history |
| `POST /investigations/{id}/reviews` | Record a decision with `request_id`, `revision`, `action` and `rationale` |
| `GET /health` | Database, worker, Ollama and model status |

An outdated revision returns 409, a changed source tree returns 409 with a reason, and invalid input returns 422.
Errors carry a code and a short message, never a stack trace, source text or full path.

**Progress uses polling, not Server-Sent Events.** The page asks for status every three seconds while work is active.
One user and one 75-second job do not need a second connection type. FastAPI
[supports events](https://fastapi.tiangolo.com/tutorial/server-sent-events/) if this proves too slow.

## Web application

Three pages: the findings queue, the investigation, and system status.

The investigation page shows these parts in this order, so that the evidence comes before the opinion:

1. **The alert.** Rule, severity and reported lines, labelled "Location from the scanner".
2. **Missing code.** A list of every gap, or "No missing code was detected". It never says "complete proof".
3. **Evidence.** Each method with its original line numbers. A quoted line is marked in place.
4. **AI recommendation.** The model's name, its explanation as plain text and the result of each check.
5. **Decision.** Retain, dismiss or defer, with a required reason. No option is selected in advance.
6. **History.** Every decision, deferral and rejected attempt, with time and reviewer name.

### Wording

| Engine value | Text on the page |
| --- | --- |
| `TRUE_POSITIVE` | AI recommendation: likely vulnerable |
| `FALSE_POSITIVE` | AI recommendation: likely false alarm |
| `NEEDS_REVIEW`, or no valid reply | No AI recommendation |
| Supported | Quotes match the source and no missing code was detected. **This does not confirm the recommendation.** |
| Any citation fault | Unsupported: a quote does not match the source |
| Evidence gap | Unsupported: code that may matter is missing |
| Dismissed or retained by a person | Dismissed by *name*, or Kept open by *name* |

The words "confirmed", "verified vulnerability" and "safe" are never used for a model's answer. Each citation shows one
of three states: matches the source, matches after a hidden name was restored, or does not match. The second state shows
both the text that the model saw and the original. The page also states the measured limits and links to the evaluation.

## Security

The threat model covers a hostile source file, a hostile website open in the same browser, and mistakes by the
developer. It does not cover another person with access to the same Windows account.

| Risk | Control |
| --- | --- |
| Another website calls the local API | Listen on `127.0.0.1` only. Check `Host` and `Origin`. Accept JSON only. Use a random start-up token and an `HttpOnly`, `SameSite=Strict` cookie. No CORS |
| Source or model text runs in the page | Render as text only, with no raw HTML and no Markdown. Use a strict [content security policy with nonces](https://nextjs.org/docs/app/guides/content-security-policy) |
| Source hides text with invisible or right-to-left characters | Show those characters visibly and add a warning |
| Source gives the model instructions | Comments are already hidden from the model, and it has no tools. Its answer cannot change state |
| A request reads other files | Projects come from a configuration file. `RepositoryEvidence` keeps its path, link and size checks |
| The source changes after the scan | Existing snapshot and hash checks run before evidence is shown and before a decision |
| A decision is lost, repeated or rewritten | Revision check, unique request ID, append-only table and restricted role |
| Secrets reach logs or Git | Credentials stay in an ignored file. Logs hold IDs and codes, never source, prompts or tokens |
| A package is malicious | Exact versions and lock files, `npm ci --ignore-scripts`, and an audit at each checkpoint |

The reviewer name is a label typed by the user. It is not a proven identity, and the page says so.

## Testing

| Level | What it proves |
| --- | --- |
| Engine | All 321 current tests keep passing, and `verdict.py` is unchanged |
| Graph | Each step resumes after a forced stop, and a finished model call is not repeated |
| Database, on real PostgreSQL | Migrations run up and down. Two decisions at the same time give one success and one 409. History rows cannot be changed. The copy can be rebuilt from checkpoints |
| Worker | An expired lease is taken over, attempts are limited, and a missing model still reaches review |
| API | Every route's success and failure, response types, and that errors leak no source or paths |
| Security | Wrong `Host`, wrong `Origin`, missing cookie, path escape, oversized import, and script or invisible characters in source |
| Web components, with Vitest | Every row of the wording table, every citation state and every gap state |
| Browser, with Playwright | Scan, investigate, review, restart, and see the same history. Keyboard use and automated accessibility checks |

Automated tests use a scripted model and never need Ollama. One manual run with `gpt-oss:20b` on the existing test
fixtures closes the phase. TypeScript types are generated from the API description, and a test fails if they are old.

## Checkpoints

Each one ends with the full test suite, updated documents and handbook, and a commit by the maintainer.

| Checkpoint | Delivers | Done when |
| --- | --- | --- |
| **4A. Engine workflow** | The five-step graph on the existing SQLite storage, `gpt-oss:20b` as its model with a digest check, and a command to run and review one alert | A process stopped after the model call resumes without a second call. All earlier tests pass. **Useful even if the later checkpoints change** |
| **4B. PostgreSQL** | Schema, migrations, roles, `PostgresSaver`, and repair at start-up | The database tests pass, and the same workflow tests pass on both SQLite and PostgreSQL |
| **4C. API and worker** | Routes, job queue, session, and error rules | A full review works over HTTP with a scripted model. The security tests pass |
| **4D. Web application** | Three pages, wording and citation states | The browser test passes, including the restart |
| **4E. Hardening** | Dependency audit, accessibility fixes, a setup guide, and one real run | A new user can follow the guide from an empty database to a recorded decision |

Containers, hosted continuous integration and deployment stay in Phase 5.

**4C result.** Complete. The API, the worker and the tests are in place, and the full suite passed on 26 December 2026. Differences from this plan: `/health` reports the model as `checking` until its background check finishes; the OpenAPI description did not include the error body as a schema until 4C.1; and the review walkthrough is verified by a scripted test over HTTP, not by a hand-run model review. The details are in the [architecture](architecture.md#local-api-and-worker) and the [API walkthrough](api-walkthrough.md).

**4C.1 result.** Complete. An independent review of 4C found two high, eight medium and seven low defects, and gaps in the
OpenAPI description. All are corrected, each with a regression test that failed first where the defect was in behavior. The
work found four more defects, which are also corrected: a lone carriage return could move an alert to other code, the second page of
every list failed, the worker could free a model while another review used it, and a case whose checkpoint was missing was
shown as done. The [failure log](failure-log.md) has the details. Migration 0004 lets a new job continue an open case.

### Mutation probes

A mutation probe breaks one line of a scratch copy on purpose and runs the tests on that copy. The probe is caught when a
test fails. In the review of 4C, the tests caught none of 12 probes. The same 12 are caught now.

| Probes for 4C.1 | Result |
| --- | --- |
| 51 in total, of which 3 are controls that remove a whole protection | 50 caught, 1 not caught |
| Removing the store's check of an import's binding | Not caught at first. The test now also requires that nothing is saved, and it is caught |
| Removing the copier's check of the same rule | Not caught, because the store's check still holds. Removing both checks is caught |

Some rules have two independent checks. For the fence and the owner of a lease, and for the two locks that keep a second
model run away, the tests remove one check at a time and require that the other one holds alone.

### Required at the start of 4D

These were the integration requirements agreed before 4D. The implementation details follow below.

1. **Worker health.** `/health` reports the database, the model and the queue. It does not say whether a worker is
   running, so a queued job can wait with no explanation.
2. **Redacted quotes.** When a hidden name was restored, the API says `matches_after_redaction`. The page also needs the
   original text and its exact columns. The engine already stores both.
3. **Findings lists.** The page needs filters and one group for each scan. A new scan of edited source adds its alerts
   beside the older ones.
4. **Status names.** An investigation says `awaiting_review`, while a finding and `next_step` say `await_review`. Choose
   one set of names before the types are generated.
5. **The real proxy.** The host and origin rules are tested with simulated proxy headers. Test them through a real Next.js
   server on one origin, including the cookie.
6. **Unusual characters.** The API returns source text exactly. The page must show control, invisible and right-to-left
   characters as codes, as the command line does.

### Result of 4D

- The Next.js findings queue, investigation page and system status page share a loopback session and an accessible component system.
- The published OpenAPI error envelope and server-side stale-source suppression were retained and covered by regression tests.
- Validated citations now return original quotation text and one-based inclusive source columns. Source line numbers use the same splitter as citation validation.
- Findings include scan origin and use the same investigation status labels as the detail response. The dashboard applies filters to the current cursor page and shows the scope next to the count.
- Health reports worker database presence and the model digest when the configured model matches. The frontend shows the API's actual queue counts, available memory and waiting reasons.
- The real proxy forwards a fixed allowlist, preserves cookies and status codes, and caps imported reports at 2 MiB. Production execution uses the nonce-based policy.
- Browser checks use installed Edge, a temporary PostgreSQL cluster, the real worker, and scripted model replies. The [walkthrough](frontend-walkthrough.md) provides local commands. The maintainer completed the live fixture demonstration during 4E.

### Verification

The Python suite passed 654 tests. One test was skipped because this Windows account cannot create symlinks.
Eleven Vitest tests passed. The production Edge workflow passed through a real scan, import, cursor pagination,
citation review, idempotent retry, deferral, final retain decision and API and worker restart recovery.
Axe found no violations in the checked browser states. This is coverage of the tested interactions.
Ruff, ESLint, strict TypeScript, generated OpenAPI consistency, the production build and the dependency checks passed.

### Result of 4E

The maintainer's live browser demonstration recorded a retained finding using GPT-OSS 20B. PostgreSQL and the
LangGraph checkpoint agreed. The case is documented separately from the official evaluation results.
The final hardening adds reload-safe review receipts, a bounded direct API body, visibility for recorded decisions
on blocked cases, and a managed Windows launcher. Automated verification uses scripted replies and temporary
database data. See the [hardening report](phase-4e-review.md) and [setup guide](setup.md).

## Dependencies and cost

Versions were checked on December 24, 2026. A dry run showed that the Python packages fit the current lock file.

| Item | Version | Size and note |
| --- | --- | --- |
| FastAPI, SQLAlchemy, Alembic | 0.168.4, 2.1.10, 1.20.1 | MIT |
| Psycopg with binary, LangGraph PostgreSQL saver | 3.3.11, 3.3.0 | LGPL-3.0 and MIT. All Python downloads together are about 6 MB |
| PostgreSQL | 17.9 | Already installed. No download |
| Node.js | 24.13.1 | Already installed |
| Next.js, React | 16.5.3, 19.3.1 | MIT. Next.js alone unpacks to about 200 MB, so expect several hundred MB on `D:` |
| TypeScript, Vitest, Playwright | 5.9.3, 5.1.2, 1.66.1 | The OpenAPI generator uses TypeScript 5. Playwright uses the installed Edge. |
| Locked frontend dependency archives | About 143 MiB compressed | Measured from the local cache for the installed packages. |
| Installed frontend dependencies and production build | About 567 MiB and 34 MiB | The separate npm cache uses about 703 MiB, including registry metadata and earlier resolution attempts. |

The additional cost was CAD $0. The frontend package lock passed the npm audit. Next.js 16.5.3 is newer than the
[December 2026 patched release](https://nextjs.org/blog/december-2026-security-release). The pinned versions match
the existing Node.js runtime.

## Known risks

- **Real projects are messier than the benchmark.** One Java file that the parser cannot read currently makes every
  alert in that project incomplete. The engine also stops at 256 files or 4 MiB of Java. Checkpoint 4A measures this on
  the test fixtures and reports it on the page. Changing the limits needs its own review.
- **Many alerts will have missing code.** The page must stay useful when there is no supported recommendation.
- **People trust confident text.** The page order, the wording and the required reason reduce this. They do not remove
  it, and no user study is planned.
- **The memory margin is small.** The model needs about 14 GB of 31 GB. The worker checks before loading it.
- **The bundled rule is narrow.** It finds concatenation inside `executeQuery` only. Imported reports cover more.

## Decisions for the maintainer

Decisions 1, 2 and 4 were made on December 25, 2026, as recommended. For decision 3, the database packages were approved
and installed in 4B (6.4 MB). FastAPI and the web packages are still open.

1. **Database.** Recommended: a separate private PostgreSQL cluster in `.local/`, on port 54329, made with the installed
   17.9 programs. Your existing `postgresql-x64-17` service and its data are not touched. The other choice is a Docker
   container, which needs a download and more memory.
2. **Alerts that the guard accepts.** Today the guard closes a query made only of fixed text without asking a person.
   Recommended for the application: keep the guard's code and rule unchanged, show "Matches the fixed-text rule", and
   still ask a person to confirm. This is stricter than today. The other choice is to keep automatic closing, labelled
   as a rule result and not as an AI decision.
3. **Downloads.** Approve about 6 MB of Python packages for 4B and 4C, and several hundred MB of web packages for 4D.
4. **Start.** Approve all five checkpoints with a stop after each, or approve 4A alone first. Recommended: 4A alone,
   because it needs no download and settles the design that the rest depends on.

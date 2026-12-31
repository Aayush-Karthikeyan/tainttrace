# TaintTrace

[![Python checks](https://github.com/Aayush-Karthikeyan/tainttrace/actions/workflows/python.yml/badge.svg?branch=main)](https://github.com/Aayush-Karthikeyan/tainttrace/actions/workflows/python.yml)

**An evidence-first workspace for investigating Java SQL injection alerts.**

A Semgrep match points to a line worth reading. It cannot explain how the query was assembled, which helper methods matter, or whether relevant code is missing. TaintTrace traces an alert to the surrounding Java methods, checks the local model's quotations against the original source, and records the reviewer's decision and rationale.

## How a review works

1. Scan an authorized Java directory or import a Semgrep JSON report. The queue groups alerts by scan.
2. Open an alert to read its complete method, available helpers, and missing-evidence warnings. The source viewer separates scanner lines from model citations.
3. Read the local GPT-OSS recommendation and the deterministic guard result. Quotation checks establish whether evidence supports the recommendation. The reviewer decides what to do with the alert.
4. Retain, dismiss, or defer with a rationale. The decision and its history survive a restart.

## Architecture

```mermaid
flowchart LR
    Browser["Browser · findings and review"] --> Next["Next.js · 127.0.0.1:3000"]
    Next --> API["FastAPI · 127.0.0.1:8000"]
    API --> DB[("Private PostgreSQL · jobs, checkpoints, history")]
    DB <--> Worker["Worker · Semgrep and LangGraph"]
    Worker --> Java["Authorized Java source · read-only"]
    Worker --> Ollama["Ollama · GPT-OSS 20B"]
```

The browser uses one origin. A fixed local proxy forwards approved API requests, and FastAPI checks the session and creates jobs. The worker reads authorized source, gathers evidence, and asks the local model. LangGraph saves progress between steps. PostgreSQL also records review events and coordinates jobs through leases, so another worker can continue interrupted work. [Architecture details](docs/architecture.md)

| Layer | Technology |
| --- | --- |
| Workspace | Next.js App Router, React, strict TypeScript, Tailwind CSS, Lucide |
| API and background work | FastAPI, OpenAPI, Python, Semgrep CE, Tree-sitter Java |
| Investigation and storage | LangGraph, SQLAlchemy, PostgreSQL, Ollama with GPT-OSS 20B |
| Verification | pytest, Ruff, Vitest, React Testing Library, Playwright in Edge, axe |

## Run locally on Windows

Install the pinned dependencies and configure an authorized local project as described in the setup guide. From the repository root, run the launcher in PowerShell.

```powershell
.\scripts\local.ps1 check
.\scripts\local.ps1 start
```

For a fresh private database, use `.\scripts\local.ps1 start -Initialize` once. Open `http://127.0.0.1:3000` and sign in with the token from `.local/app/startup-token.txt`. Press Ctrl+C in the launcher's terminal to stop the services it started. [Setup guide](docs/setup.md) · [Manual startup and review walkthrough](docs/frontend-walkthrough.md)

## Try it in containers

Docker Compose starts the whole application with one command, as a **scripted demonstration**. No AI model runs in it. A fixed rule takes
the model's place, and every page says so. Scanning, evidence, citation checks and your decisions work as in the Windows application.

```powershell
.\scripts\compose.ps1 build    # once
.\scripts\compose.ps1 start
.\scripts\compose.ps1 stop
```

Real reviews with GPT-OSS use the Windows launcher above. Both use port 3000, so run one at a time.
[Container guide](docs/setup.md#container-demonstration) · [Design, tests and open risks](docs/phase-5c-review.md)

## Evaluation and live demonstration

The Phase 3.2 validation run produced 48 correct answers among 49 decisive answers on the evaluated sample. It met the evidence-support requirement on 22 alerts, below the target of 26, so it failed the gate. In the development sample, one incorrect dismissal had complete evidence and exact quotations. These results describe that sample and configuration. Broader accuracy and safe automatic closure remain unestablished. [Phase 3.2 results](docs/evaluation.md#phase-32)

The separate Phase 4E live demonstration reviewed one fixture in the production local browser application. A human retained the alert after reviewing the evidence, and the recorded decision agreed with its PostgreSQL and LangGraph checkpoint records. [Functional demonstration and hardening report](docs/phase-4e-review.md)

## Windows development

Use CPython 3.13 on x64 Windows. From Git Bash in the project root, create the isolated environment and install the tested dependency versions. The lockfile pins versions and does not contain package hashes. Node.js 24.24.0 or a newer Node 24 release is needed for the website.

```bash
py -3.13 -m venv .venv
source .venv/Scripts/activate
python -m pip install --only-binary=:all: -r requirements-win.lock
python -m pip install --no-deps --no-build-isolation -e .
python -m pip check
```

```bash
python -m tainttrace scan tests/fixtures/java
python -m tainttrace parse artifacts/semgrep.json  # if you have a saved report
python -m pytest
python -m ruff check src tests
python -m ruff format --check src tests
python -m mypy
```

The fixture scan reports one match across two source files. `scanned_paths` shows which files Semgrep analyzed, even when `findings` is empty. Invalid reports, scanner errors and timeouts return an error. A match indicates that the rule found a pattern worth reviewing. It provides no reachability or confirmed vulnerability assessment. Keep the fixtures as source only.

## Local evaluation

From PowerShell, use the project environment directly. Preparation fetches pinned public source and
rules and stores the frozen split under the ignored `datasets/` directory. Keep Ollama running
locally with the existing `qwen2.5:7b` model for the last two commands.

```powershell
.\.venv\Scripts\python.exe -m tainttrace.benchmark_run prepare
.\.venv\Scripts\python.exe -m tainttrace.benchmark_run scan
.\.venv\Scripts\python.exe -m tainttrace.baseline_run smoke
.\.venv\Scripts\python.exe -m tainttrace.baseline_run compare
```

The benchmark runs as source-only static analysis. Results and Ollama traces stay in ignored
`artifacts/`. The comparison resumes the smoke trace, and a fresh run can use a new `--trace`
path. The [evaluation plan](docs/evaluation.md) documents the sample and scoring limits.

## Open the local review workspace

Checkpoint 4D provides the Next.js workspace at http://127.0.0.1:3000. Use it to scan an authorized
project, import a Semgrep report, review evidence and citations, and record decisions. System status
shows the private PostgreSQL cluster, worker, model readiness and queue counts.

Follow the [frontend walkthrough](docs/frontend-walkthrough.md) for the exact start and stop commands,
a guided fixture review, and the frontend and browser checks.

## Review alerts

The `review` command also supports review from the terminal. It collects the complete methods behind an alert, asks a local
model for a recommendation, checks the model's quotes against the source, and saves your decision.

```bash
python -m tainttrace review check path/to/project      # is the project and the model ready?
python -m tainttrace review alerts path/to/project     # scan and number the alerts
python -m tainttrace review start path/to/project --alert 1
python -m tainttrace review show path/to/project CASE
python -m tainttrace review decide path/to/project CASE retain --reason "Request data reaches the query."
```

- **The model only recommends.** A person decides every case, and each decision needs a reason.
- **Missing code is shown first.** If code that may matter could not be read, the recommendation is marked unsupported.
- **Nothing is lost if it stops.** Each step is saved. `resume` continues, and a saved model reply is not asked for again.
- **Everything is local.** It needs [Ollama](https://ollama.com) with `gpt-oss:20b` and about 16 GB of free memory.

In the last [evaluation](docs/evaluation.md#phase-32) 48 of 49 answers were correct, and the design still failed its own
target because too few answers had complete proof. Treat a recommendation as a second opinion.

Follow the [review walkthrough](docs/review-walkthrough.md) to try each part, including a killed run.

### Optional: save reviews in PostgreSQL

The web application needs a database server. TaintTrace can run its own private one with PostgreSQL 17 programs.
Use 17.12 or newer, which can stay in a [folder of its own](docs/setup.md#choose-the-program-folders). It uses a separate folder and port and does not touch any other PostgreSQL on the computer.

```bash
python -m tainttrace db init                                   # once
python -m tainttrace db status                                 # also: start, stop, verify, shell
python -m tainttrace review start path/to/project --alert 1 --postgres
```

Decisions cannot be changed or deleted by the application, and the tables can be rebuilt after a crash. Try it with the
[database walkthrough](docs/database-walkthrough.md).

## Local API and background worker

The web application talks to a local API. It runs on `127.0.0.1:8000` only and needs the PostgreSQL store.
A separate worker runs the scans and investigations, so the API always answers quickly.

```bash
python -m tainttrace db migrate                                # after an update
python -m tainttrace app serve                                 # window 1: the API
python -m tainttrace app worker                                # window 2: the worker
python -m tainttrace app openapi --out docs/api/openapi.json   # writes the API description
```

Projects are listed in `.local/app/projects.json`, which Git ignores. The API never accepts a path. Each request needs a
session from the startup token that `serve` writes to `.local/app/startup-token.txt`. Follow the
[API walkthrough](docs/api-walkthrough.md) for each step. The design is in the
[architecture](docs/architecture.md#local-api-and-worker).

## Investigation workflow

This is the earlier, model-directed agent. It is kept for experiments and tests, and the application does not use it.

Call `investigate` from `tainttrace.legacy_agent` with a normalized CWE-89 finding, an authorized `RepositoryEvidence` instance,
and a caller-supplied snapshot ID. The default model is the installed `qwen2.5:7b` through loopback
Ollama. The graph reads source spans and resolves Java helpers. Its result is a serializable
local trace with the proposal, evidence references and a review disposition.

Run the controlled investigation with a deterministic model double from Git Bash:

```bash
python -m pytest -q tests/test_investigation.py -k graph_retrieves_cross_file_body
```

See the [graph architecture](docs/architecture.md#investigation-graph) for budgets and failure handling.

For a reviewable investigation, use `LegacyReviewWorkflow.start`. The workflow checks the recorded
Java tree and citations, then either accepts the supported literal-only dismissal or pauses for
a human decision. The local audit record keeps the original alert, model proposal, guard result,
and reviewer actions together. See the [review workflow](docs/architecture.md#verdict-guard-and-local-review)
for the scope of the rule and the review lifecycle.

The Windows lockfile includes the SQLite review backend. Use `open_review_workflow` to recover
pending reviews by investigation ID across process restarts. The checkpoint files live under
`.local/reviews/` by default.

## Controlled integration experiment

With the local Qwen model available, run the following from the project root. The first command
creates a fresh run under ignored `artifacts/integration/` and prints its directory. The second
rebuilds the comparison from the saved observations without calling the model.

```powershell
.\.venv\Scripts\python.exe -m tainttrace.experiment run
.\.venv\Scripts\python.exe -m tainttrace.experiment report artifacts/integration/<run-id>
```

The [evaluation notes](docs/evaluation.md) define the six selected findings, scanner controls,
denominators and limitations. Java fixtures are read as source only. If a run is interrupted, replace
`report` with `resume` to finish its missing records within the original time budget.

Two suites are available. `original` holds the six Checkpoint 2E alerts, and `requests` adds eight alerts
that exercise helper selection. Use `--arms AD` to skip the arms that an agent change cannot affect, and
`compare` to place two runs of one suite side by side.

```powershell
.\.venv\Scripts\python.exe -m tainttrace.experiment run --suite requests
.\.venv\Scripts\python.exe -m tainttrace.experiment run --arms AD
.\.venv\Scripts\python.exe -m tainttrace.experiment compare artifacts/integration/<before> artifacts/integration/<after>
```

**What the experiments show so far.** The application lists the helper calls it can read, and the agent
picks from that list. Qwen never picked one unprompted. When the graph returned its early verdict and offered
only the missing helper, source was read on 7 of 9 alerts that listed a relevant one. The verdicts did not
improve: the agent sent all 14 alerts to review, and no arm dismissed an alert. The
[results](docs/evaluation.md#checkpoint-2e1-evidence-requests) include every run and the failure analysis.

- [Review walkthrough](docs/review-walkthrough.md): scan, investigate, recover and decide
- [Manual walkthrough](docs/walkthrough.md): the scanner, the resolver and the first agent, step by step
- [Database walkthrough](docs/database-walkthrough.md): the private PostgreSQL server and its tables
- [Phase 4 plan](docs/phase-4-plan.md)
- [Phase 5 plan](docs/phase-5-plan.md): containers, CI and deployment
- [Dependency security review](docs/phase-5a-review.md): upgrades, accepted risks and rollback
- [Container images](docs/phase-5b-review.md): how they are built and checked, scan findings and limits
- [Phase 5 closing record](docs/phase-5f-review.md#phase-5-closure): accepted checkpoints, known limits, dates and open checks
- [Configuration and service logs](docs/configuration.md)
- [Architecture and MVP scope](docs/architecture.md)
- [Roadmap and prerequisites](docs/roadmap.md)
- [Evaluation and feasibility pilot](docs/evaluation.md)
- [Failure log](docs/failure-log.md)

The [CI review](docs/phase-5d-review.md) covers hosted Python, frontend, browser, container and security checks and how to inspect them on GitHub.

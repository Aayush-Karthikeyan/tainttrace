# TaintTrace

**Evidence-Driven Agentic Security Investigator**

Don't dismiss a vulnerability until you understand it.

TaintTrace runs Semgrep Community Edition on authorized local Java source and normalizes JSON
reports into validated findings. A source-only OWASP BenchmarkJava pilot compares Semgrep with a
single-prompt Ollama baseline. A local LangGraph workflow gathers bounded source evidence and
retrieves supported Java helper implementations. It preserves model proposals for review.

## Windows development

Use CPython 3.13 on x64 Windows. From Git Bash in the project root, create the isolated environment and install the tested dependency versions.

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

## Investigation workflow

Call `investigate` with a normalized CWE-89 finding, an authorized `RepositoryEvidence` instance,
and a caller-supplied snapshot ID. The default model is the installed `qwen2.5:7b` through loopback
Ollama. The graph reads source spans and resolves Java helpers. Its result is a serializable
local trace with the proposal, evidence references and a review disposition.

Run the controlled investigation with a deterministic model double from Git Bash:

```bash
python -m pytest -q tests/test_investigation.py -k graph_retrieves_cross_file_body
```

See the [graph architecture](docs/architecture.md#investigation-graph) for budgets and failure handling.

For a reviewable investigation, use `ReviewWorkflow.start`. The workflow checks the recorded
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

- [Manual walkthrough](docs/walkthrough.md): operate each feature yourself, step by step
- [Architecture and MVP scope](docs/architecture.md)
- [Roadmap and prerequisites](docs/roadmap.md)
- [Evaluation and feasibility pilot](docs/evaluation.md)
- [Failure log](docs/failure-log.md)

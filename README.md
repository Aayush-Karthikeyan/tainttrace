# TaintTrace

**Evidence-Driven Agentic Security Investigator**

Don't dismiss a vulnerability until you understand it.

TaintTrace runs Semgrep Community Edition on authorized local Java source and normalizes JSON
reports into validated findings. A source-only OWASP BenchmarkJava pilot compares Semgrep with a
single-prompt Ollama baseline. Cross-file investigation and the human-review interface are planned.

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

- [Architecture and MVP scope](docs/architecture.md)
- [Roadmap and prerequisites](docs/roadmap.md)
- [Evaluation and feasibility pilot](docs/evaluation.md)
- [Failure log](docs/failure-log.md)

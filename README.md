# TaintTrace

**Evidence-Driven Agentic Security Investigator**

Don't dismiss a vulnerability until you understand it.

TaintTrace runs Semgrep Community Edition on authorized local Java source and normalizes JSON reports into validated findings. Phase 1A ships one local rule that flags direct query concatenation for review. Evidence gathering, investigation verdicts and human review are planned.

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

- [Architecture and MVP scope](docs/architecture.md)
- [Roadmap and prerequisites](docs/roadmap.md)
- [Evaluation and feasibility pilot](docs/evaluation.md)
- [Failure log](docs/failure-log.md)

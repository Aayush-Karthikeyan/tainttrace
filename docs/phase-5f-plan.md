# Phase 5F plan: maintainability audit

**Status: finished. The maintainer accepted 5F on December 30, 2026, after the audit and two rounds of improvements. The [review](phase-5f-review.md#phase-5-closure) has the results.** The maintainer approved the audit with a limit of 45 minutes, both tools in a temporary folder, and Python 3.13.7 for its duration, and set the order of the questions. The sections below are the plan as it was approved. The [roadmap](roadmap.md#phase-5f-code-quality-and-maintainability) has the goal and the rules of this phase.

## Goal

One question: **which parts of the code make it hard to read, change or trust, and which of them are worth changing before Phase 6?**

The audit only reads. Its result is one report, `docs/phase-5f-review.md`, with a short ranked list. The maintainer then decides on each change.

## What is already known

Measured on commit `6616847` by reading the source, without running it. These are starting points, not findings.

| Measurement | Value |
| --- | --- |
| Python in `src` | 54 files, 11,761 lines |
| Python tests | 31 test files, 9,155 lines with their helpers |
| Website code in `frontend/src`, without the generated API types | 1,446 lines. The largest component has 294 |
| Modules that import each other in a circle | None |
| Private names that one module imports from another | 31 |
| Largest classes and functions | `_Run` 465 lines, `_Lookup` 368, `RepositoryEvidence` 264, `create_app` 262 |
| Six modules that only the evaluation uses | 2,076 lines |
| Type checks | TypeScript is strict. Python has type hints but no type checker, and 28 functions name no return type |
| Lint rules for Python | Only errors, unused names and import order. Wider rules report 198 places in the code, scripts and tests, most of them unused parameters |
| Handlers that catch every exception | 7 |

**The most promising starting point:** the application does not seem to run the first agent loop any more. [investigation.py](../src/tainttrace/investigation.py) holds it in the class `_Run`. By the imports, only the evaluation programs and tests start it. But eight modules import types and helpers from the same file, and six of them belong to the present review. A new developer cannot see which part is alive.

## What the audit examines

In this order. If the time runs out, the lower rows are left out, and the report says so.

| | Question | How it is answered |
| --- | --- | --- |
| 1 | **Which code runs in the product, and which only in the closed evaluation?** | Follow the imports and calls from each start command: `scan`, `parse`, `review`, `db`, `app`. Confirm with one scripted run |
| 2 | **Are the borders between modules clear?** | Look at each of the 31 private imports: a missing public function, a function in the wrong file, or harmless |
| 3 | **Can a large unit be understood in parts?** | Read the four largest, and `create_app` first, which holds all 11 routes. Size alone is not a finding |
| 4 | **Do types and errors tell the truth?** | One run of a type checker. Read the 7 broad handlers: does each one keep the cause, and does the user see a useful message? |
| 5 | **What is unused or repeated?** | Wider lint rules, the declared dependencies against the imports, and the SQLite and PostgreSQL stores side by side |
| 6 | **Do the tests protect a refactoring?** | The slowest tests, the important branches without a test, and tests that check the inside instead of the behavior |
| 7 | **Is the website easy to change?** | Read the three largest components and the API client |
| 8 | **Can a new developer find the way?** | Follow the README from a new clone to the first passing test, and write down every place where the guide is wrong or missing |
| 9 | **Is anything clearly slow or heavy?** | Start time and memory of the API and the worker, once. Deeper only if a number stands out |

**Toward Phase 6.** While reading, the audit notes where the application is configured, started, stopped, logged and checked for health. This list shows which infrastructure exercise would have a real purpose here. It chooses no technology.

## What it does not do

- No change to code, tests, dependencies or settings during the audit
- No repeated security audit, Azure work, benchmark run or model run
- No look into the private databases. Runs use fixtures, scripted answers and a temporary database
- No rewrite, no new framework, and no file split only because it is long

**Protected in every step:** [verdict.py](../src/tainttrace/verdict.py), the official evaluation results, the closed held-out cases, the API contract, the database tables and all security controls. The first two need an explanation:

- `verdict.py` imports three private helpers from other modules. If one of them moves, the old name must stay available there, because the guard itself does not change.
- The saved evaluation runs belong to the commits `8a1be60` and `3c8c9c9`, which are in the [evaluation document](evaluation.md#phase-32). They store a hash of the code, and it differs from the present code already. A refactoring therefore changes no result, but the old runs can only be repeated from those commits.

## The report

Each finding needs all of these. **Without a concrete example of the harm, it is not a finding.**

| Field | Content |
| --- | --- |
| Place | File and lines |
| Evidence | A measurement or a quoted line |
| Harm | One concrete change that is harder or riskier today because of it |
| Proposal | The smallest change that helps, or "leave it" with the reason |
| Risk and protection | What could break, and which tests would notice |
| Size | Small, medium or large |
| Use for Phase 6 | Yes or no, with the reason |

The report recommends **at most ten changes, and at most five for the first round**. It also names what is good and should stay.

## Steps

| Step | Content | Ends with |
| --- | --- | --- |
| **5F.1 Audit** | The nine questions above, reading only | The report. **Stop for the maintainer's decision** |
| **5F.2 Changes** | Only approved ones, one after the other, each as a small commit. The full suites run once before the first change and after the last, and the affected tests run after each change. A change that needs a different test result is a change of behavior and needs its own approval | All four hosted workflows pass |
| **5F.3 Close** | The same measurements again, the [architecture document](architecture.md) and the roadmap | The maintainer accepts 5F |

**5F is finished when** every finding has a decision, the approved changes are published with four green workflows, and the architecture document matches the code. Then Phase 6 can start with its own plan. It is also a valid result that only a few changes are worth making.

## Dates that fall into this phase

The [Security workflow](../.github/workflows/security.yml) turns red if these are missed, and then no change can be published:

| Date | What |
| --- | --- |
| Monday, January 4, 2027, and every Monday | New advisories, by the [maintenance rhythm](../SECURITY.md#advisory-maintenance) |
| Before January 11, 2027, 00:00 UTC | The review of `less` ends |
| Before January 26, 2027 | All other accepted advisories end. OpenSSL plans its releases for the same day |

## Decisions for the maintainer

| | Decision | Recommendation |
| --- | --- | --- |
| 1 | Start 5F.1, which only reads | Yes |
| 2 | Two development tools for the audit: `mypy` for types and `coverage` for tests. They would be installed in a temporary folder outside the project, and the lockfile stays as it is | Yes. Without them, questions 4 and 6 are answered by reading only |
| 3 | The Windows Python 3.13.7, whose review is due [before 5F](phase-5a-review.md#accepted-risks) | Keep it during the audit, which changes nothing. Decide again before the first change in 5F.2 |

# Phase 5F review: maintainability audit

**Status: accepted on December 30, 2026. [Phase 5 is closed](#phase-5-closure).** The audit ran on commit `12a72bc`. [Round A](#round-a-result) and [round B](#round-b-result) are done, and all four hosted workflows passed on `54ba44a`. [Round C](#round-c) was not carried out. The descriptions below show the state before round A. The [plan](phase-5f-plan.md) has the goal and the rules.

## Result

**The code is in good condition, and nothing critical was found.** There are no circular imports and hardly any duplicated code, and the important failure paths that were tried work. Ten improvements are recommended: eight are worthwhile and two are optional.

The three most useful ones:

1. When the worker hits an unexpected error, nothing says what went wrong.
2. Three refusals of the verdict guard and two recovery paths have no test.
3. The list of jobs loads every imported report in full, only to show a few words of each job.

| Class | Meaning | Found |
| --- | --- | --- |
| Critical | Can cause a wrong verdict, lost data or a security hole | **0** |
| Worthwhile | Makes a likely change or repair clearly easier or safer | 8 |
| Optional | Helps a little, and can wait | 2 |

## Recommended improvements

Ranked by value for the work it takes.

| | Improvement | Class | Value | Effort |
| --- | --- | --- | --- | --- |
| **1** | [Say where an unexpected error happened](#1-say-where-an-unexpected-error-happened) | Worthwhile | High | Small |
| **2** | [Test the unprotected refusals and recovery paths](#2-test-the-unprotected-refusals-and-recovery-paths) | Worthwhile | High | Small |
| **3** | [Do not load whole reports for the job list](#3-do-not-load-whole-reports-for-the-job-list) | Worthwhile | High | Small |
| **4** | [Move the first agent loop out of the product's files](#4-move-the-first-agent-loop-out-of-the-products-files) | Worthwhile | High | Medium |
| **5** | [Make the health checks light and honest](#5-make-the-health-checks-light-and-honest) | Worthwhile | Medium | Small |
| **6** | [Give every reason code a text on the website](#6-give-every-reason-code-a-text-on-the-website) | Worthwhile | Medium | Small |
| **7** | [Check Python types in CI](#7-check-python-types-in-ci) | Worthwhile | Medium | Medium |
| **8** | [Make shared helpers public](#8-make-shared-helpers-public) | Worthwhile | Medium | Small, after 4 |
| **9** | [One page for settings and logs](#9-one-page-for-settings-and-logs) | Optional | Medium | Small |
| **10** | [A newer Python for Windows](#10-a-newer-python-for-windows) | Optional | Low now | Medium |

### 1. Say where an unexpected error happened

- **Place:** [worker.py](../src/tainttrace/app/worker.py), `run_once` and `_failed` (lines 120 and 144). [errors.py](../src/tainttrace/app/errors.py), `_log` (line 39). [api.py](../src/tainttrace/app/api.py), `ModelStatus._refresh` (line 143).
- **Evidence:** a programming error was planted in a test copy of an investigation. The worker printed only `started`, `queued`, `started`, `failed`. The database kept `internal_error`. The API prints the kind of an error, such as `KeyError`, but not the place.
- **Harm:** the messages are hidden on purpose, because they can hold source text and paths. But without the kind and the place, a real defect can only be found by reproducing it.
- **Proposal:** print the kind of the error and the places in our own code, such as `KeyError at worker._run_case:270`. The message, the values and foreign paths stay hidden.
- **Risk and protection:** private text in a log. A new test plants a secret in the message and in a path, and checks that neither is printed.
- **Phase 6:** yes. Every kind of monitoring needs it.

### 2. Test the unprotected refusals and recovery paths

- **Place:** [verdict.py](../src/tainttrace/verdict.py) lines 138 and 151, [review.py](../src/tainttrace/review.py) line 197, `run_forever` and `_checked` in [worker.py](../src/tainttrace/app/worker.py), and the database part of `health` in [api.py](../src/tainttrace/app/api.py) (line 395).
- **Evidence:** no test reaches these lines. So the guard and the step that calls it could lose the refusals `incomplete_investigation`, `unsupported_rule` and `source_verification_timeout`, and every test would still pass. Two recovery paths were tried by hand on a temporary database, and **both work**: the worker continues after a restart of the database, and it stops writing when it has lost its lease.
- **Harm:** these are the safeguards that a refactoring must not break without anybody noticing.
- **Proposal:** about six tests. The guard itself does not change.
- **Risk and protection:** none for the product. The tests come first, because they protect the other changes.
- **Phase 6:** yes. Restarts of single services are part of every exercise there.

### 3. Do not load whole reports for the job list

- **Place:** `job_page` in [views.py](../src/tainttrace/app/views.py) and `read_job` in [api.py](../src/tainttrace/app/api.py). They select every column of `jobs`, also `payload`, which holds the complete imported report.
- **Evidence:** measured with 15 imports of 1 MiB each. An import may have 2 MiB.

| Reading 16 jobs from the database | Time |
| --- | --- |
| All columns, as now | 94 ms |
| Without the report | 0.6 ms |

  The whole request takes 111 ms instead of about 5 ms. The page repeats it every three seconds while a job is active, and the API holds all reports in memory each time.
- **Harm:** the page gets slower with every import, although the reports are never shown.
- **Proposal:** name the needed columns in these two queries. The answers stay the same.
- **Risk and protection:** a missing column. It would raise an error at once, and the API tests read both answers. One new test checks that the list never reads `payload`.
- **Phase 6:** no.

### 4. Move the first agent loop out of the product's files

- **Place:** [investigation.py](../src/tainttrace/investigation.py), [baseline.py](../src/tainttrace/baseline.py) and [review.py](../src/tainttrace/review.py).
- **Evidence:** the product never runs the first loop. `MethodReviewWorkflow` replaces the only method that starts it. Of the 831 lines in `investigation.py`, 563 belong to the loop, and only the closed evaluation and tests use them. The other parts, such as `InvestigationState`, are used by the present review. The client for Ollama, which the product needs, is in `baseline.py`, a file named after an experiment. The [architecture document](architecture.md#investigation-graph) describes the old graph first and does not say that the application does not use it.
- **Harm:** somebody who wants to change how the application investigates opens `investigation.py`, and changes code that never runs. Every start of the scripted model also loads the loop.
- **Proposal:** the loop moves to a file of its own, for example `first_loop.py`. The shared types stay in `investigation.py`, so **`verdict.py` needs no change**. The Ollama client gets its own file, and `baseline.py` passes the old names on. `ReviewWorkflow.start`, which only the experiment and tests use, moves to the experiment. One paragraph in the architecture document says which part is alive.
- **Risk and protection:** saved cases. They are stored as plain data without class names, so moving a class does not touch them. The recovery tests of both stores check that. The evaluation programs keep working, and their recorded results belong to [older commits](phase-5f-plan.md#what-it-does-not-do).
- **Phase 6:** yes, together with 5.

**Nothing is deleted.** The evaluation code is the evidence for the published results.

### 5. Make the health checks light and honest

- **Place:** `CHECKS` in [container.py](../src/tainttrace/app/container.py), and [compose.yaml](../compose.yaml).
- **Evidence:** the checks of `api`, `worker` and the scripted model each start a new Python process that loads the complete agent software: **1.8 s and about 110 MB, for each check, every 30 seconds**. A process that loads only an HTTP client needs about 0.1 s. This was measured on Windows, and the containers can differ. The check of `api` only tests that it refuses a request without a session, so it stays green when the database is gone.
- **Harm:** on a small machine with two processors, the three checks alone would use up to a fifth of one. And "healthy" promises more than it tests.
- **Proposal:** a small module for the checks that imports only what each one needs. Then decide whether "running" and "ready for work" should be two different answers.
- **Risk and protection:** a check that is always green. The Compose check stops services on purpose, and it gets one case for a stopped database.
- **Phase 6:** yes. Every tool there builds on these checks.

### 6. Give every reason code a text on the website

- **Place:** `labels` in [presentation.ts](../frontend/src/lib/presentation.ts), the codes in [worker.py](../src/tainttrace/app/worker.py) and [jobs.py](../src/tainttrace/app/jobs.py), and the texts of the command line in [review_cli.py](../src/tainttrace/review_cli.py).
- **Evidence:** 8 of the worker's 19 codes have no text, for example `attempts_exhausted`, `case_blocked` and `another_investigation_running`. The page then shows the bare code without its underscores. Two texts, `model_busy` and `worker_busy`, belong to codes that no longer exist. The status filter of the findings has no entry for "Blocked".
- **Harm:** the three lists are kept by hand, and they have already drifted apart.
- **Proposal:** add the missing texts, remove the two old ones, and add a test that compares the lists. The API stays the same.
- **Risk and protection:** only texts change.
- **Phase 6:** no, but Phase 7 builds on these texts.

### 7. Check Python types in CI

- **Place:** all of `src`, starting with the product.
- **Evidence:** `mypy` reports 87 errors in its normal mode, 67 of them in the product. Those that looked like defects were read, and **none is a real defect**. Most say that a value may be empty (24), that LangGraph expects another type (14) or that a text should be one of a fixed list (12). A few show real gaps in an interface: the protocol `Recommender` does not name `capacity`, although the PostgreSQL store calls it.
- **Harm:** the type hints promise more than they prove. A new model class without `capacity` fails only when a job runs.
- **Proposal:** repair the errors of the product in small steps, and then add the check to the Python workflow. The evaluation code stays out.
- **Risk and protection:** a new development tool in the lockfile, which needs its own approval.
- **Phase 6:** no.

### 8. Make shared helpers public

- **Place:** 31 imports of names that start with an underscore, in 14 modules.
- **Evidence:** `method_review.py` alone takes five private names from `review.py`, and `method_evidence.py` builds on the private class `_Lookup`.
- **Harm:** the underscore says "safe to change", but other files depend on these names.
- **Proposal:** give about ten names a public form, in the same step as 4. The names that `verdict.py` imports stay available as they are.
- **Risk and protection:** only names change, and every test covers them.
- **Phase 6:** no.

### 9. One page for settings and logs

- **Evidence:** the settings are spread over two local files, nine environment variables and fixed values in the code. Five of the variables are in no document. [.env.example](../.env.example) names two settings that no program reads, and one of them is a model that the product does not use. The log lines have no time and no level.
- **Proposal:** one table with every setting, its place and its default. Remove `.env.example`, or make it true. Add the time to the log lines of the worker and the API.
- **Phase 6:** yes. Deployment and monitoring both start from such a table.

### 10. A newer Python for Windows

- **Evidence:** Windows uses 3.13.7. The containers use 3.13.18. Python 3.13 now gets only security fixes, and 3.13.17 is the [last version with a Windows installer](phase-5a-review.md#s3-cpython-3137). The known flaws were rated low, because they concern parts that TaintTrace does not use.
- **Proposal:** keep 3.13.7 during the first round, so that a changed test result has only one possible cause. After it, install 3.13.17 in a folder of its own, like PostgreSQL and Node.js, so that other projects keep theirs. Python 3.14 is a later step, after checking that Semgrep and all pinned packages support it.
- **Other dependencies:** no upgrade is recommended now. Newer versions exist for 28 of the Python packages and 5 of the website's, but the advisory check of the Python packages passes, and no change above needs one. TypeScript 7 and `mcp` 2 are large jumps without a benefit here.

## Round A: result

**Finished on December 30, 2026, after the maintainer's approval, in the order 2, 1, 3, 6, 5.** The verdict guard, the evaluation, the database schema, the HTTP API and the security rules are unchanged. No dependency was added.

| | What changed | What protects it |
| --- | --- | --- |
| **2** | Nothing in the product. Tests for three refusals that send an alert to a person, for a worker that loses its lease, for a database restart and for a database error in the status page | Each safeguard was removed once in a copy. The new test failed every time |
| **1** | The worker and the API print the kind and the place of an error, for example `EvidenceError at evidence._java_files:286 > evidence._safe_stat:177`. The code is in [diagnostics.py](../src/tainttrace/app/diagnostics.py) | A secret and a path in the message, in the cause and in a variable never appear |
| **3** | The job list and the page of one job read 12 named columns, and not the imported report | Items, order and pages are the same as with complete rows, also when two jobs have the same time |
| **6** | A text for all 8 missing reasons. The 2 obsolete ones are gone. An unknown reason is shown with its code and a hint. The findings filter has "Blocked" | A Python test compares the codes of the program with the texts of the website |
| **5** | A small module, [health.py](../src/tainttrace/app/health.py), with two questions. `live`: does the program answer? `ready`: can it work now, with its database? Compose asks `ready` | The [Compose check](../scripts/check_compose.py) stops the database. The API is then live but not ready, and no program is started again |

### Measurements

Each pair ran on the same computer with the same data and the same limits.

| | Before | After |
| --- | --- | --- |
| Job list with 15 imports of 1 MB, median of 7 requests | 105.0 ms | **5.4 ms** |
| Job list without imports, median of 15 | 4.8 ms | 4.6 ms |
| Health check of `api` in its container, median of 10 | 1.23 s, 113 MB | **0.20 s, 40 MB** |
| Health check of `worker` | 1.35 s, 123 MB | **0.20 s, 40 MB** |
| Health check of `scripted-model`, which has half a processor | 2.55 s, 113 MB | **0.40 s, 37 MB** |
| Most memory that `scripted-model` used, of 256 MB | 240 MB | **124 MB** |

### Without the database

Docker showed `api` and `worker` as unhealthy after 76 seconds, and as healthy again 30 seconds after the database was back. Both kept running with the same start time and no restart. Before this change, `api` stayed healthy the whole time.

Docker starts a program again only after it has ended, never because of its health status. **A platform that does restart on a failed check must ask `live`, not `ready`.** The worker has no `live` question, because its container ends together with it. A worker that hangs without ending is not detected.

### Tests

| Suite | Result |
| --- | --- |
| Python on Windows | 890 passed, 3 skipped. The audit counted 856 |
| Python in the Linux test image | 889 passed, 5 skipped |
| Website | API types, types, lint, 22 unit tests and build passed. Both browser tests passed |
| Images | Build contexts, contents and limits: no problem |
| Compose | First run **failed**. Second run: 109 checks, 0 problems |

**The first complete Compose check failed.** The scan of the second fixture project ended with `source_unreadable`. Google Drive synchronizes the project folder and had made a temporary hard link to a mounted file. TaintTrace refuses hard-linked files, and that rule is right. The new log line named the place at once. The second run used a copy outside the synchronized folder.

The other first-run failures were mistakes in the new tests or in how a tool was started, and not in the product:

- An alert without CWE-89 is refused one step earlier than the test expected.
- A test compared an identifier with its text form.
- One helper class could not be changed by a test.
- Test data for the website had no `max_attempts`.
- The lease test did not notice when the worker's own check was removed, because the database refuses the result too. Each of the two safeguards has its own case now.
- The build context check was started in a copy without Git.

## Round B: result

**Finished on December 30, 2026, after the maintainer's approval, in the order 4, 8, 7.** The verdict guard, the saved evaluation results, the database schema, the HTTP API and the security rules are unchanged. `mypy` 2.5.0 is a new development tool. No other package was upgraded, and no image contains it.

| | What changed | What protects it |
| --- | --- | --- |
| **4** | The first agent loop is in one file, [legacy_agent.py](../src/tainttrace/legacy_agent.py). Shared parts moved to two small files, [ollama.py](../src/tainttrace/ollama.py) and [redaction.py](../src/tainttrace/redaction.py) | [test_architecture.py](../tests/test_architecture.py) fails when the application imports the evaluation, also inside a function |
| **8** | Names that other files use have no underscore any more | The same test holds the list of the 9 remaining private names |
| **7** | The type errors of the application and of the first loop are repaired. The Python workflow runs `python -m mypy` on Windows | A planted error in either part makes the check fail. The list of unchecked files must match the closed evaluation |

### Before and after

| | Before | After |
| --- | --- | --- |
| Application files that import the evaluation | 7 | **0** |
| Files of the application in the images | 41 files, 9,522 lines | 41 files, **8,249 lines** |
| `investigation.py` | 831 lines, with the first loop | **219 lines**, records and the bounded wait |
| `investigation_model.py` | 182 lines | 59 lines |
| Private names imported from another file | 33 | **9** |
| Type errors in the application | 67 | **0** |
| Type errors in the closed evaluation | 20 | 20, not checked |

### The evaluation is preserved

- **The code behaves the same.** Old and new code ran on 47 alerts. All 575 recorded prompts, schemas, evidence records, loop runs and guard results are identical.
- **Old results give the same scores.** 24 saved development runs were scored again from copies, with the same reports from old and new code. The held-out cases stayed closed.
- **No saved file changed.** All 797 files of the results and data sets have the same checksum as before.
- **The fingerprint of the agent now includes `legacy_agent.py`.** So a new run gets a new fingerprint, and old runs keep theirs. The prompt still has its recorded fingerprint `29e196a0…`.
- **Saved cases continue in both directions.** Old code paused cases at three steps and new code finished them, and the other way round.

### The nine private names that remain

All of them belong to [verdict.py](../src/tainttrace/verdict.py). Its file must stay as it was evaluated, so neither its imports nor its own names can change.

| Name | Used by | Why |
| --- | --- | --- |
| `_lines`, `_JAVA`, `_read_unit` | `verdict.py` | The guard imports them. They are second names for public functions |
| `_lines` | `investigation.py` | Offers the public `citations.lines` under the name that the guard expects |
| `_finding_hash` | `app/store.py`, `phase3.py` | Must give the same hash as the guard. A copy could drift apart |
| `_literal_query` | `experiment.py`, `phase3_score.py` | The evaluation measures this rule of the guard |
| `_RULE` | `experiment.py` | The same |

Not counted here: 22 places call private methods of `RepositoryEvidence`, such as `_read_file`, 12 of them in the application. Two of the 12 are in the guard. Making them public would change the class that holds the reading limits, so they stay.

### The type check

- **No error was a defect that a user could meet,** as the audit had said. Most repairs are annotations. The others are nine checks for values that the program has always relied on, and four casts where a library or the database hides the type.
- **`Recommender` now names `capacity`,** the gap that the audit found.
- **One error is silenced,** on one line of `findings.py`, as the Pydantic manual advises.
- **Functions without annotations are checked too.** This found one more place, also repaired.
- **The check looks at the code as Windows sees it.** Two calls that exist only on Windows would be errors on Linux. One of them is a security rule for source folders, so both stay as they are. The Linux tests run the same code.
- The stricter mode of `mypy` reports 129 more points. They were not part of this round.

### Tests

| Suite | Result |
| --- | --- |
| Python on Windows | 936 passed, 3 skipped. Round A had 890. The new ones are mostly one border test for each file |
| Python in the Linux test image | 935 passed, 5 skipped |
| Website | API types, types, lint and 22 unit tests passed. Both browser tests passed |
| Images | Build contexts, contents and limits: no problem. The advisory gate has nothing to review |
| Compose | 109 checks, 0 problems, from a copy outside the synchronized folder |
| Measurements of round A | Job list with 15 large imports 5 to 8 ms, health checks 0.2 to 0.4 s. The gains are kept |

**No test of the product failed on its first run.** These first runs did fail, all because of how a check was built or started:

- The browser test in containers failed at its restart step. The copy had no `.venv`, from which the test starts Python on Windows. It passed with a complete copy.
- The first comparison of old and new code differed, because the old copy had other line endings in the Java files.
- Two helper scripts for the comparison and the renaming stopped with a mistake of their own.
- One test command named files that do not exist, so nothing ran. It was repeated with the right names.

## Looked at, and better left alone

| What | Why |
| --- | --- |
| `create_app` with 262 lines | It holds eleven short, independent routes. 98% of the file is tested. Splitting it would make no change easier |
| `_Lookup` with 368 lines | It answers one question, which method a call means. Only its name should change, see 8 |
| `experiment.py` with 806 lines, and the other evaluation programs | They are finished and prove the published results |
| The SQLite and the PostgreSQL store | They share one base class. In all of `src` and `scripts`, only three short passages repeat |
| Opening a case takes 95 ms | It makes two new database connections each time. For one user, that is no problem |
| Reading a project of 250 files for each view | 74 ms in the usual case. The limits of 256 files and 4 MiB keep it small |
| Start of the API and the worker | About 1.6 s and 115 MB each, mostly LangGraph |
| Four of the seven handlers that catch every error | They keep the cause and pass it on. The other three belong to 1 |
| Two search functions in `evidence.py` that only tests use, about 45 lines | Harmless. They can go when somebody works on that file |

## Tests and coverage

The suite ran once, in four parallel parts of under three minutes, on temporary databases only: **856 passed, 3 skipped**.

| Part | Lines and branches reached |
| --- | --- |
| Product, 47 files | 89% |
| Closed evaluation, 7 files | 63% |
| Together | 84% |

The real numbers are higher, because programs that a test starts as a separate process are not counted. That explains most of the gaps in the command line. **The percentage is not a goal.** The gaps that matter are in number 2.

## Notes for Phase 6

These are facts about the present state. No technology is chosen here.

| Topic | Today | Missing | Which exercise would have a real purpose |
| --- | --- | --- | --- |
| Settings | Files, variables and fixed values | One list, see 9 | Deployment automation needs it first |
| Logs | Plain lines on the error output, at most 2 MB for each container | Time, kind and place of an error, see 1 and 9 | **Observability**, after 1 and 9 |
| Health | One check for each service | Light checks, and "ready for work", see 5 | The same |
| Measurements | Job counts and free memory in the signed-in status page | Duration of jobs, number of retries | The same |
| Start and stop | Compose, tested by hand and in CI | A tested restart of single services | Deployment automation |
| Images | Built and checked in CI, published nowhere | A decision about publishing | Deployment automation |
| Infrastructure as code | None. 5E is deferred | A real target | Only when a cloud session is planned again |
| Kubernetes | None | A need. One user and one worker do not have it | Only as a labeled local exercise |

## Implementation plan

Each line is one small commit with its tests, and each needs approval. The full suites run once before the first change and once after each round. The hosted workflows must pass at the end of each round.

| Round | Order | Ends with |
| --- | --- | --- |
| **A. Small and independent** | **2** tests, **1** error place, **3** job list, **6** texts, **5** health checks | Four green workflows |
| **B. Structure** | **4** first loop, **8** public names, **7** type check | Four green workflows, and an updated architecture document |
| **C. Optional** | **9** settings and logs, **10** Python for Windows | The maintainer decides after round B |

Rounds [A](#round-a-result) and [B](#round-b-result) are done and [accepted](#phase-5-closure). Round C was not carried out: item 9 moved to Phase 6, and item 10 stays [deferred](#round-c).

## What was not examined

- The guide for new developers was not followed from a new clone. This belongs to the final release.
- The website was read only in its two largest components, the API client and the texts.
- Nothing was measured inside the containers or on Linux.
- Of the 67 type errors in the product, only those that looked like defects were read closely.

**How it was done:** `mypy` 2.5.0 and `coverage` 7.18.1 ran from a temporary folder outside the project. All databases were temporary. The private databases, the model and Azure were not used.

## Phase 5 closure

The maintainer accepted the audit and rounds A and B, and closed Phase 5, on December 30, 2026. The accepted commit is [`54ba44a763dbc7b389f5da9cbd80ea53db57ea3e`](https://github.com/Aayush-Karthikeyan/tainttrace/commit/54ba44a763dbc7b389f5da9cbd80ea53db57ea3e).

| Checkpoint | State | Record |
| --- | --- | --- |
| 5A. Dependency and platform security | Completed, accepted on December 26, 2026 | [Review](phase-5a-review.md#maintainer-acceptance) |
| 5B. Container images | Completed, accepted for isolated local use | [Review](phase-5b-review.md) |
| 5C. Docker Compose | Completed, accepted for the restricted local scripted demonstration | [Review](phase-5c-review.md) |
| 5D. CI | Completed, accepted on December 28, 2026 for the same use and for CI. One criterion was [waived](phase-5d-review.md#waived-criterion), not met | [Record](phase-5d-review.md#acceptance-record) |
| 5E. Azure demonstration | **Deferred, not completed.** Nothing was created, and the application never ran in a cloud | [Deferral](phase-5e1-readiness.md#deferral) |
| 5F. Code quality | Completed, accepted on December 30, 2026: the audit, [round A](#round-a-result) and [round B](#round-b-result) | This page |

The closure widens no approval. TaintTrace is still accepted for restricted local use and CI only, and not for a public or cloud deployment.

### Final hosted results

All four workflows passed on the accepted commit at the first attempt. The runs started on December 31, 2026 at 00:40 UTC, which was still December 30 for the maintainer.

| Workflow | Result | Time |
| --- | --- | --- |
| [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52872359546), Windows | 937 passed, 2 skipped, 0 failed. The Edge step with its accessibility checks passed | 10:14 |
| [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52872359546), Ubuntu | 935 passed, 5 skipped, 0 failed | 2:14 |
| [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52872359516) | Passed | 0:47 |
| [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52872359514) | Passed: image checks, Compose checks, the Chromium test and the cleanup | 5:03 |
| [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52872359481) | Passed: secrets in the current files, all four images, dependencies and runtimes | 1:48, the longest of three jobs |

The results of the steps and the pytest counts were read on GitHub's public pages. The other logs need a sign-in and were not read.

### Round C

Neither of the two optional items was carried out.

| Item | Decision | Reason |
| --- | --- | --- |
| [9. Settings and logs](#9-one-page-for-settings-and-logs) | Moved to Phase 6, checkpoint 6A | Dashboards and deployments both need it first |
| [10. Python for Windows](#10-a-newer-python-for-windows) | Stays deferred | It is an upgrade, not infrastructure work. The [accepted risk](phase-5a-review.md#accepted-risks) stays, and is looked at again by January 26, 2027 |

### Known limits

**Security**

- The findings in Debian packages, in the Go library of the PostgreSQL image, and in `mcp` and `wcmatch` stay open. They are [accepted](phase-5d-review.md#advisory-exceptions) with an end date, not repaired.
- Debian has not confirmed that `less` is not affected. The report to Debian is a draft and was not sent.
- Windows still uses Python 3.13.7, with [known flaws](phase-5a-review.md#s3-cpython-3137) in parts that TaintTrace does not use.
- The Compose passwords are unencrypted files, protected by the rights of the Windows account. Whoever may use Docker on this computer has the rights of an administrator.

**Checks**

- Nobody has seen the hosted Frontend workflow report a failure.
- The Windows lockfile has versions without checksums.
- The type check sees the code as Windows does. 20 errors in the closed evaluation are not checked.
- The images were tested on x86-64 only. They are not published or signed.

**Operation**

- There is no automatic backup, neither of the private database nor of the Docker volume.
- Settings and logs are spread over several places, and the log lines have no time.
- On Windows, the port check does not notice a program that listens on all addresses.
- The two existing local databases were not searched for decisions that the repaired [recovery defect](phase-5e1-readiness.md#defect-an-unfinished-case-after-a-crash) may have hidden.

**Product**

- TaintTrace is built for one trusted user. A restart of the API ends every session.
- The evaluation of the local model [missed its target](evaluation.md#phase-32), with 22 supported verdicts of the 26 needed. That result is final.
- The project has no license yet.

### Dates

The Security workflow turns red when an approval ends, and also when a new advisory appears. While it is red, nothing is released.

| Date | What must be looked at |
| --- | --- |
| Every Monday, next on January 4, 2027 | New low and medium advisories, [together](../SECURITY.md#advisory-maintenance) |
| Before **January 11, 2027**, 00:00 UTC | The [not-affected review](phase-5d-review.md#checkpoint-5d4b) of `less`. It also ends when OSV changes its record |
| Before **January 26, 2027**, 00:00 UTC | All other approvals: 271 advisories in 1,252 image entries, and the seven findings in `mcp` and `wcmatch`. Also Python 3.13.7 on Windows, which the workflow does not watch. OpenSSL [plans its releases](https://openssl-library.org/news/secadv/20261229.txt) for the same day |

### Open privacy checks

No private data is known to be public. These checks are still open.

| Check | Who | Needed before |
| --- | --- | --- |
| A cloud drive synchronizes the project folder. Find out whether private, ignored files were copied there too. If so, stop the synchronization first and delete the copies only then, because a deletion can otherwise reach the local files. Then replace the local passwords | Maintainer | The first backup, in checkpoint 6C |
| Search the complete Git history for secrets. CI searches the current files only | Not started | The final release |
| Private vulnerability reporting on GitHub is switched off. Checked on December 30, 2026 | Maintainer, in the repository settings | The final release |
| Look at every picture and video before it is published. Pictures of the Windows browser test must [never be published](release-readiness.md#findings), because a script wrote answers that carry the name of a real model | Maintainer | Each publication |

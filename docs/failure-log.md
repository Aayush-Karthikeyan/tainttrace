# Failure log

| Check | Observation | Resolution |
| --- | --- | --- |
| Phase 1A Windows setup | The restricted process could neither bootstrap pip in temporary directories nor access the Windows certificate store during native Semgrep startup. | Used approved normal Windows permissions for the project-local environment and fixture scans. No WSL2 or Docker setup was needed. |
| Phase 1A Java fixtures | Semgrep initially applied ignore patterns from outside the intended scan root and analyzed zero files. CE also returned `requires login` in the finding's `lines` field. | Set the requested directory as the Semgrep project root, verified both fixture paths in live output and treat the placeholder as missing source text. |
| Phase 1B source acquisition | The full archive exceeded the 12 MiB transfer cap. | Fetched only the pinned CWE-89 Java files, about 1.8 MB of source, for label-independent family grouping. Retained only the 20 frozen development files. |
| Phase 1B Ollama smoke | All three responses matched the JSON schema. One citation failed exact source checking and two responses lacked a citation on the alert range. | Retained all three for review. Structured output validation and source evidence checks are separate. |
| Phase 1B Ollama comparison | The model proposed retaining all 21 alerts. Only one proposal had valid, in-range evidence. | Routed 20 alerts to review and recorded the failure reasons. The baseline left the Semgrep review queue unchanged. |
| Phase 2C loopback smoke | Two trial requests picked an incorrect source line or method-name column. Both runs stopped in review. | Keyed excerpts by original line number and restricted model requests to line-based lookups. Multi-call lines stay ambiguous. |
| Phase 2C final loopback smoke | Qwen resolved `sanitizeForSql` and then asked for more evidence at the two-call smoke limit. The run took 19.26 seconds. | The graph stopped with `model_call_budget` and `NEEDS_REVIEW`. The deterministic fixture test covers the full proposal path. |
| Phase 2D stale review | Changing a cited file, changing another Java file, or adding a Java file after interruption invalidated the snapshot digest. | The test submissions remained pending and recorded `source_unverified`. |
| Phase 2D late work | A blocked operation can still hold a thread after its waiter times out. | Hold a shared worker slot until the operation exits. A saturated pool routes new work to review and discards results from operations whose wait expired. |
| Phase 2E interrupted run | The evidence reader rejected the snapshot after Windows reported a hard link. The first run stopped with 14 of 24 records saved. | Moved the scanned copy to a fresh temporary directory. Added `resume`, which checks the snapshot, scanner, model and configuration bindings before finishing missing records. Kept the run and repeated the experiment cleanly. |
| Phase 2E agent lookups | In both runs Qwen asked to resolve `executeQuery` on the alert line for all six alerts. The graph stopped with `unresolved_helper` and read no helper body. | Corrected in 2E.1. The application lists candidate calls and library calls cannot be selected. The original runs are kept. |
| Phase 2E baseline acceptance | In the first run B accepted `TRUE_POSITIVE` for line 23, whose helper returns only constants. In the clean run the same verdict failed citation checking. | Unresolved. Citation checks confirm quoted text and do not confirm the conclusion. Both outcomes are reported. |
| Phase 2E reply variation | Three of B's six replies changed between runs with temperature 0, a fixed seed and identical contexts. | Reported both runs. Phase 3 should repeat each arm. |
| Phase 2E output limit | C's reply for line 18 reached the 180-token limit in both runs. | Sent to review and counted as a model error. The limit was left unchanged. |
| Phase 2E.1 early abstention | With readable helpers listed, Qwen asked for review on its first reply and read none. This happened on every alert with a relevant helper. | Design 1 kept as measured. The graph now returns such a verdict once. Retrieval is therefore graph-enforced and is reported separately. |
| Phase 2E.1 wasted retry | The first version of that retry still offered source reading. Qwen asked for lines already in the evidence on all four retries. | Design 2 kept as measured. The retry now offers only the missing evidence. Helper source was then read on 7 of 9 alerts. |
| Phase 2E.1 reasoning after retrieval | Qwen quoted a helper's body and stated that the body was unavailable, on lines 18, 23 and 46. | Unresolved. No decisive verdict was given in any arm D run. No further prompt or graph change was made. |
| Phase 2E.1 output limit | Four of eight replies on the new alerts reached the 180-token limit under design 3. | Sent to review. The limit was left unchanged so that runs stay comparable. |
| Phase 2E.1 benchmark compatibility | On 21 development alerts the finder listed no readable helper, because every class extends `HttpServlet` and the benchmark helper sources were not captured. | Partly corrected in Phase 3. The [narrow change](evaluation.md#compatibility-change) makes a helper with an argument reachable on 9 of 21 alerts. |
| Phase 2E.1 walkthrough copy | The evidence reader rejected fixture files copied under `artifacts/` as hard-linked. The extra link had gone a moment later, which suggests a sync or scanning tool. | The walkthrough uses the Windows temporary folder, as the experiment runner does. |
| Phase 3 settings | None of four preset settings gave a decisive verdict with valid citations on 21 alerts. Added guidance changed every answer to `TRUE_POSITIVE` or a cut-off reply. | Unresolved. The longer output limit was selected because it removed cut-off replies. |
| Phase 3 development gate | D read a helper with an argument on 0 of 9 alerts. The first reply was always a verdict, and the helper was first listed on the last call, which may only give a verdict. | Unresolved. Held-out evaluation is blocked. No prompt or graph change was made. |
| Phase 3 gate count | The reachable count was first recorded as 11 and included two alerts that reach only a helper without arguments. | Corrected to 9 in the report. The threshold of 6 was kept. |
| Phase 3.1 model gate | Neither Qwen nor `gpt-oss:20b` gave a decisive verdict with valid citations on 21 alerts. `gpt-oss:20b` usually cited the line that builds the query and not the reported line, even when told the rule. | Unresolved. Stage 2 did not run. The citation check was not relaxed. |
| Phase 3.1 cut evidence | A fixed excerpt ended inside a helper method, and `gpt-oss:20b` dismissed a vulnerable alert from the visible half. | Unresolved. The alert would have stayed in review. Evidence should hold whole methods or say that it is cut. |
| Phase 3.1 memory | Free memory fell to 0.6 GB while two models were loaded during a switch. | Fixed. The runner frees every loaded model before it starts. |
| Phase 3.2 validation gate | `gpt-oss:20b` gave 22 supported verdicts on 52 alerts and needed 26. It had passed on the 21 development alerts. | Unresolved. The phase stopped. No prompt, threshold or setting was changed and the run was not repeated. |
| Phase 3.2 redacted quotes | The citation check needs a quote to match both the redacted and the original text. A quote that holds a redacted name can never pass. This was the first fault in 11 of 18 failed citations. | Fixed after the evaluation closed, in both the graph and the method review, with [regression tests](../tests/test_citations.py). The official result was not changed. An exploratory rescore gives 25, which still fails. |
| Phase 3.2 missing source | 21 of 52 validation alerts depend on reflection or on a library that is not in the snapshot, against 4 of 21 in development. | Works as designed. The gap is named and the alert goes to review. |
| Phase 3.2 reasoning error | With complete evidence and exact quotes, `gpt-oss:20b` dismissed a vulnerable development alert. It did not count a request parameter's name as request data. | Unresolved. The guard did not accept it. Exact quotes do not show that the reasoning is right. |
| Checkpoint 4A lost replies | The earlier review workflow saved its first state only after the whole investigation, so a crash lost a finished model reply. | Fixed in the new workflow. Tests kill a real process during and after the model step. |
| Checkpoint 4A unreadable files | One Java file that cannot be parsed makes every alert in the project incomplete: 6 of 8 fixture alerts were complete before, 0 of 8 after. | Known limitation, [measured](architecture.md#one-unreadable-file). `review check` names the files. Alerts go to review. |
| Checkpoint 4A cautious gaps | On the fixtures, a counter in an unrelated logging helper is reported as missing code, because the helper receives the same variable as the query. | Accepted. It can only send more alerts to review. |
| Checkpoint 4B weak test | The first test of two simultaneous decisions also passed with the lock removed, because the decisions rarely overlapped. | Fixed. The test forces the overlap, and it fails without the lock. |
| Checkpoint 4B two stores | SQLite and PostgreSQL have separate locks, so two investigations could load the model at the same time if both stores are used at once. | Known limitation. The application will use PostgreSQL only. |
| Checkpoint 4C circular import | `security.py` imported `ApiError` from `errors.py`, which imported `security.py` for the headers. Start-up failed. | Moved the security headers into `errors.py`. Both modules keep their own job. |
| Checkpoint 4C hidden import error | The `python -m tainttrace` dispatcher caught an `ImportError` and printed a message about missing packages, which hid the real cause. | Removed the wrapper, so the real error shows. |
| Checkpoint 4C payload nulls | SQLAlchemy stored Python `None` in the `payload` column as JSON `null`, which broke the job check that scan jobs have no payload. | The column now uses `none_as_null=True`. Found by the queue tests. |
| Checkpoint 4C missing lock folder | The first run of the lock code failed with "unable to open" because the folder did not exist. Child test processes also used the real lock file. | The lock creates its folder. An autouse fixture points the lock at a temporary file through `TAINTTRACE_HEAVY_LOCK`. |
| Checkpoint 4C blocked health check | `/health` waited about 2 seconds for the model server, which was stopped, so the health route was slow whenever Ollama was down or slow. | The model check runs in a background thread, refreshed at most every 10 seconds. `/health` returns the last known state at once. |
| Checkpoint 4C connection exhaustion | Each test opened engines that were never disposed. PostgreSQL allows 30 connections, so later tests failed with `database_unavailable` at random. | Tests dispose every engine they create. The PostgreSQL test files now run one after another, not in parallel. |
| Checkpoint 4C empty test split | The check script's SQLite split used the keywords `retain or dismiss`, which no test name has, so one part ran zero tests. | The split now uses the real parameter names. |
| Checkpoint 4C stray helper module | A helper script was run from the system temporary folder, where an unrelated `types.py` shadowed the standard library. | Scripts now run from the scratchpad with `python -I`. The unrelated file was left in place and not deleted. |
| Checkpoint 4C.1 imported alerts | Every imported alert failed twice with `case_blocked`. The case worked out its scan facts again and used the digest of the alert, while the saved scan holds the digest of the report. The only import test used an empty report. | A case copies the facts of its saved scan. A test follows a real alert from import to a decision and a restart. |
| Checkpoint 4C.1 wrong line in the view | Both displays split source with `splitlines()`, which also splits at characters such as U+2028. With two of them in a comment, the alert mark was on the wrong line. | Both displays use the line rule of the citation check. |
| Checkpoint 4C.1 moved alert | Found while correcting the row above. Semgrep counts line feeds only, and Java also counts a lone carriage return. One carriage return in a comment made an alert point at the harmless query above it. | Such an alert stops with `ambiguous_lines` and goes to a person. Checked with a real Semgrep run. |
| Checkpoint 4C.1 second page | Every `next_cursor` that the API returned answered 500, because a time and an identifier were compared as text. Only the first page had been tested. | The values are compared with the types of their columns. The tests read every page. |
| Checkpoint 4C.1 edited source | A project edited between the scan and the investigation gave `case_blocked` twice, with no useful advice. | The job fails at once with `source_changed`, before a case is opened. |
| Checkpoint 4C.1 plain 500 answers | A dropped database connection, a missing folder or a crafted cursor gave a plain 500 without the error body or the security headers, and a trace in the server log. | Every failure has the same body and headers. Only the type of the error is printed. A dropped connection is replaced. |
| Checkpoint 4C.1 hidden failures | A job that failed or waited after its first saved step was shown as `in_progress` with no reason. | The state and the reason of the job are part of the view. |
| Checkpoint 4C.1 Ctrl+C | The worker promised to finish its job and did not. Two stops made the job fail. A real test also showed that Windows stops Semgrep at the same moment. | The first Ctrl+C lets the job finish, and Semgrep runs in its own group. |
| Checkpoint 4C.1 dropped import | An import during a scan answered 200 with the scan's job, and the report was lost. | A different request is refused with `409 project_busy`. |
| Checkpoint 4C.1 repeated investigations | Asking again after a failure opened a new case and asked the model again. Asking again while a case waited for a person opened a second one. | The open case is returned or continued. Migration 0004 allows a new job for the same case. |
| Checkpoint 4C.1 stale AI result | After the source changed, the evidence was hidden, but the quotes still said `matches_source`. | The recommendation, the quotes and the guard result are hidden too. Decisions stay. |
| Checkpoint 4C.1 endless retries | An error before the attempt was counted repeated for ever. | Every failure and every lost lease uses up an attempt. |
| Checkpoint 4C.1 small worker faults | The heartbeat stopped for good after one database error. A finished case could have a failed job. A saved reply waited for the model. Starting an existing case again destroyed its record. | Each one is corrected and has a test. |
| Checkpoint 4C.1 model freed too early | Found while correcting the row above. The check before a job could free a model that another review was using. | The check holds the heavy lock. |
| Checkpoint 4C.1 weak tests | Twelve of twelve safeguards could be removed without a failing test. The report of 4C claimed more coverage than there was. | New tests cover each guarantee. 51 mutation probes ran on scratch copies, and 50 were caught. The other one removes the second of two checks for the same rule ([details](phase-4-plan.md#mutation-probes)). |

Benchmark evaluation begins in Phase 1B. For each verified failure, record the run and case IDs, expected and observed outcomes, affected evidence or tools, cause, remediation and regression check. Record unresolved failures alongside fixes and redact private references.

## Checkpoint 4D frontend

| Situation | Observed result | Change |
| --- | --- | --- |
| npm lint dependency resolution | The Next.js ESLint convenience config still included plugins with ESLint 9 peer ranges. ESLint 9 then reported that it was unsupported. | Use ESLint 10 with the Next.js rules, React Hooks rules and TypeScript rules directly. The audited lockfile resolves with strict peer checks. |
| Pytest preflight | The managed session denied access to pytest's default temporary directory. | Run pytest with a fresh isolated temporary directory and permission to launch its private test cluster. |
| Health and current evidence | The earlier API had no worker presence, scan origin or exact quotation columns for the browser. | Read worker presence from PostgreSQL, return scan origin, and expose only validated source columns. Source changes continue to suppress stale results. |

## Checkpoint 4E

| Observation | Result | Change |
| --- | --- | --- |
| Reload after an uncertain review | The pending request ID was lost with the page. | Keep a tab receipt and reconcile against recorded events before retrying with the same ID and fields. |
| Direct API request limit | A benign oversized login request was already parsed before field validation. | Cap small JSON bodies before parsing and document HTTP 413. |
| Blocked checkpoint | The browser showed empty history despite recorded review events. | Show the scoped, append-only PostgreSQL history with the blocked decision state. |
| Occupied production ports | The live site used ports 3000 and 8000. | The launcher refuses conflicts, and scripted verification has separate test ports. |
| Real model thermal behavior | The maintainer reported 98 degrees C and throttling in the saved live demonstration. | Record the demonstrated result and use scripted replies for all remaining verification. |
| Dependency advisory review | PostgreSQL 17.9, pip, MCP and wcmatch have applicable version advisories. | Document the pending maintenance, version constraints and relevant code paths. |
| Build and live frontend overlap | The existing Next.js process held the prior asset index while a build replaced the output directory. Two requests returned HTTP 500. | Browser verification now builds into its own ignored directory. Regular startup checks occupied ports before rebuilding. |

## Checkpoint 5A

| Check | Observation | Resolution |
| --- | --- | --- |
| Runtime versions | The 4E review checked packages and PostgreSQL. It did not check Node.js or CPython, and both are behind their security releases. | Added both to the 5A review. The Phase 5 plan checks runtime versions in CI every week. |
| Memory check on Linux | `free_memory()` returns "unknown" outside Windows, and unknown counts as enough. The 16 GB rule would be off in a Linux container. | Not a fault in the supported Windows setup. Recorded as a requirement for 5C. |
| Lockfile description | The 5A review said that `requirements-win.lock` contains hashes. It has version pins only. The error was found in an independent check by the maintainer. | Corrected the documents. No installation from this file is described as hash-verified. Linux lockfiles with hashes belong to 5B. |
| PostgreSQL download | The approved build 17.12-1 was no longer the current one. EDB had published builds 2 to 4 with security updates for bundled libraries. | Read EDB's change log and used build 4 of the same PostgreSQL release. |
| Program folder setting | `TAINTTRACE_PG_BIN` lasts for one terminal. The next one would have used 17.9 again without a message. | Added `.local/app/tools.json` for the same setting. A wrong folder stops with an error, and tests cover this. |
| Browser test folder | The browser test services ran from `frontend` and would have missed the new file. | They now change to the repository root first, as the launcher does. |
| Precautionary `REINDEX` | The review suggested rebuilding the private indexes. The release notes name index types that the database does not use. | Checked every index on a copy, found no fault, and did not rebuild. |

## Checkpoint 5B

| Check | Observation | Resolution |
| --- | --- | --- |
| Build context | The first allowlist named the folder `src`. That admitted every file below it, including a planted `src/other/Secret.java`. | The list now names file types and single files. A check plants 46 private names and asks Docker what it accepts. |
| Image inspection | The first version reported 36 false problems, because a public package has a folder named `datasets`. | The folder rule skips third-party package folders. The rule for private file names still covers them. |
| Test image | PostgreSQL could not create a cluster on Linux. Debian keeps one sample file outside the folder that was copied. | The test image copies the whole folder. The deployed images were not affected. |
| Linux test run | A 1 GB temporary memory disk was too small for about 100 test databases. | The tests use a temporary Docker volume, which is removed afterwards. |
| Windows-only test | The folder permission test called `icacls` and failed on Linux. | It checks Unix modes there. A new test covers linked folders on Linux. |
| Stop signal | The image test expected exit code 0 from the API and got 143. | Uvicorn shuts down cleanly and then repeats the signal. This was confirmed with a small program, and the test accepts it. |
| Resource estimate | Downloads were 820 MB instead of 630 MB. Docker's disk file grew by 8.7 GB instead of at most 5 GB. This was noticed at the final measurement. | Recorded the real numbers. Later checkpoints measure the disk file after every build and stop at the approved limit. |
| Memory check on Linux | Still open: unknown free memory counts as enough. | A mandatory acceptance criterion of 5C. No real model runs in a container before that. |

## Checkpoint 5C

| Check | Observation | Resolution |
| --- | --- | --- |
| Memory check on Linux | Unknown free memory counted as enough, so the 16 GB rule was off in a container. | Unknown is refused on every system. Containers cannot contact the real model at all. Tests cover unknown, too little and enough memory. |
| Way out of the website network | Address translation was switched off to close the published network. On Docker Desktop the website could still reach the internet and programs on Windows' own `127.0.0.1`. | Gave the network a default route that leads nowhere. A test tries the internet and a harmless Windows program from every container. |
| Cross-file fixture | Its scan failed, because two mounts were joined to one project. TaintTrace refuses a project on several file systems. | Kept the refusal. The fixture is one mount now, and its expected answers are covered. |
| Existing model tests | Several tests passed "unknown memory" as a shortcut and would have hidden the rule. | They name an amount now. New tests expect the refusal. |
| Image size after a change | Each code change copied all packages into a new layer. That was one cause of the storage growth in 5B. | Packages and application are separate layers. The rebuilds did not enlarge Docker's disk file. |
| Browser test settings | The first settings file for the container test also built and started the native test website. | The container test has its own complete settings. |
| Project change in the browser | The container browser test passed once and then failed. A click on Scan project directly after a project change still used the previous project. The fault is older than 5C. | The buttons are disabled until the page has changed. The test delays the change on purpose. |
| Stop of the scripted service | One of two complete runs ended with exit code 137. With 128 MB, a health check pushed the container to its limit thousands of times, and the stop became too slow. | Reproduced it, raised this limit to 256 MB, and got 20 clean stops of 20. The check script now fails when any service reaches its memory limit. |
| Phase 5C PostgreSQL preflight | Docker Desktop had the exact digest, but `postgres:17.12-trixie` was missing and preflight suggested building all images. | Check the digest and tag separately. Preflight gives the exact tag or download command and stays read-only. Docker engine failures keep their own error. |
| Phase 5D native Docker verification | Docker Desktop exercised VM networking. Host reachability through native Linux bridge addresses is still unverified. | CI opens a temporary listener on each fixture bridge gateway and checks reachability on Ubuntu. Record the actual hosted result before 5D acceptance. |

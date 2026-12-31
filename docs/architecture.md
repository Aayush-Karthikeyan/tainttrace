# Architecture

## Local MVP

The Python CLI runs Semgrep Community Edition 1.190.0 on one authorized, stable local directory and imports existing CE JSON. The bundled Java rule is a syntactic check for direct string concatenation in an `executeQuery` call. It checks neither receiver types nor how values reached the call. The planned investigation scope is SQL injection (CWE-89), direct JDBC calls and helper calls that resolve statically to a single definition. Defer runtime dispatch, reflection, framework-generated code and deeper call chains. Route cases with unresolved critical behavior to review.

The normalized finding contains a scanner name, rule ID, relative path, source range, severity, message and optional CWE identifiers or snippet. Its ID is derived from scanner, rule, path and range and is stable for the same location. Investigation records pair it with a caller-supplied snapshot ID and hash-bound evidence. The importer accepts saved reports without reading any cited source files. [Semgrep JSON reference](https://docs.semgrep.dev/semgrep-appsec-platform/json-and-sarif)

The runner disables Git targeting, metrics and version checks, uses a bundled rule and isolates scanner settings. The scan subprocess has a 60-second timeout and a five-second per-rule, per-file limit. Source directories may contain plain Semgrep ignore patterns. Directives and linked paths are rejected before the scan. The report records the paths Semgrep actually scanned, since ignore patterns and scanner limits can reduce coverage.

The benchmark runner uses a separate, digest-verified ruleset and retains per-file scanner coverage
and errors. It maps alerts to frozen development paths and SQL call-site lines. The conventional
baseline sends one redacted, line-numbered source excerpt and the alert location to loopback Ollama
per finding. Only the scorer reads the labels. The model's structured verdict and citations are
validated locally. A dismissal requires cited evidence on the alert line and a supported direct
literal query pattern. Other dismissal proposals enter human review, along with invalid responses,
timeouts and insufficient evidence.

## Two parts in one package

The package holds the application and the closed evaluation. The application never imports the evaluation.

```
Application, 41 modules                          Closed evaluation, 9 modules
------------------------------------------       ------------------------------------------
scanner, evidence, Java lookup                   first agent loop      legacy_agent
complete-method review       method_review  <──  single-prompt test    baseline, baseline_run
verdict guard, human review  verdict, review     benchmark cases       benchmark, benchmark_run
stores, API, worker          app/                experiments, scores   evaluation, experiment,
command line                 cli, review_cli                           phase3, phase3_score
```

- **One list draws the border:** the `src/` lines in [.dockerignore](../.dockerignore). The images leave these files out.
- **[test_architecture.py](../tests/test_architecture.py) checks it.** It fails when the application imports a file of the evaluation, when a new file belongs to neither part, or when a module imports a private name from another one. Nine private names are allowed. All of them belong to the verdict guard, whose file stays as it was evaluated.
- **Shared parts are small:** `ollama.py` sends bounded requests to the local server, `redaction.py` hides comments and benchmark names, and `investigation.py` holds the record types and the bounded wait.
- **A type check covers the application and the first agent loop.** The other eight evaluation files are left out, because they are finished. The settings are in `pyproject.toml`.

## Investigation and review

Checkpoint 2A adds `RepositoryEvidence` for a caller-authorized, stable local Java tree.
It enumerates Java files, reads one-based inclusive line ranges and retrieves identifier
and candidate declaration matches. Each structured span carries a repository-relative
path, exact source text and a SHA-256 digest of the original file bytes. Reopening a
reference verifies the full file digest, including changes outside the captured span.

Defaults cap operations at 4,096 visited entries, 256 Java files, 256 KiB per file,
80 lines per span, 4 MiB of source read per search, 20 matches and 32 KiB of serialized
output per call. Search results flag truncation. An incomplete search or several candidates
cannot establish a unique declaration. Lookup covers simple identifiers and common
method headers. It does not resolve imports, overloads or call targets.

The reader excludes hidden paths, scorer and credential directories, and common generated
trees. It rejects traversal, links, Windows reparse points, re-aliased excluded paths and
nonlocal Windows drives. File identity checks surround reads. Use a stable snapshot in
an access-controlled tree. The reader does not provide an OS sandbox against a process
rewriting that tree concurrently. Source text is untrusted evidence, and path exclusions
do not redact credentials embedded in allowed Java files.

For a local smoke test in Git Bash with the project environment active, read the invocation
in the controlled Java fixture:

```bash
python -c 'from pathlib import Path; from tainttrace.evidence import RepositoryEvidence; r = RepositoryEvidence(Path("tests/fixtures/java")); s = r.read_span("ConcatenatedQuery.java", 6, 6); assert r.read_reference(s.reference) == s; print(s.model_dump_json(indent=2))'
```

Checkpoint 2B adds a Tree-sitter Java parser and cross-file resolver. The parser builds a
syntax tree from the bytes supplied by the evidence reader. The resolver indexes top-level
classes and their declarations, then finds the invocation at the requested line and optional
UTF-8 byte column. A column distinguishes several calls on one line. Class-qualified calls can
use a fully qualified name, an explicit import or a same-package class. Simple typed locals and
parameters can name instance receivers when the target cannot be overridden.

For overloads, the resolver requires one supported signature with exact inferred argument
types. It follows helper bodies within a default depth of two and a fixed limit of sixteen
examined calls. The caller can request at most four levels. Each resolved edge includes the
callee's source text and hash-bound reference. An active-method set catches recursive paths,
and incomplete children propagate to the parent result. The existing evidence limits also
apply to parser input, implementation spans and the combined result.

Tree-sitter provides syntax, and the resolver supplies the limited Java lookup rules.
One reviewed superclass, `HttpServlet`, is accepted under the narrow rule below. Other inheritance,
wildcard and static-import lookup, implicit conversions, varargs and full lexical
scope analysis remain outside the verified subset. Missing code, ambiguity, unavailable
argument types, and unsupported dispatch block a complete resolution. An implementation
span shows what code was retrieved. Proving that it protects a specific call site requires
additional analysis. [Tree-sitter Python](https://pypi.org/project/tree-sitter/0.27.0/) ·
[Java grammar](https://pypi.org/project/tree-sitter-java/0.23.5/)

Run a source-only Java resolution example in Git Bash with the project environment active:

```bash
python -c 'from pathlib import Path; from tainttrace.evidence import RepositoryEvidence; from tainttrace.java_resolution import resolve_call; r = RepositoryEvidence(Path("tests/fixtures/java_resolution")); print(resolve_call(r, "app/Requests.java", 10).model_dump_json(indent=2))'
```

### Investigation graph

**This is the first agent loop. Only the evaluation and its tests still run it.** The application uses the
[persistent review](#persistent-review).

Checkpoint 2C compiles `initialize → initial_context → assess` with LangGraph's `StateGraph`.
A structured evidence request follows `validate_request → execute_tool → assess_evidence`.
New evidence returns to `assess`. A proposal or stopping condition routes to `finalize`.
The graph, its prompt, the action schemas and the Ollama adapter are in `legacy_agent.py`. [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)

`InvestigationState` records the caller's snapshot ID, original finding, objective, hash-bound
spans, helper status, validated model proposal, model and tool events, remaining budget and
termination reason. The authorized reader and model client live outside the state. The ID
identifies a caller-approved stable snapshot. Individual file digests verify captured evidence.

The only model actions are an additional line range in an already evidenced file, a helper
selected from a list the application supplies, or a verdict proposal. Requests use opaque evidence
and candidate IDs. [Helper candidates](#helper-candidates-and-recovery) describes the list, which
replaced line-number lookups in Checkpoint 2E.1.
The model receives cropped, comment-redacted source keyed by original line number. Paths, scanner
messages and scorer labels stay out of the prompt. LangSmith tracing is disabled for each run.

| Limit | Default |
| --- | --- |
| Calls and helper depth | 3 model calls, 6 logical evidence operations, 2 helper levels |
| Context and evidence | 8 KiB of context JSON per model request, 16 KiB cumulative context, 64 KiB cumulative captured evidence |
| Time and graph steps | 90 s per model request, 10 s per evidence operation, 240 s overall, 24 graph steps |

Initial retrieval and final hash verification each consume one evidence operation. Tools can
perform several bounded reads within an operation. Repeated requests are recognized by source
reference and coordinates. Every model call charges the full transmitted context, including
previously seen excerpts. A timed-out operation stops blocking the investigation. An underlying
read or Ollama request may continue in the background, and its result is discarded.

Finalization reopens captured evidence and checks cited text against the exact source and the
model view. Invalid citations, unresolved calls, and exhausted budgets lead to review. All
proposals remain `NEEDS_REVIEW` in 2C. The case record keeps the model's proposal separate from
that disposition. The Checkpoint 2D review workflow checks the completed evidence trace separately.

To try a live smoke run in Git Bash, start the existing local Ollama server with
`qwen2.5:7b` installed. Use the controlled Java fixture:

```bash
python - <<'PY'
from pathlib import Path

from tainttrace.evidence import RepositoryEvidence
from tainttrace.findings import Finding, SourcePosition
from tainttrace.legacy_agent import InvestigationLimits, investigate

repository = RepositoryEvidence(Path("tests/fixtures/java_resolution"))
finding = Finding(
    rule_id="checkpoint-2c-controlled-fixture", severity="WARNING",
    path="app/Requests.java", start=SourcePosition(line=10, col=1),
    end=SourcePosition(line=10, col=5), cwe_ids=("CWE-89",),
    message="Controlled fixture for review of a helper call.",
)
result = investigate(
    finding, repository, snapshot_id="phase-2c-controlled-fixture",
    limits=InvestigationLimits(model_calls=2, tool_calls=4, model_timeout=75, deadline=165),
)
print(result.accepted_verdict, result.termination_reason, round(result.elapsed_seconds, 2))
PY
```

The final controlled run on Ollama 0.40.25 took 19.26 seconds. It used two model calls and two
evidence operations, retrieved `sanitizeForSql`, then stopped in review at the smoke model-call
limit. This measured retrieval and termination on one fixture.

### Verdict guard and local review

`scan_for_review` runs the bundled Semgrep rule on the authorized snapshot. It compares a digest
of the bounded Java inventory and file hashes before and after the scan. The binding records which
normalized findings came from scanned files. An imported finding can be reviewed without a binding.
Automatic acceptance requires the scan binding, a matching Java inventory digest, hash-verified
source, and exact cited text inside the parser-matched operation. The supported rule is a
`java-jdbc-query-concatenation` alert whose complete `executeQuery` argument is a concatenation
of ordinary string literals. The rule can establish that the reported argument contains no dynamic
values. Queries involving variables, method results, escaping, or parameter binding require review.
The guard accepts no automated true-positive verdicts, and a helper-dependent dismissal goes to review
even with a resolved helper. A citation is an address for evidence. The syntax check establishes
the limited security fact.

`LegacyReviewWorkflow.start` completes the bounded evidence investigation of the first loop. A second
`StateGraph` takes its record through `validate_verdict` and, when needed, `await_review`.
The audit record includes the original finding, evidence references and excerpts, model actions
and proposal, budget accounting, scan binding, guard result, review history, and disposition.
A structured interrupt exposes the pending review with its thread ID and revision. A trusted local
caller retrieves it with `get` and supplies a typed `ReviewSubmission` to `submit`. A retain or dismiss
decision rechecks the source snapshot before closure. A defer decision records the rationale and
pauses again. The reviewer decision stays distinct from the guard result.
[LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)

Each submission carries a request ID and expected review revision. Retrying the same request
returns the current record without another event. Conflicting IDs or stale revisions are rejected.
The interrupt node can rerun on resume. It applies only local state changes and performs no model
calls. The evidence investigation finishes before review checkpointing starts. An interruption
during inference requires a fresh investigation.

The caller is responsible for supplying a stable, authorized snapshot. Content hashes verify
the Java files visible to the evidence layer at each check. They cannot lock the tree or detect a
change reverted between checks. Treat source comments and model output as untrusted. The local
operator interface supplies review authority. Anyone with operating-system access to the same
process or database must be trusted. The process allows up to four outstanding bounded worker
operations. A timed-out worker holds its slot until it exits. Late responses are discarded.

Run `python -m pytest -q tests/test_review.py` in the existing Windows environment.

The default `ReviewWorkflow` keeps pending requests in memory. The optional
`open_review_workflow` adapter in `legacy_agent.py` uses the official SQLite saver under `.local/reviews/`. Install the
Windows lockfile or the pinned `review` extra to enable it. After reopening with the same authorized
source directory, look up the investigation ID and submit against the saved revision. One SQLite
database stores checkpoints. A second serializes review submissions across processes. The saver
uses an explicit empty project allowlist for additional MessagePack types and LangGraph's built-in
safe types. The graph stores JSON-compatible records. Keeping completed checkpoints supports audit and retry. The
database stores source excerpts and reviewer rationales in plaintext, including prior revisions.
Protect the whole directory and its backups with local access controls. After the retention period
agreed by the operator, close the workflow before removing the checkpoint directory and any backups
under that policy. [Official SQLite saver](https://pypi.org/project/langgraph-checkpoint-sqlite/3.2.0/)

The restart tests persist a pending review, resume it in a fresh Python process, and replay the
same submission in another process. Both recovery processes are configured to fail if Ollama is
called. Changes to the cited file, another Java file, or the Java inventory keep a dismissal
pending and record `source_unverified`. Run those cases with
`python -m pytest -q tests/test_review.py -k sqlite`.

### Controlled integration experiment

The controlled experiment runner copies a fixed list of fixture sources to a fresh local snapshot,
scans once with `scan_for_review`, and checks the snapshot digest before every arm. Arm A records
the scanner alert. B calls the original single-prompt classifier with its caller-file window.
C looks for the nearest controlled helper assignment in the three lines before the alert, invokes
the Java resolver to depth two, and sends the caller and resolved bodies in one verdict-only
prompt. This assignment convention is specific to the fixtures. D runs the first agent loop
and guard through a SQLite review workflow. An unresolved target remains visible in the tool trace.

All inference runs serially. B, C and D use the same model options. C and D allow 8 KiB per
request. D may use up to 16 KiB across three calls, while C has a single call. Record actual bytes
and tokens because available evidence, message schemas and the number of turns can differ.
The supervisor limits a run to 900 seconds and preserves each completed arm in an atomic JSON
file. A timeout stops further dispatch. The Ollama server may finish an outstanding request after
the supervisor exits. Only the offline scorer reads expected labels. No reviewer is simulated.

A run belongs to a named suite with fixed lines, arms, sources and expected labels. `original` is the
Checkpoint 2E set of six alerts. `requests` adds eight alerts for arms A and D. C is left out there
because its retrieval depends on the original fixtures' assignment convention. C keeps the system
prompt published with Checkpoint 2E, so a change to the agent prompt does not alter it. `compare` places
two runs of one suite side by side, lists every configuration difference and counts the control
contexts and outcomes that stayed identical. `run --arms AD` skips B and C when only the agent changed.
Each run records digests of the agent prompt and of the agent source files, so two designs cannot be
mistaken for each other.

The worker scans a temporary copy of the fixtures. `resume` continues an incomplete run in the same
directory after the snapshot digest, scanner report, model digest, options and limits all match the
saved values. It keeps completed arms, spends only the remaining time budget and stores the earlier
report as `prior-report.json`.

The report scores raw proposals, proposals with valid citations and accepted verdicts separately.
Accepted `TRUE_POSITIVE` decisions and accepted dismissals are each split into correct, incorrect
and unknown-label counts. The offline guard comparison counts cited dismissals with and without the
guard's syntax rule. It is a scoring calculation and changes no recorded decision.

### Helper candidates and recovery

Checkpoint 2C let the model request a helper by line number. In Checkpoint 2E it always chose the
reported JDBC call, whose source is outside the repository, and the run ended. Checkpoint 2E.1 moves
the search for calls into the application. The model now chooses from a list.

```text
captured source -> parser finds calls -> resolver classifies each -> model selects C2 -> helper body
                                                                  -> or proposes a verdict
```

Each time source is captured, `find_candidates` finds the method calls on those lines and classifies
them with the Checkpoint 2B resolver. It reads no implementation at this stage. Two calls on one line
become two candidates, so a shared line is no longer ambiguous.

| Kind | Meaning | Can the model select it? |
| --- | --- | --- |
| `project` | Exactly one supported declaration in the snapshot matches | Yes |
| `ambiguous` | Several declarations could match | No. Shown under `other_calls` |
| `unavailable` | No declaration was found and the receiver is not a known library type | No. Shown under `other_calls` |
| `unsupported` | Dispatch or scope is outside the resolver's subset, such as an overridable method | No. Shown under `other_calls` |
| `library` | The receiver type is known to be in `java.` or `javax.` | No. Shown under `other_calls` |

A call counts as `library` only on positive evidence of its receiver type. An unknown receiver stays
`unavailable`, because project code may be missing. The JSON schema sent to Ollama is built for each
request. It lists the selectable IDs, omits the selection action when there are none, and allows only a
verdict once no model call remains. The graph checks every reply again and does not rely on the schema.

**Relevance.** Each candidate records whether it may share data with the alert. Variables are linked
when one simple statement mentions both, starting from the reported lines. Order and direction are
ignored. Calls in conditions and returns, and calls to methods of the same class, always count as
relevant. This is a heuristic that includes too much by design. It is not a data-flow analysis. A
relevant call that is ambiguous, unavailable or unsupported is *critical*.

**Nothing is dropped silently.** The model sees calls that cannot be read, the lines of relevant calls
outside the excerpt, and a flag when the list may be incomplete. The reviewer sees the same open
questions, plus any relevant project helper that was available and not read.

**Recovery.** A mistaken request can be harmless or critical, and the two are handled differently.

| Request | Result |
| --- | --- |
| A library call, an unavailable call with no link to the alert, or source already captured | Refused without running a tool. The reason goes back to the model once per investigation. A second such request ends with `lookup_recovery_exhausted`. |
| A critical call | The resolver runs, the status is recorded and the run ends with `unresolved_helper`. |
| An ID that was never offered | Ends with `unauthorized_candidate`. |
| A selection beyond the helper depth, or a repeated selection | Ends with `helper_depth_budget` or `repeated_tool_request`. |

**Early verdicts.** The first live run of this design showed a second problem. Qwen stopped asking for the
JDBC call, but it asked for human review immediately, with a readable helper listed and two calls left.
The graph now hands such a verdict back once per investigation (`evidence_follow_ups`, default 1). It does
so only when a relevant helper or line is unread and two model calls remain, one to read and one to judge.
The next request names the missing evidence and offers only the actions that fetch it. The first verdict
stays in the trace as `returned_proposals`. A returned verdict is not an error and gains no authority:
the final proposal passes through the same citation checks and guard.

When one helper is missing, this retry leaves the model a single choice. The application is then
enforcing the retrieval, and the result must not be described as the model deciding to investigate. Set
`InvestigationLimits(evidence_follow_ups=0)` to measure the model's own behavior.

Recovery uses the existing model-call, context and time budgets and adds none. The trace records the
candidates found by each tool call, the selections, and each refusal with its reason. The verdict guard
gained one condition: any refused lookup sends the case to review, so a failed lookup cannot support a
dismissal. It lost none.

**Changed ending rule.** `assess_evidence` still ends a run when a selected helper, or a project call
inside it, cannot be resolved. It no longer ends the run for a library call inside a retrieved helper,
such as `value.length()`. The body that contains the call is visible to the model, and the call is
recorded with its unresolved status. Any helper lookup still blocks automatic dismissal.

**Limits.** Calls inside a class that extends another class are `unsupported`, with one exception. A class
that directly extends an explicitly named `javax.servlet.http.HttpServlet`, with no interfaces or type
parameters, can be examined, because that library class declares no inheritable field or member type that
could hide a name. Such a class is a target only for its own unqualified calls to `private static` methods.
All pinned benchmark cases have this shape. Constructors are not candidates. Chained calls and types from wildcard imports are reported
as unavailable. A call whose argument is itself a call may stay unresolved because the argument type is
unknown. One capture lists at most 16 candidates, nearest and most relevant first, and reports a gap
beyond that.

### Complete method evidence

Phase 3.2 added a single-prompt review in `method_evidence.py`. The evaluation runner and the
[persistent review](#persistent-review) both use it.

1. The application finds the method that holds the alert and the code before the reported call that can affect its
   arguments. Statements are linked when they share a variable, which is wider than an exact data-flow analysis.
2. It supplies the complete method and the complete body of each linked project helper, to two levels, 16 lookups and
   8 KiB. It never supplies part of a method without saying so.
3. Code that can affect the query but has no available body becomes a named gap. This covers unresolved calls,
   constructors, fields, constants and anything over a limit. A gap always leads to review.
4. The scanner location is stored in `scanner_location`, apart from the evidence and from the model's citations. The
   citation check never reads it, so it cannot support a verdict.
5. The model must quote its own evidence. The state then goes to the unchanged guard.

The resolver now follows `new Name().method()` when `Name` is a member class that holds only methods, with no fields,
constructor or supertype. In that case the runtime type is certain. Other member classes stay unresolved.

### Citation check

`citations.py` checks quotations for both the graph and the method review.

1. It reads each cited file again and compares it with the recorded hash.
2. It computes the redacted text again and compares it with the saved text. The saved text is never trusted alone.
3. A quote must be on the named line of the text that the model saw, under the named evidence ID.
4. A valid quote is mapped to its line and columns in the original file. If a hidden name lies inside it, the result
   holds the original text as well.

Each result is stored in `citation_checks`. A failed quote has a reason and no location. The verdict guard keeps its own
separate comparison with the original text, so a quote that holds a hidden name can support a proposal and can never
support an automatic dismissal.

### Line numbers

The scanner's alert, the evidence, the model's quotes and both displays use one rule: a line ends at a line feed, at a
carriage return with a line feed, or at a lone carriage return, as in Java. Other characters that some programs treat as
line ends, such as U+2028, a form feed or U+0085, do not end a line.

Semgrep counts line feeds only. In a file with a lone carriage return, its line number can name other code, even a
harmless query above the reported one. TaintTrace does not guess. Such an alert stops with `ambiguous_lines`, shows no
evidence, and goes to a person.

### Persistent review

Checkpoint 4A connects complete methods, the citation check, `gpt-oss:20b`, the guard and the person in one saved
LangGraph workflow. `MethodReviewWorkflow` extends `ReviewWorkflow`, so decisions, history and locking are shared.

```
collect_evidence ──> recommend ──> check_citations ──> validate_verdict ──> await_review ──> closed
        │                │                                    ▲
        └── cannot read ─┴── no usable reply ─────────────────┘
```

| Step | What it does | If it fails |
| --- | --- | --- |
| `collect_evidence` | Saves complete methods and named gaps | Goes to review. The model is not asked if the reported method is unavailable |
| `recommend` | Checks that the project is unchanged, then asks the model once | Goes to review without a recommendation and with the reason |
| `check_citations` | Compares each quote with the source | The recommendation is marked unsupported |
| `validate_verdict` | Runs the unchanged guard | The reason is recorded |
| `await_review` | Waits for a person | A decision against changed source is recorded as rejected |

**Recovery.** SQLite saves the state after every step, before the next one starts. `resume` continues with the first step
that has no saved result. If the process stops after the reply is saved, the model is not asked again. If it stops while
the model is answering, or in the moment before the reply is saved, that one question is repeated. The result of a step
and its checkpoint are two writes. If the process stops between them, the saved record names the next step.

**Decisions.** The guard can recognize a query made only of fixed text. In this workflow that is information for the
reviewer and closes nothing. The earlier `LegacyReviewWorkflow` still closes such a case itself, and its behavior and the
guard are unchanged. A decision on an unfinished case is refused and never starts the model. A decision and its checkpoint are
one write, so a crash leaves both or none, and the decision is read back before it is confirmed.

**The model.** `local_model.py` accepts only the evaluated `gpt-oss:20b`, by digest, with the evaluated settings and
prompt. A test compares the request with the evaluated one. Loading needs 16 GB of free memory. Other models are freed
only when memory is short, and another model is never used instead. Each record holds the model digest, the prompt hash,
the time and the token counts.

**One at a time.** A lock file allows one investigation for each case directory. Windows releases it if the process stops.

**Display.** The command line shows missing code and evidence before the recommendation. Control characters and
right-to-left marks from source or model text are shown as codes, so they cannot change the terminal. Evidence is hidden
when the project no longer matches its snapshot.

### PostgreSQL store

Checkpoint 4B adds a second place to save reviews, for the planned application. `review --postgres` uses it. The SQLite
store stays the default and did not change. Both run the same workflow, and the same tests run on both.

**The words.** PostgreSQL is a database server: a program that keeps tables and answers questions about them. A *schema*
is a named group of tables. A *migration* is a numbered step that changes the tables, so every database can be brought
to the same version. A *transaction* is a group of changes that happens completely or not at all. A *role* is a database
account with its own permissions.

#### A private server

`python -m tainttrace db init` creates a server in `.local/postgres/` with the installed PostgreSQL 17 programs. It
listens on `127.0.0.1:54329` only. Every start, stop and status command names that folder, and no command addresses a
Windows service, so another PostgreSQL on the computer cannot be changed from here. The folder can be opened by the
current Windows account, the system and administrators.

Passwords are random and stay in files in that folder. Addresses and error messages never contain them. The server log
holds error codes and rule names, without SQL statements or stored values. Page checksums are on, so PostgreSQL notices
damaged files.

| Role | Used for | Can do |
| --- | --- | --- |
| `tainttrace_admin` | Creating the server, roles and database | Everything on this private server |
| `tainttrace_owner` | Migrations | Change the two schemas |
| `tainttrace_app` | Every review | Read and add rows. Change progress columns of `investigations` and `jobs`. It cannot delete, and it cannot change scans, findings or decisions |

A trigger also refuses changes to scans, findings and decisions by the owner role.

#### Two schemas

| Schema | Tables | Managed by |
| --- | --- | --- |
| `langgraph` | The saved state after each step (checkpoints) | LangGraph's `PostgresSaver` |
| `tainttrace` | `scans`, `findings`, `investigations`, `review_events`, `jobs` | Alembic migrations in `app/migrations/` |

`investigations.record` holds the complete engine record: source hashes, scan binding, evidence, gaps, citation results,
model identity and decisions. Its other columns are for lists and filters. The record is stored as `json` and not as
`jsonb`, because `jsonb` refuses some characters that a model can produce. `jobs` has rules and tests, and no worker
uses it until 4C.

#### Checkpoints decide, tables follow

LangGraph writes its checkpoint through its own connection, so a checkpoint and the table rows cannot share one
transaction. The checkpoint therefore decides what is true, and the rows are a copy of it:

| Situation | What happens |
| --- | --- |
| Rows are missing | They are built again from the checkpoint |
| Rows are behind | They are checked against the older checkpoint that they came from, and then moved forward |
| Rows are current | Nothing is written |
| Anything else: a changed row, a missing decision, a missing or unreadable checkpoint | The case is **blocked**. No decision is accepted and nothing is repaired |

The copy runs after each step in one transaction, when a project is opened, and before each decision. Repeating it
changes nothing. If the program stops between the checkpoint and the copy, the next start finishes the copy without
asking the model again. If only the copy fails, the message says that the step is saved, and sending the same decision
again is safe. All rows can be rebuilt from the checkpoints, except alerts that were scanned and never investigated. A
new scan of the same source gives those the same identifiers.

#### Several processes

One investigation at a time can use the model, and one process at a time can change a case. Both rules use PostgreSQL
locks that belong to the connection that writes the checkpoints. If that connection is lost, the lock is released **and**
the process can no longer write, so a process cannot continue without its lock. Two decisions on the same revision give
one success and one refusal. A unique key on case and revision is the second barrier.

#### Projects

A project key is the folder name and a hash of the full path. It is stored in the checkpoint and in every row, and
foreign keys include it, so a row cannot point into another project. A case of another project is reported as not found.
Moving a project folder gives it a new key.

#### Limits

- The SQLite and PostgreSQL stores have separate locks for command-line runs. Checkpoint 4C makes the worker and the command line share one heavy lock, so run one investigation at a time.
- Cases are not moved from SQLite to PostgreSQL.
- There is no automatic backup. The server must be started again after Windows restarts.
- LangGraph needs permission to update its own checkpoint rows, so those are not append-only. A changed checkpoint is
  found by comparison with the rows.
- The roles prevent mistakes and limit the application. They do not protect against another program that runs under the
  same Windows account, because it could read the password files.
- A blocked case stays blocked. There is no repair command. Start a new case.

The [database walkthrough](database-walkthrough.md) shows each of these parts.

### One unreadable file

The resolver must know every class in the project to be sure which method a call reaches. If one Java file cannot be
parsed safely, that certainty is lost, so **every** alert in the project is marked incomplete and the model is not
asked. Measured on the eight fixture alerts without a model:

| Project | Alerts with complete evidence |
| --- | --- |
| Fixture as it is | 6 of 8 |
| Plus one unrelated file with a syntax error | 0 of 8 |
| Plus one valid file with a Unicode escape such as `\u00e9` | 0 of 8 |
| Plus one file that is not UTF-8 | 0 of 8 |
| Plus 250 small files (254 in total) | 6 of 8 |
| Plus 260 small files, above the limit of 256 | 0 of 8 |

The pinned parser read valid examples of text blocks, records, sealed types, pattern matching and `module-info.java`.
It could not read two features of Java 25: statements before `super(...)` and `import module`. How often real projects
contain such files was not measured.

This is safe, because it only sends alerts to review. It also makes the tool much less useful on such a project, so
`review check` names the files in advance. A narrower rule, for example one that ignores a broken file when no reachable
name could come from it, could hide a real override. It needs its own design and tests and was not attempted.

## Local API and worker

Checkpoint 4C adds two processes. Both use the [PostgreSQL store](#postgresql-store) and neither runs an investigation
inside a web request.

- `python -m tainttrace app serve` runs the FastAPI application under Uvicorn, on `127.0.0.1:8000` only. It reads and
  queues work. It never calls the model.
- `python -m tainttrace app worker` claims queued jobs and runs them: scans, imports and investigations. It can run
  several times at once, and each job is run by one worker at a time.
- `python -m tainttrace app openapi --out docs/api/openapi.json` writes the API description, so the Phase 4D frontend can
  generate its types from it.

The routes are listed in the [API walkthrough](api-walkthrough.md#the-routes). Every route is under `/api/v1`. The
published [OpenAPI description](api/openapi.json) names every success and failure answer, the session cookie and the
required header. A test fails when that file differs from the code.

**The words.** A *job* is one unit of queued work, stored as a row in the `jobs` table. A *lease* is a time-limited claim
on a job: the worker that holds it must renew it, or another worker may take the job. A *fence* is a number that rises
each time a job is claimed. A *transaction* is a group of database changes that happen together or not at all.

### Jobs, leases and fences

- A job moves through `queued`, `running`, `waiting`, `done` and `failed`. A worker claims the oldest due job with
  `FOR UPDATE SKIP LOCKED`, so two workers never wait for the same row. A claim sets a 60-second lease and adds one to the
  fence.
- A heartbeat thread renews the lease every 20 seconds while the job runs.
- Every write by a worker names the job, its fence, its lease owner and the state `running`. A worker whose lease expired
  is out of date: its writes match no row and are refused. The next claim takes the job and raises the fence.
- The heartbeat tries again after a database error. If no renewal succeeds before the lease ends, the worker treats the
  lease as lost and saves nothing more.
- A job may start at most two times. An error or a crash during the first checks also uses up one of the two, so no job
  can fail for ever. After that it fails, and the reason is shown through the API.
- A process can die after a case is complete and before its job is. The next claim then marks the job `done`.
- Waiting does not use an attempt. A job waits, with a visible reason, when the model is missing, the model server is
  down, free memory is below 16 GB, or another investigation holds the heavy lock. Lock contention returns the attempt it
  used.
- An investigation's identifier is chosen when its job is queued. A crash between queueing and starting cannot create a
  second investigation. An identifier that has a saved case can never be started again.
- Asking for the same finding again returns the active job. If the case waits for a person, its job is returned and
  nothing is queued. If an earlier job failed, a new job continues the same case with its saved steps. The failed job
  stays as it was, so no job ever gets more than two attempts. Only a closed case allows a new investigation.
- A project has one active scan or import. The same request again returns it. A different one is refused with
  `409 project_busy` and is not queued.
- The first Ctrl+C lets the worker finish its current job. Windows sends Ctrl+C to every program in a window, so a
  worker starts Semgrep in a group of its own. A second Ctrl+C stops at once, and the job continues after its lease ends.

### The scan that a case belongs to

A case is opened with the facts of its saved scan row: the project snapshot, the source, the scanner version and the
hashes. They are copied and never worked out again.

- For a local scan the hashes are digests of its alerts. For an imported report the only hash is the digest of the report
  itself, which can never match an alert. An import therefore never gets a trusted binding, and the fixed-text rule never
  applies to it. The store refuses a case whose binding differs from its saved scan.
- If the project differs from the snapshot of the scan, the alert may name other code. The job fails at once with
  `source_changed`, no case is opened, and the model is not asked. Scan the project again and investigate the new alert.

### Model, memory and the heavy lock

- Before a job starts an investigation, the worker checks the model. It needs the installed model with the pinned digest
  and 16 GB of free memory. A model that is already loaded needs no free memory and is not unloaded or loaded again.
  This check can free other models, so it holds the heavy lock. A case whose reply is saved needs no model and does not
  wait for one.
- `/health` never waits for the model server. A background check runs at most every 10 seconds, and the first answer
  is `checking`.
- Only one investigation runs at a time, across both storage modes. The worker and the command line take the same file
  lock, and PostgreSQL also holds an advisory lock for the duration of a run. The file path can be changed with
  `TAINTTRACE_HEAVY_LOCK`, which tests use.

### Resume without asking again

The worker resumes the LangGraph checkpoint for the investigation. A model reply that was saved is reused, and it is never
requested again. The killed-worker test confirms this with a scripted model: the resumed run asks the model zero times.
Checkpoints still decide the record. The worker copies the checkpoint into the tables, and a mismatch blocks the case.

### Security boundary

- The server binds to loopback only, and it allows only the `127.0.0.1` and `localhost` hosts, on ports 8000 and 3000. Other
  hosts and origins are refused with 403. There is no CORS, and forwarded headers are not trusted.
- `serve` writes a random startup token to `.local/app/startup-token.txt`. `POST /session` exchanges it for an HttpOnly,
  SameSite=Strict cookie that lasts 8 hours. Sessions are kept in memory.
- Every state-changing route needs a session and the header `X-TaintTrace-Request: 1`. Every other protected route needs
  a session.
- Project folders are read from `.local/app/projects.json`, which Git ignores. The API never accepts a path. Project names
  must be lowercase letters and digits.
- An import is limited to 2 MiB. Its size is counted while it arrives, because its header may be absent or wrong. It is
  validated with the same schema as a scan. Text that PostgreSQL cannot store, such as a null character, is refused.
- Every failure has the same body: `{"error": {"code": ..., "message": ...}}`. An unexpected error prints only its kind
  and its place in TaintTrace's own code, for example `api: KeyError at app.api.list_jobs:263`. The worker does the same. A
  message, a token, a path, a query value or source text is never shown or printed.

### What the page may show

- A failed or waiting job is part of the investigation's `state`, with its reason, until the case can be decided.
- When the project no longer matches the case, `source_current` is `false`. The evidence, the missing code, the
  recommendation with its quotes, and the guard result are then `null`. The decisions stay. The complete record stays
  in the database. The `review show` command follows the same rule.
- When the project folder is missing, saved cases can still be read. A decision is refused and not recorded.

### Limits

- Sessions and the startup token are lost when `serve` stops. The token stays valid until the next start.
- Loopback HTTP has no `Secure` cookie flag. The Next.js route handler keeps the browser on one origin.
- An investigation that failed before its first step has no record. Ask for it again. No decision is possible for it yet.
- If the model gives no usable answer, for example after a timeout, the case waits for a person without a recommendation.
  The model can be asked again only after that case is closed.
- An alert in a file with a lone carriage return cannot be reviewed with evidence.
- Only the import route limits the size of a request while it arrives. The other routes trust programs on this computer.
- A decision, a read and a worker each open their own database connections, and the server allows 30. About 30 reads of
  cases at the same moment make some of them answer 503.
- A worker that loses its lease may still finish one model step. Its later writes are refused, and the heavy lock keeps
  two investigations from running together.
- Import payloads stay in the `jobs` table after the job is done. They are not yet removed.
- Windows with the private PostgreSQL cluster is the supported setup for real reviews. The [containers](#container-demonstration) are a
  scripted demonstration.

## Trust boundaries

Authorize the snapshot root outside the model. Resolve repository paths inside it and reject escapes through absolute paths, traversal, symlinks or Windows junctions. Treat source, comments and scanner messages as untrusted data. Use read-only tools with explicit input and output limits, no arbitrary shell or network actions, and local inference by default. Record tool outcomes and failures, sanitize logs and keep raw source and labels out of public artifacts. Ground-truth data belongs exclusively to the scorer.

## Local frontend

The App Router serves the findings queue, investigation page and system status. The server layout keeps the page
dynamic so that each response gets a fresh Content Security Policy nonce. Client components handle interaction and
read the generated OpenAPI types through a small typed HTTP client. Tailwind utilities and shared CSS provide
consistent controls, code typography and visible focus.

The browser talks only to 127.0.0.1:3000. The route handler forwards a fixed set of paths to 127.0.0.1:8000.
It bounds request bodies, forwards the session cookie and required write header, and checks the frontend Host and
Origin. Direct FastAPI login and review requests also have a 32 KiB limit before parsing. FastAPI applies its own security checks, returns the same error envelope and sets the HttpOnly,
SameSite=Strict cookie. API responses and dynamic pages use no-store. Production scripts use per-response nonces.

The queue groups each loaded page by scan provenance. The investigation shows current evidence and citation
ranges before the model or guard result. Source and model strings are React text and unusual controls are visible.
If the source changes, FastAPI omits evidence, quotations, recommendation and guard while returning the recorded
history. If a checkpoint is blocked, the API can still return recorded events from the append-only table. Citation validation and the HTTP viewer share the same source line splitter.

The worker holds a shared PostgreSQL session lock on a dedicated connection. The health endpoint observes that
lock on the private database. Job states and reasons come from the queue. Pages poll active work sequentially and
back off after request failures. A decision submits the displayed revision and a stable request ID. An uncertain
decision can retry after a full tab reload. The receipt stores the request ID, revision and a digest of the chosen fields. The browser compares the re-entered fields and reuses the ID. A conflict triggers a fresh case read.

The Windows launcher starts processes with private shutdown pipes so it can ask its own children to stop. An already-running private database is left under its original owner. The [setup guide](setup.md) and [frontend walkthrough](frontend-walkthrough.md) cover setup, development and testing.

## Container images

One Dockerfile builds the API and worker images from the same Python stages. A second one builds the website. The official PostgreSQL
image is used without change.

| Image | Contains | Leaves out |
| --- | --- | --- |
| `api` | FastAPI, the database client and the migrations | Semgrep, mcp, wcmatch, pip, tests |
| `worker` | The same application plus Semgrep 1.190.0 | pip, tests |
| `web` | Node.js and the standalone Next.js output | npm, source, build tools |

- Base images are fixed by digest, and Python packages by version and hash.
- The build context is an allowlist. Private folders, benchmark data, the evaluation and the first agent loop cannot enter a build.
- The programs run as user 10001 and work with a read-only root and without added rights.
- The same application code runs on Windows and Linux. The images are not a second version of TaintTrace.

The [5B review](phase-5b-review.md) has the build diagram, the evidence and the scan findings.

## Container demonstration

[compose.yaml](../compose.yaml) connects the images. A fixed rule takes the place of the AI model.

```mermaid
flowchart LR
    Browser["Browser"] -- "127.0.0.1:3000" --> Door["door, fixed relay"]
    Door -- "network front" --> Web["web"]
    Web -- "network app" --> API["api"]
    API -- "network data" --> DB[("db, own volume")]
    Migrate["migrate, runs once"] -- "network data" --> DB
    Worker["worker"] -- "network data" --> DB
    Worker -- "network model" --> Scripted["scripted-model, no AI"]
    API -- "network model, status only" --> Scripted
    Java["Two Java fixtures, read-only"] --> API
    Java --> Worker
```

- **One switch.** The images set `TAINTTRACE_RUNTIME=container`. It selects fixed addresses (`db:5432`, `api:8000`, `model:8090`), and it switches the
  real model off. No address can be typed in. Without the switch, everything works as on Windows, and an unknown value is an error.
- **Memory rule, everywhere.** Unknown free memory refuses the real model. The 16 GiB threshold is unchanged. A container cannot measure
  the memory of Windows.
- **Closed networks.** Only `door` publishes a port. It passes bytes to the website and has no other destination, password or source. The
  networks `front`, `app`, `data` and `model` are internal, and Docker's `isolated` mode gives the host no address on them. The network of the
  port has a default route to an address that no machine has, so `door` cannot reach the internet or Windows. On native Linux the
  host keeps one address there, which Docker needs to forward the port.
- **Passwords as files.** The API and the worker receive the restricted role only. `migrate` alone receives all three. `web` receives none.
- **Host and Origin.** The API also accepts the Host `api:8000`, which the website uses. It is never accepted as an Origin.
- **Source.** Projects must be below `/projects`, after links are resolved. Each is one read-only mount.
- **Health.** A small program, [health.py](../src/tainttrace/app/health.py), answers two questions. `live` asks if the program answers. `ready`
  asks if it can work now, with its database. Compose asks `ready`, for the start order and the status list. Docker starts a program again
  only after it has ended, so a database that is away interrupts nothing. A platform that restarts on a failed check must ask `live`.
- **Saved origin of an answer.** The name `scripted-demonstration` is stored with the case, so the website and the records can always tell it
  from GPT-OSS.
- **Service diagnostics.** API, worker, migration and scripted model output use a shared structured event format with UTC timestamps. Service logs record sanitized exception types and public code locations, and correlate attempts using a shortened job ID. Database transitions are observed through existing worker and authenticated API activity. The unauthenticated liveness probe and database-backed readiness probe keep their separate responsibilities. See the [configuration and log reference](configuration.md#read-service-logs).

The [5C review](phase-5c-review.md) has the tests, limits and the risk register.

### Optional metrics

[compose.observability.yaml](../compose.observability.yaml) adds numbers about the running demonstration: requests, jobs, retries and the
queue. It is off by default. The base Compose file and the Windows application open no metrics listener. **The Prometheus and Grafana images
have not been run yet.** They wait for the maintainer's decision on the [image review](phase-6b-security-review.md).

```mermaid
flowchart LR
    subgraph App["Application, unchanged"]
        API["api"]
        Worker["worker"]
        DB[("db")]
    end
    API -- "one read-only sample every 15 s" --> DB
    Prometheus["Prometheus, keeps 7 days"] -- "network metrics-scrape, port 9100, own token" --> API
    Prometheus -- "network metrics-scrape, port 9100, own token" --> Worker
    Grafana["Grafana, one fixed dashboard"] -- "network metrics-query" --> Prometheus
    Browser["Browser"] -- "127.0.0.1:3001" --> Relay["grafana-door, fixed relay"]
    Relay -- "network metrics-ui" --> Grafana
```

- **Counted after the commit.** The worker counts an attempt, a retry or an outcome only after the database has saved it. A process that dies
  between the two loses that one count. Its counters start again at zero, and Prometheus treats that as a reset.
- **No invented zero.** The API reads the queue every 15 seconds. When a sample fails or is older than 45 seconds, the queue numbers disappear
  from the answer, and the dashboard shows "Unavailable".
- **Fixed words only.** Every label value comes from a list in [metrics.py](../src/tainttrace/app/metrics.py). Names of projects, paths, SQL,
  source, identifiers and error texts are never labels. A route that is not on the list counts as `unmatched`.
- **A failure stays outside.** If the listener cannot start, the service writes `metrics_unavailable` to its log and works without metrics. An
  error while counting never changes an answer or a job.
- **Closed networks.** Prometheus reaches only the two listeners. Grafana reaches only Prometheus. The API does not answer on the metrics
  network, except on port 9100 with its token.

## Hosted checks

Four workflows run on GitHub-hosted runners with disposable databases and tracked fixtures. Windows covers the historical CPython environment and native Edge tests. Ubuntu covers the pinned Linux test image, frontend build, native Docker bridges, container Chromium tests and scheduled security gates. The [CI diagram and runner matrix](phase-5d-review.md#ci-and-delivery) show how the checks lead to maintainer review.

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
Inheritance, wildcard and static-import lookup, implicit conversions, varargs and full lexical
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

Checkpoint 2C compiles `initialize → initial_context → assess` with LangGraph's `StateGraph`.
A structured evidence request follows `validate_request → execute_tool → assess_evidence`.
New evidence returns to `assess`. A proposal or stopping condition routes to `finalize`.
The graph topology is in `investigation.py`, and action schemas and the local Ollama adapter
are in `investigation_model.py`. [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)

`InvestigationState` records the caller's snapshot ID, original finding, objective, hash-bound
spans, helper status, validated model proposal, model and tool events, remaining budget and
termination reason. The authorized reader and model client live outside the state. The ID
identifies a caller-approved stable snapshot. Individual file digests verify captured evidence.

The only model actions are an additional line range in an already evidenced file, a helper
lookup at an already evidenced line, or a verdict proposal. Requests use opaque evidence IDs.
A model lookup takes a line number. If several calls share that line, the graph preserves the
ambiguity for review.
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
from tainttrace.investigation import InvestigationLimits, investigate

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

`ReviewWorkflow.start` completes the existing bounded evidence investigation. A second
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
`open_review_workflow` adapter uses the official SQLite saver under `.local/reviews/`. Install the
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
prompt. This assignment convention is specific to the fixtures. D runs the production investigation
and guard through a SQLite review workflow. An unresolved target remains visible in the tool trace.

All inference runs serially. B, C and D use the same model options. C and D allow 8 KiB per
request. D may use up to 16 KiB across three calls, while C has a single call. Record actual bytes
and tokens because available evidence, message schemas and the number of turns can differ.
The supervisor limits a run to 900 seconds and preserves each completed arm in an atomic JSON
file. A timeout stops further dispatch. The Ollama server may finish an outstanding request after
the supervisor exits. Only the offline scorer reads expected labels. No reviewer is simulated.

The worker scans a temporary copy of the fixtures. `resume` continues an incomplete run in the same
directory after the snapshot digest, scanner report, model digest, options and limits all match the
saved values. It keeps completed arms, spends only the remaining time budget and stores the earlier
report as `prior-report.json`.

The report scores raw proposals, proposals with valid citations and accepted verdicts separately.
Accepted `TRUE_POSITIVE` decisions and accepted dismissals are each split into correct, incorrect
and unknown-label counts. The offline guard comparison counts cited dismissals with and without the
guard's syntax rule. It is a scoring calculation and changes no recorded decision.

### Unresolved lookups end the investigation

After each tool call, `assess_evidence` checks the status of every recorded helper lookup. Any status
other than `resolved` ends the run with `unresolved_helper`, even when model and tool budgets remain.
This Checkpoint 2C rule prevents a verdict that rests on missing helper code.

The rule treats two situations alike. A project helper whose source is missing is critical evidence
that cannot be obtained. A request for `Statement.executeQuery` points at a JDBC library method
outside the repository, so the lookup itself was the wrong one. Both return `unresolved`, and the
model gets no second attempt. Checkpoint 2E measured the effect. See the
[agent failure analysis](evaluation.md#why-the-agent-stopped-early).

## Trust boundaries

Authorize the snapshot root outside the model. Resolve repository paths inside it and reject escapes through absolute paths, traversal, symlinks or Windows junctions. Treat source, comments and scanner messages as untrusted data. Use read-only tools with explicit input and output limits, no arbitrary shell or network actions, and local inference by default. Record tool outcomes and failures, sanitize logs and keep raw source and labels out of public artifacts. Ground-truth data belongs exclusively to the scorer.

## Planned application

Add FastAPI and a Next.js review workspace after the engine is evaluated. Use PostgreSQL and Alembic when concurrent investigation, evidence and review persistence justify them. Use snapshot and investigation IDs with relational constraints so evidence and decisions remain attributable. Stream progress via Server-Sent Events. Add a background worker once jobs need to outlive API requests, with bounded retries and recoverable, idempotent execution.

Introduce directories as their code lands. The eventual layout uses `backend/` for the engine and later API, database and workers, `evaluation/` for the scorer and run configuration, `tests/` for automated checks, `frontend/` for review and `infrastructure/` and `.github/workflows/` for deployment and CI.

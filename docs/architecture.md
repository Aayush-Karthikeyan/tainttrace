# Architecture

## Local MVP

The Python CLI runs Semgrep Community Edition 1.190.0 on one authorized, stable local directory and imports existing CE JSON. The bundled Java rule is a syntactic check for direct string concatenation in an `executeQuery` call. It checks neither receiver types nor how values reached the call. The planned investigation scope is SQL injection (CWE-89), direct JDBC calls and helper calls that resolve statically to a single definition. Defer runtime dispatch, reflection, framework-generated code and deeper call chains. Route cases with unresolved critical behavior to review.

The normalized finding contains a scanner name, rule ID, relative path, source range, severity, message and optional CWE identifiers or snippet. Its ID is derived from scanner, rule, path and range and is stable for the same location. Future investigation records will associate findings with a snapshot ID so evidence remains reproducible across source changes. The importer accepts saved reports without reading any cited source files. [Semgrep JSON reference](https://docs.semgrep.dev/semgrep-appsec-platform/json-and-sarif)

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

The subsequent LangGraph investigation workflow is planned:

1. Load a finding and inspect its cited source. Determine which evidence a reviewer needs, including relevant helper implementations.
2. Use allowlisted search, file-range and method lookup tools. Validate requests and evidence against the snapshot. Record missing or ambiguous resolutions.
3. Gather more evidence when the current record has a specific gap and budget remains. Start with three model calls, six evidence-tool calls and two helper-resolution levels. Apply explicit context, request-timeout, overall-deadline and graph-recursion limits. Record the stopping reason.
4. Assess the records with a local model and validate its output against a typed schema. Apply a deterministic verdict guard, persist the audit trail, and route uncertain findings to review.

| Verdict | Evidence required |
| --- | --- |
| `TRUE_POSITIVE` | Verified source references support the reported issue within the supported analysis scope. |
| `FALSE_POSITIVE` | Verified evidence explains why the finding can be dismissed and accounts for the relevant path and protective behavior. |
| `NEEDS_REVIEW` | Evidence is missing, contradictory, out of scope or insufficient to support an automated verdict. |

Check citation existence and relevance separately. A valid line range and a convincing method name cannot establish a safe data flow. A reviewer sees the evidence, unresolved questions and proposed verdict. Store the automated assessment and the human decision as separate records. External findings remain open for the owning team to manage.

Build a deterministic retrieval baseline before adding LangGraph. A graph is justified if bounded follow-up retrieval addresses evidence gaps and if investigations need to pause and resume for review. Use SQLite for early run records and evaluate a compatible checkpoint backend once LangGraph is introduced. Store stable run IDs, events and review outcomes so replay can be made idempotent. See [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) and [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts).

## Trust boundaries

Authorize the snapshot root outside the model. Resolve repository paths inside it and reject escapes through absolute paths, traversal, symlinks or Windows junctions. Treat source, comments and scanner messages as untrusted data. Use read-only tools with explicit input and output limits, no arbitrary shell or network actions, and local inference by default. Record tool outcomes and failures, sanitize logs and keep raw source and labels out of public artifacts. Ground-truth data belongs exclusively to the scorer.

## Planned application

Add FastAPI and a Next.js review workspace after the engine is evaluated. Use PostgreSQL and Alembic when concurrent investigation, evidence and review persistence justify them. Use snapshot and investigation IDs with relational constraints so evidence and decisions remain attributable. Stream progress via Server-Sent Events. Add a background worker once jobs need to outlive API requests, with bounded retries and recoverable, idempotent execution.

Introduce directories as their code lands. The eventual layout uses `backend/` for the engine and later API, database and workers, `evaluation/` for the scorer and run configuration, `tests/` for automated checks, `frontend/` for review and `infrastructure/` and `.github/workflows/` for deployment and CI.

# Architecture

## Local MVP

Start with a Python CLI that imports Semgrep Community Edition JSON for one authorized, read-only Java source snapshot. Scope the first release to SQL injection (CWE-89), direct JDBC calls and helper calls that resolve statically to a single definition. Use a Java parser for method locations and supported call resolution. Defer runtime dispatch, reflection, framework-generated code and deeper call chains. Route cases with unresolved critical behavior to review.

Normalize each finding with its rule ID, repository-relative path, source range and snapshot ID. Represent evidence as retrieved source ranges with exact file and line references. Keep the scanner input, repository reader and evaluation scorer independent so a saved report can be reproduced without rerunning the scanner. Check the selected Semgrep release against its [JSON output reference](https://docs.semgrep.dev/semgrep-appsec-platform/json-and-sarif).

## Investigation and review

1. Load a finding and inspect its cited source. Determine which evidence a reviewer needs, including relevant helper implementations.
2. Use allowlisted search, file-range and method lookup tools. Validate requests and evidence against the snapshot. Record missing or ambiguous resolutions.
3. Gather more evidence when the current record has a specific gap and budget remains. Provisional development caps are two follow-up rounds, eight tool calls, 120 seconds of active execution and one retry within those limits. Record the stopping reason.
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

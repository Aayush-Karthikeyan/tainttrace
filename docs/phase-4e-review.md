# Checkpoint 4E engineering review

## Maintainer acceptance

The maintainer accepted Phase 4, including Checkpoint 4E, on December 26, 2026. Phase 4 is complete for its student-project scope. The maintainer personally verified:

- the production website, the startup-token login, and the FastAPI, PostgreSQL and worker connections;
- an actual Semgrep scan and the retrieval of source evidence;
- real GPT-OSS 20B inference in 50.1 seconds, the exact citation check and the deterministic guard;
- a submitted human decision, which retained and closed the case;
- the local launcher and an application restart. The original investigation and its complete review history were still there afterwards.

The dependency findings below stay open. The [5A review](phase-5a-review.md) continues them. It also adds two findings that this report missed: Node.js 24.13.1 and CPython 3.13.7 are behind their security releases. PostgreSQL, Node.js and pip were [upgraded in 5A](phase-5a-review.md#remediation-record).

## Verified live demonstration

The maintainer exercised the production local website and verified authentication, service connectivity, project selection, an actual Semgrep scan, source display, GPT-OSS inference, citation validation, the deterministic guard and review history.

An independently inspected, restricted copy of the stopped private PostgreSQL cluster contained case `52dbf544-5d57-41b4-a735-0391bb3fd142`. The materialized record matched the latest LangGraph checkpoint, and the append-only review table contained the retained decision.

| Observation | Saved result |
| --- | --- |
| Scanner finding | `ConcatenatedQuery.java`, line 6 |
| Model and inference | `gpt-oss:20b`, 50.1 seconds |
| Recommendation | Likely vulnerable |
| Evidence support | Checks passed. `proposal_requires_review` |
| Citation | Exact source match, line 6, columns 9–82 inclusive |
| Guard | `proposal_requires_review` |
| Human outcome | Retained, closed. Review history displayed. |
| Additional spend | CAD $0 |

This was a functional demonstration on one fixture. The maintainer reported 98°C and thermal throttling during that run. The 4E verification used scripted model responses throughout. The [official evaluation](evaluation.md#phase-32) remains the record of model performance.

## Confirmed findings

| Severity in this local application | Finding | Correction |
| --- | --- | --- |
| Medium | The direct FastAPI session and review endpoints parsed an unbounded request body. A benign 33 KiB session request returned 200 before the patch. | The API counts incoming bytes before parsing and returns 413 over 32 KiB. Streaming Semgrep imports keep their 2 MiB cap. |
| Medium | A lost review response left a pending request only in React memory. A full reload lost the original request ID. | The tab stores a request ID, revision and payload digest. History reconciles accepted requests. A retry requires the same fields after reload and keeps the same ID. |
| Medium | A blocked or missing checkpoint suppressed the displayed review history even when PostgreSQL retained the append-only events. | A blocked case can show its recorded events with evidence and decisions unavailable. |
| Low | An expired session could replace the investigation while leaving keyboard focus without a useful destination. Dialog contents could exceed a small viewport. | Focus returns to the token field on expiry. The dismissal dialog scrolls within the viewport. |
| Low | Evidence-support failures could render engine identifiers as unexplained text. Worker presence could read as broader operational health. | The UI explains source, quotation and missing-code results in plain English. Worker status names the observed PostgreSQL connection. |
| Operational | Starting and stopping involved coordinating terminal windows, and browser tests competed with the live ports. | One foreground launcher manages its own children. The production-build browser tests have separate fixed loopback ports and fresh PostgreSQL data. |

## Security boundaries reviewed

- FastAPI applies loopback Host and Origin checks, a random startup token, an expiring HttpOnly SameSite=Strict cookie and the required custom write header. The proxy accepts a known route and method, forwards only selected headers and uses a fixed loopback destination.
- Responses use no-store, source and model strings render as text, and the viewer exposes invisible controls and uses original code-point columns. Production uses a nonce-based CSP and there is no application telemetry.
- Authorized project roots are configured locally. Evidence is bounded and read-only, cross-project IDs are checked at the API, and file identity checks gate current evidence. The review endpoint revalidates revision and source integrity before a decision.
- PostgreSQL restricted roles, checked checkpoints and append-only events protect the audit history. Worker leases and fencing prevent an old claim from publishing over a new owner.
- Browser receipts are scoped to the current tab and store metadata only. Closing the tab or disabling session storage limits recovery to the available history and the current process memory.

The threat model assumes one trusted local Windows account and excludes other software already running as that account. The advisory checks below are separate from the tested application controls.

## Dependencies, advisories, and licenses

- npm audit found zero known vulnerabilities in the pinned npm dependency graph. The installed Next.js 16.5.3 includes the December 2026 security fixes. [Next.js advisory](https://nextjs.org/blog/december-2026-security-release)
- The 113 Python pins matched the installed environment, and pip check found compatible requirements. No installed Python auditing CLI was available. A separate OSV lookup of all 113 public package versions returned 19 records covering 13 distinct advisories across pip, MCP and wcmatch. [OSV API](https://google.github.io/osv.dev/api/)
  - pip 25.2 is an installation-time dependency. The latest fix among the matches is in 26.2.0. [pip advisory](https://github.com/advisories/GHSA-qwm4-qh6w-59xr)
  - Semgrep pins MCP 1.29.0. Matching advisories are fixed on the 1.x line in 1.30.0. TaintTrace starts the local scan CLI and does not start an MCP server or OAuth client. A scan does load the package's code. The 5A review measured this. [MCP advisory](https://github.com/advisories/GHSA-qx49-fqc8-xw99)
  - Semgrep requires wcmatch 8.x. The pattern-matching fixes cited by OSV are in incompatible major versions 11.2 and 13.0. The local scan uses bundled rules and a process timeout. A supported Semgrep release or compatible backport needs separate review. [wcmatch advisory 1](https://github.com/advisories/GHSA-53pm-wgxf-c6qf) · [wcmatch advisory 2](https://github.com/advisories/GHSA-5fhc-4v76-7q52)
- The installed Starlette 1.11.2 and LangGraph checkpoint 4.4.1 include the selected Host parsing and legacy checkpoint deserialization fixes. [Starlette advisory](https://github.com/Kludex/starlette/security/advisories/GHSA-86qp-5c8j-p5mr) · [LangGraph advisory](https://github.com/langchain-ai/langgraph/security/advisories/GHSA-p437-qqcj-92cc)
- The PostgreSQL runtime used for testing was 17.9. The current supported 17 release is 17.12 and includes security fixes after 17.9. This is an open platform dependency finding. Updating the installed tools requires separate maintenance and review of the release notes. [PostgreSQL version policy](https://www.postgresql.org/support/versioning/) · [17.12 release notes](https://www.postgresql.org/docs/release/17.12/)
- Upstream notices stay with the installed dependencies. Next.js, React, Tailwind, FastAPI, LangGraph and SQLAlchemy are MIT. Starlette and Uvicorn are BSD-3-Clause. Lucide carries ISC and Feather MIT notices. Psycopg is LGPL-3.0-only and Semgrep CE is LGPL-2.1-or-later. Distribution terms for TaintTrace itself remain a maintainer decision.

## Verification

| Check | Result |
| --- | --- |
| Full Python regression suite, including real PostgreSQL | 658 passed, 1 Windows symlink permission skip |
| Focused PostgreSQL recovery and frontend integration | 50 passed |
| Vitest | 11 passed across three files |
| Playwright in installed Edge | One production workflow passed. It covered reload and retry, cross-file evidence and gaps, source changes, worker interruption, PostgreSQL restart, and managed shutdown. |
| Contract and build | OpenAPI consistency, strict TypeScript, ESLint, Ruff lint and formatting, and production build passed |
| Mutation probes | Both focused assertions caught the injected test-only defects. |
| Secret-value check | None of four known local values matched the 164 tracked, proposed, and public bundle files checked. |

The existing frontend on port 3000 was already running before the review. During verification its in-memory
asset map still referenced two earlier files after a build. The published checkout built successfully offline, but
its new output did not contain those exact asset filenames. Restart the existing frontend from its own terminal
with a current production build. The API, worker and private database do not need a restart for that frontend
refresh. Subsequent browser checks ran entirely in a separate build directory and on isolated ports.

The verdict guard, evaluated model settings, official Phase 3.2 results, and both dependency lockfiles match the published baseline. All application testing used the existing local tools and CAD $0 additional spending.

## Accessibility coverage

Keyboard checks cover the skip link, dialog dismissal and citation focus. Edge checks exercise login, findings, the investigation, and system status. Visual inspection covers the narrow layout, control boundaries, status text and original source line numbers. The tested 320 CSS pixel viewport represents the WCAG reflow width. Measured contrast was 16.71:1 for main text, 8.73:1 for muted panel text, 3.53:1 for secondary-control boundaries and 11.93:1 for the focus ring against a panel. The code and findings regions scroll independently of the page. Native browser zoom and a live screen reader remain outside this review's coverage. [WCAG reflow guidance](https://www.w3.org/WAI/WCAG22/Understanding/reflow)

For an interview, describe the review as four separate claims. Semgrep identified a pattern. LangGraph stored each work step. The citation checker validated quotes. A person made and recorded the final decision.

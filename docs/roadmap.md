# Roadmap

| Phase | Deliverable | Status |
| --- | --- | --- |
| 0. Foundations | Workspace and tool inventory, MVP design and feasibility plan | Complete |
| 1A. Scanner integration | Isolated Python environment, Semgrep CE runner, JSON importer, normalized schema and local fixtures | Complete. Verified with live Windows scans. |
| 1B.1. Benchmark scoring | Pinned Java CWE-89 development pilot, coverage-aware case mapper and scorer | Complete. Scored all 20 frozen cases. |
| 1B.2. Local baseline | Single-prompt Ollama classifier, source-citation validation and measured comparison | Complete. Reviewed all 21 eligible alerts. |
| 2A. Evidence retrieval | Bounded Java inventory, source spans, candidate search and evidence integrity checks | Complete |
| 2B. Java method resolution | Parser-backed cross-file lookup and bounded caller-to-callee evidence | Complete |
| 2C. Investigation workflow | Typed LangGraph state, bounded evidence loop and deterministic test doubles | Published in `5d935cc`. Controlled graph tests and loopback Ollama smoke verified. |
| 2D. Verdict safeguards and review | Deterministic verdict acceptance, persistence and human review interrupts | Published in `1ddebc9`. SQLite recovery and stale-source rejection verified. |
| 2E. Integration experiments | Controlled comparisons and a measured feasibility run | Published in `266909a` and `b55e408`. Four arms measured on six controlled alerts. The agent retrieved no helper bodies. |
| 2E.1. Evidence request reliability | Parser-backed helper candidates and bounded recovery from incorrect lookups | Complete. Helper source is read when the graph requires it. The model did not request it and accuracy did not improve. |
| 3. Evaluation | Held-out baseline comparisons, robustness tests, failure analysis and reproducible results | Protocol proposed. Blocked by benchmark compatibility. |
| 4. Application | FastAPI, Next.js, PostgreSQL, evidence views and review history | Planned |
| 5. Delivery | Containers, CI quality and security checks, optional approved AWS deployment | Planned |
| 6. Advanced infrastructure | Local kind, Terraform, load and recovery tests, observability | Stretch |
| 7. Release | Measured results, limitations, demonstration and licensing review | Planned |

## Phase 1 prerequisites

- Use the verified CPython 3.13 x64 Windows environment and `requirements-win.lock`. Semgrep CE 1.190.0 runs natively using the bundled Java rule. Review and pin the evaluation ruleset for the benchmark pilot. WSL2, Docker and the frontend runtime are outside the baseline requirements. Keep benchmark input as source text.
- Use the installed Ollama client with a local server. Check installed models first. Select a small quantized Qwen model only after checking disk, memory and model terms and obtaining any download approval. Plan for CPU inference until GPU offload is measured. Keep the context small and run serially. [Ollama on Windows](https://docs.ollama.com/windows) · [Hardware support](https://docs.ollama.com/gpu)
- Pin the OWASP BenchmarkJava revision, label file and rule set. Record licenses and provenance before retaining or redistributing any third-party material. Keep local benchmark source outside tracked project files. [BenchmarkJava](https://github.com/OWASP-Benchmark/BenchmarkJava)

## Next milestone

Phase 2 is complete pending the maintainer's review and commit. Development then pauses while the maintainer
studies and operates the project with the [manual walkthrough](walkthrough.md).

Checkpoint 2E.1 fixed the wrong lookups and made helper retrieval work through a graph rule. The model never
requested a helper on its own and gave no decisive verdict. See the
[results](evaluation.md#checkpoint-2e1-evidence-requests).

These decisions are needed before Phase 3. Each requires separate approval.

1. The narrow [benchmark compatibility change](evaluation.md#proposed-solution) and the small download of
   pinned helper sources. Without them the agent cannot read a helper on any development benchmark case.
2. Whether the guard stays limited to its bundled rule. The recommendation is yes.
3. The [Phase 3 protocol](evaluation.md#proposed-phase-3-protocol), frozen before any held-out source is
   opened.

## Cost and deployment

Target CAD $0. The total planned out-of-pocket ceiling is CAD $30 with explicit approval. Use free local tooling and keep the MVP off cloud infrastructure. Before deployment, review the CAD estimate, resource inventory, credit terms, security configuration, budget alerts and teardown procedure. Alerts do not cap spending. Never assume credits apply or can be combined.

If deployment is justified, pick one AWS execution model and one job queue. Use least-privilege IAM, short-lived deployments and verified teardown. Require explicit approval for charges. Exclude EKS, paid GPU instances, NAT gateways and costly managed databases.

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
| 3. Evaluation | Held-out baseline comparisons, robustness tests, failure analysis and reproducible results | Development evaluation complete with a negative result. The agent read the target helper on 0 of 9 alerts. Held-out checkpoint blocked. |
| 3.1. Evidence and model comparison | Fixed, model-directed and hybrid retrieval, and a stronger local model | [Approved](phase-3.1-proposal.md). Stopped at the model gate with a [negative result](evaluation.md#phase-31). `gpt-oss:20b` reasoned better than Qwen, and neither model met the citation check. |
| 4. Application | FastAPI, Next.js, PostgreSQL, evidence views and review history | Planned |
| 5. Delivery | Containers, CI quality and security checks, optional approved AWS deployment | Planned |
| 6. Advanced infrastructure | Local kind, Terraform, load and recovery tests, observability | Stretch |
| 7. Release | Measured results, limitations, demonstration and licensing review | Planned |

## Phase 1 prerequisites

- Use the verified CPython 3.13 x64 Windows environment and `requirements-win.lock`. Semgrep CE 1.190.0 runs natively using the bundled Java rule. Review and pin the evaluation ruleset for the benchmark pilot. WSL2, Docker and the frontend runtime are outside the baseline requirements. Keep benchmark input as source text.
- Use the installed Ollama client with a local server. Check installed models first. Select a small quantized Qwen model only after checking disk, memory and model terms and obtaining any download approval. Plan for CPU inference until GPU offload is measured. Keep the context small and run serially. [Ollama on Windows](https://docs.ollama.com/windows) · [Hardware support](https://docs.ollama.com/gpu)
- Pin the OWASP BenchmarkJava revision, label file and rule set. Record licenses and provenance before retaining or redistributing any third-party material. Keep local benchmark source outside tracked project files. [BenchmarkJava](https://github.com/OWASP-Benchmark/BenchmarkJava)

## Next milestone

Phases 2E and 2E.1 are published. The Phase 3 development evaluation is finished and its gate failed, so the
held-out cases stay closed. See the [results](evaluation.md#phase-3-development-evaluation).

[Phase 3.1](evaluation.md#phase-31) stopped at its model gate. The next checkpoint needs approval and should fix the two
causes it found, before any further model comparison:

1. **Whole methods as evidence.** Supply complete enclosing methods, including inner classes, and tell the model when
   anything is cut.
2. **Citations of the reported line.** The application already knows this line. It could attach it to every proposal
   itself and require exact model quotes for the reasoning steps. This changes the citation design, so it needs its own
   review and tests.

Test both on the existing alerts, then once on the 40 unused validation cases under a new frozen protocol. Phase 4 has
not started.

## Cost and deployment

Target CAD $0. The total planned out-of-pocket ceiling is CAD $30 with explicit approval. Use free local tooling and keep the MVP off cloud infrastructure. Before deployment, review the CAD estimate, resource inventory, credit terms, security configuration, budget alerts and teardown procedure. Alerts do not cap spending. Never assume credits apply or can be combined.

If deployment is justified, pick one AWS execution model and one job queue. Use least-privilege IAM, short-lived deployments and verified teardown. Require explicit approval for charges. Exclude EKS, paid GPU instances, NAT gateways and costly managed databases.

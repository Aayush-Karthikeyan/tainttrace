# Roadmap

| Phase | Deliverable | Status |
| --- | --- | --- |
| 0. Foundations | Workspace and tool inventory, MVP design and feasibility plan | Complete |
| 1A. Scanner integration | Isolated Python environment, Semgrep CE runner, JSON importer, normalized schema and local fixtures | Complete. Verified with live Windows scans. |
| 1B. Baseline | Pinned Java CWE-89 development pilot, scorer, single-prompt classifier and tests | Awaiting approval |
| 2. Investigation | Read-only evidence tools, Java resolution, bounded LangGraph workflow, evidence guards and review checkpoints | Planned |
| 3. Evaluation | Held-out baseline comparisons, robustness tests, failure analysis and reproducible results | Planned |
| 4. Application | FastAPI, Next.js, PostgreSQL, evidence views and review history | Planned |
| 5. Delivery | Containers, CI quality and security checks, optional approved AWS deployment | Planned |
| 6. Advanced infrastructure | Local kind, Terraform, load and recovery tests, observability | Stretch |
| 7. Release | Measured results, limitations, demonstration and licensing review | Planned |

## Phase 1 prerequisites

- Use the verified CPython 3.13 x64 Windows environment and `requirements-win.lock`. Semgrep CE 1.190.0 runs natively using the bundled Java rule. Review and pin the evaluation ruleset for the benchmark pilot. WSL2, Docker and the frontend runtime are outside the baseline requirements. Keep benchmark input as source text.
- Use the installed Ollama client with a local server. Check installed models first. Select a small quantized Qwen model only after checking disk, memory and model terms and obtaining any download approval. Plan for CPU inference until GPU offload is measured. Keep the context small and run serially. [Ollama on Windows](https://docs.ollama.com/windows) · [Hardware support](https://docs.ollama.com/gpu)
- Pin the OWASP BenchmarkJava revision, label file and rule set. Record licenses and provenance before retaining or redistributing any third-party material. Keep local benchmark source outside tracked project files. [BenchmarkJava](https://github.com/OWASP-Benchmark/BenchmarkJava)

## Next milestone

After Phase 1B approval, pin a small OWASP BenchmarkJava development subset, select the evaluation ruleset and build the case mapper and scorer. Produce one reproducible baseline run over the development pilot in [the evaluation plan](evaluation.md). Account for scan errors and skipped cases, and report scanner misses separately from classifier dismissals. If local inference cannot run reliably, record the blocker and measured diagnostics. Leave held-out cases unopened.

## Cost and deployment

Target CAD $0. The total planned out-of-pocket ceiling is CAD $30 with explicit approval. Use free local tooling and keep the MVP off cloud infrastructure. Before deployment, review the CAD estimate, resource inventory, credit terms, security configuration, budget alerts and teardown procedure. Alerts do not cap spending. Never assume credits apply or can be combined.

If deployment is justified, pick one AWS execution model and one job queue. Use least-privilege IAM, short-lived deployments and verified teardown. Require explicit approval for charges. Exclude EKS, paid GPU instances, NAT gateways and costly managed databases.

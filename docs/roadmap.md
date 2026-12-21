# Roadmap

| Phase | Deliverable | Status |
| --- | --- | --- |
| 0. Foundations | Workspace and tool inventory, MVP design and feasibility plan | Documentation ready for review. Local Git configuration and GitHub repository verified. Maintainer Git transport check pending. |
| 1. Baseline | Pinned Java CWE-89 development pilot, Semgrep JSON importer, scorer, single-prompt classifier and tests | Awaiting approval |
| 2. Investigation | Read-only evidence tools, Java resolution, bounded LangGraph workflow, evidence guards and review checkpoints | Planned |
| 3. Evaluation | Held-out baseline comparisons, robustness tests, failure analysis and reproducible results | Planned |
| 4. Application | FastAPI, Next.js, PostgreSQL, evidence views and review history | Planned |
| 5. Delivery | Containers, CI quality and security checks, optional approved AWS deployment | Planned |
| 6. Advanced infrastructure | Local kind, Terraform, load and recovery tests, observability | Stretch |
| 7. Release | Measured results, limitations, demonstration and licensing review | Planned |

## Phase 1 prerequisites

- Use an isolated Python environment. CPython 3.13 is available in the development workspace. Verify native Windows wheels and pin the selected Semgrep and Python dependencies before installing them. Add `pyproject.toml` and a lockfile when Python implementation begins. [Semgrep quickstart](https://docs.semgrep.dev/getting-started/quickstart)
- Start with native Windows Semgrep CE and verify it can emit JSON with a pinned local Java ruleset. Keep WSL2 as a fallback if an approved dependency cannot run on Windows. Docker and a frontend runtime are outside the baseline's requirements. Java source analysis can use the benchmark directly as source text.
- Use the installed Ollama client with a local server. Check installed models first. Select a small quantized Qwen model only after checking disk, memory and model terms and obtaining any download approval. Plan for CPU inference until GPU offload is measured. Keep the context small and run serially. [Ollama on Windows](https://docs.ollama.com/windows) · [Hardware support](https://docs.ollama.com/gpu)
- Pin the OWASP BenchmarkJava revision, label file and rule set. Record licenses and provenance before retaining or redistributing any third-party material. Keep local benchmark source outside tracked project files. [BenchmarkJava](https://github.com/OWASP-Benchmark/BenchmarkJava)

## Next milestone

After Phase 1 approval, produce one reproducible baseline run over the development pilot in [the evaluation plan](evaluation.md). The milestone passes when the importer and scorer tests pass, findings map to cases with errors and skips accounted for, and the report shows scanner misses separately from classifier dismissals. If local inference cannot run reliably, record the blocker and measured diagnostics. Leave held-out cases unopened.

## Cost and deployment

Target CAD $0. The total planned out-of-pocket ceiling is CAD $30 with explicit approval. Use free local tooling and keep the MVP off cloud infrastructure. Before deployment, review the CAD estimate, resource inventory, credit terms, security configuration, budget alerts and teardown procedure. Alerts do not cap spending. Never assume credits apply or can be combined.

If deployment is justified, pick one AWS execution model and one job queue. Use least-privilege IAM, short-lived deployments and verified teardown. Require explicit approval for charges. Exclude EKS, paid GPU instances, NAT gateways and costly managed databases.

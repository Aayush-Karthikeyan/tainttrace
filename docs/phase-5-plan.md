# Phase 5 plan: containers, CI and deployment

**Phase 5 is [closed](phase-5f-review.md#phase-5-closure) since December 30, 2026. 5A to 5D and 5F are completed and accepted, for restricted local use and CI only. 5E is prepared but deferred, not completed, and nothing ran in the cloud.**

Phase 5 lets someone else start TaintTrace with one command, checks every change automatically, and teaches a small, safe
cloud deployment. It does not change how TaintTrace decides.

## Rules for every checkpoint

- The verdict guards, model settings, Phase 3.2 results and held-out cases do not change.
- Automated tests use scripted model responses. No checkpoint downloads a model.
- The private database, the saved investigation and the personal PostgreSQL installation are never container data.
- The native Windows workflow keeps working and is tested after each checkpoint.
- Personal spending stays at CAD $0. An approved cloud session uses Azure student credit, at most CAD $5.
- Each checkpoint ends with a report and waits for approval. The maintainer runs all Git commands.
- Kubernetes, Terraform and Redis are not needed for these goals.

| Checkpoint | Result | Needs first | New storage, estimated | Cost |
| --- | --- | --- | --- | --- |
| 5A | Reviewed and patched dependencies | Phase 4 | 0.7 GB on `D:`, measured | CAD $0 |
| 5B | Three hardened images | 5A | 8.7 GB on `E:`, measured. The plan said 3 to 5 GB | CAD $0 |
| 5C | One-command Compose application | 5B | None, measured: the disk file did not grow. At most 3 GB was allowed | CAD $0 |
| 5D | Automated checks on GitHub | 5B and 5C for the container jobs | None locally | CAD $0 while the repository is public |
| 5E | Cloud study, then an optional short demonstration [in Azure](phase-5e1-readiness.md). The study is done, the demonstration is [deferred](phase-5e1-readiness.md#deferral) | 5C, 5D and a separate approval | 32 GB in Azure while it exists | About USD $0.18 of student credit for three hours, estimated |
| 5F | Code quality and maintainability, after an [audit](phase-5f-plan.md) | 5E finished or deferred | None | CAD $0 |

Free space on December 26, 2026: 113 GB on `C:`, 321 GB on `D:`, 217 GB on `E:`. Docker already keeps its data on `E:`.

## 5A: dependency and platform security

The findings, decisions, results and accepted risks are in the [5A review](phase-5a-review.md).

**Acceptance criteria**

- Each approved upgrade is made alone, tested and recorded. A failed upgrade is reversed.
- PostgreSQL 17.12 runs the private cluster from a separate folder. A cold copy exists first. The saved live case, its
  decision and its history are identical before and after.
- `requirements-win.lock` changes only in the approved entry. The Phase 3.2 hashes stay equal.
- Accepted findings have a reason, a mitigation and a review trigger.

**Risks.** The deferred CPython upgrade and two Semgrep dependencies stay as accepted risks, with a date to look again. The
project folder on `D:` does not update itself, so each new security release needs a manual step. **Approval boundary:** any
further upgrade.

## 5B: Docker images

The results, scan findings and limits are in the [5B review](phase-5b-review.md). The text below is the plan, with corrections
marked.

One Dockerfile builds two Python targets from a shared base. A second Dockerfile builds the frontend.

| Image | Base | Content | User |
| --- | --- | --- | --- |
| `api`, also used for migrations | `python:3.13.18-slim-trixie` | 54 packages, no Semgrep | Non-root |
| `worker` | The same base | 102 packages, with Semgrep | Non-root |
| `web` | `node:24.24.0-trixie-slim` | Next.js standalone build | Non-root |
| Database | `postgres:17.12-trixie`, unchanged | Official image | Its own `postgres` user |

The maintainer approved separate API and worker images, and then this implementation. One image would
be simpler. Two targets are better here because they keep Semgrep, and the unfixed mcp and
wcmatch findings, out of the service that answers requests.

**Acceptance criteria**

- Two new Linux lockfiles have exact versions and package hashes, and installation checks the hashes. The Windows lockfile has
  versions only. Shared packages have the same versions as the Windows lock.
- Base images are pinned by digest. Builds have several stages, and the final images have no compiler, test tool or npm.
- Every container works as a non-root user with a read-only root, no added capabilities and `no-new-privileges`. Only named
  temporary folders are writable.
- `.dockerignore` is an allowlist. A test proves that `.local`, `.venv`, `.git`, `node_modules`, `.env`, benchmark data and
  the handbook are not in the build context.
- The images hold no secret, token or source snapshot.
- One fixture scan in the worker equals the Windows result.
- All images pass a vulnerability scan, or each remaining finding is explained.

**Code changes expected.** `output: "standalone"` for Next.js, and a Linux path for the PostgreSQL programs in tests.

**Risks.** Linux behaviour was untested, so the fixture comparison came first. Building heats the laptop, so images are built
one at a time. **Download.** About 550 MB: compressed bases of 43, 83 and 167 MB, then packages. **Correction:** about
820 MB were needed. **Approval boundary:** the image downloads, the new lockfiles, and starting Docker Desktop.

## 5C: Docker Compose

The results, limits and the risk register are in the [5C review](phase-5c-review.md). The text below is the plan. **Changes:** the relay
to Ollama and its networks were not built, so containers use scripted answers only. The network of the published port needed more than
planned to have no way out. Evidence is stored in the database, so no second volume was needed.

```text
Browser -> 127.0.0.1:3000 -> web -> api -> db <- worker -> relay -> Ollama on Windows
                                           ^
                                      migrate, runs once
```

Only `web` publishes a port, and only on `127.0.0.1`. Without that address, Docker would open the port to the local network.

| Network | Members | Reaches the host or internet |
| --- | --- | --- |
| `edge` | `web` | Needed to publish the port |
| `app` | `web`, `api` | No |
| `data` | `api`, `worker`, `migrate`, `db` | No |
| `relay` | `api`, `worker`, model relay | No |
| `model` | Model relay only | Yes, for Ollama |

### Problems to solve

| Problem found in the code | Plan |
| --- | --- |
| The database address `127.0.0.1:54329` is fixed | Add explicit settings. The Windows defaults stay |
| Password files are ignored on Linux when other users can read them, which happens with Windows mounts | Read the password from a Compose secret file |
| The API accepts only loopback Host and Origin names | Allow the one internal name `api:8000` by configuration. Origin rules do not change |
| The website calls a fixed API address | Add one server-side setting, checked against a fixed list |
| The Ollama address is fixed in an evaluated module | Inject another transport from outside. The evaluated module and its settings stay the same |
| **The 16 GB memory check does nothing on Linux.** `free_memory()` returns "unknown" there, and unknown is accepted | **Mandatory for 5C:** in a container, unknown must mean "do not start the model". The worker then needs a trusted reading of Windows memory |
| Docker and the model compete for memory. WSL may use about half of the 31 GB | Measure first. If 16 GB cannot stay free, containers use scripted responses and live reviews stay native |
| The worker needs time to finish a review | Use an init process and a stop period of 240 seconds. After a forced stop, the normal recovery runs |

### Reaching Ollama safely

Ollama has no login, so it must keep listening on `127.0.0.1` only. `OLLAMA_HOST=0.0.0.0` is not acceptable. Docker Desktop
offers the name `host.docker.internal` for the Windows host. Reports say that it reaches loopback services, and Ollama's code
accepts that name. **This has not been tested here.**

The proposed path is a small relay with one fixed destination. It passes only the four calls that TaintTrace uses:
`/api/tags`, `/api/ps`, `/api/generate` and `/api/chat`. It can reuse the `api` image. Pulling, deleting or creating models is refused. If the test fails,
containers use scripted responses and live reviews stay native.

### Startup, data and source

- Order: `db` is healthy, `migrate` finishes, `api` is healthy, then `worker` and `web` start.
- Health checks test the service itself. A missing Ollama is shown to the user and does not restart anything.
- The database uses a new named volume. The private Windows cluster is never mounted or imported.
- Setup creates random passwords and the startup token in a private folder. Nothing goes into Git, an image or an environment
  variable.
- Only one chosen source folder is mounted, read-only. Evidence snapshots have their own volume.

**Acceptance criteria**

- **Mandatory:** when a container cannot measure free memory, real model inference is refused. A test proves it. The 16 GB rule
  does not change.
- Only `web` publishes a host port, bound to `127.0.0.1`. PostgreSQL, the API and the worker stay private.
- Docker uses a new, separate database volume. Ollama stays outside Docker and is not exposed publicly.
- Login, Host, Origin and header checks and the deterministic guards stay as they are.
- Compose starts every container as a non-root user with a read-only root, no added capabilities, `no-new-privileges`, limits and
  an init process. PostgreSQL starts as `postgres`, so `gosu` is never used.
- The images are scanned again, and the [tests deferred by 5B](phase-5b-review.md#required-in-5c) are run.
- One documented command starts the application, and one stops it.
- A scripted investigation works from import to decision. It survives a restart, and an interrupted job recovers.
- From another device, no port answers. From inside `web`, the database does not answer.
- Wrong Host, Origin, token and CSRF values are refused, as in the native application.
- A write to the source mount fails.
- Normal commands keep the volume. The guide names the one command that deletes it and warns about it.
- Native Windows tests pass. The private cluster is unchanged.

**Risks.** Memory and heat are the main ones. A live model test in containers is a separate, optional step.
**Approval boundary:** the code changes above, creating the volume, and any live model run. WSL limits stay as they are unless
the maintainer decides otherwise.

## 5D: GitHub Actions

The [5D review](phase-5d-review.md) records the implementation. All workflows passed on one commit, and the maintainer [accepted 5D](phase-5d-review.md#acceptance-record) on December 28, 2026, with one [waived criterion](phase-5d-review.md#waived-criterion).

| Workflow | Runner | Checks |
| --- | --- | --- |
| Python | Windows and Ubuntu | Ruff, formatting, regression tests, PostgreSQL tests, `pip check` |
| Frontend | Ubuntu | TypeScript, ESLint, Vitest, OpenAPI consistency, production build |
| Browser jobs | Windows Edge and Ubuntu Chromium | Native and container Playwright, with scripted answers and accessibility checks |
| Containers | Ubuntu | Image builds, native Linux isolation and Compose integration |
| Security | Ubuntu, also weekly | Python and npm advisories, runtime releases, secret and image scans |

**Windows-only tests.** File permissions (`icacls`) in `test_database.py`, the junction test in `test_evidence.py`, the
Ctrl+Break test in `test_semgrep_integration.py`, and the PowerShell launcher. The browser test uses a Windows Python path and
Microsoft Edge. **Linux only on this project so far:** the two symlink tests, which this Windows account cannot run. 5B ran the
Python suite in a Linux container: 685 passed and 2 Windows-only tests were skipped.

**Safety rules**

- `permissions: contents: read`. A job gets more only with a written reason.
- `pull_request`, never `pull_request_target`. No secrets, no cloud login and no deployment.
- Each third-party action is pinned to a full commit SHA. In 2026 a popular scanner action was
  [compromised through moved tags](https://github.com/advisories/GHSA-69fq-xp46-6x23).
- Each job has a time limit, and a newer push cancels the older run.
- Test artifacts stay on the disposable runner. Persistent caches and artifact uploads are disabled.
- The held-out cases and private folders are not in Git, so CI cannot read them.

**Free limits.** [Standard runners are free for public repositories](https://docs.github.com/en/billing/concepts/product-billing/github-actions).
Jobs select exact Python and Node versions and provision PostgreSQL 17.12 explicitly. The historical Windows Python version is 3.13.7. The Linux test image uses 3.13.18. See the review for expected runner time and storage usage.

**Acceptance criteria**

- All workflows pass on one commit, and a deliberate failure in each group is reported. Skipped tests are listed.
- No job contacts Ollama or downloads a model.
- An advisory without a fix needs a written exception with a review date. It is never silently ignored.

**Risks.** Timing tests can be unstable on shared runners; a retry must stay visible. A new advisory can fail an unrelated
change, so advisory checks run separately from code checks. **Approval boundary:** the workflow files, and the maintainer's
push that starts them. Changes to repository settings are made by the maintainer.

## 5E: AWS study and optional demonstration

**Azure became the preferred platform on December 28, 2026.** The [readiness document](phase-5e1-readiness.md) has the security review, the cost, the checklist and the runbook. **On December 30, 2026 the maintainer [deferred the deployment](phase-5e1-readiness.md#deferral)**, because the price could not be confirmed. No resource was created, and creating one needs a separate approval. The AWS design below stays as the earlier alternative.

**Learning goal.** Deploy, reach, observe and completely remove one small service, with least privilege and known cost.

### First, without creating anything

Student verification is approved. The credits, their expiry and the covered services are **not verified**. The maintainer
checks these in the AWS console:

- **Billing, Credits:** amount, expiry date and eligible services.
- **Account plan:** a [free plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier.html) closes the
  account when it ends or its credits run out. A paid plan charges the card.
- The root user has multi-factor login and no access keys.

### Options

| Option | AI | Estimated cost | View |
| --- | --- | --- | --- |
| No deployment | Local and real | CAD $0 | Valid. The project works without a cloud |
| **`t3.medium`, scripted responses** | **None. The screen must say so** | CAD 0.62 for 8 hours, CAD 1.85 for 24 hours | Recommended, for some hours |
| The same machine for a month | None | CAD 56 | Rejected, above the CAD 30 ceiling |
| `g4dn.xlarge` with GPT-OSS 20B | Real | CAD 6.90 for 8 hours, with 100 GB of disk | Not recommended |

Estimates use public list prices for Canada Central from December 24, 2026, at 1.4339 CAD per USD. They include disk and a
public IPv4 address, not tax. The disk price for that region is not confirmed. The GPU option has less video memory than the
model comfortably needs, has not been evaluated, and new accounts often have no GPU quota.

ECS, RDS and a load balancer were considered. They add services and cost without helping this learning goal.

### Design of the demonstration

- One EC2 machine runs the Compose application with fixture source only. No private data is uploaded.
- **No inbound port is open.** The maintainer connects through
  [Session Manager port forwarding](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-sessions-start.html)
  and opens `127.0.0.1:3000`. The Host and Origin checks work without change.
- The machine has a role with Session Manager rights only. No IAM access key is created.
- The disk is encrypted and deleted with the machine. Metadata access needs IMDSv2.
- Secrets are generated on the machine and disappear with it.
- Every resource has the tags `project`, `owner-role` and `delete-after`. Basic monitoring is enough.
- Budget alerts are set at CAD 5, 15 and 25 equivalents. **An alert is not a spending limit:** AWS updates this data only a few
  times a day.

TaintTrace assumes one trusted local user. A public site would need real accounts, roles, HTTPS, rate limits and a new security
review. That is outside Phase 5.

**Teardown.** Terminate the machine. Then check the disks, snapshots, addresses, network interfaces, security groups, roles and
logs in the used region. Check the bill the next day and again after a week.

**Acceptance criteria**

- The accepted mcp and wcmatch risks are assessed again.
- Credits, plan, region, exact price and end time are written down before approval.
- A port scan from outside finds nothing open. The scripted workflow works through the private tunnel.
- Teardown is complete on the same day, and the final cost is recorded.

**Risks.** A forgotten resource, credits that do not apply, and taxes. **Approval boundary:** every AWS resource needs separate
and explicit approval, with a maximum cost and an end time. This plan is not that approval.

## 5F: code quality and maintainability

The maintainer changed the content of 5F on December 28, 2026. It is now an audit of the code, followed by improvements with a clear benefit. The [roadmap](roadmap.md#phase-5f-code-quality-and-maintainability) has the scope and the rules, and the [audit plan](phase-5f-plan.md) has the steps.

**Result:** eight of the ten recommended improvements are done, and the maintainer [accepted 5F](phase-5f-review.md#phase-5-closure) on December 30, 2026. The settings page and the logs moved to Phase 6. A newer Python for Windows stays deferred.

The former content, the final verification, moved to the [final release](roadmap.md#final-release) with all its criteria.

**Approval boundary:** the audit report comes first. Each refactoring needs its own approval.

## Decisions for the maintainer

| Decision | Recommendation | Needed before |
| --- | --- | --- |
| 5A upgrades A1 to A5 | Decided: A1, A2 and A3 approved and done, A4 deferred, A5 accepted for now | Done |
| Separate API and worker images | Decided and built, from one Dockerfile | Done |
| Findings in the Debian packages of the images | Decided: accepted for restricted local use only, with the [risk register](phase-5c-review.md#risk-register) | Again before 5E |
| Live model from containers | Not built. Real reviews stay native. A later relay needs its own approval | Open |
| Smaller base images for `api` and `web` | Test distroless with an approved download, after 5D can compare scans | 5E |
| Repository stays public | Yes, which keeps standard runners free | 5D |
| Cloud demonstration | [Deferred](phase-5e1-readiness.md#deferral) on December 30, 2026. Azure stays the preference. The price in Denmark East is not confirmed | A later session |

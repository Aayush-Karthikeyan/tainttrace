# Release readiness review

**Reviewed on December 27, 2026 as a public portfolio project, and updated on December 28 with the maintainer's decisions.** This is a list of findings. Apart from the decisions marked below, nothing on it is approved or done.

**Short answer.** The engineering is ready to show. The presentation is not. A visitor finds strong tests, honest results and careful security work, but no license, no picture and no short path to a running demonstration.

## Findings

| Area | State | Finding |
| --- | --- | --- |
| README accuracy | Good | The statements checked match the code and the evaluation. The failed evaluation target is stated openly. Some text uses internal names such as "Checkpoint 4D", which mean nothing to a visitor |
| README length | Weak | About 1,900 words. Old experiments and command-line workflows stand between the summary and the links |
| Installation | Mixed | The Windows guide is complete but long. No page starts with `git clone` |
| Demonstration | Good, hard to find | Compose starts everything with one command after one build. The guide shows only PowerShell. `python3 scripts/compose.py` also works on Linux, and CI uses it, but the guide does not say so |
| Architecture documents | Good | A diagram, design reasons and limits. All documents together have about 60,000 words, so a visitor needs a reading order |
| Tests | Strong | More than 800 Python tests on Windows and Linux, 20 website tests, two browser flows with accessibility checks. Code coverage in percent is not measured |
| CI | Strong | Four workflows. The README shows the badge of only one |
| Security limits | Strong, scattered | Documented in the 5A to 5D reviews. `SECURITY.md` does not link to them. It names GitHub's private reporting "if enabled", and GitHub shows that it is **not enabled** |
| AI evaluation | Strong and honest | The [result is negative](evaluation.md#phase-32) and says so |
| License | **Missing** | The repository is public without a license. Others may read it, but have no permission to use, change or share it |
| Attribution | Partial | Dependencies are pinned, but no notice lists their licenses. By their package metadata, most are MIT, BSD, ISC or Apache. Some are LGPL (Semgrep, psycopg, the image library of Next.js) or MPL (certifi, meteorjson, and lightningcss and axe-core for development). The Debian packages in the images have their own licenses. This is an inventory, not legal advice. It matters most if images are published |
| Reproducibility | Good | Linux packages are locked with checksums, images by digest. The Windows lockfile has versions only |
| Screenshots | **Missing** | See the warning below |
| Repository page | Weak | No topics, no website link, no release |

**Warning about screenshots.** The Windows browser test saves pictures that name `gpt-oss:20b` with an inference time. A script wrote those answers. Never publish them. Use the pictures of the container test, which carry the label "Scripted demonstration", or a real review with its real model.

## Essential before a public deployment

1. **Add a license.** The maintainer prefers MIT. First review what the third-party licenses require. No license is added yet.
2. **Keep the advisory dates.** [Checkpoint 5D is accepted](phase-5d-review.md#acceptance-record) for restricted local use and CI only. Look at the `less` review again by January 11, 2027 and at the other exceptions by January 26, 2027. The Security workflow fails after these dates.
3. **Record the public demonstration.** The form is approved: a [scripted recording without a server](phase-5e-azure-proposal.md#recommendation). A genuine local AI demonstration stays a goal.
4. **Label it.** Every picture, video and page says that a script made the recommendations.
5. **Before any cloud machine, also a private one:** decide again on the image findings, which are accepted for local use only.
6. **Scan the complete Git history for secrets.** CI scans the current files only.
7. **Switch on private vulnerability reporting** in the GitHub settings, or name another private way in `SECURITY.md`.

## Useful before the portfolio release

1. Shorten the README to one screen: the problem, one labeled picture, three design decisions, the honest result, and a demonstration in three commands. Move the old experiments into the documents.
2. Add a Linux and macOS line to the container guide, after testing it from a new clone. Containers were tested on x86-64 only.
3. Add a two-minute video of the scripted demonstration, and later one real local review.
4. Add a page of third-party licenses.
5. Show all four badges, and add topics and a plain description.
6. Add a short reading order: README, architecture, evaluation, failure log. The failure log shows real debugging and is worth pointing at.
7. Rewrite the AWS design in the Phase 5 plan once the Azure design is verified.
8. Publish release 1.0 with notes and known limits.

## Optional later

- Measure code coverage and publish the number without making it a target.
- Add package checksums to the Windows lockfile, and finish the deferred Windows Python upgrade.
- Correct the Windows port check, which does not notice a program that listens on all addresses.
- Test smaller base images, to reduce the number of open image findings.
- Test one private cloud run with the real model, if a budget is approved.
- Accounts, request limits and separate data for each visitor, only if a live public version is ever wanted.

Not recommended: Kubernetes, microservices, Terraform, Redis or more databases. They would add things to explain and solve no present problem. [Phase 6](roadmap.md#phase-6-infrastructure-engineering) of the roadmap may use some of them as local exercises. A release does not need them.

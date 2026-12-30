# Security

TaintTrace is designed for defensive, read-only review of existing scanner findings in authorized source snapshots. Investigation assessments require human judgment. Keep benchmark applications offline as source and keep private repository content, credentials and raw evidence out of public reports.

Report a vulnerability in TaintTrace through GitHub's private vulnerability reporting feature if enabled. Otherwise, request a private reporting channel from the maintainer without posting sensitive details publicly.

## Advisory maintenance

The [Security workflow](.github/workflows/security.yml) blocks every known advisory that the maintainer has not approved for one exact package version in one exact image. The approvals and their end dates are in the [exception list](.github/advisory-exceptions.json). The maintainer adopted this rhythm on December 30, 2026:

| When | What is reviewed |
| --- | --- |
| Every Monday, after the scheduled run | All new low and medium advisories together. The maintainer also looks for fixed packages and compares the list with CISA's list of exploited vulnerabilities, because the workflow does neither |
| As soon as it is known | High, critical and unrated advisories, known exploitation, a fix for an approved advisory, and flaws in the software of a cloud machine that runs or is planned |
| In the week before an end date | Every approval that is about to end |

- **The workflow stays red until each new advisory is fixed or approved.** Nothing is released or deployed while it is red.
- The maintainer approves each advisory in writing, by its number, for exact versions and images, with an end date. Nothing is approved by its rating, for a whole package family, or without an end date.
- When a fixed package exists, the package is updated instead of approving the flaw for longer.
- A low or medium advisory needs a short entry with its source, rating, fix and the reason why the code is not reached. A high or critical one needs a full review.

Between two Mondays, a new high advisory is noticed only when the workflow runs or somebody looks.

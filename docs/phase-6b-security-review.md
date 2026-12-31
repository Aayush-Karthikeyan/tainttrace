# Security review of the monitoring images

**Status: waiting for the maintainer's decision, December 30, 2026. Both images stay blocked.** They were downloaded, and their files were read as data. No program in them has ever run. This review grants no exception and changes no rule of the [security policy](../SECURITY.md#advisory-maintenance).

## Result

| Image | Flaws in the program itself | Open flaws in its libraries | Does it fit? |
| --- | --- | --- | --- |
| Prometheus 3.13.7 LTS, distroless | Every published one is fixed in this version | **9**: one high, three moderate, five without a rating yet | Yes |
| Grafana OSS 13.4.1, distroless slim | Every published one is fixed, except [two medium ones](#two-unclear-entries) for which the vendor names no fixed version | **3** moderate, which Prometheus has too | **No.** It has no [data source for Prometheus](#the-grafana-image-does-not-fit) |

- The scanner reported 127 pairs of a package and an advisory. They are 65 different advisories. **56 of them do not apply, and 9 are open.**
- None of the nine is on [CISA's list](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) of exploited flaws, version 2026.12.30.
- No release of either program fixes all of its open flaws today.
- **The scanner misses most newer advisories about Grafana.** It reported 14 of the 92 that the vendor has published for Grafana OSS since May 2025. The other 78 were [compared by hand](#what-the-scanner-does-not-see).

"Fixed" means that the advisory names a fixed version up to the reviewed one. It does not prove that an image has no other flaw.

## The nine open advisories

| Advisory | Rating | Where, and the fixed version | What has to happen | In this setup |
| --- | --- | --- | --- | --- |
| [CVE-2026-85280](https://github.com/go-openapi/swag/security/advisories/GHSA-hwp8-w8pv-xq8f) | **High** | Prometheus: YAML library `yamlutils` 0.26.0, fixed in 0.27.1 | This library reads a crafted YAML text and uses all memory or processor time | Not reached. Prometheus reads its settings, rules and tests with [another YAML library](https://github.com/prometheus/prometheus/blob/v3.13.7/config/config.go), and these files are our own |
| [CVE-2026-97048](https://pkg.go.dev/vuln/GO-2026-7037), [CVE-2026-97049](https://pkg.go.dev/vuln/GO-2026-7039) | None yet | Prometheus: Go 1.26.11, fixed in 1.26.12 | A client sends a crafted form, and Prometheus uses much memory | **Only Grafana could send it.** No other container reaches the query address. Prometheus may use 384 MiB at most |
| [CVE-2026-97044](https://pkg.go.dev/vuln/GO-2026-7051) | None yet | Prometheus: Go 1.26.11 and `x/net` 0.62.0, fixed in 1.26.12 and 0.64.0 | Prometheus is told to contact a very long, invalid host name | Not reached. It contacts two fixed names and follows no redirect |
| [CVE-2026-97047](https://pkg.go.dev/vuln/GO-2026-7052) | None yet | The same two | A program passes on the answer of a malicious server | Not reached. The code that passes answers on is not in the program |
| [CVE-2026-97053](https://pkg.go.dev/vuln/GO-2026-7049) | None yet | Prometheus: Go 1.26.11, fixed in 1.26.12 | A program uses an encrypted proxy | Not reached. No proxy is set |
| [CVE-2026-162186](https://github.com/advisories/GHSA-fjhj-hvgg-j937), [CVE-2026-162188](https://github.com/advisories/GHSA-49pp-h3pg-v763), [CVE-2026-162195](https://github.com/advisories/GHSA-g3pw-h497-xqr9) | Moderate | Both images: OpenTelemetry exporters, fixed in 1.48.0 and 0.24.0 | A program sends its own traces, metrics or logs to a collector | Not reached. Neither program has a collector |

**What they have in common.** Six of the nine stop or slow down a program, one hides data from a collector, and two can disclose data. None changes a review, because neither program can reach the database, the website or the source code. The worst case here is a monitoring service that stops. The application keeps running without it.

**Why no update helps yet.** Prometheus 3.13.7 of December 9 is the newest long-term release. It was built with Go 1.26.11, although [1.26.12](https://go.dev/doc/devel/release) had appeared one day earlier. Prometheus 3.17.0 has the repaired YAML library, but its `x/net` and OpenTelemetry versions are still affected, and it gets no long-term support. Grafana 13.4.1 of December 22 is the newest release, one week older than the OpenTelemetry advisories.

## Why 56 reported advisories do not apply

| Group | Advisories | Reason |
| --- | --- | --- |
| Grafana itself | 50: 4 critical, 18 high, 25 moderate, 3 low | Grafana's program calls its own version `(devel)`, so the scanner lists every flaw that ever had an entry. Each one was compared with its fixed or last affected version. All of them ended before 13.4.1 |
| Prometheus itself | 3: CVE-2026-42154 (high), CVE-2026-40179 and CVE-2026-44903 (moderate) | The same problem with the version. They were fixed in 3.11.2 and 3.11.3 |
| Encryption for Amazon S3 | 2: CVE-2020-8911 and CVE-2020-8912 | The package is listed, but this part of it is not in the programs |
| OpenPGP | 1: GO-2026-5932 | The same |

Two of the 50 are known to be exploited: CVE-2021-39226 (snapshots) and CVE-2025-4123 (redirects to foreign plugins). Both were fixed long before 13.4.1.

## What the scanner does not see

**Grafana.** The vendor publishes [its own list](https://grafana.com/security/security-advisories/) first, and the databases of the scanner follow late or never. Of the 92 entries for Grafana OSS, 78 were not reported: 2 critical, 23 high, 50 medium and 3 low. 51 of them were published after June 9, 2026.

- 84 of the 92 name a fixed version up to 13.4.1.
- Eight appeared on December 22, 2026, together with 13.4.1, and name no version. Six of them are in the [list of changes](https://github.com/grafana/grafana/blob/main/CHANGELOG.md) of 13.4.1.
- The most serious one is [CVE-2026-142621](https://grafana.com/security/security-advisories/cve-2026-142621/), **critical with 9.2**. A crafted SQL expression could run foreign code in Grafana, and the function is on by default since 13.1.0. Version 13.4.1 fixes it. The [settings file](../containers/observability/grafana.ini) also switches the function off, which the vendor names as a full protection.

### Two unclear entries

The list of changes does not name [CVE-2026-111023](https://grafana.com/security/security-advisories/cve-2026-111023/) (5.4) and [CVE-2026-111019](https://grafana.com/security/security-advisories/cve-2026-111019/) (5.0). Older release lines got the repair on the same day, so 13.4.0 probably had it already, but the vendor does not say so. The first one needs an administrator who connects a folder of the server. The second one needs a data source for Loki. This setup has one local administrator and no Loki.

**Prometheus.** Its [own list](https://github.com/prometheus/prometheus/security/advisories) has six entries, the newest of April 27, 2026. All were fixed by 3.11.3. The scanner did not report one of them, CVE-2026-42151 (high).

**Debian.** The scanner names Debian packages in both images but could not show that it checks them. A comparison by hand closes this gap. The packages hold only data files: basic folders, network names, media types, time zones and root certificates. No Debian program or library is inside. [Debian's tracker](https://security-tracker.debian.org/tracker/) lists exactly these versions as the newest for Debian 13, without an open flaw. 932 files match the checksums of their packages. One differs in both images, `usr/lib/os-release`, which the Distroless project writes itself.

**What stays unknown:**

- About 5,300 files of Grafana's website. No scanner lists the libraries in them.
- Whether the programs match the published source. The program of Prometheus names the commit of its release but marks itself as changed. Grafana's build commit is not public.
- Flaws that nobody has published yet.

## The Grafana image does not fit

The approved plan expected a built-in data source for Prometheus. **That was wrong.** [Slim images leave out the bundled plugins](https://grafana.com/docs/grafana/latest/setup-grafana/configure-docker/), and the files of the image confirm it. The dashboard would stay empty. There are three ways out:

| Choice | Download | For it | Against it |
| --- | --- | --- | --- |
| A. The standard image `13.4.1-distroless` | 499.5 MB | One part, complete | The largest one. All bundled plugins come along and need a review |
| **B. The slim image and the plugin [`prometheus`](https://grafana.com/grafana/plugins/prometheus/) 13.3.2** | 17.8 MB | The smallest addition. The vendor signs it. It is mounted read-only and needs no internet | One more part to fix, scan and update |
| C. No Grafana | None | None of the Grafana advisories matters any more. Prometheus shows alerts and simple graphs itself | No dashboard, and Prometheus asks for no login unless one is set up |

**B is recommended.** The plugin has not been downloaded or scanned. It is fixed by its SHA-256 `e4a7abf4b3a6fc56bfae0dce56868941555b7107376ac516644d45df6aa5e60f`.

## Decisions for the maintainer

1. **A small first step.** Run only `promtool` from the reviewed Prometheus image, without a network, without secrets and with a read-only file system. It checks the settings and the prepared alert tests. Nothing listens, and nothing is downloaded.
2. **Grafana:** A, B or C.
3. **The nine open advisories.** Either approve them by number for exactly these two images, for local use only and until January 26, 2027 at the latest, or wait for repaired releases. Prometheus needs all nine, Grafana the three of OpenTelemetry.
4. After 2 and 3, the digests of the approved images are entered in [compose.py](../scripts/compose.py) as `APPROVED_MONITORS`, and the complete stack can start for its live tests. The list is empty now, so `observe-start` refuses.

Waiting costs nothing. Without the additional Compose file, the application starts exactly as before, and the two images are neither needed nor started.

## Repeating the check

```powershell
.\.venv\Scripts\python.exe scripts\ci_advisories.py observability C:\path\to\osv-scanner.exe
```

The command scans both images without any exception, prints every pair and ends with an error as long as one is left. It is a manual command. The [Security workflow](../.github/workflows/security.yml) does not run it yet, because it would block every other change until the decision. After a decision, the approved numbers and this check belong in the workflow.

**A green scan is not enough for Grafana.** The weekly review must also read the vendor's list.

## How it was checked

| Artifact | Fixed by | Content |
| --- | --- | --- |
| [Prometheus 3.13.7](https://github.com/prometheus/prometheus/releases/tag/v3.13.7), distroless, `linux/amd64` | `sha256:4d8daef6a5637305980a935df94f4b329dbcdbc022a64b35a7c584fa2a2c83de` | 965 files. Go 1.26.11 |
| [Grafana OSS 13.4.1](https://hub.docker.com/layers/grafana/grafana/13.4.1-distroless-slim/images/sha256-7cc76953fd56a686f504fe3457bad766db2d2178285a087cb6c24c2b96502a0f), distroless slim, `linux/amd64` | `sha256:7cc76953fd56a686f504fe3457bad766db2d2178285a087cb6c24c2b96502a0f` | 6,290 files. Go 1.27.5 |
| [prometheus-client 0.27.0](https://pypi.org/project/prometheus-client/0.27.0/#files) | SHA-256 `1698cdc725dec6256cc9e7080217907ac8dd6cc7fa580eefd11af72c9db10b78` | Python only. No known advisory |

- Both images were saved as archives and scanned with OSV-Scanner 2.8.1. It listed 237 Go packages for Prometheus and 515 for Grafana, and it reported 26 and 101 pairs.
- The list of libraries was also read directly from the programs. The names of the compiled functions show which affected code is inside.
- The ratings come from the advisories. "None yet" means that the Go project published no rating.

## All reported identifiers

| Group | Identifiers |
| --- | --- |
| Open | CVE-2026-85280, CVE-2026-97044, CVE-2026-97047, CVE-2026-97048, CVE-2026-97049, CVE-2026-97053, CVE-2026-162186, CVE-2026-162188, CVE-2026-162195 |
| Grafana, critical | CVE-2018-15727, CVE-2022-39328, CVE-2023-3128, CVE-2024-9264 |
| Grafana, high | CVE-2020-12458, CVE-2020-12459, CVE-2021-39226, CVE-2022-31097, CVE-2022-31107, CVE-2022-31123, CVE-2022-35957, CVE-2022-36062, CVE-2022-39306, CVE-2022-39307, CVE-2023-2801, CVE-2024-1313, CVE-2024-1442, CVE-2025-4123, CVE-2025-6023, CVE-2026-9029, CVE-2026-42127, CVE-2026-42129 |
| Grafana, moderate | CVE-2018-12099, CVE-2018-18623, CVE-2018-18624, CVE-2018-18625, CVE-2018-1000816, CVE-2019-13068, CVE-2019-19499, CVE-2020-11110, CVE-2020-12245, CVE-2020-13430, CVE-2020-24303, CVE-2022-31130, CVE-2022-39229, CVE-2022-39324, CVE-2023-2183, CVE-2023-4822, CVE-2024-6322, CVE-2024-11741, CVE-2025-3415, CVE-2025-41117, CVE-2026-10601, CVE-2026-21724, CVE-2026-27877, CVE-2026-33380, CVE-2026-33381 |
| Grafana, low | CVE-2024-10452, CVE-2025-1088, CVE-2026-21727 |
| Prometheus | CVE-2026-40179, CVE-2026-42154, CVE-2026-44903 |
| Code not inside | CVE-2020-8911, CVE-2020-8912, GO-2026-5932 |

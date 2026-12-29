# Checkpoint 5E.1: readiness for a private Azure demonstration

**Status: draft of December 28, 2026, for the maintainer's review. Nothing was created in Azure, no Azure sign-in was used by the author of this draft, and nothing was spent.** No Azure command below has been run. It follows the [Azure proposal](phase-5e-azure-proposal.md).

## Result

| Question | Answer |
| --- | --- |
| Architecture | One Ubuntu 24.04 machine runs the existing scripted Compose application for one session of three hours. An SSH tunnel is the only way in. Then everything is deleted |
| Region | **West US 2.** The account does not offer the suitable sizes in Canada Central |
| Machine | `Standard_B2als_v2`: 2 vCPU, 4 GiB, AMD x86-64 |
| Fallback | `Standard_B2as_v2` with 8 GiB |
| Application code | No change |
| Estimated cost | **USD 0.18, about CAD 0.26**, for the whole session with setup and teardown. The machine alone is USD 0.11 of that |
| Ready to deploy? | **Not yet.** No technical blocker is known. [Two decisions and a recheck](#blockers) are open |

The maintainer checked the account in the portal: the student subscription is active, West US 2 is allowed, both sizes can be chosen, the processor quotas are sufficient, and a monthly budget of CAD 5 sends alerts at 50%, 80% and 100%.

**Spending limit: verified.** On December 28, 2026 the maintainer ran the read-only command of [step 1](#1-read-only-checks-cloud-shell). It returned spending limit `On` and offer `AzureForStudents_2018-01-01`.

## Blockers

| Still open | How it is resolved |
| --- | --- |
| 1. The security approvals cover local use and CI only | The maintainer decides [S1 to S3](#decisions-s1-to-s3) in writing. None is accepted by this draft |
| 2. No approval to create resources | [Approval B](#checklist): a written approval with a date, an end time and a maximum of CAD 5 of credit |
| 3. New advisories can appear on any day | The [recheck on the day](#recheck-on-the-day) must pass |

**Resolved on December 28, 2026:**

- **The Security workflow is green again.** All four workflows passed on commit [`6e36335`](https://github.com/Aayush-Karthikeyan/tainttrace/commit/6e363352739d13ca17056e3a0cfc03996653de40), with the [two Perl advisories](phase-5d-review.md#two-perl-advisories-added-on-december-28-2026) in the policy.
- The spending limit is `On`, and the firewall concern is [solved and tested](#the-guard).
- The libraries that Semgrep brings itself were [examined](#libraries-inside-the-semgrep-package). They are a limited risk and no blocker for this session.

**Do the session before January 11, 2027.** The `less` review ends then.

## Security review for Azure

### What changes compared with local use

- The machine has a public address. One Azure rule allows SSH from the maintainer's address, and nothing else can come in.
- The containers run directly on a Linux host, next to Azure's two internal addresses. The guard below handles this.
- **A break-out from a container would reach less than at home.** The machine holds a public repository, fixtures and random passwords. It has no Azure identity, no private files and lives for three hours.

### Every open finding

5C asks for a look at every entry before cloud work. On December 28, 2026 all 257 accepted advisories were read again in OSV: **none has a fix for Debian 13, and none was withdrawn.** All packages of the four images were then checked for entries outside that list. This found [two new ones](#two-new-perl-advisories), so **259 distinct advisories are open**. They stand for 1,176 entries, because the policy lists each advisory for each affected package and image. The images are the ones reviewed in [5C](phase-5c-review.md#risk-register) and [5D](phase-5d-review.md#advisory-exceptions), with the same digests and pinned packages. "Not reached" is a reading of our configuration, not a proof.

| Group and number of advisories | Packages | What an attacker would need | In this deployment |
| --- | --- | --- | --- |
| Command-line programs and login tools, 56 | acl 2, apt 1, attr 1, bzip2 1, coreutils 4, dash 2, diffutils 1, dpkg 1, gnupg2 5, less 1, ncurses 2, pam 3, perl 14, shadow 2, systemd 6, tar 4, util-linux 6 | To run these programs in a container, or to feed them a crafted file | Nobody logs in to a container. Start scripts and health checks use fixed input |
| SQLite, 50 | sqlite3 | To run SQL of their own, or to open a crafted database. Many concern optional extensions | TaintTrace keeps one small lock file and accepts no SQL or database file |
| Unused PostgreSQL features, 59 | libxml2 19, krb5 13, gnutls28 9, openldap 5, libxslt 3, llvm 3, cyrus-sasl2 2, libgcrypt20 2, p11-kit 2, icu 1 | XML functions, Kerberos, LDAP, foreign certificates or crafted SQL | PostgreSQL **loads** most of these libraries, but nothing calls the faulty parts. Login is by password on an internal network, and the image holds no Kerberos key. The SQL comes from TaintTrace's code, not from a visitor |
| Core libraries, 21 | glibc 11, gcc-14 7, openssl 3 | Hostile patterns, character sets, DNS answers, certificates or DTLS packets | The running containers make no connection to the internet. **This group deserves the first look when a fix appears**, because every program loads these libraries |
| Go code in `gosu`, 66 | go 65, sys 1 | `gosu` must run | PostgreSQL starts as its own user, so it never runs. A test checks this |
| Python packages of the worker, 7 | mcp 5, wcmatch 2 | An MCP connection, or hostile file names | No MCP server or client starts. Only two fixtures are scanned |

**Result:** Azure opens no new path to any of the 259. The next sections give the evidence.

### Severity and exploitation

| | Critical | High |
| --- | --- | --- |
| Score in OSV | 5 | 51 |
| `gosu`, without a score in OSV. Rated by CISA in the CVE record | 4 | 34 |
| **Total of 259** | **9** | **85** |

- **None of our CVEs is in CISA's [list of exploited vulnerabilities](https://www.cisa.gov/known-exploited-vulnerabilities-catalog)**, read on December 28, 2026.
- For ten critical and high entries, CISA notes a public proof of concept. They are marked with * below.
- Six entries have no score anywhere: the two new Perl entries, and four from 2005 to 2011 in tar, shadow, glibc and gnutls28. The new Perl entries are treated as high, like the related CVE-2026-148636.
- Earlier reviews said that the `gosu` entries have no score. The ratings above are new information, and the conclusion is the same: `gosu` does not run.

**The nine critical entries**

| Entry and score | Package, images | What it needs | Why it is not reached, and the evidence |
| --- | --- | --- | --- |
| CVE-2019-1010022, 9.8 | glibc, all | Another memory fault first. It weakens a protection | It is not an entry by itself. Debian calls it unimportant. **It stays relevant if another fault is found** |
| CVE-2026-151128, 9.8, and CVE-2026-151129, 9.1 | perl, all | A Perl program that loads modules by a hostile name | `Module/Load.pm` is absent from `api`, `worker` and `web`. In `postgres` it exists, but the start script runs no Perl |
| CVE-2026-6653, 9.8 | libxml2, `postgres` | Hostile XML | TaintTrace's code contains no XML function. A visitor cannot send SQL |
| CVE-2026-129483*, 9.3 | cyrus-sasl2, `postgres` | The SRP login method on a server | Debian builds the package without it, and LDAP is not configured |
| GO-2026-6604, 9.8 | `gosu`, `postgres` | Windows | The image is Linux |
| GO-2026-5026, 9.6, GO-2026-4337 and GO-2026-6612, 9.1 | `gosu`, `postgres` | Internet names, TLS or an HTTP/2 server | `gosu` only changes the user and has no network function. The start script calls it only as root, and we start as user 999 |

**The 85 high entries**

| Package, images | Entries | Why it is not reached, and the evidence |
| --- | --- | --- |
| sqlite3, all | CVE-2026-119373*, -119374, -119379, -119586, -154739, -154740, -159452, CVE-2025-70873* | They need full-text search, sessions, the SQLite shell or ZIP functions with foreign SQL or files. In the containers, the code opens one lock file of its own |
| util-linux, all | CVE-2026-76642*, -78408*, -78409*, -78410* | Mount and namespace commands. No container has the rights: `CapEff` is 0 and `no-new-privileges` is on |
| glibc, all | CVE-2019-1010023*, -9192, CVE-2018-20796, CVE-2026-146837, -146838 | `ldd` on a foreign file, hostile patterns, a hostile `LANG` value or the CP1255 character set. The images set these values, not a visitor |
| gcc-14, all | CVE-2026-95619, -102010 | Checked in every binary file, see [the C++ library](#the-c-library) |
| openssl, all | CVE-2026-120664 | A program that accepts every certificate error. Running containers make no TLS connection. It delays, it does not break in |
| perl, all | CVE-2026-9538, -82560, -148636 | No Perl program is started |
| pam, ncurses, acl, attr, all | CVE-2025-8941, CVE-2026-137898, CVE-2025-69720*, CVE-2026-54369, -54370, -54371 | Login and command-line tools. Nobody logs in, and setuid programs gain nothing with `no-new-privileges` |
| libxml2, `postgres` | CVE-2026-74860, -11979, -86138, -86140, -86142, -86143, -86144 | As for the critical entry |
| krb5, `postgres` | CVE-2026-137717, -144713, -144714, -144715, -107778, CVE-2024-26461*, CVE-2018-5709 | Mostly faults of a Kerberos server. The library is loaded, but the image has no Kerberos key, and only our own containers reach the port |
| cyrus-sasl2, openldap, gnupg2, libgcrypt20, icu, `postgres` | CVE-2026-107161, CVE-2015-3276, CVE-2017-17740, CVE-2026-24882, CVE-2018-6829, CVE-2026-137326 | LDAP, encryption tools and a text converter that nothing uses. The database uses its built-in locale |
| mcp, `worker` | GHSA-84m7-p3x7-pcfv, GHSA-qx49-fqc8-xw99 | An MCP server or an MCP login. The worker runs only `semgrep scan`, not Semgrep's MCP part |
| `gosu`, `postgres` | 34 Go entries | As for the critical entries |

### The C++ library

The first review left open whether a program reaches the two high entries. On December 28, 2026 all 3,271 binary files of the four images were read, without running them.

**CVE-2026-95619: the faulty code is not in Debian's library.**

- The fault is a rounding step in aligned memory allocation. [Upstream](https://github.com/gcc-mirror/gcc/commit/200183d4ab5d57575f3dfebc6af3baf649910b9e) says that it "doesn't affect most modern targets because they use the posix_memalign implementation". The [source of GCC 14.2](https://github.com/gcc-mirror/gcc/blob/releases/gcc-14.2.0/libstdc%2B%2B-v3/libsupc%2B%2B/new_opa.cc) compiles the step only without that function.
- The library in all four images is the same file, SHA-256 `972bb2a1…8faf5a00`. It imports `posix_memalign` and not `aligned_alloc`, so it has the safe variant. Node.js, LLVM and libvips, the only users of aligned allocation, take it from there.

**CVE-2026-102010: no program contains the faulty code.**

- The fault is in `erase_if` of a rare heap type, `__gnu_pbds` with `binary_heap_tag`. It exists only as a [header](https://github.com/gcc-mirror/gcc/commit/29e51a820d76c766ae417fcba912714337b0eb17), so a program has it only when it was compiled in.
- No binary file has a trace of it. Node.js and Semgrep keep their symbols, which makes this strong evidence for the two programs that matter most.
- ICU, LLVM, Z3, apt and libvips have no full symbols. [Debian's source search](https://codesearch.debian.net/search?q=binary_heap_tag&literal=1) finds no use in their source packages. The same search finds the type in GCC's own tests, so it works.

**Semgrep brings its own C++ library, and it already has both fixes.** An earlier version of this draft called that open. The [next section](#libraries-inside-the-semgrep-package) has the evidence.

**Conclusion:** neither entry can be reached in this deployment. Both stay listed as accepted, because Debian still calls the package vulnerable. The five other gcc-14 entries are below high.

### Libraries inside the Semgrep package

Semgrep 1.190.0 brings 26 compiled libraries of its own. Our scanner reads the package lists of Debian, Python, npm and Go. Semgrep has no such list for these files, so **the advisory gate says nothing about them.** They were examined by hand on December 28, 2026, without installing a tool.

**Identity.** 25 files name the exact package they come from, such as `openssl 3.5.9-1.el9_9`. They were built for AlmaLinux 9, which uses the sources of Red Hat Enterprise Linux 9. The last one, `libtree-sitter`, is version 0.26.11 according to [Semgrep's source](https://github.com/semgrep/semgrep/blob/v1.190.0/libs/ocaml-tree-sitter-semgrep/core/tree-sitter-version). The [appendix](#semgreps-libraries) lists all of them. 1.190.0 is the newest Semgrep, so no update would bring newer libraries today.

**Method.** Each version was compared with the AlmaLinux advisories in OSV and with [Red Hat's list](https://security.access.redhat.com/data/oval/v2/RHEL9/), which also names flaws without a fix. Then both fixture projects were scanned with TaintTrace's own scan function in the worker image, with the worker's limits and no network. Linux logged every library function on its first call. The scans gave the usual 1 and 8 findings. An [earlier test](phase-5a-review.md#accepted-risks) had shown that Semgrep's Python part opens no network connection.

| Result | |
| --- | --- |
| Known CVEs in these versions | **125.** For 50 an update exists that Semgrep does not have yet. 75 have no fix in Red Hat's system |
| Red Hat's rating | 26 important, 50 moderate, 49 low, **none critical**. The highest score is 8.2 |
| In CISA's list of exploited flaws | None |
| Used by Semgrep's program in the scans | 6 of the 26 files, with 41 functions. It called no network function |

| Files | In the scans | Known flaws | Kind of risk |
| --- | --- | --- | --- |
| **2:** tree-sitter, PCRE2 | Called. They read the source text | None that applies. PCRE2 has the fixes for all seven flaws of 2026 | **Plausible, only with hostile source text** |
| **4:** C++ library, GMP, libev, math | Called, for memory, numbers and events | None in the called functions. The C++ version is newer than [Red Hat's fix](https://access.redhat.com/errata/RHSA-2026:98475) for both flaws above | **Confirmed not applicable** |
| **8:** OpenSSL, curl, Kerberos, zstd | Never called | Four updates with 47 CVEs are missing | **Known vulnerable, not used** |
| **12:** zlib, elfutils, name lookup and others | Never called | No missing update concerns these files | **Not used** |

Two more updates with 3 CVEs are missing for glibc. They repair text conversion and translation. Semgrep brings only the math and name lookup files of glibc, and these do not contain such functions.

**What stays unknown:**

- **A flaw that nobody has published.** This matters most for tree-sitter and for Semgrep's own program, because they read the source text. As an example, tree-sitter 0.27.0 [repaired memory errors](https://github.com/tree-sitter/tree-sitter/pull/5900) without an advisory. Those three repairs guard against wrong calls by a program, not against hostile text.
- **Semgrep's own program**, 268 MB, has no parts list either. It is built with Semgrep's copy of OCaml 5.4.0. Nine [public OCaml advisories](https://github.com/ocaml/security-advisories) cover that version, and the copy may or may not have the fixes. They concern damaged saved data, Windows commands, a monitoring feature, and unusual text patterns and files.
- The log shows what these two scans used. Another rule, option or source file can use more. As a counter-test, several attempts were made to have Semgrep call curl, and none did. That the log works is shown by the 41 functions that it did record.

**If this reading is wrong.** An attacker would first have to change the scanned source. It comes from our repository at one commit, it is mounted read-only, and the application accepts no source files. Someone who took over the scan would have the rights of the worker: read the fixtures, and use the application's database role to falsify the records of the demonstration. The worker has no administrator rights and a read-only system. It has [no way](#controls-and-their-evidence) to the internet, to Azure's internal addresses or to the machine itself.

**A free additional check exists.** The comparison takes seconds and needs no new tool. It is now part of the [recheck on the day](#recheck-on-the-day). It could also run in the Security workflow: read the package names from the image, ask OSV, and compare with a reviewed list. That changes the gate, so it needs its own approval, after 5E.

**The same limit elsewhere.** Other packages also bring compiled code that the gate does not list. `psycopg_binary`, the database driver of `api` and `worker`, has 14 libraries. Its PostgreSQL client 18.7 and OpenSSL 3.5.10 are current. Its Kerberos 1.22.2 is not, but TaintTrace [switches Kerberos and TLS off](../src/tainttrace/app/cluster.py) for its own database. `sharp` in `web` has an image library, and the website converts no images.

**Conclusion.** For one private session with our own fixtures, these libraries are **no deployment blocker**. They are a known and limited risk with its own line in [S1](#decisions-s1-to-s3). Scanning other people's code in the cloud would need a new decision.

### Two new Perl advisories

`DEBIAN-CVE-2026-147836` and `DEBIAN-CVE-2026-147837` can only make a Perl program slow. The module is absent from `api`, `worker` and `web`, and nothing starts it in `postgres`. The [exception record](phase-5d-review.md#two-perl-advisories-added-on-december-28-2026) has versions, images, fixes and tests. The first version of this draft missed them, because it looked only at the accepted entries.

**Assessment for Azure:** a low risk. It is part of S1 and needs that separate decision.

### Controls and their evidence

Even if one reading above is wrong, an attacker first needs a way in, and then a way out.

| Control | What it stops | Evidence |
| --- | --- | --- |
| One SSH rule for one address, no other way in | All attacks from the internet on the application | Azure's rules. **Not tested yet.** The runbook tests it from outside |
| Port 3000 only on `127.0.0.1`, plus Host, Origin, session and token checks | Use by others | [Compose check](../scripts/check_compose.py): "only the door publishes a port" and 16 request tests |
| Closed networks between containers, no internet | Loading further tools, sending data out | "reachable addresses" for five services, tested on Docker 28 in [CI](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52255512999) and on 29.10.2 locally |
| The guard | Azure's internal addresses and the machine's SSH port | [Tested with and without its rules](#the-guard) |
| User 10001 or 999, no capabilities, `no-new-privileges`, read-only root, limits | Higher rights, permanent changes, overload | "limits" and "user, privileges and writable folders", for every container |
| Database roles without administrator rights, password login only | A stolen application role gains little | [cluster.py](../src/tainttrace/app/cluster.py) |
| Images by digest, Python packages by hash, npm by lockfile and without install scripts | Exchanged downloads during the build | [Dockerfile](../Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile) |
| Fixtures only, no Azure identity, three hours, deletion | Value of a successful attack | The runbook |

**What remains uncertain:** "not reached" comes from reading code, configuration and binary files, and for Semgrep's libraries from two logged scans. The gate does not see compiled libraries inside packages. A build runs as root inside its container, with internet access. An unknown flaw in SSH, Docker or Linux is always possible.

### The `less` review

`DEBIAN-CVE-2026-158802` is not one of the 259. It was [reviewed as not affected](phase-5d-review.md#checkpoint-5d4b): the faulty function was added in less 669, and the image has 668, with a verified checksum. The image digest and the OSV record are unchanged, so the evidence still fits. `less` starts only when somebody opens `psql` in the container. **Its approval excludes the cloud and ends on January 11, 2027 at 00:00 UTC.**

### Software that only the machine uses

| Software | Finding |
| --- | --- |
| Docker Engine 29.10.2, containerd 2.4.3, Buildx 0.39.1, Compose 5.8.1 | No open advisory applies. OSV still names 29.10.2 for some entries under Docker's old module names. Their real fixes are in 29.8.2 or earlier |
| Ubuntu 24.04 | All available updates are installed before use |

### The guard

Running containers cannot reach Azure's metadata address `169.254.169.254` or its platform address `168.63.129.16`. Containers in a build could, and on Linux the service `door` could reach the machine's own SSH port. The first draft used firewall rules that a restart would have removed. The guard replaces them:

- **It loads before Docker, at every start.** Its rules are in a table of their own, which Docker does not touch.
- **It fails closed.** Docker needs the guard. If the rules cannot be loaded, Docker does not start, so nothing can be built or run.
- **It is checked before each build and start.** `tainttrace-guard` starts a real container and tries the forbidden addresses. It also confirms that the machine itself can reach them, so a broken test cannot look like a pass.

It was tested on December 28, 2026 in a temporary Ubuntu 24.04 system with systemd and Docker 29.10.2. Local stand-ins played the two Azure addresses.

| Test | Result |
| --- | --- |
| A normal container and a `docker build` step, with the guard | Both addresses blocked. Name lookup and the internet still work, as a build needs |
| The same check with the rules deleted | It reports every forbidden address and stops |
| Restart | The guard loads first, and everything stays blocked |
| Restart with a damaged rules file | **Docker does not start**, also not by hand |
| Complete [Compose check](../scripts/check_compose.py) with the guard | **0 problems**, 101 checks passed |
| All six running containers against the three forbidden targets | Blocked. Without the guard, `door` reached the SSH port |
| Restart while the application runs | Docker brings back **some** containers, already behind the guard. `start` completes the rest |

One detail: the guard closes the machine's ports 1 to 32767 to containers. The high ports stay open, because the Compose check opens one of them for its own test. Nothing else listens there, and [step 6](#6-start-machine) confirms it.

### Other controls

| Topic | Control |
| --- | --- |
| SSH | Key only, from one address. The machine's fingerprint is compared through Azure before the first login |
| Azure rules first | `az vm create` alone would open SSH to everyone, so the runbook makes the network rules before the machine |
| Application port | Compose publishes only `127.0.0.1:3000`. Azure's rules are the second barrier, and the runbook tests from outside |
| Way out | Open for the installation and build. Afterwards an Azure rule blocks the internet |
| Azure rights | No managed identity, so no Azure password exists on the machine |
| Passwords and token | Random, made on the machine, deleted with it. The token is never printed |
| Data | The public repository and two fixtures. **No private source and no AI model** |
| Disk | [Encrypted by Azure](https://learn.microsoft.com/en-us/azure/virtual-machines/disk-encryption-overview). Trusted Launch is on |

### Decisions S1 to S3

**These are recommendations. Nothing is accepted yet.** The maintainer decides separately, and the decisions are recorded only here. The CI policy does not change. M1, the two Perl advisories for local use and CI, is done: published in `2ae57aa`, and the hosted check passed.

| | What would be accepted | Evidence | Recommendation |
| --- | --- | --- | --- |
| **S1, part 1** | The 259 reviewed advisories, 1,176 entries, stay open in the containers of this machine | No fix for Debian 13 exists. None is known to be exploited. Every critical and high one was [traced](#severity-and-exploitation), and Azure opens no new path. The hosted check passed with exactly this list | **Accept** |
| **S1, part 2** | The gate does not see compiled libraries inside packages. In Semgrep's libraries, 125 known CVEs stay open | [Examined by hand](#libraries-inside-the-semgrep-package). The vulnerable network and compression libraries are never called, no flaw is critical or known to be exploited, and the scan reads only our fixtures | **Accept**, as its own line |
| **S2** | The not-affected review of `DEBIAN-CVE-2026-158802` also counts for this machine | The faulty function does not exist in `less` 668. The image digest and the OSV record are unchanged | **Accept** |
| **S3** | What no setting removes: an unknown flaw in SSH, Docker or the Linux kernel, and downloads with internet access during the build | **SSH:** key only, one address, and Ubuntu has a fix for every OpenSSH entry in OSV. **Docker:** no open advisory applies. **Kernel:** an attacker must first control a container, which has no rights. **Build:** images by digest, packages by checksum, Azure's internal addresses blocked | **Accept** |

**Limits of all four lines:** one machine in West US 2, one session of at most three hours, our fixtures and scripted answers only, SSH from one address, and an active guard. Nobody opens `psql` in the container. They end with the deletion of the machine, and at the latest on **January 11, 2027 at 00:00 UTC**. The dates for local use and CI stay as they are.

**They end earlier** if a new critical or high advisory appears, a fix for Debian 13 is published, an entry joins CISA's list, an image digest, the Semgrep version, the CI policy or the OSV record of `less` changes, or the recheck names a library advisory that is not in this document.

**Why accept:** no path leads from the internet to the containers, no entry is known to be exploited, and the machine holds nothing private. **If one line is refused, do not deploy.** 5E can then end with this study.

## Cost

List prices from the [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) for West US 2, read on December 28, 2026, in USD without tax. The portal showed the same machine prices. CAD uses 1.4315, the rate shown in the portal that day. **These are estimates, not a bill.**

| Part | List price, USD | Three hours, USD |
| --- | --- | --- |
| **Machine `B2als_v2` (compute)** | 0.0376 per hour | **0.113** |
| Public address | 0.005 per hour | 0.015 |
| Disk, 32 GB Standard SSD (E4) | 2.40 per month | 0.010 |
| Disk operations, about 200,000 | 0.002 per 10,000 | 0.040 |
| Data transfer, metrics, network rules, shutdown schedule | [First 100 GB out](https://azure.microsoft.com/en-us/pricing/details/bandwidth/) and basic metrics are free. No price expected for the others | 0 |
| **Total** | | **0.18, about CAD 0.26** |

| Time that the resources exist | `B2als_v2` compute only | `B2als_v2` total | `B2as_v2` total |
| --- | --- | --- | --- |
| 1 hour | USD 0.04 | USD 0.09, CAD 0.12 | USD 0.12, CAD 0.18 |
| **3 hours** | **USD 0.11** | **USD 0.18, CAD 0.26** | **USD 0.29, CAD 0.42** |
| 8 hours | USD 0.30 | USD 0.41, CAD 0.58 | USD 0.71, CAD 1.01 |
| 24 hours | USD 0.90 | USD 1.14, CAD 1.63 | USD 2.04, CAD 2.93 |

**When things go wrong:**

- A forgotten running machine would use CAD 5 of credit after about three days. The automatic shutdown stops this after three hours.
- After that shutdown, the disk and address still cost about CAD 0.28 per day until they are deleted.
- Even if Azure charged a whole month for the disk, the session would stay below CAD 4.
- **A budget alert does not stop spending**, and cost data arrives hours later. The spending limit is what protects against personal charges: with `On`, Azure [disables the services](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/spending-limit) when the credit is used up. Do not upgrade the subscription.

## Will it fit?

| | Result | Kind |
| --- | --- | --- |
| Application at its peak | 1.4 GB in 5C, 0.9 GB in the Docker 29 test | Measured |
| Website production build | 0.5 GB for the programs. It also passed with a limit of 1 GB | Measured |
| npm and pip installation, image export | Less than 2 GB | Estimate. A 2 GB swap file covers it |
| Disk | About 13 of 32 GB | Partly measured |
| Time from creation to a running application | About one hour | Estimate |

Free machines have 1 GB of memory and do not fit. The application code does not change: the tunnel ends at `127.0.0.1:3000` on both sides, so the Host and Origin checks work as they are.

## Checklist

The whole session on one page. "Line" means a line of this list, and "step" means a step of the runbook. The maintainer does every step, and the commands are in the [runbook](#runbook). **Approval** stops the work until the maintainer decides. **Check** means comparing a result by eye. **A failed check before line 7 means stop. From line 7 on it means: go straight to line 13 and delete everything.** Only a typing mistake may be corrected and checked once more.

| | Time | Step | Go on only if |
| --- | --- | --- | --- |
| 1 | Any day before | **Approval:** decide [S1, S2 and S3](#decisions-s1-to-s3) in writing | All lines are accepted |
| 2 | Same day, at most 4 hours before | **Check:** the [recheck](#recheck-on-the-day) | All four results are as expected |
| 3 | | Plan four hours at the computer. Stop the local application. Keep a VPN as it is, on or off | Nobody has to leave during lines 7 to 14 |
| 4 | | **Approval A:** sign in and run [step 1](#1-read-only-checks-cloud-shell). It only reads | The spending limit is `On`, the size is free, the group does not exist |
| 5 | | Make the SSH key, [step 2](#2-ssh-key-pc) | The key and your address are noted |
| 6 | | **Approval B:** allow the creation in writing, with date, end time and CAD 5 at most | Lines 1 to 5 are done |
| 7 | 0:00 | Create the rules and then the machine, [step 3](#3-create-the-machine-cloud-shell). Billing starts | **Check:** the shutdown is `Enabled` at the right time, one rule allows one address, no identity |
| 8 | 0:10 | Log in, install the guard and then Docker, [step 4](#4-guard-and-docker-pc-then-machine) | **Check:** the fingerprint is the same, and Docker's key test prints `1` |
| 9 | 0:25 | Build and test, then close the way out, [step 5](#5-build-and-check-machine) | **Check:** `containers are blocked`, and `0 problems` |
| 10 | 1:00 | **Approval C:** start the application, [step 6](#6-start-machine) | **Check:** `internet closed`, all services healthy, only port 22 open to all, `finished, 6 containers` and no `PROBLEM` |
| 11 | 1:10 | Open the tunnel, [step 7](#7-use-it-pc) | **Check:** port 3000 is `False` from outside, and the page says "Scripted demonstration" |
| 12 | Until 2:30 | Demonstrate and write down the results | |
| 13 | **2:30** | **Approval D:** read the list, then delete everything, [step 8](#8-delete-everything-cloud-shell) | The list has only the [planned resources](#resources) |
| 14 | 2:45 | **Check:** nothing is left | `false`, and at most `NetworkWatcherRG` remains |
| 15 | Next day and a week later | **Check:** the final cost. Delete the two key files | Below CAD 1 is expected |

**If the application does not run at 1:45, delete everything** and look for the reason without a running bill. The automatic shutdown at 3:00 is only a safety net.

**Words for the approvals:**

- For line 1: "I accept S1, S2 and S3 as written, for one session."
- For line 6: "I approve creating the listed resources on (date), from (time) until (time) at the latest, for at most CAD 5 of student credit."

## Runbook

Three places are used. **Cloud Shell** means Bash at [shell.azure.com](https://shell.azure.com) with "No storage account required". It forgets its variables when a session ends. **PC** means PowerShell on Windows. **Machine** means the SSH session. Paste one block at a time, and stop at the first error.

### Resources

| Resource in the group `tainttrace-demo` | Name |
| --- | --- |
| Machine, disk, network card | `tainttrace-vm`, `tainttrace-disk`, `tainttrace-vmVMNic` |
| Network, rules, public address | `tainttrace-vnet`, `tainttrace-nsg`, `tainttrace-ip` |
| Shutdown schedule | `shutdown-computevm-tainttrace-vm` |

Azure may also create the group `NetworkWatcherRG` by itself. [It has no charge](https://learn.microsoft.com/en-us/azure/network-watcher/network-watcher-create) and may stay.

### Recheck on the day

A green workflow finds new advisories, but it does not report that a **fix** exists, because our images are pinned. So both need a look, a few hours before the session at most.

1. **New advisories:** on GitHub, open **Actions**, **Security**, **Run workflow** on `main`. It must pass. It also checks the `less` record and its end date.
2. **Fixes:** with Docker Desktop running, enter this on the PC. It asks Debian for updates of the packages in each image, and changes nothing. It must print `0` four times, as on December 28, 2026.

```powershell
foreach ($i in "tainttrace-api:local", "tainttrace-worker:local", "tainttrace-web:local", "postgres:17.12-trixie") {
  docker run --rm --pull never --user 0 --entrypoint sh $i -c 'apt-get update -qq; apt list --upgradable 2>/dev/null | grep -vc ^Listing'
}
```

3. **Known attacks:** this compares every CVE named here and in the policy with CISA's list. Nothing may follow `in both:`.

```powershell
$cisa = (Invoke-RestMethod https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json).vulnerabilities.cveID
$ours = Get-Content docs\phase-5e1-readiness.md, .github\advisory-exceptions.json | Select-String 'CVE-\d{4}-\d+' -AllMatches | ForEach-Object { $_.Matches.Value } | Sort-Object -Unique
"CISA: $($cisa.Count), ours: $($ours.Count), in both: $(@($ours | Where-Object { $_ -in $cisa }) -join ', ')"
```

4. **Semgrep's libraries:** this asks OSV about the packages that AlmaLinux covers. It must print `known: 6 of 6, new:` with nothing after it.

```powershell
$libs = "openssl-libs 1:3.5.9-1.el9_9", "libcurl-minimal 7.76.1-43.el9", "krb5-libs 1.21.1-10.el9_8.1", "glibc 2.34-290.el9_9",
  "libzstd 1.5.5-1.el9", "libstdc++ 11.5.0-17.el9_9.alma.1", "pcre2 10.40-7.el9_8", "gmp 1:6.2.0-13.el9", "libev 4.33-6.el9",
  "zlib 1.2.11-40.el9", "xz-libs 5.2.5-8.el9_9.1", "bzip2-libs 1.0.8-11.el9", "libnghttp2 1.43.0-8.el9", "elfutils-libs 0.195-1.el9.alma.1",
  "libselinux 3.6-4.el9", "libcom_err 1.46.5-8.el9", "keyutils-libs 1.6.3-1.el9"
$known = "ALSA-2026:99715", "ALSA-2026:100686", "ALSA-2026:109348", "ALSA-2026:110819", "ALSA-2026:111466", "ALSA-2026:115930"
$ask = @{ queries = @($libs | ForEach-Object { $name, $version = -split $_; @{ version = $version; package = @{ name = $name; ecosystem = "AlmaLinux:9" } } }) }
$found = (Invoke-RestMethod https://api.osv.dev/v1/querybatch -Method Post -ContentType application/json -Body ($ask | ConvertTo-Json -Depth 5)).results.vulns.id | Sort-Object -Unique
"known: $(@($found | Where-Object { $_ -in $known }).Count) of 6, new: $(@($found | Where-Object { $_ -and $_ -notin $known }) -join ', ')"
```

Enter the commands of 2 to 4 in the project folder. **If one of the four finds something, do not deploy.** An update or a new advisory needs a new review first.

### 1. Read-only checks (Cloud Shell)

**Approval A.** The first command shows the spending limit and prints no subscription ID. It returned `On` on December 28, 2026. Run it again on the day of the session.

```bash
az rest --method get \
  --url "https://management.azure.com/subscriptions/{subscriptionId}?api-version=2022-12-01" \
  --query "{spendingLimit:subscriptionPolicies.spendingLimit, offer:subscriptionPolicies.quotaId}" --output table
```

Type `{subscriptionId}` exactly as it is. Azure CLI [fills it in](https://learn.microsoft.com/en-us/cli/azure/reference-index?view=azure-cli-latest#az-rest). **Continue only if `spendingLimit` is `On`** and the offer starts with `AzureForStudents`. The [other values](https://learn.microsoft.com/en-us/rest/api/resources/subscriptions/get?view=rest-resources-2022-12-01) are `Off` and `CurrentPeriodOff`, and both mean stop.

```bash
LOC=westus2
SIZE=Standard_B2als_v2
az vm list-skus --location "$LOC" --size "$SIZE" --all --query "[].{size:name, blocked:restrictions[].reasonCode}" --output json
az vm list-usage --location "$LOC" --query "[?contains(localName, 'Basv2') || contains(localName, 'Total Regional vCPUs')].{name:localName, used:currentValue, limit:limit}" --output table
az vm image show --location "$LOC" --urn Canonical:ubuntu-24_04-lts:server:latest --query "{version:name, cpu:architecture, generation:hyperVGeneration}" --output table
for p in Compute Network DevTestLab; do az provider show --namespace "Microsoft.$p" --query "[namespace, registrationState]" --output tsv; done
az group exists --name tainttrace-demo
```

Expected: `blocked` is empty, two processors are free in both lines, the image is x64 and V2, and the group does not exist (`false`).

### 2. SSH key (PC)

```powershell
ssh-keygen -t ed25519 -f "$HOME\.ssh\tainttrace-demo" -C tainttrace-demo   # choose a passphrase
Get-Content "$HOME\.ssh\tainttrace-demo.pub"                                # the public half, for step 3
curl.exe -4 https://api.ipify.org                                           # your internet address, for step 3
```

A VPN must stay in the same state, on or off, for the whole session. Otherwise the address changes.

### 3. Create the machine (Cloud Shell)

**Approval B.** Registering the two services costs nothing, but it can take some minutes. Do it first.

```bash
az provider register --namespace Microsoft.Network --wait
az provider register --namespace Microsoft.DevTestLab --wait
```

Fill in the first two lines.

```bash
MY_IP=""       # from step 2
PUBLIC_KEY=""  # from step 2, the whole line
RG=tainttrace-demo
LOC=westus2
VM=tainttrace-vm
SIZE=Standard_B2als_v2
OFF=$(date -u -d '+3 hours' +%H%M)
TAGS="project=tainttrace owner-role=maintainer delete-after=$(date -u -d '+3 hours' +%Y-%m-%dT%H:%MZ)"
[[ "$MY_IP" =~ ^[0-9]+(\.[0-9]+){3}$ && "$PUBLIC_KEY" == ssh-ed25519* ]] && echo "values are set, off at $OFF UTC" || echo "STOP: fill in the values"
```

```bash
az group create --name "$RG" --location "$LOC" --tags $TAGS --output none
az network nsg create --resource-group "$RG" --name tainttrace-nsg --tags $TAGS --output none
az network nsg rule create --resource-group "$RG" --nsg-name tainttrace-nsg --name ssh-from-maintainer \
  --priority 1000 --direction Inbound --access Allow --protocol Tcp \
  --source-address-prefixes "$MY_IP/32" --destination-port-ranges 22 --output table
```

**Billing starts with the next block.** It also sets the automatic shutdown, three hours from now.

```bash
az vm create --resource-group "$RG" --name "$VM" --size "$SIZE" \
  --image Canonical:ubuntu-24_04-lts:server:latest \
  --security-type TrustedLaunch --enable-secure-boot true --enable-vtpm true \
  --admin-username tainttrace --authentication-type ssh --ssh-key-values "$PUBLIC_KEY" \
  --vnet-name tainttrace-vnet --subnet default --nsg tainttrace-nsg \
  --public-ip-address tainttrace-ip --public-ip-sku Standard \
  --os-disk-name tainttrace-disk --os-disk-size-gb 32 --storage-sku StandardSSD_LRS \
  --os-disk-delete-option Delete --nic-delete-option Delete --tags $TAGS --output table
az vm auto-shutdown --resource-group "$RG" --name "$VM" --time "$OFF" --output none
```

```bash
az resource show --resource-group "$RG" --name "shutdown-computevm-$VM" --resource-type Microsoft.DevTestLab/schedules \
  --query "{status:properties.status, time:properties.dailyRecurrence.time, zone:properties.timeZoneId}" --output table
az resource list --resource-group "$RG" --query "[].{name:name, type:type}" --output table
az network nsg rule list --resource-group "$RG" --nsg-name tainttrace-nsg --output table
az vm show --resource-group "$RG" --name "$VM" --query identity
az vm run-command invoke --resource-group "$RG" --name "$VM" --command-id RunShellScript \
  --scripts "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub" --query "value[0].message" --output tsv
```

Expected: the schedule is `Enabled` at the right UTC time, only the listed resources exist, one rule allows SSH from your address, and no identity is shown. **Without a shutdown schedule, delete everything.** Keep the fingerprint for step 4.

If Azure has no `B2als_v2` free, set `SIZE=Standard_B2as_v2` and repeat the block that creates the machine.

### 4. Guard and Docker (PC, then machine)

```powershell
$ip = ""   # the public address from step 3
ssh -i "$HOME\.ssh\tainttrace-demo" "tainttrace@$ip"
```

Answer `yes` only if the fingerprint is the one from step 3. Then on the machine:

```bash
sudo apt-get update && sudo DEBIAN_FRONTEND=noninteractive apt-get -y upgrade && sudo reboot
```

Connect again after a minute. **The guard comes before Docker**, so Docker never runs without it.

```bash
sudo apt-get install -y nftables
sudo tee /etc/tainttrace-guard.nft >/dev/null <<'EOF'
table inet tainttrace_guard
delete table inet tainttrace_guard
table inet tainttrace_guard {
  chain forward {
    type filter hook forward priority -10; policy accept;
    ip daddr 169.254.0.0/16 drop
    ip daddr 168.63.129.16 meta l4proto { tcp, udp } th dport 53 accept
    ip daddr 168.63.129.16 drop
  }
  chain input {
    type filter hook input priority -10; policy accept;
    iifname "docker0" jump containers
    iifname "br-*" jump containers
  }
  chain containers {
    ct state established,related accept
    tcp dport 1-32767 drop
    meta l4proto udp drop
  }
}
EOF
sudo tee /etc/systemd/system/tainttrace-guard.service >/dev/null <<'EOF'
[Unit]
Description=Block containers from Azure's internal addresses and from this machine
Before=docker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f /etc/tainttrace-guard.nft
[Install]
WantedBy=multi-user.target
EOF
sudo mkdir -p /etc/systemd/system/docker.service.d
sudo tee /etc/systemd/system/docker.service.d/guard.conf >/dev/null <<'EOF'
[Unit]
Requires=tainttrace-guard.service
After=tainttrace-guard.service
EOF
sudo systemctl daemon-reload && sudo systemctl enable --now tainttrace-guard.service
```

```bash
sudo tee /usr/local/bin/tainttrace-guard >/dev/null <<'EOF'
#!/bin/bash
# Fails unless a real container is blocked, and unless the test itself can tell the difference.
IMAGE=python@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
stop() { echo "STOP: $1. Do not build or start anything."; exit 1; }
systemctl is-active --quiet tainttrace-guard.service || stop "the guard is not active"
HOST=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}') || stop "Docker does not answer"
BLOCKED="169.254.169.254:80 168.63.129.16:80 168.63.129.16:32526 $HOST:22"
for a in $BLOCKED; do
  timeout 5 bash -c "</dev/tcp/${a%:*}/${a#*:}" 2>/dev/null || stop "the control failed, this machine cannot reach $a"
done
FOUND=$(docker run --rm "$IMAGE" python -I -c '
import socket, sys
for a in sys.argv[1:]:
    host, port = a.split(":")
    try: socket.create_connection((host, int(port)), 3).close(); print("reached", a)
    except OSError: print("blocked")
' $BLOCKED) || stop "the test container did not run"
[ "$(sort -u <<<"$FOUND")" = blocked ] || stop "a container is not blocked: $FOUND"
echo "guard: containers are blocked from both Azure addresses and from this machine"
EOF
sudo chmod 755 /usr/local/bin/tainttrace-guard
```

Now Docker. The third line must print `1`, which confirms Docker's signing key.

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
gpg --show-keys --with-colons /etc/apt/keyrings/docker.asc | grep -c 9DC858229FC7DD38854AE2D88D81803C0EBFCD88
```

```bash
echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu noble stable" | sudo tee /etc/apt/sources.list.d/docker.list
S=ubuntu.24.04~noble
sudo apt-get update && sudo apt-get install -y git "docker-ce=5:29.10.2-1~$S" "docker-ce-cli=5:29.10.2-1~$S" \
  "containerd.io=2.4.3-1~$S" "docker-buildx-plugin=0.39.1-1~$S" "docker-compose-plugin=5.8.1-1~$S"
sudo usermod -aG docker "$USER"
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && echo "/swapfile none swap sw 0 0" | sudo tee -a /etc/fstab && sudo swapon -a
exit
```

### 5. Build and check (machine)

Connect again, so that the Docker group applies. The `&&` signs matter: without a working guard, nothing is built.

```bash
git clone https://github.com/Aayush-Karthikeyan/tainttrace.git && cd tainttrace
git checkout --detach 6e363352739d13ca17056e3a0cfc03996653de40 && git rev-parse HEAD
tainttrace-guard && python3 -B scripts/compose.py build && python3 -B scripts/check_compose.py
```

All four hosted workflows passed on this commit. Its application code is the same as in the accepted 5D commit and in `3a4cee3`.

If the control reports that this machine cannot reach an address, do not change the script. Stop and delete everything.

The Compose check uses a separate test project. It tests isolation, a scripted investigation, recovery and a restart, and then deletes that project. It must end with **`0 problems`**.

Then close the way out (Cloud Shell; in a new session, enter `RG=tainttrace-demo` first):

```bash
az network nsg rule create --resource-group "$RG" --nsg-name tainttrace-nsg --name no-internet \
  --priority 1000 --direction Outbound --access Deny --protocol '*' \
  --destination-address-prefixes Internet --destination-port-ranges '*' --output table
```

### 6. Start (machine)

**Approval C.** Start only after `0 problems` in step 5.

```bash
cd ~/tainttrace
timeout 5 bash -c '</dev/tcp/1.1.1.1/443' 2>/dev/null && echo "PROBLEM: the internet is still open" || echo "internet closed"
tainttrace-guard && python3 -B scripts/compose.py start && python3 -B scripts/compose.py status
sudo ss -ltnp
```

Every service must be `healthy`, and `migrate` must be `finished`. Only port 22 may listen on all addresses. Port 3000 must be on `127.0.0.1`. Then try the forbidden addresses from the network of every container:

```bash
for c in $(docker ps --format '{{.Names}}'); do
  pid=$(docker inspect --format '{{.State.Pid}}' "$c")
  for target in 169.254.169.254/80 168.63.129.16/80 172.31.253.1/22; do
    sudo nsenter --target "$pid" --net timeout 3 bash -c "</dev/tcp/$target" 2>/dev/null && echo "PROBLEM: $c reached $target"
  done
done; echo "finished, $(docker ps -q | wc -l) containers"
```

Expected: `finished, 6 containers`, and no `PROBLEM`.

**After a restart** of the machine, some containers come back alone, already behind the guard. Run the first block of this step again. If Docker does not start, the guard did its work: `systemctl status tainttrace-guard` names the reason. After a repair, `sudo systemctl reset-failed && sudo systemctl start docker` tries again.

### 7. Use it (PC)

Stop the native application and the local containers first, because the tunnel needs port 3000.

```powershell
Test-NetConnection $ip -Port 3000 -InformationLevel Quiet     # must be False
ssh -i "$HOME\.ssh\tainttrace-demo" "tainttrace@$ip" cat tainttrace/.local/compose/startup-token.txt | Set-Clipboard
ssh -i "$HOME\.ssh\tainttrace-demo" -N -o ExitOnForwardFailure=yes -L 127.0.0.1:3000:127.0.0.1:3000 "tainttrace@$ip"
```

1. Open `http://127.0.0.1:3000`. The page must say "Scripted demonstration".
2. Paste the token. Then clear the clipboard in another window with `Set-Clipboard " "`.
3. Choose "Cross-file Java fixtures" and scan. In 5C this found eight alerts.
4. Start an investigation, look at the evidence and record a decision.
5. Write down the build time, the results of steps 5 and 6, and the start and end time. **No addresses, IDs or tokens in screenshots.**
6. Press Ctrl+C in the tunnel window.

### 8. Delete everything (Cloud Shell)

**Approval D.** Read the list before you answer `y`.

```bash
RG=tainttrace-demo
az resource list --resource-group "$RG" --query "[].{name:name, type:type}" --output table
az group delete --name "$RG"
```

The deletion takes some minutes. Then check:

```bash
az group exists --name tainttrace-demo   # must print false
az resource list --query "[].{name:name, group:resourceGroup, type:type}" --output table
az vm list --output table; az disk list --output table; az snapshot list --output table; az network public-ip list --output table
```

Only `NetworkWatcherRG` may remain. Look at **Cost analysis** the next day and a week later, and write down the final cost. On the PC, delete the two `tainttrace-demo` key files.

**If something goes wrong, go straight to step 8.** If deletion fails, `az vm deallocate --resource-group tainttrace-demo --name tainttrace-vm` stops the cost of the machine, but not of the disk and address. Shutting down inside Ubuntu [does not even do that](https://learn.microsoft.com/en-us/azure/virtual-machines/states-billing). The automatic shutdown should show "Stopped (deallocated)" in the portal. Even then, delete the group.

## Shortest way to finish 5E

1. The maintainer decides S1 to S3. The decisions are written into this document and committed.
2. **5E.2:** one session of three hours with the [checklist](#checklist), before January 11, 2027.
3. **5E.3:** a short result with the times, checks, deletion and final cost. Look at the cost the next day and a week later. Then update the roadmap and the Phase 5 plan, and close 5E.

**Not needed for 5E:** automatic deployment, Terraform, a public website, a managed database, smaller base images or a second session. The recorded public demonstration belongs to the release work. The cloud part of 5E is optional in the [plan](phase-5-plan.md), so closing it with this study and no machine is also a valid end.

## What was checked, and what was not

| Checked on December 28, 2026 | Result |
| --- | --- |
| Guard, restart, fail-closed start and the complete Compose check on Docker 29.10.2 | Passed, see [the guard](#the-guard) |
| Installation blocks for the guard and Docker, on Ubuntu 24.04 | Worked. The swap file line was not part of the test |
| All 257 accepted advisories and the `less` record | Read again. No Debian 13 fix |
| All Debian packages of the four images, and all Python and npm pins | Two new Perl advisories, nothing else outside the accepted list |
| All 3,271 binary files, for the two high C++ entries | Not reachable, see [the C++ library](#the-c-library) |
| Updates that Debian offers for the four images, and newer base images | None |
| Severity in OSV and in the CVE records, and CISA's list of exploited vulnerabilities | 9 critical, 85 high, none in the list |
| Semgrep's 26 libraries: versions, advisories, and two scans with a log of every called function | 125 known CVEs, none critical. No missing update concerns a function that was called |
| Spending limit, by the maintainer | `On` |
| Prices for West US 2 | Read from the public price list |
| Syntax of the Bash blocks, and the PowerShell blocks 3 and 4 of the recheck | Correct, and the two rechecks work |
| Hosted workflows on `6e36335` | All passed: [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52388071162) with 824 passed, 2 skipped on Windows and 822 passed, 5 skipped on Ubuntu, [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52388071196), [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52388071172) and [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52388071222) |

**Not checked:** every Azure command, the guard against Azure's real addresses, Azure's own Linux kernel and the build time on this machine. The test system used the kernel of Docker Desktop. The full test suites were not repeated on the development computer, because no code changed.

## Appendix: critical and high findings

Read on December 28, 2026. This is every one of the 9 critical and 85 high advisories, and the two new ones without a score. The reasons are in the tables of [severity and exploitation](#severity-and-exploitation), by package. "Entries" counts packages and images. * means that CISA notes a public proof of concept. The remaining 163 advisories are lower or have no score, and the [policy](../.github/advisory-exceptions.json) lists them.

### Debian and Python packages

The score is from OSV.

| Advisory | Score | Package | Images | Entries |
| --- | --- | --- | --- | --- |
| DEBIAN-CVE-2019-1010022 | 9.8 | glibc | all | 10 |
| DEBIAN-CVE-2026-6653 | 9.8 | libxml2 | postgres | 1 |
| DEBIAN-CVE-2026-151128 | 9.8 | perl | all | 7 |
| DEBIAN-CVE-2026-129483* | 9.3 | cyrus-sasl2 | postgres | 2 |
| DEBIAN-CVE-2026-151129 | 9.1 | perl | all | 7 |
| DEBIAN-CVE-2019-1010023* | 8.8 | glibc | all | 10 |
| DEBIAN-CVE-2026-137717 | 8.6 | krb5 | postgres | 4 |
| DEBIAN-CVE-2026-144714 | 8.6 | krb5 | postgres | 4 |
| DEBIAN-CVE-2026-74860 | 8.5 | libxml2 | postgres | 1 |
| DEBIAN-CVE-2026-119373* | 8.5 | sqlite3 | all | 4 |
| DEBIAN-CVE-2026-119374 | 8.5 | sqlite3 | all | 4 |
| DEBIAN-CVE-2026-119379 | 8.5 | sqlite3 | all | 4 |
| DEBIAN-CVE-2026-119586 | 8.5 | sqlite3 | all | 4 |
| DEBIAN-CVE-2026-154739 | 8.5 | sqlite3 | all | 4 |
| DEBIAN-CVE-2026-154740 | 8.5 | sqlite3 | all | 4 |
| DEBIAN-CVE-2026-159452 | 8.5 | sqlite3 | all | 4 |
| DEBIAN-CVE-2026-76642* | 8.5 | util-linux | all | 36 |
| DEBIAN-CVE-2026-54369 | 8.4 | acl | all | 4 |
| DEBIAN-CVE-2026-54371 | 8.4 | attr | all | 4 |
| DEBIAN-CVE-2026-144713 | 8.2 | krb5 | postgres | 4 |
| DEBIAN-CVE-2026-144715 | 8.0 | krb5 | postgres | 4 |
| DEBIAN-CVE-2026-78408* | 7.9 | util-linux | all | 36 |
| DEBIAN-CVE-2026-24882 | 7.8 | gnupg2 | postgres | 7 |
| DEBIAN-CVE-2026-11979 | 7.8 | libxml2 | postgres | 1 |
| DEBIAN-CVE-2026-86138 | 7.8 | libxml2 | postgres | 1 |
| DEBIAN-CVE-2026-86140 | 7.8 | libxml2 | postgres | 1 |
| DEBIAN-CVE-2026-86142 | 7.8 | libxml2 | postgres | 1 |
| DEBIAN-CVE-2026-86144 | 7.8 | libxml2 | postgres | 1 |
| DEBIAN-CVE-2025-69720* | 7.8 | ncurses | all | 15 |
| DEBIAN-CVE-2025-8941 | 7.8 | pam | all | 16 |
| DEBIAN-CVE-2026-78410* | 7.8 | util-linux | all | 36 |
| DEBIAN-CVE-2026-95619 | 7.7 | gcc-14 | all | 12 |
| DEBIAN-CVE-2026-107161 | 7.5 | cyrus-sasl2 | postgres | 2 |
| DEBIAN-CVE-2018-20796 | 7.5 | glibc | all | 10 |
| DEBIAN-CVE-2019-9192 | 7.5 | glibc | all | 10 |
| DEBIAN-CVE-2018-5709 | 7.5 | krb5 | postgres | 4 |
| DEBIAN-CVE-2024-26461* | 7.5 | krb5 | postgres | 4 |
| DEBIAN-CVE-2018-6829 | 7.5 | libgcrypt20 | postgres | 1 |
| GHSA-84m7-p3x7-pcfv | 7.5 | mcp | worker | 1 |
| GHSA-qx49-fqc8-xw99 | 7.5 | mcp | worker | 1 |
| DEBIAN-CVE-2015-3276 | 7.5 | openldap | postgres | 1 |
| DEBIAN-CVE-2017-17740 | 7.5 | openldap | postgres | 1 |
| DEBIAN-CVE-2026-120664 | 7.5 | openssl | all | 11 |
| DEBIAN-CVE-2026-148636 | 7.5 | perl | all | 7 |
| DEBIAN-CVE-2026-82560 | 7.5 | perl | all | 7 |
| DEBIAN-CVE-2026-9538 | 7.5 | perl | all | 7 |
| DEBIAN-CVE-2025-70873* | 7.5 | sqlite3 | all | 4 |
| DEBIAN-CVE-2026-146838 | 7.4 | glibc | all | 10 |
| DEBIAN-CVE-2026-137326 | 7.3 | icu | postgres | 1 |
| DEBIAN-CVE-2026-86143 | 7.3 | libxml2 | postgres | 1 |
| DEBIAN-CVE-2026-137898 | 7.3 | pam | all | 16 |
| DEBIAN-CVE-2026-54370 | 7.2 | acl | all | 4 |
| DEBIAN-CVE-2026-107778 | 7.1 | krb5 | postgres | 4 |
| DEBIAN-CVE-2026-102010 | 7.0 | gcc-14 | all | 12 |
| DEBIAN-CVE-2026-146837 | 7.0 | glibc | all | 10 |
| DEBIAN-CVE-2026-78409* | 7.0 | util-linux | all | 36 |
| DEBIAN-CVE-2026-147836 | None yet | perl | all | 7 |
| DEBIAN-CVE-2026-147837 | None yet | perl | all | 7 |

### Go code in `gosu`

Only in `postgres`, one entry each. OSV has no score, so this is the highest one in the CVE record, mostly from CISA. The program only changes the user and never starts here.

| Advisory | CVE | Score | Fault |
| --- | --- | --- | --- |
| GO-2026-6604 | CVE-2026-56857 | 9.8 | Root.Mkdir(All) can follow junctions out of the root on Windows in os |
| GO-2026-5026 | CVE-2026-39821 | 9.6 | Invoking failure to reject ASCII-only Punycode-encoded labels in golang.org/x/net/idna |
| GO-2026-4337 | CVE-2025-68121 | 9.1 | Unexpected session resumption in crypto/tls |
| GO-2026-6612 | CVE-2026-78663 | 9.1 | Double flow control refund on HTTP/2 server streams in net/http |
| GO-2026-4970 | CVE-2026-39822 | 7.8 | Root escape via symlink plus trailing slash in os |
| GO-2025-4006 | CVE-2025-61725 | 7.5 | Excessive CPU consumption in ParseAddress in net/mail |
| GO-2025-4007 | CVE-2025-58187 | 7.5 | Quadratic complexity when checking name constraints in crypto/x509 |
| GO-2025-4009 | CVE-2025-61723 | 7.5 | Quadratic complexity when parsing some invalid inputs in encoding/pem |
| GO-2025-4013 | CVE-2025-58188 | 7.5 | Panic when validating certificates with DSA public keys in crypto/x509 |
| GO-2025-4155 | CVE-2025-61729 | 7.5 | Excessive resource consumption when printing error string for host certificate validation… |
| GO-2026-4341 | CVE-2025-61726 | 7.5 | Memory exhaustion in query parameter parsing in net/url |
| GO-2026-4601 | CVE-2026-25679 | 7.5 | Incorrect parsing of IPv6 host literals in net/url |
| GO-2026-4870 | CVE-2026-32283 | 7.5 | Unauthenticated TLS 1.3 KeyUpdate record can cause persistent connection retention and DoS… |
| GO-2026-4918 | CVE-2026-33814 | 7.5 | Infinite loop in HTTP/2 transport when given bad SETTINGS_MAX_FRAME_SIZE in net/http/inter… |
| GO-2026-4946 | CVE-2026-32281 | 7.5 | Inefficient policy validation in crypto/x509 |
| GO-2026-4947 | CVE-2026-32280 | 7.5 | Unexpected work during chain building in crypto/x509 |
| GO-2026-4971 | CVE-2026-39836 | 7.5 | Panic in Dial and LookupPort when handling NUL byte on Windows in net |
| GO-2026-4977 | CVE-2026-42499 | 7.5 | Quadratic string concatenation in consumePhrase in net/mail |
| GO-2026-4981 | CVE-2026-33811 | 7.5 | Crash when handling long CNAME response in net |
| GO-2026-4986 | CVE-2026-39820 | 7.5 | Quadratic string concatentation in consumeComment in net/mail |
| GO-2026-5037 | CVE-2026-27145 | 7.5 | Inefficient candidate hostname parsing in crypto/x509 |
| GO-2026-5038 | CVE-2026-42504 | 7.5 | Quadratic complexity in WordDecoder.DecodeHeader in mime |
| GO-2026-5972 | CVE-2026-33818 | 7.5 | Enforce maximum recursion depth in encoding/asn1 |
| GO-2026-6088 | CVE-2026-56859 | 7.5 | Add recursion depth guard during decode in encoding/xml |
| GO-2026-6089 | CVE-2026-56853 | 7.5 | Apply ReadHeaderTimeout when doing unencrypted HTTP/2 check in net/http |
| GO-2026-6090 | CVE-2026-56862 | 7.5 | Limit handshake messages we are willing to accept post-handshake in crypto/tls |
| GO-2026-6603 | CVE-2026-78659 | 7.5 | HTTP/2 server memory exhaustion due to Trailer headers in net/http |
| GO-2026-6605 | CVE-2026-56866 | 7.5 | HTTP/1 client connection desynchronization after CONNECT rejection in net/http |
| GO-2026-6607 | CVE-2026-97031 | 7.5 | Reject malformed ECH outer extension references in crypto/tls |
| GO-2026-6608 | CVE-2026-94440 | 7.5 | Memory limit bypass when parsing MIME headers in net/textproto, mime/multipart |
| GO-2026-6609 | CVE-2026-78667 | 7.5 | Lack of limit on size of parsed Range headers in net/http |
| GO-2026-6610 | CVE-2026-78660 | 7.5 | HTTP/2 transport accepts malformed framing-related headers in net/http |
| GO-2026-6611 | CVE-2026-78669 | 7.5 | Excessive CPU consumption from repeated initial window changes in net/http |
| GO-2026-6613 | CVE-2026-94439 | 7.5 | HTTP/1 server connection desynchronization after 2xx CONNECT response in net/http |
| GO-2026-6617 | CVE-2026-97032 | 7.5 | HTTP/2 server crash due to HPACK encoder race in net/http |
| GO-2026-7037 | CVE-2026-97048 | 7.5 | Excessive allocations in media type parsing in net/http, net/http/httputil, and mime/multi… |
| GO-2026-7051 | CVE-2026-97044 | 7.5 | Excessive CPU consumption in IDNA processing in net/http |
| GO-2026-7052 | CVE-2026-97047 | 7.5 | Excessive CPU usage in ReverseProxy when forwarding many trailers in net/http/httputil |

### Semgrep's libraries

These are the 26 files in the folder `semgrep/bin/libs` of the worker image. "Update" names the AlmaLinux advisories that Semgrep does not have yet, with the number of CVEs. "No fix" counts the CVEs that Red Hat lists as open for the package. "Called" comes from the two logged scans. The lists of AlmaLinux and Red Hat say nothing about two packages: Semgrep built `tree-sitter` itself, and `libunwind` comes from the extra package source EPEL. No public entry for tree-sitter was found in OSV and NVD. The only one for `libunwind` is from 2015 and concerns version 1.1.

| Package and version | Files | Called | Update missing | No fix |
| --- | --- | --- | --- | --- |
| tree-sitter 0.26.11 | `libtree-sitter` | 13 functions | None | None |
| pcre2 10.40-7.el9_8 | `libpcre2-8` | 15 functions | None | 1 |
| gmp 6.2.0-13.el9 | `libgmp` | 4 functions | None | None |
| libev 4.33-6.el9 | `libev` | 3 functions | None | None |
| gcc 11.5.0-17.el9_9.alma.1 | `libstdc++`, `libgcc_s` | 2 functions, none | None | 3 |
| glibc 2.34-290.el9_9 | `libm`, `libresolv` | 4 functions, none | ALSA-2026:110819, ALSA-2026:115930 (3) | 8 |
| openssl 3.5.9-1.el9_9 | `libssl`, `libcrypto` | No | ALSA-2026:111466 (13) | 8 |
| curl 7.76.1-43.el9 | `libcurl` | No | ALSA-2026:100686 (14) | 40 |
| krb5 1.21.1-10.el9_8.1 | `libkrb5`, `libgssapi_krb5`, `libk5crypto`, `libkrb5support` | No | ALSA-2026:99715 (19) | 9 |
| zstd 1.5.5-1.el9 | `libzstd` | No | ALSA-2026:109348 (1) | None |
| elfutils 0.195-1.el9.alma.1 | `libdw`, `libelf` | No | None | 4 |
| zlib 1.2.11-40.el9 | `libz` | No | None | 1 |
| bzip2 1.0.8-11.el9 | `libbz2` | No | None | 1 |
| xz 5.2.5-8.el9_9.1 | `liblzma` | No | None | None |
| nghttp2 1.43.0-8.el9 | `libnghttp2` | No | None | None |
| libselinux 3.6-4.el9 | `libselinux` | No | None | None |
| keyutils 1.6.3-1.el9 | `libkeyutils` | No | None | None |
| e2fsprogs 1.46.5-8.el9 | `libcom_err` | No | None | None |
| libunwind 1.8.0-4.el9 | `libunwind` | No | None | None |

The flaws without a fix in `pcre2` and `bzip2` are in a test program and a repair program that Semgrep does not bring.

| Package | An update exists | No fix in Red Hat's system |
| --- | --- | --- |
| pcre2 | None | CVE-2022-41409 |
| gcc | None | CVE-2021-46195, CVE-2022-27943, CVE-2026-125709 |
| glibc | CVE-2026-84243, CVE-2026-136270, CVE-2026-146838 | CVE-2026-97399, CVE-2026-100290, CVE-2026-115819, CVE-2026-121757, CVE-2026-121758, CVE-2026-124024, CVE-2026-126765, CVE-2026-148716 |
| openssl | CVE-2026-35190, CVE-2026-84785, CVE-2026-84786, CVE-2026-88822, CVE-2026-88823, CVE-2026-95690, CVE-2026-95691, CVE-2026-95692, CVE-2026-107493, CVE-2026-107494, CVE-2026-107496, CVE-2026-121482, CVE-2026-124709 | CVE-2024-41996, CVE-2025-9232, CVE-2026-28387, CVE-2026-28388, CVE-2026-28389, CVE-2026-31789, CVE-2026-42765, CVE-2026-120666 |
| curl | CVE-2026-1965, CVE-2026-3783, CVE-2026-3784, CVE-2026-5545, CVE-2026-6253, CVE-2026-6429, CVE-2026-7168, CVE-2026-8286, CVE-2026-8458, CVE-2026-8924, CVE-2026-8927, CVE-2026-8932, CVE-2026-9547, CVE-2026-11856 | CVE-2024-9681, CVE-2024-11053, CVE-2025-13034, CVE-2025-14017, CVE-2025-14524, CVE-2025-15079, CVE-2025-15224, CVE-2026-4873, CVE-2026-5773, CVE-2026-6276, CVE-2026-18924, CVE-2026-19931, CVE-2026-80230, CVE-2026-82209, CVE-2026-86409, CVE-2026-86414, CVE-2026-87864, CVE-2026-92388, CVE-2026-92389, CVE-2026-92390, CVE-2026-92391, CVE-2026-94266, CVE-2026-111480, CVE-2026-111481, CVE-2026-111482, CVE-2026-111483, CVE-2026-111484, CVE-2026-111878, CVE-2026-111950, CVE-2026-111951, CVE-2026-111952, CVE-2026-111953, CVE-2026-111954, CVE-2026-115528, CVE-2026-115529, CVE-2026-124333, CVE-2026-124334, CVE-2026-124335, CVE-2026-125700, CVE-2026-125701 |
| krb5 | CVE-2026-71199, CVE-2026-71200, CVE-2026-107364, CVE-2026-107708, CVE-2026-107778, CVE-2026-107884, CVE-2026-111423, CVE-2026-112314, CVE-2026-112315, CVE-2026-112316, CVE-2026-112317, CVE-2026-112318, CVE-2026-112319, CVE-2026-112320, CVE-2026-112321, CVE-2026-112322, CVE-2026-112323, CVE-2026-118380, CVE-2026-119079 | CVE-2026-11850, CVE-2026-131917, CVE-2026-131918, CVE-2026-137717, CVE-2026-138338, CVE-2026-144713, CVE-2026-144714, CVE-2026-144715, CVE-2026-144716 |
| zstd | CVE-2026-124851 | None |
| elfutils | None | CVE-2024-25260, CVE-2025-1371, CVE-2025-1376, CVE-2025-1377 |
| zlib | None | CVE-2026-27171 |
| bzip2 | None | CVE-2026-42250 |

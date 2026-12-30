# Checkpoint 5E.1: readiness for a private Azure demonstration

**Status on December 30, 2026 (UTC): deferred, not completed.** The preparation is finished, but no machine was ever created, and the application has never run in Azure. The price could not be confirmed, so the maintainer [deferred the deployment](#deferral). **Nothing was created in Azure, and nothing was spent.** Only the maintainer's [read-only checks](#azure-checks-by-the-maintainer) have been run there. The review, the checklist and the runbook stay here for a later session. This document follows the [Azure proposal](phase-5e-azure-proposal.md).

## Deferral

**The reason.** On December 30, 2026 the portal showed **"Unavailable"** as the monthly cost of both reviewed sizes in Denmark East, `Standard_B2als_v2` and `Standard_B2as_v2`. Microsoft's public price list has no price for them there either. The [rule in step 1](#1-read-only-checks-cloud-shell) says: no price, no machine. Why the portal shows no price is not known, and this says nothing about whether Azure would create the machine.

**The decision.** The maintainer deferred the cloud deployment on the same day, without a new date. No other region, size or platform is being searched. 5E.2, the session, and 5E.3, its result, have not taken place.

**What stays in force.** Every safeguard in this document: the price limit, the spending limit `On`, the confirmed automatic deallocation, the approvals A to D, and the rule that a failed check stops the session. The deferral is not an approval of anything.

**What a later session needs:**

1. A price that the portal shows and that is within the limit. Another region or size needs a new review of price, quota and rules.
2. The checks that are still open: the maintainer's role, and the version of the Scheduled Actions interface.
3. The [recheck](#recheck-on-the-day) of all advisories, and a commit on which all four hosted workflows pass.
4. A new version of [S1 to S3](#decisions-s1-to-s3), because the present text ends on January 11, 2027 at the latest.
5. [Approval B](#checklist) with a date, an end time and at most CAD 5 of student credit.

## Result

| Question | Answer |
| --- | --- |
| Architecture | One Ubuntu 24.04 machine runs the existing scripted Compose application for one session of three hours. An SSH tunnel is the only way in. Then everything is deleted |
| Region | **Denmark East** (`denmarkeast`). The account does not offer the suitable x64 sizes in Canada Central or West US 2 |
| Machine | `Standard_B2als_v2`: 2 vCPU, 4 GiB, AMD x86-64 |
| Fallback | `Standard_B2as_v2` with 8 GiB, also without a restriction in Denmark East |
| Application code | No change for Azure. One [repair](#defect-an-unfinished-case-after-a-crash) for the recovery after a crash, which the maintainer approved on December 30, 2026 |
| Automatic stop | **[Scheduled Actions](#automatic-deallocation) deallocates the machine after three hours.** If Azure does not confirm this directly after the creation, the runbook deletes everything at once |
| Estimated cost | **About USD 0.19, CAD 0.28**, for the whole session with setup and teardown. At most about CAD 0.43. The machine's price in this region is [an estimate](#cost), and the portal [could not confirm it](#deferral) |
| Ready to deploy? | **No. [Deferred](#deferral)** on December 30, 2026 |

### Azure checks by the maintainer

All of them only read. They were made from December 28 to 30, 2026.

| Check | Result |
| --- | --- |
| Subscription | Azure for Students, active. Spending limit `On`, offer `AzureForStudents_2018-01-01`. Reported spending CAD 0, and the credit covers the session |
| Budget | CAD 5 per month, with alerts at 50%, 80% and 100% |
| x64 machines in West US 2 | All four B-series sizes on our list are restricted for this account, although the portal had offered two of them |
| Machines without a restriction in Canada Central and West US 2 | Only ARM machines. Our images and their reviews are for x64, so ARM would need a new build and a new review |
| **`Standard_B2als_v2` in Denmark East** | **`blocked = []`, so it is not restricted** |
| Processor quota in Denmark East | 0 of 6 used in the region, and 0 of 10 in the `Basv2` family. We need 2 |
| Ubuntu 24.04 image in Denmark East | Version `24.04.202612220`, x64, generation V2 |
| **Regions that this subscription may use** | **Denmark East is in the list** "Allowed resource deployment regions" |
| Fallback `Standard_B2as_v2` in Denmark East | `blocked = []`, so it is not restricted |
| Group name `tainttrace-demo` | Free. The group does not exist |
| Services | Compute is registered. Network, DevTestLab and ComputeSchedule are not |
| Automatic shutdown in Denmark East | **Not available.** The service offers it in 39 regions, and Denmark East is not one of them |
| **Scheduled Actions in Denmark East** | **Available.** The service offers `virtualMachinesSubmitDeallocate` in 57 regions, and Denmark East is one of them |
| **Price in Denmark East** | **Not shown.** The portal says "Unavailable" as the monthly cost of `Standard_B2als_v2` and `Standard_B2as_v2` |

Microsoft's [product table](https://azure.microsoft.com/en-us/explore/global-infrastructure/products-by-region/table) lists the `Basv2` machines, managed disks and public addresses as generally available in Denmark East. It lists DevTest Labs too, which provides the automatic shutdown. **The service's own answer to the maintainer is different, and it counts.** The region has [no paired region](https://learn.microsoft.com/en-us/azure/reliability/regions-list), and a session of three hours needs none.

**Still open, and also read-only:** the maintainer's role in the subscription, and the version of the Scheduled Actions interface. The commands are in [step 1](#1-read-only-checks-cloud-shell). They are needed only for a later session.

## Blockers

| Still open | How it is resolved |
| --- | --- |
| 1. **No price for the machine in Denmark East.** The portal shows "Unavailable" for both sizes | 5E is [deferred](#deferral). A later session starts with this check |
| 2. S1 to S3 are not accepted | A later session needs a [new version](#decisions-s1-to-s3) with new dates |
| 3. The role and the interface version are not checked | [Step 1](#1-read-only-checks-cloud-shell): two read-only commands |
| 4. No approval to create resources | [Approval B](#checklist): a written approval with a date, an end time and a maximum of CAD 5 of credit |
| 5. New advisories can appear on any day | The [recheck on the day](#recheck-on-the-day) must pass. For low and medium ones there is a [process for the same day](#session-day-approvals) |

**Resolved:**

- **[M4](#policy-update-m4) is published**, and all four workflows passed on December 30, 2026 on commit [`6616847`](https://github.com/Aayush-Karthikeyan/tainttrace/commit/6616847daf79ef02a6174179ece1624e360b9dbf).
- **The way to stop the machine is chosen**, and its [commands are complete](#3-create-the-machine-cloud-shell). They were tested only [without Azure](#automatic-deallocation). The rehearsal on the day is the real test.
- **The repair of the recovery passed** the hosted [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720693001), [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720692973) and [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720693021) workflows on `e477bcb`.
- **[M3](#policy-update-m3) is published**, and all four workflows passed on December 30, 2026 on commit [`59d5046`](https://github.com/Aayush-Karthikeyan/tainttrace/commit/59d5046d5df5fae9cc73cea97b61f997b5fafc32).
- Denmark East is allowed, the group name is free, and the fallback size has no restriction.
- **The [two Perl advisories](phase-5d-review.md#two-perl-advisories-added-on-december-28-2026) are in the policy.** All four workflows passed with them on commit [`6e36335`](https://github.com/Aayush-Karthikeyan/tainttrace/commit/6e363352739d13ca17056e3a0cfc03996653de40), and again on `a28c92b` on December 29.
- The spending limit is `On`, and the firewall concern is [solved and tested](#the-guard).
- The libraries that Semgrep brings itself were [examined](#libraries-inside-the-semgrep-package). They are a limited risk and no blocker for this session.

**A session after January 11, 2027 also needs a renewed `less` review**, because the present one ends then.

## Security review for Azure

### What changes compared with local use

- The machine has a public address. One Azure rule allows SSH from the maintainer's address, and nothing else can come in.
- The containers run directly on a Linux host, next to Azure's two internal addresses. The guard below handles this.
- **A break-out from a container would reach less than at home.** The machine holds a public repository, fixtures and random passwords. It has no Azure identity, no private files and lives for three hours.

### Every open finding

5C asks for a look at every entry before cloud work. On December 28, 2026 all 257 accepted advisories were read again in OSV: **none has a fix for Debian 13, and none was withdrawn.** All packages of the four images were then checked for entries outside that list. This found [two new ones](#two-new-perl-advisories), so 259 distinct advisories were open. They stand for 1,176 entries, because the policy lists each advisory for each affected package and image. On December 30, 2026 (UTC) OSV named [two more, for SQLite](#two-new-sqlite-advisories). Later that day the hosted check named [four more, for OpenSSL](#four-new-openssl-advisories). At 09:00 UTC on the same day OSV named [four more, again for SQLite](#four-more-sqlite-advisories). **That makes 269 open advisories and 1,244 entries.** The images are the ones reviewed in [5C](phase-5c-review.md#risk-register) and [5D](phase-5d-review.md#advisory-exceptions), with the same digests and pinned packages. "Not reached" is a reading of our configuration, not a proof.

| Group and number of advisories | Packages | What an attacker would need | In this deployment |
| --- | --- | --- | --- |
| Command-line programs and login tools, 56 | acl 2, apt 1, attr 1, bzip2 1, coreutils 4, dash 2, diffutils 1, dpkg 1, gnupg2 5, less 1, ncurses 2, pam 3, perl 14, shadow 2, systemd 6, tar 4, util-linux 6 | To run these programs in a container, or to feed them a crafted file | Nobody logs in to a container. Start scripts and health checks use fixed input |
| SQLite, 56 | sqlite3 | To run SQL of their own, or to open a crafted database. Many concern optional extensions | TaintTrace keeps one small lock file and accepts no SQL or database file |
| Unused PostgreSQL features, 59 | libxml2 19, krb5 13, gnutls28 9, openldap 5, libxslt 3, llvm 3, cyrus-sasl2 2, libgcrypt20 2, p11-kit 2, icu 1 | XML functions, Kerberos, LDAP, foreign certificates or crafted SQL | PostgreSQL **loads** most of these libraries, but nothing calls the faulty parts. Login is by password on an internal network, and the image holds no Kerberos key. The SQL comes from TaintTrace's code, not from a visitor |
| Core libraries, 25 | glibc 11, gcc-14 7, openssl 7 | Hostile patterns, character sets, DNS answers, certificates, DTLS packets or rare kinds of encryption | The running containers make no connection to the internet. **This group deserves the first look when a fix appears**, because every program loads these libraries |
| Go code in `gosu`, 66 | go 65, sys 1 | `gosu` must run | PostgreSQL starts as its own user, so it never runs. A test checks this |
| Python packages of the worker, 7 | mcp 5, wcmatch 2 | An MCP connection, or hostile file names | No MCP server or client starts. Only two fixtures are scanned |

**Result:** Azure opens no new path to any of the 269. The next sections give the evidence.

### Severity and exploitation

| | Critical | High |
| --- | --- | --- |
| Score in OSV | 5 | 51 |
| `gosu`, without a score in OSV. Rated by CISA in the CVE record | 4 | 34 |
| **Total of 269** | **9** | **85** |

- **None of our CVEs is in CISA's [list of exploited vulnerabilities](https://www.cisa.gov/known-exploited-vulnerabilities-catalog)**, read on December 28, 2026, and on December 30 for the new ones.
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

**Assessment for Azure:** a low risk. It is part of [S1](#decisions-s1-to-s3).

### Two new SQLite advisories

Published on December 29, 2026, after the last hosted check. Both are faults in FTS5, SQLite's text search.

| Advisory | Score | Fault |
| --- | --- | --- |
| [`DEBIAN-CVE-2026-161338`](https://security-tracker.debian.org/tracker/CVE-2026-161338) | 6.9, medium | Use of freed memory, and writing past its end |
| [`DEBIAN-CVE-2026-161339`](https://security-tracker.debian.org/tracker/CVE-2026-161339) | 4.8, medium | Use of freed memory |

- **Affected:** every SQLite up to 3.55.0, the newest release, so also Debian's 3.46.1 in all four images. SQLite has the repairs in its source code, but there is no release and no Debian package with them.
- **What an attack needs:** SQL of the attacker's own that works on FTS5 tables.
- **Here:** the faulty code is in the library of all four images, and nothing reaches it. In a test run only `api` and `worker` loaded the library. `api` opened no SQLite database, and `worker` used one empty lock file. Neither accepts SQL from outside. CISA notes no exploitation. The [exception record](phase-5d-review.md#two-sqlite-advisories-added-on-december-30-2026) has the evidence for each image.

**Assessment:** a low risk, like the 50 known SQLite entries. It belongs to [S1](#decisions-s1-to-s3). In the same days 11 of those 50 received a new score, and all 11 are still medium.

### Four new OpenSSL advisories

Published on December 29, 2026: `DEBIAN-CVE-2026-72896`, `-107495`, `-133887` and `-136763`. OpenSSL rates all four Low. The [exception record](phase-5d-review.md#four-openssl-advisories-added-on-december-30-2026) has the sources, the packages and the tests.

- **What an attack needs:** a program that uses CCM encryption directly in an unusual way, that checks signatures in the old X9.31 format, or that runs a TLS server with Russian GOST encryption.
- **Here:** most programs in the containers load OpenSSL, and nothing uses these functions. No container accepts or makes a TLS connection.
- **No fix can be installed.** OpenSSL plans the releases for January 26, 2027, after the last possible day of this session. So waiting for the fix is no option.
- **Four more copies of OpenSSL** are inside Node, the database driver, Semgrep and `cryptography`. The gate does not see them. They have the same flaws, except that `cryptography` is not affected by the last one, and [nothing uses these functions there](phase-5d-review.md#four-openssl-advisories-added-on-december-30-2026) either. They belong to the second line of S1.
- **The machine itself** has Ubuntu's OpenSSL, see [below](#software-that-only-the-machine-uses).

**Assessment:** a low risk, as part of [S1](#decisions-s1-to-s3).

### Four more SQLite advisories

OSV linked them to Debian on December 30, 2026 at 09:00 UTC, a quarter of an hour after the last green run. **The next hosted Security run, on `e477bcb`, [failed](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720693062) in its image check.** The log needs a GitHub login. The same check with the same scanner on the development computer names exactly these four in each of the four images, and nothing else.

| Advisory | Score in CVSS 4.0 and 3.1 | Fault | What an attack needs |
| --- | --- | --- | --- |
| [`DEBIAN-CVE-2026-162305`](https://security-tracker.debian.org/tracker/CVE-2026-162305) | 6.9 and 6.1, medium | R-Tree, an index for areas: reading past the end of a list | A crafted database, or SQL of the attacker's own |
| [`DEBIAN-CVE-2026-162306`](https://security-tracker.debian.org/tracker/CVE-2026-162306) | 4.8 and 4.4, medium | FTS5, text search: use of freed memory | SQL of the attacker's own that also creates tables |
| [`DEBIAN-CVE-2026-162307`](https://security-tracker.debian.org/tracker/CVE-2026-162307) | 6.9 and 6.1, medium | FTS3 and FTS4, text search: writing past the end of a buffer | A crafted database |
| [`DEBIAN-CVE-2026-162312`](https://security-tracker.debian.org/tracker/CVE-2026-162312) | 4.8 and 4.4, medium | JSON functions: reading past the end of a buffer | SQL of the attacker's own that also lowers a memory limit |

- **Affected:** every SQLite up to 3.55.0, the newest release. The repairs exist only as source code ([1](https://github.com/sqlite/sqlite/commit/ed87e3c0f2c4b880f4fdfdcef80a1e073b90d051), [2](https://github.com/sqlite/sqlite/commit/932afe8238c0ff7c665c6ec16d75119a6b361a18), [3](https://github.com/sqlite/sqlite/commit/2845f9e77b8bbea9927bc3aca028824df69145ac), [4](https://github.com/sqlite/sqlite/commit/7d7f091ddeed8278646a999fd3c3e97cd189031a)). No release and no Debian package has them, so nothing can be updated.
- **Exploitation:** none of the four is in CISA's list.
- **Here:** the faulty code is present, and nothing reaches it. The findings of the [earlier review](phase-5d-review.md#two-sqlite-advisories-added-on-december-30-2026) still hold: the library file is the same in all four images, and the repair of the recovery added no use of SQLite. `api` opens no SQLite database, `worker` opens one empty lock file of its own, and in the recorded run `web` and `postgres` did not load the library. Nobody can send them SQL or a database file.
- **Not seen by the gate:** Node in `web` has its own copy, SQLite 3.54.1, with the same flaws. No file of the website uses it.

**Decision:** the maintainer accepted them on December 30, 2026 for local use and CI, with [M4](#policy-update-m4). **For Azure:** a low risk, like the other SQLite entries, as part of [S1](#decisions-s1-to-s3), which is still open.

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

`DEBIAN-CVE-2026-158802` is not one of the 269. It was [reviewed as not affected](phase-5d-review.md#checkpoint-5d4b): the faulty function was added in less 669, and the image has 668, with a verified checksum. `less` starts only when somebody opens `psql` in the container. **Its approval excludes the cloud and ends on January 11, 2027 at 00:00 UTC.**

**The OSV record changed on December 29, 2026 at 10:00 UTC, so the review ended early, as agreed.** In the official CVE record, only an assessment by CISA was added: no known exploitation. The affected versions are still 669 to 714, and our image still has 668 with the same digest and checksum. Debian still lists 668 as affected, with a note that this may be wrong. The conclusion "not affected" still fits. The [renewal](phase-5d-review.md#renewal-on-december-30-2026) is part of [M2](#policy-update-m2) and keeps the same end.

### Software that only the machine uses

| Software | Finding |
| --- | --- |
| Docker Engine 29.10.2 with BuildKit 0.35.2, Buildx 0.39.1, Compose 5.8.1 | Every published fix is included. OSV still names 29.10.2 for some entries under Docker's old module names. Their real fixes are in 29.8.2 or earlier |
| containerd 2.4.3 with runc 1.5.3, one package from Docker | **Four known flaws.** The projects fixed them on December 18 and 22, 2026, but Docker offers no newer package yet. This was checked again on December 30, also in Docker's test channel. None of the four fits this session |
| OpenSSH 9.6p1 from Ubuntu 24.04, `1:9.6p1-3ubuntu13.20` | **54 known flaws, published on December 29, 2026.** Ubuntu has no fix yet. [None gives access without the key](#new-openssh-advisories) |
| OpenSSL 3.0.13 from Ubuntu 24.04, `3.0.13-0ubuntu3.18` | **Eight known flaws, all rated Low by OpenSSL, without a fix from Ubuntu.** [None fits this machine](#openssl-on-the-machine) |
| Ubuntu 24.04 | All available updates are installed before use. The open flaws of its other packages are not listed here one by one |

**Correction of December 29, 2026 (UTC).** The first version of this table said that no open advisory applies. It relied on OSV, which does not list these four. The public CVE database has no record for them yet either. The projects' own lists do. The fixes are in containerd 2.0.15, 2.3.9 and 2.4.4, and in runc 1.4.5, 1.5.4 and 1.6.1.

| Flaw and official source | Affected versions | What an attack needs | Evidence for this session |
| --- | --- | --- | --- |
| [CVE-2026-156993](https://github.com/containerd/containerd/security/advisories/GHSA-mg9q-2m7w-vv47), containerd, **high** | 2.0.0 to 2.0.14, 2.3.0 to 2.3.8, **2.4.0 to 2.4.3** | Somebody restores a container from a hostile checkpoint image | Neither the runbook nor our code creates or restores a checkpoint, and in Docker this is an [experimental command](https://docs.docker.com/reference/cli/docker/checkpoint/). The [part of Docker 29.10.2](https://github.com/moby/moby/blob/docker-v29.10.2/daemon/internal/libcontainerd/remote/client.go) that starts containers does not call the faulty restore function |
| [CVE-2026-151720](https://github.com/opencontainers/runc/security/advisories/GHSA-xvf6-j2xc-68w3), runc, **high** | 1.0.0-rc3 to 1.4.4, **1.5.0-rc.1 to 1.5.3**, 1.6.0-rc.1 to 1.6.0 | The mount option `tmpcopyup` on a writable volume that two containers share | The advisory says that Docker and BuildKit do not use this option. A test with Docker 29.10.2 and runc 1.5.3 agreed: a folder with 35 files was empty as a temporary folder. Our only writable volume belongs to `db` alone, see [compose.yaml](../compose.yaml) |
| [CVE-2026-156994](https://github.com/containerd/containerd/security/advisories/GHSA-pg7v-24wh-2qrv), containerd, medium | 2.0.13 to 2.0.14, 2.3.6 to 2.3.8, **2.4.0 to 2.4.3** | The download of a hostile image that fills the memory | Three official images, each pinned by digest, so their content cannot change. The hosted workflows download the same digests without a problem |
| [CVE-2026-53490](https://github.com/containerd/containerd/security/advisories/GHSA-f8w3-6xjc-xvf6), containerd, low | 2.0.0 to 2.0.14, 2.3.0 to 2.3.8, **2.4.0 to 2.4.3** | A download from a hostile registry, which then sends containerd to internal addresses | Images come only from Docker Hub. Azure's internal service [rejects requests without a special header](https://learn.microsoft.com/en-us/azure/virtual-machines/instance-metadata-service), and these requests have none. The machine has no identity whose token could leak |

### OpenSSL on the machine

**Correction of December 30, 2026.** Earlier versions of this table did not name OpenSSL on the machine. OSV lists four older open flaws for this package: CVE-2026-95690, CVE-2026-120664, CVE-2026-120666 and CVE-2026-121481. OpenSSL's advisory adds the [four new ones](#four-new-openssl-advisories) for version 3.0, although Ubuntu and OSV do not list them for Ubuntu yet. None is in CISA's list.

- **SSH is the only open service, and it uses OpenSSL without TLS or certificates of that kind.** [OpenSSH 9.6](https://github.com/openssh/openssh-portable/blob/V_9_6_P1/cipher.c) offers no CCM and no AES-SIV encryption, and it [checks RSA signatures](https://github.com/openssh/openssh-portable/blob/V_9_6_P1/ssh-rsa.c) in another format than X9.31. The machine uses an Ed25519 key anyway.
- The others need a DTLS service, a program that ignores certificate errors, a GOST server, or an input of about two gigabytes. The machine has none of these.
- Docker is written in Go and has its own encryption code.

**Assessment:** a very low risk, as part of [S3](#decisions-s1-to-s3). A flaw in OpenSSL on the machine would still count as a flaw of the machine, so a new one stops the session.

### New OpenSSH advisories

[OpenSSH 10.7](https://www.openssh.com/txt/release-10.7) appeared on December 28, 2026. One day later, 54 flaws of older versions were published, `CVE-2026-161179` to `CVE-2026-161271`. **SSH is the only service that this machine shows to the network, so this matters.** The CVE records rate one flaw high, 16 medium and 37 low. None is in CISA's list. [Ubuntu's tracker](https://ubuntu.com/security/CVE-2026-161184) gives all 54 the priority medium. Its status for 24.04 is "needs-triage", so Ubuntu has not finished its own examination, and there is no fixed package.

The project says that all but three have limited impact, are hard to reach or need rare settings. These are the three:

| Flaw | What an attack needs | Here |
| --- | --- | --- |
| [CVE-2026-161184](https://www.cve.org/CVERecord?id=CVE-2026-161184), server, **high, 8.2** | Login through Kerberos, an attacker between the server and the Kerberos service, and a valid login | Kerberos login is off in Ubuntu 24.04. This was tested with the same package version. There is no Kerberos service |
| [CVE-2026-161179](https://www.cve.org/CVERecord?id=CVE-2026-161179), client, medium, 6.8 | The option `-O proxy` and a hostile server | The runbook does not use the option, and it compares the server's fingerprint |
| [CVE-2026-161186](https://www.cve.org/CVERecord?id=CVE-2026-161186), client, low, 3.1 | Server keys that are checked through DNS | Off by default and not used. The fingerprint comes from Azure |

Of the 54, 18 name the server, 33 the client programs and tools, and 3 both. Our reading of each description:

| Number | Flaws, `CVE-2026-` | Why they do not fit, or what remains |
| --- | --- | --- |
| 9 of the server | 161184, 161187, 161200, 161266, 161204, 161206, 161208, 161209, 161202 | They need Kerberos, GSSAPI, host-based login, a debug log, a server without PAM, or name lookups. The settings below exclude all of these |
| 2 of the server | 161191, 161197 | They need an RSA key, or login rules from certificates. The machine has one Ed25519 key and no certificates |
| 4 of the server | 161210, 161212, 161213, 161195 | They need the function `PerSourcePenalties`, which 9.6 does not have, the start option `-i`, or an account that is locked only in `/etc/passwd`. None is used here |
| **3 of the server** | 161199, 161263, 161271 | **They can apply:** old state after a failed subsystem, for somebody who is already logged in, too many key questions in one connection, and too many log lines |
| **3 of both** | 161192, 161193, 161236 | **They can apply:** two small timing differences in the cryptography, and line breaks in log text |
| 33 of the client and tools | The others | They need `scp`, `sftp`, `ssh-agent`, certificates, connection sharing, remote forwarding, special client settings or a hostile server. The runbook uses only plain `ssh`, one local tunnel, and `ssh-keygen` to make a key and show a fingerprint |

By their descriptions, none of the 54 allows a login without an accepted key. Only somebody behind the maintainer's internet address can reach the server at all.

**These settings must be confirmed before the application starts.** They are the values of Ubuntu 24.04 with Azure's key-only login:

| Setting | Must be | Flaws that it excludes |
| --- | --- | --- |
| `kerberosauthentication` | `no` | 161184 (high), 161187, 161200 |
| `gssapiauthentication`, `gssapikeyexchange` | `no` | 161266 |
| `hostbasedauthentication` | `no` | 161204, 161206 |
| `passwordauthentication`, `kbdinteractiveauthentication` | `no` | 161208, and all guessing of passwords |
| `usepam` | `yes` | 161209 |
| `usedns` | `no` | 161202 |
| `loglevel` | `INFO` | 161208 |
| `trustedusercakeys`, `authorizedprincipalsfile` | `none` | 161197 |
| `pubkeyauthentication` | `yes`, with one key type, `ssh-ed25519` | 161191 |

[Step 4](#4-guard-and-docker-pc-then-machine) saves this as a small check, and [step 6](#6-start-machine) runs it again. **If one value differs, the application does not start.** The check was tested in a temporary Ubuntu 24.04 container with the same package version: it passed with the right settings, and it failed with Kerberos, password login, host-based login, an extra RSA key and a damaged configuration. The machine also installs all updates first, so it receives Ubuntu's fix as soon as one exists.

**Assessment:** a low risk for this session, as part of [S3](#decisions-s1-to-s3). One flaw is rated high, and a new high advisory is an agreed reason to end the earlier acceptance.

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

### Policy update M2

**Published on December 30, 2026** with the commits `1f7456c` and `fc32538`, for local use and CI. The hosted [Security run](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52707938307) accepted it and failed only because of the four advisories in [M3](#policy-update-m3). This was the complete change of the [policy](../.github/advisory-exceptions.json):

| | Before | After M2 |
| --- | --- | --- |
| Accepted advisories for `libsqlite3-0` in `api`, `worker`, `web` and `postgres` | 50 in each image | 52 in each image, with `DEBIAN-CVE-2026-161338` and `DEBIAN-CVE-2026-161339` |
| Whole list | 259 advisories, 1,176 entries | 261 advisories, 1,184 entries |
| `advisory_modified` in the `less` review | `2026-12-27T22:00:10.680638756Z` | `2026-12-29T10:00:31.033131604Z` |

Nothing else changes: the policy keeps its review date of January 26, 2027, the `less` review still ends on January 11, 2027 at 00:00 UTC, and the check itself stays as strict as it is. The new policy passes the complete check on the local computer, and all 36 test cases with wrong, missing and expired entries gave the expected result. The [exception record](phase-5d-review.md#two-sqlite-advisories-added-on-december-30-2026) has the details.

### Policy update M3

**Published on December 30, 2026** with the commits `bc5c4bc` and `59d5046`, for local use and CI. All four hosted workflows passed on `59d5046`: [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52714285591), [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52714285674), [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52714285797) and [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52714285644). So the condition in the [acceptance record](#acceptance-record) is met, but the acceptance is still the maintainer's decision. This was the complete change:

| | Before | After M3 |
| --- | --- | --- |
| Each OpenSSL package in `api`, `worker`, `web` and `postgres`, 11 lists | 3 advisories | 7 advisories, with `DEBIAN-CVE-2026-72896`, `-107495`, `-133887` and `-136763` |
| Whole list | 261 advisories, 1,184 entries | 265 advisories, 1,228 entries |

Nothing else changes: no end date, no other entry, and not the check itself. It passes the complete check on the local computer, and all 84 test cases with wrong, missing and expired entries gave the [expected result](phase-5d-review.md#four-openssl-advisories-added-on-december-30-2026).

### Policy update M4

**Approved by the maintainer on December 30, 2026** for local use and CI only, until January 26, 2027, and then applied. The approval covers exactly these four advisories and 16 entries. It was published with the commits `7da780f` and `6616847`, and all four hosted workflows passed on `6616847`: [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52813717158), [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52813717027), [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52813717227) and [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52813717132). This is the complete change of the [policy](../.github/advisory-exceptions.json):

| | Before | After M4 |
| --- | --- | --- |
| Accepted advisories for `libsqlite3-0` in `api`, `worker`, `web` and `postgres` | 52 in each image | 56 in each image, with `DEBIAN-CVE-2026-162305`, `-162306`, `-162307` and `-162312` |
| Whole list | 265 advisories, 1,228 entries | 269 advisories, 1,244 entries |

Nothing else changes: no end date, no other entry, and not the check itself. It passes the complete check on the local computer, and all 41 test cases, most of them with a missing, wrong or expired entry, gave the [expected result](phase-5d-review.md#four-sqlite-advisories-added-on-december-30-2026). The use in Azure is a separate decision, [S1](#decisions-s1-to-s3).

### Session-day approvals

New advisories appear on about every second day, so one can appear on the day of the session. Without this process it would end the acceptance of S1 to S3, even if it is harmless. **The process does not weaken the check: each advisory still needs the maintainer's written approval, and the hosted Security workflow must be green.**

It may be used only if all of these are true:

1. The highest published rating is low or medium. An advisory without a rating counts as high.
2. No fixed package exists.
3. It is not in CISA's list, and its CVE record names no exploitation.
4. It concerns a package inside the containers. OpenSSH, OpenSSL on the machine, Docker, containerd, runc, the Linux kernel and Azure are excluded.
5. It does not concern `less`, whose review has stricter rules.
6. The maintainer has not started line 7 of the [checklist](#checklist). Once the machine exists, nothing new is approved.

| Step | Who | What |
| --- | --- | --- |
| 1 | Preparation | One row for each advisory: number, exact package and images, rating with source, fix, and why the code is not reached |
| 2 | Preparation | The exact entries for the policy, with the existing end dates. The difference shows these lines and nothing else, and the local check passes |
| 3 | Maintainer | Written approval: "I approve (numbers) for (package and version) in (images), for local use, CI and this session." |
| 4 | Maintainer | Commit and push. **All four workflows must pass on this commit** |
| 5 | Maintainer | The other rechecks are still not older than four hours. Otherwise they are repeated |

These advisories then belong to S1, part 1, for this one session. **If one condition is not met, or if the time does not suffice, the session moves to another day.** A high or critical advisory, known exploitation, an available fix or a flaw of the machine always ends the acceptance.

### Defect: an unfinished case after a crash

**Found on December 30, 2026 (UTC) by the complete [Compose check](../scripts/check_compose.py) on the development computer, and [repaired](#the-repair) on the same day with the maintainer's approval.** The hosted [Containers workflow](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720693021), which repeats this check, passed with the repair on `e477bcb`. This record stays, also if a later run passes.

| Run on that day | Result |
| --- | --- |
| 1 | Stopped before the recovery test. Another program had made second links to project files, and TaintTrace refuses such files. That is the intended protection |
| **2** | **Failed, 1 problem.** The worker was killed during an investigation, as planned. The second attempt ended after 61 seconds and the job was `done`, but the case had no next step: `(None, 'PENDING')` instead of `('await_review', 'PENDING')` |
| 3 | Interrupted by a cleanup that ran at the same time. It says nothing |
| 4 | Only start and recovery: 0 problems. **This does not cancel run 2** |

**Cause.** Each step is saved in two parts: first its result, then the checkpoint that names the next step. If the process dies between the two, LangGraph 1.3.5 reports no next step. Our [resume code](../src/tainttrace/method_review.py) read that as "closed" and returned without doing anything. The worker then marked the job as `done`.

**Reproduction.** The real worker was killed before each of five checkpoints, on a temporary PostgreSQL server. The old code failed every time:

| Killed after the result of | Saved status of the case | After the restart |
| --- | --- | --- |
| The start | No row yet | Job `done`, case `PENDING`, no next step |
| `collect_evidence` | `collect_evidence` | The same |
| `recommend` | `recommend` | The same |
| `check_citations` | `check_citations` | The same |
| `validate_verdict` | `validate_verdict` | The same |

A kill at any other moment of an investigation recovered correctly. In two measured investigations with scripted answers, the critical moments were 1% and 11% of the time. With a real model they are a much smaller part, because the model needs minutes.

**Consequences before the repair**

- The website showed the case as "In progress" for ever. Starting the investigation again ended the same way, or opened a second case if the first had no row yet.
- A decision that was sent to such a case through the API or the command line was answered without an error, **but it was not recorded**. Instead, the missing steps ran, which could include a question to the local model outside the worker's queue. The website does not offer the decision form in this state.
- **No wrong verdict resulted.** In 90 trials no decision was applied to a result that had not been shown. The case stayed `PENDING`. The comparison of rows and checkpoints found no difference, so it did not reveal the problem.

**A second gap of the same kind.** The verification of the repair found it, and the repair that was prepared first did not cover it. **A decision was also saved in two parts.** After a crash between them, the page of the case showed the decision, but the lists and the tables showed an open case for ever. Sending the decision again was answered as a success and corrected nothing. This happened with each of the three decisions, on PostgreSQL and on SQLite.

#### The repair

It changes three files of the application, [review.py](../src/tainttrace/review.py), [method_review.py](../src/tainttrace/method_review.py) and [records.py](../src/tainttrace/app/records.py):

1. **The saved record names the next step** when LangGraph names none. The second attempt then continues the case. Until it is finished, a decision is refused with "This investigation is not finished".
2. **A decision and its checkpoint are one write**, with LangGraph's mode [`exit`](https://docs.langchain.com/oss/python/langgraph/checkpointers). A crash leaves both or none. The steps of an investigation are still saved one by one, so that a finished answer of the model is never lost.
3. **A decision is read back before it is confirmed.** If the store does not have it, the answer is an error and not a success.

| Check | Old code | With the repair |
| --- | --- | --- |
| Real worker killed at the five moments above, PostgreSQL | 5 of 5 stay unfinished | 5 of 5 recover: job `done`, case waits for a person, model asked once, decision recorded once |
| Real process killed before and after the checkpoint of each decision, PostgreSQL | 3 of 6 decisions missing in the tables | 6 of 6 correct |
| Real process on SQLite, ended before each of its writes or not at all, 28 runs | 6 wrong | All correct |
| 33 new tests | 20 fail | All pass |

The [complete test suites](#what-was-checked-and-what-was-not) passed with it, each in one run. **Old data:** an unfinished case from before the repair can be continued. A "dismiss" or "retain" that a crash had hidden before stays hidden in the lists. The maintainer's databases were not examined for this.

### Decisions S1 to S3

**This is the text for the repaired application, Denmark East and Scheduled Actions. It was never accepted, because 5E was [deferred](#deferral). A later session needs a new version.** The provisional acceptance of December 29, 2026 has [ended](#acceptance-record). The decisions are recorded only here. M1, the two Perl advisories for local use and CI, is done.

| | What is accepted | Evidence | Recommendation |
| --- | --- | --- | --- |
| **S1, part 1** | The 269 reviewed advisories, 1,244 entries after [M4](#policy-update-m4), stay open in the containers of this machine | No fix for Debian 13 exists. None is in CISA's list of exploited flaws. Every critical and high one was [traced](#severity-and-exploitation). The ten new ones of December 30 are low or medium: six for SQLite ([two](#two-new-sqlite-advisories) and [four](#four-more-sqlite-advisories)) and four for [OpenSSL](#four-new-openssl-advisories). Azure opens no new path. The hosted check must pass with exactly this list, or with additions from the [process for the same day](#session-day-approvals) | **Accept, after M4** |
| **S1, part 2** | The gate does not see compiled libraries inside packages. In Semgrep's libraries, 125 known CVEs stay open. The [bundled copies of OpenSSL](#four-new-openssl-advisories) and [Node's copy of SQLite](#four-more-sqlite-advisories) have the new flaws too | [Examined by hand](#libraries-inside-the-semgrep-package). The vulnerable network and compression libraries are never called, no flaw is critical or known to be exploited, and the scan reads only our fixtures | **Accept**, as its own line |
| **S2** | The not-affected review of `DEBIAN-CVE-2026-158802` also counts for this machine | The faulty function does not exist in `less` 668. The image digest is unchanged. The OSV record changed, but [the facts did not](#the-less-review) | **Accept** |
| **S3** | What no setting removes: the four known flaws in containerd and runc, the 54 known flaws in OpenSSH, the eight in the machine's [OpenSSL](#openssl-on-the-machine), an unknown flaw in SSH, Docker or the Linux kernel, and downloads with internet access during the build | **SSH:** key only, one address, and none of the 54 flaws [gives access without the key](#new-openssh-advisories). **Docker:** four known flaws wait for a new package, and [none fits this session](#software-that-only-the-machine-uses). **Kernel:** an attacker must first control a container, which has no rights. **Build:** images by digest, packages by checksum, Azure's internal addresses blocked | **Accept** |

**Limits of all four lines:** one machine in Denmark East with a confirmed automatic deallocation, one session of at most three hours, the repaired application, our fixtures and scripted answers only, SSH from one address, and an active guard. Nobody opens `psql` in the container. They end with the deletion of the machine, and at the latest on **January 11, 2027 at 00:00 UTC**. The dates for local use and CI stay as they are.

**They end earlier** if a new critical or high advisory appears, a fix for Debian 13 is published, an entry joins CISA's list, an image digest, the Semgrep version, the application code, the CI policy or the OSV record of `less` changes, or the recheck names a library advisory that is not in this document. The only exception for the CI policy is an addition through the [process for the same day](#session-day-approvals).

**Why accept:** no path leads from the internet to the containers, no entry is known to be exploited, and the machine holds nothing private. **If one line is refused, do not deploy.** 5E can then end with this study.

### Acceptance record

| Point | Record |
| --- | --- |
| State | **Not accepted, and 5E is [deferred](#deferral).** No decision is needed now. The provisional acceptance of December 29, 2026 ended by two of its own conditions: the OSV record of `less` changed, and a new high advisory appeared, for OpenSSH. Without a new acceptance, nothing may be deployed |
| To accept | S1 part 1, S1 part 2, S2 and S3, as written above |
| Application | The version with the [repair of the recovery](#the-repair). Step 5 of the runbook names the exact commit |
| New since December 29 | The region Denmark East, [Scheduled Actions](#automatic-deallocation), the repair of the recovery, six medium SQLite advisories ([two](#two-new-sqlite-advisories) and [four](#four-more-sqlite-advisories)), four low [OpenSSL advisories](#four-new-openssl-advisories) in the containers and eight on the [machine](#openssl-on-the-machine), the [process for the same day](#session-day-approvals), the renewed [`less` review](#the-less-review) and 54 [OpenSSH flaws](#new-openssh-advisories), one of them high. The [four flaws](#software-that-only-the-machine-uses) in containerd and runc are the same |
| Takes effect | When [M4](#policy-update-m4) is published and all four hosted workflows pass with exactly the 269 advisories. A later change of the policy ends the acceptance, except an addition through the [process for the same day](#session-day-approvals) |
| Purpose | One private Azure demonstration of at most three hours |
| End | The deletion of the machine, or one of the conditions above, and at the latest January 11, 2027 at 00:00 UTC |
| Unchanged | The x64 machine and its size, all security controls, all early-end conditions except the one addition above, all limits except the region, and the review dates for local use and CI |
| Money | CAD 0 of personal spending, and at most CAD 5 of student credit is planned for the session. **CAD 5 is not a guaranteed limit:** the budget only sends alerts. If the automatic deallocation fails and nobody deletes the group, more credit is used. The spending limit must be `On`, and it prevents personal costs |
| Evidence | Commit `e477bcb`, the [tests of the repair](#the-repair), and the [rechecks of December 30, 2026](#what-was-checked-and-what-was-not). Four of the five rechecks passed. The hosted one failed and must be repeated after M4. All five must pass again on the day of the session |
| Not allowed by this | Creating resources, which needs [Approval B](#checklist). A second session, public access, other source code or a real AI model |

## Cost

List prices from the [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) for Denmark East, read on December 30, 2026 (UTC), in USD without tax. CAD uses 1.4315, the rate shown in the portal on December 28. **These are estimates, not a bill.**

**The machine's price is not published for Denmark East.** The list has no B-series price there at all. So this table uses the price of West Europe: five of six similar machine sizes cost exactly the same in both regions. The last column uses the highest price of any region, Brazil Southeast. **The real price must be read in the portal before Approval B**, see [step 1](#1-read-only-checks-cloud-shell). On December 30, 2026 the portal [showed none](#deferral), so this estimate is not confirmed.

| Part | List price, USD | Three hours, expected | Three hours, highest |
| --- | --- | --- | --- |
| **Machine `B2als_v2` (compute), estimate** | 0.0432 per hour, at most 0.0787 | **0.130** | **0.236** |
| Public address | 0.005 per hour | 0.015 | 0.015 |
| Disk, 32 GB Standard SSD (E4) | 2.40 per month | 0.010 | 0.010 |
| Disk operations, about 200,000 | 0.002 per 10,000 | 0.040 | 0.040 |
| Data transfer, metrics, network rules, automatic deallocation | [First 100 GB out](https://azure.microsoft.com/en-us/pricing/details/bandwidth/) and basic metrics are free. Microsoft publishes no price for the others | 0 | 0 |
| **Total** | | **0.19, about CAD 0.28** | **0.30, about CAD 0.43** |

| Time that the resources exist | `B2als_v2` compute only | `B2als_v2` total | `B2als_v2` total at the highest price | `B2as_v2` total |
| --- | --- | --- | --- | --- |
| 1 hour | USD 0.04 | USD 0.09, CAD 0.13 | USD 0.13, CAD 0.18 | USD 0.13, CAD 0.19 |
| **3 hours** | **USD 0.13** | **USD 0.19, CAD 0.28** | **USD 0.30, CAD 0.43** | **USD 0.32, CAD 0.46** |
| 8 hours | USD 0.35 | USD 0.45, CAD 0.65 | USD 0.74, CAD 1.05 | USD 0.80, CAD 1.14 |
| 24 hours | USD 1.04 | USD 1.28, CAD 1.83 | USD 2.13, CAD 3.05 | USD 2.31, CAD 3.31 |

**When things go wrong:**

- A forgotten running machine would use CAD 5 of credit after about 2.7 days, or after 1.6 days at the highest price. The [automatic deallocation](#automatic-deallocation) stops this after three hours.
- After a deallocation, the disk and address still cost about CAD 0.28 per day until they are deleted.
- Even if Azure charged a whole month for the disk, the session would stay below CAD 4.
- **A budget alert does not stop spending**, and cost data arrives hours later. The spending limit is what protects against personal charges: with `On`, Azure [disables the services](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/spending-limit) when the credit is used up. Do not upgrade the subscription.

## Automatic deallocation

**The maintainer chose Scheduled Actions on December 30, 2026, subject to the price and the permission.** Nothing was registered or created for it, and none of its commands has run in Azure. The plan needs something in Azure that stops the bill after three hours, even if the computer, the network or the maintainer fails. Azure's [automatic shutdown](https://learn.microsoft.com/en-us/azure/virtual-machines/auto-shutdown-vm) cannot do it, because its service is not offered in Denmark East.

**Shutting down Ubuntu does not stop the bill. Only a deallocation or the deletion does:**

| State in the portal | How it comes about | Machine | Disk and address | Our estimate |
| --- | --- | --- | --- | --- |
| Running | Normal use | Billed | Billed | About CAD 1.83 per day |
| **Stopped** | `sudo shutdown` inside Ubuntu, or [`az vm stop`](https://learn.microsoft.com/en-us/cli/azure/vm?view=azure-cli-latest#az-vm-stop) | **[Still billed](https://learn.microsoft.com/en-us/azure/virtual-machines/states-billing)**, because Azure keeps the hardware reserved | Billed | About CAD 1.83 per day |
| **Stopped (deallocated)** | A [deallocation](https://learn.microsoft.com/en-us/rest/api/compute/virtual-machines/deallocate) through Azure | Not billed | Billed | About CAD 0.28 per day |
| Deleted | [Step 8](#8-delete-everything-cloud-shell) | Nothing left | Nothing left | 0 |

A timer inside Ubuntu would therefore look like a stop and save nothing.

**Scheduled Actions takes an order: "deallocate this machine at this time".** It needs no new resource, no program and no Azure rights on the machine. The runbook sends the orders with `az rest` to Microsoft's stable [interface](https://learn.microsoft.com/en-us/rest/api/computeschedule/scheduled-actions/virtual-machines-submit-deallocate), version `2025-05-01`. The separate [extension](https://learn.microsoft.com/en-us/cli/azure/computeschedule) for Azure CLI is only a preview.

| Question | Finding on December 30, 2026 |
| --- | --- |
| Is it offered in Denmark East? | **Yes**, by Azure's answer to the maintainer |
| What does it cost? | **No charge was found, but Microsoft does not write "free" either.** The [announcement](https://techcommunity.microsoft.com/blog/azurecompute/announcing-general-availability-of-scheduled-actions-for-azure-virtual-machines/4470797), the [notice](https://azure.microsoft.com/en-us/updates?id=530797) and the [reference](https://learn.microsoft.com/en-us/rest/api/computeschedule/) name no price, and Microsoft's price list has no entry for it. A charge would be taken from the credit. The maintainer looks at the cost on the next day |
| Does it work with the student offer? | **No restriction was found.** The [offer](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/) allows the credit for most Azure products, and its exceptions do not name this service. The first order on the day gives the final answer |
| Which rights does it need? | [Rights](https://learn.microsoft.com/en-us/azure/role-based-access-control/permissions/compute) that the roles [Owner and Contributor](https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles/privileged) include. [Step 1](#1-read-only-checks-cloud-shell) shows the maintainer's role |
| Which times are possible? | Only UTC, and at most [14 days ahead](https://github.com/Azure/azure-cli-extensions/blob/main/src/computeschedule/README.md) |
| What happens after a temporary error? | Azure tries again. Our orders allow three more attempts within 75 minutes, the values of Microsoft's [own tests](https://github.com/Azure/azure-cli-extensions/tree/main/src/computeschedule/azext_computeschedule/tests/latest/recordings) |

**The success code 200 does not mean that Azure took the order.** If another order for the same machine is less than about an hour away, Azure refuses the new one, answers with 200 all the same, and shows the older order. [A user reported this](https://learn.microsoft.com/en-us/answers/questions/6043550/compute-schedule-returns-operationconflict-when-tw), and Microsoft's support advises to check each answer for its own error. The hour is an observation, not a documented rule. So the runbook accepts an order only if the answer names no error, the kind `Deallocate`, a waiting state, a number, and exactly the ordered time.

**What [step 3](#3-create-the-machine-cloud-shell) does in one piece:**

1. It creates the machine, and directly afterwards it orders the deallocation for the end of the three hours.
2. **Rehearsal:** a second order, three minutes ahead, must really deallocate the machine. Azure must report `Succeeded`, and the machine must show `VM deallocated`. A machine that is only stopped is still billed, so that does not count.
3. It starts the machine again and checks that the first order is still there. Only then does it print `OK`.
4. **If any of this fails, comes too late or looks different, it deletes the whole group at once, without a question.** It tries up to three times and checks the result. If the group still exists, it deallocates the machine and prints `NOT DELETED`. The maintainer then deletes the group in the portal.

Later, `check_stop` shows the order at any time, also in a new session. The order is cancelled only after the deletion. While the group exists, the command refuses to cancel it.

**What remains:**

- The rehearsal shows that Azure carries out an order for this machine. It does not show that for an order three hours ahead.
- For about a minute after the creation there is no confirmed order yet. If Cloud Shell closes in that minute, the maintainer opens it again and deletes the group.
- **The maintainer still deletes everything at 2:30.** The deallocation is only a safety net. After it, the disk and address cost money until the group is deleted.

**Rules:**

1. No confirmed automatic deallocation, no machine.
2. The spending limit stays `On`. Only it protects against personal costs: when the credit is used up, Azure [stops and deallocates the machines](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/spending-limit). The budget only sends alerts, hours later.
3. Registering the service changes the subscription. It costs nothing, and it belongs to Approval B.

**Tested on December 30, 2026, without Azure.** The commands of step 3 ran in a container without a network against a stand-in for Azure CLI. It checks every request against [Microsoft's definition](https://github.com/Azure/azure-rest-api-specs/tree/main/specification/computeschedule/resource-manager/Microsoft.ComputeSchedule/ComputeSchedule/stable/2025-05-01), answers in the form of Microsoft's recorded answers, and has a simulated clock. In all 60 scenarios the end was a confirmed order, no machine, or the loud `NOT DELETED`. Then 13 damaged versions were tried, each without one of the protections, and the scenarios noticed every one. **This does not prove how the real Azure behaves.**

**If Scheduled Actions does not work on the day,** everything is deleted and the session ends. The second choice would be a [Logic App](https://learn.microsoft.com/en-us/azure/connectors/connectors-native-recurrence) with [its own identity](https://learn.microsoft.com/en-us/azure/logic-apps/authenticate-with-managed-identity) and a role for this one machine. It needs its own commands and a new review. Not suitable are Azure Automation, which student subscriptions may use [in six regions only](https://learn.microsoft.com/en-us/azure/automation/automation-subscription-limits-faq), a timer in Cloud Shell, which [ends after 20 minutes without input](https://learn.microsoft.com/en-us/azure/cloud-shell/overview), and a program on the machine, which would need rights in Azure.

## Will it fit?

| | Result | Kind |
| --- | --- | --- |
| Application at its peak | 1.4 GB in 5C, 0.9 GB in the Docker 29 test | Measured |
| Website production build | 0.5 GB for the programs. It also passed with a limit of 1 GB | Measured |
| npm and pip installation, image export | Less than 2 GB | Estimate. A 2 GB swap file covers it |
| Disk | About 13 of 32 GB | Partly measured |
| Time from creation to a running application | About 70 minutes, with the rehearsal | Estimate |

Free machines have 1 GB of memory and do not fit. The application code does not change: the tunnel ends at `127.0.0.1:3000` on both sides, so the Host and Origin checks work as they are.

## Checklist

The whole session on one page. "Line" means a line of this list, and "step" means a step of the runbook. The maintainer does every step, and the commands are in the [runbook](#runbook). **Approval** stops the work until the maintainer decides. **Check** means comparing a result by eye. **A failed check before line 7 means stop. From line 7 on it means: go straight to line 13 and delete everything.** Only a typing mistake may be corrected and checked once more.

| | Time | Step | Go on only if |
| --- | --- | --- | --- |
| 1 | Any day before | **Approval:** decide [S1, S2 and S3](#decisions-s1-to-s3) in writing | All lines are accepted |
| 2 | Same day, at most 4 hours before | **Check:** the [recheck](#recheck-on-the-day) | All five results are as expected, if needed after a [session-day approval](#session-day-approvals) |
| 3 | | Plan four hours at the computer. Stop the local application. Keep a VPN as it is, on or off | Nobody has to leave during lines 7 to 14 |
| 4 | | **Approval A:** sign in and run [step 1](#1-read-only-checks-cloud-shell). It only reads | The spending limit is `On`, the region is allowed, Scheduled Actions is offered there, the role is Owner or Contributor, the size is free, the price is not above the limit in step 1, and the group does not exist |
| 5 | | Make the SSH key, [step 2](#2-ssh-key-pc) | The key and your address are noted |
| 6 | | **Approval B:** allow the creation in writing, with date, end time and CAD 5 at most | Lines 1 to 5 are done |
| 7 | 0:00 | Create the rules and then the machine, [step 3](#3-create-the-machine-cloud-shell). Billing starts. The machine is deallocated once as a rehearsal and started again | **Check:** the last line is `OK`, one rule allows one address, no identity |
| 8 | 0:15 | Log in, install the guard and then Docker, [step 4](#4-guard-and-docker-pc-then-machine) | **Check:** the fingerprint is the same, the SSH settings are as reviewed, and Docker's key test prints `1` |
| 9 | 0:30 | Build and test, then close the way out, [step 5](#5-build-and-check-machine) | **Check:** `containers are blocked`, and `0 problems` |
| 10 | 1:05 | **Approval C:** start the application, [step 6](#6-start-machine) | **Check:** `check_stop` says `OK`, `internet closed`, SSH settings as reviewed, all services healthy, only port 22 open to all, `finished, 6 containers` and no `PROBLEM` |
| 11 | 1:15 | Open the tunnel, [step 7](#7-use-it-pc) | **Check:** port 3000 is `False` from outside, and the page says "Scripted demonstration" |
| 12 | Until 2:30 | Demonstrate and write down the results | |
| 13 | **2:30** | **Approval D:** read the list, then delete everything, [step 8](#8-delete-everything-cloud-shell) | The list has only the [planned resources](#resources) |
| 14 | 2:45 | **Check:** nothing is left | `false`, the order is `Cancelled`, and at most `NetworkWatcherRG` remains |
| 15 | Next day and a week later | **Check:** the final cost. Delete the two key files | Below CAD 1 is expected |

**If the application does not run at 1:45, delete everything** and look for the reason without a running bill. The automatic deallocation at 3:00 is only a safety net.

**Words for the approvals:**

- For line 1: "I accept S1, S2 and S3 as written, for one session."
- For line 6: "I approve registering Network and ComputeSchedule and creating the listed resources on (date), from (time) until (time) at the latest, with Scheduled Actions as the automatic deallocation, for at most CAD 5 of student credit. If the deallocation is not confirmed, everything is deleted at once without asking me again."

## Runbook

Three places are used. **Cloud Shell** means Bash at [shell.azure.com](https://shell.azure.com) with "No storage account required". It forgets its variables when a session ends. **PC** means PowerShell on Windows. **Machine** means the SSH session. Paste one block at a time, and stop at the first error.

### Resources

| Resource in the group `tainttrace-demo` | Name |
| --- | --- |
| Machine, disk, network card | `tainttrace-vm`, `tainttrace-disk`, `tainttrace-vmVMNic` |
| Network, rules, public address | `tainttrace-vnet`, `tainttrace-nsg`, `tainttrace-ip` |
| Automatic deallocation | No resource. The orders are kept by Scheduled Actions, and the group carries the number of the first one as a tag |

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

5. **Docker and SSH:** OSV can be days behind, so this asks Docker's projects directly. It also looks for flaws in the machine's OpenSSH and OpenSSL outside the [reviewed](#new-openssh-advisories) [ones](#openssl-on-the-machine). Nothing may follow `new or changed:` and `not reviewed:`, and the last line must say `2.4.3`.

```powershell
$changed = foreach ($r in "moby/moby", "moby/buildkit", "containerd/containerd", "opencontainers/runc", "docker/compose") {
  (Invoke-RestMethod "https://api.github.com/repos/$r/security-advisories?sort=updated&per_page=30") |
    Where-Object { $_.updated_at -gt "2026-12-29T06:00:00Z" } | ForEach-Object { "$r $($_.cve_id) $($_.severity)" }
}
$index = Invoke-RestMethod https://download.docker.com/linux/ubuntu/dists/noble/stable/binary-amd64/Packages
$newest = [regex]::Matches($index, "Package: containerd\.io\n(?:.+\n)*?Version: ([\d.]+)-") |
  ForEach-Object { [version]$_.Groups[1].Value } | Sort-Object | Select-Object -Last 1
$ask = '{"version": "1:9.6p1-3ubuntu13.20", "package": {"name": "openssh", "ecosystem": "Ubuntu:24.04:LTS"}}'
$ssh = (Invoke-RestMethod https://api.osv.dev/v1/query -Method Post -ContentType application/json -Body $ask).vulns.id
"Docker's projects, new or changed: $($changed -join ', ')"
"OpenSSH: $(@($ssh).Count) open, not reviewed: $(@($ssh | Where-Object { [int]($_ -split '-')[-1] -notin 161179..161271 }) -join ', ')"
$ask = '{"version": "3.0.13-0ubuntu3.18", "package": {"name": "openssl", "ecosystem": "Ubuntu:24.04:LTS"}}'
$ssl = (Invoke-RestMethod https://api.osv.dev/v1/query -Method Post -ContentType application/json -Body $ask).vulns.id
$known = 72896, 95690, 107495, 120664, 120666, 121481, 133887, 136763
"OpenSSL: $(@($ssl).Count) open, not reviewed: $(@($ssl | Where-Object { [int]($_ -split '-')[-1] -notin $known }) -join ', ')"
"containerd.io: $newest"
```

Enter the commands of 2 to 5 in the project folder. **If one of the five finds something, do not deploy.** An update or a new advisory needs a new review first. Only for a low or medium advisory in the containers can the [process for the same day](#session-day-approvals) be used. One result is good news: a `containerd.io` newer than 2.4.3 brings the missing fixes, and step 4 should then install it.

### 1. Read-only checks (Cloud Shell)

**Approval A.** The first command shows the spending limit and prints no subscription ID. It returned `On` on December 28 and 29, 2026. Run it again on the day of the session.

```bash
az rest --method get \
  --url "https://management.azure.com/subscriptions/{subscriptionId}?api-version=2022-12-01" \
  --query "{spendingLimit:subscriptionPolicies.spendingLimit, offer:subscriptionPolicies.quotaId}" --output table
```

Type `{subscriptionId}` exactly as it is. Azure CLI [fills it in](https://learn.microsoft.com/en-us/cli/azure/reference-index?view=azure-cli-latest#az-rest). **Continue only if `spendingLimit` is `On`** and the offer starts with `AzureForStudents`. The [other values](https://learn.microsoft.com/en-us/rest/api/resources/subscriptions/get?view=rest-resources-2022-12-01) are `Off` and `CurrentPeriodOff`, and both mean stop.

```bash
LOC=denmarkeast
SIZE=Standard_B2als_v2
az vm list-skus --location "$LOC" --size "$SIZE" --all --query "[].{size:name, blocked:restrictions[].reasonCode}" --output json
az vm list-usage --location "$LOC" --query "[?contains(localName, 'Basv2') || contains(localName, 'Total Regional vCPUs')].{name:localName, used:currentValue, limit:limit}" --output table
az vm image show --location "$LOC" --urn Canonical:ubuntu-24_04-lts:server:latest --query "{version:name, cpu:architecture, generation:hyperVGeneration}" --output table
for p in Compute Network; do az provider show --namespace "Microsoft.$p" --query "[namespace, registrationState]" --output tsv; done
az group exists --name tainttrace-demo
```

Expected: `blocked` is empty, two processors are free in both lines, the image is x64 and V2, and the group does not exist (`false`). For Network, `NotRegistered` is no problem, because step 3 registers it. To check the fallback size too, set `SIZE=Standard_B2as_v2` and repeat the `list-skus` line.

**Region rule.** This lists the regions that the subscription may use. On December 30, 2026, Denmark East was in the list.

```bash
az policy assignment list --disable-scope-strict-match \
  --query "[?contains(displayName || '', 'region')].{rule:displayName, values:parameters}" --output json
```

Expected: the list contains `denmarkeast`. If it prints only `[]`, look in the portal under **Policy**, **Assignments**, **Allowed resource deployment regions**. **If Denmark East is missing, stop.**

**Automatic deallocation.** On December 30, 2026 Azure answered that it offers the service in Denmark East. This shows it again, with the version of the interface that the runbook uses:

```bash
az provider show --namespace Microsoft.ComputeSchedule --output table \
  --query "resourceTypes[?starts_with(resourceType, 'locations/virtualMachines')].{order:resourceType, denmarkEast:contains(locations, 'Denmark East'), version:contains(apiVersions, '2025-05-01')}"
```

The lines for `SubmitDeallocate`, `GetOperationStatus` and `CancelOperations` must say `True` twice. **Otherwise stop.** The service does not have to be registered yet.

**Role.** This shows the roles in the subscription, without a name, an address or an ID:

```bash
az role assignment list --include-inherited --fill-principal-name false --query "[].{role:roleDefinitionName, kind:principalType}" --output table
```

Expected: a line with `Owner` or `Contributor`, and `User`. If there are several people or no line at all, [look in the portal](https://learn.microsoft.com/en-us/azure/role-based-access-control/check-access): the subscription, **Access control (IAM)**, **View my access**. **Without one of the two roles, stop.**

**Price.** Only the portal can show it. Nothing is created:

1. Open **Virtual machines** and **Create**, and choose the normal Azure virtual machine.
2. Choose the student subscription and the region **Denmark East**. Leave the resource group and the name empty.
3. Choose the image **Ubuntu Server 24.04 LTS** for x64, and leave the discount for **Spot** off. The image matters, because a Windows machine costs more.
4. At **Size**, open **See all sizes**, search for `B2als_v2` and write down the cost per month with its currency. For the fallback, do the same with `B2as_v2`.
5. Close the page and discard the entries. **Do not go to "Review + create".**

**Continue only if `B2als_v2` costs at most CAD 82, or USD 57, per month**, which is USD 0.0787 per hour. `B2as_v2` may cost at most twice as much. A higher price needs a new estimate. **If the portal shows no price, stop too.** This happened on December 30, 2026, see [the deferral](#deferral).

### 2. SSH key (PC)

```powershell
ssh-keygen -t ed25519 -f "$HOME\.ssh\tainttrace-demo" -C tainttrace-demo   # choose a passphrase
Get-Content "$HOME\.ssh\tainttrace-demo.pub"                                # the public half, for step 3
curl.exe -4 https://api.ipify.org                                           # your internet address, for step 3
```

A VPN must stay in the same state, on or off, for the whole session. Otherwise the address changes.

### 3. Create the machine (Cloud Shell)

**Approval B.** Stay at the window during this step. It takes about 20 minutes, and Cloud Shell closes after 20 minutes without input. **If it closes before the last line, or if you stop a command yourself, open a new session, paste block 1 and enter `delete_all`.** All times are UTC.

**Block 1: the commands for the automatic deallocation.** It only defines them and changes nothing. **Paste it again in every new session.**

```bash
RG=tainttrace-demo; LOC=denmarkeast; VM=tainttrace-vm; declare -a SEEN
AZURE="https://management.azure.com/subscriptions/{subscriptionId}/providers/Microsoft.ComputeSchedule/locations/$LOC/virtualMachines"
# Sends one request to Scheduled Actions, and reads error, kind, state, time and number of the order from the answer.
ask() {
  read -r ERROR KIND STATE TIME ORDER < <(az rest --method post --url "$AZURE$1?api-version=2025-05-01" \
    --body "{$2, \"correlationid\": \"$(</proc/sys/kernel/random/uuid)\"}" --output tsv \
    --query "results[].[errorCode || operation.resourceOperationError.errorCode || 'none', operation.opType, operation.state, operation.deadline, operation.operationId]")
}
machine() { az vm show --show-details --resource-group "$RG" --name "$VM" --query powerState --output tsv; }
# Orders the deallocation for the time $1. It succeeds only if the answer confirms exactly this order.
order_stop() {
  local id body
  id=$(az vm show --resource-group "$RG" --name "$VM" --query id --output tsv)
  printf -v body '"schedule": {"deadline": "%s", "deadlineType": "InitiateAt", "timezone": "UTC"}, "resources": {"ids": ["%s"]},
    "executionParameters": {"retryPolicy": {"retryCount": 3, "retryWindowInMinutes": 75}}' "$1" "$id"
  ask SubmitDeallocate "$body"
  [[ "$ORDER" == *-*-*-*-* ]] && SEEN+=("$ORDER")
  echo "order for $1: ${STATE:-no answer}, error: ${ERROR:-unknown}"
  [[ "$ERROR" == none && "$KIND" == Deallocate && "$STATE" =~ ^(PendingScheduling|Scheduled)$ &&
    "$ORDER" == *-*-*-*-* && $(date -d "$TIME" +%s) == $(date -d "$1" +%s) ]]
}
# The rehearsal: an order for three minutes from now must really deallocate the machine within ten minutes.
test_stop() {
  local when end id now
  when=$(date -u -d '+3 minutes' +%Y-%m-%dT%H:%M:%SZ); end=$(($(date +%s) + 600))
  order_stop "$when" || return 1
  id=$ORDER
  while (($(date +%s) < end)); do
    sleep 30
    ask GetOperationStatus "\"operationIds\": [\"$id\"]"; now=$(machine)
    echo "$(date -u +%T) UTC: rehearsal ${STATE:-no answer}, ${now:-no answer}"
    [[ "$STATE/$now" == "Succeeded/VM deallocated" ]] && return 0
    [[ "$STATE" =~ ^(Failed|Cancelled|Blocked)$ ]] && return 1
  done
  return 1
}
# Is the order in place? Its number and time are read from the group, so this also works in a new session.
check_stop() {
  local now
  read -r STOP OFF < <(az group show --name "$RG" --query '[[tags.stoporder, tags."delete-after"]]' --output tsv)
  ask GetOperationStatus "\"operationIds\": [\"$STOP\"]"; now=$(machine)
  echo "$(date -u +%T) UTC: order for ${OFF:-unknown}: ${STATE:-no answer}, error: ${ERROR:-unknown}, ${now:-no answer}"
  if [[ "$ERROR" == none && "$KIND" == Deallocate && $(date -d "$TIME" +%s) == $(date -d "$OFF" +%s) ]]; then
    case "$STATE/$now" in
      PendingScheduling/* | Scheduled/* | PendingExecution/* | Executing/* | "Succeeded/VM deallocated") echo OK; return 0 ;;
    esac
  fi
  echo "PROBLEM: the automatic deallocation is not in place."; return 1
}
# Cancels the order $1, but only after the deletion. Otherwise nothing would stop the machine.
cancel_stop() {
  [[ $(az group exists --name "$RG") == false ]] || { echo "not cancelled, because the group still exists"; return 1; }
  ask CancelOperations "\"operationIds\": [\"$1\"]"
  echo "order $1: ${STATE:-no answer}"
}
# Deletes the whole group at once, without a question, and checks that it is gone.
delete_all() {
  local try id
  echo "Deleting the whole group $RG now."
  for try in 1 2 3; do
    az group delete --name "$RG" --yes
    if [[ $(az group exists --name "$RG") == false ]]; then
      echo "The group is deleted."; for id in "${SEEN[@]}"; do cancel_stop "$id"; done; return 0
    fi
    az vm deallocate --resource-group "$RG" --name "$VM"
  done
  echo "NOT DELETED. Delete the group $RG in the portal now."; return 1
}
```

| Command | What it does |
| --- | --- |
| `order_stop TIME` | Orders the deallocation, and fails if the answer does not confirm exactly this order |
| `test_stop` | The rehearsal |
| `check_stop` | Shows the order and the machine, and ends with `OK` or `PROBLEM` |
| `cancel_stop NUMBER` | Cancels an order, but only after the group is deleted |
| `delete_all` | Deletes the group at once, without a question, and checks it. **This is also the emergency command** |

**Block 2: the services.** Registering costs nothing, but it can take some minutes.

```bash
for p in Network ComputeSchedule; do az provider register --namespace "Microsoft.$p" --wait; done
for p in Compute Network ComputeSchedule; do az provider show --namespace "Microsoft.$p" --query "[[namespace, registrationState]]" --output tsv; done
```

All three lines must end with `Registered`. Otherwise stop. There is no machine yet.

**Block 3: your values.** Fill in the first two lines. For the fallback size, write `Standard_B2as_v2` in the third. The three hours start here.

```bash
MY_IP=""       # from step 2
PUBLIC_KEY=""  # from step 2, the whole line
SIZE=Standard_B2als_v2
OFF=$(date -u -d '+3 hours' +%Y-%m-%dT%H:%M:%SZ)
TAGS="project=tainttrace owner-role=maintainer delete-after=$OFF"
[[ "$MY_IP" =~ ^[0-9]+(\.[0-9]+){3}$ && "$PUBLIC_KEY" == ssh-ed25519* ]] && echo "values are set, latest end $OFF" || echo "STOP: fill in the values"
```

**Block 4: the group and the rules.** They cost nothing.

```bash
[[ $(az group exists --name "$RG") == false ]] &&
az group create --name "$RG" --location "$LOC" --tags $TAGS --output none &&
az network nsg create --resource-group "$RG" --name tainttrace-nsg --tags $TAGS --output none &&
az network nsg rule create --resource-group "$RG" --nsg-name tainttrace-nsg --name ssh-from-maintainer \
  --priority 1000 --direction Inbound --access Allow --protocol Tcp \
  --source-address-prefixes "$MY_IP/32" --destination-port-ranges 22 --output table || echo "STOP: the group or its rules were not created"
```

It must show one rule, for your address and port 22.

**Block 5: the machine with its automatic deallocation. Billing starts.**

```bash
type order_stop test_stop check_stop delete_all >/dev/null &&
az vm create --resource-group "$RG" --name "$VM" --size "$SIZE" \
  --image Canonical:ubuntu-24_04-lts:server:latest \
  --security-type TrustedLaunch --enable-secure-boot true --enable-vtpm true \
  --admin-username tainttrace --authentication-type ssh --ssh-key-values "$PUBLIC_KEY" \
  --vnet-name tainttrace-vnet --subnet default --nsg tainttrace-nsg \
  --public-ip-address tainttrace-ip --public-ip-sku Standard \
  --os-disk-name tainttrace-disk --os-disk-size-gb 32 --storage-sku StandardSSD_LRS \
  --os-disk-delete-option Delete --nic-delete-option Delete --tags $TAGS --output table &&
order_stop "$OFF" && STOP=$ORDER && az group update --name "$RG" --tags $TAGS "stoporder=$STOP" --output none &&
test_stop && az vm start --resource-group "$RG" --name "$VM" && check_stop || delete_all
```

**Continue only if the last line is `OK`.** If something fails, the block deletes everything by itself, and `The group is deleted` appears. If it says `NOT DELETED`, delete the group `tainttrace-demo` in the portal at once. After a deletion you may start again with block 3, but only if three more hours still fit into the approved time. If Azure had no `B2als_v2` free, use the fallback size there.

**Block 6: the checks.**

```bash
az resource list --resource-group "$RG" --query "[].{name:name, kind:type}" --output table
az network nsg rule list --resource-group "$RG" --nsg-name tainttrace-nsg --output table
az vm show --resource-group "$RG" --name "$VM" --query identity
az vm run-command invoke --resource-group "$RG" --name "$VM" --command-id RunShellScript \
  --scripts "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub" --query "value[0].message" --output tsv
```

Expected: only the listed resources exist, one rule allows SSH from your address, and no identity is shown. Keep the fingerprint for step 4. If something is different, enter `delete_all`.

### 4. Guard and Docker (PC, then machine)

```powershell
$ip = ""   # the public address from step 3
ssh -i "$HOME\.ssh\tainttrace-demo" "tainttrace@$ip"
```

Answer `yes` only if the fingerprint is the one from step 3. Then on the machine:

```bash
sudo apt-get update && sudo DEBIAN_FRONTEND=noninteractive apt-get -y upgrade && sudo reboot
```

Connect again after a minute. Save and run the check of the [SSH settings](#new-openssh-advisories). It only reads:

```bash
cat > ~/ssh-check <<'CHECK'
diff - <(sudo sshd -T | grep -E '^(authorizedprincipalsfile|gssapiauthentication|gssapikeyexchange|hostbasedauthentication|kbdinteractiveauthentication|kerberosauthentication|loglevel|passwordauthentication|pubkeyauthentication|trustedusercakeys|usedns|usepam) ' | sort
  cut -d' ' -f1 ~/.ssh/authorized_keys | sort -u) <<'EOF' && echo "SSH settings are as reviewed"
authorizedprincipalsfile none
gssapiauthentication no
gssapikeyexchange no
hostbasedauthentication no
kbdinteractiveauthentication no
kerberosauthentication no
loglevel INFO
passwordauthentication no
pubkeyauthentication yes
trustedusercakeys none
usedns no
usepam yes
ssh-ed25519
EOF
CHECK
bash ~/ssh-check
```

It must print only `SSH settings are as reviewed`. A line with `>` shows a value that differs. Then stop and delete everything.

**The guard comes before Docker**, so Docker never runs without it.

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

Connect again, so that the Docker group applies. The `&&` signs matter: with a wrong commit or without a working guard, nothing is built.

```bash
git clone https://github.com/Aayush-Karthikeyan/tainttrace.git && cd tainttrace &&
git checkout --detach COMMIT_WITH_THE_REPAIR && git rev-parse HEAD &&
tainttrace-guard && python3 -B scripts/compose.py build && python3 -B scripts/check_compose.py
```

**Replace `COMMIT_WITH_THE_REPAIR`** with the full number of the commit that has the [recovery repair](#defect-an-unfinished-case-after-a-crash) and [M4](#policy-update-m4), after all four hosted workflows have passed on it. On December 30, 2026 `6616847` was the first commit that fulfilled this. New advisories appear often, so a later session must choose its commit on the day. As it stands here, the command fails, and nothing is built. The commit that was named here before, `6e36335`, has the defect.

If the control reports that this machine cannot reach an address, do not change the script. Stop and delete everything.

The Compose check uses a separate test project. It tests isolation, a scripted investigation, recovery and a restart, and then deletes that project. It must end with **`0 problems`** at the first complete try. A second try may help to find the cause, but it does not make the check pass.

Then close the way out and look at the automatic deallocation (Cloud Shell; in a new session, paste block 1 of step 3 first):

```bash
az network nsg rule create --resource-group "$RG" --nsg-name tainttrace-nsg --name no-internet \
  --priority 1000 --direction Outbound --access Deny --protocol '*' \
  --destination-address-prefixes Internet --destination-port-ranges '*' --output table
check_stop
```

The last line must be `OK`. If it says `PROBLEM`, enter `delete_all`.

### 6. Start (machine)

**Approval C.** Start only after `0 problems` in step 5 and `OK` from `check_stop`.

```bash
cd ~/tainttrace
timeout 5 bash -c '</dev/tcp/1.1.1.1/443' 2>/dev/null && echo "PROBLEM: the internet is still open" || echo "internet closed"
bash ~/ssh-check && tainttrace-guard && python3 -B scripts/compose.py start && python3 -B scripts/compose.py status
sudo ss -ltnp
```

The first lines must be `internet closed` and `SSH settings are as reviewed`. Every service must be `healthy`, and `migrate` must be `finished`. Only port 22 may listen on all addresses. Port 3000 must be on `127.0.0.1`. Then try the forbidden addresses from the network of every container:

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

**Approval D.** In a new session, paste block 1 of step 3 first. Read the list before you answer `y`.

```bash
check_stop
az resource list --resource-group "$RG" --query "[].{name:name, kind:type}" --output table
az group delete --name "$RG"
```

`check_stop` also reads the number of the order for the next block. Delete everything even if it says `PROBLEM`. The deletion takes some minutes. Then check:

```bash
az group exists --name "$RG"   # must print false
cancel_stop "$STOP"            # must say Cancelled
az resource list --query "[].{name:name, group:resourceGroup, kind:type}" --output table
az vm list --output table; az disk list --output table; az snapshot list --output table; az network public-ip list --output table
```

Only `NetworkWatcherRG` may remain. If the order does not say `Cancelled`, it costs nothing, because its machine is gone. But then do not create a new machine with the same name before the time of the order has passed. Look at **Cost analysis** the next day and a week later, and write down the final cost. On the PC, delete the two `tainttrace-demo` key files.

**If something goes wrong, enter `delete_all`**, in a new session after block 1 of step 3. If it says `NOT DELETED`, delete the group `tainttrace-demo` in the portal. Shutting down inside Ubuntu [does not stop the cost](https://learn.microsoft.com/en-us/azure/virtual-machines/states-billing). After the automatic deallocation, the portal shows "Stopped (deallocated)". Even then, delete the group.

## How to take up 5E again

1. The maintainer decides to continue, and the portal shows a price within the limit.
2. The other points of the [deferral](#deferral) are done: the open checks, the recheck, four green workflows and a new version of S1 to S3.
3. **5E.2:** one session of three hours with the [checklist](#checklist).
4. **5E.3:** a short result with the times, checks, deletion and final cost. Look at the cost the next day and a week later. Then update the roadmap and the Phase 5 plan, and close 5E.

**Not needed for 5E:** automatic deployment, Terraform, a public website, a managed database, smaller base images or a second session. The recorded public demonstration belongs to the release work. The cloud part of 5E is optional in the [plan](phase-5-plan.md), so the project can continue without it.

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
| Prices for West US 2, the region planned at that time | Read from the public price list |
| Syntax of the Bash blocks, and the PowerShell blocks 3 and 4 of the recheck | Correct, and the two rechecks work |
| Hosted workflows on `6e36335` | All passed: [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52388071162) with 824 passed, 2 skipped on Windows and 822 passed, 5 skipped on Ubuntu, [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52388071196), [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52388071172) and [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52388071222) |

**Repeated on December 29, 2026, between 05:43 and 06:30 UTC.** All four workflows passed on `a28c92b`, which changed only documents. OSV was asked again about every package of the four images, and it names exactly the 259 approved advisories. None of them was withdrawn or has a new rating in OSV, and none is in CISA's list. Debian offers no update for the four images. The record of `less` is unchanged, and OSV names nothing new for Semgrep's libraries. The prices are the same, and Microsoft's reference has all Azure commands and options of the runbook. New were the four flaws in [containerd and runc](#software-that-only-the-machine-uses). Because OSV had missed them, the own lists of 25 projects behind the application were read too: our versions have every fix since October 15. **None of this replaces the recheck on the day.**

**Repeated on December 30, 2026, for Denmark East, and finished at 03:11 UTC.** The four-hour window of the day before had ended.

| Recheck | Result |
| --- | --- |
| 1. Hosted Security workflow | **Open.** It last passed on December 29 at 05:43 UTC on `a28c92b`, before the new advisories appeared. It was not started again. It is expected to fail until [M2](#policy-update-m2), because OSV now names 261 advisories and the `less` record changed |
| 2. Updates from Debian | Passed: `0` for all four images |
| 3. CISA's list | Passed: 1,874 entries, none of ours |
| 4. Semgrep's libraries | Passed: 6 of 6 known, nothing new |
| 5. Docker and SSH | Passed for Docker: nothing new or changed, and `containerd.io` 2.4.3 is still the newest package. For SSH, 54 new flaws were found and [reviewed](#new-openssh-advisories) |

Also checked: Microsoft's pages for the region, the SSH settings in a temporary Ubuntu 24.04 container, and the two new Azure queries with sample data.

**For M2, later on December 30, 2026 (UTC):** the two SQLite records and the `less` record at their sources, all 54 OpenSSH entries in Ubuntu's tracker, the four images, one run of a separate test copy of the application with 0 problems, and the complete image, Python and runtime checks with the new policy. All passed on the local computer. The hosted workflows then ran on `fc32538`: Python, Frontend and Containers passed, and Security failed only because of the four OpenSSL advisories.

**For M3, on December 30, 2026 (UTC):** the four records at OpenSSL, in the CVE database, at Debian and in OSV, the search for a fixed release or a newer base image, all files of the four images, one run of a separate test copy with a record of the loaded libraries, and the complete image, Python and runtime checks with the new policy. All passed on the local computer. Ubuntu's own tracker had no entry yet for three of the four, and did not answer for CVE-2026-107495. The hosted workflows then passed on `59d5046`. The recovery defect was found and reproduced at the same time.

**For the [repair of the recovery](#defect-an-unfinished-case-after-a-crash), on December 30, 2026 (UTC), on the development computer.** Every suite ran once and completely with the final code, without an automatic repeat:

| Suite | Result |
| --- | --- |
| Python on Windows, with PostgreSQL | 856 passed, 3 skipped, 0 failed |
| Python on Linux, in the test image | 855 passed, 5 skipped, 0 failed |
| Frontend: API types, type check, lint, tests and production build | Passed, with 20 tests |
| Containers: build context, all images and their contents | No problem found |
| Compose: isolation, investigation, recovery, restart, and a start with an empty database | 105 checks, 0 problems |
| Browser: the native application in Edge, and the containers | Both passed |

**After the push of the repair, on December 30, 2026 (UTC):**

| Check | Result |
| --- | --- |
| Hosted workflows on `e477bcb` | [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720693001), [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720692973) and [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720693021) passed. **[Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52720693062) failed** in the image check. Its checks of the dependencies and secrets passed |
| The same image check on the development computer | Repeated at 18:04 UTC: still exactly these four in each image, and nothing else new |
| The policy update [M4](#policy-update-m4) | 41 of 41 test cases as expected before the approval. Then applied without a difference. The complete image, Python and runtime checks passed at 18:16 UTC, with 0 entries to review |
| Hosted workflows on `6616847`, with M4 | All four passed: [Python](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52813717158), [Frontend](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52813717027), [Containers](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52813717227) and [Security](https://github.com/Aayush-Karthikeyan/tainttrace/actions/runs/52813717132) |
| Price in the portal, read by the maintainer | **"Unavailable"** for both sizes in Denmark East. The check failed, and 5E was [deferred](#deferral) |
| Commands for the [automatic deallocation](#automatic-deallocation) | 60 of 60 scenarios as expected and 13 of 13 damaged versions noticed, without Azure |
| All Azure commands and options in this document | They exist in Microsoft's reference |
| Tables of Azure CLI | They leave out columns with the name `type`. The lists of resources in steps 3 and 8 therefore showed only names. The column is now called `kind` |

**Not checked:** a run of the Azure commands that create or change something, how the real Scheduled Actions behaves, the open points in the [Azure checks](#azure-checks-by-the-maintainer), the guard against Azure's real addresses, Azure's own Linux kernel and the build time on this machine. The test system used the kernel of Docker Desktop.

## Appendix: critical and high findings

Read on December 28, 2026. This is every one of the 9 critical and 85 high advisories, and the two new ones without a score. The reasons are in the tables of [severity and exploitation](#severity-and-exploitation), by package. "Entries" counts packages and images. * means that CISA notes a public proof of concept. The remaining 173 advisories are lower or have no score, and the [policy](../.github/advisory-exceptions.json) lists them.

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

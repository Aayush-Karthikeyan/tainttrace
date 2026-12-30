# Checkpoint 5E proposal: Azure

**Status: proposal. Nothing was created in Azure and nothing was spent.** On December 28, 2026 the maintainer decided:

- **Azure is the preferred first cloud platform**, instead of the AWS design in the [Phase 5 plan](phase-5-plan.md#5e-aws-study-and-optional-demonstration). The final architecture, security, quota and cost must still be verified.
- **A recorded scripted demonstration is the first public presentation.** A genuine local AI demonstration stays a goal.
- **All Azure resources are deferred.** This document approves none.

On December 30, 2026 the maintainer [deferred the deployment](phase-5e1-readiness.md#deferral), because the price in the chosen region could not be confirmed.

**Newer information:** the [readiness document](phase-5e1-readiness.md) has the verified region, size, prices, security review and runbook. Where the two differ, the readiness document counts.

**Every total in this document is an estimate**, calculated from list prices. None comes from an Azure bill.

## Recommendation

1. **For the public: a recorded, clearly labeled scripted demonstration.** Static pages with screenshots and a short video. No server, no login, no database, USD 0.
2. **For learning and live presentations: one small Azure virtual machine, for a few hours at a time.** It runs the existing Compose application without changes. Only the maintainer reaches it, through an SSH tunnel. An estimated **USD 0.05 per hour**, which the student credit should cover. It is deleted after each use. **Deferred.**
3. **Real model reviews stay on the maintainer's computer.**

A public live application is not recommended now. TaintTrace is built for [one trusted local user](architecture.md#local-api-and-worker): one startup token, one shared set of records, no accounts and no request limits. Opening it to strangers needs new features and a new security review, not just a server.

## How to read the numbers

- **List price:** a unit price from the public [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices), Canada Central, read on December 27, 2026 and checked again on December 28. In USD, without tax. The real price can differ by account, region and date.
- **Estimate:** a list price multiplied by an assumed use. A month has 730 hours.
- **Measured:** taken from TaintTrace on the development computer.
- **Not verified:** can only be seen in the maintainer's own Azure account.

### Student account

| Fact | Source |
| --- | --- |
| USD 100 credit for 12 months, no credit card | [Offer terms](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/) |
| When the credit is used up, the subscription is disabled. Charges need an upgrade, which is not planned. This supports the CAD 0 rule | The same page |
| It can be renewed each year while studying | [Azure for Students](https://learn.microsoft.com/en-us/azure/education-hub/about-azure-for-students) |
| Quota increases are not available without an upgrade | [Azure limits](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/azure-subscription-service-limits) |
| Free for 12 months, 750 hours a month each: B1s and B2ats v2 machines (1 GB of memory), and a B1ms PostgreSQL server with 32 GB. Also one Standard container registry | [Student page](https://azure.microsoft.com/en-us/free/students/) |
| Always free: 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests a month in Container Apps | [Billing](https://learn.microsoft.com/en-us/azure/container-apps/billing) |
| **Not verified:** the regions this account may use. An answer in Microsoft's public forum describes a [policy with about five regions](https://learn.microsoft.com/en-us/answers/questions/5826596/my-subscription-is-restricted-to-certain-regions-i). Canada Central may be missing, and prices differ by region | Azure Portal, Policy, Assignments |
| **Not verified:** the processor quota, the remaining credit and its expiry | Azure Portal, Quotas and Cost Management |

### What TaintTrace needs

| | Measured in the Compose application |
| --- | --- |
| Memory when idle | 0.5 GB for all six services |
| Memory at the peak | 1.4 GB, the sum of each service's highest value. The worker needs 0.55 GB during a scan |
| Disk | About 3 GB for the images, more while they are built. A 32 GB disk is enough |
| Processor | Two are enough. The worker asks the database for work every second, so it is never fully idle |

The free 1 GB machines are too small. A 4 GB machine fits.

## Options

| | Compose on one VM | Container Apps | App Service | Static pages |
| --- | --- | --- | --- | --- |
| Content | The whole application | The whole application | The whole application | A recording |
| Smallest suitable size | B2als v2: 2 vCPU, 4 GB | About 1.25 vCPU and 2.5 GiB in total | B2: 2 vCPU, 3.5 GB | Free plan |
| Code changes | **None** | Several, see below | Several, see below | None in the application |
| Always on, per month, estimate | USD 36.80 | USD 37 to 130, plus the database | USD 25.55, plus the database | USD 0 |
| Short use, estimate | USD 0.40 for 8 hours | USD 0 up to about 40 hours a month, without the database | The plan is billed while it exists | USD 0 |
| Credit lasts, always on, estimate | 2.7 months | Under 1 to 2.7 months, if the database is free | About 4 months, if the database is free | Not used |
| Start | About 10 minutes for a new machine, then no delay (estimate) | Seconds to a minute after idling (estimate) | Seconds (estimate) | Immediate |
| Difficulty | Low | High | Medium to high | Low |

### Parts and prices

| Need | VM (recommended) | Managed alternative | List price of the alternative |
| --- | --- | --- | --- |
| Website, API, worker | Compose. VM USD 0.0418 per hour | Container Apps | Active USD 0.000034 per vCPU-second and 0.000004 per GiB-second. Idle vCPU 0.000004. The API rounds these |
| | | App Service Linux B1, B2, B3 | USD 0.018, 0.035, 0.07 per hour |
| PostgreSQL | The existing container, on the VM's disk | Flexible Server B1ms | Free as above, otherwise USD 0.0185 per hour and 0.1265 per GB a month, an estimated USD 17.55 a month with 32 GB. Backups are included up to the storage size |
| Images | Built on the VM from the repository | Container Registry Basic | USD 0.1666 per day, an estimated USD 5 a month. Standard is free for 12 months |
| Disk | 32 GB Standard SSD, USD 2.64 a month, plus USD 0.002 per 10,000 disk operations | | |
| Public address | USD 0.005 per hour | Included | |
| Sign-in | SSH key, then the startup token | Microsoft Entra ID with the built-in login | Free for basic use |
| Secrets | Random files made on the machine, deleted with it | Key Vault | USD 0.03 per 10,000 operations |
| Logs | Docker's limited log files | Log Analytics | First 5 GB a month free, then USD 2.76 per GB |
| Data transfer | First 100 GB a month out is free | The same | USD 0.087 per GB afterwards |

**Why not Container Apps now.** It has the best free amount, and it would be the first choice for a real public version. TaintTrace would need these changes first:

- The database connection has [encryption switched off](../src/tainttrace/app/cluster.py), which is right for a private Docker network. Flexible Server [requires TLS by default](https://learn.microsoft.com/en-us/azure/postgresql/flexible-server/how-to-connect-tls-ssl).
- The service names and accepted hosts are fixed in the code, on purpose.
- Compose gives every container a read-only root, no capabilities and closed networks, and CI tests this. These guarantees do not move to Container Apps and need new tests.
- The worker asks for work every second. With a minimum of one copy it runs all the time. With zero copies, something must wake it up.

App Service has the same first three problems, and its plan is billed even when nobody visits. Kubernetes, Terraform, Redis and a second database solve no problem here.

## Design of the private demonstration

```text
Maintainer's browser -> 127.0.0.1:3000 -> SSH tunnel -> VM 127.0.0.1:3000 -> the same Compose application
```

| Topic | Design |
| --- | --- |
| Machine | Ubuntu 24.04, `Standard_B2als_v2`, encrypted 32 GB disk, Docker 28 or later. CI already runs the Compose security checks on Ubuntu 24.04 |
| Network | One inbound rule: SSH from the maintainer's current address. Port 3000 stays on the machine's loopback address, so the Host and Origin checks work as they are |
| Sign-in | SSH key only, no password. Then TaintTrace's own token |
| Azure rights | The machine gets no managed identity, so it can change nothing in Azure |
| Source | The public repository at one commit, with fixtures only. **Never private code** |
| Secrets | `compose.py` makes random passwords on the machine. None are stored in GitHub or Azure |
| Model | None. Containers refuse the real model, and every page says "Scripted demonstration" |
| Monitoring | Compose health checks and Azure's free machine metrics. Budget alerts at USD 5, 15 and 25. **An alert does not stop spending** |
| GitHub Actions | No automatic deployment. For a machine that lives a few hours, it would only add a permanent way into Azure. If a permanent service comes later: short-lived sign-in through OpenID Connect, a protected environment with manual approval, and no stored password |

**Security limit.** The accepted image findings and the [`less` review](phase-5d-review.md#checkpoint-5d4b) cover restricted **local** use only. The maintainer must decide on them again for this machine, even though it is private.

### Estimated cost

Disk operations and tax are not included. Both should be small for short use.

| Use | Estimate, USD |
| --- | --- |
| One hour: VM 0.0418, address 0.005, disk 0.0036 | USD 0.05 |
| One day of 8 hours | USD 0.40 |
| Ten sessions of 3 hours, deleted each time | USD 1.51, or 1.5% of the credit |
| Forgotten for a month | USD 36.80 |
| Stopped (deallocated) and not deleted, for a month | USD 6.29 for the disk and the address |

### Shutdown and teardown

Everything belongs to one resource group, `tainttrace-demo`, with a `delete-after` tag.

1. Stop the application with `compose.py stop`.
2. Delete the resource group: `az group delete --name tainttrace-demo`. This removes the machine, disk, address, network and rules.
3. Check that `az group exists --name tainttrace-demo` prints `false`, and that `az resource list` shows nothing unexpected.
4. Look at Cost Management the next day and a week later.

Shutting down inside Ubuntu is not enough. A machine that is only stopped is [still billed](https://learn.microsoft.com/en-us/azure/virtual-machines/states-billing) until it is deallocated. A daily automatic shutdown is a safety net.

## The AI model in the cloud

`gpt-oss:20b` is a 14 GB download and used 13.8 GB of memory [in our tests](evaluation.md#phase-31). TaintTrace asks for 16 GB of free memory. On the development computer, a review in [Phase 3.2](evaluation.md#phase-32) took 75 seconds at the median and 166 seconds at most.

| | A. Public scripted demonstration | B. Private cloud with the real model | C. Cloud application, model at home |
| --- | --- | --- | --- |
| Hardware | None for a recording | 32 GB of memory without a GPU, or a GPU with 16 GB | A small server, and the maintainer's computer switched on |
| Speed | Immediate | GPU: probably faster than now. Without a GPU: probably minutes for each alert. **Neither was measured** | As now, plus the network |
| List price | USD 0 | Without a GPU, E4as v5: USD 0.248 per hour. T4 machine: 0.584. Container Apps T4: 0.317 for the GPU, about 2.10 with its processor and memory | About as the VM above |
| Always on, per month, estimate | USD 0 | USD 181 without a GPU, USD 426 with a T4. Above the whole credit | About USD 37 |
| Student quota | Not needed | [Serverless GPU quota starts at 0](https://learn.microsoft.com/en-us/azure/container-apps/gpu-serverless-overview) for pay-as-you-go, and students cannot raise quotas. In practice: **no GPU** | Not needed |
| Source code | Fixtures only | Source leaves the computer. Fixtures only | Prompts with source travel between the two |
| Abuse | No input exists | Each visitor could spend the credit | A break-in on the server gets a path to the home computer |
| Work | Low | High. Containers refuse the real model by design | High. Needs a new relay with its own login, limits and review |
| Verdict | **First release** | Not now. At most one private, timed test after approval | Not recommended |

T4 memory is a tight fit: 16 GB for a model that used 13.8 GB. It was not tested.

### What the public demonstration must say

- "Scripted demonstration. A fixed rule wrote these recommendations. No AI model ran."
- Scanning, evidence, quotation checks and saved decisions are real. The recommendation is not.
- Real results are only in the [evaluation](evaluation.md#phase-32): on 52 validation alerts, 48 of the 49 decisive proposals were correct, and **the design failed its own target** (22 supported answers of the 26 needed). In the earlier development stage, one wrong dismissal had complete evidence and exact quotations. All alerts come from one synthetic benchmark. The held-out cases were never opened.

## Decisions for the maintainer

| Decision | Recommendation | State on December 28, 2026 |
| --- | --- | --- |
| Azure instead of AWS | Yes | Decided as the preference, subject to final verification |
| First public presentation | Recorded scripted demonstration | Approved. The host, GitHub Pages or Azure Static Web Apps Free, is open |
| Private VM demonstration | Once, for at most one day and USD 5 of credit | Deferred |
| Image findings for that machine | Decide separately before creating it | Open |
| Public live application | Not in Phase 5 | Open |

**Before any approval, the maintainer checks in the portal:** credit and expiry, the allowed regions, the processor quota for the Basv2 family, and that the subscription is still "Azure for Students" and not pay-as-you-go.

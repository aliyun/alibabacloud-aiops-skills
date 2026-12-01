# Operating-system support lifecycle: what stage means what

Version 1.0 - last-verified 2026-09-19

Provenance: every milestone below is a **cached summary** of an official
Alibaba Cloud help page or of the vendor lifecycle page that page points to.
The pages are the single source of truth: quote the page, not this file, when
a date has to be exact, and re-verify anything marked `(verify)`. Where no
milestone is cached, the answer is **UNKNOWN**, never an estimate. Rows tied
to a resolved support case carry that case number so the fact can be traced.

Machine-readable copy of this table: `LIFECYCLE_TABLE` in
`scripts/axes/os_eol_guide/_constants.py`; the scripts print this note with every assessment.

## Source pages

| Key | Page | Covers |
|---|---|---|
| `eol_overview` | https://help.aliyun.com/zh/ecs/user-guide/eol-overview.md | The lifecycle stage definitions and the per-distribution status used as the main reference for this skill. |
| `centos_options` | https://help.aliyun.com/zh/ecs/user-guide/options-for-dealing-with-centos-linux-end-of-life.md | CentOS end-of-life handling and the migration targets Alibaba Cloud recommends. |
| `acl2_els` | https://help.aliyun.com/zh/ecs/user-guide/solution-for-alibaba-cloud-linux-2-entering-the-els-phase.md | Alibaba Cloud Linux 2 entering the Extended Life Service phase. |
| `public_images` | https://help.aliyun.com/zh/ecs/user-guide/public-mirroring-overview.md | Which images are public, who maintains each distribution, and edition availability. |
| `os_migration` | https://help.aliyun.com/zh/ecs/user-guide/migrate-the-operating-system-of-an-ecs-instance.md | The authoritative rule for whether a source-and-target pair can migrate in place. |
| `calibrate_os` | https://help.aliyun.com/zh/ecs/user-guide/calibrate-the-operating-system.md | The official flow when the console label and the running system disagree. |
| `known_issues` | https://help.aliyun.com/zh/ecs/known-issues-of-public-images | Documented defects of specific public image versions, including update conflicts. |

## Stages

| Stage | Meaning | What to do |
|---|---|---|
| `SUPPORTED` | In mainstream support: security and defect updates are shipped. | Nothing urgent; keep the version note for software planning. |
| `MAINT` | Maintenance-only or extended window: fixes are limited or paid (long-term service, expanded security maintenance). | Plan the move before the horizon; treat new software requirements as a risk. |
| `ELS` | Extended Life Service phase: only minimal post-end-of-life updates. | Move proactively; expect no new hardware or runtime support. |
| `EOS` | End of support: upstream ships no more updates. | Act now: migrate in place where the compatibility check allows, otherwise replace after a snapshot. |
| `UNKNOWN` | No cached milestone for this family or version. | Report as unverified and give the page; do not guess a date. |

## Per-distribution milestones

### CentOS (`centos_options`)

| Release | Stage | Milestone as cached |
|---|---|---|
| 6 | EOS | 2020-11-30 upstream end of life |
| 7 | EOS | 2024-06-30 upstream end of life |
| 8 | EOS | 2021-12-31 upstream end of life, shifted early |
| Stream 8 | EOS | 2024-05-31 upstream end of life |
| Stream 9 | SUPPORTED | upstream tail around 2027-05-31 (verify) |

There is **no supported in-place upgrade channel from CentOS 7 to CentOS 8**
(support case 0005PRFZTW). Successors in support practice: Anolis OS 8 (RHCK
or ANCK kernel line) or Alibaba Cloud Linux 3, chosen through the console
compatibility check. A runtime ceiling observed on CentOS 7 (for example a
Node.js line that stops at v16) is a consequence of the OS generation, not a
configuration problem; the runtime vendor's matrix decides exact support.

### Ubuntu (`eol_overview`)

| Release | Stage | Milestone as cached |
|---|---|---|
| 14 | EOS | standard end of life 2019; the later maintenance window also closed |
| 16 | MAINT | standard end of life 2021-04; paid expanded security maintenance to 2026-04 |
| 18 | MAINT | standard end of life 2023-05; paid expanded security maintenance to 2028-04 |
| 20 | MAINT | standard end of life 2025-05; paid expanded security maintenance to 2030-04 |
| 22 | SUPPORTED | standard support to 2027-06 |
| 24 | SUPPORTED | standard support to 2029-05 |

Successor: the newest long-term-support release the console offers, planned
before the standard-support horizon.

### Debian (`eol_overview`)

| Release | Stage | Milestone as cached |
|---|---|---|
| 9 | EOS | ended 2022 |
| 10 | MAINT | long-term support window ended 2024; confirm the current status on the page |
| 11 | MAINT | end of life around 2026 (verify) |
| 12 | SUPPORTED | end of life around 2028 (verify) |

Successor: the current stable release the console offers.

### SUSE Linux Enterprise Server (`eol_overview`)

| Release | Stage | Milestone as cached |
|---|---|---|
| 12 | MAINT | general support ended 2024-10; paid long-term service windows per the vendor page |
| 15 | SUPPORTED | per-service-pack vendor dates (verify) |

### Red Hat Enterprise Linux (`eol_overview`)

| Release | Stage | Milestone as cached |
|---|---|---|
| 7 | EOS | standard end of life 2024-06-30 |
| 8 | MAINT | full support ended 2024-05-31; maintenance phase to 2029 |
| 9 | SUPPORTED | to around 2032 (verify) |

Availability note: RHEL public images may be subscription-linked or provided
through the marketplace depending on the region; the console image list is
authoritative for what can actually be selected.

### Rocky Linux (`eol_overview`)

| Release | Stage | Milestone as cached |
|---|---|---|
| 8 | SUPPORTED | supported to 2029-05-31 |
| 9 | SUPPORTED | supported to 2032-06-30 (verify) |

### Anolis OS (`public_images`)

No cached milestone: Anolis OS is a community-maintained distribution and the
image site offers an entry rather than owning the lifecycle (support case
000F4RP6C8). Confirm dates upstream. The migration target used in support
practice for CentOS estates is Anolis OS 8 with either the RHCK or the ANCK
kernel line (support case 000CARGUCA).

### Alibaba Cloud Linux (`acl2_els`)

| Release | Stage | Milestone as cached |
|---|---|---|
| 2 | ELS | entered the Extended Life Service phase; the official page carries the date |
| 3 | SUPPORTED | long-term supported successor |
| 4 | SUPPORTED | newest major; third-party vendor repositories may lag its version numbering (support case 0004PSAU36) |

No ISO form is published for Alibaba Cloud Linux, and the public image site
stopped offering operating-system ISO downloads (support case 000F4RP6C8; the
current site notice is authoritative).

### Windows Server (`eol_overview`)

| Edition | Stage | Milestone as cached |
|---|---|---|
| 2003 | EOS | long past end of support |
| 2008 (incl. R2) | EOS | extended support ended 2020-01-14 |
| 2012 (incl. R2) | EOS | extended support ended 2023-10-10 |
| 2016 | MAINT | mainstream ended 2022-01; extended support to 2027-01-12 |
| 2019 | SUPPORTED | extended support to 2029-01-09 |
| 2022 | SUPPORTED | extended support to 2031-10-14 |
| 2025 | SUPPORTED | vendor dates to be confirmed |

Availability note: some regions do not offer every edition or language
variant, and the console image list is authoritative.

## Reading a lifecycle answer

Component versions are bound to the OS generation, which is why an
"end of support" answer usually explains a software failure:

* IIS ships with the OS: IIS 8.5 requires Windows Server 2012 or later and
  cannot be upgraded on its own (support case 000FLRWPKR).
* Consumer desktop editors may not list Windows Server at all in the vendor
  matrix (support case 00021RT80D).
* A third-party repository may have no line for a newer distribution, so
  downloads fail with a 404 on a path built from the wrong release variable
  (support case 0004PSAU36).
* A target distribution may drop an architecture, so 32-bit packages must be
  handled before migrating (support case 00047SAG0N).

The support matrix of the software that has to run decides the **minimum
acceptable** version; the lifecycle stage decides the **maximum safe** one.
Where the two do not overlap, that is a selection decision for the customer,
not something to force with a configuration change.

## Batch assessment

To inventory many instances at once (which no manual console pass does
efficiently):

```bash
python3 scripts/axes/os_eol_guide/os_eol_guide.py inventory --region-id <region-id> --json
python3 scripts/axes/os_eol_guide/os_eol_guide.py lifecycle --os-text "CentOS 7.9 64 bit" --json
```

`inventory` reads labels only and quotes this note per stage, so the output is
a starting list to verify, not a certificate.

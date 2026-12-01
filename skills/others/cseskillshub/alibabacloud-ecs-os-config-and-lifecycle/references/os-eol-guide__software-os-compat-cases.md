# Known operating-system versus software facts

Version 1.0 - last-verified 2026-09-19

Each case below is a **customer-visible symptom** mapped to the OS-support
fact behind it. Every case carries the resolved support case it came from, so
the claim can be traced, and every case names the document that decides it.
Matching happens on the customer's own words or error text, never on a
guessed root cause.

Machine-readable copy: `COMPAT_CASES` in `scripts/axes/os_eol_guide/_constants.py`; reproduce a
match with:

```bash
python3 scripts/axes/os_eol_guide/os_eol_guide.py compat --text "<the error text>" \
  --os-text "<current operating system>"
```

Third-party support matrices belong to the software vendor. These facts are
cached from the public-image known-issues page and from resolved support
cases: re-confirm the current matrix before quoting any of them as final, and
say so when the customer asks for a version number this skill does not hold.

---

## 1. A container repository returns 404 on a CentOS path

**Trigger text seen by the customer**
`docker-ce ... repo ... 404`, a URL containing `/centos/4/`, or
`docker: command not found` on Alibaba Cloud Linux 4.

**Fact**: Docker CE has no repository line for that distribution release: the
release variable expands to a CentOS repository path such as `/centos/4/`
that does not exist, so every download fails with 404. This is an OS-support
gap, not a misconfiguration, which is why several different installation
methods all fail the same way (support case 0004PSAU36).

**Options to present**
1. Use the native container engine the distribution itself recommends.
2. Move to a release the vendor repository supports, following the
   snapshot-first checklist in `references/os-eol-guide__os-replace-vs-migrate.md`.
3. Ask the software vendor for its supported-distribution list; that list is
   the authority, not this skill.

Installing software is a manual action outside this skill.

---

## 2. The runtime disappeared after an operating-system change

**Trigger text**
`docker: command not found`, `docker.service not found`, or any service that
was running before the change.

**Fact**: a system-disk replacement keeps none of the software installed
inside the guest; every service has to be reinstalled afterwards (support
case 000EAREDJ7, stated in the dialog).

**Options to present**: reinstall on the new OS if that OS is supported there
(see case 1), otherwise reconsider the target. Confirm the OS label first with
`references/os-eol-guide__os-version-facts.md`.

---

## 3. A GPU-backed desktop editor finds no GPU on Windows Server

**Trigger text**
`TCC mode`, the GPU missing from Task Manager, `dxdiag` showing only
`Microsoft Remote Display Adapter`, `Not Supported`, or the product names of
consumer desktop editors (for example Jianying or CapCut) on Windows Server.

**Fact**: consumer desktop editors often do not list Windows Server in the
vendor's supported-systems matrix at all, and separately the driver may remain
in compute (TCC) mode. In the evidenced case, hours went into the driver
direction before the supported-matrix question was even reached, and the
customer's own remark about lost time and a late-night call shows the cost of
that ordering (support case 00021RT80D; the visible dialog covers the driver
installation trail, and the supported-matrix conclusion comes from the case
summary, so treat that conclusion as needing confirmation from the vendor).

**Options to present**
1. Check the software vendor's supported-OS matrix **first**: it is the
   cheapest test and it decides the OS axis.
2. A Windows client operating system, or an application designed for Windows
   Server, is the OS-axis answer.
3. GRID driver installation itself is documented manual work outside this
   skill; the driver question is a separate branch, not evidence about the OS
   matrix. The official page is
   https://help.aliyun.com/zh/egs/install-a-grid-driver-on-a-gpu-accelerated-compute-optimized-windows-instance-or-a-vgpu-accelerated-windows-instance

---

## 4. A newer runtime refuses to install on CentOS 7

**Trigger text**: any "Node.js", "nodejs" or "node" install failure named
together with CentOS 7, or a version ceiling reported by the customer.

**Fact**: CentOS 7 is end of support upstream, and newer runtime lines stop
publishing builds for it; the reported ceiling in the evidenced case was v16
(support case 0005PRFZTW). The ceiling follows from the OS generation.

**Options to present**: there is no supported in-place CentOS 7-to-8 upgrade
channel, so migrate to a maintained target (Anolis OS 8 or Alibaba Cloud
Linux 3) through the console compatibility check, or replace the system disk
after a snapshot. The runtime vendor decides exact supported versions; this
skill does not carry a per-software version matrix.

---

## 5. An IIS version is capped by the operating system

**Trigger text**: "upgrade IIS 8.5", or an IIS version named together with
Windows Server 2008 or 2012.

**Fact**: Internet Information Services ships with the OS. IIS 8.5 requires
Windows Server 2012 or later and cannot be upgraded on its own on an older
server (support case 000FLRWPKR, verified in the dialog, where the customer
also confirmed the plan the next day).

**Options to present**: plan an OS change with the comparison in
`references/os-eol-guide__os-replace-vs-migrate.md`, snapshot first, then redeploy the
workload on the new OS.

---

## 6. .NET Framework 3.5 will not install on Windows Server 2012

**Trigger text**: ".NET Framework 3.5" plus "Windows Server 2012", a failure
through Add Roles and Features, or a report that changing the Group Policy
setting did not help.

**Fact**: this is a documented known issue of public images caused by an
update conflict, not a configuration mistake (support case 000B9RHM2C,
verified in the dialog, where the operator pointed at the known-issues page).

**Manual path only**
1. Verify a usable snapshot exists first.
2. Read the conflicting update list on the known-issues page and remove the
   named updates: at ticket time the page named KB5027141, KB5028872,
   KB5028970 and KB5029915. **The page is the authority**, and the list may
   have changed.
3. Retry, or switch to a compatible image version.

Removing patches changes guest state, so this skill quotes the documented
procedure and never performs it. Where an older image's default update source
lacks the component files entirely, a different image version is the answer,
and one case was resolved by an image change made through the API by the
customer (support case 0007KS0K9F, summary only: the API entry point is not
verified for this skill, so hand over the console path instead).

---

## 7. The console label and the running system disagree

**Trigger text**: the console shows one version while an in-guest release
command prints another, or a doubt that the console version is real.

**Fact, in the order that resolved the evidenced case**: the session usually
connects to a different machine. That is exactly what happened in support case
0008MRRSRY, where the customer had connected elsewhere and closed the case
themself; a screenshot of the actual session settled it in one step.

**Options to present**
1. Confirm the target of the session: hostname and address inside the session,
   compared with the instance being assessed.
2. Compare the cloud label with an in-guest reading (manual command, or the
   gated channel in `references/os-eol-guide__os-version-facts.md`).
3. If they still disagree, follow the official calibration flow:
   https://help.aliyun.com/zh/ecs/user-guide/calibrate-the-operating-system.md

Do not assert that the console is wrong, and do not assert that the customer
is wrong, before step 1.

---

## 8. The 32-bit packages that block a migration

**Trigger text**: "migrate to Alibaba Cloud Linux 3", "Docker or other
software affected by migration", or an architecture error during a migration
pre-check.

**Fact**: a target distribution may not carry 32-bit packages, so an i386
package set installed on the source must be handled before migrating (support
case 00047SAG0N). The pre-check is a list, not an assumption: read the
installed packages first.

**Options to present**: list the installed 32-bit packages (published reading
`linux-i686-packages`), decide per package whether it is needed on the target,
and take the snapshot before any migration attempt.

---

## 9. No ISO to download, and who maintains which image

**Trigger text**: an ISO download failure for Anolis OS, Alibaba Cloud Linux
or AlmaLinux, or a question about which party maintains a distribution.

**Fact**: the public image site stopped offering operating-system ISO
downloads, Alibaba Cloud Linux ships no ISO form, and community distributions
such as Anolis OS or AlmaLinux are upstream-maintained with the image site
offering an entry only (support case 000F4RP6C8; the current site notice is
authoritative).

**Options to present**: use a console or marketplace image rather than hunting
for an ISO, and treat the upstream project as the lifecycle authority for a
community distribution.

---

## How to report a match

State the cause first, then the actionable options, then the document each
claim rests on. Where a fact is not evidenced, say it is unverified and give
the page, rather than supplying a date or a version number.

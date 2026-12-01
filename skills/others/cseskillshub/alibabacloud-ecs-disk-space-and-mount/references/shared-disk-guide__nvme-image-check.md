# Image NVMe check — customer self-check procedure

Covers link 2 of `multi-attach-prerequisites.md`: **the image must carry the NVMe driver and have its NVMe
attribute set to supported**. Without both, a custom image cannot be selected on the purchase page of an
NVMe-based instance type, and an instance already running such an image cannot be moved onto one.

## Why this is a customer self-check and not an automated step

No read-only cloud query available to this skill reports the actual state of an image's guest tree: neither
the kernel configuration nor the initramfs contents behind the NVMe driver can be read from outside the
instance. The cloud-side attribute flag and the in-guest driver are two different facts, and a customer can
have either one without the other. Assuming "the family supports multi-attach, therefore the image works"
is precisely the misjudgement that sent customers in circles at the purchase page in the tickets behind
this skill.

**Execution boundary — mandatory reading before answering.** The commands on this page are **not** on this
skill's approved low-risk read-only command whitelist. The skill therefore **never executes them**, not
even inside the instance, not even after the customer agrees, and not through any remote-execution channel.
The only sanctioned flow is:

1. the agent prints the command and the expected reading;
2. the customer runs it **themselves**, in their own instance;
3. the customer pastes the output back;
4. the agent compares it against the expectations below and states a verdict, or `unverified` if nothing
   was pasted.

If the customer cannot run the commands (no reachable instance, no consent, image not booted anywhere),
record the item as unverified and degrade the report. Do not substitute a guess for a reading.

## Self-check 1 — kernel configuration exposes NVMe support

Run in the instance booted from the image under examination:

```sh
cat /etc/os-release
cat /boot/config-$(uname -r) | grep -i nvme | grep -v "^#"
```

Purpose: confirm the running kernel builds or loads the NVMe block driver. The key line is
`CONFIG_BLK_DEV_NVME`; `CONFIG_NVME_MULTIPATH` matters for shared disks that need multipath handling.

A passing reading, captured from a real ticket (values `m` = module, `y` = built in):

```text
CONFIG_NVME_CORE=m
CONFIG_BLK_DEV_NVME=m
CONFIG_NVME_MULTIPATH=y
```

| Reading | Verdict | What to tell the customer |
|---|---|---|
| `CONFIG_BLK_DEV_NVME=m` or `=y` present | driver supported in this kernel | continue to self-check 2; also confirm the module is in the initramfs via the official adaptation document |
| only `CONFIG_BLK_DEV_NVME=n`, or no such line at all | not supported | the image needs the adaptation steps in the official document; this skill does not perform them |
| no output from the `grep` | inconclusive | the kernel config file may not exist on this distribution; ask which release the instance runs and re-check |

## Self-check 2 — official NVMe compatibility self-check

```sh
sudo acs-plugin-manager --exec --plugin ecs_nvme_config --params --check
```

Purpose: run the published compatibility self-check, which examines driver presence **and** initramfs
inclusion — the part a plain kernel-config grep cannot see. The invocation is read-only (`--check`): it
reports, it does not install. `sudo` appears in the published form of the command because the plugin reads
system files; this skill still does not run it on the customer's behalf.

A passing reading, captured from a real ticket, quoted verbatim including its own spelling:

```text
[SUCCESS] Summary: Your image can Runnig on nvme instance
```

A failing or absent plugin (the tool itself missing, or a non-success summary) means the image has not been
adapted, or the check must be run on the right instance. Report which of the two was observed; do not infer
success from the customer having "installed the driver".

## Self-check 3 — the image attribute

Whether the image is marked NVMe-supported is a cloud-side attribute the customer can see in the ECS
console image list, and it gates the purchase page independently of self-checks 1 and 2. This skill does
not read or set it: no verified read-only query for that flag exists in this skill's action set. Point the
customer at the console image detail page and, when the flag is off, at the official adaptation document:

`https://help.aliyun.com/zh/ecs/adapt-linux-custom-images-to-nvme-based-system-disks`

## What to do when the image fails

Everything below is a **mutating** step the customer performs; this skill describes the sequence and then
re-verifies. It never issues the commands, never generates a script that would apply them, and never runs
them through any execution channel.

1. Back up first: the customer creates a snapshot of the source disk themselves. This skill only reads
   snapshot status afterwards (the `snapshots` mode of `scripts/axes/shared_disk_guide/shared_disk_check.py`, run from the skill
   root) — it never creates one, and it does not treat an absent snapshot as a finding to be fixed
   automatically.
2. The customer follows the official adaptation document to install the driver and produce or update the
   image, including setting its NVMe-supported attribute.
3. The customer re-runs self-checks 1 and 2 on the resulting image and pastes the readings back.
4. The agent re-runs `precheck` and reconciles. Only then is the purchase page or configuration-change page
   expected to offer the image / target family.

## Scope note

The evidence behind this page is entirely Linux (Oracle Linux 7.9 and Debian in the tickets for this tier).
No Windows image case was observed, so no Windows check is documented here; a Windows request is reported
as outside the verified scope of this skill and referred to the official documentation and a support
channel, not answered from assumption.

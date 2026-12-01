# NIC / IP / Route Baseline: Cloud Side vs Guest Side

This module is the judgment baseline for "network card / IP / route
configuration error" diagnosis. It defines (1) what the cloud side proves,
(2) what only the guest OS can prove, (3) how to compare the two, and
(4) manual-fix guidance boundaries. All cited documents are from this
tier's verified help-center search; no other URL may be cited.

## 1. Evidence model: two halves, one boundary

| Half | What it proves | How this skill obtains it |
|---|---|---|
| Cloud side | Which NICs (ENIs) are attached, their MACs, primary/secondary private IPs, vSwitch/VPC, security groups, EIP allocation/binding/status/bandwidth, public IPs, instance status | Read-only `DescribeInstances`, `DescribeInstanceStatus`, `DescribeEipAddresses` via the entry script |
| Guest side | Which IPs are actually configured on interfaces, the routing tables, policy rules, persistent NIC config files, MTU, gateway reachability | ONLY by guiding the customer to run read-only commands inside the instance and paste the outputs back. There is NO cloud API that can read the guest-internal route table or NIC configuration. This skill never executes anything inside the guest. |

The boundary marker: when the cloud side is consistent but guest readings
are missing, the entry script reports `STATUS: DEGRADED` plus the explicit
marker `DEGRADED-NEED-GUEST-READINGS`. Never guess guest state; never
present the cloud baseline as if it proved the guest configuration.

## 2. Guest self-check list (customer-run, read-only, Linux)

The entry script emits these commands with per-instance expected values
filled in from the cloud baseline (`--guest-checks` emits the generic
list offline). Deliver them to the customer verbatim and ask for every
output back:

| # | Command | What to compare |
|---|---|---|
| 1 | `ip -brief addr show` | Every ENI visible (match by MAC); primary + ALL secondary private IPs of the cloud baseline present on the right interface |
| 2 | `ip route show` | Exactly one default route via the PRIMARY NIC's vSwitch gateway; one on-link subnet route per NIC |
| 3 | `ip rule show` | Multi-NIC only: a `from <secondary NIC IP> lookup <table>` rule per secondary NIC |
| 4 | `ip route show table all` | Multi-NIC only: each per-NIC table has a default route via that NIC's OWN gateway |
| 5 | `cat /etc/sysconfig/network-scripts/ifcfg-*` (RHEL family) / `cat /etc/netplan/*.yaml` (Ubuntu) | Static IP/netmask/gateway survive reboot; no leftover DHCP on NICs meant to be static; no boot script rewriting them |
| 6 | `ip -d link show` | Interfaces UP; consistent MTU |
| 7 | `ip neigh show` | Each NIC's gateway has a REACHABLE/STALE entry on that NIC (FAILED => wrong subnet/IP/mask on that NIC) |

Windows guests are outside the automated baseline (the documented command
forms above are Linux-only): identify `OSType=windows`, deliver manual
inspection guidance, and cite the verified document on remote-vs-local command
differences (see `handoff-matrix.md`). Never execute anything inside any
guest.

## 3. Diff-judgment rules (after the customer pastes readings back)

Apply in order; each mismatch is a configuration error of this tier:

1. **Cloud has it, guest lacks it** -- a secondary private IP (or a whole
   ENI) present in the cloud baseline is missing from `ip addr` output:
   the IP was assigned in the console/API but never configured inside the
   OS (or the config was lost after reboot because the persistent config
   file was never updated). This is the highest-frequency form.
2. **Guest has it, cloud lacks it** -- an IP configured inside the guest
   that no ENI carries on the cloud side: traffic with that source IP will
   be dropped by the VPC as spoofed; the cloud-side assignment is missing.
3. **Default route wrong or duplicated** -- no default route, or the
   default route points at a secondary NIC's gateway: return traffic takes
   an asymmetric path and connections fail or hang.
4. **Policy routing missing on multi-NIC** -- without per-NIC rules/tables,
   replies from secondary-NIC IPs leave through the primary NIC and are
   dropped. The official baseline for the correct per-NIC rule/table layout
   is the policy-routing document cited in section 5.
5. **Netmask/gateway mismatch** -- guest IP configured with a mask or
   gateway outside the vSwitch CIDR: `ip neigh` shows FAILED for the
   gateway.
6. **Persistent-config drift** -- runtime config correct but ifcfg/netplan
   wrong: works until the next reboot. Also check user-data/cloud-init
   scripts that rewrite network files at boot (see `handoff-matrix.md`).
7. **Everything matches** -- the NIC/IP/route configuration is NOT the
   root cause. Hand off the adjacent symptom (security group, PMTUD,
   instance state, disk) per `handoff-matrix.md`; do not keep digging
   inside this tier.

## 4. Manual-fix guidance boundary (human-only actions)

When a mismatch is confirmed, this skill OUTPUTS the fix as manual steps +
risk notes; it never performs or scripts any change:

- Cloud-side changes (assign/unassign secondary private IP, attach/detach
  ENI, associate/unassociate EIP, change bandwidth): console entries only
  (ECS console -> Instance -> Network / ENI page; VPC console -> Elastic IP
  Addresses), with the impact stated (brief traffic interruption possible
  when rebinding; wrong-order operations can strand connections).
- Guest-side changes (adding an IP, fixing a route, editing ifcfg/netplan,
  restarting the network service): describe WHAT must end up true (the
  expected state table from the script output) and point to the official
  policy-routing document for the exact standard configuration; warn that
  a wrong route edit can cut remote access, and recommend keeping a
  console/VNC session open while changing routes.
- Never output a mutating cloud API call, not even "for the user to run
  manually"; never offer to execute guest commands.

## 5. Background knowledge and verified documents

- **Policy routing for multiple NICs (core baseline for rules 3/4)**:
  <https://help.aliyun.com/zh/ecs/user-guide/configure-nic-routing.md>
- **ENI retention and reuse** -- background for "an IP looks lost / still
  around" confusion after instance release/recreate: retained ENIs keep
  their IPs and can be re-attached; a released-and-recreated instance does
  NOT automatically get the old private IPs back:
  <https://help.aliyun.com/zh/ecs/user-guide/eni-retention-and-reuse.md>
- **Instance/network binding basics** (what the cloud side means by NIC,
  vSwitch, security group binding):
  <https://help.aliyun.com/zh/ecs/user-guide/overview-52.md>
- **Initial network configuration at purchase time** (VPC / vSwitch /
  public IP choices -- where original misconfigurations come from):
  <https://help.aliyun.com/zh/ecs/user-guide/a-picture-is-to-teach-you-how-to-buy-cloud-server-ecs.md>
- **Boot-script rewrites of network config** (user-data / custom
  initialization):
  <https://help.aliyun.com/zh/ecs/user-guide/customize-the-initialization-configuration-for-an-instance.md>

Documented gaps (verified search did NOT return them; never fabricate
URLs for these): VPC route-table configuration docs, EIP bind/unbind
operation docs, secondary-private-IP configuration docs. Point customers
to the console entries and the documents above instead.

## 6. Special forms that invalidate the standard baseline

- **DPDK / VFIO takeover**: when a user-space driver stack owns the NIC,
  normal guest commands cannot see it at all. Recognition signal: the
  customer mentions DPDK/user-space networking, or `ip addr` shows no NIC
  while the cloud baseline has one. Cite
  <https://help.aliyun.com/zh/ecs/user-guide/replace-uio-drivers-with-vfio-drivers.md>
  and lower confidence; do not judge "guest lacks IP" from invisible NICs.
- **Bare-metal / SCC / HPC / GPU families**: networking may deviate from
  the standard ENI model. The entry script flags these families
  (`SPECIAL_INSTANCE_FAMILY` finding). Cite the sccgn / enhanced-family
  documents listed in `handoff-matrix.md`.

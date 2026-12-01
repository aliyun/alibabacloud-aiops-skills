# Guest-side read-only self-check checklist

The cloud API cannot see the inside of the operating system. Effective IPv6
addresses, the kernel IPv6 switch, the routing tables, the listening sockets and
the packet filter are guest-side facts, and they are the half of this diagnosis
that no query action can supply.

**Who runs these commands: the customer, in a session they open themselves**
(for example through the console workbench or their own SSH client). This skill
does not log into the instance and does not execute anything inside it. Hand the
list over, ask for the output to be pasted back, then re-run the diagnosis with
`--guest-evidence-file`.

Every command below is a pure read. None of them changes an address, a route, a
sysctl value, a service state or a filter rule. Commands that would change
something are listed at the bottom and are explicitly out of scope.

## The checklist

### 1. Interface inventory seen by the OS

```
ip -o link show
```

Shows the interfaces the OS actually sees, with their state. Compare the count
against the network interfaces the cloud side describes (layer L2 of the report).

Look for: an extra interface (often `eth1`, `ens5`, or a name with a PCI suffix)
that exists but is `DOWN` or carries no address - the auxiliary interface is
attached on the cloud side and not configured in the guest.

### 2. IPv6 addresses per interface

```
ip -6 addr show
```

Shows every IPv6 address together with its scope.

Look for: a `scope global` (or `scope global dynamic`) address matching the
console value. Only `scope link` entries beginning with `fe80::` means the OS has
no usable address, even when the console shows an allocation.

### 3. Kernel IPv6 address table (compact cross-check)

```
cat /proc/net/if_inet6
```

Shows the same fact in the kernel's own table: address, interface index, prefix
length, scope, flags, interface name, one line per address.

Look for: lines whose address begins with `fe80` are link scope; a routable
address appears with global scope. Use it to confirm the `ip` output when the
paste is long or truncated.

### 4. Is the kernel IPv6 stack switched off?

```
grep -H . /proc/sys/net/ipv6/conf/*/disable_ipv6
```

Shows the value labelled by scope: `all` (the global switch), `default` (what new
interfaces inherit) and one entry per interface.

Look for: a value of `1` means disabled for that scope, which alone makes every
console-side allocation invisible inside the OS. `0` means enabled. This is a read
of the value only - correcting it is a separate, human-executed step.

### 5. IPv6 routes and policy routing

```
ip -6 route show table all
```

Shows the IPv6 routing and policy-routing tables.

Look for: a default route (the line begins with `default`) plus an on-link route
for the allocated prefix on the expected interface. No default route means no IPv6
path out of the instance, whatever the address looks like.

### 6. IPv4 routes and every policy table (multi-NIC cases)

```
ip route show table all
```

Shows IPv4 routes together with every policy-routing table, which is where
multi-interface source-address and return-path problems become visible.

Look for: per-interface tables and rules that cover only one interface. On a
multi-NIC instance asymmetric paths are the usual cause of "reachable from one
card, silent on the other".

### 7. What is listening, and on which address family

```
ss -lntp
```

Shows listening ports and the address they are bound to; resolving process names
needs root.

Look for: a service bound to an IPv4 address only has no IPv6 listener at all, so
an IPv6 test against it fails regardless of network configuration. An IPv6
listener is recognisable by the bracketed address form.

### 8. IPv6 packet filter

```
ip6tables -S
```

Shows the rules that apply to IPv6 only, as a list; read-only, needs root.

Look for: a `DROP` or `REJECT` rule covering the tested port or address range -
including a rule that rejects ICMPv6, which breaks `ping6` while every other path
is healthy. An IPv4 firewall state says nothing about IPv6.

### 9. Packet filter on nftables-managed systems

```
nft list ruleset
```

Shows the ruleset where the system is managed by nftables instead of the legacy
interface above; read-only, needs root.

Look for: a drop policy in the IPv6 family chain. Skip this one when the output of
check 8 already explains the symptom.

### 10. Is the extra interface even managed?

```
nmcli -t -f DEVICE,TYPE,STATE device status
```

Shows whether NetworkManager manages each device and whether it holds an active
connection profile. On images using systemd-networkd the equivalent read is:

```
networkctl status
```

Look for: a device reported as unmanaged or unavailable - the address will never
arrive inside the OS in that state, which is a different root cause from a wrong
configuration.

## What a useful paste looks like

The shape below is an illustrative sample, so that the expected format is clear.
It is not a claim about any real instance.

```
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc fq_codel state UP
    inet6 2408:8000:1234:5678::2/64 scope global dynamic
    inet6 fe80::216:3eff:fe12:3456/64 scope link
3: eth1: <BROADCAST,MULTICAST> mtu 1500 qdisc fq_codel state DOWN
/proc/sys/net/ipv6/conf/all/disable_ipv6:0
/proc/sys/net/ipv6/conf/eth0/disable_ipv6:0
default via fe80::abcd dev eth0 metric 1024 pref medium
LISTEN 0 128 [::]:22 [::]:* users:(("sshd",pid=812,fd=3))
-A INPUT -p icmpv6 -j REJECT
```

The parser in `scripts/axes/ipv6_multi_eni_config/ipv6_eni_diagnosis.py` reads these forms
deterministically: numbered link lines, `inet6 .../len scope ...` lines, labelled
`disable_ipv6` values, default-route lines (an IPv4 next hop is never counted as
an IPv6 route), bracketed listener lines and filter lines carrying a drop or
reject action. Anything it cannot recognise is reported as missing from the paste
rather than as healthy, so keep the command prompts or the raw output intact and
avoid reformatting.

## Feeding the paste back

```
python3 scripts/axes/ipv6_multi_eni_config/ipv6_eni_diagnosis.py --region-id <region> --instance-id <id> --guest-evidence-file guest-output.txt
```

Save the pasted text to a file first. The script opens it read-only and parses
it; it does not execute any part of it.

## Not part of this checklist

These are the commands customers sometimes reach for next, and each one is a
write. They are listed so it is clear they are out of scope, not as a suggestion:
editing an interface configuration file, `sysctl -w`, restarting a network
service, `ip addr add` or `ip -6 addr add`, `ip route add` or `ip rule add`,
`systemctl`, and `reboot`. If the diagnosis points at one of them, the report
gives the human-executed procedure with its risk statement instead, and the
decision to apply it stays with the customer.

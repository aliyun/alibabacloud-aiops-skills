# Read-only guest commands

Some links in the chain cannot be answered by any cloud API: what a guest
listens on, what its firewall accepts, what its routing table says, and whether
IPv4 forwarding is on. This file is the **complete whitelist** of commands the
skill may put in front of a customer, together with the refusal rule.

## Who runs them

**The customer does.** This build executes nothing inside any instance. It
prints the command, the customer runs it (Workbench, SSH or RDP), and pastes
the output back into the conversation. The skill then reasons over that pasted
text and quotes it verbatim in the report.

The one command the skill runs itself is a read-only cloud query for
**history**: `ecs:DescribeInvocations` returns what an earlier, already
authorized run left behind. That is a listing, not an execution, and it is how
previously collected guest readings get reused instead of asked for twice.

## Notice that must accompany every printed command

Reproduced from the script (`GUEST_COMMANDS_NOTICE` in
`scripts/axes/nat_snat_port_mapping/_constants.py`), so the document and the output cannot drift:

> NOTICE BEFORE ANY GUEST COMMAND: this skill build executes nothing inside
> your instance. Every command listed below is read-only: it only lists current
> network state, writes no files and changes no configuration, and is safe to
> repeat. Run them yourself (Workbench / SSH / RDP) and paste the output back.
> If a future build ever dispatches commands through a remote-execution
> channel, it MUST first show the exact command, its scope, its read-only
> nature and its reversibility, and obtain your explicit confirmation;
> confirmation is valid for that single command only, and any command outside
> this whitelist MUST be refused.

## Confirmation gate (binding for any execution path)

If a remote-execution channel is ever added, these rules are mandatory and are
not satisfied by a general "go ahead" earlier in the conversation:

1. **Tell first.** Output the command verbatim, the instance it would run on,
   what it reads, and confirm it is read-only and repeatable.
2. **Then ask.** Proceed only after the customer explicitly confirms *that*
   command. One confirmation covers one command -- a second command needs a
   second confirmation.
3. **One at a time.** A single command per dispatch; never batch the whitelist.
4. **Never widen.** If a command is refused or fails, do not rephrase it, do
   not chain it to an accepted command, do not add a redirect or a pipe to
   make it "work". Report the gap and continue with the customer pasting the
   output instead.

## Linux whitelist

| Command | What it settles |
|---|---|
| `ss -tlnp` | which TCP ports listen, and which process owns them (does the DNAT target really listen) |
| `netstat -tlnp` | the same on older images without `ss` |
| `ip addr show` | the addresses actually configured on the guest, to compare with the internal address of the mapping |
| `ip route show` | the guest routing table, including the default route an egress packet needs |
| `sysctl net.ipv4.ip_forward` | read-only lookup of the IPv4 forwarding switch (self-managed NAT) |
| `iptables -L -n -v` | read-only listing of filter rules (the guest firewall) |
| `iptables -t nat -L POSTROUTING -n` | read-only listing of masquerade / SNAT rules (self-managed NAT) |
| `nft list ruleset` | read-only listing of nftables rules |

## Windows whitelist

| Command | What it settles |
|---|---|
| `Get-NetTCPConnection -State Listen` | listening TCP ports (DNAT target check) |
| `Get-NetIPConfiguration` | addresses and gateways |
| `Get-NetRoute -DestinationPrefix '0.0.0.0/0'` | the default route |
| `Get-NetFirewallProfile` | whether each firewall profile is on |

Windows output formats differ from their Linux counterparts, so a conclusion
that rests on pasted Windows output is reported with reduced confidence and
with the pasted text quoted as-is.

## What is never on this list

Anything that writes, removes, changes state or restarts something. The gate
rejects a command that contains any of these fragments (mirrored exactly by
`GUEST_COMMAND_SIDE_EFFECT_TOKENS` in `scripts/axes/nat_snat_port_mapping/_constants.py`):

`rm `, `rm -`, `mv `, `dd `, `truncate`, `mkfs`, `fdisk`, `parted`, `mount`,
`umount`, `kill`, `reboot`, `shutdown`, `systemctl`, `service `, `sysctl -w`,
`iptables -A`, `iptables -I`, `iptables -D`, `iptables -F`, `iptables -X`,
`iptables -P`, `iptables -Z`, `nft add`, `nft delete`, `nft flush`,
`firewall-cmd --add`, `firewall-cmd --remove`, `sed -i`, `tee `, `>`, `>>`,
`&&`, `||`, `;`, `set-net`, `new-net`, `remove-net`, `enable-net`,
`disable-net`.

Two independent conditions must both hold for a command to be accepted: it
matches one entry of the whitelist above exactly (whitespace collapsed, case
ignored), **and** it carries none of those fragments. Chaining or redirecting
an otherwise harmless command makes it unacceptable: `ss -tlnp > /tmp/x` is
refused because `>` is a write, and `ip route show && iptables -F` is refused
because it chains a flush.

Check any proposal with the gate instead of judging it by eye:

```bash
python3 scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py --check-command "ss -tlnp"
python3 scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py --check-command "sysctl -w net.ipv4.ip_forward=1"
```

The first answers `ACCEPTED`, the second `REFUSED` with the fragment that made
it unsafe. A refused command stays refused: tell the customer why and ask
which read-only observation was actually wanted.

## Keeping the list honest

The table above, `GUEST_COMMANDS` and `GUEST_COMMAND_SIDE_EFFECT_TOKENS` are
one fact in three places. Adding a command means adding it here **and** in
`GUEST_COMMANDS`, with the read-only test written down; anything needing a
state change does not become a whitelist entry, it becomes a guided manual step
in [troubleshooting-flow.md](troubleshooting-flow.md).

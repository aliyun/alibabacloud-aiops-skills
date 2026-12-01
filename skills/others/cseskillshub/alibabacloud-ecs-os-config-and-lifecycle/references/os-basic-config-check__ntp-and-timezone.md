# Time, timezone and NTP

Second axis of this tier. Two questions are answered here and nothing else:

1. Does the guest clock agree with a reachable time source, and if not, which layer is responsible?
2. What timezone does the guest report, and is that the reading the customer is complaining about?

Setting a clock, a timezone, or a time service is never done by this skill. Every remediation below
is a procedure the customer runs. The constants that back this file live in
`../scripts/_constants.py` (`NTP_HOST_FAMILIES`, `NTP_PORT`, `TIME_OFFSET_REPORT_SECONDS`,
`EXPECTED_TIMEZONE_CN`, `TIME_IMPLEMENTATIONS`, `TIME_SIGNAL_PATTERNS`).

## Time sources

| family | host pattern | when it applies | what the skill does with it |
|---|---|---|---|
| internal | `ntp*.cloud.aliyuncs.com` | Instance with access to the Alibaba Cloud internal network; no public traffic needed | Recognised as internal; a failure here is not a public-network problem and must not be sold as one |
| public | `ntp*.aliyun.com` | Instance that reaches the public internet | Recognised as public |
| pool | `pool.ntp.org` | Upstream default on some images, and what a hand-written configuration often names | Recognised as third party; reachability of the far end is not ours to judge |

Port and protocol: NTP is **UDP port 123**. This is not TCP, so a security group rule written as
`TCP 123` proves nothing, and a successful TCP handshake on 123 would not mean time sync works.

Name resolution is a separate dependency on **UDP port 53**. The single most common misreading in
this axis is a customer who opened or tested UDP 123 while the configured server name never resolved
at all. Order matters: resolve first, then probe.

The exact page that lists the server host names is referenced inside ticket dialogue but was **not**
confirmed by this round's documentation search, so it is kept in `DOC_LINKS_UNVERIFIED` and the
report prints it as "verify before quoting". The skill does not enumerate individual numbered hosts.

## The four implementations, and why the wrong command looks like a broken clock

`timedatectl` is a front end, not a daemon. Which control verbs it accepts depends on which
synchroniser the image actually installed.

| implementation | where it is typical | control command that belongs to it | what this skill reads |
|---|---|---|---|
| chronyd | Most current Linux images | `chronyc`, and `timedatectl` as a front end | `chronyc sources`, `chronyc tracking`, the configuration file, service state |
| ntpd | Older images, self-managed boxes | `ntpq` | `ntpq -p` |
| systemd-timesyncd | Minimal and some Debian style images | `timedatectl set-ntp`, `timedatectl show-timesync` | Service state only; nothing is ever set |
| W32Time | Windows | `w32tm /query` | `w32tm /query /status`, `/peers`, service state |

**`NTP not supported` means the implementation mismatch, not a broken clock.** It appears when a
`timedatectl set-ntp` style command is run on an image whose synchroniser is chrony: chrony is
already doing the job, so the front end refuses the switch. The correct answer is to keep using
chrony and look at its own readings. Treating the message as a fault is how these tickets get long.

A customer may also have chrony installed *and* running while `timedatectl` still reports the
synchroniser as unavailable, or the reverse. Both readings are captured, and the report names the
implementation it saw rather than assuming one.

## Readings and how each one is read

| command id | line | reading that decides something |
|---|---|---|
| `clock-now` | `date` | Clock as the guest sees it, and the timezone abbreviation. Copied verbatim into the report. |
| `timedate-status` | `timedatectl status` | `Local time`, `Time zone`, `System clock synchronized`, `NTP service` / `Network time on`. One reading that usually splits "not configured" from "configured and not reaching a server". |
| `chrony-sources` | `chronyc sources` | Whether any source was selected. The report claims exactly one thing from this table: a line starting with `*` means chrony selected that source; no such line means it did not. The full legend is chrony's own documentation, so it is not paraphrased here. |
| `chrony-tracking` | `chronyc tracking` | `System time` and `Last offset`, in seconds. Compared with `TIME_OFFSET_REPORT_SECONDS` (1.0). |
| `chrony-conf` | `cat /etc/chrony.conf` | Which servers are configured, and whether they are the internal family. |
| `chrony-conf-debian` | `cat /etc/chrony/chrony.conf` | Same, Debian and Ubuntu packaging. |
| `ntp-peers` | `ntpq -p` | Peer table on images that ship ntpd. |
| `service-active-chronyd` | `systemctl is-active chronyd` | `active` or not. `is-active` only: starting and stopping are refused. |
| `service-active-timesyncd` | `systemctl is-active systemd-timesyncd` | Whether the systemd synchroniser is the running one. |
| `listen-udp-123` | listener table on port 123 | Relevant only if this instance is itself a time server for other machines. A plain client needs no listener, so this reading never decides a client case on its own. |
| `ntp-query` | `ntpdate -q <host>` | Query-only check against one server: it reports the offset and changes nothing. |
| `resolve-host` | resolution of the configured server name | Runs before any port reasoning. |
| `win-clock`, `win-timezone` | `Get-Date`, `Get-TimeZone` | Windows clock and configured timezone identifier. |
| `win-w32tm-status` | `w32tm /query /status` | `Source`, `Stratum`, `Last Sync Time`. |
| `win-w32tm-peers` | `w32tm /query /peers` | Configured upstream peers. |
| `win-service-w32time` | `Get-Service -Name W32Time` | Service state. |

`ntpdate` is the trap in this list. **`ntpdate -q` is a query; `ntpdate <host>` without `-q` sets the
clock**, and on a synchronised machine that is an abrupt jump that can disturb running work. The
refusal patterns allow only the `-q` form, and the whitelist contains only the `-q` form. For the
same reason `date -s`, `timedatectl set-time`, `timedatectl set-timezone`, `timedatectl set-ntp`,
`hwclock`, `chronyc makestep`, and `w32tm /config` or `/resync` are refused: they write.

## Windows

A self-created or IDC-imported image commonly arrives with no configured time source at all, so the
symptom is "the clock drifts" and the reading is a source of `Local CMOS Clock` with a low stratum.
That is a configuration gap in the image, and the fix is the customer applying the peer configuration
procedure; this skill reports the source, stratum and last successful sync and stops there.

On a Windows instance whose source is an external server but whose last successful sync is old, the
order of checking is the same as on Linux: name resolution, then the outbound path, then the
service. The in-guest Windows firewall state is not readable through this skill's whitelist, so a
suspected local filter is stated as a missing reading and handed to the customer to check.

## Interpretation

| observed combination | class | who owns the fix | what the report says |
|---|---|---|---|
| Server name does not resolve | CONFIG | customer, guest side | Resolution is the failing layer; the time server and the security groups are not yet implicated |
| Resolves, chrony has no selected source, configured servers are the internal family | CLOUD-GATE candidate | customer console check | UDP 123 egress and the attached groups are what remain; the skill lists the attached group ids and cannot read rule contents |
| Resolves, `ntpdate -q` answers with a sane offset, but the clock is still wrong | CONFIG | customer, guest side | The path works and the guest is not applying it: which daemon runs, and whether it is enabled after reboot |
| Offset above 1.0 s with configuration, listener and probes all normal | UNDETERMINED | human | Below-guest cause; `STATUS` is reported as `DEGRADED` and the case is escalated with the readings attached |
| `NTP not supported` in the pasted output | CONFIG | this skill, wording | Implementation mismatch; hand the customer the procedure that matches the synchroniser actually present |
| Timezone reads UTC or `Etc/UTC` while the customer expects mainland time | CONFIG | customer | Naming the reading, then the customer-run procedure; the skill never sets it |
| Windows source `Local CMOS Clock`, low stratum | CONFIG | customer | Image shipped without a configured source; peer configuration procedure |

`EXPECTED_TIMEZONE_CN` (`Asia/Shanghai`) is the expectation implied by these tickets, used only to
decide whether "timezone looks wrong" is a real finding. The reading is reported either way.

## Escalation without evidence

Two complaints in this axis cannot be settled from the readings available here, and the report says
so instead of guessing:

- "The timezone changed by itself." Origin needs an audit history this skill does not read. Record
  the current reading, state that the origin is unverified, and escalate for manual review.
- "The clock jumped once and came back." A jump is a different investigation from drift. The help
  topic for time jump drills is in the confirmed link list; its body was not captured in this round,
  so the link is passed on and the skill does not restate steps it has not read.

## What this skill never does on this axis

Sets or steps a clock; enables or disables a synchroniser; starts, stops, restarts or enables a
service; edits a chrony or ntp configuration file; runs `hwclock`; changes a timezone; adds or
removes a security group rule; installs a package. Each of those is refused with the manual
procedure given in its place, and the refusal is recorded in the report.

## Documentation

Confirmed by this round's help search, title level only; the bodies were not captured, so the skill
links them and does not paraphrase them:

- Time jump drills: `https://help.aliyun.com/zh/ecs/user-guide/system-time-jump-drills.md`
- Security group guide, for the customer-side rule check:
  `https://help.aliyun.com/zh/ecs/user-guide/5-minute-guide-to-security-groups-secure-and-precise-network-access-control.md`
- Regions and zones, used to settle a location claim:
  `https://help.aliyun.com/zh/ecs/user-guide/regions-and-zones.md`

Referenced in ticket dialogue, **not** confirmed this round, printed with "verify before quoting":

- `https://help.aliyun.com/zh/ecs/user-guide/alibaba-cloud-ntp-server/`

## Open points, to be filled by a human before they are quoted

- The numbered internal and public server host names, and which of them is currently recommended.
- Whether an image's default server list is the internal family per region, per image family, or per
  generation; nothing in this tier evidences it.
- Hardware clock behaviour and the RTC policy of each image family.
- Whether the documented time jump drills cover the mainland default timezone expectation stated in
  these tickets.

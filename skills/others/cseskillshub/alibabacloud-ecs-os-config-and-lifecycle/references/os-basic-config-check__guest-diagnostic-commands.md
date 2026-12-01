# In-guest diagnostic commands

The guest is the only place where the two axes of this tier can be measured: no cloud API reports
which repository an image really uses, what the clock reads, or which time service is installed.
That is why this skill can run commands inside an instance at all, and why the set is a closed
whitelist.

Rules that never bend:

1. One command per confirmation. The agent shows the exact line, the instances, the effect, and
   whether the command talks to a host outside the instance. Only then does it pass
   `--allow-guest-cmd <id>`, one token per command.
2. One line, no chaining. No semicolons, pipes, redirection or command substitution: the composed
   line is matched against the refusal patterns in `../scripts/_constants.py` before delivery, so a
   parameter value can never turn a whitelisted program into a writer.
3. Anything not in this file is refused, including a direct request from the customer. The answer is
   the manual procedure, not an execution.
4. A refusal is not an error to hide. The report states what was refused and why.

## Class A: query calls, no confirmation needed

`DescribeInstances`, `DescribeInstanceStatus`, `DescribeAvailableResource`, `DescribeInvocations`,
and the identity pre-check. See `ram-policies.md`.

## Class B: in-guest configuration readings

### Distribution identity, axis `repo`

| id | command | external | what the reading decides |
|---|---|---|---|
| `os-release` | `cat /etc/os-release` | no | Distribution and version: end-of-life status and repository generation. |
| `architecture` | `uname -m` | no | Whether a repository path architecture can match the machine. |
| `kernel-version` | `uname -r` | no | Correlates a boot failure handoff; never interpreted here. |

### Repository state, axis `repo`

| id | command | external | what the reading decides |
|---|---|---|---|
| `repolist-yum` | `yum repolist -v` | yes | The repository ids and baseurl values in force. This is the reading that settles "which source does this machine use". It contacts the repositories, so it can be slow. |
| `repolist-dnf` | `dnf repolist -v` | yes | Same, on dnf images. |
| `repo-dir` | `ls /etc/yum.repos.d` | no | Which definition files exist before one is opened. |
| `repo-file` | `cat /etc/yum.repos.d/%PARAM%` | no | baseurl, metalink or mirrorlist of one file; `%PARAM%` is a name from `repo-dir`. |
| `apt-sources-list` | `cat /etc/apt/sources.list` | no | Effective Debian or Ubuntu source lines. |
| `apt-sources-dir` | `ls /etc/apt/sources.list.d` | no | Additional definition files. |
| `apt-source-file` | `cat /etc/apt/sources.list.d/%PARAM%` | no | One additional file. |
| `apt-policy` | `apt-cache policy` | no | Which URIs apt consults, at what priority. |
| `apt-config-dump` | `apt-config dump` | no | Configured host, proxy and directory values. |
| `apt-hold-state` | `apt-mark showhold` | no | A pinned package is an image default, not an outage. |
| `rpm-provider-yum` | `rpm -q --whatprovides yum` | no | Whether the package manager itself is intact after a change. |
| `resolver-config` | `cat /etc/resolv.conf` | no | Names the resolver that produced a resolution failure. |

### Reachability, axis `repo` and `time`

These send real traffic out of the instance. The confirmation text says so explicitly, because an
outside host may answer slowly, and the attempt itself is visible to that host.

| id | command | external | what the reading decides |
|---|---|---|---|
| `resolve-host` | `getent hosts %PARAM%` | yes | Layer 1. An empty answer separates a dead domain from a live one. |
| `http-probe` | `curl -sS -o /dev/null -w '%{http_code} %{time_total}' %PARAM%` | yes | Layers 2 to 4 as one number: 000 means no answer, 404 means the host answers and the path does not exist, 403, 429 and 503 mean a decision by the far end, and a slow 2xx means a path problem. |
| `http-probe-verbose` | `curl -v --max-time 15 %PARAM%` | yes | Which stage stops: resolution, connect, TLS, or response. |

### Local filter and listeners, axis `repo` and `time`

| id | command | external | what the reading decides |
|---|---|---|---|
| `firewall-iptables` | `iptables -L -n` | no | Explicit reject or drop rules inside the guest, a layer separate from the cloud security group. |
| `firewall-ufw` | `ufw status` | no | Ubuntu front-end state; `Status: inactive` is a normal answer that clears this layer. |
| `firewall-nft` | `nft list ruleset` | no | The rule set when nftables is the back end. |
| `listen-udp-123` | `ss -ulpn` | no | Whether anything listens on UDP 123, which matters only if the instance is the server. |

### Time and timezone, axis `time`

| id | command | external | what the reading decides |
|---|---|---|---|
| `clock-now` | `date` | no | The clock and timezone as the guest sees them. |
| `timedate-status` | `timedatectl status` | no | Synchronisation state, capability and timezone together; the status form only. |
| `chrony-sources` | `chronyc sources` | no | Which configured servers answered and which is selected. |
| `chrony-tracking` | `chronyc tracking` | no | The current offset and the reference in use. |
| `chrony-conf` | `cat /etc/chrony.conf` | no | The configured server list, `iburst` and poll bounds. |
| `chrony-conf-debian` | `cat /etc/chrony/chrony.conf` | no | The same, on Debian and Ubuntu packaging. |
| `ntp-peers` | `ntpq -p` | no | The peer table when the image ships ntpd rather than chrony. |
| `ntp-query` | `ntpdate -q %PARAM%` | yes | A query-only offset test. The `-q` flag is part of the whitelist entry and is never dropped: without it the same program sets the clock. |
| `service-active-chronyd` | `systemctl is-active chronyd` | no | Daemon state, with no start or stop involved. |
| `service-active-timesyncd` | `systemctl is-active systemd-timesyncd` | no | State of the implementation that owns the `set-ntp` control. |
| `service-enabled-chronyd` | `systemctl is-enabled chronyd` | no | Whether chrony returns after a reboot. |

### Windows, axis `time`

| id | command | external | what the reading decides |
|---|---|---|---|
| `win-clock` | `Get-Date` | no | The clock as the instance sees it. |
| `win-timezone` | `Get-TimeZone` | no | Configured timezone identifier and base offset. |
| `win-w32tm-status` | `w32tm /query /status` | no | Time source, stratum and last successful sync. The `/query` form only. |
| `win-w32tm-peers` | `w32tm /query /peers` | no | Configured upstream peers. |
| `win-service-w32time` | `Get-Service -Name W32Time` | no | Service state. |

Windows has no equivalent of the Linux `timedatectl` single answer, and its offset semantics come
from `w32tm`. Conclusions drawn on Windows are reported with `confidence medium` unless two
independent readings agree.

## Class D: refused, always

The customer may ask for any of these; the skill answers with the procedure and the console entry
point instead. The refusal list is enforced in code, not by good intentions.

| Requested change | Why refused | What the skill gives instead |
|---|---|---|
| `date -s`, `timedatectl set-time`, `hwclock`, `w32tm /config`, `chronyc makestep` | Sets the clock, which moves logs, certificates and business timestamps | The reading of the current offset, the matching command for the implementation actually installed, and the warning to snapshot first |
| `timedatectl set-ntp`, `systemctl start`, `stop`, `restart`, `enable` | Changes service state | Which implementation exists and what its state is, so the customer changes the right one |
| Editing or replacing repository files, `apt add-repository`, `yum` or `dnf` `install`, `update`, `upgrade`, `makecache` | Installs or replaces software, or rewrites configuration | The pointer to the software-repositories help topic and the exact line the customer needs |
| `apt-mark unhold` | Removes an image protection on a platform component | The hold list, and the note that unpinning is a customer decision |
| `ntpdate <server>` without `-q` | The same program, used without the flag, sets the clock | The query-only form |
| Any security group rule change | A network write, outside this skill's granted set | The attached group ids, what must be reachable, and the security group guide |
| Deleting files, redirection into an existing file, truncation, formatting, partitioning | Irreversible | Nothing: out of scope, and a snapshot decision belongs to the customer |
| Starting, stopping or rebooting an instance | Lifecycle change | The observation that a stopped instance cannot answer, and the console entry point |
| `tcpdump` or any capture | Bulk traffic collection leaves the inspection model of this skill | A handoff to the deeper operating system skill |

## Confirmation text template

Shown before every class B command, verbatim:

```
I would run this single command on <instance ids> in <region>:

  <command line>

It is information only: it writes nothing, changes no configuration, and can be repeated.
<when external> It sends requests from the instance to <target>, which is outside the instance
and may answer slowly or not at all from a mainland region.
It answers: <purpose>.
Confirm and I will run this one command. Other commands each need their own confirmation.
```

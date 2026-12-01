# Software repository baselines

Facts for axis `repo`. The skill compares a captured reading against this page; it never asserts a
repository location that it has not read from the instance.

## The three places a repository can point

| Host pattern | Name | Property | How to treat it |
|---|---|---|---|
| `mirrors.cloud.aliyuncs.com` | Alibaba Cloud internal mirror | Reached over the internal network of the region; it is the address an Alibaba Cloud published image is expected to carry | Normal for an instance in a region. A name resolution failure here is a resolver or gateway question, not a far-end question |
| `mirrors.aliyun.com` | Alibaba Cloud public mirror | Reached over the public internet, from inside or outside the region | Legitimate, but it needs public egress and can be affected by an outbound rule |
| `mirrors.aliyuncs.com` | legacy public form | Older configuration text still carries it | Treat as public, and mention the current host name |
| `mirrorlist.centos.org`, `mirrors.fedoraproject.org`, `vault.centos.org`, `deb.debian.org`, `archive.debian.org`, `archive.ubuntu.com`, `security.ubuntu.com`, `ppa.launchpad.net`, `download.rockylinux.org`, `dl.fedoraproject.org` | upstream of the distribution | Owned by the distribution, not by Alibaba Cloud | Reachability is decided by the far end and by the path between; a customer rule can still be the reason |
| `repo.maven.apache.org`, `registry.npmjs.org` | upstream package index | Owned by the language ecosystem, hosted outside the region | Same treatment as distribution upstream. A hang here is a path or far-end question, and it is not fixed by a repository file change, because the package manager is not involved |
| anything else | third-party repository | Owned by whoever publishes it | Its existence, its path layout and its access policy are questions for that owner |

Whether an image is *expected* to carry an internal mirror is a property of that image release. When
the answer matters, do not guess it: run the same reading on a second instance of the same image, or
on a freshly created one, and report the difference. The comparison is what makes the conclusion
hold, and one run can do it across several instances.

## Layered reachability, and who owns each layer

| Observed answer | Layer | Classification | What the skill states |
|---|---|---|---|
| resolution returns nothing, or `Could not resolve host` | naming | `UPSTREAM` when the domain belongs to a retired release, otherwise `CLOUD-GATE` | Which host failed to resolve, the resolver in use from the `resolver-config` reading, and whether the domain belongs to a release in the table below |
| resolves, then `Connection timed out` | routing or a gateway | `CLOUD-GATE` | The instance's attached security group ids, that egress must allow the destination on TCP 80 or 443, and UDP 53 for naming; contents of the rules are a customer or human check |
| connects, then a TLS error | transport security | `UPSTREAM` or `CONFIG` | Which side the handshake died on; a clock that is badly wrong can also break TLS, so cross-check axis `time` before concluding |
| `HTTP 404` on a `repomd.xml` or a Release file | content | `CONFIG` | The host answers, the path does not exist. This is never a network fault and no rule change helps |
| `HTTP 403`, `429` or `503` | policy of the far end | `PLATFORM-POLICY` when the host is an Alibaba Cloud mirror | An access decision made by the owner of the host, such as an address allow-list or a rate limit; escalate rather than dig |
| a `2xx` that takes many seconds | path quality | `UPSTREAM` | A slow intercontinental or saturated path; suggest an internal or public mirror, or a nearer deployment. Alibaba Cloud does not tune a third-party path on request |
| `Connection reset by peer`, `Empty reply from server` | teardown by something in the middle | `OUT-OF-SCOPE` or `UPSTREAM` | Which layer the verbose probe died at. A reset injected by an intermediary is capture-level work and is handed off |

Two failure shapes are commonly confused, and separating them is the value of this page: *the source
does not answer* and *the source answers and has no such thing*.

## Unsupported releases

Only what is recorded here may be stated. Anything else is reported as unknown.

| Release | Fact the skill may state |
|---|---|
| CentOS 7 | Support ended 2024-06-30 and `mirrorlist.centos.org` no longer serves content, so a repository pointing there fails at naming. The archived layout is described in the software-repositories help topic |
| CentOS 8 | Reached end of life early, and the content of that generation moved to an archival location; a current-generation baseurl fails |
| any other release | Nothing. The skill reports the configured generation and the observed error, and says the lifecycle question must be answered from the distribution's own page |

A Debian or Ubuntu major-version upgrade performed through the package manager can leave the machine
unable to boot. That is a boot problem that this tier only recognises as the trigger, and it is handed
off.

## Repository path versus distribution generation

A third-party repository commonly publishes paths per Red Hat compatible generation, for example an
`el8` tree, and per architecture, for example `x86_64`. When the guest reports a distribution that is
not the same family and generation as the path, the metadata request answers 404 even though the host
is perfectly reachable. State the two values side by side, from `os-release` and from the repository
reading, and let the customer choose a repository set published for their distribution or run the
software another way. Do not claim a specific path exists or does not exist on a mirror: the skill
can report the answer it observed, and nothing more.

## Distinguish an unreachable source from an unusable package

| Reading | Meaning | Wrong conclusion to avoid |
|---|---|---|
| `apt-mark showhold` lists the package | Pinned by the image on purpose | That the repository is broken |
| `No package X available`, `Unable to locate package` | The consulted repositories have no such content | That there is a network fault |
| a version of a package is present but the file it installs is missing elsewhere | A content or packaging question | A configuration question of this instance |
| an old component, such as the interpreter a package manager is written against, was replaced by hand | The package manager itself is broken, which looks exactly like a source failure | That the source is at fault |

## Mirror-side policy, which this skill cannot see

Two ticket shapes belong here and must be stopped early rather than investigated deeply: a customer
address that is not accepted by a mirror, and a published asset that is no longer offered over the
public endpoint. Neither is an instance configuration problem, neither is readable or changeable by
this skill, and both go to a human. Saying so in one line saves the multi-round exchange that these
tickets otherwise produce.

## What the skill never does

It does not edit a repository file, does not add a source, does not refresh a metadata cache, does
not install or update anything, and does not unpin a package. Those are customer decisions, and a
snapshot before them is the customer's own step. See `guest-diagnostic-commands.md`.

## Documentation

Confirmed as present in this round's help search:

- Manage and use Linux software repositories:
  `https://help.aliyun.com/zh/ecs/user-guide/manage-and-use-linux-software-repositories.md`
- Security group primer, used whenever a gateway classification is involved:
  `https://help.aliyun.com/zh/ecs/user-guide/5-minute-guide-to-security-groups-secure-and-precise-network-access-control.md`
- Regions and zones, used when a claim about a location must be settled:
  `https://help.aliyun.com/zh/ecs/user-guide/regions-and-zones.md`
- Instance overview, used as the boundary for lifecycle and boot questions:
  `https://help.aliyun.com/zh/ecs/user-guide/overview-52.md`

## Open points, to be filled by a human before they are quoted to anyone

Not verified this round, so the skill must not state them:

- the official lifecycle notice for the retired releases above, and the exact archived repository
  path layout;
- a compatibility statement for third-party repositories on Alibaba Cloud Linux;
- the mirror allow-list mechanism and the public download policy for published installation images;
- which image releases ship with which mirror by default;
- an official page describing intercontinental path limitations.

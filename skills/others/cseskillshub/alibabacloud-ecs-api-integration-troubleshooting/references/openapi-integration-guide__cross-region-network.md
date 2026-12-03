# Cross-region and cross-network paths: ECS reaching RDS and other VPC-resident services

The tickets here are all the same sentence with different products in it: "my
instance cannot reach the internal address of <service>". The answer depends on one
fact only - whether the two ends are in the same region.

## 1. The boundary that is not a firewall

An internal (private-network) address of a managed service is reachable from an
instance **in the same region**, and is not reachable from another region by
default. This is a property of the address plane, not a security-group rule, not a
whitelist entry and not a guest firewall setting. Changing any of those three fixes
nothing, and the failed attempt is a timeout rather than an error code - the shape
that gets misread as "the service is down".

The same asymmetry applies to an object-storage internal endpoint host: the internal
host of region A is not answerable or routable from region B
([oss-mount-endpoint.md](oss-mount-endpoint.md)).

## 2. The two real options, stated as a choice

| Option | What it is | When it is the right answer |
|---|---|---|
| Connect the networks | Cloud Enterprise Network with a transit router instance joins the two VPCs across regions, after which the internal address is routable and the service whitelist has to carry the peer CIDR | The two ends must stay in their own regions permanently: a shared reporting database, a staged migration, a service that cannot be moved |
| Move the workload | Copy the custom image into the region that hosts the service, open a new instance from it there, and connect over the same-region internal path | Latency or cross-region traffic cost is the actual complaint, and the application can live in one region |

The second option is usually cheaper and always simpler; the first is the only
option when the data cannot move. Both are stated as trade-offs, because which one
the customer wants is a business decision, not a technical finding.

A third thing customers try and that does not work: opening the service's **public**
address to reach it cross-region. That is available for some services, and it
changes the security posture (a public database endpoint needs TLS, an
allow-list narrowed to the instance's egress address, and is billed as public
traffic), so it is presented as a security trade-off, never as a shortcut.

## 3. Same region, but the address still fails

Work through these in order; each has a distinct read:

1. **Are they in the same VPC?** Same region is necessary, not sufficient. Two VPCs
   in one region do not see each other's internal addresses until they are peered or
   joined through a transit router, and the service whitelist does not matter before
   that.
2. **Is the client's address in the service whitelist?** The whitelist takes the
   instance's **private** address or its vSwitch CIDR, not its public address, and
   not the NAT gateway address.
3. **Is the security group on the client side allowing the outbound port?** Default
   outbound usually does; a hardened group may not.
4. **Does the guest resolve the name at all?** Resolution failure and connection
   timeout are different findings. The customer runs one read-only command from
   [guest-evidence-commands.md](guest-evidence-commands.md) and pastes the output.

`scripts/axes/openapi_integration_guide/collect_integration_context.py` settles the facts this skill is allowed to
read on its own: region, zone, VPC id, vSwitch id, private address, public address,
security group ids and charge type for the named instances. What it cannot read is
anything belonging to the other product - there is no database, CDN or DNS surface
in this release ([api-contract-gaps.md](api-contract-gaps.md)).

## 4. Placing a new instance at a specific private address

When a service whitelist names one address, or an application configuration has an
address baked into it, the customer can open a new instance **in the same VPC and
vSwitch** and assign a specified private IP, provided that address is free inside
the vSwitch range and inside the zone the vSwitch belongs to. Order matters: the
vSwitch decides the zone, and the zone decides which instance types can be sold -
`--target-region` on the context script reads availability for the instance type
before the customer commits to a placement.

Stock note: a zone with no availability is still returned by the read, carrying its
own status field. An empty-looking result is not "unavailable"; the status value is
what decides, and the script prints it rather than interpreting it.

## 5. Latency and traffic statements

- Cross-region internal traffic, once joined, is still distance-limited. A chatty
  protocol over a cross-region link behaves badly and no configuration fixes that.
- Cross-region traffic is billed for crossing regions; an always-on replication rule
  is more expensive than a one-off copy task for a migration
  ([oss-mount-endpoint.md](oss-mount-endpoint.md)).
- Region of a resource cannot be changed after creation. Migration always means "a
  copy in the destination plus a cut-over", never "a move".

## 6. Symptom to cause, compressed

| Symptom | First cause to test | Read that decides |
|---|---|---|
| Connect to internal address times out | Client and service are in different regions | Both instances' region, from the context script |
| Same region, still times out | Different VPC, or the whitelist holds the wrong address | VPC and vSwitch ids plus the service whitelist the customer reads |
| `Connection refused` rather than a timeout | Nothing listening, or a port mismatch | the listening-ports checklist entry |
| Name does not resolve | Private DNS not enabled for the network, or a public-only address used internally | The guest-side resolution reading plus the console address type |
| New instance cannot be placed where required | The requested address is outside the vSwitch range or already used | vSwitch CIDR and the address in the creation form |

# Availability-zone impact checklist

Built from ticket 0006SRUFME, where availability zone B in North China 2 (Beijing) was being taken out
of service and the customer asked for the impact on a mixed estate: ROS, cloud-native API Gateway,
RocketMQ, OSS, Tablestore, NAT, EIP, VPC, security groups and ECS. Seven of those questions were
answered product by product in that ticket; the rest of this file says what could not be answered.

Use `az-impact` for the ECS part, then work the table below with the customer for everything else.

## The four states

| State | Meaning | What it commits to |
| --- | --- | --- |
| `AFFECTED` | the resource is placed in the zone being closed | a migration action, owned by the customer |
| `NOT_AFFECTED` | the resource was read and sits in another zone | nothing, and it is important to say so explicitly so the customer stops checking |
| `REGION_LEVEL_NOT_APPLICABLE` | the resource is regional, so a single zone leaving service does not remove it | nothing, unless a dependency of the resource is zonal |
| `NEEDS_CUSTOMER_CONFIRMATION` | this tier cannot see the placement | a named self-check with a console location |

A fourth state is never invented: if the placement is unknown, the row is
`NEEDS_CUSTOMER_CONFIRMATION`, whatever the customer's own resource list or screenshots suggest.

## Product rows

Placement knowledge below is limited to what the source ticket's operator confirmed line by line.
Anything marked "notice" must be read from the official zone-closure announcement, which was not part
of the evidence available when this file was written.

| Product | Placement | How to determine it | Confirmed position from the source ticket |
| --- | --- | --- | --- |
| ECS instance | zonal | `az-impact`, which reads `ZoneId` per instance with `DescribeInstances` | "the account has no servers, so security groups need no attention" was one of the closing conclusions |
| vSwitch | zonal | the region's vSwitch list page in the VPC console, customer-operated | one Beijing zone-B vSwitch existed and was pointed out for a self-check |
| VPC | regional | not zone-bound | treated as unaffected apart from its vSwitches |
| Security group | regional | not zone-bound | unaffected once the instance count was zero |
| EIP | regional | not zone-bound | unaffected |
| NAT gateway | bound to a vSwitch | customer console check | no confirmed statement in the source ticket |
| ROS template | depends on the template | read the template's zone references, customer-operated | "once the resources of zone B are out of service, a resource orchestration template that contains zone-B resources becomes unusable" |
| Cloud-native API Gateway | instance placement | customer console check of each instance | "check whether the instance includes zone B"; and it **does not support switching VPC or vSwitch** |
| RocketMQ 5.x | instance placement | customer console check of each instance | same rule as the gateway, including the no-switch limitation |
| Object Storage Service | regional | not zone-bound | confirmed not affected |
| Tablestore | regional | not zone-bound | confirmed not affected |
| Simple Log Service | not established | notice | nothing was stated in the source ticket |

Console location the operator used for the vSwitch self-check, quoted as-is from the source ticket for
the Beijing case (swap the region segment for the customer's own region):

```
https://vpc.console.aliyun.com/vpc/cn-beijing/switches
```

Reference for the orchestration side: ROS deployment of ECS,
`https://help.aliyun.com/zh/ecs/user-guide/ros.md`.

## Working the sweep

1. `preflight` first: the estate read is scoped to the account the credential belongs to. Say which
   account and which `RegionId` the numbers cover, because a "we are clean" answer that only covered
   one region is the most expensive mistake in this scenario.
2. `az-impact --region-id <region> --zone-id <zone>` for the ECS and vSwitch-adjacent rows.
3. Read out the `AFFECTED` rows first, then `NOT_AFFECTED`, so the customer can stop worrying about
   the products that were never at risk - the source ticket spent most of its life on that.
4. For each `NEEDS_CUSTOMER_CONFIRMATION` row, name the product, the console page, and what to look
   at. Ask for a screenshot paste-back rather than a yes/no.
5. For a gateway or RocketMQ instance actually in the closed zone, state the limitation - no VPC or
   vSwitch switch - and hand the migration design to that product's tier instead of improvising one.

## Related axis: "the type I need is not offered here"

Source: ticket 00057RBFEC. The customer wanted a Docker Desktop workload and could not find an
instance type that permits it.

- Regular ECS instances do not provide nested virtualization, so desktop hypervisor software is out;
  the options are the native engine on the guest, or an Elastic Bare Metal / Super Computing Cluster
  type.
- "I cannot find the type in the console" is normally a stock or sales-availability answer, not a
  fault. `capacity --destination-resource InstanceType --instance-type <type>` reads what the API
  reports as available in that region and zone.
- An empty availability result is stated as "not offered by the API for these parameters". It is **not**
  a promise that the type cannot be obtained, and it is **not** a substitute for the commercial
  conversation: in the source ticket that part was handed to a sales manager. This skill stops at the
  read-only answer and says so.

## Boundary

The zone-closure policy itself, migration scheduling, credits, and any cross-product rebuild design
belong elsewhere. Quote the official notice for policy statements; never paraphrase a notice that this
skill has not read.

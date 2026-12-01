# Official documentation index

These are the Alibaba Cloud ECS help pages retrieved for this topic during
preparation. Two honesty notes that matter when quoting them to a customer:

1. **Relevance was judged from the page title, not from a section-by-section
   verification.** Each row states what the page is expected to contribute, which
   is a pointer to read, not a summary of its contents.
2. **The pages are Chinese-language documentation.** The titles below are English
   renderings given so this index stays readable in English; the linked page text
   is Chinese, and the customer-facing answer should follow the customer's own
   language.

## Elastic network interface and address assignment

| Page (English rendering) | Link | Expected contribution |
| --- | --- | --- |
| ECS feature overview | https://help.aliyun.com/zh/ecs/user-guide/product-function-custom-node-ecs-normal.md | Entry point to the interface and IPv6 capability set |
| ECS instance overview (basic configuration, lifecycle states, usage guidance) | https://help.aliyun.com/zh/ecs/user-guide/overview-52.md | Background for the L1 lifecycle and placement layer |
| Secondary private addresses | https://help.aliyun.com/zh/ecs/user-guide/assign-secondary-private-ip-addresses.md | Addresses carried on an interface and their limits; adjacent to scenarios B and C |
| IP prefix | https://help.aliyun.com/zh/ecs/user-guide/ip-prefix.md | Prefix-based assignment as an alternative path to one address at a time |

## IP address model

| Page (English rendering) | Link | Expected contribution |
| --- | --- | --- |
| IP addresses | https://help.aliyun.com/zh/ecs/user-guide/ip-address.md | The instance IP model overall: private versus public, and the address types |
| Primary private address | https://help.aliyun.com/zh/ecs/user-guide/modify-a-private-ip-address.md | Contrast page for the misoperations where an IPv4 private address edit is attempted instead of an interface or IPv6 change |
| Public access for an ECS instance | https://help.aliyun.com/zh/ecs/user-guide/best-practices-for-configuring-public-bandwidth.md | Boundary page for L5: the IPv4 public path, which must not be confused with an IPv6 one |

## Product and instance specification background

| Page (English rendering) | Link | Expected contribution |
| --- | --- | --- |
| What is ECS | https://help.aliyun.com/zh/ecs/user-guide/what-is-ecs.md | Product background |
| Instance family selection (general, compute, memory, GPU, bare metal) | https://help.aliyun.com/zh/ecs/user-guide/overview-of-instance-families.md | The family and type decide interface counts and address limits; the L6 "spec limit" clue |
| Enhanced instance families | https://help.aliyun.com/zh/ecs/user-guide/enhanced-instance-families.md | Same, for the enhanced families |

The concrete per-type numbers (how many interfaces, how many addresses, whether
IPv6 is supported) are never stated from memory in this skill: they belong to the
specification page for the exact type, and the report routes there instead. See
`references/ipv6-multi-eni-config__ipv6-eni-diagnosis.md`, section "Evidence gaps".

## Known gaps in this index

The retrieval that produced the list above ran with truncated search terms, so
the pages that would matter most for this tier are **missing** and are deliberately
not replaced by invented links:

- enabling IPv6 for an instance, an interface, a VPC or a switch, and IPv6-only
  communication;
- the IPv6 gateway resource and public IPv6 bandwidth;
- the elastic network interface overview, and attaching or detaching an interface;
- security group rules that cover IPv6 traffic.

Until those pages are retrieved and verified, `references/ipv6-multi-eni-config__ipv6-eni-diagnosis.md`
describes the corresponding console reads in words rather than linking to them,
and no deep link is asserted for them here.

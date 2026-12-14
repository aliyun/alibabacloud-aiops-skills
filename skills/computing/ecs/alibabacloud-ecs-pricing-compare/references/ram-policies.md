# RAM Policies

This Skill is strictly read-only. It calls pricing, discount and metadata query APIs only, and never creates, modifies, renews or releases any resource. No write permission is required and none is declared.

`required_permissions`:

`ecs:DescribePrice` — Query pay-as-you-go, subscription, reserved instance and spot prices for a given instance type, zone, image and system disk configuration.
`ecs:DescribeSpotPriceHistory` — Query historical spot prices of an instance type in a zone over a time range.
`ecs:DescribeRegions` — Resolve region IDs and their localized names.
`ecs:DescribeZones` — Resolve zone IDs and zone metadata within a region.
`ecs:DescribeInstanceTypes` — Resolve instance type and instance family metadata such as vCPU and memory.
`ecs:DescribeAvailableResource` — Query sellable system disk categories and instance type availability in a zone.
`bssapi:QuerySavingsPlansDiscount` — Query savings plan discount rates returned per pricing module.

No wildcard permission is used anywhere in this Skill.

Order-creating operations are deliberately out of scope. Reserved instance purchase and savings plan creation are never called, not even to verify a price, because they would produce a real order. Every price returned by this Skill comes from a quotation API.

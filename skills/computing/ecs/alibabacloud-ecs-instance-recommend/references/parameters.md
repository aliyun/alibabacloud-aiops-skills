# ECS configuration parameters

Honor the user's explicit requirements. Use the defaults below for unspecified values. Capacities are in GiB and bandwidth is in Mbps. Section 1 applies to the top-level `CONFIG`. Sections 2 through 5 apply to each entry in `plans`.

Use `required_fields` only for fields specified by the user. For example, if the user specifies the system disk size, add `"size_gib"` to `system_disk.required_fields`.

## 1. Global settings and billing

| Field | Value | Default |
| --- | --- | --- |
| `region_id` | Region ID. If the mapping from a region name is unclear, call ECS `DescribeRegions`. Match the requested name to `LocalName` and use the corresponding `RegionId`. | Choose a region near the primary users. If their location is unknown, use Hangzhou (`cn-hangzhou`). |
| `zone_id` | Zone ID. | `None` |
| `audience` | `personal` or `business`, based on the use case. | `personal` |
| `families` | Candidate instance families shared by all tiers. Use only the specified families if the user names them. | Include all candidates in [scenario order](scenarios.md), excluding families that conflict with requirements or whose special eligibility conditions remain unverified. |
| `skus` | Specific instance type IDs requested by the user, shared by all tiers. | `[]` |
| `notes` | List of deployment notes and software compatibility requirements, such as “requires CUDA 12.4 compatibility”. | `[]` |
| `plans` | One to three entries. Use one for a single requested SKU or capacity. | Cost, balanced and performance tiers sized for the workload. |
| `billing.unit` | `Hour` for pay-as-you-go, or `Week`, `Month`, `Year` for subscriptions. | `Month` |
| `billing.period` | Integer. Use 1 for `Hour`, 1–4 for `Week`, 1–9 for `Month`, or 1–5 for `Year`. | `1` |
| `billing.amount` | Instance count, an integer from 1 to 100. | `1` |

Populate exactly one of `families` and `skus`. Set the other list to `[]`.

## 2. Capacity and hardware by tier

| Field | Value | Default |
| --- | --- | --- |
| `plan_id` | A unique tier ID from `cost`, `balanced` and `performance`. | Use the ID for the tier. |
| `target.vcpu` | Desired vCPU count, a positive integer. | Estimate from workload and load. |
| `target.memory_gib` | Desired memory in GiB, a positive number. | Estimate from workload and load. |
| `limits` | Explicit capacity limits. Supported fields are `CpuCoreCount` and `MemorySize`. | `{}` |
| `hardware` | Additional hardware requirements using field names from `DescribeInstanceTypes`. | `{}` |
| `budget` | Object with `max` and `currency` when the user specifies a budget. | `None` |
| `budget.max` | Maximum cost for the requested period and instance count. | Required when a budget is set. |
| `budget.currency` | Currency code, such as `CNY` for renminbi. | Required when a budget is set. |

Size `target` for the application, databases, caches and models running on this instance. Exclude externally hosted services. Use a comparable scenario if none fits exactly. Put only explicit capacity constraints in `limits`.

A numeric constraint accepts an exact value or an inclusive `[minimum, maximum]` range. Use `None` for an open bound. Numeric `hardware` fields use the same format. Other hardware fields can take strings. For at least 2 vCPUs and at most 8 GiB of memory:

```python
"limits": {"CpuCoreCount": [2, None], "MemorySize": [None, 8]}
```

Hardware fields include `CpuArchitecture` (for example `"ARM"`), `PhysicalProcessorModel`, `GPUAmount`, `GPUSpec` and `GPUMemorySize`. Verify the GPU memory unit and whether the value is per GPU or total. For bandwidth, packets per second (PPS), storage throughput or IOPS, put the corresponding instance requirement in `hardware` using the documented API field.

For local SSDs, specify the requested type, count and per-disk capacity in each tier's `hardware`. For example, at least two local SSDs of at least 900 GiB each:

```python
"hardware": {
    "LocalStorageCategory": "local_ssd_pro",
    "LocalStorageAmount": [2, None],
    "LocalStorageCapacity": [900, None]
}
```

`LocalStorageCapacity` is per disk. Leave unspecified count or size out of hard requirements. For licensing, interconnect or persistent memory (PMEM) requirements, verify the conditions in the [special hardware guidance](scenarios.md#special-hardware) before setting hardware or image constraints.

## 3. Image

Match `os.name` and `os.filters` to the same OS. For Ubuntu, use `ImageName="ubuntu_*"`. A Linux OS type alone includes other distributions. If the user provides an image ID, set only `ImageId` inside `os.filters`.

| Field | Value | Default |
| --- | --- | --- |
| `os.name` | OS name, for example `Ubuntu`. | `Alibaba Cloud Linux` |
| `os.version` | OS version as a string. | `None` |
| `os.variant` | `normal`, `pro`, `pro-security`, `agentic`, `ai`, `container`, `security`, `fast`, `uefi`, `amd`, `secured`, `scc`, `deb`, `arm` or `core`. Use `core` for Windows only if the user requests a headless OS. | `None`. Windows defaults to a graphical interface. |
| `os.filters.ImageId` | Exact image ID requested. | Omit. |
| `os.filters.ImageName` | Name pattern for the OS, such as `ubuntu_*`, `centos_*` or `debian_*`. | Use `aliyun_*` for the default OS. |
| `os.filters.ImageFamily` | Requested image family. | Omit. |
| `os.filters.OSType` | Requested OS type. | Omit. |
| `os.image_families` | AI image family IDs verified as compatible with the candidate instances. | `[]` |
| `os.detail_terms` | Known literal markers that must occur in the image description. For software compatibility requirements, use `notes` and leave this list empty. Avoid generic search terms such as “GPU Driver”. | `[]` |
| `os.required_fields` | Allowed names are `version` and `variant`. | `[]` |

## 4. Cloud disks

| Field | Value | Default |
| --- | --- | --- |
| `system_disk` | System disk configuration. | Size for the workload. |
| `data_disks` | One entry per cloud data disk in the requested order. Local disks belong to the instance SKU. | Size for data stored on this instance. Use `[]` when all data is external. |
| `fixed_data_disks` | `True` only when the user requests no data disks or a fixed count. | `False`, including when the recommendation itself calls for no data disks. |

Use these fields for the system disk and each cloud data disk. Set performance and deletion options only when the user requests them.

| Field | Value | Default |
| --- | --- | --- |
| `category` | Always include this field. If the user specifies a disk type, send its code (e.g. `cloud_essd`) and add `category` to that disk's `required_fields`. | Send `"auto"` and leave `category` out of `required_fields`. Preserve the requested disk count, size and release policy. |
| `size_gib` | Positive integer. Honor the user's specified size. | Start at 40 GiB and increase as needed. |
| `performance_level` | ESSD performance level from `PL0`, `PL1`, `PL2` and `PL3`. | Omit. |
| `provisioned_iops` | Provisioned IOPS, a nonnegative integer. | Omit. |
| `bursting_enabled` | `True` or `False` for performance bursting. | Omit. |
| `delete_with_instance` | `True` to delete the disk with the instance, `False` to retain it. | Omit. |
| `required_fields` | Any of the six field names above. | `[]` |

## 5. Networking and security groups

| Field | Value | Default |
| --- | --- | --- |
| `internet.charge_type` | `PayByBandwidth` for fixed bandwidth, `PayByTraffic` for traffic billing. | Fixed bandwidth for steady outbound traffic, traffic billing for intermittent use. |
| `internet.bandwidth_out` | Peak public outbound Mbps, an integer from 0 to 100. Use `0` for private-only access or connectivity through EIP, NAT or SLB. | Estimate from public traffic requirements independently of vCPU count or private bandwidth. |
| `internet.required_fields` | Allowed names are `charge_type` and `bandwidth_out`. | `[]` |
| `security_group` | List of security group rules. | Select rules for the workload. |

| Rule field | Value | Default |
| --- | --- | --- |
| `protocol` | Protocol, for example `tcp`. | Select for the service. |
| `port` | Port or ports, for example `80,443`. | Select for the service. |
| `purpose` | Service using the ports, for example web or administration. | Describe the workload's use. |
| `source` | Allowed source IP or CIDR. For management ports use only approved sources. | If the management source is unknown, mark it as pending confirmation in the user's language. |

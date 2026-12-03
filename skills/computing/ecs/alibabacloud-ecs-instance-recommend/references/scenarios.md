# ECS workload sizing guide

Families are listed in order of preference. Starting sizes are vCPU / GiB of memory for cost, balanced and performance tiers, in that order. For GPU, Arm or local disk requirements, also check the [special hardware guidance](#special-hardware).

## Web applications

| Workload | Candidate families | Starting sizes | Selection guidance |
| --- | --- | --- | --- |
| Personal website | ecs.e, ecs.u2i, ecs.g9i, ecs.c9i, ecs.t6 | 2/2 · 2/4 · 4/8 | Shared or burstable instances suit a light website. Consider general-purpose instances for sustained load. |
| Mini program backend | ecs.g9i, ecs.c9i, ecs.r9i, ecs.g8ine, ecs.c8ine, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i | 2/4 · 2/8 · 4/8 | Size for API and application logic, cache use and connection count. |
| Corporate website | ecs.e, ecs.u2i, ecs.g9i, ecs.c9i | 2/4 · 4/8 · 8/16 | Start with a stable general-purpose configuration and adjust for traffic. |
| Backend service | ecs.u2i, ecs.g9i, ecs.c9i, ecs.r9i, ecs.g8ine, ecs.c8ine, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i | 2/4 · 4/8 · 8/16 | Use general purpose for ordinary APIs, compute optimized for heavy processing, and memory optimized for large caches. |
| Development and testing | ecs.e, ecs.u2i, ecs.g9i, ecs.c9i, ecs.r9i, ecs.c9a, ecs.c9ae, ecs.gn7e, ecs.gn7i, ecs.gn7, ecs.hpc8ae, ecs.t6, ecs.i4 | 1/2 · 2/4 · 4/8 | Match the application under test. Choose GPU or local storage families only if the test workload needs them. |

## Databases

| Workload | Candidate families | Starting sizes | Selection guidance |
| --- | --- | --- | --- |
| OLAP or data warehouse | ecs.g9i, ecs.c9i, ecs.r9i, ecs.d3s, ecs.i5g, ecs.i5, ecs.g8ise, ecs.i4, ecs.i4r, ecs.i4g, ecs.c7se, ecs.g7se, ecs.r7se, ecs.re8 | 4/16 · 8/32 · 16/64 | Consider query cost, cache size and I/O patterns. Consider re8 for exceptionally large memory requirements. |
| NoSQL or cache | ecs.g9i, ecs.r9i, ecs.d3s, ecs.i5, ecs.i4, ecs.i4g | 4/32 · 8/64 · 16/128 | Size for the working set in memory and the data that must persist on disk. |
| Redis or Memcached | ecs.g9i, ecs.r9i, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.re6p, ecs.re7p, ecs.r7p, ecs.re8 | 2/16 · 4/32 · 8/64 | Size for actual memory use. For Redis with PMEM, consider ecs.r7p, ecs.re7p or the Redis-specific ecs.re6p SKUs beginning with `ecs.re6p-redis`. |
| High-concurrency OLTP | ecs.g9i, ecs.r9i, ecs.i5ge, ecs.i5e, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.g8ise, ecs.i4, ecs.c7se, ecs.g7se, ecs.i4p, ecs.r7se | 8/32 · 16/64 · 32/128 | These starting points assume high concurrency. Scale down for a lightly loaded transactional database. |
| HTAP analytics | ecs.g9i, ecs.c9i, ecs.r9i, ecs.i5, ecs.g8ise, ecs.i4, ecs.i4p, ecs.r7se | 8/64 · 16/128 · 32/256 | Account for transactions, analytical queries and storage performance. |

## AI workloads

| Workload | Candidate families | Starting sizes | Selection guidance |
| --- | --- | --- | --- |
| Large-model or deep learning training | ecs.g9i, ecs.c9i, ecs.r9i, ecs.gn9gc, ecs.gn7e, ecs.gn7i, ecs.gn7, ecs.gn8v | 16/128 · 32/256 · 64/512 | Match model size, precision, GPU memory and interconnect. gn9gc requires invitation-only access and a UEFI image. |
| Model inference | ecs.g9i, ecs.c9i, ecs.r9i, ecs.sgn8ia, ecs.sgn7i-vws, ecs.vgn7i-vws, ecs.gn8is, ecs.gn9gc, ecs.gn7e, ecs.gn7i, ecs.gn6i, ecs.gn8v | 4/16 · 8/32 · 16/64 | Check compute and GPU memory for local models. For an external model API, size only the application. gn9gc requires invitation-only access and a UEFI image. |
| Agent platforms such as Dify or BetterYeah | ecs.g9i, ecs.r9i, ecs.gn8is, ecs.gn7i, ecs.i4 | 8/32 · 16/64 · 32/128 | Include the platform and any database, cache or model running on the same instance. |
| Agent applications | ecs.e, ecs.u2i, ecs.g9i, ecs.c9i, ecs.r9i, ecs.gn7i, ecs.ebmg9i, ecs.ebmc9i, ecs.ebmr9i | 4/16 · 8/32 · 16/64 | Size for application logic, tool calls, document processing and sandbox workloads. Add a GPU only when the workload needs it. |

## Media and rendering

| Workload | Candidate families | Starting sizes | Selection guidance |
| --- | --- | --- | --- |
| Video transcoding and format conversion | ecs.c9i, ecs.c8y, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.gn8is, ecs.gn7i, ecs.gn6i, ecs.video-trans | 8/16 · 16/32 · 32/64 | Use CPU for software transcoding. For hardware encoding, check format and driver support. video-trans has one dedicated size. |
| Live stream ingest and distribution | ecs.g9i, ecs.c9i, ecs.g8ine, ecs.c8ine, ecs.gn8is, ecs.gn7i | 4/16 · 8/32 · 12/48 | Use stream count, bitrate and buffer size. Consider a GPU if transcoding is needed. |
| Offline 3D rendering farm | ecs.c9i, ecs.r9i, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.gn8is, ecs.gn7i, ecs.ebmgn8is, ecs.ebmgn7i | 16/64 · 32/128 · 64/256 | Check the renderer's CPU/GPU support, scene memory and GPU memory. |
| Short video composition and AI filters | ecs.g9i, ecs.c9i, ecs.vgn7i-vws, ecs.gn8is, ecs.gn7i | 8/32 · 16/64 · 32/128 | Account for composition, encoding and local inference. External models use no local GPU memory. |

## Big data and streaming

| Workload | Candidate families | Starting sizes | Selection guidance |
| --- | --- | --- | --- |
| Real-time log collection and analysis | ecs.u2i, ecs.g9i, ecs.c9i, ecs.r9i, ecs.d3s, ecs.i5g, ecs.i5ge, ecs.i5, ecs.g8ise, ecs.i4 | 4/16 · 8/32 · 16/64 | Account separately for ingestion, parsing, caching and local persistence. |
| User behavior and event analytics | ecs.u2i, ecs.g9i, ecs.c9i, ecs.r9i, ecs.d3s, ecs.i5g, ecs.i5ge, ecs.i5, ecs.i4 | 8/32 · 16/64 · 32/128 | Choose compute optimized for heavy processing. Allow more memory for large windows or indexes. |
| Data warehouse ETL | ecs.g9i, ecs.c9i, ecs.r9i, ecs.c9a, ecs.c9ae, ecs.d3s, ecs.d3c, ecs.i5g, ecs.i5ge, ecs.i5, ecs.i4 | 8/32 · 16/64 · 32/128 | Size for transformation work and intermediate data. Count only the data stored locally toward local capacity. |
| IoT device ingestion | ecs.u2i, ecs.g9i, ecs.c9i, ecs.r9i, ecs.g8ine, ecs.c8ine, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.g8ise, ecs.i4 | 4/16 · 8/32 · 16/64 | Estimate protocol processing, sessions, backlog and traffic. Device count alone cannot determine capacity. |

## Game servers

| Workload | Candidate families | Starting sizes | Selection guidance |
| --- | --- | --- | --- |
| Lightweight browser games | ecs.e, ecs.u2i, ecs.g9i, ecs.r9i, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.t6 | 2/4 · 4/8 · 8/16 | Size for room logic and state. Consider shared or burstable instances only for low utilization. |
| Large PC games | ecs.u2i, ecs.g9i, ecs.c9i, ecs.c9a, ecs.c9ae, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.ebmg9i, ecs.ebmc9i, ecs.ebmr9i, ecs.ebmhfc7, ecs.ebmhfg7, ecs.ebmhfr7 | 8/16 · 16/32 · 32/64 | Size for combat logic and backend processing. Consider high-frequency instances for a confirmed single-thread bottleneck. |
| Multiplayer mobile games | ecs.g9i, ecs.c9i, ecs.g8ine, ecs.c8ine, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i | 4/8 · 8/16 · 16/32 | Rendering on players' devices consumes no server GPU capacity. |
| Cloud gaming and streaming | ecs.gn8is, ecs.gn7i, ecs.gn7r, ecs.gn6i | 4/15 · 8/30 · 16/60 | Check rendering, encoding, GPU memory and public bandwidth together. Verify Arm software support separately. |

## High-performance computing

| Workload | Candidate families | Starting sizes | Selection guidance |
| --- | --- | --- | --- |
| Autonomous driving simulation | ecs.g9i, ecs.c9i, ecs.r9i, ecs.gn8is, ecs.gn7e, ecs.gn7i, ecs.gn7, ecs.hpc8ae | 16/64 · 32/128 · 64/256 | Estimate graphics simulation, dynamics calculations and local model requirements separately. |
| Industrial CAE or CFD | ecs.g9i, ecs.c9i, ecs.r9i, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.gn7e, ecs.gn7, ecs.hpc8i, ecs.hpc8ae, ecs.hpc9a, ecs.hpc7ip, ecs.hpc6id, ecs.sccg7, ecs.sccc7 | 16/64 · 32/128 · 64/256 | Size for the solver, memory and communication. hpc8i requires invitation-only access. |
| Scientific and numerical computing | ecs.g9i, ecs.c9i, ecs.r9i, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.gn7e, ecs.gn7, ecs.gn6e, ecs.gn6v, ecs.hpc8i, ecs.hpc8ae, ecs.sccgn7ex, ecs.hpc9a, ecs.hpc7ip, ecs.hpc6id, ecs.sccg7, ecs.sccc7 | 16/64 · 32/128 · 64/256 | Check CPU/GPU support, numeric precision and software compatibility. hpc8i requires invitation-only access. More cores may yield less than linear speedup. |
| Genome sequencing and bioinformatics | ecs.g9i, ecs.c9i, ecs.r9i, ecs.d3s, ecs.gn7i, ecs.i4, ecs.hpc9a, ecs.i4p, ecs.re6, ecs.re8 | 16/128 · 32/256 · 64/512 | Size by tool, pipeline stage and concurrency. Consider re8 only for exceptionally large memory requirements. Size temporary and persistent data separately. |

## Other workloads

Estimate capacity from the workload for these scenarios.

| Workload | Candidate families | Selection guidance |
| --- | --- | --- |
| EDA synthesis, verification or simulation | ecs.c9i, ecs.g9i, ecs.r9i, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.c9ae, ecs.g9ae, ecs.r9ae, ecs.hpc9a, ecs.hpc7ip, ecs.hpc6id | Choose for the compute, memory or single-thread bottleneck. |
| Trading, quantitative finance or blockchain | ecs.g9i, ecs.c9i, ecs.r9i, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.c9ae, ecs.g9ae, ecs.r9ae, ecs.c8ine, ecs.g8ine, ecs.g8ise | Distinguish online services, offline backtesting and market data ingestion. |
| Search, recommendations or advertising | ecs.g9i, ecs.c9i, ecs.c9ae, ecs.g9ae, ecs.r9i, ecs.r7p, ecs.re7p, ecs.i4, ecs.i5g, ecs.i5ge, ecs.d3s, ecs.gn7, ecs.gn7e, ecs.gn7i, ecs.gn8is | Estimate application, index, cache and local model requirements separately. |
| High-PPS forwarding, Nginx, gateways, NFV or SD-WAN | ecs.g9i, ecs.c9i, ecs.c8ine, ecs.g8ine, ecs.c7nex, ecs.g7nex, ecs.hfc9i, ecs.hfg9i, ecs.hfr9i, ecs.g5ne | Identify whether compute, connections or network throughput is the limiting factor. |
| Kafka, RabbitMQ, RocketMQ, ZooKeeper or configuration services | ecs.g9i, ecs.c9i, ecs.r9i, ecs.u2i, ecs.g8ise, ecs.r7se, ecs.i5, ecs.i4, ecs.d3s, ecs.r7p, ecs.re7p | Size queues, caches and persistent data. r7p and re7p suit PMEM-aware workloads that need a large page cache. |
| Kubernetes workers or control plane | ecs.g9i, ecs.c9i, ecs.r9i, ecs.c8y, ecs.g8y, ecs.r8y, ecs.gn7i, ecs.ebmc9i, ecs.ebmg9i, ecs.ebmr9i | Reserve system resources and size for the actual containers. |
| Hybrid cloud deployment | ecs.g9i, ecs.c9i, ecs.r9i | If physical hardware is required, use the bare metal candidates below. |
| Hardware-bound licenses | ecs.ebmc9i, ecs.ebmg9i, ecs.ebmr9i, ecs.ebmc9ae, ecs.ebmg9ae, ecs.ebmr9ae, ecs.ebmc8y, ecs.ebmg8y, ecs.ebmr8y, ecs.ebmg7se, ecs.ebmgn7i, ecs.ebmgn7ix, ecs.ebmgn8ia, ecs.ebmgn8is | Verify the software vendor's hardware binding and licensing terms. |
| Nested virtualization | ecs.ebmc9i, ecs.ebmg9i, ecs.ebmr9i, ecs.ebmc9ae, ecs.ebmg9ae, ecs.ebmr9ae, ecs.ebmc8y, ecs.ebmg8y, ecs.ebmr8y, ecs.ebmg7se, ecs.ebmgn7i, ecs.ebmgn7ix, ecs.ebmgn8ia, ecs.ebmgn8is | Choose bare metal that supports nested virtualization and verify hypervisor and image architecture compatibility. |
| Virtual desktops, CAD/DCC, interactive 3D, AR or VR | ecs.g9i, ecs.c9i, ecs.r9i, ecs.gn7i, ecs.vgn7i-vws, ecs.sgn7i-vws, ecs.sgn8ia, ecs.vgn6i-vws | Check graphics features, GPU memory, remote display protocol and licensing. |
| Trusted execution and confidential computing | ecs.c9i, ecs.g9i, ecs.r9i, ecs.g9it, ecs.r9it, ecs.c7t, ecs.g7t, ecs.r7t, ecs.g8i, ecs.g7h, ecs.gn8v-tee, ecs.c9ae, ecs.g9ae, ecs.r9ae | Check the specific SKU, region and image against vTPM, SGX, TDX, CSV or confidential GPU requirements. g9it and r9it require invitation-only access. |
| Arm-native cloud applications | ecs.c8y, ecs.g8y, ecs.r8y, ecs.c6r, ecs.g6r, ecs.gn7r, ecs.ebmc8y, ecs.ebmg8y, ecs.ebmr8y | Verify that the application, image and libraries all support Arm. |
| Hygon or domestic technology requirements in China | ecs.g9h, ecs.c9h, ecs.g7h, ecs.g6h | Check hardware and software certifications and procurement requirements. ecs.g6h is limited to Finance Cloud. |

## Special hardware

| Requirement | What to check | Selection guidance |
| --- | --- | --- |
| Arm or a specified CPU vendor | CpuArchitecture, PhysicalProcessorModel, and image and software architecture | Even an Arm-compatible application may have x86-only dependencies. |
| GPU training or inference | GPU model, GPU count, per-GPU and total memory, and precision | Check per-GPU capacity separately from total capacity. Model size alone does not determine required GPU memory. |
| Graphics, cloud gaming or video encoding | Encoding formats, GPU/vGPU, drivers and licensing | Check the resources available to a vGPU share. Verify graphics features for compute GPUs. |
| Multi-GPU or multi-node training | GPU interconnect, cross-node RDMA and framework support | Check PCIe/P2P, NVLink and RDMA separately. |
| Local disks | Disk type, count, capacity per disk and recovery plan | Local disks are fixed by SKU. Recovery after host failure requires replicas or backups. |
| Large memory or PMEM | DRAM and PMEM capacity, operating mode and software support | Distinguish PMEM memory mode from storage mode. Its capacity does not translate directly to DRAM capacity. |
| HPC or bare metal | Physical cores/vCPUs, memory bandwidth, interconnect, OS and delivery requirements | A specialized family with a single SKU has only one tier. |
| Confidential computing or special licensing | SKU capabilities, image, software and licensing requirements | Standard isolation or a dedicated host alone does not establish hardware TEE support. |

### Starting sizes for a selected hardware family

Once a family below has been selected, use its starting sizes in place of the general scenario sizes. Values are vCPU / GiB of host memory. Size GPU memory separately.

| Family | Cost / balanced / performance |
| --- | --- |
| ecs.gn6i | 4/15 · 8/31 · 16/62 |
| ecs.gn7i | 8/30 · 16/60 · 32/188 |
| ecs.gn7 | 12/94 · 26/189 · 52/378 |
| ecs.gn7e | 16/125 · 32/250 · 64/500 |
| ecs.gn8is | 8/64 · 16/128 · 32/256 |
| ecs.gn8v | 16/96 · 32/192 · 32/384 |
| ecs.gn9gc | 16/128 · 32/192 · 64/384 |
| ecs.sgn8ia share | 4/16 · 8/32 · 16/64, with 2/4/8 GB of GPU memory respectively |
| ecs.video-trans | Single size: 104/192 (ASIC transcoding) |
| ecs.hpc8ae | 16/256 · 32/256 · 64/256 |
| ecs.hpc8i / ecs.hpc7ip | Single size: 64/512 |
| ecs.hpc9a | Single size: 128/3072 |
| ecs.hpc6id | Single size: 40/1536 |

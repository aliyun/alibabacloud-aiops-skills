# OSS, mounts and endpoints from an ECS instance

Knowledge for the largest cluster of tickets in this tier: an ECS instance and a
bucket have to work together, and the customer's model of how they do it is
wrong in one of four places - the endpoint, the account boundary, the mount
form, or the performance expectation.

## 1. Endpoint selection: the region lives in the host name

| Host shape | Plane | Reachable from | Traffic |
|---|---|---|---|
| `oss-<region>.aliyuncs.com` | public | anywhere with internet egress | billed as outbound |
| `oss-<region>-internal.aliyuncs.com` | service-local | an instance **in the same region** | not billed as outbound traffic |
| `oss-<region>.aliyuncs.com` used from another region | public | works, but pays traffic and latency | billed |

Consequences that settle most reports:

- The internal host of region A is not answerable or not routable from an
  instance in region B. A timeout, not an error code, is the usual symptom.
  `collect_integration_context.py --endpoint <host>` states the pair it read.
- An OSS request has no region parameter: the endpoint carries it. Calls to
  ECS-family services do require the region. "I do not pass a region and it
  still works" is correct behaviour for OSS, and the opposite for ECS.
- A host that is not one of the two shapes above is usually the bucket name
  typed into the endpoint field, or a bucket name doubled into the host. That is
  the shape behind `ERR_NAME_NOT_RESOLVED`.
- The service-level host does not filter by account: what decides access is the
  credential and the bucket policy, not whose instance is calling. Same-region
  cross-account use of the internal plane works once the other account's
  credential is authorised.

## 2. Presenting a bucket as a directory of an instance

| Guest | Supported form | Notes |
|---|---|---|
| Linux | `ossfs` (bucket mounted as a directory) | Needs the endpoint, the bucket and a credential the guest can read; a RAM role attached to the instance avoids storing a key pair on disk |
| Windows | No direct mount. Cloud Storage Gateway presents an SMB or NFS share backed by the bucket | A bucket cannot be attached as a Windows data disk: that shape belongs to block storage only |
| Either | `ossutil`, the console file manager, or SDK uploads | No mount, no semantic surprises; the right answer when the requirement is "move files", not "see a directory" |

Rules of thumb to state plainly:

- A mounted bucket is **not** a disk. Latency is tens of milliseconds per
  operation, rename and append are not local semantics, small-file-heavy
  workloads behave badly, and installing an application or hosting a database on
  it is the wrong tool. Backups, static assets, archives, log sinks: good fits.
- Object visibility is not instant. An object written through one path may not
  appear through another immediately; a report of "the file is in the bucket but
  not in the directory" is often this, and it is not something a configuration
  change in the account fixes.
- Directory-quota, in-place modification, POSIX permissions and locking are not
  features of object storage. When the requirement is one of those, the answer
  is a file storage product or a data disk, not a better mount.

## 3. Verifying a mount without guessing

The cloud API does not expose guest mount state, and this skill cannot read it
either: it holds no in-guest execution capability. Two routes, in order:

1. The skill prints **one** read-only command at a time from the built-in
   checklist (`guest_evidence.py --check mounts --os-type linux`, then
   `dir-list` or `file-stat` on the mount point) with what it proves. The
   customer runs it in their own Workbench, VNC or SSH session and pastes the
   output back. See [guest-evidence-commands.md](guest-evidence-commands.md).
2. If the customer prefers, they run the same command themselves and paste the
   output unprompted. Either way, never ask for, accept or record a panel, server
   or database password to get there.

Read the evidence in this order: is the mount present at all; is it the mount
the application path resolves to; does a file written on one side appear on the
other; what does the mount report about capacity (an object-storage mount shows
synthetic values there, so it is not a capacity reading). Until a reading arrives,
any conclusion that depends on it is stated as unavailable, not guessed.

## 4. Upload limits and bulk transfer

- The console file manager refuses objects above 5 GB. The supported route for
  larger objects is `ossutil cp`, which also gives resumable multipart upload.
- Uploading from inside the same region uses the internal host: no egress
  charge, and the transfer is not competing with the instance's public bandwidth.
- The bucket's region cannot be changed after creation; moving it means a
  replication or copy task and then switching endpoints in the client.

## 5. Cost statements this tier needs

- Snapshots and custom images are charged as stored capacity even when no
  instance is running; a snapshot created as a side effect of making an image is
  one of the common causes of an unexpected line on a bill.
- A resource pack only offsets what it covers: a locally redundant pack does not
  cover zone-redundant storage, and packs do not cover request or traffic line
  items. Buy against the storage class actually in use.
- Cross-region replication transfers data across regions and is billed for that
  replication traffic; a one-off synchronisation is cheaper done as a copy task
  than as an always-on replication rule.
- A released or delinquent account keeps snapshots for a fixed retention window
  before they expire; state the window only as "a limited retention period after
  which snapshots expire" and route the exact date question to billing, because
  it depends on account state this skill cannot read.

## 6. Symptom to cause, compressed

| Symptom | First cause to test | Read that decides |
|---|---|---|
| Mount exists but writes fail | Credential or bucket policy does not allow writing | checklist output of `mounts` plus one `file-stat` on the target path |
| Every request times out | Internal host used from another region | `--endpoint` verdict against the instance region |
| `ERR_NAME_NOT_RESOLVED` | Bucket or host typed wrongly | the host string in the client configuration |
| Files appear, then disappear | Object visibility lag, or two mount paths | a second `dir-list` a minute later |
| Slow, lots of small files | Wrong product for the workload | the file count and size distribution the guest reports |
| Bill shows storage the customer deleted | Remaining snapshots, image copies, unfinished multipart uploads | console inventory of those buckets and snapshots |

## 7. What stays outside this skill

Capacity or inode exhaustion inside a mounted or attached disk belongs to the
capacity diagnosis skill; a resized disk whose partition has not caught up
belongs to the expansion skill; the replication task itself, bucket policy
editing and credential creation are console actions in the account that owns the
bucket.

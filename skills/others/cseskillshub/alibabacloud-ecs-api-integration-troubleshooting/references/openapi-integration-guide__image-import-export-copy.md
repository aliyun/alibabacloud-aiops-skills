# Images: import, copy, share, export, and what can actually boot

Tickets in this scenario want one of four things: get an outside system onto ECS,
get an ECS system into another region, get an ECS system into another account, or
get an ECS system out. Each has a different object in front of it, and mixing them
up is most of the wasted time.

## 1. The rule that decides everything else

**Only an image can open a server.** A snapshot is not bootable on its own, and a
data disk containing an installed operating system is not bootable either. When the
requirement is "start an instance from this system state", the object in the middle
must be a custom image, and the steps are always: produce a custom image, then
create an instance from it.

## 2. Which file formats can come in

| Format | Importable | Notes |
|---|---|---|
| RAW | Yes | The safe default; also what most export flows hand back |
| VHD | Yes | Fixed-form VHD; dynamically expanding images are the usual rejected case |
| QCOW2 | Yes | KVM-family export |
| VMDK | Yes | VMware export; a split descriptor-plus-extent set has to be a single flat file |
| ZVHD | **No** | Not an accepted import format. A customer holding a ZVHD came out of an export path and has to convert to RAW before importing |

The format claim is the part a customer will contradict themselves on, so state it
as a property of the import task, and let the console reject the file rather than
arguing about it: the task record reports the reason.

## 3. The four flows

**Import (outside system in).** Convert to one of the supported formats → upload the
file to a bucket **in the destination region** → authorise the ECS image service to
read that bucket, which is a RAM-side grant in the customer's account → start the
import task → wait for the image to report available → create the instance.
Practical traps: the bucket must be in the same region as the target image; an
upload from an instance in that region uses the internal endpoint host
([oss-mount-endpoint.md](oss-mount-endpoint.md)); a large file exceeds the console
file manager limit and needs `ossutil cp` instead.

**Copy (same account, another region).** Image copy produces an image in the
destination region and the snapshots behind it there too. It is asynchronous, it is
billed as storage in the destination region, and the source is untouched. Cross-region
*replication* of the underlying buckets is a different product question
([cross-region-network.md](cross-region-network.md)).

**Share (another account, same region).** An instance is never transferred between
accounts. Create a custom image from the source instance → share that image with the
target account id → the target account creates its own instance from the shared
image. Both accounts pay for their own resources; the share grants no write access
to the source. Cross-account *and* cross-region needs the copy step in the target
account after the share.

**Export (out of ECS).** The instance has to be stopped or the export is taken from a
snapshot of a quiesced system, the image must be a custom image, and the destination
is a bucket the customer owns. State that a running database exported without a
quiesce is a corrupt backup, not a backup.

## 4. Cost and time statements

- A custom image is billed by the snapshots it depends on. Deleting the image does
  not delete unrelated snapshots, and the reverse is also true: an image can stop
  working when the snapshot behind it is deleted.
- **An instance built from a custom image that is later deleted cannot be reset to
  that image.** Say this before recommending any image deletion. The deletion itself
  is a manual console action, irreversible, and never issued by this skill.
- Import, copy and export are asynchronous. Progress is read by the customer from
  the task list in the console; the duration depends on image size and region
  distance, and no time promise should be given beyond that.
- Snapshot and image storage is charged even when no instance is running.

## 5. Snapshot-before-change

Any step in this file that touches a live system - conversion in place, a
filesystem repair, an agent install before image creation - needs a snapshot that
already exists. This skill does not take one: it states the console path, the cost,
and waits for the customer to confirm the snapshot exists before walking the next
step.

## 6. Symptom to cause, compressed

| Symptom | First cause to test | Read that decides |
|---|---|---|
| Import task fails immediately | Format not in the table above, or the bucket is in another region | The failure reason on the task record |
| Import authorisation error | The image service has no grant on that bucket | The RAM role and policy in the customer's account |
| Cannot select the image when creating an instance | Region mismatch, or the share has not been accepted | The image list in the region the instance is being created in |
| Instance from a shared image fails to boot | Cloud-init or driver state on the source, not the share | Guest console output from the new instance |
| "The disk image will not attach as a system disk" | Wrong object type: only an image can boot | Section 1 |
| Bill shows images nobody created | Images produced alongside snapshots, or copied images in another region | The image and snapshot inventory per region |

## 7. What stays outside this skill

`DescribeImages` is not callable in this release, and neither is any image import,
copy, export or creation operation - see [api-contract-gaps.md](api-contract-gaps.md).
The customer performs them in the console; this skill walks the decision, states the
prerequisites and the cost, and reads back the task record the customer pastes.

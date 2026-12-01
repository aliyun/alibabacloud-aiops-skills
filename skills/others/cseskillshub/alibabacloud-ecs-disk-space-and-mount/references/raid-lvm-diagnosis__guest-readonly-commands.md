# Guest-side read-only commands

Two strictly separated tiers. The distinction is not how harmless a command is:
every command listed here is read-only in the exact form shown. The distinction
is whether the batch low-risk operations list admits it for supervised execution.
The list is the only source of that answer, and it does not admit the LVM or
partition structure reads.

## Tier 1: eligible for supervised execution, one confirmation each

May be run inside the instance through an interactive console or operations
channel that a human supporter drives, and only after the four-part statement
below has been given and confirmed for that single command.

| Command | What it establishes | Scope of the read | Reversible |
|---|---|---|---|
| `findmnt` | Which device is mounted on which mount point, with filesystem type and options. Ties `/dev/mapper/vg-lv` to `/data`. | Kernel mount table only. | Changes nothing. |
| `df -h` | Filesystem-layer capacity actually usable. The bottom layer of the chain. | Filesystem counters. | Changes nothing. |
| `df -i` | Inode usage. A "disk full" complaint with free space left is usually this. | Filesystem counters. | Changes nothing. |
| `stat <mount-point>` | Device number of a mount point, to map a mount back to its block device. | One inode's metadata. | Changes nothing. |

The four-part statement required before each command:

1. the exact command text that will run;
2. what it reads;
3. that it is read-only;
4. whether it is reversible (for a pure read: nothing changes, so reversal does
   not apply).

One confirmation covers one command. A prior blanket authorization covers only the
specific commands it named. If the channel is unavailable, the assistant agent in
the instance is offline, or authorization is missing, output `STATUS: DEGRADED`
and fall back to asking the customer to run it and paste the output.

## Tier 2: read-only, but never executed by this skill

Not on the low-risk whitelist. This skill prints them as a checklist, the customer
runs them, and the diagnosis parses whatever is pasted back. Never claim to have
obtained these yourself.

| Command | What it establishes | Caution about the form |
|---|---|---|
| `lsblk` | Block device tree with sizes: whether the OS sees the new cloud-disk capacity at all, and how partitions, LVM members and mapper devices stack. | Listing only. |
| `pvs` | Each physical volume, its size, its free space and the volume group it belongs to. The PV layer of the chain. | Listing only. |
| `vgs` | Each volume group's total size and unallocated space. Tells whether the group gained anything from the disk. | Listing only. |
| `lvs` | Each logical volume's size. The LV layer of the chain. | Listing only. |
| `blkid` | Filesystem or volume-member signature per device, which tells an LVM member from a plain partition. | Listing only. |
| `fdisk -l` | Partition tables, sizes and **start sectors**. The decisive evidence after a scripted `fdisk` rebuild went wrong. | The `-l` listing form only. Interactive `fdisk` writes the partition table; it is never a diagnostic step. |
| `parted <device> print` | Partition table type (MBR/msdos versus GPT) and layout. | The `print` subcommand only. Any other subcommand writes. |
| `cat /proc/mdstat` | Whether a software RAID array exists and how it is assembled. Identification only. | Reading one file. |

## What each output proves in an expansion case

Representative paste, an online-expanded 200 GiB data disk whose volume was never
grown. ASCII tree form, as `lsblk --ascii` prints it:

```
$ lsblk --ascii
NAME            MAJ:MIN RM  SIZE RO TYPE MOUNTPOINT
vda             253:0    0  100G  0 disk
`-vda1          253:1    0  100G  0 part /
vdb             253:16   0  200G  0 disk
`-vdb1          253:17   0  100G  0 part
  `-vg_data-lv_data 252:0  0  100G  0 lvm  /data

$ pvs
  PV             VG      Fmt  Attr PSize   PFree
  /dev/vdb1      vg_data lvm2 a--  <100.00g    0

$ vgs
  VG      #PV #LV #SN Attr   VSize   VFree
  vg_data   1   1   0 wz--n- <100.00g    0

$ df -h /data
Filesystem                       Size  Used Avail Use% Mounted on
/dev/mapper/vg_data-lv_data       99G   80G   19G  81% /data
```

Read top down. The cloud side says 200G and `vdb` says 200G, so the cloud-to-block
layer is fine; `vdb1` and its PV still say 100G, so the break is at the partition
and PV layer, and neither `vgs` nor `df` can possibly have improved. A reader who
skips this and looks only at `df` would wrongly conclude "the expansion failed".

## Parsing rules the entry point applies

- Cloud-side and guest-side device names do not match literally: the cloud reports
  `/dev/xvdb` where the guest sees `/dev/vdb`. Both spellings are treated as the
  same disk, and numbered partitions belong to their parent disk, before any
  comparison is attempted.
- A capacity token is only accepted when it carries an explicit unit, because the
  `RM`, `RO`, `#PV`, `#LV` and `#SN` columns are bare integers and would otherwise
  be read as sizes.
- `pvs` and `vgs` take their two trailing unit-bearing columns as total and free,
  which holds for the default output and for the compact `-o` forms. `vgs`
  therefore ignores the `#PV #LV #SN Attr` run in the middle.
- LVM prints a leading `<` on rounded sizes (`<100.00g`); the marker is stripped,
  not treated as a parse failure.
- A row is only admitted to the block table when it carries a TYPE value, which
  keeps `df`, `findmnt` and `blkid` rows out of it when the paste has no section
  markers at all.
- A filesystem reports a little below its logical volume because of filesystem
  metadata. A difference within six percent is treated as agreement, not a gap.
- Prompt prefixes such as `[root@host ~]#` are stripped before a row is parsed, so
  a verbatim terminal paste works as well as clean output.

## Reading checklist to send the customer

Ask for the smallest set that covers what is still unknown; the entry point
derives that from which comparisons are still missing a reading. For an
unspecified volume problem, the full set is:

```
lsblk
pvs
vgs
lvs
blkid
fdisk -l
cat /proc/mdstat
df -h
findmnt
```

Ask the customer which commands they already ran and what exactly they typed. In
this problem domain the sequence of previously executed commands is itself
evidence: a scripted `fdisk` rebuild, an MBR to GPT conversion, or a filesystem
grow that was interrupted by a restart each produces a different damage shape,
and no capacity reading can tell them apart.

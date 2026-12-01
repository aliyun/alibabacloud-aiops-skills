# After the reset: the recovery chain that is not automatic

A re-initialization completes the **disk**, not the **system**. The instance
boots, the customer logs in, and the machine is empty: no application, no data,
no mounts. Saying this up front prevents most "I reset it and it is still broken"
follow-ups.

## Checklist to walk through with the customer

1. **What stayed the same**: public IP address, private IP of a VPC instance,
   system disk ID, security group binding, instance billing mode.
2. **What is gone**: every file and every installed program on the
   re-initialized disk; the login credential now follows whatever was selected
   during the reset (image default, set password, or key pair).
3. **Redeploy the environment**: runtime, web server, database, scheduled tasks,
   log rotation, monitoring agent, and the application configuration that used to
   live on the system disk.
4. **Re-mount the data disks on Linux.** The mount table starts empty. Mount each
   data disk again and add exactly one fstab line per disk, by UUID.
5. **Remove stale fstab lines** for any disk that was detached earlier. A stale
   entry is the classic cause of an instance that comes back into an emergency
   shell asking for the root password after a reboot.
6. **Re-attach Windows volumes** if the data disk was re-initialized: online,
   initialize, new simple volume (`data-disk-init-windows.md`).
7. **Restore data from the pre-reset snapshot** if the customer wanted to keep
   anything: a reset keeps nothing, so the snapshot from
   `snapshot-first-and-billing.md` is the only source.
8. **Verify from the guest**, one approved command at a time: `df -h` or
   `findmnt` on Linux, `Get-Volume` or `Get-PSDrive` on Windows.

## Symptom: the setup screen returns after every reboot

Typical customer wording: "the initialization completes, but each time I restart
it goes back into the configuration screen".

- The usual suspicion is that the image never marked first-boot initialization as
  finished, so the guest keeps re-entering its setup pass. Treat this as a
  **preliminary** judgement, not a conclusion, unless the customer's own evidence
  supports it.
- Collect before handing off: instance id, image id, whether the image is a custom
  image, a VNC screenshot of the screen in question, and the exact boot messages.
- If a sub-account cannot grant access to the instance, stop asking for
  authorization: note the `NoPermission` or `ImplicitDeny` obstacle and raise the
  case to someone holding the owning account.
- Deep image and first-boot customization repair is outside this skill; the reset
  itself succeeded.

## Symptom: the instance asks for the root password at boot

Customer wording: "Give root password for maintenance", often together with the
self-diagnosis code `1662001149` from the console diagnostic panel.

- The instance is not re-initializable-in-place at that moment; the boot process
  stopped because a file system check or an fstab entry failed.
- The root cause most often found in tickets of this tier is an fstab line that
  still references a data disk that was unmounted or detached; commenting that
  line restores the boot.
- The boot failure itself belongs to `alibabacloud-ecs-instance-state-diagnosis`.
  This skill contributes the fstab cause and the "clean fstab before you detach"
  rule, and hands the boot problem over with that context attached.
- Never propose formatting, a reset or a snapshot rollback as the fix for a boot
  failure; that turns a repairable configuration mistake into data loss.

## Symptom: "everything is still on the disk after the reset"

Usually one of these, in order of likelihood:

1. the reset was never actually confirmed in the console, or the instance was
   started again before the operation finished;
2. the customer looked at a **data disk** while only the **system disk** was
   re-initialized;
3. the customer expected a rollback to a chosen snapshot, which is a different
   operation (`reinit-failure.md` for the boundary).

Re-run `precheck`, compare the disk ids and the `Status` values, then read the
guest view with an approved command before explaining anything.
